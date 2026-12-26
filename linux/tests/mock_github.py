# -*- coding: utf-8 -*-
"""Hamis GitHub API a frissítés teszteléséhez (releases/latest + letöltések, az egyik átirányítással)."""
import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn


class _Srv(ThreadingMixIn, HTTPServer):
    daemon_threads = True


class MockGithub:
    def __init__(self, version="9.9.9", payload=b"#!/bin/sh\necho fake appimage\n" * 2000, tamper=False, with_sums=True):
        self.version, self.payload, self.tamper, self.with_sums = version, payload, tamper, with_sums
        self.name = f"Mikrotik-Monitor-{version}-x86_64.AppImage"
        self.srv = None

    @property
    def api(self):
        return f"http://127.0.0.1:{self.srv.server_address[1]}/releases/latest"

    def start(self):
        me = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, body, ctype="application/octet-stream", extra=None):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                base = f"http://127.0.0.1:{me.srv.server_address[1]}"
                if self.path == "/releases/latest":
                    assets = [{"name": me.name, "browser_download_url": f"{base}/dl/{me.name}"},
                              {"name": f"Mikrotik-Monitor-{me.version}.apk", "browser_download_url": f"{base}/dl/x.apk"}]
                    if me.with_sums:
                        assets.append({"name": "SHA256SUMS.txt", "browser_download_url": f"{base}/dl/SHA256SUMS.txt"})
                    body = json.dumps({"tag_name": "v" + me.version, "body": "## Újdonságok\n- teszt kiadás",
                                       "html_url": base, "assets": assets}).encode()
                    self._send(200, body, "application/json")
                elif self.path == f"/dl/{me.name}":      # átirányítás, mint a valódi GitHub letöltéseknél
                    self._send(302, b"", extra={"Location": f"{base}/blob/{me.name}"})
                elif self.path == f"/blob/{me.name}":
                    self._send(200, me.payload)
                elif self.path == "/dl/SHA256SUMS.txt":
                    h = hashlib.sha256(me.payload).hexdigest()
                    if me.tamper:
                        h = "0" * 64
                    txt = f"{'1' * 64}  Mikrotik-Monitor-{me.version}.apk\n{h}  {me.name}\n"
                    self._send(200, txt.encode(), "text/plain")
                else:
                    self._send(404, b"")

        self.srv = _Srv(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        return self

    def stop(self):
        self.srv.shutdown()
