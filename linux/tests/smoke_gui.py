#!/usr/bin/env python3
"""GUI füstteszt Xvfb alatt: hamis switchekkel végigvisz egy keresést és egy scant, képernyőképeket ment."""
import os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import test_core as tc
tc.CoreTests.setUpClass()
import monitor_core as core
import monitor_gtk as app
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk

out = sys.argv[1] if len(sys.argv) > 1 else "/tmp/shots"
os.makedirs(out, exist_ok=True)
td = tempfile.mkdtemp()
st = core.ConfigStore(td)
st.settings = tc.CoreTests.s
st.devices = [tc.CoreTests.ros_dev, tc.CoreTests.swos_dev]
st.devices[0].group = "Pécs"; st.devices[1].group = "Budapest"
st.groups = ["Pécs", "Budapest"]
st.user = "admin"
st.save()
st.secrets.set("pw_" + tc.CoreTests.ros_dev.id, tc.ROS_PASS)
win = app.MainWindow(st)
win.set_default_size(980, 720)
win.show_all()
pass
win.rebuild_chips()

def pump(cond, timeout=15):
    t = time.time()
    while time.time() - t < timeout:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        if cond():
            return True
        time.sleep(0.02)
    return False

def shot(name):
    for _ in range(30):
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.01)
    w = win.get_window()
    pb = Gdk.pixbuf_get_from_window(w, 0, 0, w.get_width(), w.get_height())
    pb.savev(os.path.join(out, name + ".png"), "png", [], [])

win.pass_entry.set_text(tc.SWOS_PASS)       # közös jelszó (a SwOS switchhez); a ROS-nak egyedi jelszava van
win.mac_entry.set_text("aa:bb:cc:00:00:03")
win.on_search()
assert pump(lambda: not win.busy and len(win.results_box.get_children()) > 0), "keresés nem fejeződött be"
shot("1_kereses")
assert len(st.history) == 1 and st.history[0].summary.startswith("CSS-Main"), st.history
# előzmény törlése egyesével
win.mac_entry.set_text("aa:bb:cc:00:00:01"); win.on_search()
assert pump(lambda: not win.busy and len(st.history) == 2)
st.delete_history(st.history[1].id); win.refresh_history()
assert len(st.history) == 1

win.nb.set_current_page(1)
win.on_scan()
assert pump(lambda: not win.busy and len(win.scan_store) > 0), "scan nem fejeződött be"
assert len(win.scan_store) == 3, len(win.scan_store)
shot("2_scan")
# kattintás egy scan-soron -> MAC a keresőmezőbe, vissza a keresés fülre
win.scan_tv.row_activated(Gtk.TreePath.new_first(), win.scan_tv.get_column(0))
assert win.nb.get_current_page() == 0
assert core.mac_normalize(win.mac_entry.get_text()) == win.scan_store[0][4].replace(":", "")
print("scan-kattintás után a mezőben:", win.mac_entry.get_text())

win.nb.set_current_page(2)
shot("3_eszkozok")
win.nb.set_current_page(3)
shot("4_beallitasok")
print("SMOKE OK")
