package hu.sleepy.monitor

import org.json.JSONObject

const val DEFAULT_GROUP = "Általános"

enum class DeviceType(val label: String) {
    AUTO("Automatikus"),
    ROUTEROS("RouterOS"),
    SWOS("SwOS")
}

data class Device(
    val id: String,
    val name: String,
    val ip: String,
    val type: DeviceType = DeviceType.AUTO,
    val group: String = DEFAULT_GROUP,
    /** Az eszköz saját MAC címe (12 hex, nagybetű) - a trönk/uplink felismeréséhez hasznos. Opcionális. */
    val mac: String = "",
    val model: String = ""
) {
    fun toJson(): JSONObject = JSONObject()
        .put("id", id).put("name", name).put("ip", ip)
        .put("type", type.name).put("group", group)
        .put("mac", mac).put("model", model)

    companion object {
        fun fromJson(o: JSONObject) = Device(
            id = o.getString("id"),
            name = o.optString("name"),
            ip = o.getString("ip"),
            type = runCatching { DeviceType.valueOf(o.optString("type", "AUTO")) }.getOrDefault(DeviceType.AUTO),
            group = o.optString("group", DEFAULT_GROUP).ifBlank { DEFAULT_GROUP },
            mac = o.optString("mac"),
            model = o.optString("model")
        )
    }
}

data class AppSettings(
    /** 0 = rendszer, 1 = világos, 2 = sötét */
    val theme: Int = 0,
    val apiPort: Int = 8728,
    val useTls: Boolean = false,
    val tlsPort: Int = 8729,
    val httpPort: Int = 80,
    val timeoutSec: Int = 6,
    /** Ennyi vagy több MAC cím egy porton -> valószínűleg trönk/uplink */
    val uplinkThreshold: Int = 8,
    /** SwOS: a MAC tábla "prt" értéke 1-től indul (alapból 0-tól) */
    val swosOneBased: Boolean = false,
    /** A nyers SwOS válasz mutatása hibakereséshez */
    val debugRaw: Boolean = false,
    /** Felderítésnél egy-egy IP-cím vizsgálatának időkorlátja (ms) */
    val scanTimeoutMs: Int = 1200
) {
    val effectiveApiPort: Int get() = if (useTls) tlsPort else apiPort

    fun toJson(): JSONObject = JSONObject()
        .put("theme", theme).put("apiPort", apiPort).put("useTls", useTls)
        .put("tlsPort", tlsPort).put("httpPort", httpPort).put("timeoutSec", timeoutSec)
        .put("uplinkThreshold", uplinkThreshold).put("swosOneBased", swosOneBased)
        .put("debugRaw", debugRaw).put("scanTimeoutMs", scanTimeoutMs)

    companion object {
        fun fromJson(o: JSONObject): AppSettings {
            val d = AppSettings()
            return AppSettings(
                theme = o.optInt("theme", d.theme),
                apiPort = o.optInt("apiPort", d.apiPort),
                useTls = o.optBoolean("useTls", d.useTls),
                tlsPort = o.optInt("tlsPort", d.tlsPort),
                httpPort = o.optInt("httpPort", d.httpPort),
                timeoutSec = o.optInt("timeoutSec", d.timeoutSec),
                uplinkThreshold = o.optInt("uplinkThreshold", d.uplinkThreshold),
                swosOneBased = o.optBoolean("swosOneBased", d.swosOneBased),
                debugRaw = o.optBoolean("debugRaw", d.debugRaw),
                scanTimeoutMs = o.optInt("scanTimeoutMs", d.scanTimeoutMs)
            )
        }
    }
}

/** Egy sor a switch MAC (host) tábláján. */
data class HostEntry(val mac: String, val port: String, val vlan: String, val local: Boolean = false)

/** Egy switch lekérdezett állapota. */
data class Snapshot(
    val identity: String,
    val ownMacs: Set<String>,
    val entries: List<HostEntry>,
    /** port kulcs -> megjelenített név */
    val portLabels: Map<String, String>,
    /** port kulcs -> a porton látott szomszéd eszköz neve */
    val neighborPorts: Map<String, String>,
    val raw: String? = null
)

data class Hit(
    val port: String,
    val vlan: String,
    val macCountOnPort: Int,
    val uplink: Boolean,
    val self: Boolean,
    val reasons: List<String>
)

data class DeviceResult(
    val device: Device,
    val hits: List<Hit>,
    val error: String?,
    val identity: String?,
    val raw: String?,
    val tableSize: Int
)

/** Felderített eszköz (MNDP vagy IP-tartomány keresés). */
data class Found(
    val ip: String,
    val name: String,
    val mac: String,
    val model: String,
    val info: String
)

object MacUtil {
    /** Bármilyen formátumból 12 hexa jegyű, nagybetűs alakot csinál; érvénytelen esetén null. */
    fun normalize(input: String): String? {
        var t = input.trim()
        if (t.startsWith("0x", ignoreCase = true)) t = t.substring(2)
        val h = t.filter { it in '0'..'9' || it in 'a'..'f' || it in 'A'..'F' }.uppercase()
        return if (h.length == 12) h else null
    }

    fun pretty(hex: String): String = hex.chunked(2).joinToString(":")
}
