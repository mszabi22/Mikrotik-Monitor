package hu.sleepy.monitor

import android.app.Application
import android.net.Uri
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

class MainViewModel(app: Application) : AndroidViewModel(app) {

    private val store = Store(app)

    var devices by mutableStateOf(store.loadDevices())
        private set
    var groups by mutableStateOf(store.loadGroups())
        private set
    var settings by mutableStateOf(store.loadSettings())
        private set

    // bejelentkezési adatok (közösek az egész hálózaton)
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

    // felderítés
    var discovering by mutableStateOf(false)
        private set
    var discoveryStatus by mutableStateOf("")
        private set
    var found by mutableStateOf<List<Found>?>(null)

    init {
        store.loadCreds()?.let {
            user = it.first
            pass = it.second
            remember = true
        }
    }

    fun allGroups(): List<String> =
        (listOf(DEFAULT_GROUP) + groups + devices.map { it.group }).distinct()

    private fun toast(msg: String) = Toast.makeText(getApplication(), msg, Toast.LENGTH_LONG).show()

    // ---------- eszközök / csoportok ----------

    fun saveDevice(d: Device) {
        devices = if (devices.any { it.id == d.id }) devices.map { if (it.id == d.id) d else it } else devices + d
        store.saveDevices(devices)
    }

    fun deleteDevice(id: String) {
        devices = devices.filter { it.id != id }
        store.saveDevices(devices)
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

    // ---------- keresés ----------

    fun search() {
        val mac = MacUtil.normalize(macInput)
        if (mac == null) {
            searchError = "Érvénytelen MAC cím (12 hexadecimális jegy kell, bármilyen elválasztóval)"
            return
        }
        val targets = devices.filter { selectedGroups.isEmpty() || it.group in selectedGroups }
        if (targets.isEmpty()) {
            searchError = "Nincs eszköz a kiválasztott telephelyen – vegyél fel eszközöket az Eszközök fülön"
            return
        }
        if (user.isBlank()) {
            searchError = "Add meg az admin felhasználónevet"
            return
        }
        if (remember) store.saveCreds(user, pass) else store.clearCreds()
        searchError = null
        searching = true
        results = null
        searchedMac = mac
        progress = 0 to targets.size
        viewModelScope.launch {
            val res = try {
                Searcher.search(targets, mac, user.trim(), pass, settings) { d, t -> progress = d to t }
            } catch (e: Exception) {
                searchError = e.message ?: "Ismeretlen hiba"
                null
            }
            if (res != null) {
                results = res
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

    // ---------- felderítés ----------

    fun discoverMndp() {
        if (discovering) return
        discovering = true
        discoveryStatus = "MNDP felderítés…"
        viewModelScope.launch {
            val list = try {
                withContext(Dispatchers.IO) { Mndp.scan(getApplication()) }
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

    // ---------- export / import ----------

    fun exportTo(uri: Uri) {
        try {
            getApplication<Application>().contentResolver.openOutputStream(uri)?.use {
                it.write(store.exportJson(devices, groups, settings).toByteArray())
            }
            toast("Exportálva (jelszó nélkül)")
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
            toast("Importálva: ${devices.size} eszköz. A jelszót add meg újra a Keresés fülön.")
        } catch (e: Exception) {
            toast("Import sikertelen: ${e.message}")
        }
    }
}
