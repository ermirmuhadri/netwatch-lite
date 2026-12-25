import sqlite3
import os

DEFAULT_DB = './netwatch.db'


def init_db(db_path=DEFAULT_DB):
    """Create the database schema and return a sqlite3 connection."""
    parent = os.path.dirname(os.path.abspath(db_path))
    os.makedirs(parent, exist_ok=True)

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    conn.execute('PRAGMA journal_mode = WAL')
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS devices (
            mac TEXT PRIMARY KEY,
            ip TEXT,
            hostname TEXT,
            first_seen TEXT,
            last_seen TEXT,
            status TEXT,
            open_ports TEXT,
            is_known INTEGER DEFAULT 0,
            label TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS scan_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            started_at TEXT,
            finished_at TEXT,
            subnet TEXT,
            devices_found INTEGER
        );

        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            mac TEXT,
            event_type TEXT,
            message TEXT,
            created_at TEXT
        );
    ''')
    conn.commit()
    return conn


def upsert_device(db_path, mac, ip=None, hostname=None, first_seen=None,
                  last_seen=None, status='online', open_ports=None):
    with sqlite3.connect(db_path) as conn:
        conn.execute('PRAGMA foreign_keys = ON')
        conn.execute('''
            INSERT INTO devices
                (mac, ip, hostname, first_seen, last_seen, status, open_ports)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(mac) DO UPDATE SET
                ip = excluded.ip,
                hostname = excluded.hostname,
                last_seen = excluded.last_seen,
                status = excluded.status,
                open_ports = excluded.open_ports
        ''', (mac, ip, hostname, first_seen, last_seen, status, open_ports))


def mark_missing_offline(db_path, seen_macs, timestamp):
    placeholders = ','.join('?' for _ in seen_macs)
    params = [timestamp]
    with sqlite3.connect(db_path) as conn:
        conn.execute('PRAGMA foreign_keys = ON')
        if seen_macs:
            conn.execute(
                f'UPDATE devices SET status = ? WHERE mac NOT IN ({placeholders})',
                [timestamp, *seen_macs]
            )
        else:
            conn.execute('UPDATE devices SET status = ? WHERE status != ?',
                         ('offline', timestamp))


def get_all_devices(db_path=DEFAULT_DB):
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys = ON')
        rows = conn.execute('SELECT * FROM devices').fetchall()
        return [dict(row) for row in rows]


def get_recent_events(db_path=DEFAULT_DB, limit=50):
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys = ON')
        rows = conn.execute(
            'SELECT * FROM events ORDER BY id DESC LIMIT ?', (limit,)
        ).fetchall()
        return [dict(row) for row in rows]


def update_device_label(db_path, mac, label, is_known):
    with sqlite3.connect(db_path) as conn:
        conn.execute('PRAGMA foreign_keys = ON')
        conn.execute(
            'UPDATE devices SET label = ?, is_known = ? WHERE mac = ?',
            (label, is_known, mac)
        )


def log_scan_run(db_path, started_at=None, finished_at=None,
                 subnet=None, devices_found=None):
    with sqlite3.connect(db_path) as conn:
        conn.execute('PRAGMA foreign_keys = ON')
        cursor = conn.execute('''
            INSERT INTO scan_runs (started_at, finished_at, subnet, devices_found)
            VALUES (?, ?, ?, ?)
        ''', (started_at, finished_at, subnet, devices_found))
        return cursor.lastrowid


if __name__ == '__main__':
    import tempfile

    fd, temp_path = tempfile.mkstemp(prefix='netwatch-', suffix='.db')
    os.close(fd)

    try:
        conn = init_db(temp_path)
        conn.close()

        upsert_device(
            temp_path,
            mac='AA:BB:CC:DD:EE:FF',
            ip='192.168.1.10',
            hostname='test-host',
            first_seen='2026-01-01T00:00:00Z',
            last_seen='2026-01-01T00:00:00Z',
            status='online',
            open_ports='[]',
        )
        devices = get_all_devices(temp_path)
        assert devices and devices[0]['mac'] == 'AA:BB:CC:DD:EE:FF'
        print('Sanity check passed:', devices[0])
    finally:
        for path in (temp_path, temp_path + '-wal', temp_path + '-shm'):
            if os.path.exists(path):
                os.remove(path)
