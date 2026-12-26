package hu.sleepy.monitor

import android.content.Context
import android.content.Intent
import androidx.core.content.FileProvider
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.security.MessageDigest

/** A GitHub tároló, ahonnan az alkalmazás a kiadásokat letölti. */
const val UPDATE_REPO = "mszabi22/Mikrotik-Monitor"

data class ReleaseInfo(
    val tag: String,
    val version: String,
    val notes: String,
    val htmlUrl: String,
    val apkName: String?,
    val apkUrl: String?,
    val sumsUrl: String?
)

/** Az alkalmazás saját frissítése a legfrissebb GitHub kiadásból (APK + SHA256SUMS.txt ellenőrzés). */
object Updater {

    fun parseVersion(v: String): List<Int> {
        val core = v.trim().removePrefix("v").removePrefix("V").substringBefore('-').substringBefore('+')
        return core.split('.').map { it.toIntOrNull() ?: 0 }
    }

    fun isNewer(remote: String, local: String): Boolean {
        val a = parseVersion(remote)
        val b = parseVersion(local)
        for (i in 0 until maxOf(a.size, b.size)) {
            val x = a.getOrElse(i) { 0 }
            val y = b.getOrElse(i) { 0 }
            if (x != y) return x > y
        }
        return false
    }

    private fun client(readSec: Int): OkHttpClient = Http.client(readSec * 1000).newBuilder()
        .followRedirects(true)
        .followSslRedirects(true)
        .build()

    private fun get(url: String): Request = Request.Builder()
        .url(url)
        .header("User-Agent", "Mikrotik-Monitor")
        .header("Accept", "application/vnd.github+json")
        .build()

    suspend fun latest(): ReleaseInfo = withContext(Dispatchers.IO) {
        client(15).newCall(get("https://api.github.com/repos/$UPDATE_REPO/releases/latest")).execute().use { r ->
            if (r.code == 404) throw ApiException("Még nincs közzétett kiadás a GitHubon")
            if (!r.isSuccessful) throw ApiException("GitHub hiba: HTTP ${r.code}")
            val o = JSONObject(r.body?.string().orEmpty())
            val tag = o.optString("tag_name")
            var apkName: String? = null
            var apkUrl: String? = null
            var sums: String? = null
            val assets = o.optJSONArray("assets") ?: JSONArray()
            for (i in 0 until assets.length()) {
                val a = assets.getJSONObject(i)
                val n = a.optString("name")
                val u = a.optString("browser_download_url")
                if (n.endsWith(".apk")) {
                    apkName = n
                    apkUrl = u
                } else if (n.equals("SHA256SUMS.txt", ignoreCase = true)) {
                    sums = u
                }
            }
            ReleaseInfo(tag, tag.removePrefix("v").removePrefix("V"), o.optString("body"), o.optString("html_url"), apkName, apkUrl, sums)
        }
    }

    fun sha256(f: File): String {
        val md = MessageDigest.getInstance("SHA-256")
        f.inputStream().use { inp ->
            val buf = ByteArray(65536)
            while (true) {
                val n = inp.read(buf)
                if (n < 0) break
                md.update(buf, 0, n)
            }
        }
        return md.digest().joinToString("") { "%02x".format(it) }
    }

    /** A SHA256SUMS.txt ("<hash>  <fájlnév>" sorok) megadott fájlhoz tartozó összege. */
    fun expectedSum(sums: String, fileName: String): String? {
        for (line in sums.lineSequence()) {
            val parts = line.trim().split(Regex("\\s+"), limit = 2)
            if (parts.size == 2 && parts[1].trimStart('*').trim() == fileName) return parts[0]
        }
        return null
    }

    /** Letölti az APK-t a cache/updates mappába, és ellenőrzi az SHA-256 összegét. */
    suspend fun downloadApk(ctx: Context, info: ReleaseInfo, onProgress: (Long, Long) -> Unit): File =
        withContext(Dispatchers.IO) {
            val url = info.apkUrl ?: throw ApiException("A kiadáshoz nincs APK csatolva")
            val name = info.apkName ?: "update.apk"
            val sumsUrl = info.sumsUrl
                ?: throw ApiException("A kiadáshoz nincs SHA256SUMS.txt csatolva – a letöltés ellenőrizhetetlen, ezért megszakítva")
            val c = client(60)
            val sums = c.newCall(get(sumsUrl)).execute().use { it.body?.string().orEmpty() }
            val expected = expectedSum(sums, name)
                ?: throw ApiException("A SHA256SUMS.txt nem tartalmazza a(z) $name összegét")

            val dir = File(ctx.cacheDir, "updates")
            dir.mkdirs()
            dir.listFiles()?.forEach { it.delete() }
            val out = File(dir, name)
            c.newCall(get(url)).execute().use { r ->
                if (!r.isSuccessful) throw ApiException("Letöltési hiba: HTTP ${r.code}")
                val body = r.body ?: throw ApiException("Üres válasz a letöltéskor")
                val total = body.contentLength()
                body.byteStream().use { inp ->
                    out.outputStream().use { o ->
                        val buf = ByteArray(65536)
                        var done = 0L
                        while (true) {
                            val n = inp.read(buf)
                            if (n < 0) break
                            o.write(buf, 0, n)
                            done += n
                            onProgress(done, total)
                        }
                    }
                }
            }
            if (!sha256(out).equals(expected, ignoreCase = true)) {
                out.delete()
                throw ApiException("Az SHA-256 összeg nem egyezik – a letöltés sérült vagy nem hiteles, ezért nem telepítem")
            }
            out
        }

    fun installIntent(ctx: Context, apk: File): Intent {
        val uri = FileProvider.getUriForFile(ctx, "${ctx.packageName}.fileprovider", apk)
        return Intent(Intent.ACTION_VIEW)
            .setDataAndType(uri, "application/vnd.android.package-archive")
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
    }
}
