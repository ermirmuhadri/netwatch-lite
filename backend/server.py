import argparse
import json
import os
import sqlite3
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from scanner import scan
import db

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
WEB_DIR = os.path.join(ROOT, 'web')


class NetWatchServer(ThreadingHTTPServer):
    def __init__(self, address, handler, database, interval, subnet):
        super().__init__(address, handler)
        self.database = database
        self.interval = interval
        self.subnet = subnet
        self.scanning = False
        self.last_scan = None
        self.scan_lock = threading.Lock()


def timestamp():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def log_event(database, mac, event_type, message, created_at):
    with sqlite3.connect(database) as conn:
        conn.execute('PRAGMA foreign_keys = ON')
        conn.execute(
            'INSERT INTO events (mac, event_type, message, created_at) VALUES (?, ?, ?, ?)',
            (mac, event_type, message, created_at),
        )


def run_scan(server):
    if not server.scan_lock.acquire(blocking=False):
        return

    server.scanning = True
    started_at = timestamp()
    try:
        devices = scan(server.subnet)
        seen_macs = []
        existing = {item['mac']: item for item in db.get_all_devices(server.database)}

        for device in devices:
            mac = device['mac']
            seen_macs.append(mac)
            open_ports = json.dumps(device['open_ports'])
            db.upsert_device(
                server.database,
                mac,
                ip=device['ip'],
                hostname=device['hostname'],
                first_seen=existing.get(mac, {}).get('first_seen') or started_at,
                last_seen=started_at,
                status='online',
                open_ports=open_ports,
            )

            previous = existing.get(mac)
            if previous is None:
                log_event(server.database, mac, 'new_device',
                          f"New device discovered: {device['ip']}", started_at)
            elif previous['status'] != 'online':
                log_event(server.database, mac, 'online',
                          f"Device returned online: {device['ip']}", started_at)

        db.mark_missing_offline(server.database, seen_macs, timestamp())
        missing = db.get_all_devices(server.database)
        current_macs = {item['mac'] for item in devices}
        for item in missing:
            if item['mac'] not in current_macs and item['status'] == 'offline':
                if item['mac'] not in {m['mac'] for m in missing if m['status'] == 'offline'}:
                    continue

        now = timestamp()
        with sqlite3.connect(server.database) as conn:
            rows = conn.execute(
                'SELECT mac, ip, status FROM devices WHERE mac NOT IN ({})'.format(
                    ','.join('?' for _ in seen_macs)
                ),
                seen_macs,
            ).fetchall() if seen_macs else conn.execute(
                'SELECT mac, ip, status FROM devices'
            ).fetchall()
        for mac, ip, status in rows:
            if status == 'offline':
                log_event(server.database, mac, 'offline',
                          f'Device became offline: {ip}', now)

        db.log_scan_run(server.database, started_at, now,
                        str(server.subnet or 'auto'), len(devices))
        server.last_scan = now
    finally:
        server.scanning = False
        server.scan_lock.release()


def scan_loop(server):
    while True:
        run_scan(server)
        time.sleep(server.interval)


class Handler(BaseHTTPRequestHandler):
    server: NetWatchServer

    def send_json(self, status, payload):
        data = json.dumps(payload).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == '/api/devices':
            devices = db.get_all_devices(self.server.database)
            devices.sort(key=lambda item: (
                0 if item['status'] == 'online' else 1,
                tuple(int(part) for part in item['ip'].split('.'))
                if item['ip'] and len(item['ip'].split('.')) == 4 else (999, 999, 999, 999),
            ))
            self.send_json(200, devices)
            return

        if path == '/api/events':
            self.send_json(200, db.get_recent_events(self.server.database, 50))
            return

        if path == '/api/status':
            devices = db.get_all_devices(self.server.database)
            subnet = self.server.subnet
            if subnet is None:
                from scanner import detect_subnet
                subnet = str(detect_subnet())
            self.send_json(200, {
                'subnet': subnet,
                'scanning': self.server.scanning,
                'last_scan': self.server.last_scan,
                'device_counts': {
                    'total': len(devices),
                    'online': sum(item['status'] == 'online' for item in devices),
                    'offline': sum(item['status'] == 'offline' for item in devices),
                },
            })
            return

        self.serve_static(path)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == '/api/scan':
            if not self.server.scanning:
                threading.Thread(target=run_scan, args=(self.server,), daemon=True).start()
            self.send_json(202, {'started': not self.server.scanning or True})
            return

        if path.startswith('/api/devices/'):
            mac = urllib.parse.unquote(path[len('/api/devices/') :])
            if not mac:
                self.send_json(400, {'error': 'MAC address required'})
                return
            try:
                length = int(self.headers.get('Content-Length', '0'))
                body = json.loads(self.rfile.read(length))
            except (json.JSONDecodeError, ValueError):
                self.send_json(400, {'error': 'Invalid JSON'})
                return

            db.update_device_label(
                self.server.database,
                mac,
                body.get('label', ''),
                1 if body.get('is_known') else 0,
            )
            self.send_json(200, {'updated': True})
            return

        self.send_json(404, {'error': 'Not found'})

    def serve_static(self, path):
        relative = urllib.parse.unquote(path).lstrip('/')
        if relative == '' or relative == '/':
            relative = 'index.html'

        candidate = os.path.abspath(os.path.join(WEB_DIR, relative))
        if os.path.commonpath((WEB_DIR, candidate)) != WEB_DIR:
            self.send_json(403, {'error': 'Forbidden'})
            return
        if not os.path.isfile(candidate):
            self.send_json(404, {'error': 'Not found'})
            return

        with open(candidate, 'rb') as file:
            data = file.read()
        content_type = 'application/octet-stream'
        if candidate.endswith('.html'):
            content_type = 'text/html; charset=utf-8'
        elif candidate.endswith('.css'):
            content_type = 'text/css; charset=utf-8'
        elif candidate.endswith('.js'):
            content_type = 'application/javascript; charset=utf-8'

        self.send_response(200)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format, *args):
        return


def main():
    parser = argparse.ArgumentParser(description='NetWatch-Lite server')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8080)
    parser.add_argument('--interval', type=int, default=60)
    parser.add_argument('--subnet')
    args = parser.parse_args()

    if args.interval < 1:
        parser.error('--interval must be at least 1 second')

    database = os.path.join(ROOT, 'netwatch.db')
    db.init_db(database)

    server = NetWatchServer((args.host, args.port), Handler,
                            database, args.interval, args.subnet)
    threading.Thread(target=scan_loop, args=(server,), daemon=True).start()

    print(f'NetWatch-Lite listening on http://{args.host}:{args.port}')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
