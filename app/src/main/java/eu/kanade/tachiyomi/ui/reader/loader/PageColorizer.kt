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
import kotlin.time.Duration.Companion.days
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
        networkHelper.client.newBuilder()
            .connectTimeout(3.seconds)
            .readTimeout(60.seconds)
            .callTimeout(90.seconds)
            .build()
    }

    private val cacheDir = File(context.cacheDir, "colorized_pages")

    @Volatile
    private var unreachableUntil = 0L

    init {
        scope.launch(Dispatchers.IO) {
            val expired = System.currentTimeMillis() - CACHE_TTL.inWholeMilliseconds
            cacheDir.listFiles()?.filter { it.lastModified() < expired }?.forEach { it.delete() }
        }
    }

    /** The page from [original], colored when colorizing is on. Blocks while the server works. */
    fun colorize(original: () -> InputStream): InputStream {
        val server = readerPreferences.colorizeServer.get().trim().trimEnd('/')
        if (!readerPreferences.colorizePages.get() || server.isEmpty()) return original()

        val bytes = original().use { it.readBytes() }
        val cached = File(cacheDir, Hash.sha256(bytes))
        if (cached.exists()) {
            cached.setLastModified(System.currentTimeMillis())
            return cached.inputStream()
        }
        if (System.currentTimeMillis() < unreachableUntil || ImageUtil.isAnimatedAndSupported(Buffer().write(bytes))) {
            return bytes.inputStream()
        }

        val colored = try {
            request(server, bytes)
        } catch (e: IOException) {
            logcat(LogPriority.WARN, e) { "Couldn't colorize a page" }
            unreachableUntil = System.currentTimeMillis() + RETRY_AFTER.inWholeMilliseconds
            ContextCompat.getMainExecutor(context).execute { context.toast(MR.strings.yomu_colorize_unreachable) }
            return bytes.inputStream()
        }
        save(cached, colored)
        return colored.inputStream()
    }

    private fun request(server: String, bytes: ByteArray): ByteArray {
        val request = Request.Builder()
            .url("$server/colorize")
            .post(bytes.toRequestBody("application/octet-stream".toMediaType()))
            .build()
        return client.newCall(request).execute().use { response ->
            if (!response.isSuccessful) throw IOException("Colorizer answered ${response.code}")
            response.body.bytes()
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
