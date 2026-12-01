package eu.kanade.domain.ui

import tachiyomi.domain.category.model.Category

private const val CATEGORY_SHELF_MATERIAL_PREFIX = "yomu_category_shelf_material_"

internal fun categoryShelfMaterialKey(categoryId: Long) = "$CATEGORY_SHELF_MATERIAL_PREFIX$categoryId"

internal fun remapCategoryShelfMaterialKey(key: String, categoryIds: Map<Long, Long>?): String? {
    if (!key.startsWith(CATEGORY_SHELF_MATERIAL_PREFIX) || categoryIds == null) return key
    val oldId = key.removePrefix(CATEGORY_SHELF_MATERIAL_PREFIX).toLongOrNull() ?: return null
    val newId = categoryIds[oldId] ?: oldId.takeIf { it == Category.UNCATEGORIZED_ID } ?: return null
    return categoryShelfMaterialKey(newId)
}
