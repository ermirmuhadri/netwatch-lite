# NetWatch-Lite

NetWatch-Lite is a lightweight local network monitor for Linux. It uses Python 3 standard-library components and a dependency-free vanilla HTML/CSS/JavaScript frontend.

## Requirements

- Python 3
- Linux `ping` command
- Linux `ip` command

No pip dependencies are required.

## Run

Start the server from the repository root:

```bash
python3 backend/server.py
```

Open <http://127.0.0.1:8080>.

Optional arguments:

```bash
python3 backend/server.py --host 127.0.0.1 --port 8080 --interval 60 --subnet 192.168.1.0/24
```

The server stores data in `netwatch.db` in the repository root.

## API

- `GET /api/devices` — returns discovered devices
- `GET /api/events` — returns the latest 50 events
- `GET /api/status` — returns subnet and scan status
- `POST /api/scan` — starts an immediate background scan
- `POST /api/devices/<mac>` — updates `label` and `is_known`

## Database and scanner checks

```bash
python3 -m py_compile backend/db.py backend/scanner.py backend/server.py
python3 backend/db.py
python3 backend/scanner.py
```

The database sanity check uses a temporary SQLite file and removes it afterward. The scanner dry-run prints discovered devices without updating the database.
