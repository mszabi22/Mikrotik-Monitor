#!/bin/sh
# AppImage építése: ./build-appimage.sh   (eredmény: Mikrotik-Monitor-<verzió>-x86_64.AppImage)
set -e
cd "$(dirname "$0")"
# a verzió egyetlen forrása a gyökérben lévő VERSION fájl (CI-ban a VERSION környezeti változó is ezt tartalmazza)
VERSION="$(tr -d '[:space:]' < ../VERSION)"
[ -n "$VERSION" ] || { echo "A ../VERSION fájl üres"; exit 1; }
ARCH="${ARCH:-x86_64}"
APPDIR="build/MikrotikMonitor.AppDir"
rm -rf build && mkdir -p "$APPDIR/usr/share/mikrotik-monitor"
cp monitor_core.py monitor_gtk.py hu.sleepy.monitor.svg hu.sleepy.monitor.png "$APPDIR/usr/share/mikrotik-monitor/"
cp ../VERSION "$APPDIR/usr/share/mikrotik-monitor/VERSION"
cp AppRun "$APPDIR/AppRun" && chmod 755 "$APPDIR/AppRun"
cp hu.sleepy.monitor.png "$APPDIR/hu.sleepy.monitor.png"
cp hu.sleepy.monitor.png "$APPDIR/.DirIcon"
cat > "$APPDIR/hu.sleepy.monitor.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Mikrotik Monitor
GenericName=Mikrotik MAC kereső
Comment=MAC cím keresése Mikrotik (RouterOS / SwOS) switcheken, hálózati scan
Exec=AppRun
Icon=hu.sleepy.monitor
Terminal=false
Categories=Network;Monitor;
StartupWMClass=hu.sleepy.monitor
X-AppImage-Version=$VERSION
DESK
TOOL="${APPIMAGETOOL:-appimagetool}"
command -v "$TOOL" >/dev/null 2>&1 || TOOL="./appimagetool"
if [ ! -x "$TOOL" ]; then
    echo "appimagetool letöltése..."
    curl -L -o appimagetool "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-$ARCH.AppImage"
    chmod +x appimagetool
    TOOL="./appimagetool"
fi
ARCH="$ARCH" APPIMAGE_EXTRACT_AND_RUN=1 "$TOOL" --no-appstream "$APPDIR" "Mikrotik-Monitor-$VERSION-$ARCH.AppImage"
echo "Kész: Mikrotik-Monitor-$VERSION-$ARCH.AppImage"
