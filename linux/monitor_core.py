#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Mikrotik Monitor – közös logika az asztali (Linux) verzióhoz.

RouterOS API kliens, SwOS (HTTP Digest) kliens, MNDP és IP-tartomány felderítés,
MAC keresés, hálózati scan, valamint a beállítások/előzmények/jelszavak tárolása.
Nincs benne GTK, így külön is tesztelhető.
"""
import base64
import fcntl
import hashlib
import http.client
import json
import os
import re
import secrets as _secrets
import shutil
import socket
import ssl
import struct
import threading
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, fields
from typing import Callable, Dict, List, Optional, Set, Tuple

APP_NAME = "Mikrotik Monitor"
CONFIG_DIR = "mikrotik-monitor"
LEGACY_CONFIG_DIR = "android.Monitor"  # 1.0-s verzió beállításai
APP_ID = "hu.sleepy.monitor"


def _read_version() -> str:
    """A verzió egyetlen forrása a VERSION fájl (a forrásfában a gyökérben, az AppImage-ben a program mellett)."""
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (os.path.join(here, "VERSION"), os.path.join(here, "..", "VERSION")):
        try:
            with open(p, "r", encoding="utf-8") as f:
                v = f.read().strip()
            if v:
                return v
        except OSError:
            pass
    return "0.0.0"


APP_VERSION = _read_version()
UPDATE_REPO = "mszabi22/Mikrotik-Monitor"
GITHUB_URL = "https://github.com/mszabi22/Mikrotik-Monitor"
DEFAULT_GROUP = "Általános"
MAX_HISTORY = 50

TYPES = ("AUTO", "ROUTEROS", "SWOS")
TYPE_LABELS = {"AUTO": "Automatikus", "ROUTEROS": "RouterOS", "SWOS": "SwOS"}


class ApiError(Exception):
    pass


# ----------------------------------------------------------------- MAC

_HEX = set("0123456789abcdefABCDEF")


def mac_normalize(text: str) -> Optional[str]:
    """Bármilyen formátumból 12 jegyű, nagybetűs hex; érvénytelen esetén None."""
    t = (text or "").strip()
    if t.lower().startswith("0x"):
        t = t[2:]
    h = "".join(c for c in t if c in _HEX).upper()
    return h if len(h) == 12 else None


def mac_pretty(h: str) -> str:
    return ":".join(h[i:i + 2] for i in range(0, len(h), 2))


# ----------------------------------------------------------------- modellek

@dataclass
class Device:
    id: str
    name: str
    ip: str
    type: str = "AUTO"
    group: str = DEFAULT_GROUP
    mac: str = ""
    model: str = ""
    ownCreds: bool = False
    user: str = ""

    @staticmethod
    def new(name: str, ip: str, **kw) -> "Device":
        return Device(id=str(uuid.uuid4()), name=name or ip, ip=ip, **kw)

    def to_json(self) -> dict:
        return {"id": self.id, "name": self.name, "ip": self.ip, "type": self.type,
                "group": self.group, "mac": self.mac, "model": self.model,
                "ownCreds": self.ownCreds, "user": self.user}

    @staticmethod
    def from_json(o: dict) -> "Device":
        t = o.get("type", "AUTO")
        return Device(id=o["id"], name=o.get("name", "") or o["ip"], ip=o["ip"],
                      type=t if t in TYPES else "AUTO",
                      group=(o.get("group") or DEFAULT_GROUP),
                      mac=o.get("mac", ""), model=o.get("model", ""),
                      ownCreds=bool(o.get("ownCreds", False)), user=o.get("user", ""))


@dataclass
class Settings:
    theme: int = 0
    apiPort: int = 8728
    useTls: bool = False
    tlsPort: int = 8729
    httpPort: int = 80
    timeoutSec: int = 6
    uplinkThreshold: int = 8
    swosOneBased: bool = False
    debugRaw: bool = False
    scanTimeoutMs: int = 1200

    @property
    def effective_api_port(self) -> int:
        return self.tlsPort if self.useTls else self.apiPort

    def to_json(self) -> dict:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    @staticmethod
    def from_json(o: dict) -> "Settings":
        s = Settings()
        for f in fields(s):
            if f.name in o:
                try:
                    setattr(s, f.name, type(getattr(s, f.name))(o[f.name]))
                except (TypeError, ValueError):
                    pass
        return s


@dataclass
class HostEntry:
    mac: str
    port: str
    vlan: str = ""
    local: bool = False


@dataclass
class NetInfo:
    ip: str = ""
    name: str = ""


@dataclass
class Snapshot:
    identity: str
    own_macs: Set[str]
    entries: List[HostEntry]
    port_labels: Dict[str, str]
    neighbor_ports: Dict[str, str]
    raw: Optional[str] = None
    net_info: Dict[str, NetInfo] = field(default_factory=dict)


@dataclass
class Hit:
    port: str
    vlan: str
    mac_count: int
    uplink: bool
    self_: bool
    reasons: List[str]


@dataclass
class DeviceResult:
    device: Device
    hits: List[Hit]
    error: Optional[str]
    identity: Optional[str]
    raw: Optional[str]
    table_size: int


@dataclass
class Found:
    ip: str
    name: str
    mac: str = ""
    model: str = ""
    info: str = ""


@dataclass
class NetHost:
    mac: str
    ip: str
    name: str
    location: str
    endpoint: bool


@dataclass
class ScanOutcome:
    hosts: List[NetHost]
    errors: int
    total: int


# ----------------------------------------------------------------- RouterOS API

class RouterOsApi:
    """Minimális RouterOS API kliens (6.43+ bejelentkezés)."""

    def __init__(self, host: str, port: int, tls: bool, timeout: float):
        self.host, self.port, self.tls, self.timeout = host, port, tls, timeout
        self.sock: Optional[socket.socket] = None

    def connect(self):
        s = socket.create_connection((self.host, self.port), self.timeout)
        s.settimeout(self.timeout)
        if self.tls:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            try:
                s = ctx.wrap_socket(s)
            except ssl.SSLError:
                # tanúsítvány nélküli (anonymous DH) api-ssl: régi titkosítók engedélyezése
                try:
                    s.close()
                except OSError:
                    pass
                s = socket.create_connection((self.host, self.port), self.timeout)
                s.settimeout(self.timeout)
                ctx.set_ciphers("ALL:@SECLEVEL=0")
                s = ctx.wrap_socket(s)
        self.sock = s

    def close(self):
        try:
            if self.sock:
                self.sock.close()
        except OSError:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    def login(self, user: str, password: str):
        r = self.command("/login", "=name=" + user, "=password=" + password)
        if any("ret" in row for row in r):
            raise ApiError("A RouterOS verziója túl régi (6.43 alatti), ez nem támogatott")

    def command(self, cmd: str, *args: str) -> List[Dict[str, str]]:
        out = bytearray()
        for w in (cmd,) + args:
            b = w.encode("utf-8")
            out += self._enc_len(len(b)) + b
        out += b"\x00"
        self.sock.sendall(bytes(out))
        rows: List[Dict[str, str]] = []
        trap = None
        while True:
            sentence = self._read_sentence()
            if not sentence:
                continue
            typ = sentence[0]
            attrs: Dict[str, str] = {}
            for w in sentence[1:]:
                if w.startswith("="):
                    i = w.find("=", 1)
                    if i > 0:
                        attrs[w[1:i]] = w[i + 1:]
                    else:
                        attrs[w[1:]] = ""
            if typ == "!re":
                rows.append(attrs)
            elif typ == "!trap":
                trap = attrs.get("message", "ismeretlen hiba")
            elif typ == "!fatal":
                raise ApiError(sentence[1] if len(sentence) > 1 else "a switch megszakította a kapcsolatot")
            elif typ == "!done":
                if trap is not None:
                    raise ApiError(trap)
                if attrs:
                    rows.append(attrs)
                return rows

    @staticmethod
    def _enc_len(n: int) -> bytes:
        if n < 0x80:
            return bytes([n])
        if n < 0x4000:
            return (n | 0x8000).to_bytes(2, "big")
        if n < 0x200000:
            return (n | 0xC00000).to_bytes(3, "big")
        if n < 0x10000000:
            return (n | 0xE0000000).to_bytes(4, "big")
        return b"\xf0" + n.to_bytes(4, "big")

    def _recv(self, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("A kapcsolat megszakadt")
            buf += chunk
        return bytes(buf)

    def _read_len(self) -> int:
        b = self._recv(1)[0]
        if b & 0x80 == 0:
            return b
        if b & 0xC0 == 0x80:
            return ((b & 0x3F) << 8) | self._recv(1)[0]
        if b & 0xE0 == 0xC0:
            r = self._recv(2)
            return ((b & 0x1F) << 16) | (r[0] << 8) | r[1]
        if b & 0xF0 == 0xE0:
            r = self._recv(3)
            return ((b & 0x0F) << 24) | (r[0] << 16) | (r[1] << 8) | r[2]
        return int.from_bytes(self._recv(4), "big")

    def _read_sentence(self) -> List[str]:
        words = []
        while True:
            n = self._read_len()
            if n == 0:
                return words
            words.append(self._recv(n).decode("utf-8", "replace"))


# ----------------------------------------------------------------- SwOS

def _digest_header(user: str, password: str, method: str, uri: str, www: str) -> Optional[str]:
    m = re.match(r"\s*digest\s+(.*)", www, re.I | re.S)
    if not m:
        return None
    p = {k.lower(): (a or b) for k, a, b in re.findall(r'(\w+)\s*=\s*(?:"([^"]*)"|([^,\s]*))', m.group(1))}
    realm, nonce = p.get("realm"), p.get("nonce")
    if realm is None or nonce is None:
        return None
    qop = next((q.strip() for q in p.get("qop", "").split(",") if q.strip() == "auth"), None)

    def md5(s: str) -> str:
        return hashlib.md5(s.encode("utf-8")).hexdigest()

    ha1 = md5(f"{user}:{realm}:{password}")
    ha2 = md5(f"{method}:{uri}")
    nc, cnonce = "00000001", _secrets.token_hex(8)
    resp = md5(f"{ha1}:{nonce}:{nc}:{cnonce}:{qop}:{ha2}") if qop else md5(f"{ha1}:{nonce}:{ha2}")
    h = f'Digest username="{user}", realm="{realm}", nonce="{nonce}", uri="{uri}", response="{resp}"'
    if p.get("algorithm"):
        h += f", algorithm={p['algorithm']}"
    if qop:
        h += f', qop={qop}, nc={nc}, cnonce="{cnonce}"'
    if p.get("opaque"):
        h += f', opaque="{p["opaque"]}"'
    return h


def swos_get(ip: str, port: int, user: str, password: str, paths: List[str], timeout: float) -> str:
    last = "nincs válasz"
    for path in paths:
        conn = http.client.HTTPConnection(ip, port, timeout=timeout)
        try:
            conn.request("GET", path)
            r = conn.getresponse()
            body = r.read()
            if r.status == 401:
                www = r.getheader("WWW-Authenticate", "") or ""
                auth = _digest_header(user, password, "GET", path, www)
                if auth is None:
                    raise ApiError("A SwOS nem támogatott hitelesítést kért")
                conn.close()
                conn = http.client.HTTPConnection(ip, port, timeout=timeout)
                conn.request("GET", path, headers={"Authorization": auth})
                r = conn.getresponse()
                body = r.read()
                if r.status == 401:
                    raise ApiError("Hibás felhasználónév vagy jelszó (SwOS)")
            if 200 <= r.status < 300 and body.strip():
                return body.decode("latin-1")
            last = f"HTTP {r.status}" if not (200 <= r.status < 300) else "üres válasz"
        finally:
            conn.close()
    raise ApiError("SwOS: " + last)


_KV = re.compile(r"(\w+):(\[[^\]]*\]|'[^']*'|0x[0-9a-fA-F]+|-?\d+)")
_OBJ = re.compile(r"\{[^{}]*\}")


def swos_objects(text: str) -> List[Dict[str, str]]:
    return [dict(_KV.findall(m.group())) for m in _OBJ.finditer(text)]


def _unq(v: Optional[str]) -> str:
    v = (v or "").strip()
    return v[1:-1] if len(v) >= 2 and v[0] == "'" and v[-1] == "'" else v


def _int(v: Optional[str]) -> Optional[int]:
    v = (v or "").strip()
    try:
        return int(v[2:], 16) if v.lower().startswith("0x") else int(v)
    except ValueError:
        return None


def _hex_text(h: str) -> str:
    return "".join(chr(int(h[i:i + 2], 16)) for i in range(0, len(h) - 1, 2) if re.fullmatch(r"[0-9a-fA-F]{2}", h[i:i + 2]))


def _str_array(v: Optional[str]) -> List[str]:
    return re.findall(r"'([^']*)'", v or "")


# ----------------------------------------------------------------- snapshotok

def port_open(ip: str, port: int, timeout: float) -> bool:
    try:
        with socket.create_connection((ip, port), timeout):
            return True
    except OSError:
        return False


def snapshot(d: Device, user: str, password: str, s: Settings) -> Snapshot:
    timeout = float(s.timeoutSec)
    if d.type == "ROUTEROS":
        return _ros_snapshot(d, user, password, s)
    if d.type == "SWOS":
        return _swos_snapshot(d, user, password, s)
    if port_open(d.ip, s.effective_api_port, min(timeout, 2.5)):
        return _ros_snapshot(d, user, password, s)
    try:
        return _swos_snapshot(d, user, password, s)
    except ApiError:
        raise
    except Exception:
        raise ApiError(f"Az API port ({s.effective_api_port}) zárt, és a SwOS web felület ({s.httpPort}) sem válaszol. "
                       "RouterOS-en engedélyezd: /ip service enable api")


def _ros_snapshot(d: Device, user: str, password: str, s: Settings) -> Snapshot:
    with RouterOsApi(d.ip, s.effective_api_port, s.useTls, float(s.timeoutSec)) as api:
        api.connect()
        api.login(user, password)
        ident_rows = api.command("/system/identity/print")
        identity = (ident_rows[0].get("name") if ident_rows else None) or d.name
        ifaces = api.command("/interface/print", "=.proplist=name,comment,mac-address")
        hosts = api.command("/interface/bridge/host/print",
                            "=.proplist=mac-address,on-interface,vid,local,bridge")

        def optional(cmd, *a):
            try:
                return api.command(cmd, *a)
            except Exception:
                return []

        nbrs = optional("/ip/neighbor/print", "=.proplist=interface,identity,platform,mac-address,address")
        arp = optional("/ip/arp/print", "=.proplist=address,mac-address,comment")
        leases = optional("/ip/dhcp-server/lease/print", "=.proplist=address,mac-address,host-name,comment")

    labels: Dict[str, str] = {}
    own: Set[str] = set()
    for i in ifaces:
        name = i.get("name")
        if not name:
            continue
        c = i.get("comment", "")
        labels[name] = name if not c.strip() else f"{name} ({c})"
        m = mac_normalize(i.get("mac-address", ""))
        if m:
            own.add(m)
    entries = []
    for h in hosts:
        m = mac_normalize(h.get("mac-address", ""))
        if m:
            entries.append(HostEntry(m, h.get("on-interface", ""), h.get("vid", ""), h.get("local") == "true"))
    nbr_ports: Dict[str, str] = {}
    for n in nbrs:
        who = (n.get("identity") or "").strip() or (n.get("platform") or "").strip() or n.get("address") or "ismeretlen"
        for t in re.split(r"[,/]", n.get("interface", "")):
            t = t.strip()
            if t:
                nbr_ports[t] = who

    info: Dict[str, NetInfo] = {}

    def put(mac_raw, ip, name):
        m = mac_normalize(mac_raw or "")
        if not m:
            return
        old = info.get(m) or NetInfo()
        info[m] = NetInfo(old.ip or (ip or ""), old.name or (name or ""))

    for l in leases:
        put(l.get("mac-address"), l.get("address"), (l.get("host-name") or "").strip() or l.get("comment"))
    for a in arp:
        put(a.get("mac-address"), a.get("address"), a.get("comment"))
    for n in nbrs:
        addr = n.get("address4") or n.get("address") or ""
        ip = next((x for x in addr.split(",") if "." in x and ":" not in x), "")
        put(n.get("mac-address"), ip, n.get("identity"))
    return Snapshot(identity, own, entries, labels, nbr_ports, None, info)


def _swos_snapshot(d: Device, user: str, password: str, s: Settings) -> Snapshot:
    t = float(s.timeoutSec)
    dhost = swos_get(d.ip, s.httpPort, user, password, ["/!dhost.b", "/dhost.b"], t)

    def opt(paths):
        try:
            return swos_get(d.ip, s.httpPort, user, password, paths, t)
        except Exception:
            return None

    link = opt(["/!link.b", "/link.b"])
    sys_ = opt(["/!sys.b", "/sys.b"])

    names: List[str] = []
    if link:
        objs = swos_objects(link)
        if objs and "nm" in objs[0]:
            names = [_hex_text(h) for h in _str_array(objs[0]["nm"])]
    identity = d.name
    own: Set[str] = set()
    if sys_:
        objs = swos_objects(sys_)
        if objs:
            o = objs[0]
            if "id" in o:
                identity = _hex_text(_unq(o["id"])) or d.name
            if "mac" in o:
                m = mac_normalize(_unq(o["mac"]))
                if m:
                    own.add(m)
    labels: Dict[str, str] = {}
    entries: List[HostEntry] = []
    for o in swos_objects(dhost):
        mac = mac_normalize(_unq(o.get("adr")))
        prt = _int(o.get("prt"))
        if mac is None or prt is None:
            continue
        idx = prt - 1 if s.swosOneBased else prt
        if idx < 0:
            continue
        key = f"p{idx}"
        nm = names[idx] if idx < len(names) else ""
        num = idx + 1
        labels[key] = f"Port {num}" if (not nm.strip() or nm.lower() == f"port{num}") else f"Port {num} ({nm})"
        vid = _int(o.get("vid"))
        entries.append(HostEntry(mac, key, "" if vid is None else str(vid)))
    raw = None
    if s.debugRaw:
        raw = f"dhost.b:\n{dhost[:2500]}\n\nlink.b:\n{(link or '')[:1500]}\n\nsys.b:\n{(sys_ or '')[:800]}"
    return Snapshot(identity, own, entries, labels, {}, raw)


# ----------------------------------------------------------------- keresés / scan

class Classifier:
    def __init__(self, snap: Snapshot, known: Set[str], threshold: int):
        self.snap, self.threshold = snap, threshold
        self.by_port: Dict[str, List[HostEntry]] = {}
        for e in snap.entries:
            if not e.local:
                self.by_port.setdefault(e.port, []).append(e)
        self.other_switch_macs = known - snap.own_macs

    def count(self, port: str) -> int:
        return len(self.by_port.get(port, []))

    def reasons(self, e: HostEntry) -> List[str]:
        r = []
        nb = self.snap.neighbor_ports.get(e.port)
        if nb:
            r.append(f"szomszéd eszköz: {nb}")
        on_port = self.by_port.get(e.port, [])
        if any(x.mac in self.other_switch_macs for x in on_port):
            r.append("a porton másik switch MAC címe is látszik")
        if len(on_port) >= self.threshold:
            r.append(f"{len(on_port)} MAC cím a porton")
        return r


Creds = Dict[str, Tuple[str, str]]
Progress = Optional[Callable[[int, int], None]]


def collect(devices: List[Device], creds: Creds, s: Settings, progress: Progress = None):
    """Párhuzamos lekérdezés: [(Device, Snapshot | Exception)]"""
    done = [0]
    lock = threading.Lock()

    def one(d: Device):
        u, p = creds.get(d.id, ("", ""))
        try:
            r = snapshot(d, u, p, s)
        except Exception as e:  # noqa
            r = e
        with lock:
            done[0] += 1
            n = done[0]
        if progress:
            progress(n, len(devices))
        return d, r

    with ThreadPoolExecutor(max_workers=6) as ex:
        return list(ex.map(one, devices))


def _known(devices, snaps) -> Set[str]:
    known = {d.mac for d in devices if d.mac}
    for _, r in snaps:
        if isinstance(r, Snapshot):
            known |= r.own_macs
    return known


def friendly(e: BaseException) -> str:
    if isinstance(e, ApiError):
        return str(e)
    if isinstance(e, (socket.timeout, TimeoutError)):
        return "Időtúllépés – az eszköz nem elérhető (VPN?)"
    if isinstance(e, ConnectionRefusedError):
        return "Kapcsolat elutasítva – a szolgáltatás nincs engedélyezve vagy tűzfal tiltja"
    if isinstance(e, socket.gaierror):
        return "Ismeretlen cím"
    if isinstance(e, OSError) and e.errno in (101, 113):
        return "Nincs útvonal az eszközhöz (VPN?)"
    return str(e) or e.__class__.__name__


def _evaluate(d: Device, snap: Snapshot, target: str, known: Set[str], threshold: int) -> DeviceResult:
    cl = Classifier(snap, known, threshold)
    hits = []
    for e in snap.entries:
        if e.mac != target:
            continue
        if e.local:
            hits.append(Hit("saját cím", e.vlan, 0, False, True, []))
            continue
        reasons = cl.reasons(e)
        hits.append(Hit(snap.port_labels.get(e.port, e.port), e.vlan, cl.count(e.port), bool(reasons), False, reasons))
    hits.sort(key=lambda h: h.uplink)
    return DeviceResult(d, hits, None, snap.identity, snap.raw, len(snap.entries))


def search(devices: List[Device], mac: str, creds: Creds, s: Settings, progress: Progress = None) -> List[DeviceResult]:
    snaps = collect(devices, creds, s, progress)
    known = _known(devices, snaps)
    out = []
    for d, r in snaps:
        if isinstance(r, Snapshot):
            out.append(_evaluate(d, r, mac, known, s.uplinkThreshold))
        else:
            out.append(DeviceResult(d, [], friendly(r), None, None, 0))
    return out


def summarize(results: List[DeviceResult]) -> str:
    for r in results:
        for h in r.hits:
            if not h.uplink and not h.self_:
                return f"{r.identity or r.device.name} – {h.port}"
    if any(r.hits for r in results):
        return "csak uplinken látszik"
    if results and all(r.error for r in results):
        return "nem volt elérhető eszköz"
    return "nem található"


def _ip_key(ip: str):
    p = ip.split(".")
    try:
        if len(p) == 4:
            return (0, tuple(int(x) for x in p))
    except ValueError:
        pass
    return (1, (0, 0, 0, 0))


def scan(devices: List[Device], creds: Creds, s: Settings, progress: Progress = None) -> ScanOutcome:
    snaps = collect(devices, creds, s, progress)
    known = _known(devices, snaps)
    info: Dict[str, NetInfo] = {}
    for _, r in snaps:
        if isinstance(r, Snapshot):
            for m, n in r.net_info.items():
                o = info.get(m) or NetInfo()
                info[m] = NetInfo(o.ip or n.ip, o.name or n.name)
    best: Dict[str, Tuple[str, bool]] = {}
    for d, r in snaps:
        if not isinstance(r, Snapshot):
            continue
        cl = Classifier(r, known, s.uplinkThreshold)
        for e in r.entries:
            if e.local or e.mac in known:
                continue
            up = bool(cl.reasons(e))
            label = f"{r.identity or d.name} – {r.port_labels.get(e.port, e.port)}" + (f", VLAN {e.vlan}" if e.vlan else "")
            old = best.get(e.mac)
            if old is None or (old[1] and not up):
                best[e.mac] = (label, up)
    hosts = []
    for mac, (label, up) in best.items():
        n = info.get(mac) or NetInfo()
        hosts.append(NetHost(mac, n.ip, n.name, ("csak uplinken: " + label) if up else label, not up))
    hosts.sort(key=lambda h: (_ip_key(h.ip), h.mac))
    return ScanOutcome(hosts, sum(1 for _, r in snaps if not isinstance(r, Snapshot)), len(snaps))


# ----------------------------------------------------------------- felderítés

def broadcast_addrs() -> List[str]:
    addrs = {"255.255.255.255"}
    try:
        for _, name in socket.if_nameindex():
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                res = fcntl.ioctl(s.fileno(), 0x8919, struct.pack("256s", name[:15].encode()))  # SIOCGIFBRDADDR
                ip = socket.inet_ntoa(res[20:24])
                if ip != "0.0.0.0":
                    addrs.add(ip)
            except OSError:
                pass
            finally:
                s.close()
    except Exception:
        pass
    return sorted(addrs)


def _mndp_parse(ip: str, d: bytes) -> Optional[Found]:
    if len(d) <= 4:
        return None
    i, mac, ident, board, ver, plat = 4, "", "", "", "", ""
    while i + 4 <= len(d):
        t, l = struct.unpack(">HH", d[i:i + 4])
        i += 4
        if i + l > len(d):
            break
        v = d[i:i + l]
        if t == 1 and l == 6:
            mac = v.hex().upper()
        elif t == 5:
            ident = v.decode("utf-8", "replace")
        elif t == 7:
            ver = v.decode("utf-8", "replace")
        elif t == 8:
            plat = v.decode("utf-8", "replace")
        elif t == 12:
            board = v.decode("utf-8", "replace")
        i += l
    if not mac and not ident:
        return None
    return Found(ip, ident or ip, mac, board, " ".join(x for x in (plat, ver) if x))


def mndp_scan(duration: float = 4.0, port: int = 5678) -> List[Found]:
    """MikroTik Neighbor Discovery – csak azonos L2 hálózaton működik, VPN-en nem."""
    found: Dict[str, Found] = {}
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            except OSError:
                pass
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.bind(("", port))
        sock.settimeout(0.4)
        targets = broadcast_addrs()

        def poke():
            for a in targets:
                try:
                    sock.sendto(b"\x00\x00\x00\x00", (a, port))
                except OSError:
                    pass

        poke()
        last = time.time()
        end = last + duration
        while time.time() < end:
            try:
                data, addr = sock.recvfrom(2048)
                f = _mndp_parse(addr[0], data)
                if f:
                    found[addr[0]] = f
            except socket.timeout:
                pass
            if time.time() - last > 1.5:
                poke()
                last = time.time()
    finally:
        sock.close()
    return list(found.values())


def parse_range(text: str) -> Optional[List[str]]:
    """'10.0.0.0/24', '10.0.0.1-10.0.0.50', '10.0.0.1-50' -> IP-k (max. 1024)."""
    t = text.strip()

    def to_int(ip: str) -> Optional[int]:
        p = ip.strip().split(".")
        if len(p) != 4:
            return None
        try:
            v = [int(x) for x in p]
        except ValueError:
            return None
        if any(x < 0 or x > 255 for x in v):
            return None
        return (v[0] << 24) | (v[1] << 16) | (v[2] << 8) | v[3]

    def to_ip(n: int) -> str:
        return ".".join(str((n >> s) & 255) for s in (24, 16, 8, 0))

    if "/" in t:
        a, _, b = t.partition("/")
        ip = to_int(a)
        try:
            bits = int(b)
        except ValueError:
            return None
        if ip is None or not 22 <= bits <= 32:
            return None
        size = 1 << (32 - bits)
        base = ip & ~(size - 1) & 0xFFFFFFFF
        start, end = (base, base + size - 1) if bits >= 31 else (base + 1, base + size - 2)
    elif "-" in t:
        a, _, b = t.partition("-")
        start = to_int(a)
        if start is None:
            return None
        b = b.strip()
        if "." in b:
            end = to_int(b)
        else:
            try:
                end = (start & 0xFFFFFF00) | int(b)
            except ValueError:
                return None
        if end is None:
            return None
    else:
        start = to_int(t)
        if start is None:
            return None
        end = start
    if end < start or end - start + 1 > 1024:
        return None
    return [to_ip(n) for n in range(start, end + 1)]


def _probe(ip: str, s: Settings) -> Optional[Found]:
    to = s.scanTimeoutMs / 1000.0
    if port_open(ip, s.effective_api_port, to):
        return Found(ip, ip, "", "", f"RouterOS API ({s.effective_api_port})")
    try:
        conn = http.client.HTTPConnection(ip, s.httpPort, timeout=to)
        try:
            conn.request("GET", "/")
            r = conn.getresponse()
            body = r.read(4000).decode("latin-1") if r.status == 200 else ""
            hay = " ".join([r.getheader("WWW-Authenticate", "") or "", r.getheader("Server", "") or "", body]).lower()
            if "swos" in hay or "mikrotik" in hay:
                return Found(ip, ip, "", "", "MikroTik web (SwOS?)")
        finally:
            conn.close()
    except Exception:
        pass
    return None


def range_scan(ips: List[str], s: Settings, progress: Progress = None) -> List[Found]:
    done = [0]
    lock = threading.Lock()

    def one(ip):
        r = _probe(ip, s)
        with lock:
            done[0] += 1
            n = done[0]
        if progress:
            progress(n, len(ips))
        return r

    with ThreadPoolExecutor(max_workers=48) as ex:
        return [r for r in ex.map(one, ips) if r]


# ----------------------------------------------------------------- alkalmazás frissítése (GitHub)

@dataclass
class ReleaseInfo:
    tag: str
    version: str
    notes: str
    html_url: str
    assets: Dict[str, str]  # fájlnév -> letöltési URL

    def appimage_name(self) -> Optional[str]:
        return next((n for n in sorted(self.assets)
                     if n.startswith("Mikrotik-Monitor-") and n.endswith(".AppImage") and "x86_64" in n), None)


def parse_version(v: str) -> Tuple[int, ...]:
    core = re.split(r"[-+]", v.strip().lstrip("vV"), maxsplit=1)[0]
    return tuple(int(x) for x in re.findall(r"\d+", core)) or (0,)


def is_newer(remote: str, local: str) -> bool:
    a, b = parse_version(remote), parse_version(local)
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


def _api_url() -> str:
    return os.environ.get("MONITOR_UPDATE_API") or f"https://api.github.com/repos/{UPDATE_REPO}/releases/latest"


def _open_url(url: str, timeout: float):
    # éles használatban csak HTTPS; a teszteléshez a MONITOR_UPDATE_API felülbírálhatja
    if not url.startswith("https://") and not os.environ.get("MONITOR_UPDATE_API"):
        raise ApiError("A frissítés csak HTTPS címről tölthető le")
    req = urllib.request.Request(url, headers={"User-Agent": f"Mikrotik-Monitor/{APP_VERSION}",
                                               "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout)


def check_latest(timeout: float = 15) -> ReleaseInfo:
    try:
        with _open_url(_api_url(), timeout) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise ApiError("Még nincs közzétett kiadás a GitHubon")
        raise ApiError(f"GitHub hiba: HTTP {e.code}")
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise ApiError(f"A GitHub nem érhető el: {getattr(e, 'reason', e)}")
    tag = data.get("tag_name", "")
    assets = {a.get("name", ""): a.get("browser_download_url", "") for a in data.get("assets", []) if a.get("name")}
    return ReleaseInfo(tag, tag.lstrip("vV"), data.get("body") or "", data.get("html_url", ""), assets)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def expected_sum(sums_text: str, file_name: str) -> Optional[str]:
    """A SHA256SUMS.txt ("<hash>  <fájlnév>" sorok) megadott fájlhoz tartozó összege."""
    for line in sums_text.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and parts[1].lstrip("*").strip() == file_name:
            return parts[0].lower()
    return None


def download_verified(info: ReleaseInfo, name: str, dest: str, progress: Progress = None, timeout: float = 30) -> str:
    """Letölti a kiadás egy fájlját a SHA256SUMS.txt alapján ellenőrizve; hiba esetén nem hagy maga után fájlt."""
    url = info.assets.get(name)
    if not url:
        raise ApiError(f"A kiadáshoz nincs csatolva: {name}")
    sums_url = next((u for n, u in info.assets.items() if n.lower() == "sha256sums.txt"), None)
    if not sums_url:
        raise ApiError("A kiadáshoz nincs SHA256SUMS.txt csatolva – a letöltés ellenőrizhetetlen, ezért megszakítva")
    try:
        with _open_url(sums_url, timeout) as r:
            expected = expected_sum(r.read().decode("utf-8", "replace"), name)
    except (urllib.error.URLError, OSError) as e:
        raise ApiError(f"Az ellenőrző összeg nem tölthető le: {getattr(e, 'reason', e)}")
    if not expected:
        raise ApiError(f"A SHA256SUMS.txt nem tartalmazza a(z) {name} összegét")
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    part = dest + ".part"
    h = hashlib.sha256()
    try:
        with _open_url(url, timeout) as r, open(part, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = r.read(65536)
                if not chunk:
                    break
                f.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
    except (urllib.error.URLError, OSError) as e:
        _silent_remove(part)
        raise ApiError(f"Letöltési hiba: {getattr(e, 'reason', e)}")
    if h.hexdigest().lower() != expected:
        _silent_remove(part)
        raise ApiError("Az SHA-256 összeg nem egyezik – a letöltés sérült vagy nem hiteles, ezért nem telepítem")
    os.replace(part, dest)
    return dest


def _silent_remove(p: str):
    try:
        os.remove(p)
    except OSError:
        pass


# ----------------------------------------------------------------- tárolás

class SecretStore:
    """Jelszótár: libsecret (GNOME Keyring / KWallet), ennek hiányában 0600 jogú fájl."""

    def __init__(self, directory: str):
        self.file = os.path.join(directory, "secrets.json")
        self.backend = "file"
        self._schema = None
        self._Secret = None
        try:
            import gi
            gi.require_version("Secret", "1")
            from gi.repository import Secret
            schema = Secret.Schema.new(APP_ID, Secret.SchemaFlags.NONE, {"key": Secret.SchemaAttributeType.STRING})
            Secret.password_lookup_sync(schema, {"key": "__probe__"}, None)
            self._Secret, self._schema, self.backend = Secret, schema, "libsecret"
        except Exception:
            pass

    def _load(self) -> dict:
        try:
            with open(self.file, "r", encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _save(self, d: dict):
        tmp = self.file + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(tmp, self.file)

    def get(self, key: str) -> Optional[str]:
        if self._Secret:
            try:
                return self._Secret.password_lookup_sync(self._schema, {"key": key}, None)
            except Exception:
                pass
        v = self._load().get(key)
        return None if v is None else base64.b64decode(v).decode("utf-8")

    def set(self, key: str, value: str):
        if self._Secret:
            try:
                self._Secret.password_store_sync(self._schema, {"key": key}, self._Secret.COLLECTION_DEFAULT,
                                                 f"{APP_NAME} – {key}", value, None)
                return
            except Exception:
                pass
        d = self._load()
        d[key] = base64.b64encode(value.encode("utf-8")).decode("ascii")
        self._save(d)

    def delete(self, key: str):
        if self._Secret:
            try:
                self._Secret.password_clear_sync(self._schema, {"key": key}, None)
            except Exception:
                pass
        d = self._load()
        if key in d:
            del d[key]
            self._save(d)


@dataclass
class HistoryItem:
    id: str
    mac: str
    time: float
    summary: str

    def to_json(self):
        return {"id": self.id, "mac": self.mac, "time": int(self.time * 1000), "summary": self.summary}

    @staticmethod
    def from_json(o):
        t = o.get("time", 0)
        return HistoryItem(o["id"], o["mac"], (t / 1000.0) if t > 1e11 else float(t), o.get("summary", ""))


class ConfigStore:
    def __init__(self, directory: Optional[str] = None):
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
        self.dir = directory or os.path.join(base, CONFIG_DIR)
        legacy = os.path.join(base, LEGACY_CONFIG_DIR)
        if directory is None and not os.path.exists(self.dir) and os.path.isdir(legacy):
            try:  # a régi (android.Monitor) beállítások átvétele; az eredeti megmarad
                shutil.copytree(legacy, self.dir)
            except OSError:
                pass
        os.makedirs(self.dir, exist_ok=True)
        self.path = os.path.join(self.dir, "config.json")
        self.devices: List[Device] = []
        self.groups: List[str] = []
        self.settings = Settings()
        self.history: List[HistoryItem] = []
        self.user = "admin"
        self.remember = False
        self.load()
        self.secrets = SecretStore(self.dir)

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                o = json.load(f)
        except (OSError, ValueError):
            return
        self.devices = [Device.from_json(x) for x in o.get("devices", [])]
        self.groups = list(o.get("groups", []))
        self.settings = Settings.from_json(o.get("settings", {}))
        self.history = [HistoryItem.from_json(x) for x in o.get("history", [])]
        self.user = o.get("user", "admin")
        self.remember = bool(o.get("remember", False))

    def save(self):
        o = {"devices": [d.to_json() for d in self.devices], "groups": self.groups,
             "settings": self.settings.to_json(), "history": [h.to_json() for h in self.history],
             "user": self.user, "remember": self.remember}
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(o, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def all_groups(self) -> List[str]:
        out = []
        for g in [DEFAULT_GROUP] + self.groups + [d.group for d in self.devices]:
            if g not in out:
                out.append(g)
        return out

    # --- előzmények
    def add_history(self, mac: str, summary: str):
        item = HistoryItem(str(uuid.uuid4()), mac, time.time(), summary)
        self.history = ([item] + [h for h in self.history if h.mac != mac])[:MAX_HISTORY]
        self.save()

    def delete_history(self, hid: str):
        self.history = [h for h in self.history if h.id != hid]
        self.save()

    def clear_history(self):
        self.history = []
        self.save()

    # --- export / import (az Android verzióval azonos formátum, jelszavak nélkül)
    def export_json(self) -> str:
        return json.dumps({"app": APP_NAME, "version": 1, "devices": [d.to_json() for d in self.devices],
                           "groups": self.groups, "settings": self.settings.to_json()},
                          ensure_ascii=False, indent=2)

    def import_json(self, text: str):
        o = json.loads(text)
        self.devices = [Device.from_json(x) for x in o.get("devices", [])]
        self.groups = list(o.get("groups", []))
        self.settings = Settings.from_json(o.get("settings", {}))
        self.save()
