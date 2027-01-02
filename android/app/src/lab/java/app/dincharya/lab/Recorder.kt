package app.dincharya.lab

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.ContentProvider
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.Uri
import android.os.BatteryManager
import android.os.PowerManager
import android.os.SystemClock
import app.dincharya.data.AppData
import app.dincharya.data.Health
import app.dincharya.data.LinkState
import java.io.File
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.distinctUntilChangedBy
import kotlinx.coroutines.launch

// The long run of android-tools/longrun.py, only in the lab app. Every line has times, states and numbers; never an address, a token or an answer.

private const val PACKAGE = "app.dincharya.lab"
private const val TRIES_MILLIS = 25_000L

private fun Context.plan() = getSharedPreferences("record", Context.MODE_PRIVATE)
private val Context.runs get() = System.currentTimeMillis() < plan().getLong("until", 0)

/** START with `minutes` and `every` (minutes), LOOK for one look at once, STOP. Between them it wakes itself, also in Doze, as a reminder would. */
class Recorder : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val planned = context.plan().getLong("next", 0)
        when (intent.action) {
            "$PACKAGE.START" -> {
                val now = System.currentTimeMillis()
                log(context).delete()
                context.plan().edit().clear().putLong("until", now + intent.getIntExtra("minutes", 60) * 60_000L)
                    .putLong("every", intent.getIntExtra("every", 15) * 60_000L).commit()
                Watch.begin(context)
            }
            "$PACKAGE.STOP" -> {
                context.plan().edit().clear().commit()
                context.getSystemService(AlarmManager::class.java).cancel(alarm(context))
                return
            }
        }
        if (intent.action != "$PACKAGE.LOOK") {
            if (!context.runs) return
            next(context)
        }
        val late = if (intent.action == ALARM) (System.currentTimeMillis() - planned) / 1000 else 0
        val done = goAsync()
        CoroutineScope(Dispatchers.Default).launch { try { look(context, late) } finally { done.finish() } }
    }

    /** One small question as a receipt would be, with its limit of 2.5 s; after a failure again, to see how long the way needs to come back. */
    private suspend fun look(context: Context, late: Long) {
        val data = AppData.of(context)
        val start = SystemClock.elapsedRealtime()
        var tries = 0
        var first = ""
        var took: Long
        while (true) {
            val begun = SystemClock.elapsedRealtime()
            data.calls.get("health", Health.serializer(), 2_500)
            took = SystemClock.elapsedRealtime() - begun
            val state = data.connections.link.value.state
            if (tries++ == 0) first = state.name
            if (state == LinkState.Connected || SystemClock.elapsedRealtime() - start > TRIES_MILLIS) break
            delay(1_000)
        }
        write(context, "look", "first=$first state=${data.connections.link.value.state} tries=$tries ms=$took after=${SystemClock.elapsedRealtime() - start} late=$late")
    }

    companion object {
        private const val ALARM = "$PACKAGE.ALARM"
        private fun log(context: Context) = File(context.filesDir, "link.log")

        private fun alarm(context: Context) = PendingIntent.getBroadcast(
            context, 0, Intent(context, Recorder::class.java).setAction(ALARM), PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

        fun next(context: Context) {
            val at = System.currentTimeMillis() + context.plan().getLong("every", 900_000)
            context.plan().edit().putLong("next", at).commit()
            context.getSystemService(AlarmManager::class.java).setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, alarm(context))
        }

        @Synchronized
        fun write(context: Context, what: String, facts: String) {
            val power = context.getSystemService(PowerManager::class.java)
            val net = context.getSystemService(ConnectivityManager::class.java).run { getNetworkCapabilities(activeNetwork) }
            val ways = listOf(
                "wifi" to NetworkCapabilities.TRANSPORT_WIFI, "mobile" to NetworkCapabilities.TRANSPORT_CELLULAR, "vpn" to NetworkCapabilities.TRANSPORT_VPN,
            ).filter { net?.hasTransport(it.second) == true }.joinToString("+") { it.first }.ifEmpty { "none" }
            val battery = context.getSystemService(BatteryManager::class.java).getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)
            log(context).appendText(
                "${System.currentTimeMillis()} $what $facts net=$ways screen=${if (power.isInteractive) "on" else "off"} " +
                    "doze=${if (power.isDeviceIdleMode) "yes" else "no"} battery=$battery\n",
            )
        }
    }
}

class AfterBoot : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (!context.runs) return
        Recorder.write(context, "boot", "uptime=${SystemClock.elapsedRealtime() / 1000}")
        Recorder.next(context)
    }
}

/** Starts with the process: every change of the connection that an open screen saw. It asks nothing itself. */
class Watch : ContentProvider() {
    override fun onCreate(): Boolean {
        context?.let { if (it.runs) begin(it) }
        return true
    }

    companion object {
        private var watching = false

        @Synchronized
        fun begin(context: Context) {
            if (watching) return
            watching = true
            val app = context.applicationContext ?: context
            CoroutineScope(Dispatchers.Default).launch {
                var since = SystemClock.elapsedRealtime()
                var before = "start"
                AppData.of(app).connections.link.distinctUntilChangedBy { it.state }.collect {
                    val now = SystemClock.elapsedRealtime()
                    if (app.runs) Recorder.write(app, "link", "from=$before state=${it.state} after=${now - since}")
                    since = now
                    before = it.state.name
                }
            }
        }
    }

    override fun query(uri: Uri, a: Array<String>?, b: String?, c: Array<String>?, d: String?) = null
    override fun getType(uri: Uri) = null
    override fun insert(uri: Uri, values: ContentValues?) = null
    override fun delete(uri: Uri, a: String?, b: Array<String>?) = 0
    override fun update(uri: Uri, values: ContentValues?, a: String?, b: Array<String>?) = 0
}
