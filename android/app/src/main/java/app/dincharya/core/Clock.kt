package app.dincharya.core

import java.time.Clock
import java.time.ZoneId

/** Every date of Dincharya is a date in India, also when the phone is set to another zone. */
val IST: ZoneId = ZoneId.of("Asia/Kolkata")

/** The one clock of the app. Screens and data classes take a Clock as a parameter; tests give a fixed one. */
val appClock: Clock = Clock.system(IST)
