package com.dms.app

import android.app.Service
import android.content.Context
import android.content.Intent
import android.os.IBinder

/**
 * Monitors Android Recent Apps task removal (swipe-away).
 * Minimizing, switching apps, or locking the phone does NOT trigger onTaskRemoved.
 */
class DmsTaskRemovalService : Service() {

    companion object {
        const val PREFS_NAME = "dms_lifecycle_prefs"
        const val KEY_REQUIRES_REAUTH = "requires_reauth"
        const val KEY_SESSION_ACTIVE = "session_active"
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        return START_NOT_STICKY
    }

    override fun onTaskRemoved(rootIntent: Intent?) {
        val prefs = getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        if (prefs.getBoolean(KEY_SESSION_ACTIVE, false)) {
            prefs.edit()
                .putBoolean(KEY_REQUIRES_REAUTH, true)
                .putBoolean(KEY_SESSION_ACTIVE, false)
                .commit()
        }
        stopSelf()
        super.onTaskRemoved(rootIntent)
    }
}
