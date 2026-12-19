#!/bin/sh
# AppImage építése: ./build-appimage.sh   (eredmény: android.Monitor-1.0-x86_64.AppImage)
set -e
cd "$(dirname "$0")"
VERSION="$(sed -n 's/^APP_VERSION = "\(.*\)"/\1/p' monitor_core.py)"
ARCH="${ARCH:-x86_64}"
APPDIR="build/android.Monitor.AppDir"
rm -rf build && mkdir -p "$APPDIR/usr/share/android.Monitor"
cp monitor_core.py monitor_gtk.py hu.sleepy.monitor.svg hu.sleepy.monitor.png "$APPDIR/usr/share/android.Monitor/"
cp AppRun "$APPDIR/AppRun" && chmod 755 "$APPDIR/AppRun"
cp hu.sleepy.monitor.png "$APPDIR/hu.sleepy.monitor.png"
cp hu.sleepy.monitor.png "$APPDIR/.DirIcon"
cat > "$APPDIR/hu.sleepy.monitor.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=android.Monitor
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
ARCH="$ARCH" APPIMAGE_EXTRACT_AND_RUN=1 "$TOOL" --no-appstream "$APPDIR" "android.Monitor-$VERSION-$ARCH.AppImage"
echo "Kész: android.Monitor-$VERSION-$ARCH.AppImage"
