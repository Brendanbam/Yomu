package eu.kanade.presentation.reader

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.width
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import tachiyomi.i18n.MR
import tachiyomi.presentation.core.i18n.stringResource

/**
 * Shown while a chapter is colored before it opens, with [progress] being the pages done and the total.
 * [onReadNow] opens it without waiting.
 */
@Composable
fun ColorizingChapterIndicator(
    progress: Pair<Int, Int>,
    onReadNow: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val (done, total) = progress
    Column(
        modifier = modifier,
        verticalArrangement = Arrangement.spacedBy(12.dp, Alignment.CenterVertically),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(
            text = stringResource(MR.strings.yomu_colorizing_chapter, done, total),
            style = MaterialTheme.typography.bodyLarge,
        )
        LinearProgressIndicator(
            progress = { if (total > 0) done.toFloat() / total else 0f },
            modifier = Modifier.width(200.dp),
        )
        TextButton(onClick = onReadNow) {
            Text(stringResource(MR.strings.yomu_colorize_read_now))
        }
    }
}
