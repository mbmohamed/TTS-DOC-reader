package com.ttsdocreader.mobile.tts

import android.content.Context
import android.media.AudioFocusRequest
import android.media.AudioManager
import com.ttsdocreader.mobile.domain.Chunk

enum class Transport { IDLE, PLAYING, PAUSED }

/**
 * Utterance-sequencing controller over a [TtsEngine] (application logic):
 * play/pause/resume/seek/stop across sentence chunks, with audio-focus
 * handling. Pause stops the current utterance (Android TTS has no true
 * pause); resume re-speaks the current chunk from its start — the same
 * restart-at-chunk semantics as the backend player.
 *
 * Engine-specific utterance callbacks are wired by [bind] for engines
 * that expose them (SystemTtsEngine).
 */
class PlayerController(private val context: Context) {
    private var engine: TtsEngine? = null
    private var chunks: List<Chunk> = emptyList()
    private var index: Int = 0
    private var rate: Float = 1f
    private var voiceId: String? = null

    var transport: Transport = Transport.IDLE
        private set
    var onIndex: (Int) -> Unit = {}
    var onTransport: (Transport) -> Unit = {}
    var onError: (String) -> Unit = {}

    private val audioManager = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
    private val focusRequest = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT)
        .setOnAudioFocusChangeListener { change ->
            when (change) {
                AudioManager.AUDIOFOCUS_LOSS, AudioManager.AUDIOFOCUS_LOSS_TRANSIENT -> pause()
                AudioManager.AUDIOFOCUS_GAIN -> if (transport == Transport.PAUSED) resume()
            }
        }
        .build()

    fun bind(engine: TtsEngine) {
        this.engine = engine
        if (engine is SystemTtsEngine) {
            engine.onUtteranceDone = { id -> onUtteranceDone(id) }
            engine.onUtteranceError = { id -> onUtteranceError(id) }
        }
    }

    fun isReady(): Boolean = engine?.isReady() ?: false

    private fun setTransport(t: Transport) {
        transport = t
        onTransport(t)
        if (t == Transport.IDLE) {
            try { audioManager.abandonAudioFocusRequest(focusRequest) } catch (_: Exception) { }
        }
    }

    private fun speakCurrent() {
        val e = engine ?: return
        val chunk = chunks.getOrNull(index) ?: run { setTransport(Transport.IDLE); return }
        onIndex(index)
        e.speakOne(chunk.text, "chunk-$index", rate, voiceId)
    }

    fun play(chunks: List<Chunk>, startIndex: Int, rate: Float, voiceId: String?) {
        this.chunks = chunks
        this.rate = rate
        this.voiceId = voiceId
        index = startIndex.coerceIn(0, maxOf(0, chunks.size - 1))
        try { audioManager.requestAudioFocus(focusRequest) } catch (_: Exception) { }
        setTransport(Transport.PLAYING)
        speakCurrent()
    }

    fun pause() {
        if (transport != Transport.PLAYING) return
        engine?.stop()
        setTransport(Transport.PAUSED)
    }

    fun resume() {
        if (transport != Transport.PAUSED) return
        setTransport(Transport.PLAYING)
        speakCurrent()
    }

    fun stop() {
        engine?.stop()
        setTransport(Transport.IDLE)
    }

    fun seek(to: Int) {
        if (chunks.isEmpty()) return
        index = to.coerceIn(0, chunks.size - 1)
        if (transport == Transport.IDLE) { onIndex(index); return }
        setTransport(Transport.PLAYING)
        speakCurrent()
    }

    fun setRate(newRate: Float) {
        rate = newRate.coerceIn(0.5f, 3f)
        if (transport == Transport.PLAYING) speakCurrent()
    }

    fun setVoice(newVoiceId: String?) {
        voiceId = newVoiceId
        if (transport == Transport.PLAYING) speakCurrent()
    }

    /** One-shot preview: stops any ongoing playback, speaks one line, ends idle. */
    fun preview(text: String, rate: Float, voiceId: String?, onDone: () -> Unit = {}) {
        val e = engine ?: return
        engine?.stop()
        setTransport(Transport.IDLE)
        chunks = emptyList()
        previewDone = onDone
        e.speakOne(text, PREVIEW_ID, rate, voiceId)
    }

    private var previewDone: (() -> Unit)? = null

    private fun onUtteranceDone(id: String) {
        if (id == PREVIEW_ID) {
            val done = previewDone; previewDone = null
            done?.invoke()
            return
        }
        if (transport != Transport.PLAYING) return
        if (index >= chunks.size - 1) {
            setTransport(Transport.IDLE)
        } else {
            index++
            speakCurrent()
        }
    }

    private fun onUtteranceError(id: String) {
        if (id == PREVIEW_ID) {
            previewDone = null
            onError("Preview failed — is an offline English voice installed?")
            return
        }
        if (transport != Transport.PLAYING) return
        setTransport(Transport.IDLE)
        onError("Speech stopped — is an offline English voice installed on this device?")
    }

    fun shutdown() {
        stop()
        engine?.shutdown()
    }

    companion object { const val PREVIEW_ID = "preview" }
}
