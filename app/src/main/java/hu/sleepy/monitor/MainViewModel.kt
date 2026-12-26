package hu.sleepy.monitor

import android.app.Application
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import android.widget.Toast
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.UUID

const val MAX_HISTORY = 50

class MainViewModel(app: Application) : AndroidViewModel(app) {

    private val store = Store(app)

    var devices by mutableStateOf(store.loadDevices())
        private set
    var groups by mutableStateOf(store.loadGroups())
        private set
    var settings by mutableStateOf(store.loadSettings())
        private set
    var history by mutableStateOf(store.loadHistory())
        private set

    // közös bejelentkezési adatok (azok a switchek használják, amelyeknél nincs egyedi jelszó)
    var user by mutableStateOf("admin")
    var pass by mutableStateOf("")
    var remember by mutableStateOf(false)

    // keresés
    var macInput by mutableStateOf("")
    var selectedGroups by mutableStateOf(setOf<String>())
    var searching by mutableStateOf(false)
        private set
    var progress by mutableStateOf(0 to 0)
        private set
    var results by mutableStateOf<List<DeviceResult>?>(null)
        private set
    var searchError by mutableStateOf<String?>(null)
        private set
    var searchedMac by mutableStateOf("")
        private set

    // scan
    var scanning by mutableStateOf(false)
        private set
    var scanProgress by mutableStateOf(0 to 0)
        private set
    var scanHosts by mutableStateOf<List<NetHost>?>(null)
        private set
    var scanError by mutableStateOf<String?>(null)
        private set
    var scanFilter by mutableStateOf("")
    var scanTime by mutableStateOf(0L)
        private set

    // felderítés
    var discovering by mutableStateOf(false)
        private set
    var discoveryStatus by mutableStateOf("")
        private set
    var found by mutableStateOf<List<Found>?>(null)

    // alkalmazás frissítése
    var updateStatus by mutableStateOf("")
        private set
    var updateInfo by mutableStateOf<ReleaseInfo?>(null)
        private set
    var updateBusy by mutableStateOf(false)
        private set

    init {
        store.loadCreds()?.let {
            user = it.first
            pass = it.second
            remember = true
        }
    }

    fun allGroups(): List<String> =
        (listOf(DEFAULT_GROUP) + groups + devices.map { it.group }).distinct()

    private fun toast(msg: String) =
        Toast.makeText(getApplication<Application>(), msg, Toast.LENGTH_LONG).show()

    // ---------- eszközök / csoportok ----------

    fun devicePassword(id: String): String = store.devicePass(id)

    fun saveDevice(d: Device, password: String) {
        devices = if (devices.any { it.id == d.id }) devices.map { if (it.id == d.id) d else it } else devices + d
        store.saveDevices(devices)
        if (d.ownCreds) store.saveDevicePass(d.id, password) else store.deleteDevicePass(d.id)
    }

    fun deleteDevice(id: String) {
        devices = devices.filter { it.id != id }
        store.saveDevices(devices)
        store.deleteDevicePass(id)
    }

    fun addGroup(name: String) {
        val n = name.trim()
        if (n.isEmpty() || n in allGroups()) return
        groups = groups + n
        store.saveGroups(groups)
    }

    fun removeGroup(name: String) {
        if (name == DEFAULT_GROUP) return
        groups = groups.filter { it != name }
        devices = devices.map { if (it.group == name) it.copy(group = DEFAULT_GROUP) else it }
        selectedGroups = selectedGroups - name
        store.saveGroups(groups)
        store.saveDevices(devices)
    }

    fun updateSettings(f: (AppSettings) -> AppSettings) {
        settings = f(settings)
        store.saveSettings(settings)
    }

    // ---------- közös hitelesítési segéd ----------

    private fun targets(): List<Device> =
        devices.filter { selectedGroups.isEmpty() || it.group in selectedGroups }

    /** Eszközönként a használandó (felhasználó, jelszó); hibaüzenet, ha valami hiányzik. */
    private fun buildCreds(list: List<Device>): Pair<Map<String, Pair<String, String>>, String?> {
        val map = HashMap<String, Pair<String, String>>()
        for (d in list) {
            if (d.ownCreds) {
                if (d.user.isBlank()) return map to "A(z) ${d.name} egyedi felhasználóneve üres"
                map[d.id] = d.user.trim() to store.devicePass(d.id)
            } else {
                if (user.isBlank()) return map to "Add meg az admin felhasználónevet"
                map[d.id] = user.trim() to pass
            }
        }
        return map to null
    }

    private fun persistCreds() {
        if (remember) store.saveCreds(user, pass) else store.clearCreds()
    }

    // ---------- keresés ----------

    fun search() {
        val mac = MacUtil.normalize(macInput)
        if (mac == null) {
            searchError = "Érvénytelen MAC cím (12 hexadecimális jegy kell, bármilyen elválasztóval)"
            return
        }
        val list = targets()
        if (list.isEmpty()) {
            searchError = "Nincs eszköz a kiválasztott telephelyen – vegyél fel eszközöket az Eszközök fülön"
            return
        }
        val (creds, err) = buildCreds(list)
        if (err != null) {
            searchError = err
            return
        }
        persistCreds()
        searchError = null
        searching = true
        results = null
        searchedMac = mac
        progress = 0 to list.size
        viewModelScope.launch {
            val res = try {
                Searcher.search(list, mac, creds, settings) { d, t -> progress = d to t }
            } catch (e: Exception) {
                searchError = e.message ?: "Ismeretlen hiba"
                null
            }
            if (res != null) {
                results = res
                addHistory(mac, summarize(res))
                // ha az eszköz neve még csak az IP, vegyük át a switch saját nevét
                var changed = false
                devices = devices.map { dev ->
                    val ident = res.firstOrNull { it.device.id == dev.id }?.identity
                    if (ident != null && ident.isNotBlank() && dev.name == dev.ip) {
                        changed = true
                        dev.copy(name = ident)
                    } else dev
                }
                if (changed) store.saveDevices(devices)
            }
            searching = false
        }
    }

    private fun summarize(res: List<DeviceResult>): String {
        val ep = res.flatMap { r -> r.hits.filter { !it.uplink && !it.self }.map { r to it } }.firstOrNull()
        if (ep != null) return "${ep.first.identity ?: ep.first.device.name} – ${ep.second.port}"
        if (res.any { it.hits.isNotEmpty() }) return "csak uplinken látszik"
        if (res.all { it.error != null }) return "nem volt elérhető eszköz"
        return "nem található"
    }

    // ---------- előzmények ----------

    private fun addHistory(mac: String, summary: String) {
        val item = HistoryItem(UUID.randomUUID().toString(), mac, System.currentTimeMillis(), summary)
        history = (listOf(item) + history.filter { it.mac != mac }).take(MAX_HISTORY)
        store.saveHistory(history)
    }

    fun deleteHistory(id: String) {
        history = history.filter { it.id != id }
        store.saveHistory(history)
    }

    fun clearHistory() {
        history = emptyList()
        store.saveHistory(history)
    }

    // ---------- scan ----------

    fun scan() {
        val list = targets()
        if (list.isEmpty()) {
            scanError = "Nincs eszköz a kiválasztott telephelyen – vegyél fel eszközöket az Eszközök fülön"
            return
        }
        val (creds, err) = buildCreds(list)
        if (err != null) {
            scanError = err
            return
        }
        persistCreds()
        scanError = null
        scanning = true
        scanProgress = 0 to list.size
        viewModelScope.launch {
            try {
                val out = Searcher.scan(list, creds, settings) { d, t -> scanProgress = d to t }
                scanHosts = out.hosts
                scanTime = System.currentTimeMillis()
                if (out.errors > 0) scanError = "${out.errors}/${out.total} switch nem volt elérhető"
            } catch (e: Exception) {
                scanError = e.message ?: "Ismeretlen hiba"
            }
            scanning = false
        }
    }

    /** Scan-listából kiválasztott MAC a keresőmezőbe. */
    fun pickMac(mac: String) {
        macInput = MacUtil.pretty(mac)
    }

    // ---------- felderítés ----------

    fun discoverMndp() {
        if (discovering) return
        discovering = true
        discoveryStatus = "MNDP felderítés…"
        viewModelScope.launch {
            val list = try {
                withContext(Dispatchers.IO) { Mndp.scan(getApplication<Application>()) }
            } catch (e: Exception) {
                toast("Felderítési hiba: ${e.message}")
                emptyList()
            }
            discovering = false
            if (list.isEmpty()) {
                toast("Nem találtam eszközt. VPN-en az MNDP nem működik – használd az IP-tartomány keresést.")
            } else found = list
        }
    }

    fun scanRange(text: String) {
        val ips = RangeScan.parseRange(text)
        if (ips == null) {
            toast("Érvénytelen tartomány (max. 1024 cím; pl. 192.168.1.0/24)")
            return
        }
        if (discovering) return
        discovering = true
        discoveryStatus = "Keresés: 0/${ips.size}"
        viewModelScope.launch {
            val list = try {
                RangeScan.scan(ips, settings) { d, t -> discoveryStatus = "Keresés: $d/$t" }
            } catch (e: Exception) {
                toast("Hiba: ${e.message}")
                emptyList()
            }
            discovering = false
            if (list.isEmpty()) toast("Nem találtam MikroTik eszközt a tartományban") else found = list
        }
    }

    fun addFound(items: List<Found>, group: String) {
        val g = group.trim().ifBlank { DEFAULT_GROUP }
        if (g !in allGroups()) addGroup(g)
        val existing = devices.map { it.ip }.toSet()
        val added = items.filter { it.ip !in existing }.map {
            Device(UUID.randomUUID().toString(), it.name, it.ip, DeviceType.AUTO, g, it.mac, it.model)
        }
        devices = devices + added
        store.saveDevices(devices)
        found = null
    }

    // ---------- alkalmazás frissítése (GitHub, legfrissebb kiadás) ----------

    fun checkUpdate() {
        if (updateBusy) return
        updateBusy = true
        updateInfo = null
        updateStatus = "Keresés a GitHubon…"
        viewModelScope.launch {
            try {
                val info = Updater.latest()
                if (Updater.isNewer(info.version, BuildConfig.VERSION_NAME)) {
                    updateInfo = info
                    updateStatus = "Új verzió érhető el: ${info.version}"
                } else {
                    updateStatus = "Naprakész vagy (${BuildConfig.VERSION_NAME})."
                }
            } catch (e: Exception) {
                updateStatus = "Nem sikerült: ${Searcher.friendly(e)}"
            }
            updateBusy = false
        }
    }

    fun installUpdate() {
        val info = updateInfo ?: return
        if (updateBusy) return
        val app = getApplication<Application>()
        if (!app.packageManager.canRequestPackageInstalls()) {
            updateStatus = "Engedélyezd az ismeretlen alkalmazások telepítését ennek az appnak, majd nyomd meg újra a gombot."
            app.startActivity(
                Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${app.packageName}"))
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            )
            return
        }
        updateBusy = true
        viewModelScope.launch {
            try {
                updateStatus = "Letöltés…"
                val apk = Updater.downloadApk(app, info) { d, t ->
                    updateStatus = if (t > 0) "Letöltés: ${d * 100 / t}%" else "Letöltés…"
                }
                updateStatus = "Az ellenőrzött APK telepítése indul – a rendszer a régi verziót lecseréli."
                app.startActivity(Updater.installIntent(app, apk))
            } catch (e: Exception) {
                updateStatus = "Sikertelen: ${Searcher.friendly(e)}"
            }
            updateBusy = false
        }
    }

    // ---------- export / import (az asztali verzióval kompatibilis, jelszó nélkül) ----------

    fun exportTo(uri: Uri) {
        try {
            getApplication<Application>().contentResolver.openOutputStream(uri)?.use {
                it.write(store.exportJson(devices, groups, settings).toByteArray())
            }
            toast("Exportálva (jelszavak nélkül)")
        } catch (e: Exception) {
            toast("Export sikertelen: ${e.message}")
        }
    }

    fun importFrom(uri: Uri) {
        try {
            val text = getApplication<Application>().contentResolver.openInputStream(uri)
                ?.use { it.readBytes().toString(Charsets.UTF_8) } ?: return
            val imp = store.parseImport(text)
            devices = imp.devices
            groups = imp.groups
            settings = imp.settings
            store.saveDevices(devices)
            store.saveGroups(groups)
            store.saveSettings(settings)
            toast("Importálva: ${devices.size} eszköz. A jelszavakat add meg újra (közös: Keresés fül, egyedi: Eszközök fül).")
        } catch (e: Exception) {
            toast("Import sikertelen: ${e.message}")
        }
    }
}
