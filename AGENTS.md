# NetWatch-Lite Repository Rules

- Project: NetWatch-Lite, a lightweight local network monitor for Linux.
- Backend: Python 3 standard library only (sqlite3, subprocess, socket, threading, http.server, json, ipaddress). Zero pip dependencies.
- Frontend: Separate web/index.html, web/app.css, and web/app.js files. Pure Vanilla HTML/CSS/JS—no frameworks, no build tools, no CDNs.
- Aesthetic: Dark mode using #0f172a (background), #1e293b (cards/surfaces), #2563eb (primary accent), clean sans-serif system font stack.
- Security: Bind HTTP server to 127.0.0.1 by default. Never use shell=True in subprocess calls. Use parameterized SQLite queries only.
- Scope: Keep each change minimal and bounded. Do not add features outside the prompt. Always print a short verification command after editing.
