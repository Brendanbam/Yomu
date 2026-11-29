package eu.kanade.tachiyomi.ui.reader.loader

import android.content.Context
import androidx.core.content.ContextCompat
import dev.zacsweers.metro.AppScope
import dev.zacsweers.metro.Inject
import dev.zacsweers.metro.SingleIn
import eu.kanade.tachiyomi.network.NetworkHelper
import eu.kanade.tachiyomi.ui.reader.setting.ReaderPreferences
import eu.kanade.tachiyomi.util.lang.Hash
import eu.kanade.tachiyomi.util.system.toast
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import logcat.LogPriority
import mihon.core.metro.AppCoroutineScope
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okio.Buffer
import tachiyomi.core.common.util.system.ImageUtil
import tachiyomi.core.common.util.system.logcat
import tachiyomi.i18n.MR
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.util.concurrent.ConcurrentHashMap
import kotlin.time.Duration.Companion.days
import kotlin.time.Duration.Companion.minutes
import kotlin.time.Duration.Companion.seconds

/**
 * Colors black-and-white pages with the colorizer server on the user's PC (`tools/yomu-colorizer`).
 *
 * Colored pages are kept on disk by the hash of the original, so a page is only sent once. Whenever the server
 * can't be reached the original is shown, and the server isn't tried again for a while so pages don't each wait
 * for a timeout.
 */
@Inject
@SingleIn(AppScope::class)
class PageColorizer(
    private val context: Context,
    private val networkHelper: NetworkHelper,
    private val readerPreferences: ReaderPreferences,
    @AppCoroutineScope scope: CoroutineScope,
) {

    private val client by lazy {
        // Coloring after anime art takes several seconds a page, more for a series' first page
        networkHelper.client.newBuilder()
            .connectTimeout(3.seconds)
            .readTimeout(2.minutes)
            .callTimeout(3.minutes)
            .build()
    }

    private val cacheDir = File(context.cacheDir, "colorized_pages")

    @Volatile
    private var unreachableUntil = 0L

    private val inProgress = ConcurrentHashMap<String, Any>()

    init {
        scope.launch(Dispatchers.IO) {
            val expired = System.currentTimeMillis() - CACHE_TTL.inWholeMilliseconds
            cacheDir.listFiles()?.filter { it.lastModified() < expired }?.forEach { it.delete() }
        }
    }

    val isEnabled: Boolean
        get() = readerPreferences.colorizePages.get() && server.isNotEmpty()

    /** Titles the server has no anime for, which it leaves black and white, so their pages aren't sent again. */
    private val withoutAnime = ConcurrentHashMap.newKeySet<String>()

    /** Whether pages of the manga called [title] may get colored. */
    fun canColor(title: String): Boolean = isEnabled && title !in withoutAnime

    private val server: String
        get() = readerPreferences.colorizeServer.get().trim().trimEnd('/')
            .let { if (it.isEmpty() || "://" in it) it else "http://$it" }

    /**
     * The page from [original], colored when colorizing is on. [title] is the manga's, which the server uses to
     * color it after the manga's anime. Blocks while the server works.
     */
    fun colorize(title: String, original: () -> InputStream): InputStream {
        if (!canColor(title)) return original()

        val bytes = original().use { it.readBytes() }
        val key = Hash.sha256(bytes + title.toByteArray())
        val cached = File(cacheDir, key)
        // The page being read and the chapter being colored ahead can ask for the same page at once
        synchronized(inProgress.computeIfAbsent(key) { Any() }) {
            try {
                return colorize(title, bytes, cached)
            } finally {
                inProgress.remove(key)
            }
        }
    }

    private fun colorize(title: String, bytes: ByteArray, cached: File): InputStream {
        if (cached.exists()) {
            cached.setLastModified(System.currentTimeMillis())
            return cached.inputStream()
        }
        if (System.currentTimeMillis() < unreachableUntil || ImageUtil.isAnimatedAndSupported(Buffer().write(bytes))) {
            return bytes.inputStream()
        }

        val (outcome, colored) = try {
            request(title, bytes)
        } catch (e: IOException) {
            logcat(LogPriority.WARN, e) { "Couldn't colorize a page" }
            unreachableUntil = System.currentTimeMillis() + RETRY_AFTER.inWholeMilliseconds
            ContextCompat.getMainExecutor(context).execute { context.toast(MR.strings.yomu_colorize_unreachable) }
            return bytes.inputStream()
        }
        when (outcome) {
            "anime" -> save(cached, colored)
            "none" -> withoutAnime += title
        }
        return colored.inputStream()
    }

    /** What the server did with the page, as its `X-Colorized` header says, and the page it sent back. */
    private fun request(title: String, bytes: ByteArray): Pair<String?, ByteArray> {
        val url = "$server/colorize".toHttpUrlOrNull()?.newBuilder()
            ?.addQueryParameter("title", title)
            ?.build()
            ?: throw IOException("Not a valid colorizer address: $server")
        val request = Request.Builder()
            .url(url)
            .post(bytes.toRequestBody("application/octet-stream".toMediaType()))
            .build()
        return client.newCall(request).execute().use { response ->
            if (!response.isSuccessful) throw IOException("Colorizer answered ${response.code}")
            response.header("X-Colorized") to response.body.bytes()
        }
    }

    private fun save(file: File, bytes: ByteArray) {
        try {
            cacheDir.mkdirs()
            val temp = File(cacheDir, "${file.name}.tmp")
            temp.writeBytes(bytes)
            temp.renameTo(file)
        } catch (e: IOException) {
            logcat(LogPriority.WARN, e) { "Couldn't cache a colored page" }
        }
    }

    private companion object {
        val RETRY_AFTER = 30.seconds
        val CACHE_TTL = 14.days
    }
}
