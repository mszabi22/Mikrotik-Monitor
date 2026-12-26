package hu.sleepy.monitor

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Menu
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.Checkbox
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.viewmodel.compose.viewModel
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID

const val GITHUB_URL = "https://github.com/mszabi22/Mikrotik-Monitor"

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            val vm: MainViewModel = viewModel()
            MonitorTheme(vm.settings.theme) { App(vm) }
        }
    }
}

@Composable
fun MonitorTheme(mode: Int, content: @Composable () -> Unit) {
    val dark = when (mode) {
        1 -> false
        2 -> true
        else -> isSystemInDarkTheme()
    }
    val scheme = if (dark) darkColorScheme(
        primary = Color(0xFF8FC1FF),
        background = Color(0xFF2C3D57),
        surface = Color(0xFF2C3D57),
        surfaceVariant = Color(0xFF3A4F70),
        onBackground = Color(0xFFF2F5FA),
        onSurface = Color(0xFFF2F5FA),
        onSurfaceVariant = Color(0xFFD5DEEC),
        secondaryContainer = Color(0xFF4A6590),
        onSecondaryContainer = Color(0xFFFFFFFF),
        error = Color(0xFFFF8A80)
    ) else lightColorScheme(primary = Color(0xFF2C5AA0))
    MaterialTheme(colorScheme = scheme, content = content)
}

@Composable
fun App(vm: MainViewModel) {
    var tab by rememberSaveable { mutableIntStateOf(0) }
    Scaffold(
        bottomBar = {
            NavigationBar {
                val tabs = listOf(
                    "Keresés" to Icons.Default.Search,
                    "Scan" to Icons.Default.Refresh,
                    "Eszközök" to Icons.Default.Menu,
                    "Beállítások" to Icons.Default.Settings
                )
                tabs.forEachIndexed { i, (label, icon) ->
                    NavigationBarItem(
                        selected = tab == i,
                        onClick = { tab = i },
                        icon = { Icon(icon, label) },
                        label = { Text(label) }
                    )
                }
            }
        }
    ) { pad ->
        Box(Modifier.padding(pad).statusBarsPadding()) {
            when (tab) {
                0 -> SearchScreen(vm)
                1 -> ScanScreen(vm) { tab = 0 }
                2 -> DevicesScreen(vm)
                else -> SettingsScreen(vm)
            }
        }
    }
}

// ======================= KERESÉS =======================

@Composable
fun SearchScreen(vm: MainViewModel) {
    LazyColumn(
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        item { Text("MAC keresés", fontSize = 22.sp, fontWeight = FontWeight.Bold) }
        item {
            OutlinedTextField(
                value = vm.user, onValueChange = { vm.user = it },
                label = { Text("Közös admin felhasználónév") }, singleLine = true,
                modifier = Modifier.fillMaxWidth()
            )
        }
        item {
            OutlinedTextField(
                value = vm.pass, onValueChange = { vm.pass = it },
                label = { Text("Közös jelszó") }, singleLine = true,
                visualTransformation = PasswordVisualTransformation(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
                modifier = Modifier.fillMaxWidth()
            )
        }
        item {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Checkbox(checked = vm.remember, onCheckedChange = { vm.remember = it })
                Text("Jelszó megjegyzése (Android Keystore-ral titkosítva)")
            }
        }
        item {
            OutlinedTextField(
                value = vm.macInput, onValueChange = { vm.macInput = it },
                label = { Text("Keresett MAC cím") },
                placeholder = { Text("AA:BB:CC:DD:EE:FF") }, singleLine = true,
                modifier = Modifier.fillMaxWidth()
            )
        }
        item { GroupChips(vm) }
        item {
            Button(onClick = { vm.search() }, enabled = !vm.searching, modifier = Modifier.fillMaxWidth()) {
                val (d, t) = vm.progress
                Text(if (vm.searching) "Keresés… $d/$t" else "Keresés")
            }
        }
        vm.searchError?.let { e ->
            item { Text(e, color = MaterialTheme.colorScheme.error) }
        }
        resultItems(vm)
        historyItems(vm)
    }
}

fun fmtTime(t: Long): String = SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.getDefault()).format(Date(t))

@Composable
fun GroupChips(vm: MainViewModel) {
    val groups = vm.allGroups()
    if (groups.size <= 1) return
    Column {
        Text("Telephely", fontWeight = FontWeight.Medium)
        Row(
            Modifier.horizontalScroll(rememberScrollState()).padding(top = 4.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            FilterChip(
                selected = vm.selectedGroups.isEmpty(),
                onClick = { vm.selectedGroups = emptySet() },
                label = { Text("Mind") }
            )
            groups.forEach { g ->
                FilterChip(
                    selected = g in vm.selectedGroups,
                    onClick = {
                        vm.selectedGroups =
                            if (g in vm.selectedGroups) vm.selectedGroups - g else vm.selectedGroups + g
                    },
                    label = { Text(g) }
                )
            }
        }
    }
}

private fun LazyListScope.historyItems(vm: MainViewModel) {
    if (vm.history.isEmpty()) return
    item {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Előzmények", fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
            TextButton(onClick = { vm.clearHistory() }) { Text("Mind törlése") }
        }
    }
    items(vm.history, key = { it.id }) { h ->
        Card(Modifier.fillMaxWidth().clickable { vm.macInput = MacUtil.pretty(h.mac) }) {
            Row(Modifier.padding(start = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f).padding(vertical = 8.dp)) {
                    Text(MacUtil.pretty(h.mac), fontWeight = FontWeight.Medium)
                    Text(
                        fmtTime(h.time) + " • " + h.summary,
                        fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
                IconButton(onClick = { vm.deleteHistory(h.id) }) { Icon(Icons.Default.Close, "Törlés") }
            }
        }
    }
}

// ======================= SCAN =======================

@Composable
fun ScanScreen(vm: MainViewModel, onPick: () -> Unit) {
    val hosts = vm.scanHosts
    val q = vm.scanFilter.trim().lowercase()
    val qm = q.filter { it.isLetterOrDigit() }
    val shown = hosts?.filter {
        q.isEmpty() ||
            (qm.isNotEmpty() && it.mac.lowercase().contains(qm)) ||
            it.ip.contains(q) || it.name.lowercase().contains(q) || it.location.lowercase().contains(q)
    }
    LazyColumn(
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp)
    ) {
        item { Text("Scan", fontSize = 22.sp, fontWeight = FontWeight.Bold) }
        item {
            Text(
                "A mentett switchek MAC tábláiban látszó (online) eszközöket listázza. Az IP címet és a nevet a " +
                    "RouterOS ARP/DHCP tábláiból veszi, ha van ilyen eszköz a listában (pl. a router). " +
                    "A bejelentkezés a Keresés fülön megadott közös adatokkal, vagy eszközönként egyedileg történik.",
                fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }
        item { GroupChips(vm) }
        item {
            Button(onClick = { vm.scan() }, enabled = !vm.scanning, modifier = Modifier.fillMaxWidth()) {
                val (d, t) = vm.scanProgress
                Text(if (vm.scanning) "Lekérdezés… $d/$t" else "Online eszközök listázása")
            }
        }
        vm.scanError?.let { e -> item { Text(e, color = MaterialTheme.colorScheme.error) } }
        if (hosts != null) {
            item {
                OutlinedTextField(
                    value = vm.scanFilter, onValueChange = { vm.scanFilter = it },
                    label = { Text("Szűrés (név, IP, MAC, hely)") }, singleLine = true,
                    modifier = Modifier.fillMaxWidth()
                )
            }
            item {
                Text(
                    "${shown?.size ?: 0} / ${hosts.size} eszköz • ${fmtTime(vm.scanTime)} • Koppints egy sorra: a MAC a keresőmezőbe kerül",
                    fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            items(shown.orEmpty(), key = { it.mac }) { h ->
                Card(Modifier.fillMaxWidth().clickable { vm.pickMac(h.mac); onPick() }) {
                    Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Text(h.name.ifBlank { "(ismeretlen név)" }, fontWeight = FontWeight.Medium)
                        Text(
                            listOf(h.ip.ifBlank { "nincs IP" }, MacUtil.pretty(h.mac)).joinToString(" • "),
                            fontSize = 13.sp
                        )
                        Text(
                            h.location, fontSize = 12.sp,
                            color = if (h.endpoint) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.error
                        )
                    }
                }
            }
        }
    }
}

private fun LazyListScope.resultItems(vm: MainViewModel) {
    val res = vm.results ?: return
    val endpoints = res.flatMap { r -> r.hits.filter { !it.uplink && !it.self }.map { r to it } }
    val anyHit = res.any { it.hits.isNotEmpty() }
    val errors = res.count { it.error != null }

    item {
        Card(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(MacUtil.pretty(vm.searchedMac), fontWeight = FontWeight.Bold)
                when {
                    endpoints.isNotEmpty() -> {
                        Text("Valószínű helye:", color = MaterialTheme.colorScheme.primary, fontWeight = FontWeight.Bold)
                        endpoints.forEach { (r, h) ->
                            Text("• ${r.identity ?: r.device.name} (${r.device.ip}) – ${h.port}" +
                                if (h.vlan.isNotBlank()) ", VLAN ${h.vlan}" else "")
                        }
                    }
                    anyHit -> Text(
                        "Csak trönk/uplink porton (vagy a switch saját címeként) látszik. A végpont olyan " +
                            "eszközön lehet, ami nincs a listán vagy nem elérhető."
                    )
                    errors == res.size -> Text("Egyik eszköz sem volt elérhető.", color = MaterialTheme.colorScheme.error)
                    else -> Text(
                        "Egyik elérhető switchen sem látszik." +
                            if (errors > 0) " ($errors eszköz nem volt elérhető.)" else ""
                    )
                }
            }
        }
    }
    items(res) { r ->
        Card(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text("${r.identity ?: r.device.name}  •  ${r.device.ip}", fontWeight = FontWeight.Medium)
                Text(r.device.group + " • " + r.device.type.label, fontSize = 12.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                when {
                    r.error != null -> Text(r.error, color = MaterialTheme.colorScheme.error)
                    r.hits.isEmpty() -> Text("Nem látja (${r.tableSize} bejegyzés a MAC táblában)")
                    else -> r.hits.forEach { h ->
                        val kind = when {
                            h.self -> "a switch saját címe"
                            h.uplink -> "uplink/trönk – " + h.reasons.joinToString("; ")
                            else -> "végpont (${h.macCountOnPort} MAC a porton)"
                        }
                        Text(
                            "${h.port}" + (if (h.vlan.isNotBlank()) ", VLAN ${h.vlan}" else "") + " – $kind",
                            fontWeight = if (!h.uplink && !h.self) FontWeight.Bold else FontWeight.Normal
                        )
                    }
                }
                r.raw?.let { Text(it, fontSize = 10.sp, color = MaterialTheme.colorScheme.onSurfaceVariant) }
            }
        }
    }
}

// ======================= ESZKÖZÖK =======================

@Composable
fun DevicesScreen(vm: MainViewModel) {
    var editing by remember { mutableStateOf<Device?>(null) }
    var showNew by remember { mutableStateOf(false) }
    var showGroups by remember { mutableStateOf(false) }
    var showRange by remember { mutableStateOf(false) }

    LazyColumn(
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp)
    ) {
        item { Text("Eszközök", fontSize = 22.sp, fontWeight = FontWeight.Bold) }
        item {
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilledTonalButton(onClick = { showNew = true }) { Text("Új eszköz") }
                FilledTonalButton(onClick = { vm.discoverMndp() }, enabled = !vm.discovering) { Text("Felderítés (helyi háló)") }
                FilledTonalButton(onClick = { showRange = true }, enabled = !vm.discovering) { Text("IP-tartomány (VPN)") }
                FilledTonalButton(onClick = { showGroups = true }) { Text("Telephelyek") }
            }
        }
        if (vm.discovering) item { Text(vm.discoveryStatus, color = MaterialTheme.colorScheme.primary) }
        if (vm.devices.isEmpty()) {
            item { Text("Még nincs eszköz. Használd a felderítést, vagy add hozzá kézzel.") }
        }
        vm.allGroups().forEach { g ->
            val inGroup = vm.devices.filter { it.group == g }
            if (inGroup.isNotEmpty()) {
                item { Text(g, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.primary, modifier = Modifier.padding(top = 8.dp)) }
                items(inGroup, key = { it.id }) { d ->
                    Card(Modifier.fillMaxWidth().clickable { editing = d }) {
                        Row(Modifier.padding(start = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                            Column(Modifier.weight(1f).padding(vertical = 10.dp)) {
                                Text(d.name, fontWeight = FontWeight.Medium)
                                Text(
                                    (listOf(d.ip, d.type.label, d.model) + (if (d.ownCreds) listOf("egyedi jelszó") else emptyList())).filter { it.isNotBlank() }.joinToString(" • "),
                                    fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant
                                )
                            }
                            IconButton(onClick = { vm.deleteDevice(d.id) }) { Icon(Icons.Default.Delete, "Törlés") }
                        }
                    }
                }
            }
        }
    }

    val initPass = remember(editing) { editing?.let { if (it.ownCreds) vm.devicePassword(it.id) else "" } ?: "" }
    if (showNew || editing != null) {
        DeviceDialog(
            init = editing, groups = vm.allGroups(), initPass = initPass,
            onDismiss = { showNew = false; editing = null },
            onSave = { d, pw -> vm.saveDevice(d, pw); showNew = false; editing = null }
        )
    }
    if (showGroups) GroupsDialog(vm) { showGroups = false }
    if (showRange) {
        RangeDialog(onDismiss = { showRange = false }, onStart = { showRange = false; vm.scanRange(it) })
    }
    vm.found?.let { list -> FoundDialog(vm, list) }
}

@Composable
fun DeviceDialog(init: Device?, groups: List<String>, initPass: String, onDismiss: () -> Unit, onSave: (Device, String) -> Unit) {
    var name by remember { mutableStateOf(init?.name ?: "") }
    var ip by remember { mutableStateOf(init?.ip ?: "") }
    var type by remember { mutableStateOf(init?.type ?: DeviceType.AUTO) }
    var group by remember { mutableStateOf(init?.group ?: DEFAULT_GROUP) }
    var mac by remember { mutableStateOf(init?.mac?.let { MacUtil.pretty(it) } ?: "") }
    var own by remember { mutableStateOf(init?.ownCreds ?: false) }
    var duser by remember { mutableStateOf(init?.user ?: "") }
    var dpass by remember { mutableStateOf(initPass) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(if (init == null) "Új eszköz" else "Eszköz szerkesztése") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(name, { name = it }, label = { Text("Név (üres = a switch neve)") }, singleLine = true)
                OutlinedTextField(ip, { ip = it }, label = { Text("IP cím") }, singleLine = true)
                OutlinedTextField(mac, { mac = it }, label = { Text("Saját MAC (opcionális)") }, singleLine = true)
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Checkbox(checked = own, onCheckedChange = { own = it })
                    Text("Egyedi bejelentkezés ennél a switchnél")
                }
                if (own) {
                    OutlinedTextField(duser, { duser = it }, label = { Text("Felhasználónév") }, singleLine = true)
                    OutlinedTextField(
                        dpass, { dpass = it }, label = { Text("Jelszó (titkosítva tárolva)") }, singleLine = true,
                        visualTransformation = PasswordVisualTransformation(),
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password)
                    )
                }
                Text("Típus", fontWeight = FontWeight.Medium)
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    DeviceType.values().forEach { t ->
                        FilterChip(selected = type == t, onClick = { type = t }, label = { Text(t.label) })
                    }
                }
                Text("Telephely", fontWeight = FontWeight.Medium)
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    groups.forEach { g ->
                        FilterChip(selected = group == g, onClick = { group = g }, label = { Text(g) })
                    }
                }
                OutlinedTextField(group, { group = it }, label = { Text("Telephely neve (újat is írhatsz)") }, singleLine = true)
            }
        },
        confirmButton = {
            TextButton(
                enabled = ip.isNotBlank() && (!own || duser.isNotBlank()),
                onClick = {
                    onSave(
                        Device(
                            id = init?.id ?: UUID.randomUUID().toString(),
                            name = name.ifBlank { ip.trim() },
                            ip = ip.trim(),
                            type = type,
                            group = group.trim().ifBlank { DEFAULT_GROUP },
                            mac = MacUtil.normalize(mac) ?: "",
                            model = init?.model ?: "",
                            ownCreds = own,
                            user = if (own) duser.trim() else ""
                        ),
                        dpass
                    )
                }
            ) { Text("Mentés") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Mégse") } }
    )
}

@Composable
fun GroupsDialog(vm: MainViewModel, onDismiss: () -> Unit) {
    var newName by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Telephelyek") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                vm.allGroups().forEach { g ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("$g (${vm.devices.count { it.group == g }})", Modifier.weight(1f))
                        if (g != DEFAULT_GROUP) {
                            IconButton(onClick = { vm.removeGroup(g) }) { Icon(Icons.Default.Delete, "Törlés") }
                        }
                    }
                }
                HorizontalDivider(Modifier.padding(vertical = 8.dp))
                OutlinedTextField(newName, { newName = it }, label = { Text("Új telephely") }, singleLine = true)
                TextButton(onClick = { vm.addGroup(newName); newName = "" }, enabled = newName.isNotBlank()) {
                    Text("Hozzáadás")
                }
                Text("Törléskor az eszközök az „$DEFAULT_GROUP” csoportba kerülnek.", fontSize = 12.sp)
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text("Kész") } }
    )
}

@Composable
fun RangeDialog(onDismiss: () -> Unit, onStart: (String) -> Unit) {
    var text by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("IP-tartomány keresés") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Működik VPN-en át is. Max. 1024 cím.", fontSize = 13.sp)
                OutlinedTextField(
                    text, { text = it }, singleLine = true,
                    label = { Text("Tartomány") },
                    placeholder = { Text("192.168.1.0/24 vagy 10.0.0.1-50") }
                )
            }
        },
        confirmButton = { TextButton(enabled = text.isNotBlank(), onClick = { onStart(text) }) { Text("Indítás") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Mégse") } }
    )
}

@Composable
fun FoundDialog(vm: MainViewModel, list: List<Found>) {
    val existing = vm.devices.map { it.ip }.toSet()
    var selected by remember { mutableStateOf(list.filter { it.ip !in existing }.map { it.ip }.toSet()) }
    var group by remember { mutableStateOf(DEFAULT_GROUP) }
    AlertDialog(
        onDismissRequest = { vm.found = null },
        title = { Text("Talált eszközök (${list.size})") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                list.forEach { f ->
                    val saved = f.ip in existing
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Checkbox(
                            checked = f.ip in selected && !saved,
                            enabled = !saved,
                            onCheckedChange = { c -> selected = if (c) selected + f.ip else selected - f.ip }
                        )
                        Column {
                            Text(f.name + if (saved) " (már mentve)" else "")
                            Text(
                                listOf(f.ip, f.model, f.info).filter { it.isNotBlank() }.joinToString(" • "),
                                fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                        }
                    }
                }
                HorizontalDivider(Modifier.padding(vertical = 8.dp))
                Text("Telephely", fontWeight = FontWeight.Medium)
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    vm.allGroups().forEach { g ->
                        FilterChip(selected = group == g, onClick = { group = g }, label = { Text(g) })
                    }
                }
                OutlinedTextField(group, { group = it }, label = { Text("Telephely neve") }, singleLine = true)
            }
        },
        confirmButton = {
            TextButton(
                enabled = selected.isNotEmpty(),
                onClick = { vm.addFound(list.filter { it.ip in selected }, group) }
            ) { Text("Mentés") }
        },
        dismissButton = { TextButton(onClick = { vm.found = null }) { Text("Mégse") } }
    )
}

// ======================= BEÁLLÍTÁSOK =======================

@Composable
fun NumField(label: String, value: Int, onChange: (Int) -> Unit) {
    var t by remember(value) { mutableStateOf(value.toString()) }
    OutlinedTextField(
        value = t,
        onValueChange = { t = it; it.toIntOrNull()?.let(onChange) },
        label = { Text(label) }, singleLine = true,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
        modifier = Modifier.fillMaxWidth()
    )
}

@Composable
private fun SwitchRow(text: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(text, Modifier.weight(1f))
        Switch(checked = checked, onCheckedChange = onChange)
    }
}

@Composable
fun SettingsScreen(vm: MainViewModel) {
    val s = vm.settings
    val uri = LocalUriHandler.current
    val exportLauncher = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/json")) {
        if (it != null) vm.exportTo(it)
    }
    val importLauncher = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) {
        if (it != null) vm.importFrom(it)
    }
    LazyColumn(
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        item { Text("Beállítások", fontSize = 22.sp, fontWeight = FontWeight.Bold) }
        item {
            Text("Téma", fontWeight = FontWeight.Medium)
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf("Rendszer", "Világos", "Sötét").forEachIndexed { i, l ->
                    FilterChip(selected = s.theme == i, onClick = { vm.updateSettings { it.copy(theme = i) } }, label = { Text(l) })
                }
            }
        }
        item { HorizontalDivider() }
        item { Text("Kapcsolat", fontWeight = FontWeight.Bold) }
        item { NumField("RouterOS API port", s.apiPort) { v -> vm.updateSettings { it.copy(apiPort = v) } } }
        item { SwitchRow("API-SSL használata (TLS, tanúsítvány nem ellenőrzött)", s.useTls) { v -> vm.updateSettings { it.copy(useTls = v) } } }
        item { NumField("API-SSL port", s.tlsPort) { v -> vm.updateSettings { it.copy(tlsPort = v) } } }
        item { NumField("SwOS web port", s.httpPort) { v -> vm.updateSettings { it.copy(httpPort = v) } } }
        item { NumField("Időkorlát kapcsolatonként (mp) – VPN-en legyen nagyobb", s.timeoutSec) { v -> vm.updateSettings { it.copy(timeoutSec = v.coerceIn(1, 60)) } } }
        item { NumField("Felderítés időkorlát / IP (ms)", s.scanTimeoutMs) { v -> vm.updateSettings { it.copy(scanTimeoutMs = v.coerceIn(200, 10000)) } } }
        item { HorizontalDivider() }
        item { Text("Trönk/uplink felismerés", fontWeight = FontWeight.Bold) }
        item { NumField("Ennyi MAC egy porton → uplinknek számít", s.uplinkThreshold) { v -> vm.updateSettings { it.copy(uplinkThreshold = v.coerceAtLeast(2)) } } }
        item { SwitchRow("SwOS: a portszámozás 1-től indul a MAC táblában", s.swosOneBased) { v -> vm.updateSettings { it.copy(swosOneBased = v) } } }
        item { SwitchRow("Hibakeresés: nyers SwOS válasz mutatása", s.debugRaw) { v -> vm.updateSettings { it.copy(debugRaw = v) } } }
        item { HorizontalDivider() }
        item { Text("Eszközlista mentése", fontWeight = FontWeight.Bold) }
        item {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = { exportLauncher.launch("android-monitor.json") }) { Text("Exportálás") }
                OutlinedButton(onClick = { importLauncher.launch(arrayOf("application/json", "*/*")) }) { Text("Importálás") }
            }
            Text("Jelszó nem kerül az exportba (a fájl az asztali verzióval is kompatibilis); importálás után add meg újra.", fontSize = 12.sp)
        }
        item { HorizontalDivider() }
        item { Text("Alkalmazás frissítése", fontWeight = FontWeight.Bold) }
        item {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text("Telepített verzió: ${BuildConfig.VERSION_NAME}")
                Button(onClick = { vm.checkUpdate() }, enabled = !vm.updateBusy) {
                    Text(if (vm.updateBusy) "Folyamatban…" else "Frissítés keresése")
                }
                if (vm.updateStatus.isNotBlank()) Text(vm.updateStatus, fontSize = 13.sp)
                vm.updateInfo?.let { info ->
                    Text("Új verzió: ${info.version}", fontWeight = FontWeight.Medium)
                    if (info.notes.isNotBlank()) {
                        Text(info.notes.take(1500), fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    Button(onClick = { vm.installUpdate() }, enabled = !vm.updateBusy && info.apkUrl != null) {
                        Text("Letöltés és telepítés")
                    }
                    if (info.apkUrl == null) Text("A kiadáshoz nincs APK csatolva.", color = MaterialTheme.colorScheme.error)
                }
            }
        }
        item { HorizontalDivider() }
        item { Text("Névjegy", fontWeight = FontWeight.Bold) }
        item {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text("Mikrotik Monitor ${BuildConfig.VERSION_NAME}")
                Text("Mikrotik switch MAC-kereső és hálózati scan (RouterOS API + SwOS). Licenc: GPL-3.0", fontSize = 13.sp)
                TextButton(onClick = { uri.openUri(GITHUB_URL) }) { Text("GitHub") }
            }
        }
    }
}
