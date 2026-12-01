package eu.kanade.domain.ui

internal object YomuWindowLayout {
    const val DIVIDER_WIDTH_DP = 48

    fun useTabletUi(widthDp: Int, heightDp: Int): Boolean = widthDp >= 600 && heightDp >= 480

    fun librarySplit(widthDp: Float): SplitFractions? {
        val available = widthDp - DIVIDER_WIDTH_DP
        val minLibrary = if (widthDp >= 840f) 360f else 256f
        val minDetails = 320f
        if (available < minLibrary + minDetails) return null
        val minimum = (minLibrary / available).coerceAtLeast(0.25f)
        val maximum = (1f - minDetails / available).coerceIn(minimum, 0.75f)
        return SplitFractions(minimum, maximum)
    }

    fun gridColumns(preferred: Int, available: Int, minimum: Int, spacing: Int): Int {
        val capacity = ((available + spacing) / (minimum + spacing).coerceAtLeast(1)).coerceAtLeast(1)
        return preferred.coerceIn(1, capacity)
    }

    fun useWideReader(widthDp: Float, heightDp: Float): Boolean {
        if (widthDp <= 0f || heightDp <= 0f) return false
        return widthDp > heightDp || (widthDp >= 600f && widthDp >= heightDp * 0.9f)
    }

    data class SplitFractions(val minimum: Float, val maximum: Float)
}
