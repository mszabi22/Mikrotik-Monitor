# Aláíró kulcs

A `monitor.jks` egy **nem titkos projekt-kulcs** (jelszó: `monitor`, alias: `monitor`). Azért van a tárolóban, hogy a GitHub
Actions minden buildje ugyanazzal a kulccsal íródjon alá. Így az új verzió az **alkalmazás saját frissítésével is a régi
fölé települ** (ha a kulcs minden futásnál más lenne, az Android elutasítaná a frissítést).

* Személyes használatra ez elég. Aki hozzáfér a kulcshoz, az hozzá tud írni „frissítést" az apphoz, ezért a közzétett kulccsal
  csak olyan APK-t szabad telepíteni, ami tőled származik (a Release `SHA256SUMS.txt` fájljával ellenőrizhető; az app a saját
  frissítésénél ezt automatikusan ellenőrzi).
* Ha ennél erősebb védelmet szeretnél, add meg a repo titkai közt a `MONITOR_KEYSTORE_B64`, `MONITOR_KEYSTORE_PASSWORD`,
  `MONITOR_KEY_ALIAS`, `MONITOR_KEY_PASSWORD` értékeket, és a release buildet a saját titkos kulcsoddal írd alá.
* A kulcs cseréjekor az Android egyszer nem engedi a felülre telepítést: ilyenkor előbb exportáld az eszközlistát
  (Beállítások → Exportálás), töröld az appot, telepítsd az újat, és importáld vissza a listát.
