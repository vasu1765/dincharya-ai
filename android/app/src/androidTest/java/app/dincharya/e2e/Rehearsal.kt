package app.dincharya.e2e

import android.content.Context
import app.dincharya.change.Changes
import app.dincharya.data.AnswerStore
import app.dincharya.data.AppData
import app.dincharya.data.ConnectionStore
import app.dincharya.data.Laptop
import app.dincharya.data.StoredPhoneChoices
import app.dincharya.reminders.Reminders
import javax.crypto.spec.SecretKeySpec
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob

/**
 * The same journeys on the computer: build.py rehearse runs them with Robolectric against the real service and bot, so that a mistake in
 * a journey does not cost time of the phone. There is no Keystore, no alarm that rings and no second process there.
 */
internal object Rehearsal {
    val on = System.getProperty("journey.port") != null

    fun store(app: Context, file: String) = if (on) ConnectionStore(app, file) { SecretKeySpec(ByteArray(32) { 1 }, "AES") } else ConnectionStore(app, file)

    /** Each test begins as a new process with an empty phone. */
    fun begin(app: Context) {
        val laptop = Laptop(AnswerStore(app), store(app, "connection"), CoroutineScope(SupervisorJob() + Dispatchers.Default))
        only(AppData::class.java, AppData(laptop, laptop, StoredPhoneChoices(app), calls = laptop))
        only(Changes::class.java, null)
        only(Reminders::class.java, null)
        // as on the phone; Robolectric itself is not on the way of the phone's tests
        Class.forName("org.robolectric.shadows.ShadowAlarmManager").getMethod("setCanScheduleExactAlarms", Boolean::class.java).invoke(null, true)
    }

    private fun only(of: Class<*>, value: Any?) = of.getDeclaredField("only").run { isAccessible = true; set(null, value) }
}
