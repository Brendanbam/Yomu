package eu.kanade.tachiyomi.ui.reader

internal fun resolveReaderPage(
    chapterId: Long,
    savedChapterId: Long,
    savedPage: Int,
    requestedPage: Int,
    pageCount: Int,
): Int {
    val page = if (chapterId == savedChapterId && savedPage >= 0) savedPage else requestedPage
    return page.coerceIn(0, (pageCount - 1).coerceAtLeast(0))
}
