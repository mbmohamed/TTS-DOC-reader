package com.ttsdocreader.mobile.bridge

import android.content.Context
import android.util.Base64
import android.webkit.JavascriptInterface
import com.ttsdocreader.mobile.data.VoiceProfileStore
import com.ttsdocreader.mobile.domain.Cleaner
import com.ttsdocreader.mobile.domain.CleanerConfig
import com.ttsdocreader.mobile.domain.Normalizer
import com.ttsdocreader.mobile.domain.Paragraph
import com.ttsdocreader.mobile.domain.Segmenter
import com.ttsdocreader.mobile.domain.SkipRecord
import com.ttsdocreader.mobile.domain.TextBlock
import com.ttsdocreader.mobile.extract.Extractors
import com.ttsdocreader.mobile.tts.KokoroTtsEngine
import com.ttsdocreader.mobile.tts.SystemTtsEngine
import com.ttsdocreader.mobile.tts.TtsEngine
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.util.concurrent.Executors

/**
 * JavaScript bridge for the identical React frontend running in a WebView.
 * The frontend stays unchanged visually; this adapter supplies the native
 * services it used from the Python backend:
 *  - document extraction+cleaning+segmentation (Kotlin domain core),
 *  - Android system TTS (one utterance at a time, JS sequences chunks),
 *  - voice profile sample storage is handled in JS (IndexedDB/Dexie).
 * Async results return via window.__bridgeResolve(callId, jsonString).
 */
class AndroidBridge(
    context: Context,
    private val evalJs: (String) -> Unit,
) {
    private val executor = Executors.newSingleThreadExecutor { r ->
        Thread(r, "android-bridge").apply { isDaemon = true }
    }
    private val engine = SystemTtsEngine(context.applicationContext)
    private val kokoro = KokoroTtsEngine(context.applicationContext)
    @Volatile private var engineReady = false

    private fun engineFor(id: String): TtsEngine = if (id == "kokoro") kokoro else engine

    init {
        engine.onUtteranceDone = { id ->
            evalJs("window.__ttsDone && window.__ttsDone(${jsString(id)})")
        }
        engine.onUtteranceError = { id ->
            evalJs("window.__ttsError && window.__ttsError(${jsString(id)}, 'Speech error — is an offline English voice installed?')")
        }
        kokoro.onUtteranceDone = { id ->
            evalJs("window.__ttsDone && window.__ttsDone(${jsString(id)})")
        }
        kokoro.onUtteranceError = { id ->
            evalJs("window.__ttsError && window.__ttsError(${jsString(id)}, 'Kokoro speech error')")
        }
        engine.init { ready ->
            engineReady = ready
            evalJs("window.__ttsReady && window.__ttsReady($ready)")
        }
        kokoro.init { ready ->
            evalJs("window.__ttsReady && window.__ttsReady($ready)")
        }
    }

    fun dispose() {
        executor.shutdownNow()
        engine.shutdown()
        kokoro.shutdown()
    }

    @JavascriptInterface fun ping(): String = "android"

    @JavascriptInterface fun ttsVoices(engineId: String): String {
        val arr = JSONArray()
        for (v in engineFor(engineId).voices()) arr.put(JSONObject().put("id", v.id).put("label", v.label))
        return arr.toString()
    }

    @JavascriptInterface fun ttsSpeak(utteranceId: String, text: String, rate: Double, voiceId: String, engineId: String) {
        engineFor(engineId).speakOne(text, utteranceId, rate.toFloat(), voiceId.ifBlank { null })
    }

    @JavascriptInterface fun ttsStop(engineId: String) = engineFor(engineId).stop()

    @JavascriptInterface
    fun extractAndProcess(callId: String, name: String, base64Data: String, configJson: String) {
        executor.execute {
            val result = runCatching {
                val bytes = Base64.decode(base64Data, Base64.DEFAULT)
                val (info, blocks) = Extractors.forName(name).extract(name) { ByteArrayInputStream(bytes) }
                process(blocks, configFromJson(configJson), info.title, info.author, info.pageCount)
            }
            reply(callId, result)
        }
    }

    @JavascriptInterface
    fun processBlocks(callId: String, blocksJson: String, configJson: String, title: String, author: String, pageCount: Int) {
        executor.execute {
            val result = runCatching {
                process(blocksFromJson(blocksJson), configFromJson(configJson), title, author, pageCount)
            }
            reply(callId, result)
        }
    }

    private fun reply(callId: String, result: Result<JSONObject>) {
        val payload = result.fold(
            onSuccess = { it.toString() },
            onFailure = { JSONObject().put("error", it.message ?: "Processing failed").toString() },
        )
        evalJs("window.__bridgeResolve && window.__bridgeResolve(${jsString(callId)}, ${jsString(payload)})")
    }

    private fun configFromJson(json: String): CleanerConfig {
        val o = runCatching { JSONObject(json) }.getOrDefault(JSONObject())
        return CleanerConfig(
            skipFootnotes = o.optBoolean("skip_footnotes", true),
            skipBibliography = o.optBoolean("skip_bibliography", true),
            skipTableOfContents = o.optBoolean("skip_table_of_contents", true),
            skipDedications = o.optBoolean("skip_dedications", false),
            skipCaptions = o.optBoolean("skip_captions", true),
            skipSidebars = o.optBoolean("skip_sidebars", true),
            restoredFingerprints = o.optJSONArray("restored_fingerprints")?.let { a ->
                (0 until a.length()).map { a.optString(it) }.toSet()
            } ?: emptySet(),
            extraPatterns = o.optJSONArray("extra_patterns")?.let { a ->
                (0 until a.length()).map { a.optString(it) }
            } ?: emptyList(),
        )
    }

    private fun process(blocks: List<TextBlock>, config: CleanerConfig, title: String, author: String, pageCount: Int): JSONObject {
        val cleaned = Cleaner.clean(blocks, config)
        val normalized = cleaned.paragraphs.map {
            Paragraph(Normalizer.normalize(it.text), it.pageStart, it.pageEnd, it.kind)
        }
        val chunks = Segmenter.segmentAll(normalized)
        fun skipJson(s: SkipRecord) = JSONObject().apply {
            put("block_id", ""); put("page", s.page); put("reason", s.reason); put("text", s.text)
            put("score", s.score.toDouble()); put("features", JSONObject()); put("action", if (s.flaggedOnly) "keep_flagged" else "skip")
            put("fingerprint", s.fingerprint)
        }
        val byReason = JSONObject()
        for ((reason, group) in cleaned.skipped.groupBy { it.reason }) {
            byReason.put(reason, JSONArray().apply { group.forEach { put(skipJson(it)) } })
        }
        return JSONObject().apply {
            put("info", JSONObject().apply {
                put("title", title); put("author", author); put("page_count", pageCount); put("source_path", "")
            })
            put("intro_text", "")
            put("chunks", JSONArray().apply {
                chunks.forEach { c -> put(JSONObject().apply {
                    put("index", c.index); put("text", c.text); put("page_start", c.pageStart)
                    put("page_end", c.pageEnd); put("boundary", c.boundary.name.lowercase())
                }) }
            })
            put("skipped_by_reason", byReason)
            put("skipped_count", cleaned.skipped.size)
            put("flagged", JSONArray().apply { cleaned.flagged.forEach { put(skipJson(it)) } })
            put("blocks", blocksToJson(blocks))
        }
    }

    private fun blocksToJson(blocks: List<TextBlock>): JSONArray = JSONArray().apply {
        for (b in blocks) put(JSONObject().apply {
            put("t", b.text); put("p", b.page); put("x0", b.x0.toDouble()); put("y0", b.y0.toDouble())
            put("x1", b.x1.toDouble()); put("y1", b.y1.toDouble()); put("pw", b.pageWidth.toDouble())
            put("ph", b.pageHeight.toDouble()); put("fs", b.fontSize.toDouble()); put("font", b.fontName)
            put("rot", b.rotation.toDouble()); put("color", b.color); put("col", b.column)
            put("ord", b.order); put("head", b.headingHint)
        })
    }

    private fun blocksFromJson(json: String): List<TextBlock> {
        val arr = JSONArray(json)
        return List(arr.length()) { i ->
            val b = arr.getJSONObject(i)
            TextBlock(
                text = b.optString("t"), page = b.optInt("p"), x0 = b.optDouble("x0").toFloat(),
                y0 = b.optDouble("y0").toFloat(), x1 = b.optDouble("x1").toFloat(), y1 = b.optDouble("y1").toFloat(),
                pageWidth = b.optDouble("pw", 612.0).toFloat(), pageHeight = b.optDouble("ph", 792.0).toFloat(),
                fontSize = b.optDouble("fs", 11.0).toFloat(), fontName = b.optString("font"),
                rotation = b.optDouble("rot").toFloat(), color = b.optInt("color"),
                column = b.optInt("col"), order = b.optInt("ord"), headingHint = b.optBoolean("head"),
            )
        }
    }

    private fun jsString(s: String): String = JSONObject.quote(s)
}
