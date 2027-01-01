package app.dincharya.data

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper

/**
 * The last good answer of each path, as it came. One SQLite row per path: a write is complete or did not happen.
 * It is a cache, never a second truth, so a new schema may drop `answer`. M12 adds its table of waiting changes to this
 * database in [onUpgrade]; that table must be kept.
 */
class AnswerStore(context: Context, name: String? = "cache.db") : SQLiteOpenHelper(context, name, null, 1) {
    override fun onCreate(db: SQLiteDatabase) =
        db.execSQL("CREATE TABLE answer(path TEXT PRIMARY KEY, body TEXT NOT NULL) WITHOUT ROWID")

    override fun onUpgrade(db: SQLiteDatabase, old: Int, new: Int) = Unit

    fun save(path: String, body: String) {
        val row = ContentValues().apply { put("path", path); put("body", body) }
        writableDatabase.insertWithOnConflict("answer", null, row, SQLiteDatabase.CONFLICT_REPLACE)
            .also { check(it != -1L) { "the answer was not saved" } }
    }

    fun load(path: String): String? =
        readableDatabase.query("answer", arrayOf("body"), "path = ?", arrayOf(path), null, null, null)
            .use { if (it.moveToFirst()) it.getString(0) else null }

    /** For another token and for "delete saved data on this phone". */
    fun clear() {
        writableDatabase.delete("answer", null, null)
    }
}
