package com.slothbloom.sprigcast_companion

import android.Manifest
import android.app.Activity
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import com.google.firebase.messaging.FirebaseMessaging
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import io.flutter.plugin.common.MethodChannel
import org.json.JSONArray
import org.json.JSONObject
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Alerts from the PC while the app is closed (Android's half of Hawthorn's ios/Runner/AlertsChannel.swift), through
 * the away relay and Firebase Cloud Messaging. The relay sends a high-priority DATA message {"k": kind, "n": note};
 * [AlertsService] opens the note (AlertSeal.java) and writes the words the app left here in its own language.
 *
 * Channel "sprigcast/alerts", the same calls as the iPhone's, so lib/phone_alerts.dart serves both:
 *   status -> {allowed: "yes"|"no"|"ask"}
 *   register -> {allowed, token, fcm: true}   asks the first time (Android 13+), then Firebase's address for this phone
 *   keep {secret: base64url or null, words: {name: [title, line]}} -> Bool   only the "alert" key made from the
 *        secret is kept (sealed with a Keystore key that never leaves the phone), never the secret
 *   forget -> null   the key, the words, Firebase's address and the alerts on show go
 *   settings -> null   the phone's notification settings for SprigCast
 *   ready -> null   Dart listens now: a press that started the app is sent
 * Dart gets "token" {token, fcm} when Firebase changes it, and "press" {kind, action: open|allow|skip, id}.
 *
 * Firebase starts only on register (auto-init is off in the manifest): a phone that never turns on Control From
 * Anywhere never talks to it.
 */
object Alerts {
    private const val TAG = "SprigCastAlerts"
    private const val PREFS = "sprigcast_alerts" // left out of backups (res/xml): the Keystore key can't move anyway
    private const val KEY_ALIAS = "sprigcast.alerts"
    private const val CHANNEL = "pc_alerts"
    const val ASK = 4106

    private val main = Handler(Looper.getMainLooper())
    private var channel: MethodChannel? = null
    private var ready = false
    private var waiting: Map<String, String>? = null
    private var asking: MethodChannel.Result? = null
    private var lastToken: String? = null

    fun attach(activity: Activity, ch: MethodChannel) {
        channel = ch
        ready = false
        val app = activity.applicationContext
        ch.setMethodCallHandler { call, result ->
            when (call.method) {
                "status" -> result.success(mapOf("allowed" to status(activity)))
                "register" -> register(activity, result)
                "keep" -> result.success(keep(app, call.argument<String>("secret"), call.argument<Map<String, List<String>>>("words")))
                "forget" -> {
                    forget(app)
                    result.success(null)
                }
                "settings" -> {
                    try {
                        val open = if (Build.VERSION.SDK_INT >= 26) {
                            Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, app.packageName)
                        } else {
                            Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, android.net.Uri.parse("package:${app.packageName}"))
                        }
                        activity.startActivity(open)
                    } catch (e: Exception) {
                        AppLog.w(TAG, "alerts: the notification settings didn't open")
                    }
                    result.success(null)
                }
                "ready" -> {
                    ready = true
                    result.success(null)
                    waiting?.let { send(it) }
                }
                else -> result.notImplemented()
            }
        }
    }

    fun detach(ch: MethodChannel?) {
        if (channel === ch) channel = null
    }

    // The address -------------------------------------------------------------------------------------------------

    private fun allowedNow(context: Context): Boolean =
        context.getSystemService(NotificationManager::class.java)?.areNotificationsEnabled() == true &&
            (Build.VERSION.SDK_INT < 33 ||
                context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED)

    private fun status(activity: Activity): String {
        if (allowedNow(activity)) return "yes"
        val asked = activity.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean("asked", false)
        return if (Build.VERSION.SDK_INT >= 33 && !asked) "ask" else "no"
    }

    private fun register(activity: Activity, result: MethodChannel.Result) {
        if (Build.VERSION.SDK_INT >= 33 && !allowedNow(activity) &&
            !activity.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean("asked", false)
        ) {
            activity.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean("asked", true).apply()
            asking?.success(mapOf("allowed" to "no", "token" to null, "fcm" to true))
            asking = result
            activity.requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), ASK)
            return
        }
        address(activity.applicationContext, result)
    }

    /** MainActivity's onRequestPermissionsResult for [ASK]. */
    fun asked(activity: Activity) {
        val waitingResult = asking ?: return
        asking = null
        address(activity.applicationContext, waitingResult)
    }

    private fun address(app: Context, result: MethodChannel.Result) {
        if (!allowedNow(app)) {
            AppLog.i(TAG, "alerts: notifications are off for SprigCast")
            return result.success(mapOf("allowed" to "no", "token" to null, "fcm" to true))
        }
        var answered = false
        fun answer(token: String?) {
            if (answered) return
            answered = true
            result.success(mapOf("allowed" to "yes", "token" to token, "fcm" to true))
        }
        // with no internet Firebase may not answer for a long time: don't keep the page waiting (the token is
        // sent with "token" when it comes)
        main.postDelayed({ answer(null) }, 15_000)
        try {
            val fm = FirebaseMessaging.getInstance()
            fm.isAutoInitEnabled = true
            fm.token.addOnCompleteListener { task ->
                main.post {
                    val token = if (task.isSuccessful) task.result else null
                    if (token == null) {
                        AppLog.w(TAG, "alerts: Firebase gave no address (${task.exception?.javaClass?.simpleName ?: "none"})")
                    } else if (token != lastToken) {
                        lastToken = token
                        AppLog.i(TAG, "alerts: Firebase gave this phone an address") // never the address itself
                    }
                    if (answered && token != null) tokenChanged(token) else answer(token)
                }
            }
        } catch (e: Exception) {
            AppLog.w(TAG, "alerts: Firebase didn't start (${e.javaClass.simpleName})")
            answer(null)
        }
    }

    /** [AlertsService.onNewToken], and a late answer to register. */
    fun tokenChanged(token: String) = main.post {
        lastToken = token
        channel?.invokeMethod("token", mapOf("token" to token, "fcm" to true))
    }

    // What the service needs --------------------------------------------------------------------------------------

    private fun keep(app: Context, secret: String?, words: Map<String, List<String>>?): Boolean {
        val prefs = app.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val raw = secret?.let { AlertSeal.bytes(it) }
        val edit = prefs.edit()
        if (raw != null && raw.size == 32) {
            val key = AlertSeal.key(raw)
            val sealed = key?.let { seal(it) }
            if (sealed == null) {
                AppLog.w(TAG, "alerts: key not kept")
                return false
            }
            if (readKey(app)?.contentEquals(key) != true) AppLog.i(TAG, "alerts: key kept")
            edit.putString("key", sealed)
        } else if (readKey(app) == null) {
            AppLog.i(TAG, "alerts: no key to keep")
            return false
        }
        if (words != null) {
            val json = JSONObject()
            words.forEach { (name, lines) -> json.put(name, JSONArray(lines)) }
            edit.putString("words", json.toString())
        }
        edit.apply()
        return true
    }

    fun forget(app: Context) {
        val had = readKey(app) != null
        app.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().remove("key").remove("words").apply()
        try {
            KeyStore.getInstance("AndroidKeyStore").apply { load(null) }.deleteEntry(KEY_ALIAS)
        } catch (_: Exception) {}
        app.getSystemService(NotificationManager::class.java)?.cancelAll()
        try {
            FirebaseMessaging.getInstance().isAutoInitEnabled = false
            FirebaseMessaging.getInstance().deleteToken()
        } catch (_: Exception) {}
        lastToken = null
        if (had) AppLog.i(TAG, "alerts: this phone's key and address are gone")
    }

    private fun keystoreKey(): SecretKey {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getKey(KEY_ALIAS, null) as? SecretKey)?.let { return it }
        val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        gen.init(
            KeyGenParameterSpec.Builder(KEY_ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build(),
        )
        return gen.generateKey()
    }

    private fun seal(plain: ByteArray): String? = try {
        val c = Cipher.getInstance("AES/GCM/NoPadding")
        c.init(Cipher.ENCRYPT_MODE, keystoreKey())
        Base64.encodeToString(c.iv + c.doFinal(plain), Base64.NO_WRAP)
    } catch (e: Exception) {
        null
    }

    private fun readKey(context: Context): ByteArray? = try {
        val text = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString("key", null)
        if (text == null) {
            null
        } else {
            val raw = Base64.decode(text, Base64.NO_WRAP)
            val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
            val key = ks.getKey(KEY_ALIAS, null) as? SecretKey
            if (key == null) {
                null
            } else {
                val c = Cipher.getInstance("AES/GCM/NoPadding")
                c.init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, raw, 0, 12))
                c.doFinal(raw, 12, raw.size - 12)
            }
        }
    } catch (e: Exception) {
        null
    }

    private fun words(context: Context): Map<String, List<String>> = try {
        val json = JSONObject(context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString("words", "{}") ?: "{}")
        json.keys().asSequence().associateWith { k ->
            val a = json.optJSONArray(k) ?: JSONArray()
            List(a.length()) { a.optString(it) }
        }
    } catch (e: Exception) {
        emptyMap()
    }

    // Showing one -------------------------------------------------------------------------------------------------

    /** One message from the relay. Nothing shows once the PC forgot this phone (no key) or a byte was changed. */
    fun show(context: Context, data: Map<String, String>) {
        val app = context.applicationContext
        val kind = data["k"] ?: return
        val key = readKey(app)
        if (key == null) {
            AppLog.i(TAG, "alert: $kind came, but this phone has no key (not shown)")
            return
        }
        val note = data["n"]
        val body = if (note == null) null else AlertSeal.open(note, key)?.let { runCatching { JSONObject(it) }.getOrNull() }
        if (note != null && body == null) {
            AppLog.w(TAG, "alert: $kind came, but its note didn't open (not shown)")
            return
        }
        val opened = body?.optString("k")?.takeIf { it.isNotEmpty() } ?: kind
        val details = body?.optJSONObject("d") ?: JSONObject()
        val at = body?.optDouble("at")?.takeIf { !it.isNaN() }
        val said = AlertText.text(opened, details, at, words(app), System.currentTimeMillis() / 1000.0)
        if (said == null) {
            AppLog.i(TAG, "alert: $opened came, a kind this app doesn't know (not shown)")
            return
        }
        if (!allowedNow(app)) {
            AppLog.i(TAG, "alert: $opened came, but notifications are off")
            return
        }
        post(app, opened, details.optString("id"), said)
        AppLog.i(TAG, "alert: $opened came (shown)")
    }

    private fun post(app: Context, kind: String, id: String, said: Pair<String, String>) {
        val manager = app.getSystemService(NotificationManager::class.java) ?: return
        if (Build.VERSION.SDK_INT >= 26) {
            manager.createNotificationChannel(
                NotificationChannel(CHANNEL, Tr.t("PC Alerts"), NotificationManager.IMPORTANCE_HIGH).apply {
                    description = Tr.t("When something needs you while you're away from SprigCast.")
                },
            )
        }
        val b = if (Build.VERSION.SDK_INT >= 26) Notification.Builder(app, CHANNEL).setTimeoutAfter(30 * 60_000L)
        else @Suppress("DEPRECATION") Notification.Builder(app).setPriority(Notification.PRIORITY_HIGH)
        // each "needs" its own (two requests can wait at once); other kinds replace their last one
        val number = if (kind == "needs") "needs:$id".hashCode() else "alert:$kind".hashCode()
        val words = words(app)
        b.setSmallIcon(R.drawable.ic_sprout)
            .setColor(0xFF2FAE66.toInt())
            .setContentTitle(said.first)
            .setAutoCancel(true)
            .setCategory(if (kind == "needs") Notification.CATEGORY_MESSAGE else Notification.CATEGORY_STATUS)
            .setVisibility(Notification.VISIBILITY_PRIVATE)
            .setContentIntent(press(app, number, kind, "open", id))
        if (said.second.isNotEmpty()) b.setContentText(said.second).setStyle(Notification.BigTextStyle().bigText(said.second))
        if (kind == "needs" && id.isNotEmpty()) {
            // Allow and Skip open the app, which answers the PC through the link and shows what came of it
            // (answering in the background could fail with nobody told), as on the iPhone
            for ((i, action) in listOf("allow", "skip").withIndex()) {
                val title = words[action]?.firstOrNull() ?: AlertText.english[action]?.firstOrNull() ?: action
                @Suppress("DEPRECATION")
                b.addAction(Notification.Action.Builder(0, title, press(app, number + 1 + i, kind, action, id)).build())
            }
        }
        manager.notify(number, b.build())
    }

    private fun press(app: Context, code: Int, kind: String, action: String, id: String): PendingIntent =
        PendingIntent.getActivity(
            app, code,
            Intent(app, MainActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)
                .putExtra("alert_kind", kind).putExtra("alert_action", action).putExtra("alert_id", id)
                .putExtra("alert_number", code),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

    // Presses -----------------------------------------------------------------------------------------------------

    /** An intent MainActivity got (at start or later); true when it was an alert's. */
    fun pressed(context: Context, intent: Intent?): Boolean {
        val kind = intent?.getStringExtra("alert_kind") ?: return false
        val action = intent.getStringExtra("alert_action") ?: "open"
        val id = intent.getStringExtra("alert_id") ?: ""
        intent.removeExtra("alert_kind") // a turned phone or a restored activity doesn't press it again
        // the buttons don't close the alert by themselves
        if (action != "open" && kind == "needs") {
            context.getSystemService(NotificationManager::class.java)?.cancel("needs:$id".hashCode())
        }
        AppLog.i(TAG, "alert: $kind pressed ($action)")
        val press = mapOf("kind" to kind, "action" to action, "id" to id)
        if (ready && channel != null) send(press) else waiting = press
        return true
    }

    private fun send(press: Map<String, String>) {
        waiting = null
        channel?.invokeMethod("press", press)
    }
}

/** Firebase's messages for this app: the relay's alerts, and a new address for this phone. */
class AlertsService : FirebaseMessagingService() {
    override fun onMessageReceived(message: RemoteMessage) {
        Tr.load(applicationContext)
        Alerts.show(applicationContext, message.data)
    }

    override fun onNewToken(token: String) {
        Alerts.tokenChanged(token)
    }
}

/** Title and line for an alert, the iPhone's AlertNote.text() (ios/Alerts/AlertNote.swift) line for line. */
object AlertText {
    fun text(kind: String, details: JSONObject, at: Double?, words: Map<String, List<String>>, now: Double): Pair<String, String>? {
        fun say(name: String): Pair<String, String>? {
            val pair = words[name] ?: english[name] ?: return null
            val title = pair.firstOrNull() ?: return null
            return title to (pair.getOrNull(1) ?: "")
        }
        fun detail(name: String): String = details.opt(name) as? String ?: ""
        return when (kind) {
            "frames" -> say(if (detail("what") == "recording") "frames.recording" else "frames")
            "recording" -> {
                val why = detail("why")
                say(if (why == "disk" || why == "error") "recording.$why" else "recording")
            }
            "platform" -> {
                val out = if (detail("name").isEmpty()) null else say("platform.named")
                if (out == null) return say("platform")
                val title = out.first.replace("{0}", detail("name"))
                val places = details.optJSONArray("places")?.let { a -> List(a.length()) { a.optString(it) } } ?: emptyList()
                val last = places.lastOrNull() ?: return title to ""
                val and = say("and")?.first ?: " and "
                val list = if (places.size == 1) last else places.dropLast(1).joinToString(", ") + and + last
                title to out.second.replace("{0}", list)
            }
            "ends_soon" -> {
                val sent = (details.opt("minutes") as? Number)?.toInt() ?: return say("ends_soon")
                // a late alert says the time left now, not when it was sent
                val late = at?.let { maxOf(0, ((now - it) / 60).toInt()) } ?: 0
                val left = maxOf(1, sent - late)
                val out = say(if (left == 1) "ends_soon.one" else "ends_soon.many") ?: return null
                out.first.replace("{0}", "$left") to out.second
            }
            "needs" -> {
                val out = say("needs.${detail("what")}") ?: say("needs") ?: return null
                val name = detail("name")
                val text = detail("text")
                if (text.isEmpty()) return out.first to name
                out.first to if (name.isEmpty()) "“$text”" else "$name: “$text”"
            }
            else -> say(kind)
        }
    }

    /** Only until the app has saved its own words once. */
    val english: Map<String, List<String>> = mapOf(
        "pc_offline" to listOf("Your PC Went Offline", "You were live."),
        "frames" to listOf("Frames Dropping", "Viewers may see stutters."),
        "frames.recording" to listOf("Frames Dropping", "Your recording is losing frames."),
        "platform" to listOf("Platform Disconnected"),
        "platform.named" to listOf("{0} Disconnected", "Still live on {0}."),
        "recording" to listOf("Recording Stopped", "You didn't stop it."),
        "recording.disk" to listOf("Recording Stopped", "The drive is almost full."),
        "recording.error" to listOf("Recording Stopped", "Something went wrong."),
        "mic_away" to listOf("Your Mic Is On", "You're still Away."),
        "ends_soon" to listOf("Stream Ends Soon", "Break & End Guard is running."),
        "ends_soon.one" to listOf("Stream Ends in 1 Minute", "Break & End Guard is running."),
        "ends_soon.many" to listOf("Stream Ends in {0} Minutes", "Break & End Guard is running."),
        "needs" to listOf("Needs You"),
        "needs.request" to listOf("Viewer Request"),
        "needs.meme" to listOf("Meme"),
        "needs.snap" to listOf("Meme"),
        "needs.drawing" to listOf("Drawing"),
        "needs.bingo" to listOf("Critter Bingo"),
        "allow" to listOf("Allow"),
        "skip" to listOf("Skip"),
        "and" to listOf(" and "),
    )
}
