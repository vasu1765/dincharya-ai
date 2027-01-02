package app.dincharya.e2e

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import app.dincharya.data.AppData
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertNull
import org.junit.Test
import org.junit.runner.RunWith

/** For android-tools/longrun.py only: the lab app keeps this connection afterwards, or none (without a token). */
@RunWith(AndroidJUnit4::class)
class ConnectStep {
    @Test
    fun connect() {
        val given = InstrumentationRegistry.getArguments()
        val connections = AppData.of(InstrumentationRegistry.getInstrumentation().targetContext).connections
        val token = given.getString("token")
        runBlocking { if (token == null) connections.forgetToken() else assertNull(connections.connect(given.getString("address")!!, token)) }
    }
}
