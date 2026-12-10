package com.slothbloom.sprigcast_companion

import kotlin.math.abs
import kotlin.math.max

/**
 * The sound meter under Mic / Phone Sound: the loudest sample of what's sent, about 10 times a second, as 0..1.
 * Looks at every 8th sample of 16-bit little-endian PCM, so it costs next to nothing on the sound thread.
 */
class SoundLevel(private val bytesPerTenth: Int, private val send: (Double) -> Unit) {
    private var peak = 0
    private var seen = 0

    fun look(pcm: ByteArray, got: Int) {
        var i = 0
        while (i + 1 < got) {
            peak = max(peak, abs(((pcm[i + 1].toInt() shl 8) or (pcm[i].toInt() and 0xFF)).toShort().toInt()))
            i += 16
        }
        seen += got
        if (seen >= bytesPerTenth) {
            send(peak / 32768.0)
            peak = 0
            seen = 0
        }
    }
}
