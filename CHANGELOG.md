# Változásnapló

A formátum a [Keep a Changelog](https://keepachangelog.com/hu/1.1.0/) szerint készül, a verziózás: `major.minor.patch`.
A verzió egyetlen forrása a gyökérben lévő `VERSION` fájl; a Release címkéje `v<VERSION>`.

## [1.2.0] - 2026-12-26

### Hozzáadva
- **Alkalmazás frissítése** menüpont a Beállításokban (Android és Linux): a GitHubon közzétett legfrissebb kiadást keresi meg,
  megmutatja a kiadás leírását, letölti a fájlt, **ellenőrzi az SHA-256 összegét** a kiadás `SHA256SUMS.txt` fájlja alapján,
  majd telepíti.
  - Android: a letöltött APK-t a rendszer csomagtelepítője a régi verzió fölé telepíti (az első használatkor engedélyezni kell
    az ismeretlen alkalmazások telepítését az apphoz).
  - Linux: az AppImage lecseréli a korábban telepített példányt (`~/.local/bin/mikrotik-monitor.AppImage`), frissíti az
    indítót, és újraindul.
- `VERSION` fájl: a build, a kiadási fájlok neve és az alkalmazások névjegye ebből veszi a verziószámot.
- GitHub Actions workflow új Release közzétételekor: megépíti az APK-t és az AppImage-et, a fájlnevek követik a verziószámot,
  mellé `SHA256SUMS.txt` készül (a bevált android.Radio / Kolibri-Radio minta szerint).
- Stabil projekt-aláírókulcs (`signing/`), hogy az új APK a régi fölé települjön.
- `scripts/set-version.sh`: verziószám beállítása.

### Módosítva
- Az Android APK verziója (`versionName`, `versionCode`) a `VERSION` fájlból számolódik; a Linux verzió a `VERSION` fájlt
  az AppImage-be csomagolja.
- Függőségek igazítva a működő mintához (AGP 8.7.2, Compose BOM 2024.10.01).

### Megjegyzés
- Az 1.2.0 előtti, más kulccsal aláírt APK fölé az új nem települ: egyszer exportáld az eszközlistát, töröld a régi appot,
  telepítsd az újat, és importáld vissza a listát. Ezután a saját frissítés már felülre települ.

## [1.1.0] - 2026-12-20

### Módosítva
- A projekt új neve: **Mikrotik Monitor** (korábban android.Monitor).
- A Linux verzió átveszi az 1.0-s telepítést és beállításokat (`~/.config/android.Monitor` → `~/.config/mikrotik-monitor`).

## [1.0.0] - 2026-12-18

### Hozzáadva
- Switchenként egyedi felhasználónév/jelszó.
- Keresési előzmények (egyesével vagy egyben törölhetők).
- **Scan** fül: a hálózaton online eszközök (MAC, IP, név); rákoppintva a MAC a keresőmezőbe kerül.
- Linux (GTK3) verzió AppImage-ként, amely első indításkor települ a rendszerre.

## [0.1.0] - 2026-12-18

### Hozzáadva
- Első Android verzió: MAC keresés RouterOS (API) és SwOS (HTTP Digest) switcheken, MNDP és IP-tartomány felderítés,
  telephely szerinti csoportok, VPN-en át is.
