package eu.kanade.tachiyomi.ui.reader

import io.kotest.matchers.shouldBe
import org.junit.jupiter.api.Test

class ReaderPositionTest {
    @Test
    fun `restore exact page only for its original chapter`() {
        resolveReaderPage(7L, 7L, 4, 0, 6) shouldBe 4
        resolveReaderPage(8L, 7L, 4, 1, 6) shouldBe 1
    }

    @Test
    fun `clamp saved and requested pages when the chapter has changed`() {
        resolveReaderPage(7L, 7L, 20, 0, 6) shouldBe 5
        resolveReaderPage(8L, 7L, 4, 20, 6) shouldBe 5
        resolveReaderPage(7L, 7L, -1, -1, 6) shouldBe 0
        resolveReaderPage(7L, 7L, 4, 0, 0) shouldBe 0
    }
}
