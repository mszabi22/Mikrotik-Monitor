# Mikrotik Monitor

Mikrotik switchekhez készült eszköz: **Android alkalmazás** és **Linux (GTK3) asztali verzió AppImage-ben**. Megadsz egy MAC címet, a program végigmegy a mentett switcheken, és megmondja, melyik eszköz melyik portján látja. A **Scan** fül a hálózaton éppen online eszközöket listázza (MAC, IP, név), és egy koppintással/kattintással a MAC a keresőmezőbe kerül.

Verzió: lásd a [`VERSION`](VERSION) fájlt · Változások: [`CHANGELOG.md`](CHANGELOG.md) · Licenc: GPL-3.0 · Korábbi neve: android.Monitor

## Funkciók

- **MAC keresés** a switcheken: melyik eszköz, melyik port (név/megjegyzéssel), VLAN
- **RouterOS** switchek (pl. CRS112-8G-4S): RouterOS API (8728, vagy API-SSL 8729) – bridge host tábla, interfész-megjegyzések, szomszédok
- **SwOS** switchek (pl. CSS326-24G-2S+): a SwOS webes végpontjai (`dhost.b`, `link.b`, `sys.b`), HTTP Digest hitelesítéssel
- A típus lehet **Automatikus**: ha az API port nyitva van, RouterOS-ként kezeli, különben SwOS-ként
- **Közös admin felhasználó/jelszó** az egész hálózatra, és **switchenként egyedi felhasználó/jelszó** is megadható (a jelszavak titkosított tárban vannak, exportba nem kerülnek)
- **Keresési előzmények**: a keresések mentődnek (legfeljebb 50, ugyanaz a MAC előre kerül), egyesével törölhetők, vagy egyben; koppintásra a MAC visszakerül a keresőmezőbe
- **Scan fül**: a switchek MAC tábláiban látszó (online) eszközök listája MAC / IP / név / hely szerint, szűrhető; az IP és a név a RouterOS ARP, DHCP lease és szomszéd tábláiból jön (ehhez vedd fel a routert is eszközként, ha az osztja az IP-ket)
- **Felderítés**: MNDP a helyi hálózaton, és **IP-tartomány keresés** (unicast), ami VPN-en át is működik
- Eszközök **telephelyek (csoportok)** szerint; keresni/scannelni egy vagy több telephelyen lehet
- Trönk/uplink felismerés: egy találat végpontnak számít, ha a porton nincs szomszéd eszköz, nem látszik másik switch MAC címe, és nincs rajta sok MAC (küszöb állítható)
- Párhuzamos lekérdezés, hibák eszközönként
- **Alkalmazás frissítése** (Beállítások): megkeresi a legfrissebb GitHub kiadást, letölti, SHA-256-tal ellenőrzi, és lecseréli a régi verziót (Androidon a csomagtelepítővel, Linuxon az AppImage cseréjével + újraindítással)
- Beállítások/eszközlista **export–import** (jelszó nélkül), az Android és a Linux verzió között kompatibilis

## Repo felépítése

```
app/                Android alkalmazás (Kotlin, Jetpack Compose, csomag: hu.sleepy.monitor)
VERSION             a verziószám egyetlen forrása
CHANGELOG.md        változásnapló
signing/            stabil projekt-aláírókulcs (az APK-hoz)
scripts/            set-version.sh
.github/workflows/  kiadási automatizmus
linux/              Linux verzió (Python 3 + GTK3)
  monitor_core.py     közös logika (RouterOS API, SwOS, felderítés, keresés, scan, tárolás)
  monitor_gtk.py      felület + első indításkori telepítés
  build-appimage.sh   AppImage építése
  tests/              tesztek (hamis RouterOS/SwOS szerverekkel) és GUI füstteszt
```

## Linux (AppImage)

```
chmod +x Mikrotik-Monitor-<verzió>-x86_64.AppImage
./Mikrotik-Monitor-<verzió>-x86_64.AppImage
```

**Első indításkor települ a rendszerre**: átmásolja magát a `~/.local/bin/mikrotik-monitor.AppImage` helyre, és létrehozza az alkalmazásmenü-indítót és az ikont (`~/.local/share/applications`, `~/.local/share/icons`). Ezután az eredeti fájl törölhető. Új verziónál a következő indításkor frissíti magát; az 1.0-s (android.Monitor) telepítést és beállításokat átveszi. Eltávolítás: Beállítások fül → „Eltávolítás”, vagy `mikrotik-monitor.AppImage --uninstall`. Telepítés nélküli futtatás: `MONITOR_NO_INSTALL=1` vagy `--no-install`.

Követelmény: a rendszer Python 3 és GTK3 csomagjai (Debian/Ubuntu: `sudo apt install python3-gi gir1.2-gtk-3.0`); az AppImage ezeket nem csomagolja be, így kicsi (~1 MB), és illeszkedik az asztali témához. Ha hiányoznak, az indító üzenetben megmondja. Jelszótár: libsecret (GNOME Keyring/KWallet), ennek hiányában 0600 jogú fájl a `~/.config/mikrotik-monitor` alatt.

Építés: `linux/build-appimage.sh` (az appimagetool-t letölti).

## Kiadás (GitHub Actions)

1. Állítsd be a verziót: `bash scripts/set-version.sh 1.3.0` (a `VERSION` fájl az egyetlen forrás), és vezess be egy `## [1.3.0]` bejegyzést a `CHANGELOG.md`-be.
2. Tedd fel a változásokat GitHubra, majd **Releases → Draft a new release**: a címke legyen `v<VERSION>` (pl. `v1.3.0`), és tedd közzé.
3. A `.github/workflows/build.yml` megépíti az APK-t (`Mikrotik-Monitor-<VERSION>.apk`) és az AppImage-et (`Mikrotik-Monitor-<VERSION>-x86_64.AppImage`), és a `SHA256SUMS.txt`-vel együtt csatolja a kiadáshoz. Az alkalmazások saját frissítése ezt a kiadást használja.

A repó neve a `UPDATE_REPO` (Android: `Updater.kt`, Linux: `linux/monitor_core.py`) állandóban van; átnevezéskor írd át.
Az APK-t a `signing/monitor.jks` projekt-kulccsal írja alá a build (lásd `signing/README.md`), hogy az új verzió a régi fölé települjön.

## Android

1. Nyisd meg a mappát Android Studióban (Ladybug vagy újabb), vagy a gyökérből: `gradle assembleDebug`
2. A Gradle wrapper jar nincs a csomagban (a CI a `gradle-version: 8.9`-et használja); Android Studio kezeli, parancssorban egyszer: `gradle wrapper --gradle-version 8.9`
3. APK: `app/build/outputs/apk/debug/app-debug.apk`

Követelmények: Android 8.0+ (minSdk 26), JDK 17.

## VPN

Az Android app nem valósít meg saját VPN-t: ha a telefonon fut a VPN (WireGuard, OpenVPN stb.), az app forgalma is azon megy. Az MNDP felderítés VPN-en nem működik (nincs broadcast) – használd az **IP-tartomány** keresést, vagy vedd fel kézzel az eszközöket. Lassú VPN esetén növeld az időkorlátot a Beállításokban.

## Switch előkészítése

**RouterOS**: az API szolgáltatásnak futnia kell, és a kliens (VPN) címéről elérhetőnek kell lennie:

```
/ip service print
/ip service set api disabled=no
```

Alapból az API (8728) engedélyezett, de a tűzfal szabályai tilthatják; az `address=` paraméterrel érdemes a menedzsment/VPN alhálózatra szűkíteni. A RouterOS 6.43-nál régebbi verziók nem támogatottak. Az API 8728-on titkosítatlan, ezért csak VPN-en belül vagy megbízható LAN-on használd; az API-SSL-hez (8729) az Androidon tanúsítványt kell rendelni az `api-ssl` szolgáltatáshoz (a Linux verzió a tanúsítvány nélküli módot is megpróbálja).

**SwOS**: a webes felületnek (alapból 80-as port) elérhetőnek kell lennie, Digest hitelesítéssel. Üres jelszónál hagyd üresen a jelszó mezőt.

## Ismert korlátok / ellenőrizendő

- A SwOS MAC tábla portszámozása (0-tól vagy 1-től indul) eszközverziótól függhet: ha a talált port eggyel elcsúszott, kapcsold át a Beállításokban a „portszámozás 1-től indul” opciót. A „nyers SwOS válasz” kapcsolóval megnézhető a switch válasza.
- A Scan „online” = a switchek MAC tábláiban szerepel (az aging idő, alapból kb. 5 perc, számít). Az IP/név csak ott jelenik meg, ahol egy listában lévő RouterOS eszköz ARP/DHCP táblájában szerepel.
- A felderítésnél az IP-tartomány keresés a MikroTik/SwOS web felületet heurisztikával ismeri fel; a lista kézzel szerkeszthető.

## Licenc

GPL-3.0 (a LICENSE fájlt a https://www.gnu.org/licenses/gpl-3.0.txt oldalról másold a gyökérbe).
