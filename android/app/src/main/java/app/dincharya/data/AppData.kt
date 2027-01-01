package app.dincharya.data

import android.content.Context
import app.dincharya.core.appClock
import java.time.Clock
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob

/** What the screens get from outside. Tests and previews make one of the fakes. */
class AppData(val repository: Repository, val connections: Connections, val choices: PhoneChoices, val clock: Clock = appClock) {
    companion object {
        @Volatile
        private var only: AppData? = null

        /** The one of this process: MainActivity asks for it, and later a widget. */
        fun of(context: Context): AppData = only ?: synchronized(this) {
            only ?: context.applicationContext.let { app ->
                val laptop = Laptop(AnswerStore(app), ConnectionStore(app), CoroutineScope(SupervisorJob() + Dispatchers.Default))
                AppData(laptop, laptop, StoredPhoneChoices(app)).also { only = it }
            }
        }
    }
}
