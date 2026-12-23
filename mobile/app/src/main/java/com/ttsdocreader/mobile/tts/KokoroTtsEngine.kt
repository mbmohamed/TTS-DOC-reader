package com.ttsdocreader.mobile.tts

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.util.Log
import com.k2fsa.sherpa.onnx.OfflineTts
import com.k2fsa.sherpa.onnx.OfflineTtsConfig
import com.k2fsa.sherpa.onnx.OfflineTtsKokoroModelConfig
import com.k2fsa.sherpa.onnx.OfflineTtsModelConfig
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicReference

/**
 * Kokoro-82M offline TTS via sherpa-onnx (bundled multi-lang v1.0 model in
 * APK assets, English lexicons). Synthesis runs on a dedicated thread and
 * streams PCM floats into an AudioTrack through generateWithCallback, so
 * stop/preview stays responsive. Implements the same TtsEngine port as
 * the system engine; utterance completion callbacks mirror its contract.
 */
class KokoroTtsEngine(context: Context) : TtsEngine {
    override val id = "kokoro"
    override val label = "Kokoro (presets)"

    private val appContext = context.applicationContext
    @Volatile private var tts: OfflineTts? = null
    @Volatile private var ready = false
    private val cancelled = AtomicBoolean(false)
    private val trackRef = AtomicReference<AudioTrack?>(null)
    private val workThread = AtomicReference<Thread?>(null)

    var onUtteranceDone: (String) -> Unit = {}
    var onUtteranceError: (String) -> Unit = {}

    private val loadLock = Any()
    @Volatile private var readyCallback: ((Boolean) -> Unit)? = null

    /**
     * Lazy: does NOT load the 311 MB model now. Loading happens on the first
     * speakOne() call (on its work thread) — eager loading at app start
     * competes with the WebView for RAM and can get the process killed on
     * low-memory devices. The ready callback fires after that first load.
     */
    override fun init(onReady: (Boolean) -> Unit) {
        if (ready) { onReady(true); return }
        readyCallback = onReady
    }

    private fun ensureLoaded(): Boolean {
        if (ready && tts != null) return true
        synchronized(loadLock) {
            if (ready && tts != null) return true
            val ok = try {
                // sherpa's Kokoro processor exits the process if the
                // espeak-ng-data directory is not copied to writable storage
                // (piper-phonemize-lexicon requires it for OOV words).
                val dataDir = copyEspeakData()
                val kokoro = OfflineTtsKokoroModelConfig(
                    model = "$MODEL_DIR/model.onnx",
                    voices = "$MODEL_DIR/voices.bin",
                    tokens = "$MODEL_DIR/tokens.txt",
                    dataDir = dataDir,
                    lexicon = "$MODEL_DIR/lexicon-us-en.txt,$MODEL_DIR/lexicon-gb-en.txt",
                    lang = "en-us",
                )
                val config = OfflineTtsConfig(
                    model = OfflineTtsModelConfig(kokoro = kokoro, numThreads = 2, provider = "cpu"),
                )
                tts = OfflineTts(assetManager = appContext.assets, config = config)
                ready = true
                Log.i(TAG, "Kokoro ready: speakers=${tts?.numSpeakers()} sr=${tts?.sampleRate()}")
                true
            } catch (e: Exception) {
                Log.e(TAG, "Kokoro init failed", e)
                ready = false
                false
            }
            val cb = readyCallback
            readyCallback = null
            cb?.invoke(ok)
            return ok
        }
    }

    override fun isReady(): Boolean = ready

    override fun voices(): List<VoiceOption> =
        ENGLISH_PRESETS.map { (id, label, gender) -> VoiceOption(id, "$label (${gender.lowercase()})") }

    override fun speakOne(text: String, utteranceId: String, rate: Float, voiceId: String?) {
        stopInternal()
        cancelled.set(false)
        val sid = speakerIndex(voiceId)
        val thread = Thread {
            var track: AudioTrack? = null
            try {
                // Lazy load on this work thread (first use only).
                if (!ensureLoaded()) {
                    onUtteranceError(utteranceId)
                    return@Thread
                }
                val engine = tts ?: run {
                    onUtteranceError(utteranceId)
                    return@Thread
                }
                val sr = engine.sampleRate()
                track = AudioTrack.Builder()
                    .setAudioAttributes(
                        AudioAttributes.Builder()
                            .setUsage(AudioAttributes.USAGE_ASSISTANCE_ACCESSIBILITY)
                            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                            .build(),
                    )
                    .setAudioFormat(
                        AudioFormat.Builder()
                            .setEncoding(AudioFormat.ENCODING_PCM_FLOAT)
                            .setSampleRate(sr)
                            .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                            .build(),
                    )
                    .setBufferSizeInBytes(sr * 2)
                    .setTransferMode(AudioTrack.MODE_STREAM)
                    .build()
                trackRef.set(track)
                track.play()
                val result = engine.generateWithCallback(text, sid, rate) { samples ->
                    if (cancelled.get()) {
                        1 // stop generation
                    } else {
                        track.write(samples, 0, samples.size, AudioTrack.WRITE_BLOCKING)
                        0 // continue
                    }
                }
                if (result.samples.isNotEmpty()) {
                    track.write(result.samples, 0, result.samples.size, AudioTrack.WRITE_BLOCKING)
                }
                if (cancelled.get()) onUtteranceError(utteranceId) else onUtteranceDone(utteranceId)
            } catch (e: Exception) {
                Log.e(TAG, "Kokoro synthesis failed", e)
                onUtteranceError(utteranceId)
            } finally {
                try { track?.pause(); track?.flush(); track?.release() } catch (_: Exception) { }
                trackRef.compareAndSet(track, null)
            }
        }
        thread.isDaemon = true
        thread.name = "kokoro-speak"
        workThread.set(thread)
        thread.start()
    }

    /** Copy bundled espeak-ng-data assets to filesDir (once) and return its path. */
    private fun copyEspeakData(): String {
        val dest = java.io.File(appContext.filesDir, "espeak-ng-data")
        val marker = java.io.File(dest, ".copied")
        if (!marker.exists()) {
            dest.deleteRecursively()
            dest.mkdirs()
            fun copyDir(assetPath: String, outDir: java.io.File) {
                for (name in appContext.assets.list(assetPath).orEmpty()) {
                    val childAsset = "$assetPath/$name"
                    val children = appContext.assets.list(childAsset)
                    val out = java.io.File(outDir, name)
                    if (!children.isNullOrEmpty()) {
                        out.mkdirs()
                        copyDir(childAsset, out)
                    } else {
                        appContext.assets.open(childAsset).use { input ->
                            out.outputStream().use { input.copyTo(it) }
                        }
                    }
                }
            }
            copyDir("$MODEL_DIR/espeak-ng-data", dest)
            marker.writeText("ok")
        }
        return dest.absolutePath
    }

    private fun speakerIndex(voiceId: String?): Int {
        val idx = ENGLISH_PRESETS.indexOfFirst { it.first == voiceId }
        return if (idx >= 0) idx else DEFAULT_SPEAKER
    }

    private fun stopInternal() {
        cancelled.set(true)
        try { trackRef.get()?.pause(); trackRef.get()?.flush() } catch (_: Exception) { }
    }

    override fun stop() = stopInternal()

    override fun shutdown() {
        stopInternal()
        ready = false
        try { tts?.release() } catch (_: Exception) { }
        tts = null
    }

    companion object {
        private const val TAG = "KokoroTts"
        private const val MODEL_DIR = "kokoro-multi-lang-v1_0"
        private const val DEFAULT_SPEAKER = 3 // af_heart in Kokoro's voice order

        /** English preset catalogue in Kokoro voices.bin order (sid = index). */
        val ENGLISH_PRESETS: List<Triple<String, String, String>> = listOf(
            Triple("af_alloy", "Alloy", "female"), Triple("af_aoede", "Aoede", "female"),
            Triple("af_bella", "Bella", "female"), Triple("af_heart", "Heart", "female"),
            Triple("af_jessica", "Jessica", "female"), Triple("af_kore", "Kore", "female"),
            Triple("af_nicole", "Nicole", "female"), Triple("af_nova", "Nova", "female"),
            Triple("af_river", "River", "female"), Triple("af_sarah", "Sarah", "female"),
            Triple("af_sky", "Sky", "female"),
            Triple("am_adam", "Adam", "male"), Triple("am_echo", "Echo", "male"),
            Triple("am_eric", "Eric", "male"), Triple("am_fenrir", "Fenrir", "male"),
            Triple("am_liam", "Liam", "male"), Triple("am_michael", "Michael", "male"),
            Triple("am_onyx", "Onyx", "male"), Triple("am_puck", "Puck", "male"),
            Triple("am_santa", "Santa", "male"),
            Triple("bf_alice", "Alice", "female"), Triple("bf_emma", "Emma", "female"),
            Triple("bf_isabella", "Isabella", "female"), Triple("bf_lily", "Lily", "female"),
            Triple("bm_daniel", "Daniel", "male"), Triple("bm_fable", "Fable", "male"),
            Triple("bm_george", "George", "male"), Triple("bm_lewis", "Lewis", "male"),
        )
    }
}
