package app.dincharya.data

import android.content.ContentValues
import android.content.Context
import android.database.Cursor
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import java.time.Instant

/**
 * The last good answer of each path, as it came. One SQLite row per path: a write is complete or did not happen.
 * It is a cache, never a second truth, so a new schema may drop `answer`. M12 adds its table of waiting changes to this
 * database in [onUpgrade]; that table must be kept.
 */
class AnswerStore(context: Context, name: String? = "cache.db") : SQLiteOpenHelper(context, name, null, 1) {
    override fun onCreate(db: SQLiteDatabase) =
        db.execSQL("CREATE TABLE answer(path TEXT PRIMARY KEY, body TEXT NOT NULL, saved INTEGER NOT NULL) WITHOUT ROWID")

    override fun onUpgrade(db: SQLiteDatabase, old: Int, new: Int) = Unit

    fun save(path: String, body: String, at: Instant) {
        val row = ContentValues().apply { put("path", path); put("body", body); put("saved", at.epochSecond) }
        writableDatabase.insertWithOnConflict("answer", null, row, SQLiteDatabase.CONFLICT_REPLACE)
            .also { check(it != -1L) { "the answer was not saved" } }
    }

    fun load(path: String): String? = ask("SELECT body FROM answer WHERE path = ?", path) { it.getString(0) }.firstOrNull()

    fun savedAt(path: String): Instant? = ask("SELECT saved FROM answer WHERE path = ?", path, read = ::instant).firstOrNull()

    /** The paths that begin with [start], the newest answer first. */
    fun paths(start: String): List<String> =
        ask("SELECT path FROM answer WHERE substr(path, 1, length(?)) = ? ORDER BY saved DESC", start, start) { it.getString(0) }

    fun newest(): Instant? = ask("SELECT saved FROM answer ORDER BY saved DESC LIMIT 1", read = ::instant).firstOrNull()

    fun deleteBefore(time: Instant) {
        writableDatabase.delete("answer", "saved < ${time.epochSecond}", null)
    }

    /** For another token and for "delete saved data on this phone". */
    fun clear() {
        writableDatabase.delete("answer", null, null)
    }

    private fun instant(row: Cursor) = Instant.ofEpochSecond(row.getLong(0))

    private fun <T> ask(sql: String, vararg values: String, read: (Cursor) -> T): List<T> =
        readableDatabase.rawQuery(sql, values).use { rows -> buildList { while (rows.moveToNext()) add(read(rows)) } }
}
