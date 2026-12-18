# android.Monitor

Android alkalmazás Mikrotik switchekhez. Az első funkciója a **MAC-cím kereső**: megadsz egy MAC címet, az app végigmegy az összes mentett switchen, és megmondja, melyik eszköz melyik portján látja. Az app később más monitorozó funkciókkal bővül.

## Funkciók

- Közös admin felhasználó/jelszó az egész hálózatra (a jelszó alapból nem tárolódik; kérésre Android Keystore-ral titkosítva menthető)
- **RouterOS** switchek (pl. CRS112-8G-4S): RouterOS API (8728, vagy API-SSL 8729) – bridge host tábla, interfész-megjegyzések, szomszédok (`/ip neighbor`)
- **SwOS** switchek (pl. CSS326-24G-2S+): a SwOS webes végpontjai (`dhost.b`, `link.b`, `sys.b`), HTTP Digest hitelesítéssel
- A típus lehet **Automatikus**: ha az API port nyitva van, RouterOS-ként kezeli, különben SwOS-ként
- **Felderítés**: MNDP (MikroTik Neighbor Discovery) a helyi hálózaton, valamint **IP-tartomány keresés** (unicast TCP/HTTP), ami VPN-en keresztül is működik
- Eszközök **telephelyek (csoportok)** szerint rendezhetők; keresni egy vagy több telephelyen lehet
- Trönk/uplink felismerés: a találat végpontnak számít, ha a porton nincs szomszéd eszköz, nem látszik másik switch MAC címe, és nincs rajta sok MAC (küszöb állítható)
- A switcheket párhuzamosan kérdezi le, hibák eszközönként jelennek meg
- Beállítások és eszközlista export/import (jelszó nélkül), világos/sötét/rendszer téma

## VPN

Az app nem valósít meg saját VPN-t: ha a telefonon fut a VPN (WireGuard, OpenVPN stb.), az app forgalma is azon megy. Teendők:

- A switchek IP címei legyenek elérhetők a VPN-en át
- Az MNDP felderítés VPN-en nem működik (nincs broadcast) – használd az **IP-tartomány** keresést, vagy vedd fel kézzel az eszközöket
- Lassú VPN esetén növeld az időkorlátot a Beállításokban

## Switch előkészítése

**RouterOS**: az API szolgáltatásnak futnia kell, és a telefon (VPN) címéről elérhetőnek kell lennie:

```
/ip service print
/ip service set api disabled=no
```

Alapból az API (8728) engedélyezett, de a tűzfal szabályai tilthatják. Érdemes az `address=` paraméterrel a menedzsment/VPN alhálózatra szűkíteni. A RouterOS 6.43-nál régebbi verziók nem támogatottak. Az API 8728-on titkosítatlan, ezért csak VPN-en belül vagy megbízható LAN-on használd; az API-SSL-hez (8729) a switchen tanúsítványt kell rendelni az `api-ssl` szolgáltatáshoz.

**SwOS**: a webes felületnek (alapból 80-as port) elérhetőnek kell lennie, a bejelentkezés Digest hitelesítéssel történik. Üres jelszó esetén hagyd üresen a jelszó mezőt.

## Ismert korlátok / ellenőrizendő

- A SwOS MAC táblájának portszámozása (0-tól vagy 1-től indul) eszközverziótól függhet. Ha a talált port eggyel elcsúszott, kapcsold át a Beállításokban a „portszámozás 1-től indul” opciót. A „nyers SwOS válasz” kapcsolóval megnézhető a switch nyers válasza.
- Az API-SSL hitelesítés nélküli (anonymous) TLS-sel Androidon nem megy; tanúsítvány kell hozzá.
- A felderítésnél az IP-tartomány keresés a MikroTik/SwOS web felületet heurisztikával ismeri fel; a lista kézzel szerkeszthető.

## Fordítás

1. Nyisd meg a mappát Android Studióban (Ladybug vagy újabb), vagy a gyökérből: `gradle assembleDebug`
2. A Gradle wrapper jar nincs a csomagban; Android Studio automatikusan kezeli, parancssorban egyszer futtasd: `gradle wrapper --gradle-version 8.9`
3. Az APK: `app/build/outputs/apk/debug/app-debug.apk`

Követelmények: Android 8.0+ (minSdk 26), JDK 17.

## Licenc

GPL-3.0 (a LICENSE fájlt a https://www.gnu.org/licenses/gpl-3.0.txt oldalról másold a gyökérbe).
