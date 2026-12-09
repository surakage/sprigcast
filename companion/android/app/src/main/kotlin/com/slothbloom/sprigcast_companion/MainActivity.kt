package com.slothbloom.sprigcast_companion

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.projection.MediaProjectionManager
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    private var consentResult: MethodChannel.Result? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        // The phone's own sound with a shared screen (ScreenSound.kt): start after the screen share is running.
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "sprigcast/screen_sound").setMethodCallHandler { call, result ->
            when (call.method) {
                "supported" -> result.success(ScreenSound.supported())
                "start" -> {
                    val on = ScreenSound.start()
                    if (on) PhoneQuiet.quiet(applicationContext)
                    result.success(on)
                }
                "stop" -> {
                    ScreenSound.stop()
                    PhoneQuiet.restore(applicationContext)
                    result.success(null)
                }
                else -> result.notImplemented()
            }
        }
        // The screen straight to SprigCast's engine (DirectScreen.kt): consent, then start once the foreground
        // service runs (Android 14+ wants the service after the "Start now" yes and before the capture).
        val direct = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "sprigcast/direct")
        DirectScreen.onEvent = { state, note, stopped, forget ->
            direct.invokeMethod("event", mapOf("state" to state, "note" to note, "stopped" to stopped, "forget" to forget))
        }
        direct.setMethodCallHandler { call, result ->
            when (call.method) {
                "consent" -> {
                    consentResult?.success(false)
                    consentResult = result
                    val sound = call.argument<Boolean>("sound") == true
                    if (sound && checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
                        requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), ASK_SOUND)
                    } else {
                        askScreen()
                    }
                }
                "start" -> result.success(
                    DirectScreen.start(
                        applicationContext,
                        url = call.argument<String>("url") ?: "",
                        key = call.argument<String>("key") ?: "",
                        fingerprint = call.argument<String>("fingerprint"),
                        sound = call.argument<Boolean>("sound") == true &&
                            checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED,
                        maxLongSide = call.argument<Int>("maxLongSide") ?: 1920,
                        fps = call.argument<Int>("fps") ?: 30,
                        hevc = call.argument<Boolean>("hevc") == true,
                    ),
                )
                "stop" -> {
                    DirectScreen.stop()
                    result.success(null)
                }
                else -> result.notImplemented()
            }
        }
    }

    private fun askScreen() {
        val manager = getSystemService(Context.MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
        @Suppress("DEPRECATION")
        startActivityForResult(manager.createScreenCaptureIntent(), ASK_SCREEN)
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == ASK_SOUND) askScreen() // no sound is fine: the screen goes without it
    }

    @Deprecated("startActivityForResult is what MediaProjection's prompt still uses here")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        @Suppress("DEPRECATION")
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != ASK_SCREEN) return
        val yes = resultCode == RESULT_OK && data != null
        DirectScreen.consentCode = resultCode
        DirectScreen.consentData = if (yes) data else null
        consentResult?.success(yes)
        consentResult = null
    }

    companion object {
        private const val ASK_SOUND = 4101
        private const val ASK_SCREEN = 4102
    }
}
