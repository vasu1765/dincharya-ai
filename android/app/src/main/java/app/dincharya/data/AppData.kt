package app.dincharya.data

import android.content.Context
import app.dincharya.core.appClock
import app.dincharya.reminders.Reminders
import java.time.Clock
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob

/** What the screens get from outside. Tests and previews make one of the fakes. */
class AppData(
    val repository: Repository, val connections: Connections, val choices: PhoneChoices, val clock: Clock = appClock,
    val calls: Calls = NoCalls,
) {
    companion object {
        @Volatile
        private var only: AppData? = null

        /** The one of this process: MainActivity asks for it, and so does a receiver. */
        fun of(context: Context): AppData = only ?: synchronized(this) {
            only ?: context.applicationContext.let { app ->
                val laptop = Laptop(AnswerStore(app), ConnectionStore(app), CoroutineScope(SupervisorJob() + Dispatchers.Default), network = AndroidNetwork(app), copies = { Reminders.of(app) })
                AppData(laptop, laptop, StoredPhoneChoices(app), calls = laptop).also { only = it }
            }
        }
    }
}
