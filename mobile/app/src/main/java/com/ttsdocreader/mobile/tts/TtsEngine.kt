package com.ttsdocreader.mobile.tts

import android.content.Context
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.speech.tts.Voice
import java.util.Locale

/** A selectable voice within an engine (system voice name, preset id, …). */
data class VoiceOption(val id: String, val label: String)

/**
 * TTS engine port (mirrors the backend TtsEngine interface).
 * Implementations speak one utterance at a time and report completion;
 * sequencing/pause/seek policy lives in PlayerController.
 */
interface TtsEngine {
    val id: String
    val label: String
    fun init(onReady: (Boolean) -> Unit)
    fun isReady(): Boolean
    fun voices(): List<VoiceOption>
    fun speakOne(text: String, utteranceId: String, rate: Float, voiceId: String?)
    fun stop()
    fun shutdown()
}

/**
 * Android platform TTS adapter. Fully offline as long as the device has an
 * offline voice installed (most devices ship Google TTS with English data;
 * engine availability is reported honestly via [ready]).
 */
class SystemTtsEngine(context: Context) : TtsEngine {
    override val id = "system"
    override val label = "System voice"

    private val appContext = context.applicationContext
    private var tts: TextToSpeech? = null
    private var ready = false

    var onUtteranceDone: (String) -> Unit = {}
    var onUtteranceError: (String) -> Unit = {}

    override fun init(onReady: (Boolean) -> Unit) {
        if (tts != null) { onReady(ready); return }
        tts = TextToSpeech(appContext) { status ->
            ready = status == TextToSpeech.SUCCESS
            if (ready) {
                tts?.language = Locale.US
                tts?.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
                    override fun onStart(id: String?) {}
                    override fun onDone(id: String?) { if (id != null) onUtteranceDone(id) }
                    @Deprecated("deprecated")
                    override fun onError(id: String?) { if (id != null) onUtteranceError(id) }
                    override fun onError(id: String?, code: Int) {
                        if (id != null) onUtteranceError(id)
                    }
                })
            }
            onReady(ready)
        }
    }

    override fun isReady(): Boolean = ready

    override fun voices(): List<VoiceOption> {
        val t = tts ?: return emptyList()
        // Only *installed, offline* voices: Android lists downloadable and
        // network voices too, and setVoice() silently no-ops for those —
        // every such preset then collapses to the one installed default.
        return t.voices.orEmpty()
            .filter { it.locale.language.startsWith("en") }
            .filter { v ->
                // Google TTS encodes delivery in the name (-local = installed
                // offline, -network = streaming) and may not flag features.
                if (v.name.lowercase().contains("-network")) return@filter false
                val f = v.features
                f == null || (!f.contains("notInstalled") && !f.contains("network"))
            }
            .distinctBy { it.name }
            .sortedBy { it.name }
            .map { VoiceOption(it.name, voiceLabel(it)) }
    }

    private fun voiceLabel(v: Voice): String {
        // Android exposes only raw ids ("en-us-x-tpd-local"); the web UI shows
        // human voice names. Derive a friendly label: locale display name +
        // variant code + delivery, e.g. "English (United States) · tpd (offline)".
        val localeName = v.locale.getDisplayName(Locale.ENGLISH)
        val parts = v.name.split("-")
        val variant = when {
            parts.lastOrNull() == "language" -> "default"
            parts.size >= 4 -> parts[3]
            else -> ""
        }
        val quality = if (v.features?.contains("network") == true || v.name.lowercase().contains("-network")) "network" else "offline"
        return if (variant.isNotBlank()) "$localeName · $variant ($quality)" else "$localeName ($quality)"
    }

    override fun speakOne(text: String, utteranceId: String, rate: Float, voiceId: String?) {
        val t = tts ?: return
        if (!ready) return
        t.setSpeechRate(rate.coerceIn(0.5f, 3f))
        if (!voiceId.isNullOrBlank()) {
            val all = t.voices.orEmpty()
            val chosen = all.firstOrNull { it.name == voiceId }
            var applied = false
            if (chosen != null) {
                val res = t.setVoice(chosen)
                applied = res == TextToSpeech.SUCCESS
                if (!applied) {
                    android.util.Log.w("TTS", "setVoice($voiceId) -> $res (not installed?)")
                }
            }
            if (!applied) {
                // Fall back explicitly to the first installed English voice
                // rather than whatever the engine happens to keep.
                val fallback = all.firstOrNull { v ->
                    v.locale.language.startsWith("en") && !v.name.lowercase().contains("-network") &&
                        (v.features == null || (!v.features.contains("notInstalled") && !v.features.contains("network")))
                }
                if (fallback != null && fallback.name != voiceId) {
                    android.util.Log.w("TTS", "voice $voiceId unavailable, using ${fallback.name}")
                    t.setVoice(fallback)
                }
            }
        }
        t.speak(text, TextToSpeech.QUEUE_FLUSH, null, utteranceId)
    }

    override fun stop() { tts?.stop() }

    override fun shutdown() {
        ready = false
        tts?.stop()
        tts?.shutdown()
        tts = null
    }
}
