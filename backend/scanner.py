import concurrent.futures
import ipaddress
import socket
import subprocess

PORTS = (22, 53, 80, 443, 554, 8080, 8443)


def detect_subnet(subnet_override=None):
    if subnet_override:
        network = ipaddress.ip_network(subnet_override, strict=False)
        if network.version != 4:
            raise ValueError('Subnet override must be IPv4')
        return network

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(('8.8.8.8', 80))
        local_ip = sock.getsockname()[0]
    finally:
        sock.close()

    return ipaddress.ip_network(f'{local_ip}/24', strict=False)


def _ping(ip):
    try:
        result = subprocess.run(
            ['ping', '-c', '1', '-W', '1', ip],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=2,
            check=False,
        )
        return ip if result.returncode == 0 else None
    except (subprocess.SubprocessError, OSError):
        return None


def get_neighbors():
    try:
        result = subprocess.run(
            ['ip', 'neigh', 'show'],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=3,
            check=False,
        )
    except (subprocess.SubprocessError, OSError):
        return {}

    neighbors = {}
    for line in result.stdout.splitlines():
        fields = line.split()
        if len(fields) < 5:
            continue
        ip = fields[0]
        if any(state in fields for state in ('FAILED', 'INCOMPLETE')):
            continue
        try:
            mac_index = fields.index('lladdr') + 1
            mac = fields[mac_index]
            neighbors[ip] = mac.upper()
        except (ValueError, IndexError):
            continue
    return neighbors


def resolve_hostname(ip):
    try:
        return socket.gethostbyaddr(ip)[0]
    except (socket.herror, socket.gaierror, socket.timeout, OSError):
        return ip


def check_ports(ip):
    open_ports = []
    for port in PORTS:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(0.3)
        try:
            if sock.connect_ex((ip, port)) == 0:
                open_ports.append(port)
        except OSError:
            pass
        finally:
            sock.close()
    return open_ports


def scan(subnet_override=None):
    network = detect_subnet(subnet_override)
    hosts = [str(ip) for ip in network.hosts()]

    live_ips = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=40) as executor:
        for result in executor.map(_ping, hosts):
            if result:
                live_ips.append(result)

    neighbors = get_neighbors()
    devices = []
    for ip in live_ips:
        mac = neighbors.get(ip)
        if not mac:
            continue
        devices.append({
            'ip': ip,
            'mac': mac,
            'hostname': resolve_hostname(ip),
            'open_ports': check_ports(ip),
        })
    return devices


if __name__ == '__main__':
    network = detect_subnet()
    print(f'Detected subnet: {network}')
    devices = scan(str(network))
    for device in devices:
        print(device)
