package hu.sleepy.monitor

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import okhttp3.Authenticator
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.Route
import java.net.ConnectException
import java.net.InetSocketAddress
import java.net.NoRouteToHostException
import java.net.Socket
import java.net.SocketTimeoutException
import java.net.UnknownHostException
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger

object Http {
    fun client(timeoutMs: Int): OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(timeoutMs.toLong(), TimeUnit.MILLISECONDS)
        .readTimeout(timeoutMs.toLong(), TimeUnit.MILLISECONDS)
        .writeTimeout(timeoutMs.toLong(), TimeUnit.MILLISECONDS)
        .followRedirects(false)
        .retryOnConnectionFailure(false)
        .build()
}

/** HTTP Digest hitelesítés (a SwOS ezt használja). */
class DigestAuthenticator(private val user: String, private val pass: String) : Authenticator {
    private val paramRegex = Regex("""(\w+)\s*=\s*(?:"([^"]*)"|([^,\s]*))""")

    override fun authenticate(route: Route?, response: Response): Request? {
        if (response.request.header("Authorization") != null) return null
        val h = response.headers("WWW-Authenticate").firstOrNull { it.trim().startsWith("Digest", true) }
            ?: return null
        val p = paramRegex.findAll(h.substring(h.indexOf(' ') + 1)).associate {
            it.groupValues[1].lowercase() to it.groupValues[2].ifEmpty { it.groupValues[3] }
        }
        val realm = p["realm"] ?: return null
        val nonce = p["nonce"] ?: return null
        val qop = p["qop"]?.split(',')?.map { it.trim() }?.firstOrNull { it == "auth" }
        val url = response.request.url
        val uri = url.encodedPath + (url.encodedQuery?.let { "?$it" } ?: "")
        val ha1 = md5("$user:$realm:$pass")
        val ha2 = md5("GET:$uri")
        val nc = "00000001"
        val cnonce = ByteArray(8).also { SecureRandom().nextBytes(it) }.joinToString("") { "%02x".format(it) }
        val resp = if (qop != null) md5("$ha1:$nonce:$nc:$cnonce:$qop:$ha2") else md5("$ha1:$nonce:$ha2")
        val sb = StringBuilder("Digest username=\"$user\", realm=\"$realm\", nonce=\"$nonce\", uri=\"$uri\", response=\"$resp\"")
        p["algorithm"]?.let { if (it.isNotBlank()) sb.append(", algorithm=$it") }
        if (qop != null) sb.append(", qop=$qop, nc=$nc, cnonce=\"$cnonce\"")
        p["opaque"]?.let { if (it.isNotEmpty()) sb.append(", opaque=\"$it\"") }
        return response.request.newBuilder().header("Authorization", sb.toString()).build()
    }

    private fun md5(s: String): String =
        MessageDigest.getInstance("MD5").digest(s.toByteArray()).joinToString("") { "%02x".format(it) }
}

object SwOsParser {
    private val kv = Regex("""(\w+):(\[[^\]]*\]|'[^']*'|0x[0-9a-fA-F]+|-?\d+)""")
    private val obj = Regex("""\{[^{}]*\}""")

    /** A SwOS "majdnem JSON" formátumát egyszerű kulcs-érték térképekké alakítja. */
    fun parseObjects(text: String): List<Map<String, String>> =
        obj.findAll(text).map { m ->
            kv.findAll(m.value).associate { it.groupValues[1] to it.groupValues[2] }
        }.toList()

    fun unquote(v: String?): String = v?.trim()?.removeSurrounding("'") ?: ""

    fun intVal(v: String?): Int? {
        val t = v?.trim() ?: return null
        return if (t.startsWith("0x", true)) t.substring(2).toIntOrNull(16) else t.toIntOrNull()
    }

    fun hexToText(h: String): String =
        h.chunked(2).mapNotNull { it.toIntOrNull(16)?.toChar() }.joinToString("")

    fun stringArray(v: String?): List<String> =
        Regex("""'([^']*)'""").findAll(v ?: "").map { it.groupValues[1] }.toList()
}

object Switches {

    fun portOpen(ip: String, port: Int, timeoutMs: Int): Boolean = try {
        Socket().use { it.connect(InetSocketAddress(ip, port), timeoutMs) }
        true
    } catch (_: Exception) {
        false
    }

    fun snapshot(d: Device, user: String, pass: String, s: AppSettings): Snapshot {
        val timeoutMs = s.timeoutSec * 1000
        return when (d.type) {
            DeviceType.ROUTEROS -> rosSnapshot(d, user, pass, s)
            DeviceType.SWOS -> swosSnapshot(d, user, pass, s)
            DeviceType.AUTO -> {
                if (portOpen(d.ip, s.effectiveApiPort, minOf(timeoutMs, 2500))) {
                    rosSnapshot(d, user, pass, s)
                } else {
                    try {
                        swosSnapshot(d, user, pass, s)
                    } catch (e: ApiException) {
                        throw e
                    } catch (e: Exception) {
                        throw ApiException(
                            "Az API port (${s.effectiveApiPort}) zárt, és a SwOS web felület (${s.httpPort}) sem válaszol. " +
                                "RouterOS-en engedélyezd: /ip service enable api"
                        )
                    }
                }
            }
        }
    }

    // ---------------- RouterOS ----------------

    private fun rosSnapshot(d: Device, user: String, pass: String, s: AppSettings): Snapshot {
        RouterOsApi(d.ip, s.effectiveApiPort, s.useTls, s.timeoutSec * 1000).use { api ->
            api.connect()
            api.login(user, pass)
            val identity = api.command("/system/identity/print").firstOrNull()?.get("name") ?: d.name
            val ifaces = api.command("/interface/print", "=.proplist=name,comment,mac-address")
            val hosts = api.command(
                "/interface/bridge/host/print",
                "=.proplist=mac-address,on-interface,vid,local,bridge"
            )
            val nbrs = runCatching {
                api.command("/ip/neighbor/print", "=.proplist=interface,identity,platform,mac-address,address")
            }.getOrDefault(emptyList())

            val labels = HashMap<String, String>()
            val own = HashSet<String>()
            for (i in ifaces) {
                val name = i["name"] ?: continue
                val c = i["comment"].orEmpty()
                labels[name] = if (c.isBlank()) name else "$name ($c)"
                MacUtil.normalize(i["mac-address"].orEmpty())?.let { own += it }
            }
            val entries = hosts.mapNotNull { h ->
                val mac = MacUtil.normalize(h["mac-address"].orEmpty()) ?: return@mapNotNull null
                HostEntry(mac, h["on-interface"].orEmpty(), h["vid"].orEmpty(), h["local"] == "true")
            }
            val nbrPorts = HashMap<String, String>()
            for (n in nbrs) {
                val who = n["identity"]?.ifBlank { null } ?: n["platform"]?.ifBlank { null } ?: n["address"] ?: "ismeretlen"
                for (t in n["interface"].orEmpty().split(',', '/')) {
                    val tt = t.trim()
                    if (tt.isNotEmpty()) nbrPorts[tt] = who
                }
            }

            val arp = runCatching {
                api.command("/ip/arp/print", "=.proplist=address,mac-address,comment")
            }.getOrDefault(emptyList())
            val leases = runCatching {
                api.command("/ip/dhcp-server/lease/print", "=.proplist=address,mac-address,host-name,comment")
            }.getOrDefault(emptyList())

            val info = HashMap<String, NetInfo>()
            fun put(macRaw: String?, ip: String?, name: String?) {
                val mac = MacUtil.normalize(macRaw.orEmpty()) ?: return
                val old = info[mac] ?: NetInfo()
                info[mac] = NetInfo(old.ip.ifBlank { ip.orEmpty() }, old.name.ifBlank { name.orEmpty() })
            }
            leases.forEach { put(it["mac-address"], it["address"], it["host-name"]?.ifBlank { null } ?: it["comment"]) }
            arp.forEach { put(it["mac-address"], it["address"], it["comment"]) }
            nbrs.forEach { n ->
                val ip = (n["address4"] ?: n["address"]).orEmpty().split(',')
                    .firstOrNull { it.contains('.') && !it.contains(':') }
                put(n["mac-address"], ip, n["identity"])
            }
            return Snapshot(identity, own, entries, labels, nbrPorts, null, info)
        }
    }

    // ---------------- SwOS ----------------

    private fun swosGet(c: OkHttpClient, ip: String, port: Int, paths: List<String>): String {
        var last = "nincs válasz"
        for (p in paths) {
            val req = Request.Builder().url("http://$ip:$port$p").build()
            c.newCall(req).execute().use { r ->
                when {
                    r.code == 401 -> throw ApiException("Hibás felhasználónév vagy jelszó (SwOS)")
                    r.isSuccessful -> {
                        val b = r.body?.string().orEmpty()
                        if (b.isNotBlank()) return b
                        last = "üres válasz"
                    }
                    else -> last = "HTTP ${r.code}"
                }
                Unit
            }
        }
        throw ApiException("SwOS: $last")
    }

    private fun swosSnapshot(d: Device, user: String, pass: String, s: AppSettings): Snapshot {
        val client = Http.client(s.timeoutSec * 1000).newBuilder()
            .authenticator(DigestAuthenticator(user, pass)).build()

        val dhost = swosGet(client, d.ip, s.httpPort, listOf("/!dhost.b", "/dhost.b"))
        val link = runCatching { swosGet(client, d.ip, s.httpPort, listOf("/!link.b", "/link.b")) }.getOrNull()
        val sys = runCatching { swosGet(client, d.ip, s.httpPort, listOf("/!sys.b", "/sys.b")) }.getOrNull()

        val names = link?.let { SwOsParser.parseObjects(it).firstOrNull() }
            ?.get("nm")?.let { SwOsParser.stringArray(it).map { h -> SwOsParser.hexToText(h) } }
            .orEmpty()

        val sysObj = sys?.let { SwOsParser.parseObjects(it).firstOrNull() }
        val identity = sysObj?.get("id")?.let { SwOsParser.hexToText(SwOsParser.unquote(it)) }
            ?.ifBlank { null } ?: d.name
        val own = HashSet<String>()
        sysObj?.get("mac")?.let { MacUtil.normalize(SwOsParser.unquote(it)) }?.let { own += it }

        val labels = HashMap<String, String>()
        val entries = ArrayList<HostEntry>()
        for (o in SwOsParser.parseObjects(dhost)) {
            val mac = MacUtil.normalize(SwOsParser.unquote(o["adr"])) ?: continue
            val prt = SwOsParser.intVal(o["prt"]) ?: continue
            val idx = if (s.swosOneBased) prt - 1 else prt
            if (idx < 0) continue
            val key = "p$idx"
            val nm = names.getOrNull(idx).orEmpty()
            val num = idx + 1
            labels[key] = if (nm.isBlank() || nm.equals("Port$num", true)) "Port $num" else "Port $num ($nm)"
            val vid = SwOsParser.intVal(o["vid"])?.toString().orEmpty()
            entries += HostEntry(mac, key, vid)
        }
        val raw = if (s.debugRaw) "dhost.b:\n${dhost.take(2500)}\n\nlink.b:\n${link?.take(1500)}\n\nsys.b:\n${sys?.take(800)}" else null
        return Snapshot(identity, own, entries, labels, emptyMap(), raw)
    }
}

/** Egy switch MAC tábla-bejegyzéseinek besorolása: végpont vagy uplink/trönk. */
class Classifier(private val snap: Snapshot, known: Set<String>, private val threshold: Int) {
    private val byPort = snap.entries.filter { !it.local }.groupBy { it.port }
    private val otherSwitchMacs = known - snap.ownMacs

    fun countOnPort(port: String): Int = byPort[port]?.size ?: 0

    fun reasons(e: HostEntry): List<String> {
        val r = ArrayList<String>()
        snap.neighborPorts[e.port]?.let { r += "szomszéd eszköz: $it" }
        val onPort = byPort[e.port].orEmpty()
        if (onPort.any { it.mac in otherSwitchMacs }) r += "a porton másik switch MAC címe is látszik"
        if (onPort.size >= threshold) r += "${onPort.size} MAC cím a porton"
        return r
    }
}

data class ScanOutcome(val hosts: List<NetHost>, val errors: Int, val total: Int)

object Searcher {

    /** eszköz-azonosító -> (felhasználó, jelszó) */
    suspend fun collect(
        devices: List<Device>,
        creds: Map<String, Pair<String, String>>,
        s: AppSettings,
        onProgress: (done: Int, total: Int) -> Unit
    ): List<Pair<Device, Result<Snapshot>>> = coroutineScope {
        val sem = Semaphore(6)
        val done = AtomicInteger(0)
        devices.map { d ->
            async(Dispatchers.IO) {
                sem.withPermit {
                    val (u, p) = creds[d.id] ?: ("" to "")
                    val r = runCatching { Switches.snapshot(d, u, p, s) }
                    onProgress(done.incrementAndGet(), devices.size)
                    d to r
                }
            }
        }.awaitAll()
    }

    private fun knownMacs(devices: List<Device>, snaps: List<Pair<Device, Result<Snapshot>>>): Set<String> {
        val known = HashSet<String>()
        devices.forEach { if (it.mac.isNotBlank()) known += it.mac }
        snaps.forEach { (_, r) -> r.getOrNull()?.let { known += it.ownMacs } }
        return known
    }

    suspend fun search(
        devices: List<Device>,
        mac: String,
        creds: Map<String, Pair<String, String>>,
        s: AppSettings,
        onProgress: (done: Int, total: Int) -> Unit
    ): List<DeviceResult> {
        val snaps = collect(devices, creds, s, onProgress)
        val known = knownMacs(devices, snaps)
        return snaps.map { (d, r) ->
            r.fold(
                onSuccess = { evaluate(d, it, mac, known, s.uplinkThreshold) },
                onFailure = { DeviceResult(d, emptyList(), friendly(it), null, null, 0) }
            )
        }
    }

    /** Az online eszközök listája: minden, ami a switchek MAC tábláiban szerepel (a switchek saját címei nélkül). */
    suspend fun scan(
        devices: List<Device>,
        creds: Map<String, Pair<String, String>>,
        s: AppSettings,
        onProgress: (done: Int, total: Int) -> Unit
    ): ScanOutcome {
        val snaps = collect(devices, creds, s, onProgress)
        val known = knownMacs(devices, snaps)

        val info = HashMap<String, NetInfo>()
        snaps.forEach { (_, r) ->
            r.getOrNull()?.netInfo?.forEach { (m, n) ->
                val o = info[m] ?: NetInfo()
                info[m] = NetInfo(o.ip.ifBlank { n.ip }, o.name.ifBlank { n.name })
            }
        }

        class Cand(val label: String, val uplink: Boolean)

        val best = LinkedHashMap<String, Cand>()
        for ((d, r) in snaps) {
            val snap = r.getOrNull() ?: continue
            val cl = Classifier(snap, known, s.uplinkThreshold)
            for (e in snap.entries) {
                if (e.local || e.mac in known) continue
                val up = cl.reasons(e).isNotEmpty()
                val label = snap.identity.ifBlank { d.name } + " – " + (snap.portLabels[e.port] ?: e.port) +
                    (if (e.vlan.isNotBlank()) ", VLAN ${e.vlan}" else "")
                val old = best[e.mac]
                if (old == null || (old.uplink && !up)) best[e.mac] = Cand(label, up)
            }
        }
        fun ipKey(ip: String): Long {
            val p = ip.split('.').mapNotNull { it.toIntOrNull() }
            if (p.size != 4) return Long.MAX_VALUE
            return p.fold(0L) { acc, v -> (acc shl 8) or v.toLong() }
        }
        val hosts = best.map { (mac, c) ->
            val n = info[mac] ?: NetInfo()
            NetHost(mac, n.ip, n.name, if (c.uplink) "csak uplinken: ${c.label}" else c.label, !c.uplink)
        }.sortedWith(compareBy({ ipKey(it.ip) }, { it.mac }))
        return ScanOutcome(hosts, snaps.count { it.second.isFailure }, snaps.size)
    }

    private fun evaluate(d: Device, snap: Snapshot, target: String, known: Set<String>, threshold: Int): DeviceResult {
        val cl = Classifier(snap, known, threshold)
        val hits = snap.entries.filter { it.mac == target }.map { e ->
            if (e.local) {
                return@map Hit("saját cím", e.vlan, 0, uplink = false, self = true, reasons = emptyList())
            }
            val reasons = cl.reasons(e)
            Hit(snap.portLabels[e.port] ?: e.port, e.vlan, cl.countOnPort(e.port), reasons.isNotEmpty(), false, reasons)
        }.sortedBy { it.uplink }
        return DeviceResult(d, hits, null, snap.identity, snap.raw, snap.entries.size)
    }

    fun friendly(e: Throwable): String = when (e) {
        is SocketTimeoutException -> "Időtúllépés – az eszköz nem elérhető (VPN?)"
        is ConnectException -> "Kapcsolat elutasítva – a szolgáltatás nincs engedélyezve vagy tűzfal tiltja"
        is NoRouteToHostException -> "Nincs útvonal az eszközhöz (VPN?)"
        is UnknownHostException -> "Ismeretlen cím"
        is ApiException -> e.message ?: "API hiba"
        else -> e.message ?: e.javaClass.simpleName
    }
}
