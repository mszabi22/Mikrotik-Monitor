#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Mikrotik Monitor – Linux (GTK3) verzió. Mikrotik switch MAC-kereső és hálózati scan."""
import os
import shutil
import subprocess
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import monitor_core as core  # noqa: E402
from monitor_core import APP_ID, APP_NAME, APP_VERSION  # noqa: E402

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango  # noqa: E402

# ======================================================================
#  Telepítés a rendszerre (AppImage első indításkor)
# ======================================================================

DATA_HOME = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
BIN_DIR = os.path.expanduser("~/.local/bin")
TARGET = os.path.join(BIN_DIR, "mikrotik-monitor.AppImage")
LEGACY_TARGET = os.path.join(BIN_DIR, "android.Monitor.AppImage")  # 1.0-s verzió
DESKTOP = os.path.join(DATA_HOME, "applications", APP_ID + ".desktop")
ICON_SVG = os.path.join(DATA_HOME, "icons", "hicolor", "scalable", "apps", APP_ID + ".svg")
ICON_PNG = os.path.join(DATA_HOME, "icons", "hicolor", "256x256", "apps", APP_ID + ".png")


def desktop_text(exec_path: str, version: str = APP_VERSION) -> str:
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={APP_NAME}\n"
        "GenericName=Mikrotik MAC kereső\n"
        "Comment=MAC cím keresése Mikrotik (RouterOS / SwOS) switcheken, hálózati scan\n"
        f'Exec="{exec_path}"\n'
        f"Icon={APP_ID}\n"
        "Terminal=false\n"
        "Categories=Network;Monitor;\n"
        f"StartupWMClass={APP_ID}\n"
        f"X-AppImage-Version={version}\n"
    )


def installed_version():
    try:
        with open(DESKTOP, "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("X-AppImage-Version="):
                    return line.strip().split("=", 1)[1]
    except OSError:
        pass
    return None


def _refresh_caches():
    for cmd in (["update-desktop-database", os.path.dirname(DESKTOP)],
                ["gtk-update-icon-cache", "-q", "-t", "-f", os.path.join(DATA_HOME, "icons", "hicolor")]):
        try:
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
        except Exception:
            pass


def _install_from(src: str, version: str):
    """A megadott AppImage-et a felhasználó rendszerére telepíti (a korábbi telepített példányt lecseréli)."""
    os.makedirs(BIN_DIR, exist_ok=True)
    try:
        os.remove(LEGACY_TARGET)
    except OSError:
        pass
    if os.path.realpath(src) != os.path.realpath(TARGET):
        tmp = TARGET + ".tmp"
        shutil.copy2(src, tmp)
        os.chmod(tmp, 0o755)
        os.replace(tmp, TARGET)  # atomi csere: a futó példány is zavartalanul folytathatja
    for d in (os.path.dirname(DESKTOP), os.path.dirname(ICON_SVG), os.path.dirname(ICON_PNG)):
        os.makedirs(d, exist_ok=True)
    for name, dst in ((APP_ID + ".svg", ICON_SVG), (APP_ID + ".png", ICON_PNG)):
        p = os.path.join(HERE, name)
        if os.path.exists(p):
            shutil.copy2(p, dst)
    with open(DESKTOP, "w", encoding="utf-8") as f:
        f.write(desktop_text(TARGET, version))
    os.chmod(DESKTOP, 0o755)
    _refresh_caches()


def install_self():
    """AppImage-ként indítva, első alkalommal (vagy új verziónál) a felhasználó rendszerére telepíti magát.
    Üzenetet ad vissza, ha történt telepítés; None, ha nem."""
    appimage = os.environ.get("APPIMAGE")
    if not appimage or os.environ.get("MONITOR_NO_INSTALL"):
        return None
    appimage = os.path.realpath(appimage)
    running_installed = os.path.exists(TARGET) and appimage == os.path.realpath(TARGET)
    if running_installed and os.path.exists(DESKTOP):
        return None
    if not running_installed and installed_version() == APP_VERSION and os.path.exists(TARGET):
        return None
    try:
        _install_from(appimage, APP_VERSION)
    except Exception as e:  # noqa
        return f"A telepítés nem sikerült: {e}\nAz alkalmazás ettől még használható."
    return (f"A {APP_NAME} települt a rendszerre.\n\n"
            f"Program: {TARGET}\nIndító: alkalmazásmenü → {APP_NAME}\n\n"
            "Az eredeti fájlt ezután törölheted.")


def uninstall_self() -> str:
    removed = []
    for p in (TARGET, LEGACY_TARGET, DESKTOP, ICON_SVG, ICON_PNG):
        try:
            os.remove(p)
            removed.append(p)
        except OSError:
            pass
    _refresh_caches()
    return "Eltávolítva:\n" + "\n".join(removed) if removed else "Nem volt mit eltávolítani."


# ======================================================================
#  Segédek
# ======================================================================

def esc(s: str) -> str:
    return GLib.markup_escape_text(s or "")


def clear(container):
    for c in container.get_children():
        container.remove(c)


def make_label(text="", markup=False, selectable=False, dim=False):
    l = Gtk.Label(xalign=0)
    l.set_line_wrap(True)
    l.set_selectable(selectable)
    if markup:
        l.set_markup(text)
    else:
        l.set_text(text)
    if dim:
        l.get_style_context().add_class("dim-label")
    return l


def pad(w, n=12):
    w.set_margin_start(n)
    w.set_margin_end(n)
    w.set_margin_top(n)
    w.set_margin_bottom(n)
    return w


def bg(fn, cb):
    """Háttérszálon futtatja fn-t, az eredményt a fő szálon adja át cb(result, error)-nak."""
    def run():
        try:
            res, err = fn(), None
        except Exception as e:  # noqa
            res, err = None, e
        GLib.idle_add(lambda: (cb(res, err), False)[1])
    threading.Thread(target=run, daemon=True).start()


def idle(fn, *a):
    GLib.idle_add(lambda: (fn(*a), False)[1])


def message(parent, text, kind=Gtk.MessageType.INFO):
    d = Gtk.MessageDialog(transient_for=parent, modal=True, message_type=kind,
                          buttons=Gtk.ButtonsType.OK, text=text)
    d.run()
    d.destroy()


# ======================================================================
#  Főablak
# ======================================================================

class MainWindow(Gtk.Window):
    def __init__(self, store: "core.ConfigStore"):
        super().__init__(title=APP_NAME)
        self.st = store
        self.sel_groups = set()
        self.busy = False
        self.set_default_size(980, 740)
        icon = os.path.join(HERE, APP_ID + ".png")
        if os.path.exists(icon):
            try:
                self.set_icon_from_file(icon)
            except GLib.Error:
                pass
        self.connect("destroy", Gtk.main_quit)

        self.nb = Gtk.Notebook()
        self.add(self.nb)
        self.chip_holders = []
        self.nb.append_page(self._build_search(), Gtk.Label(label="Keresés"))
        self.nb.append_page(self._build_scan(), Gtk.Label(label="Scan"))
        self.nb.append_page(self._build_devices(), Gtk.Label(label="Eszközök"))
        self.nb.append_page(self._build_settings(), Gtk.Label(label="Beállítások"))
        self.rebuild_chips()
        self.refresh_history()
        self.refresh_devices()

    # ------------------------------------------------------------ közös: telephely-szűrő, hitelesítés

    def make_chip_row(self):
        wrapper = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        wrapper.pack_start(make_label("<b>Telephely</b>", markup=True), False, False, 0)
        holder = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        sw.add(holder)
        wrapper.pack_start(sw, False, False, 0)
        wrapper.show_all()
        wrapper.set_no_show_all(True)
        self.chip_holders.append((wrapper, holder))
        return wrapper

    def rebuild_chips(self):
        groups = self.st.all_groups()
        self.sel_groups &= set(groups)
        for wrapper, holder in self.chip_holders:
            clear(holder)
            if len(groups) <= 1:
                wrapper.hide()
                continue
            all_btn = Gtk.ToggleButton(label="Mind")
            all_btn.set_active(not self.sel_groups)
            all_btn.connect("toggled", self._chip_all)
            holder.pack_start(all_btn, False, False, 0)
            for g in groups:
                b = Gtk.ToggleButton(label=g)
                b.set_active(g in self.sel_groups)
                b.connect("toggled", self._chip_group, g)
                holder.pack_start(b, False, False, 0)
            holder.show_all()
            wrapper.show()

    def _chip_all(self, btn):
        if btn.get_active() and self.sel_groups:
            self.sel_groups = set()
            idle(self.rebuild_chips)
        elif not btn.get_active() and not self.sel_groups:
            btn.set_active(True)

    def _chip_group(self, btn, g):
        if btn.get_active():
            self.sel_groups.add(g)
        else:
            self.sel_groups.discard(g)
        idle(self.rebuild_chips)

    def targets(self):
        return [d for d in self.st.devices if not self.sel_groups or d.group in self.sel_groups]

    def build_creds(self, targets):
        creds = {}
        user = self.user_entry.get_text().strip()
        for d in targets:
            if d.ownCreds:
                if not d.user.strip():
                    return creds, f"A(z) {d.name} egyedi felhasználóneve üres"
                creds[d.id] = (d.user.strip(), self.st.secrets.get("pw_" + d.id) or "")
            else:
                if not user:
                    return creds, "Add meg a közös admin felhasználónevet"
                creds[d.id] = (user, self.pass_entry.get_text())
        return creds, None

    def persist_creds(self):
        self.st.user = self.user_entry.get_text().strip() or "admin"
        self.st.remember = self.remember_check.get_active()
        if self.st.remember:
            self.st.secrets.set("pass", self.pass_entry.get_text())
        else:
            self.st.secrets.delete("pass")
        self.st.save()

    # ------------------------------------------------------------ Keresés fül

    def _build_search(self):
        sc = Gtk.ScrolledWindow()
        box = pad(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10), 14)
        sc.add(box)
        box.pack_start(make_label("<span size='x-large' weight='bold'>MAC keresés</span>", markup=True), False, False, 0)

        grid = Gtk.Grid(column_spacing=8, row_spacing=6)
        self.user_entry = Gtk.Entry(hexpand=True)
        self.user_entry.set_text(self.st.user)
        self.pass_entry = Gtk.Entry(hexpand=True, visibility=False)
        grid.attach(make_label("Közös admin felhasználónév"), 0, 0, 1, 1)
        grid.attach(self.user_entry, 1, 0, 1, 1)
        grid.attach(make_label("Közös jelszó"), 0, 1, 1, 1)
        grid.attach(self.pass_entry, 1, 1, 1, 1)
        self.remember_check = Gtk.CheckButton(label="Jelszó megjegyzése (jelszótár: %s)" % self.st.secrets.backend)
        self.remember_check.set_active(self.st.remember)
        if self.st.remember:
            self.pass_entry.set_text(self.st.secrets.get("pass") or "")
        grid.attach(self.remember_check, 1, 2, 1, 1)
        box.pack_start(grid, False, False, 0)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.mac_entry = Gtk.Entry(hexpand=True, placeholder_text="Keresett MAC cím, pl. AA:BB:CC:DD:EE:FF")
        self.mac_entry.connect("activate", self.on_search)
        self.search_btn = Gtk.Button(label="Keresés")
        self.search_btn.get_style_context().add_class("suggested-action")
        self.search_btn.connect("clicked", self.on_search)
        row.pack_start(self.mac_entry, True, True, 0)
        row.pack_start(self.search_btn, False, False, 0)
        box.pack_start(row, False, False, 0)

        box.pack_start(self.make_chip_row(), False, False, 0)
        self.search_status = make_label()
        box.pack_start(self.search_status, False, False, 0)
        self.results_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.pack_start(self.results_box, False, False, 0)

        hh = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        hh.pack_start(make_label("<b>Előzmények</b>", markup=True), True, True, 0)
        self.clear_hist_btn = Gtk.Button(label="Mind törlése")
        self.clear_hist_btn.connect("clicked", lambda *_: (self.st.clear_history(), self.refresh_history()))
        hh.pack_end(self.clear_hist_btn, False, False, 0)
        self.history_head = hh
        hh.show_all()
        hh.set_no_show_all(True)
        box.pack_start(hh, False, False, 0)
        self.history_list = Gtk.ListBox()
        self.history_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self.history_list.set_activate_on_single_click(True)
        self.history_list.connect("row-activated", self._history_activated)
        box.pack_start(self.history_list, False, False, 0)
        return sc

    def refresh_history(self):
        clear(self.history_list)
        for h in self.st.history:
            row = Gtk.ListBoxRow()
            row.mac = h.mac
            hb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            vb.pack_start(make_label("<b>%s</b>" % esc(core.mac_pretty(h.mac)), markup=True), False, False, 0)
            when = GLib.DateTime.new_from_unix_local(int(h.time)).format("%Y-%m-%d %H:%M")
            vb.pack_start(make_label(f"{when} • {h.summary}", dim=True), False, False, 0)
            hb.pack_start(vb, True, True, 0)
            x = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.BUTTON)
            x.set_relief(Gtk.ReliefStyle.NONE)
            x.set_tooltip_text("Törlés az előzményekből")
            x.connect("clicked", self._history_delete, h.id)
            hb.pack_end(x, False, False, 0)
            pad(hb, 6)
            row.add(hb)
            self.history_list.add(row)
        self.history_head.set_visible(bool(self.st.history))
        self.history_list.show_all()
        self.history_head.set_visible(bool(self.st.history))

    def _history_activated(self, _lb, row):
        self.mac_entry.set_text(core.mac_pretty(row.mac))

    def _history_delete(self, _b, hid):
        self.st.delete_history(hid)
        self.refresh_history()

    def on_search(self, *_):
        if self.busy:
            return
        mac = core.mac_normalize(self.mac_entry.get_text())
        if not mac:
            self.search_status.set_markup("<span foreground='#c0392b'>Érvénytelen MAC cím (12 hexadecimális jegy kell, bármilyen elválasztóval)</span>")
            return
        targets = self.targets()
        if not targets:
            self.search_status.set_markup("<span foreground='#c0392b'>Nincs eszköz a kiválasztott telephelyen – vegyél fel eszközöket az Eszközök fülön</span>")
            return
        creds, err = self.build_creds(targets)
        if err:
            self.search_status.set_markup("<span foreground='#c0392b'>%s</span>" % esc(err))
            return
        self.persist_creds()
        self.busy = True
        self.search_btn.set_sensitive(False)
        clear(self.results_box)
        self.search_status.set_text(f"Keresés… 0/{len(targets)}")
        settings = self.st.settings

        def progress(d, t):
            idle(self.search_status.set_text, f"Keresés… {d}/{t}")

        def done(res, e):
            self.busy = False
            self.search_btn.set_sensitive(True)
            if e:
                self.search_status.set_markup("<span foreground='#c0392b'>%s</span>" % esc(str(e)))
                return
            self.search_status.set_text("")
            self.render_results(mac, res)
            self.st.add_history(mac, core.summarize(res))
            changed = False
            for dev in self.st.devices:
                ident = next((r.identity for r in res if r.device.id == dev.id), None)
                if ident and dev.name == dev.ip:
                    dev.name = ident
                    changed = True
            if changed:
                self.st.save()
                self.refresh_devices()
            self.refresh_history()

        bg(lambda: core.search(targets, mac, creds, settings, progress), done)

    def render_results(self, mac, results):
        clear(self.results_box)
        endpoints = [(r, h) for r in results for h in r.hits if not h.uplink and not h.self_]
        any_hit = any(r.hits for r in results)
        errors = sum(1 for r in results if r.error)
        lines = ["<b>%s</b>" % esc(core.mac_pretty(mac))]
        if endpoints:
            lines.append("<b>Valószínű helye:</b>")
            for r, h in endpoints:
                lines.append("• %s (%s) – %s%s" % (esc(r.identity or r.device.name), esc(r.device.ip), esc(h.port),
                                                   esc(", VLAN " + h.vlan) if h.vlan else ""))
        elif any_hit:
            lines.append("Csak trönk/uplink porton (vagy a switch saját címeként) látszik. A végpont olyan eszközön lehet, ami nincs a listán vagy nem elérhető.")
        elif errors == len(results):
            lines.append("<span foreground='#c0392b'>Egyik eszköz sem volt elérhető.</span>")
        else:
            lines.append("Egyik elérhető switchen sem látszik." + (f" ({errors} eszköz nem volt elérhető.)" if errors else ""))
        fr = Gtk.Frame()
        fr.add(pad(make_label("\n".join(lines), markup=True, selectable=True), 10))
        self.results_box.pack_start(fr, False, False, 0)
        for r in results:
            fr = Gtk.Frame()
            vb = pad(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3), 10)
            vb.pack_start(make_label("<b>%s • %s</b>" % (esc(r.identity or r.device.name), esc(r.device.ip)), markup=True), False, False, 0)
            vb.pack_start(make_label(f"{r.device.group} • {core.TYPE_LABELS.get(r.device.type, r.device.type)}", dim=True), False, False, 0)
            if r.error:
                vb.pack_start(make_label("<span foreground='#c0392b'>%s</span>" % esc(r.error), markup=True), False, False, 0)
            elif not r.hits:
                vb.pack_start(make_label(f"Nem látja ({r.table_size} bejegyzés a MAC táblában)"), False, False, 0)
            else:
                for h in r.hits:
                    if h.self_:
                        kind = "a switch saját címe"
                    elif h.uplink:
                        kind = "uplink/trönk – " + "; ".join(h.reasons)
                    else:
                        kind = f"végpont ({h.mac_count} MAC a porton)"
                    t = esc(h.port + (f", VLAN {h.vlan}" if h.vlan else "") + " – " + kind)
                    vb.pack_start(make_label(("<b>%s</b>" % t) if not h.uplink and not h.self_ else t, markup=True), False, False, 0)
            if r.raw:
                rawl = make_label("<tt><small>%s</small></tt>" % esc(r.raw), markup=True, selectable=True)
                rawl.set_line_wrap_mode(Pango.WrapMode.CHAR)
                vb.pack_start(rawl, False, False, 0)
            fr.add(vb)
            self.results_box.pack_start(fr, False, False, 0)
        self.results_box.show_all()

    # ------------------------------------------------------------ Scan fül

    def _build_scan(self):
        box = pad(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8), 14)
        box.pack_start(make_label("<span size='x-large' weight='bold'>Scan</span>", markup=True), False, False, 0)
        box.pack_start(make_label(
            "A mentett switchek MAC tábláiban látszó (online) eszközöket listázza. Az IP címet és a nevet a RouterOS "
            "ARP/DHCP tábláiból veszi, ha van ilyen eszköz a listában (pl. a router). A bejelentkezés a Keresés fülön "
            "megadott közös adatokkal, vagy eszközönként egyedileg történik.", dim=True), False, False, 0)
        box.pack_start(self.make_chip_row(), False, False, 0)
        self.scan_btn = Gtk.Button(label="Online eszközök listázása")
        self.scan_btn.get_style_context().add_class("suggested-action")
        self.scan_btn.connect("clicked", self.on_scan)
        box.pack_start(self.scan_btn, False, False, 0)
        self.scan_status = make_label()
        box.pack_start(self.scan_status, False, False, 0)
        self.scan_filter_entry = Gtk.SearchEntry(placeholder_text="Szűrés (név, IP, MAC, hely)")
        self.scan_filter_entry.connect("search-changed", lambda *_: self.scan_filter.refilter())
        box.pack_start(self.scan_filter_entry, False, False, 0)
        self.scan_info = make_label(dim=True)
        box.pack_start(self.scan_info, False, False, 0)

        # name, ip, mac_pretty, location, mac_raw, not_endpoint, search_text, ip_sort
        self.scan_store = Gtk.ListStore(str, str, str, str, str, bool, str, str)
        self.scan_filter = self.scan_store.filter_new()
        self.scan_filter.set_visible_func(self._scan_visible)
        self.scan_sort = Gtk.TreeModelSort(model=self.scan_filter)
        tv = Gtk.TreeView(model=self.scan_sort)
        tv.set_activate_on_single_click(True)
        for title, col, sort in (("Név", 0, 0), ("IP cím", 1, 7), ("MAC", 2, 4), ("Hol látszik", 3, 3)):
            r = Gtk.CellRendererText()
            c = Gtk.TreeViewColumn(title, r, text=col)
            if col == 3:
                r.set_property("foreground", "#c0392b")
                c.add_attribute(r, "foreground-set", 5)
            c.set_sort_column_id(sort)
            c.set_resizable(True)
            tv.append_column(c)
        tv.connect("row-activated", self._scan_activated)
        sw = Gtk.ScrolledWindow()
        sw.set_shadow_type(Gtk.ShadowType.IN)
        sw.add(tv)
        box.pack_start(sw, True, True, 0)
        self.scan_tv = tv
        return box

    def _scan_visible(self, model, it, _data):
        q = self.scan_filter_entry.get_text().strip().lower()
        return not q or q in (model[it][6] or "")

    def _scan_activated(self, tv, path, _col):
        mac = tv.get_model()[path][4]
        self.mac_entry.set_text(core.mac_pretty(mac))
        self.nb.set_current_page(0)
        self.mac_entry.grab_focus()

    def on_scan(self, *_):
        if self.busy:
            return
        targets = self.targets()
        if not targets:
            self.scan_status.set_markup("<span foreground='#c0392b'>Nincs eszköz a kiválasztott telephelyen – vegyél fel eszközöket az Eszközök fülön</span>")
            return
        creds, err = self.build_creds(targets)
        if err:
            self.scan_status.set_markup("<span foreground='#c0392b'>%s</span>" % esc(err))
            return
        self.persist_creds()
        self.busy = True
        self.scan_btn.set_sensitive(False)
        self.scan_status.set_text(f"Lekérdezés… 0/{len(targets)}")
        settings = self.st.settings

        def progress(d, t):
            idle(self.scan_status.set_text, f"Lekérdezés… {d}/{t}")

        def done(out, e):
            self.busy = False
            self.scan_btn.set_sensitive(True)
            if e:
                self.scan_status.set_markup("<span foreground='#c0392b'>%s</span>" % esc(str(e)))
                return
            self.scan_status.set_text("")
            if out.errors:
                self.scan_status.set_markup("<span foreground='#c0392b'>%d/%d switch nem volt elérhető</span>" % (out.errors, out.total))
            self.scan_store.clear()
            for h in out.hosts:
                k = core._ip_key(h.ip)[1]
                search = " ".join([h.name, h.ip, h.mac, core.mac_pretty(h.mac), h.location]).lower()
                self.scan_store.append([h.name or "(ismeretlen név)", h.ip or "nincs IP", core.mac_pretty(h.mac),
                                       h.location, h.mac, not h.endpoint, search,
                                       ("%03d.%03d.%03d.%03d" % k) if h.ip else "999.999.999.999"])
            self.scan_info.set_text(f"{len(out.hosts)} eszköz • {GLib.DateTime.new_now_local().format('%Y-%m-%d %H:%M')} • "
                                    "Kattints egy sorra: a MAC a keresőmezőbe kerül")

        bg(lambda: core.scan(targets, creds, settings, progress), done)

    # ------------------------------------------------------------ Eszközök fül

    def _build_devices(self):
        box = pad(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8), 14)
        box.pack_start(make_label("<span size='x-large' weight='bold'>Eszközök</span>", markup=True), False, False, 0)
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for text, cb in (("Új eszköz", self.on_new_device), ("Szerkesztés", self.on_edit_device),
                         ("Törlés", self.on_delete_device), ("Felderítés (helyi háló)", self.on_mndp),
                         ("IP-tartomány (VPN)…", self.on_range), ("Telephelyek…", self.on_groups)):
            b = Gtk.Button(label=text)
            b.connect("clicked", cb)
            bar.pack_start(b, False, False, 0)
        box.pack_start(bar, False, False, 0)
        self.dev_status = make_label()
        box.pack_start(self.dev_status, False, False, 0)
        # id, név, ip, típus, telephely, egyedi jelszó, modell
        self.dev_store = Gtk.ListStore(str, str, str, str, str, str, str)
        tv = Gtk.TreeView(model=self.dev_store)
        for i, title in enumerate(("Név", "IP cím", "Típus", "Telephely", "Egyedi jelszó", "Modell")):
            c = Gtk.TreeViewColumn(title, Gtk.CellRendererText(), text=i + 1)
            c.set_resizable(True)
            c.set_sort_column_id(i + 1)
            tv.append_column(c)
        tv.connect("row-activated", lambda *_: self.on_edit_device())
        sw = Gtk.ScrolledWindow()
        sw.set_shadow_type(Gtk.ShadowType.IN)
        sw.add(tv)
        box.pack_start(sw, True, True, 0)
        self.dev_tv = tv
        return box

    def refresh_devices(self):
        self.dev_store.clear()
        for d in sorted(self.st.devices, key=lambda x: (x.group.lower(), x.name.lower())):
            self.dev_store.append([d.id, d.name, d.ip, core.TYPE_LABELS.get(d.type, d.type), d.group,
                                   "igen" if d.ownCreds else "", d.model])
        self.rebuild_chips()

    def selected_device(self):
        model, it = self.dev_tv.get_selection().get_selected()
        if not it:
            return None
        did = model[it][0]
        return next((d for d in self.st.devices if d.id == did), None)

    def on_new_device(self, *_):
        self.edit_device(None)

    def on_edit_device(self, *_):
        d = self.selected_device()
        if d:
            self.edit_device(d)

    def on_delete_device(self, *_):
        d = self.selected_device()
        if not d:
            return
        dlg = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION,
                                buttons=Gtk.ButtonsType.YES_NO, text=f"Törlöd: {d.name} ({d.ip})?")
        ok = dlg.run() == Gtk.ResponseType.YES
        dlg.destroy()
        if ok:
            self.st.devices = [x for x in self.st.devices if x.id != d.id]
            self.st.secrets.delete("pw_" + d.id)
            self.st.save()
            self.refresh_devices()

    def edit_device(self, dev):
        dlg = Gtk.Dialog(title="Új eszköz" if dev is None else "Eszköz szerkesztése", transient_for=self, modal=True)
        dlg.add_button("Mégse", Gtk.ResponseType.CANCEL)
        dlg.add_button("Mentés", Gtk.ResponseType.OK)
        dlg.set_default_size(460, -1)
        g = Gtk.Grid(column_spacing=8, row_spacing=6)
        pad(g, 12)
        dlg.get_content_area().add(g)
        name = Gtk.Entry(hexpand=True, text=dev.name if dev else "", placeholder_text="üres = a switch neve")
        ip = Gtk.Entry(hexpand=True, text=dev.ip if dev else "")
        mac = Gtk.Entry(hexpand=True, text=core.mac_pretty(dev.mac) if dev and dev.mac else "",
                        placeholder_text="opcionális")
        typ = Gtk.ComboBoxText()
        for t in core.TYPES:
            typ.append(t, core.TYPE_LABELS[t])
        typ.set_active_id(dev.type if dev else "AUTO")
        grp = Gtk.ComboBoxText.new_with_entry()
        for gname in self.st.all_groups():
            grp.append_text(gname)
        grp.get_child().set_text(dev.group if dev else core.DEFAULT_GROUP)
        own = Gtk.CheckButton(label="Egyedi bejelentkezés ennél a switchnél")
        own.set_active(bool(dev and dev.ownCreds))
        duser = Gtk.Entry(hexpand=True, text=dev.user if dev else "")
        dpass = Gtk.Entry(hexpand=True, visibility=False)
        if dev and dev.ownCreds:
            dpass.set_text(self.st.secrets.get("pw_" + dev.id) or "")

        def sync(*_):
            duser.set_sensitive(own.get_active())
            dpass.set_sensitive(own.get_active())
        own.connect("toggled", sync)
        sync()
        rows = [("Név", name), ("IP cím", ip), ("Saját MAC", mac), ("Típus", typ), ("Telephely", grp)]
        for i, (l, w) in enumerate(rows):
            g.attach(make_label(l), 0, i, 1, 1)
            g.attach(w, 1, i, 1, 1)
        g.attach(own, 1, len(rows), 1, 1)
        g.attach(make_label("Felhasználónév"), 0, len(rows) + 1, 1, 1)
        g.attach(duser, 1, len(rows) + 1, 1, 1)
        g.attach(make_label("Jelszó"), 0, len(rows) + 2, 1, 1)
        g.attach(dpass, 1, len(rows) + 2, 1, 1)
        err = make_label()
        g.attach(err, 0, len(rows) + 3, 2, 1)
        dlg.show_all()
        while True:
            if dlg.run() != Gtk.ResponseType.OK:
                dlg.destroy()
                return
            if not ip.get_text().strip():
                err.set_markup("<span foreground='#c0392b'>Az IP cím kötelező</span>")
                continue
            if own.get_active() and not duser.get_text().strip():
                err.set_markup("<span foreground='#c0392b'>Egyedi bejelentkezéshez add meg a felhasználónevet</span>")
                continue
            break
        group = (grp.get_child().get_text().strip() or core.DEFAULT_GROUP)
        d = dev or core.Device.new("", ip.get_text().strip())
        d.ip = ip.get_text().strip()
        d.name = name.get_text().strip() or d.ip
        d.mac = core.mac_normalize(mac.get_text()) or ""
        d.type = typ.get_active_id() or "AUTO"
        d.group = group
        d.ownCreds = own.get_active()
        d.user = duser.get_text().strip() if d.ownCreds else ""
        if d.ownCreds:
            self.st.secrets.set("pw_" + d.id, dpass.get_text())
        else:
            self.st.secrets.delete("pw_" + d.id)
        if dev is None:
            self.st.devices.append(d)
        if group != core.DEFAULT_GROUP and group not in self.st.groups:
            self.st.groups.append(group)
        self.st.save()
        dlg.destroy()
        self.refresh_devices()

    def on_groups(self, *_):
        dlg = Gtk.Dialog(title="Telephelyek", transient_for=self, modal=True)
        dlg.add_button("Kész", Gtk.ResponseType.OK)
        dlg.set_default_size(380, 360)
        area = pad(dlg.get_content_area(), 10)
        lb = Gtk.ListBox()
        lb.set_selection_mode(Gtk.SelectionMode.NONE)
        area.pack_start(lb, True, True, 0)
        entry = Gtk.Entry(placeholder_text="Új telephely neve")
        addb = Gtk.Button(label="Hozzáadás")
        hb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        hb.pack_start(entry, True, True, 0)
        hb.pack_start(addb, False, False, 0)
        area.pack_start(hb, False, False, 0)
        area.pack_start(make_label(f"Törléskor az eszközök az „{core.DEFAULT_GROUP}” csoportba kerülnek.", dim=True), False, False, 0)

        def fill():
            clear(lb)
            for gname in self.st.all_groups():
                row = Gtk.ListBoxRow()
                h = pad(Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6), 4)
                n = sum(1 for d in self.st.devices if d.group == gname)
                h.pack_start(make_label(f"{gname} ({n})"), True, True, 0)
                if gname != core.DEFAULT_GROUP:
                    b = Gtk.Button.new_from_icon_name("user-trash-symbolic", Gtk.IconSize.BUTTON)
                    b.connect("clicked", lambda _b, gn=gname: remove(gn))
                    h.pack_end(b, False, False, 0)
                row.add(h)
                lb.add(row)
            lb.show_all()

        def remove(gn):
            self.st.groups = [x for x in self.st.groups if x != gn]
            for d in self.st.devices:
                if d.group == gn:
                    d.group = core.DEFAULT_GROUP
            self.sel_groups.discard(gn)
            self.st.save()
            fill()

        def add(*_):
            n = entry.get_text().strip()
            if n and n not in self.st.all_groups():
                self.st.groups.append(n)
                self.st.save()
                entry.set_text("")
                fill()
        addb.connect("clicked", add)
        entry.connect("activate", add)
        fill()
        dlg.show_all()
        dlg.run()
        dlg.destroy()
        self.refresh_devices()

    # --- felderítés

    def _set_dev_status(self, text):
        self.dev_status.set_text(text)

    def on_mndp(self, *_):
        if self.busy:
            return
        self.busy = True
        self._set_dev_status("MNDP felderítés…")

        def done(res, e):
            self.busy = False
            self._set_dev_status("")
            if e:
                message(self, f"Felderítési hiba: {e}", Gtk.MessageType.ERROR)
            elif not res:
                message(self, "Nem találtam eszközt. VPN-en az MNDP nem működik – használd az IP-tartomány keresést.")
            else:
                self.show_found(res)
        bg(core.mndp_scan, done)

    def on_range(self, *_):
        if self.busy:
            return
        dlg = Gtk.Dialog(title="IP-tartomány keresés", transient_for=self, modal=True)
        dlg.add_button("Mégse", Gtk.ResponseType.CANCEL)
        dlg.add_button("Indítás", Gtk.ResponseType.OK)
        area = pad(dlg.get_content_area(), 10)
        area.pack_start(make_label("Működik VPN-en át is. Max. 1024 cím."), False, False, 0)
        e = Gtk.Entry(placeholder_text="192.168.1.0/24 vagy 10.0.0.1-50", activates_default=True)
        area.pack_start(e, False, False, 0)
        dlg.set_default_response(Gtk.ResponseType.OK)
        dlg.show_all()
        ok = dlg.run() == Gtk.ResponseType.OK
        text = e.get_text()
        dlg.destroy()
        if not ok:
            return
        ips = core.parse_range(text)
        if ips is None:
            message(self, "Érvénytelen tartomány (max. 1024 cím; pl. 192.168.1.0/24)", Gtk.MessageType.ERROR)
            return
        self.busy = True
        self._set_dev_status(f"Keresés: 0/{len(ips)}")

        def progress(d, t):
            idle(self._set_dev_status, f"Keresés: {d}/{t}")

        def done(res, err):
            self.busy = False
            self._set_dev_status("")
            if err:
                message(self, f"Hiba: {err}", Gtk.MessageType.ERROR)
            elif not res:
                message(self, "Nem találtam MikroTik eszközt a tartományban")
            else:
                self.show_found(res)
        bg(lambda: core.range_scan(ips, self.st.settings, progress), done)

    def show_found(self, found):
        existing = {d.ip for d in self.st.devices}
        dlg = Gtk.Dialog(title=f"Talált eszközök ({len(found)})", transient_for=self, modal=True)
        dlg.add_button("Mégse", Gtk.ResponseType.CANCEL)
        dlg.add_button("Mentés", Gtk.ResponseType.OK)
        dlg.set_default_size(560, 420)
        area = pad(dlg.get_content_area(), 10)
        store = Gtk.ListStore(bool, str, str, str, str, bool)  # kijelölt, név, ip, mac, info, már mentve
        for f in found:
            saved = f.ip in existing
            store.append([not saved, f.name + (" (már mentve)" if saved else ""), f.ip,
                          core.mac_pretty(f.mac) if f.mac else "", " ".join(x for x in (f.model, f.info) if x), saved])
        tv = Gtk.TreeView(model=store)
        tr = Gtk.CellRendererToggle()

        def toggled(_r, path):
            if not store[path][5]:
                store[path][0] = not store[path][0]
        tr.connect("toggled", toggled)
        tv.append_column(Gtk.TreeViewColumn("", tr, active=0, activatable=0))
        for i, title in enumerate(("Név", "IP cím", "MAC", "Infó")):
            tv.append_column(Gtk.TreeViewColumn(title, Gtk.CellRendererText(), text=i + 1))
        sw = Gtk.ScrolledWindow()
        sw.set_shadow_type(Gtk.ShadowType.IN)
        sw.add(tv)
        area.pack_start(sw, True, True, 0)
        hb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        hb.pack_start(make_label("Telephely"), False, False, 0)
        grp = Gtk.ComboBoxText.new_with_entry()
        for gname in self.st.all_groups():
            grp.append_text(gname)
        grp.get_child().set_text(core.DEFAULT_GROUP)
        hb.pack_start(grp, True, True, 0)
        area.pack_start(hb, False, False, 0)
        dlg.show_all()
        if dlg.run() == Gtk.ResponseType.OK:
            group = grp.get_child().get_text().strip() or core.DEFAULT_GROUP
            for row, f in zip(store, found):
                if row[0] and f.ip not in existing:
                    self.st.devices.append(core.Device.new(f.name, f.ip, group=group, mac=f.mac, model=f.model))
            if group != core.DEFAULT_GROUP and group not in self.st.groups:
                self.st.groups.append(group)
            self.st.save()
            self.refresh_devices()
        dlg.destroy()

    # ------------------------------------------------------------ Beállítások fül

    def _build_settings(self):
        sc = Gtk.ScrolledWindow()
        box = pad(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10), 14)
        sc.add(box)
        box.pack_start(make_label("<span size='x-large' weight='bold'>Beállítások</span>", markup=True), False, False, 0)
        s = self.st.settings

        def setter(attr, cast=int):
            def f(w):
                v = w.get_value() if isinstance(w, Gtk.SpinButton) else w.get_active()
                setattr(self.st.settings, attr, cast(v))
                self.st.save()
            return f

        grid = Gtk.Grid(column_spacing=12, row_spacing=6)
        r = 0

        def spin(text, attr, lo, hi):
            nonlocal r
            sp = Gtk.SpinButton.new_with_range(lo, hi, 1)
            sp.set_value(getattr(s, attr))
            sp.connect("value-changed", setter(attr))
            grid.attach(make_label(text), 0, r, 1, 1)
            grid.attach(sp, 1, r, 1, 1)
            r += 1

        def check(text, attr):
            nonlocal r
            cb = Gtk.CheckButton(label=text)
            cb.set_active(getattr(s, attr))
            cb.connect("toggled", setter(attr, bool))
            grid.attach(cb, 0, r, 2, 1)
            r += 1

        box.pack_start(make_label("<b>Kapcsolat</b>", markup=True), False, False, 0)
        spin("RouterOS API port", "apiPort", 1, 65535)
        check("API-SSL használata (TLS, a tanúsítvány nem ellenőrzött)", "useTls")
        spin("API-SSL port", "tlsPort", 1, 65535)
        spin("SwOS web port", "httpPort", 1, 65535)
        spin("Időkorlát kapcsolatonként (mp) – VPN-en legyen nagyobb", "timeoutSec", 1, 60)
        spin("Felderítés időkorlát / IP (ms)", "scanTimeoutMs", 200, 10000)
        box.pack_start(grid, False, False, 0)

        grid2 = Gtk.Grid(column_spacing=12, row_spacing=6)
        grid, r = grid2, 0
        box.pack_start(make_label("<b>Trönk/uplink felismerés</b>", markup=True), False, False, 6)
        spin("Ennyi MAC egy porton → uplinknek számít", "uplinkThreshold", 2, 1000)
        check("SwOS: a portszámozás 1-től indul a MAC táblában", "swosOneBased")
        check("Hibakeresés: nyers SwOS válasz mutatása a találatoknál", "debugRaw")
        box.pack_start(grid2, False, False, 0)

        box.pack_start(make_label("<b>Eszközlista mentése</b>", markup=True), False, False, 6)
        hb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        eb, ib = Gtk.Button(label="Exportálás"), Gtk.Button(label="Importálás")
        eb.connect("clicked", self.on_export)
        ib.connect("clicked", self.on_import)
        hb.pack_start(eb, False, False, 0)
        hb.pack_start(ib, False, False, 0)
        box.pack_start(hb, False, False, 0)
        box.pack_start(make_label("Jelszó nem kerül az exportba; a fájl az Android verzióval is kompatibilis. Importálás után add meg újra a jelszavakat.", dim=True), False, False, 0)

        box.pack_start(make_label("<b>Alkalmazás frissítése</b>", markup=True), False, False, 6)
        box.pack_start(make_label(f"Telepített verzió: {APP_VERSION}"), False, False, 0)
        self.upd_btn = Gtk.Button(label="Frissítés keresése")
        self.upd_btn.set_halign(Gtk.Align.START)
        self.upd_btn.connect("clicked", self.on_check_update)
        box.pack_start(self.upd_btn, False, False, 0)
        self.upd_status = make_label(dim=True)
        box.pack_start(self.upd_status, False, False, 0)

        box.pack_start(make_label("<b>Névjegy</b>", markup=True), False, False, 6)
        box.pack_start(make_label(f"{APP_NAME} {APP_VERSION}"), False, False, 0)
        box.pack_start(make_label("Mikrotik switch MAC-kereső és hálózati scan (RouterOS API + SwOS). Licenc: GPL-3.0"), False, False, 0)
        box.pack_start(make_label(f"Beállítások: {self.st.dir}\nJelszótár: {self.st.secrets.backend}" +
                                  (" (0600 jogú fájl)" if self.st.secrets.backend == "file" else ""), dim=True), False, False, 0)
        link = Gtk.LinkButton.new_with_label(core.GITHUB_URL, "GitHub")
        link.set_halign(Gtk.Align.START)
        box.pack_start(link, False, False, 0)
        self.uninstall_btn = Gtk.Button(label="Eltávolítás a rendszerről (indító, ikon, program)")
        self.uninstall_btn.connect("clicked", self.on_uninstall)
        self.uninstall_btn.set_halign(Gtk.Align.START)
        self.uninstall_btn.set_no_show_all(True)
        self.uninstall_btn.set_visible(os.path.exists(DESKTOP))
        box.pack_start(self.uninstall_btn, False, False, 6)
        return sc

    def on_export(self, *_):
        dlg = Gtk.FileChooserDialog(title="Exportálás", transient_for=self, action=Gtk.FileChooserAction.SAVE)
        dlg.add_buttons("Mégse", Gtk.ResponseType.CANCEL, "Mentés", Gtk.ResponseType.OK)
        dlg.set_current_name("android-monitor.json")
        dlg.set_do_overwrite_confirmation(True)
        if dlg.run() == Gtk.ResponseType.OK:
            try:
                with open(dlg.get_filename(), "w", encoding="utf-8") as f:
                    f.write(self.st.export_json())
                message(self, "Exportálva (jelszavak nélkül)")
            except OSError as e:
                message(self, f"Export sikertelen: {e}", Gtk.MessageType.ERROR)
        dlg.destroy()

    def on_import(self, *_):
        dlg = Gtk.FileChooserDialog(title="Importálás", transient_for=self, action=Gtk.FileChooserAction.OPEN)
        dlg.add_buttons("Mégse", Gtk.ResponseType.CANCEL, "Megnyitás", Gtk.ResponseType.OK)
        if dlg.run() == Gtk.ResponseType.OK:
            try:
                with open(dlg.get_filename(), "r", encoding="utf-8") as f:
                    self.st.import_json(f.read())
                self.refresh_devices()
                message(self, f"Importálva: {len(self.st.devices)} eszköz. A jelszavakat add meg újra "
                              "(közös: Keresés fül, egyedi: Eszközök fül). A beállítások újraindítás után látszanak.")
            except Exception as e:  # noqa
                message(self, f"Import sikertelen: {e}", Gtk.MessageType.ERROR)
        dlg.destroy()

    # --- alkalmazás frissítése

    def _upd(self, text):
        self.upd_status.set_text(text)

    def on_check_update(self, *_):
        if self.busy:
            return
        self.busy = True
        self.upd_btn.set_sensitive(False)
        self._upd("Keresés a GitHubon…")

        def done(info, e):
            self.busy = False
            self.upd_btn.set_sensitive(True)
            if e:
                self._upd("Nem sikerült: " + core.friendly(e))
            elif not core.is_newer(info.version, APP_VERSION):
                self._upd(f"Naprakész vagy ({APP_VERSION}).")
            else:
                self._upd(f"Új verzió érhető el: {info.version}")
                self.offer_update(info)
        bg(core.check_latest, done)

    def offer_update(self, info):
        dlg = Gtk.Dialog(title="Új verzió érhető el", transient_for=self, modal=True)
        dlg.add_button("Mégse", Gtk.ResponseType.CANCEL)
        dlg.add_button("Letöltés és telepítés", Gtk.ResponseType.OK)
        dlg.set_default_size(520, 360)
        area = pad(dlg.get_content_area(), 10)
        area.pack_start(make_label(f"<b>{esc(APP_NAME)} {esc(info.version)}</b>  (telepített: {esc(APP_VERSION)})", markup=True), False, False, 0)
        tv = Gtk.TextView(editable=False, wrap_mode=Gtk.WrapMode.WORD, cursor_visible=False)
        tv.get_buffer().set_text(info.notes.strip() or "(A kiadáshoz nincs leírás.)")
        sw = Gtk.ScrolledWindow()
        sw.set_shadow_type(Gtk.ShadowType.IN)
        sw.add(tv)
        area.pack_start(sw, True, True, 6)
        area.pack_start(make_label("A letöltést a program a SHA256SUMS.txt alapján ellenőrzi, majd lecseréli a régi verziót és újraindul.", dim=True), False, False, 0)
        dlg.show_all()
        ok = dlg.run() == Gtk.ResponseType.OK
        dlg.destroy()
        if ok:
            self.do_update(info)

    def do_update(self, info):
        name = info.appimage_name()
        if not name:
            self._upd("A kiadáshoz nincs x86_64 AppImage csatolva.")
            return
        cache = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "mikrotik-monitor", "update")
        dest = os.path.join(cache, name)
        self.busy = True
        self.upd_btn.set_sensitive(False)
        self._upd("Letöltés…")

        def progress(d, t):
            idle(self._upd, f"Letöltés: {d * 100 // t}%" if t else "Letöltés…")

        def done(path, e):
            self.busy = False
            self.upd_btn.set_sensitive(True)
            if e:
                self._upd("Sikertelen: " + core.friendly(e))
            else:
                self.finish_update(path, info.version)
        bg(lambda: core.download_verified(info, name, dest, progress), done)

    def finish_update(self, path, version):
        if os.environ.get("APPIMAGE"):
            try:
                _install_from(path, version)
                os.remove(path)
            except Exception as e:  # noqa
                self._upd(f"A telepítés nem sikerült: {e}")
                return
            self._upd(f"Frissítve: {version}. Újraindítás…")
            message(self, f"Frissítve a {version} verzióra – a régi verzió lecserélve. Az alkalmazás most újraindul.")
            try:
                os.execv(TARGET, [TARGET])
            except OSError as e:
                self._upd(f"Az újraindítás nem sikerült ({e}); indítsd el újra kézzel.")
        else:
            dl = os.path.expanduser("~/Downloads")
            os.makedirs(dl, exist_ok=True)
            dst = os.path.join(dl, os.path.basename(path))
            shutil.move(path, dst)
            os.chmod(dst, 0o755)
            self._upd(f"Letöltve és ellenőrizve: {dst}")
            message(self, f"A program nem AppImage-ből fut, ezért nem telepítettem.\nAz ellenőrzött új verzió itt van:\n{dst}")

    def on_uninstall(self, *_):
        dlg = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION,
                                buttons=Gtk.ButtonsType.YES_NO,
                                text="Eltávolítod az alkalmazást a rendszerről?\n(A beállításaid megmaradnak.)")
        ok = dlg.run() == Gtk.ResponseType.YES
        dlg.destroy()
        if ok:
            message(self, uninstall_self())
            self.uninstall_btn.set_visible(False)


# ======================================================================

def main():
    args = sys.argv[1:]
    if "--version" in args:
        print(f"{APP_NAME} {APP_VERSION}")
        return 0
    if "--uninstall" in args:
        print(uninstall_self())
        return 0
    GLib.set_prgname(APP_ID)
    GLib.set_application_name(APP_NAME)
    msg = None if "--no-install" in args else install_self()
    win = MainWindow(core.ConfigStore())
    win.show_all()
    win.history_head.set_visible(bool(win.st.history))
    win.rebuild_chips()
    if msg:
        GLib.idle_add(lambda: (message(win, msg), False)[1])
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
