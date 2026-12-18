package hu.sleepy.monitor

import android.annotation.SuppressLint
import java.io.BufferedInputStream
import java.io.BufferedOutputStream
import java.io.Closeable
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.net.InetSocketAddress
import java.net.Socket
import java.security.SecureRandom
import java.security.cert.X509Certificate
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocket
import javax.net.ssl.TrustManager
import javax.net.ssl.X509TrustManager

class ApiException(message: String) : Exception(message)

/**
 * Minimális RouterOS API kliens (RouterOS 6.43+ bejelentkezés).
 * TLS esetén (api-ssl) a tanúsítványt nem ellenőrzi, mert a switchek jellemzően önaláírtat használnak.
 */
class RouterOsApi(
    private val host: String,
    private val port: Int,
    private val tls: Boolean,
    private val timeoutMs: Int
) : Closeable {

    private var socket: Socket? = null
    private var input: InputStream? = null
    private var output: OutputStream? = null

    @SuppressLint("CustomX509TrustManager", "TrustAllX509TrustManager")
    private object TrustAll : X509TrustManager {
        override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) {}
        override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {}
        override fun getAcceptedIssuers(): Array<X509Certificate> = arrayOf()
    }

    fun connect() {
        val plain = Socket()
        plain.connect(InetSocketAddress(host, port), timeoutMs)
        plain.soTimeout = timeoutMs
        val s: Socket = if (tls) {
            val ctx = SSLContext.getInstance("TLS")
            ctx.init(null, arrayOf<TrustManager>(TrustAll), SecureRandom())
            val ssl = ctx.socketFactory.createSocket(plain, host, port, true) as SSLSocket
            ssl.soTimeout = timeoutMs
            ssl.startHandshake()
            ssl
        } else plain
        socket = s
        input = BufferedInputStream(s.getInputStream())
        output = BufferedOutputStream(s.getOutputStream())
    }

    fun login(user: String, pass: String) {
        val r = command("/login", "=name=$user", "=password=$pass")
        if (r.any { it.containsKey("ret") }) {
            throw ApiException("A RouterOS verziója túl régi (6.43 alatti), az app ezt nem támogatja")
        }
    }

    /** Egy parancs végrehajtása; a visszaadott lista minden eleme egy "!re" sor attribútumai. */
    fun command(cmd: String, vararg args: String): List<Map<String, String>> {
        writeWord(cmd)
        for (a in args) writeWord(a)
        writeLen(0)
        output!!.flush()

        val rows = ArrayList<Map<String, String>>()
        var trap: String? = null
        while (true) {
            val sentence = readSentence()
            val type = sentence.firstOrNull() ?: continue
            val attrs = HashMap<String, String>()
            for (w in sentence.drop(1)) {
                if (w.startsWith("=")) {
                    val i = w.indexOf('=', 1)
                    if (i > 0) attrs[w.substring(1, i)] = w.substring(i + 1) else attrs[w.substring(1)] = ""
                }
            }
            when (type) {
                "!re" -> rows.add(attrs)
                "!trap" -> trap = attrs["message"] ?: "ismeretlen hiba"
                "!fatal" -> throw ApiException(sentence.getOrNull(1) ?: "a switch megszakította a kapcsolatot")
                "!done" -> {
                    if (trap != null) throw ApiException(trap)
                    if (attrs.isNotEmpty()) rows.add(attrs)
                    return rows
                }
            }
        }
    }

    // ---- alacsony szint ----

    private fun writeWord(w: String) {
        val b = w.toByteArray(Charsets.UTF_8)
        writeLen(b.size)
        output!!.write(b)
    }

    private fun writeLen(len: Int) {
        val o = output!!
        when {
            len < 0x80 -> o.write(len)
            len < 0x4000 -> {
                val l = len or 0x8000
                o.write(l shr 8); o.write(l)
            }
            len < 0x200000 -> {
                val l = len or 0xC00000
                o.write(l shr 16); o.write(l shr 8); o.write(l)
            }
            len < 0x10000000 -> {
                val l = len or 0xE0000000.toInt()
                o.write(l shr 24); o.write(l shr 16); o.write(l shr 8); o.write(l)
            }
            else -> {
                o.write(0xF0)
                o.write(len shr 24); o.write(len shr 16); o.write(len shr 8); o.write(len)
            }
        }
    }

    private fun readByte(): Int {
        val b = input!!.read()
        if (b < 0) throw IOException("A kapcsolat megszakadt")
        return b
    }

    private fun readLen(): Int {
        val b = readByte()
        return when {
            b and 0x80 == 0 -> b
            b and 0xC0 == 0x80 -> ((b and 0x3F) shl 8) or readByte()
            b and 0xE0 == 0xC0 -> {
                val b2 = readByte(); val b3 = readByte()
                ((b and 0x1F) shl 16) or (b2 shl 8) or b3
            }
            b and 0xF0 == 0xE0 -> {
                val b2 = readByte(); val b3 = readByte(); val b4 = readByte()
                ((b and 0x0F) shl 24) or (b2 shl 16) or (b3 shl 8) or b4
            }
            else -> {
                val b1 = readByte(); val b2 = readByte(); val b3 = readByte(); val b4 = readByte()
                (b1 shl 24) or (b2 shl 16) or (b3 shl 8) or b4
            }
        }
    }

    private fun readBytes(n: Int): ByteArray {
        val buf = ByteArray(n)
        var off = 0
        while (off < n) {
            val r = input!!.read(buf, off, n - off)
            if (r < 0) throw IOException("A kapcsolat megszakadt")
            off += r
        }
        return buf
    }

    private fun readSentence(): List<String> {
        val words = ArrayList<String>()
        while (true) {
            val len = readLen()
            if (len == 0) return words
            words.add(String(readBytes(len), Charsets.UTF_8))
        }
    }

    override fun close() {
        try { socket?.close() } catch (_: Exception) {}
    }
}
