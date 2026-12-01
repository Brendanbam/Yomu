package mihon.core.designsystem.utils

import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import eu.kanade.domain.ui.YomuWindowLayout

internal fun adaptiveGridCells(columns: Int, automaticMinSize: Dp): GridCells {
    return if (columns <= 0) GridCells.Adaptive(automaticMinSize) else CappedGridCells(columns)
}

private data class CappedGridCells(val columns: Int) : GridCells {
    override fun Density.calculateCrossAxisCellSizes(availableSize: Int, spacing: Int): List<Int> {
        val count = YomuWindowLayout.gridColumns(columns, availableSize, 84.dp.roundToPx(), spacing)
        return with(GridCells.Fixed(count)) { calculateCrossAxisCellSizes(availableSize, spacing) }
    }
}
