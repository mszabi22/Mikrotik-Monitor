#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A monitor_core tesztjei: hamis RouterOS API és hamis SwOS (HTTP Digest) szerverrel."""
import hashlib
import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import monitor_core as core  # noqa: E402
from mock_github import MockGithub  # noqa: E402

API_PORT, HTTP_PORT = 18728, 18080
ROS_IP, SWOS_IP = "127.0.0.2", "127.0.0.3"
ROS_PASS, SWOS_PASS = "rospass", "swpass"

M_PRINTER, M_AP, M_PC = "AABBCC000001", "AABBCC000002", "AABBCC000003"
M_ROS_OWN, M_SWOS_OWN = "DEADBEEF0002", "DEADBEEF0001"


def pretty(h):
    return ":".join(h[i:i + 2] for i in range(0, 12, 2))


# ------------------------------------------------------------ hamis RouterOS API

ROS_DATA = {
    "/system/identity/print": [{"name": "CRS-Office"}],
    "/interface/print": [
        {"name": "ether1", "comment": "Uplink", "mac-address": pretty(M_ROS_OWN)},
        {"name": "ether2", "comment": "Nyomtato", "mac-address": pretty("DEADBEEF0010")},
        {"name": "bridge", "comment": "", "mac-address": pretty(M_ROS_OWN)},
    ],
    "/interface/bridge/host/print": [
        {"mac-address": pretty(M_PRINTER), "on-interface": "ether2", "vid": "1", "local": "false"},
        {"mac-address": pretty(M_AP), "on-interface": "ether1", "vid": "1", "local": "false"},
        {"mac-address": pretty(M_PC), "on-interface": "ether1", "vid": "20", "local": "false"},
        {"mac-address": pretty(M_ROS_OWN), "on-interface": "bridge", "vid": "1", "local": "true"},
    ],
    "/ip/neighbor/print": [{"interface": "ether1", "identity": "CSS-Main", "platform": "MikroTik",
                             "mac-address": pretty(M_SWOS_OWN), "address": "10.0.0.2"}],
    "/ip/arp/print": [{"address": "10.0.0.50", "mac-address": pretty(M_PRINTER), "comment": ""}],
    "/ip/dhcp-server/lease/print": [
        {"address": "10.0.0.50", "mac-address": pretty(M_PRINTER), "host-name": "hp-printer"},
        {"address": "10.0.0.77", "mac-address": pretty(M_PC), "host-name": "titkarsag-pc"},
    ],
}


def enc_word(w):
    b = w.encode()
    return core.RouterOsApi._enc_len(len(b)) + b


def enc_sentence(words):
    return b"".join(enc_word(w) for w in words) + b"\x00"


def serve_ros(srv):
    while True:
        try:
            conn, _ = srv.accept()
        except OSError:
            return
        threading.Thread(target=ros_client, args=(conn,), daemon=True).start()


def ros_client(conn):
    api = core.RouterOsApi("", 0, False, 3)
    api.sock = conn
    try:
        while True:
            words = api._read_sentence()
            cmd = words[0]
            if cmd == "/login":
                kv = dict((w[1:].split("=", 1) + [""])[:2] for w in words[1:] if w.startswith("="))
                if kv.get("name") == "admin" and kv.get("password") == ROS_PASS:
                    conn.sendall(enc_sentence(["!done"]))
                else:
                    conn.sendall(enc_sentence(["!trap", "=message=invalid user name or password (6)"]))
                    conn.sendall(enc_sentence(["!done"]))
            elif cmd in ROS_DATA:
                for row in ROS_DATA[cmd]:
                    conn.sendall(enc_sentence(["!re"] + [f"={k}={v}" for k, v in row.items()]))
                conn.sendall(enc_sentence(["!done"]))
            else:
                conn.sendall(enc_sentence(["!trap", "=message=no such command"]))
                conn.sendall(enc_sentence(["!done"]))
    except (ConnectionError, OSError):
        pass
    finally:
        conn.close()


# ------------------------------------------------------------ hamis SwOS (Digest)

def hx(s):
    return s.encode().hex()


NAMES = ["Port%d" % (i + 1) for i in range(24)]
NAMES[4] = "Titkarsag"
SWOS_PAGES = {
    "/!dhost.b": "[{adr:'%s',vid:0x0001,prt:0x04},{adr:'%s',vid:0x0001,prt:0x17},"
                 "{adr:'%s',vid:0x0001,prt:0x17},{adr:'%s',vid:0x0001,prt:0x17}]"
                 % (M_PC, M_PRINTER, M_AP, M_ROS_OWN),
    "/!link.b": "{en:0x00FFFFFF,nm:[%s]}" % ",".join("'%s'" % hx(n) for n in NAMES),
    "/!sys.b": "{id:'%s',mac:'%s',ver:'2.13'}" % (hx("CSS-Main"), M_SWOS_OWN),
}


class SwosHandler(BaseHTTPRequestHandler):
    realm, nonce = "SwOS", "0123456789abcdef"

    def log_message(self, *a):
        pass

    def _expected(self, params, method):
        md5 = lambda s: hashlib.md5(s.encode()).hexdigest()  # noqa
        ha1 = md5(f"admin:{self.realm}:{SWOS_PASS}")
        ha2 = md5(f"{method}:{params['uri']}")
        return md5(f"{ha1}:{params['nonce']}:{params['nc']}:{params['cnonce']}:{params['qop']}:{ha2}")

    def do_GET(self):
        auth = self.headers.get("Authorization", "")
        ok = False
        if auth.startswith("Digest "):
            import re
            params = {k: (a or b) for k, a, b in re.findall(r'(\w+)=(?:"([^"]*)"|([^,\s]*))', auth[7:])}
            ok = (params.get("username") == "admin" and params.get("uri") == self.path
                  and params.get("response") == self._expected(params, "GET"))
        if not ok:
            self.send_response(401)
            self.send_header("WWW-Authenticate", f'Digest realm="{self.realm}", nonce="{self.nonce}", qop="auth"')
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = SWOS_PAGES.get(self.path)
        if body is None:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        b = body.encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


class TServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True


class CoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ros = socket.socket()
        cls.ros.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        cls.ros.bind((ROS_IP, API_PORT))
        cls.ros.listen(8)
        threading.Thread(target=serve_ros, args=(cls.ros,), daemon=True).start()
        cls.http = TServer((SWOS_IP, HTTP_PORT), SwosHandler)
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()
        cls.s = core.Settings(apiPort=API_PORT, httpPort=HTTP_PORT, timeoutSec=3, debugRaw=True)
        cls.ros_dev = core.Device.new("ros", ROS_IP, user="admin", ownCreds=True)
        cls.swos_dev = core.Device.new("swos", SWOS_IP)
        cls.creds = {cls.ros_dev.id: ("admin", ROS_PASS), cls.swos_dev.id: ("admin", SWOS_PASS)}

    @classmethod
    def tearDownClass(cls):
        cls.ros.close()
        cls.http.shutdown()

    # --- alapok
    def test_len_roundtrip(self):
        for n in (0, 5, 127, 128, 300, 16383, 16384, 70000, 2097152, 5000000):
            a = core.RouterOsApi("", 0, False, 1)
            data = core.RouterOsApi._enc_len(n)
            pos = [0]

            def recv(k, data=data, pos=pos):
                r = data[pos[0]:pos[0] + k]
                pos[0] += k
                return r
            a._recv = recv
            self.assertEqual(a._read_len(), n)

    def test_mac(self):
        for t in ("aa:bb:cc:dd:ee:ff", "AA-BB-CC-DD-EE-FF", "aabb.ccdd.eeff", "0xAABBCCDDEEFF", " aabbccddeeff "):
            self.assertEqual(core.mac_normalize(t), "AABBCCDDEEFF")
        self.assertIsNone(core.mac_normalize("aa:bb:cc"))
        self.assertEqual(core.mac_pretty("AABBCCDDEEFF"), "AA:BB:CC:DD:EE:FF")

    def test_range(self):
        self.assertEqual(len(core.parse_range("192.168.1.0/24")), 254)
        self.assertEqual(core.parse_range("10.0.0.5-7"), ["10.0.0.5", "10.0.0.6", "10.0.0.7"])
        self.assertEqual(core.parse_range("10.0.0.5-10.0.0.6"), ["10.0.0.5", "10.0.0.6"])
        self.assertIsNone(core.parse_range("10.0.0.0/8"))
        self.assertIsNone(core.parse_range("nem ip"))

    def test_swos_parser(self):
        o = core.swos_objects("[{adr:'0a1b2c3d4e5f',vid:0x0014,prt:0x18}]")[0]
        self.assertEqual(core._int(o["prt"]), 24)
        self.assertEqual(core._unq(o["adr"]), "0a1b2c3d4e5f")
        self.assertEqual(core._hex_text(hx("Port1")), "Port1")

    # --- hálózati logika
    def test_search_endpoint_on_swos(self):
        res = core.search([self.ros_dev, self.swos_dev], M_PC, self.creds, self.s)
        by = {r.device.name: r for r in res}
        self.assertIsNone(by["swos"].error, by["swos"].error)
        sw_hit = by["swos"].hits[0]
        self.assertFalse(sw_hit.uplink)
        self.assertEqual(sw_hit.port, "Port 5 (Titkarsag)")
        self.assertEqual(by["swos"].identity, "CSS-Main")
        ros_hit = by["ros"].hits[0]
        self.assertTrue(ros_hit.uplink)  # szomszéd + másik switch MAC látszik a porton
        self.assertEqual(core.summarize(res), "CSS-Main – Port 5 (Titkarsag)")
        self.assertIn("dhost.b", by["swos"].raw)

    def test_search_endpoint_on_ros(self):
        res = core.search([self.ros_dev, self.swos_dev], M_PRINTER, self.creds, self.s)
        by = {r.device.name: r for r in res}
        self.assertFalse(by["ros"].hits[0].uplink)
        self.assertEqual(by["ros"].hits[0].port, "ether2 (Nyomtato)")
        self.assertTrue(by["swos"].hits[0].uplink)
        self.assertEqual(core.summarize(res), "CRS-Office – ether2 (Nyomtato)")

    def test_search_not_found(self):
        res = core.search([self.ros_dev, self.swos_dev], "112233445566", self.creds, self.s)
        self.assertEqual(core.summarize(res), "nem található")

    def test_individual_passwords(self):
        bad = dict(self.creds)
        bad[self.swos_dev.id] = ("admin", "rossz")
        res = core.search([self.ros_dev, self.swos_dev], M_PC, bad, self.s)
        by = {r.device.name: r for r in res}
        self.assertIn("Hibás felhasználónév", by["swos"].error)
        self.assertIsNone(by["ros"].error)
        bad2 = dict(self.creds)
        bad2[self.ros_dev.id] = ("admin", "rossz")
        res = core.search([self.ros_dev], M_PC, bad2, self.s)
        self.assertIn("invalid user name or password", res[0].error)

    def test_unreachable(self):
        d = core.Device.new("nincs", "127.0.0.9")
        res = core.search([d], M_PC, {d.id: ("admin", "x")}, self.s)
        self.assertTrue(res[0].error)

    def test_scan(self):
        out = core.scan([self.ros_dev, self.swos_dev], self.creds, self.s)
        self.assertEqual((out.errors, out.total), (0, 2))
        hosts = {h.mac: h for h in out.hosts}
        self.assertEqual(set(hosts), {M_PRINTER, M_AP, M_PC})  # a switchek saját MAC-jei nélkül
        self.assertEqual(hosts[M_PRINTER].ip, "10.0.0.50")
        self.assertEqual(hosts[M_PRINTER].name, "hp-printer")
        self.assertTrue(hosts[M_PRINTER].endpoint)
        self.assertIn("CRS-Office – ether2", hosts[M_PRINTER].location)
        self.assertEqual(hosts[M_PC].name, "titkarsag-pc")
        self.assertIn("CSS-Main – Port 5", hosts[M_PC].location)
        self.assertTrue(hosts[M_PC].endpoint)
        # IP szerint rendezve: ami IP nélküli, a végén
        self.assertEqual([h.mac for h in out.hosts][0], M_PRINTER)

    def test_range_scan(self):
        s = core.Settings(apiPort=API_PORT, httpPort=HTTP_PORT, scanTimeoutMs=500)
        found = {f.ip: f for f in core.range_scan(["127.0.0.2", "127.0.0.3", "127.0.0.9"], s)}
        self.assertEqual(set(found), {"127.0.0.2", "127.0.0.3"})  # a harmadik cím (127.0.0.9) nem válaszol
        self.assertIn("RouterOS", found["127.0.0.2"].info)
        self.assertIn("SwOS", found["127.0.0.3"].info)

    # --- frissítés (GitHub)
    def test_version_file_is_single_source(self):
        root = os.path.join(os.path.dirname(__file__), "..", "..", "VERSION")
        with open(root) as f:
            self.assertEqual(core.APP_VERSION, f.read().strip())

    def test_version_compare(self):
        self.assertTrue(core.is_newer("1.10.0", "1.9.9"))
        self.assertTrue(core.is_newer("v1.2.1", "1.2.0"))
        self.assertFalse(core.is_newer("v1.2.0", "1.2.0"))
        self.assertFalse(core.is_newer("1.1.9", "1.2.0"))
        self.assertTrue(core.is_newer("2.0", "1.9.9"))
        self.assertEqual(core.expected_sum("abc  a.apk\nDEF *b.AppImage\n", "b.AppImage"), "def")

    def _with_mock(self, **kw):
        m = MockGithub(**kw).start()
        os.environ["MONITOR_UPDATE_API"] = m.api
        self.addCleanup(lambda: (os.environ.pop("MONITOR_UPDATE_API", None), m.stop()))
        return m

    def test_update_check_and_verified_download(self):
        m = self._with_mock()
        info = core.check_latest()
        self.assertEqual(info.version, "9.9.9")
        self.assertTrue(core.is_newer(info.version, core.APP_VERSION))
        self.assertEqual(info.appimage_name(), m.name)
        with tempfile.TemporaryDirectory() as td:
            seen = []
            dest = core.download_verified(info, m.name, os.path.join(td, m.name), lambda d, t: seen.append((d, t)))
            self.assertEqual(open(dest, "rb").read(), m.payload)
            self.assertTrue(seen and seen[-1][0] == len(m.payload))
            self.assertEqual(os.listdir(td), [m.name])  # nem marad .part fájl

    def test_update_rejects_tampered_or_unverifiable(self):
        m = self._with_mock(tamper=True)
        info = core.check_latest()
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(core.ApiError) as c:
                core.download_verified(info, m.name, os.path.join(td, m.name))
            self.assertIn("nem egyezik", str(c.exception))
            self.assertEqual(os.listdir(td), [])
        m2 = self._with_mock(with_sums=False)
        info = core.check_latest()
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(core.ApiError) as c:
                core.download_verified(info, m2.name, os.path.join(td, m2.name))
            self.assertIn("SHA256SUMS", str(c.exception))

    def test_update_no_release(self):
        os.environ["MONITOR_UPDATE_API"] = "http://127.0.0.1:1/nincs"
        try:
            with self.assertRaises(core.ApiError):
                core.check_latest(timeout=2)
        finally:
            del os.environ["MONITOR_UPDATE_API"]

    # --- tároló
    def test_legacy_config_migration(self):
        with tempfile.TemporaryDirectory() as home:
            old = os.path.join(home, "android.Monitor")
            os.makedirs(old)
            with open(os.path.join(old, "config.json"), "w") as f:
                json.dump({"devices": [{"id": "1", "name": "x", "ip": "1.2.3.4"}], "groups": []}, f)
            os.environ["XDG_CONFIG_HOME"] = home
            try:
                st = core.ConfigStore()
            finally:
                del os.environ["XDG_CONFIG_HOME"]
            self.assertTrue(st.dir.endswith("mikrotik-monitor"))
            self.assertEqual(st.devices[0].ip, "1.2.3.4")
            self.assertTrue(os.path.exists(os.path.join(old, "config.json")))

    def test_store_and_import(self):
        with tempfile.TemporaryDirectory() as td:
            st = core.ConfigStore(td)
            d = core.Device.new("sw", "10.0.0.2", group="Pécs", ownCreds=True, user="u")
            st.devices.append(d)
            st.groups.append("Pécs")
            st.add_history("AABBCC000001", "x – Port 1")
            st.add_history("AABBCC000002", "nem található")
            st.add_history("AABBCC000001", "y – Port 2")  # ugyanaz a MAC: előre kerül, nincs duplikátum
            st.save()
            st.secrets.set("pw_" + d.id, "titok")
            st2 = core.ConfigStore(td)
            self.assertEqual([h.mac for h in st2.history], ["AABBCC000001", "AABBCC000002"])
            self.assertEqual(st2.history[0].summary, "y – Port 2")
            self.assertEqual(st2.devices[0].user, "u")
            self.assertEqual(st2.secrets.get("pw_" + d.id), "titok")
            exported = st2.export_json()
            self.assertNotIn("titok", exported)
            st2.delete_history(st2.history[0].id)
            self.assertEqual(len(st2.history), 1)
            st2.secrets.delete("pw_" + d.id)
            self.assertIsNone(st2.secrets.get("pw_" + d.id))
            mode = oct(os.stat(os.path.join(td, "secrets.json")).st_mode & 0o777)
            self.assertEqual(mode, "0o600")
            android = {"app": "android.Monitor", "version": 1, "groups": ["A"],
                       "devices": [{"id": "1", "name": "x", "ip": "1.2.3.4", "type": "SWOS", "group": "A",
                                    "mac": "", "model": "", "ownCreds": False, "user": ""}],
                       "settings": {"theme": 2, "apiPort": 8728, "httpPort": 8080, "foo": 1}}
            st2.import_json(json.dumps(android))
            self.assertEqual((st2.devices[0].type, st2.settings.httpPort), ("SWOS", 8080))


if __name__ == "__main__":
    unittest.main(verbosity=2)
