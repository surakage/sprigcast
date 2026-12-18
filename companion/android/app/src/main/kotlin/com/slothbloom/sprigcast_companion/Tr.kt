package com.slothbloom.sprigcast_companion

import android.content.Context

/**
 * The phone's own words (notifications, the Quick Settings tile, the bubbles, share and stream notes) in the app's
 * language (user 2026-12-18: Spanish and French, following the phone's language unless picked in the menu). The Dart
 * side tells the language on "sprigcast/device" `language`; it is kept so the tile and services started without the
 * app open speak it too. Keys are the English words; the Spanish and French come from companion/lang/ through
 * tool/i18n_build.py (TrCatalog.kt). A missing line stays English.
 */
object Tr {
    @Volatile var lang = "en"
    private var loaded = false

    fun set(context: Context, code: String) {
        lang = code
        loaded = true
        context.getSharedPreferences("sprigcast", Context.MODE_PRIVATE).edit().putString("lang", code).apply()
    }

    fun load(context: Context) {
        if (loaded) return
        lang = context.getSharedPreferences("sprigcast", Context.MODE_PRIVATE).getString("lang", "en") ?: "en"
        loaded = true
    }

    fun t(en: String, vararg args: Any?): String {
        var s = when (lang) {
            "es" -> trEs[en]
            "fr" -> trFr[en]
            else -> null
        } ?: en
        args.forEachIndexed { i, a -> s = s.replace("{$i}", "$a") }
        return s
    }
}
