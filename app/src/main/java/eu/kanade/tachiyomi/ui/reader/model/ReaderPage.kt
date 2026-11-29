package eu.kanade.tachiyomi.ui.reader.model

import eu.kanade.tachiyomi.source.model.Page
import java.io.InputStream

open class ReaderPage(
    index: Int,
    url: String = "",
    imageUrl: String? = null,
    stream: (() -> InputStream)? = null,
) : Page(index, url, imageUrl, null) {

    open lateinit var chapter: ReaderChapter

    /** Set by a viewer before the download; filled during [Page.State.DownloadImage]. */
    @Volatile
    var downloadStream: DownloadStream? = null

    /** Applied to the image whenever [stream] is read, e.g. to colorize it. */
    @Volatile
    var streamTransform: ((original: () -> InputStream) -> InputStream)? = null

    var stream: (() -> InputStream)? = stream
        get() {
            val original = field ?: return null
            val transform = streamTransform ?: return original
            return { transform(original) }
        }
}
