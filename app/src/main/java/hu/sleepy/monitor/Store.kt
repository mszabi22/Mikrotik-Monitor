package hu.sleepy.monitor

import android.content.Context
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import org.json.JSONArray
import org.json.JSONObject

class Store(private val ctx: Context) {

    private val prefs = ctx.getSharedPreferences("monitor", Context.MODE_PRIVATE)

    private val secure by lazy {
        val key = MasterKey.Builder(ctx).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build()
        EncryptedSharedPreferences.create(
            ctx, "monitor_secure", key,
            EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
            EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
        )
    }

    fun loadDevices(): List<Device> = runCatching {
        val arr = JSONArray(prefs.getString("devices", "[]"))
        (0 until arr.length()).map { Device.fromJson(arr.getJSONObject(it)) }
    }.getOrDefault(emptyList())

    fun saveDevices(list: List<Device>) {
        val arr = JSONArray()
        list.forEach { arr.put(it.toJson()) }
        prefs.edit().putString("devices", arr.toString()).apply()
    }

    fun loadGroups(): List<String> = runCatching {
        val arr = JSONArray(prefs.getString("groups", "[]"))
        (0 until arr.length()).map { arr.getString(it) }
    }.getOrDefault(emptyList())

    fun saveGroups(list: List<String>) {
        prefs.edit().putString("groups", JSONArray(list).toString()).apply()
    }

    fun loadSettings(): AppSettings = runCatching {
        AppSettings.fromJson(JSONObject(prefs.getString("settings", "{}")))
    }.getOrDefault(AppSettings())

    fun saveSettings(s: AppSettings) {
        prefs.edit().putString("settings", s.toJson().toString()).apply()
    }

    // ---- jelszó (opcionális, Android Keystore-ral titkosítva) ----

    fun loadCreds(): Pair<String, String>? = runCatching {
        val u = secure.getString("user", null)
        val p = secure.getString("pass", null)
        if (u != null && p != null) u to p else null
    }.getOrNull()

    fun saveCreds(user: String, pass: String) {
        runCatching { secure.edit().putString("user", user).putString("pass", pass).apply() }
    }

    fun clearCreds() {
        runCatching { secure.edit().remove("user").remove("pass").apply() }
    }

    // ---- switchenkénti egyedi jelszó ----

    fun devicePass(id: String): String = runCatching { secure.getString("pw_$id", "") }.getOrNull().orEmpty()

    fun saveDevicePass(id: String, pass: String) {
        runCatching { secure.edit().putString("pw_$id", pass).apply() }
    }

    fun deleteDevicePass(id: String) {
        runCatching { secure.edit().remove("pw_$id").apply() }
    }

    // ---- keresési előzmények ----

    fun loadHistory(): List<HistoryItem> = runCatching {
        val arr = JSONArray(prefs.getString("history", "[]"))
        (0 until arr.length()).map { HistoryItem.fromJson(arr.getJSONObject(it)) }
    }.getOrDefault(emptyList())

    fun saveHistory(list: List<HistoryItem>) {
        val arr = JSONArray()
        list.forEach { arr.put(it.toJson()) }
        prefs.edit().putString("history", arr.toString()).apply()
    }

    // ---- export / import (jelszó nélkül) ----

    fun exportJson(devices: List<Device>, groups: List<String>, settings: AppSettings): String {
        val arr = JSONArray()
        devices.forEach { arr.put(it.toJson()) }
        return JSONObject()
            .put("app", "Mikrotik Monitor")
            .put("version", 1)
            .put("devices", arr)
            .put("groups", JSONArray(groups))
            .put("settings", settings.toJson())
            .toString(2)
    }

    data class Imported(val devices: List<Device>, val groups: List<String>, val settings: AppSettings)

    fun parseImport(text: String): Imported {
        val o = JSONObject(text)
        val da = o.optJSONArray("devices") ?: JSONArray()
        val ga = o.optJSONArray("groups") ?: JSONArray()
        return Imported(
            devices = (0 until da.length()).map { Device.fromJson(da.getJSONObject(it)) },
            groups = (0 until ga.length()).map { ga.getString(it) },
            settings = o.optJSONObject("settings")?.let { AppSettings.fromJson(it) } ?: AppSettings()
        )
    }
}
