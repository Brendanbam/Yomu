package eu.kanade.tachiyomi.data.backup.restore

import eu.kanade.domain.ui.categoryShelfMaterialKey
import eu.kanade.domain.ui.remapCategoryShelfMaterialKey
import io.kotest.matchers.shouldBe
import org.junit.jupiter.api.Test

class CategoryShelfPreferenceTest {
    @Test
    fun `restore shelf style using restored category IDs instead of backup IDs`() {
        remapCategoryShelfMaterialKey(categoryShelfMaterialKey(4L), mapOf(4L to 8L)) shouldBe
            "yomu_category_shelf_material_8"
    }

    @Test
    fun `unmapped shelves are not applied to unrelated categories`() {
        remapCategoryShelfMaterialKey(categoryShelfMaterialKey(4L), emptyMap()) shouldBe null
        remapCategoryShelfMaterialKey(categoryShelfMaterialKey(0L), emptyMap()) shouldBe
            "yomu_category_shelf_material_0"
        remapCategoryShelfMaterialKey(categoryShelfMaterialKey(0L), mapOf(0L to 2L)) shouldBe
            "yomu_category_shelf_material_2"
        remapCategoryShelfMaterialKey("yomu_shelf_material", emptyMap()) shouldBe "yomu_shelf_material"
        remapCategoryShelfMaterialKey("yomu_category_shelf_material_invalid", emptyMap()) shouldBe null
        remapCategoryShelfMaterialKey(categoryShelfMaterialKey(4L), null) shouldBe null
        remapCategoryShelfMaterialKey(categoryShelfMaterialKey(0L), null) shouldBe
            "yomu_category_shelf_material_0"
    }
}
