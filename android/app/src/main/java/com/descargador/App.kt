package com.descargador

import android.app.Application

class App : Application() {
    override fun onCreate() {
        super.onCreate()
        val previous = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { thread, error ->
            Journal.write(this, error)
            previous?.uncaughtException(thread, error)
        }
        Settings.load(this)
        History.load(this)
        Failures.load(this)
        Downloads.prepare()
        Engine.prepare(this)
        registerActivityLifecycleCallbacks(Rest)
    }
}
