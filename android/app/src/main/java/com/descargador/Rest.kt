package com.descargador

import android.app.Activity
import android.app.Application
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.Process

/**
 * Takes the app out of the memory of the phone as soon as nobody sees it and it has nothing to do.
 * Python cannot be unloaded in any other way. The next opening takes a fraction of a second.
 */
object Rest : Application.ActivityLifecycleCallbacks {
    /** The system freezes the apps that are not in use after ten seconds, so it has to be sooner. */
    private const val PAUSE = 3000L

    /** An answer of another app is expected, such as the file that the user is choosing. */
    var expecting = false
    private var visible = 0
    private var signingIn = 0

    /** Some screen of the app is in front. */
    val seen get() = visible > 0
    private val needed
        get() = seen || signingIn > 0 || expecting || Engine.busy || Updates.busy || Downloads.active.isNotEmpty() || Finder.waiting
    private val main = Handler(Looper.getMainLooper())
    private val leave = Runnable {
        if (DownloadWidget.busy) check() else if (!needed) Process.killProcess(Process.myPid())
    }

    fun check() {
        main.removeCallbacks(leave)
        main.postDelayed(leave, PAUSE)
    }

    override fun onActivityCreated(activity: Activity, state: Bundle?) {
        if (activity is SessionActivity) signingIn++ // the code may be in another app
    }

    override fun onActivityStarted(activity: Activity) {
        visible++
    }

    override fun onActivityStopped(activity: Activity) {
        visible--
        // The icon follows the edition once the app is not seen: some launchers start it again when its icon changes.
        if (!seen && !activity.isChangingConfigurations) Identity.apply(activity.applicationContext, Settings.edition)
        check()
    }

    override fun onActivityDestroyed(activity: Activity) {
        if (activity is SessionActivity) signingIn--
    }

    override fun onActivityResumed(activity: Activity) = Unit
    override fun onActivityPaused(activity: Activity) = Unit
    override fun onActivitySaveInstanceState(activity: Activity, state: Bundle) = Unit
}
