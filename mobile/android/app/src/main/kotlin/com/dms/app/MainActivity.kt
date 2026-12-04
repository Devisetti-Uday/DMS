package com.dms.app

import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.io.File

class MainActivity : FlutterActivity() {
    private val lifecycleChannelName = "com.dms.app/lifecycle"
    private val filesChannelName = "com.dms.app/files"

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)

        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, lifecycleChannelName)
            .setMethodCallHandler { call, result ->
                val prefs = getSharedPreferences(DmsTaskRemovalService.PREFS_NAME, Context.MODE_PRIVATE)
                when (call.method) {
                    "setSessionActive" -> {
                        val active = call.argument<Boolean>("active") ?: false
                        prefs.edit()
                            .putBoolean(DmsTaskRemovalService.KEY_SESSION_ACTIVE, active)
                            .apply()
                        val serviceIntent = Intent(this, DmsTaskRemovalService::class.java)
                        if (active) {
                            startService(serviceIntent)
                        } else {
                            stopService(serviceIntent)
                        }
                        result.success(true)
                    }
                    "consumeRequiresReauth" -> {
                        val requires = prefs.getBoolean(DmsTaskRemovalService.KEY_REQUIRES_REAUTH, false)
                        if (requires) {
                            prefs.edit().putBoolean(DmsTaskRemovalService.KEY_REQUIRES_REAUTH, false).apply()
                        }
                        result.success(requires)
                    }
                    else -> result.notImplemented()
                }
            }

        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, filesChannelName)
            .setMethodCallHandler { call, result ->
                if (call.method == "savePngToDownloads") {
                    val bytes = call.argument<ByteArray>("bytes")
                    val fileName = call.argument<String>("fileName") ?: "organization_qr.png"
                    if (bytes == null) {
                        result.error("INVALID_ARGS", "Missing PNG bytes", null)
                        return@setMethodCallHandler
                    }
                    try {
                        val savedLocation = savePngFile(bytes, fileName)
                        result.success(savedLocation)
                    } catch (e: Exception) {
                        result.error("SAVE_FAILED", e.message ?: "Failed to save file", null)
                    }
                } else {
                    result.notImplemented()
                }
            }
    }

    private fun savePngFile(bytes: ByteArray, fileName: String): String {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val values = ContentValues().apply {
                put(MediaStore.Downloads.DISPLAY_NAME, fileName)
                put(MediaStore.Downloads.MIME_TYPE, "image/png")
                put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS)
            }
            val uri = contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
                ?: throw IllegalStateException("Could not create Downloads entry")
            contentResolver.openOutputStream(uri)?.use { stream ->
                stream.write(bytes)
            } ?: throw IllegalStateException("Could not open output stream")
            return "Downloads/$fileName"
        }

        val dir = getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS) ?: filesDir
        if (!dir.exists()) {
            dir.mkdirs()
        }
        val outFile = File(dir, fileName)
        outFile.writeBytes(bytes)
        return outFile.absolutePath
    }
}
