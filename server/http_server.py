#!/usr/bin/env python3
"""
Minimal read-only HTTP server for the generated wallpapers.

Serves ONLY the output folder (paths.output_dir), so configuration, state
and secrets in the repository are never reachable over the network.

settings.yaml:
    http:
      port: 8080
      bind: '0.0.0.0'

Restrict access with the Windows firewall to your instrument PCs' subnet.
"""

import http.server
import os
import socketserver
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import load_settings  # noqa: E402


def main():
    settings = load_settings()
    directory = settings['paths']['output_dir']
    http_cfg = settings.get('http') or {}
    port = int(http_cfg.get('port', 8080))
    bind = str(http_cfg.get('bind', '0.0.0.0'))
    os.makedirs(directory, exist_ok=True)

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=directory, **kw)

        def list_directory(self, path):          # no directory listing
            self.send_error(403)
            return None

        def log_message(self, fmt, *args):      # log errors only
            if len(args) > 1 and str(args[1]) not in ('200', '304'):
                sys.stderr.write(f"[{self.log_date_time_string()}] {fmt % args}\n")

    socketserver.ThreadingTCPServer.allow_reuse_address = True
    with socketserver.ThreadingTCPServer((bind, port), Handler) as httpd:
        print(f"Serving {directory} on http://{bind}:{port}/")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
