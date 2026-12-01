package eu.kanade.domain.ui

import io.kotest.matchers.shouldBe
import org.junit.jupiter.api.Test

class YomuWindowLayoutTest {
    @Test
    fun `automatic tablet layout respects the current window and available height`() {
        YomuWindowLayout.useTabletUi(599, 900) shouldBe false
        YomuWindowLayout.useTabletUi(600, 480) shouldBe true
        YomuWindowLayout.useTabletUi(720, 800) shouldBe true
        YomuWindowLayout.useTabletUi(900, 479) shouldBe false
        YomuWindowLayout.useTabletUi(0, 0) shouldBe false
    }

    @Test
    fun `foldable split pane fits two usable columns and its touch target`() {
        YomuWindowLayout.librarySplit(623f) shouldBe null
        val exact = checkNotNull(YomuWindowLayout.librarySplit(624f))
        (exact.minimum <= exact.maximum) shouldBe true
        val split = checkNotNull(YomuWindowLayout.librarySplit(650f))
        val available = 650f - YomuWindowLayout.DIVIDER_WIDTH_DP
        (available * split.minimum >= 256f - 0.01f) shouldBe true
        (available * (1f - split.maximum) >= 320f - 0.01f) shouldBe true
        (split.minimum <= split.maximum) shouldBe true
    }

    @Test
    fun `expanded windows preserve generous library pane width`() {
        val split = checkNotNull(YomuWindowLayout.librarySplit(1000f))
        val available = 1000f - YomuWindowLayout.DIVIDER_WIDTH_DP
        (available * split.minimum >= 360f - 0.01f) shouldBe true
        (available * (1f - split.maximum) >= 320f - 0.01f) shouldBe true
        (0.56f in split.minimum..split.maximum) shouldBe true
    }

    @Test
    fun `cover columns respect the actual space inside a resized pane`() {
        YomuWindowLayout.gridColumns(8, 256, 84, 4) shouldBe 2
        YomuWindowLayout.gridColumns(8, 720, 84, 4) shouldBe 8
        YomuWindowLayout.gridColumns(3, 1000, 84, 4) shouldBe 3
        YomuWindowLayout.gridColumns(8, 40, 84, 4) shouldBe 1
    }

    @Test
    fun `wide reader includes near square foldable screens but not narrow square windows`() {
        YomuWindowLayout.useWideReader(375f, 850f) shouldBe false
        YomuWindowLayout.useWideReader(720f, 760f) shouldBe true
        YomuWindowLayout.useWideReader(760f, 720f) shouldBe true
        YomuWindowLayout.useWideReader(400f, 410f) shouldBe false
        YomuWindowLayout.useWideReader(700f, 1000f) shouldBe false
        YomuWindowLayout.useWideReader(800f, 360f) shouldBe true
        YomuWindowLayout.useWideReader(0f, 0f) shouldBe false
    }
}
