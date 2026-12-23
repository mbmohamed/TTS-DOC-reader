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
        return t.voices.orEmpty()
            .filter { it.locale.language.startsWith("en") }
            .sortedBy { it.name }
            .map { VoiceOption(it.name, voiceLabel(it)) }
    }

    private fun voiceLabel(v: Voice): String {
        val lang = v.locale.getDisplayLanguage(Locale.ENGLISH)
        val quality = when (v.features?.contains(TextToSpeech.Engine.KEY_FEATURE_NETWORK) == true) "network" else "offline"
        return "${v.name} ($lang, $quality)"
    }

    override fun speakOne(text: String, utteranceId: String, rate: Float, voiceId: String?) {
        val t = tts ?: return
        if (!ready) return
        t.setSpeechRate(rate.coerceIn(0.5f, 3f))
        if (!voiceId.isNullOrBlank()) {
            t.voices.orEmpty().firstOrNull { it.name == voiceId }?.let { t.voice = it }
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
