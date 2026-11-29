package mihon.core.migration.migrations

import android.content.Context
import dev.zacsweers.metro.AppScope
import dev.zacsweers.metro.ContributesIntoSet
import dev.zacsweers.metro.Inject
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import mihon.core.migration.Migration
import mihon.core.migration.MigrationContext
import tachiyomi.core.common.preference.PreferenceStore
import java.io.File

/**
 * Removes what the reader's page colorizing left behind when it was taken out in 2.3.2: colored pages cached for up
 * to two weeks, and its two settings.
 */
@Inject
@ContributesIntoSet(AppScope::class)
class RemoveColorizedPagesMigration(
    private val context: Context,
    private val preferenceStore: PreferenceStore,
) : Migration {
    override val version: Float = 20302f

    override suspend fun invoke(migrationContext: MigrationContext): Boolean = withContext(Dispatchers.IO) {
        File(context.cacheDir, "colorized_pages").deleteRecursively()
        preferenceStore.getBoolean("pref_reader_colorize_pages").delete()
        preferenceStore.getString("pref_reader_colorize_server").delete()
        return@withContext true
    }
}
