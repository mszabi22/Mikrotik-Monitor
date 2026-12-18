package hu.sleepy.monitor

import android.content.Context
import android.net.wifi.WifiManager
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import okhttp3.Request
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.SocketTimeoutException
import java.util.concurrent.atomic.AtomicInteger

/** MikroTik Neighbor Discovery Protocol (UDP 5678) - csak azonos L2 hálózaton működik, VPN-en nem. */
object Mndp {

    fun scan(context: Context, durationMs: Int = 4000): List<Found> {
        val wifi = context.applicationContext.getSystemService(Context.WIFI_SERVICE) as? WifiManager
        val lock = wifi?.createMulticastLock("monitor-mndp")?.also {
            it.setReferenceCounted(false)
            it.acquire()
        }
        val found = LinkedHashMap<String, Found>()
        val sock = DatagramSocket(null)
        try {
            sock.reuseAddress = true
            sock.broadcast = true
            sock.bind(InetSocketAddress(5678))
            sock.soTimeout = 400

            val req = ByteArray(4)
            fun poke() {
                try {
                    sock.send(DatagramPacket(req, req.size, InetAddress.getByName("255.255.255.255"), 5678))
                } catch (_: Exception) {
                }
            }

            poke()
            var lastPoke = System.currentTimeMillis()
            val end = lastPoke + durationMs
            val buf = ByteArray(2048)
            while (System.currentTimeMillis() < end) {
                try {
                    val p = DatagramPacket(buf, buf.size)
                    sock.receive(p)
                    val ip = p.address?.hostAddress ?: continue
                    parse(ip, buf, p.length)?.let { found[ip] = it }
                } catch (_: SocketTimeoutException) {
                }
                val now = System.currentTimeMillis()
                if (now - lastPoke > 1500) {
                    poke()
                    lastPoke = now
                }
            }
        } finally {
            sock.close()
            lock?.release()
        }
        return found.values.toList()
    }

    private fun u16(d: ByteArray, i: Int) = ((d[i].toInt() and 0xFF) shl 8) or (d[i + 1].toInt() and 0xFF)

    private fun parse(ip: String, d: ByteArray, len: Int): Found? {
        if (len <= 4) return null
        var i = 4
        var mac = ""
        var id = ""
        var board = ""
        var ver = ""
        var plat = ""
        while (i + 4 <= len) {
            val t = u16(d, i)
            val l = u16(d, i + 2)
            i += 4
            if (i + l > len) break
            when (t) {
                1 -> if (l == 6) mac = (0 until 6).joinToString("") { "%02X".format(d[i + it]) }
                5 -> id = String(d, i, l, Charsets.UTF_8)
                7 -> ver = String(d, i, l, Charsets.UTF_8)
                8 -> plat = String(d, i, l, Charsets.UTF_8)
                12 -> board = String(d, i, l, Charsets.UTF_8)
            }
            i += l
        }
        if (mac.isEmpty() && id.isEmpty()) return null
        return Found(ip, id.ifBlank { ip }, mac, board, listOf(plat, ver).filter { it.isNotBlank() }.joinToString(" "))
    }
}

/** IP-tartomány átvizsgálása (unicast TCP) - VPN-en keresztül is működik. */
object RangeScan {

    /** "10.0.0.0/24", "10.0.0.1-10.0.0.50" vagy "10.0.0.1-50" -> IP címek listája (max. 1024). */
    fun parseRange(text: String): List<String>? {
        val t = text.trim()
        fun toLong(ip: String): Long? {
            val p = ip.trim().split('.')
            if (p.size != 4) return null
            var r = 0L
            for (x in p) {
                val v = x.toIntOrNull() ?: return null
                if (v !in 0..255) return null
                r = (r shl 8) or v.toLong()
            }
            return r
        }
        fun toIp(v: Long) = "${(v shr 24) and 255}.${(v shr 16) and 255}.${(v shr 8) and 255}.${v and 255}"

        val (start, end) = when {
            t.contains('/') -> {
                val ip = toLong(t.substringBefore('/')) ?: return null
                val bits = t.substringAfter('/').toIntOrNull() ?: return null
                if (bits !in 22..32) return null
                val size = 1L shl (32 - bits)
                val base = ip and (size - 1).inv() and 0xFFFFFFFFL
                if (bits >= 31) base to (base + size - 1) else (base + 1) to (base + size - 2)
            }
            t.contains('-') -> {
                val a = toLong(t.substringBefore('-')) ?: return null
                val rhs = t.substringAfter('-').trim()
                val b: Long = if (rhs.contains('.')) {
                    toLong(rhs) ?: return null
                } else {
                    val last = rhs.toIntOrNull() ?: return null
                    (a and 0xFFFFFF00L) or last.toLong()
                }
                a to b
            }
            else -> {
                val a = toLong(t) ?: return null
                a to a
            }
        }
        if (end < start || end - start + 1 > 1024) return null
        return (start..end).map { toIp(it) }
    }

    suspend fun scan(ips: List<String>, s: AppSettings, onProgress: (Int, Int) -> Unit): List<Found> = coroutineScope {
        val sem = Semaphore(48)
        val done = AtomicInteger(0)
        val client = Http.client(s.scanTimeoutMs)
        ips.map { ip ->
            async(Dispatchers.IO) {
                sem.withPermit {
                    try {
                        probe(ip, s, client)
                    } finally {
                        onProgress(done.incrementAndGet(), ips.size)
                    }
                }
            }
        }.awaitAll().filterNotNull()
    }

    private fun probe(ip: String, s: AppSettings, client: okhttp3.OkHttpClient): Found? {
        if (Switches.portOpen(ip, s.effectiveApiPort, s.scanTimeoutMs)) {
            return Found(ip, ip, "", "", "RouterOS API (${s.effectiveApiPort})")
        }
        return try {
            val req = Request.Builder().url("http://$ip:${s.httpPort}/").build()
            client.newCall(req).execute().use { r ->
                val auth = r.header("WWW-Authenticate").orEmpty()
                val server = r.header("Server").orEmpty()
                val body = if (r.code == 200) r.body?.string().orEmpty().take(4000) else ""
                val hay = "$auth $server $body"
                if (hay.contains("swos", true) || hay.contains("mikrotik", true)) {
                    Found(ip, ip, "", "", "MikroTik web (SwOS?)")
                } else null
            }
        } catch (_: Exception) {
            null
        }
    }
}
