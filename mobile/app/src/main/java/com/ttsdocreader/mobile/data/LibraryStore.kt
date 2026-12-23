package com.ttsdocreader.mobile.data

import android.content.Context
import com.ttsdocreader.mobile.domain.Boundary
import com.ttsdocreader.mobile.domain.Chunk
import com.ttsdocreader.mobile.domain.CleanerConfig
import com.ttsdocreader.mobile.domain.SkipRecord
import com.ttsdocreader.mobile.domain.TextBlock
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.UUID

/** A persisted document: raw blocks (for re-cleaning) + derived chunks. */
data class StoredDocument(
    val id: String,
    val title: String,
    var author: String = "",
    var pageCount: Int = 0,
    var openedAt: Long = System.currentTimeMillis(),
    var index: Int = 0,
    var blocks: List<TextBlock> = emptyList(),
    var chunks: List<Chunk> = emptyList(),
    var skipped: List<SkipRecord> = emptyList(),
    var flagged: List<SkipRecord> = emptyList(),
    var skipFootnotes: Boolean = true,
    var skipBibliography: Boolean = true,
    var skipToc: Boolean = true,
    var skipDedications: Boolean = false,
    var skipCaptions: Boolean = true,
    var skipSidebars: Boolean = true,
    var restoredFingerprints: MutableList<String> = mutableListOf(),
    var extraPatterns: MutableList<String> = mutableListOf(),
) {
    fun cleanerConfig() = CleanerConfig(
        skipFootnotes = skipFootnotes, skipBibliography = skipBibliography,
        skipTableOfContents = skipToc, skipDedications = skipDedications,
        skipCaptions = skipCaptions, skipSidebars = skipSidebars,
        restoredFingerprints = restoredFingerprints.toSet(),
        extraPatterns = extraPatterns.toList(),
    )
}

/** On-device document library (filesDir/documents/<id>.json). Fully offline. */
class LibraryStore(context: Context) {
    private val dir = File(context.applicationContext.filesDir, "documents").apply { mkdirs() }

    fun list(): List<StoredDocument> =
        dir.listFiles()?.filter { it.extension == "json" }?.mapNotNull { runCatching { load(it.nameWithoutExtension) }.getOrNull() }
            ?.sortedByDescending { it.openedAt } ?: emptyList()

    fun load(id: String): StoredDocument? {
        val f = File(dir, "$id.json")
        if (!f.exists()) return null
        val o = JSONObject(f.readText())
        val doc = StoredDocument(
            id = o.optString("id", id), title = o.optString("title"), author = o.optString("author"),
            pageCount = o.optInt("pageCount"), openedAt = o.optLong("openedAt"), index = o.optInt("index"),
            skipFootnotes = o.optBoolean("skipFootnotes", true), skipBibliography = o.optBoolean("skipBibliography", true),
            skipToc = o.optBoolean("skipToc", true), skipDedications = o.optBoolean("skipDedications", false),
            skipCaptions = o.optBoolean("skipCaptions", true), skipSidebars = o.optBoolean("skipSidebars", true),
            restoredFingerprints = o.optJSONArray("restored")?.strings() ?: mutableListOf(),
            extraPatterns = o.optJSONArray("patterns")?.strings() ?: mutableListOf(),
        )
        doc.blocks = o.optJSONArray("blocks")?.let { arr ->
            List(arr.length()) { i ->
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
        } ?: emptyList()
        doc.chunks = o.optJSONArray("chunks")?.let { arr ->
            List(arr.length()) { i ->
                val c = arr.getJSONObject(i)
                Chunk(c.optString("t"), c.optInt("ps"), c.optInt("pe"),
                    runCatching { Boundary.valueOf(c.optString("b")) }.getOrDefault(Boundary.SENTENCE), c.optInt("i"))
            }
        } ?: emptyList()
        fun skips(key: String) = o.optJSONArray(key)?.let { arr ->
            List(arr.length()) { i ->
                val s = arr.getJSONObject(i)
                SkipRecord(s.optInt("p"), s.optString("r"), s.optString("t"), s.optDouble("s", 1.0).toFloat(), s.optString("fp"), s.optBoolean("flag"))
            }
        } ?: emptyList()
        doc.skipped = skips("skipped"); doc.flagged = skips("flagged")
        return doc
    }

    fun save(doc: StoredDocument) {
        val o = JSONObject()
        o.put("id", doc.id); o.put("title", doc.title); o.put("author", doc.author)
        o.put("pageCount", doc.pageCount); o.put("openedAt", doc.openedAt); o.put("index", doc.index)
        o.put("skipFootnotes", doc.skipFootnotes); o.put("skipBibliography", doc.skipBibliography)
        o.put("skipToc", doc.skipToc); o.put("skipDedications", doc.skipDedications)
        o.put("skipCaptions", doc.skipCaptions); o.put("skipSidebars", doc.skipSidebars)
        o.put("restored", JSONArray(doc.restoredFingerprints)); o.put("patterns", JSONArray(doc.extraPatterns))
        o.put("blocks", JSONArray().apply {
            for (b in doc.blocks) put(JSONObject().apply {
                put("t", b.text); put("p", b.page); put("x0", b.x0.toDouble()); put("y0", b.y0.toDouble())
                put("x1", b.x1.toDouble()); put("y1", b.y1.toDouble()); put("pw", b.pageWidth.toDouble())
                put("ph", b.pageHeight.toDouble()); put("fs", b.fontSize.toDouble()); put("font", b.fontName)
                put("rot", b.rotation.toDouble()); put("color", b.color); put("col", b.column)
                put("ord", b.order); put("head", b.headingHint)
            })
        })
        o.put("chunks", JSONArray().apply {
            for (c in doc.chunks) put(JSONObject().apply {
                put("t", c.text); put("ps", c.pageStart); put("pe", c.pageEnd); put("b", c.boundary.name); put("i", c.index)
            })
        })
        fun skips(list: List<SkipRecord>) = JSONArray().apply {
            for (s in list) put(JSONObject().apply {
                put("p", s.page); put("r", s.reason); put("t", s.text); put("s", s.score.toDouble()); put("fp", s.fingerprint); put("flag", s.flaggedOnly)
            })
        }
        o.put("skipped", skips(doc.skipped)); o.put("flagged", skips(doc.flagged))
        File(dir, "${doc.id}.json").writeText(o.toString())
    }

    fun newId(): String = UUID.randomUUID().toString().replace("-", "")
}

private fun JSONArray.strings(): MutableList<String> = MutableList(length()) { optString(it) }
