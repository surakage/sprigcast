package com.slothbloom.sprigcast_companion

import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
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
    }
}
