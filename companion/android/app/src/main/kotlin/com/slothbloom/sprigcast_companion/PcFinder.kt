package com.slothbloom.sprigcast_companion

import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.os.Handler
import android.os.Looper
import java.util.ArrayDeque

/**
 * Finds SprigCast PCs on the home network by their mDNS advert (Root PR 1601: _sprigcast._tcp, TXT id/v/phone/fp),
 * so a paired phone finds its PC again after the PC's address changes, instead of "pair again". Only runs when the
 * saved address stops answering; answers [{name, host, port, txt}] after [timeoutMs] (resolved ones only), or as soon
 * as the PC whose TXT id is [wanted] is found.
 */
object PcFinder {
    private const val TAG = "PcFinder"
    private const val TYPE = "_sprigcast._tcp."
    private val main = Handler(Looper.getMainLooper())

    fun browse(context: Context, timeoutMs: Long, wanted: String = "", done: (List<Map<String, Any>>) -> Unit) {
        val nsd = context.applicationContext.getSystemService(Context.NSD_SERVICE) as NsdManager
        val found = mutableListOf<Map<String, Any>>()
        val toResolve = ArrayDeque<NsdServiceInfo>()
        var resolving = false
        var finished = false
        var finish: () -> Unit = {}

        fun resolveNext() {
            if (finished || resolving) return
            val next = toResolve.pollFirst() ?: return
            resolving = true
            @Suppress("DEPRECATION") // one resolve at a time is what works on every Android version
            nsd.resolveService(next, object : NsdManager.ResolveListener {
                override fun onResolveFailed(info: NsdServiceInfo, error: Int) {
                    main.post { resolving = false; resolveNext() }
                }

                override fun onServiceResolved(info: NsdServiceInfo) {
                    @Suppress("DEPRECATION")
                    val host = info.host?.hostAddress?.substringBefore('%')
                    val txt = info.attributes.mapValues { (_, v) -> v?.toString(Charsets.UTF_8) ?: "" }
                    main.post {
                        if (host != null && !finished) {
                            found.add(mapOf("name" to info.serviceName, "host" to host, "port" to info.port, "txt" to txt))
                            if (wanted.isNotEmpty() && txt["id"] == wanted) finish()
                        }
                        resolving = false
                        resolveNext()
                    }
                }
            })
        }

        val listener = object : NsdManager.DiscoveryListener {
            override fun onDiscoveryStarted(type: String) {}
            override fun onDiscoveryStopped(type: String) {}
            override fun onStartDiscoveryFailed(type: String, error: Int) {
                AppLog.w(TAG, "browse failed: $error")
            }
            override fun onStopDiscoveryFailed(type: String, error: Int) {}
            override fun onServiceFound(info: NsdServiceInfo) {
                main.post { toResolve.add(info); resolveNext() }
            }
            override fun onServiceLost(info: NsdServiceInfo) {}
        }
        try {
            nsd.discoverServices(TYPE, NsdManager.PROTOCOL_DNS_SD, listener)
        } catch (e: Exception) {
            AppLog.w(TAG, "can't browse: $e")
            done(emptyList())
            return
        }
        finish = {
            if (!finished) {
                finished = true
                try { nsd.stopServiceDiscovery(listener) } catch (_: Exception) {}
                AppLog.i(TAG, "found ${found.size} SprigCast PC(s)")
                done(found.toList())
            }
        }
        main.postDelayed({ finish() }, timeoutMs.coerceIn(500, 15_000))
    }
}
