package com.ttsdocreader.mobile.extract

import android.util.Xml
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.text.PDFTextStripper
import com.tom_roush.pdfbox.text.TextPosition
import com.ttsdocreader.mobile.domain.DocInfo
import com.ttsdocreader.mobile.domain.TextBlock
import org.jsoup.Jsoup
import org.xmlpull.v1.XmlPullParser
import java.io.ByteArrayInputStream
import java.io.File
import java.io.InputStream
import java.util.zip.ZipInputStream
import kotlin.math.roundToInt

/** Driven-adapter port: document bytes -> layout-carrying text blocks. */
interface DocumentExtractor {
    fun extract(name: String, open: () -> InputStream): Pair<DocInfo, List<TextBlock>>
}

object Extractors {
    fun forName(name: String): DocumentExtractor = when (name.substringAfterLast('.', "").lowercase()) {
        "pdf" -> PdfExtractor
        "epub" -> EpubExtractor
        "docx" -> DocxExtractor
        "html", "htm" -> HtmlExtractor
        else -> TxtExtractor
    }
    fun supported(name: String): Boolean =
        name.substringAfterLast('.', "").lowercase() in setOf("pdf", "epub", "docx", "html", "htm", "txt")
}

private fun assignOrder(blocks: List<TextBlock>) {
    val sorted = blocks.sortedWith(compareBy<TextBlock> { it.page }.thenBy { it.column }.thenBy { it.y0 }.thenBy { it.x0 })
    sorted.forEachIndexed { i, b -> b.order = i }
}

private fun assignColumns(blocks: MutableList<TextBlock>, pageWidth: Float) {
    val eligible = blocks.filter { it.width <= 0.65f * pageWidth }
    if (eligible.size < 4 || pageWidth <= 0) return
    var bestGutter = -1f; var bestScore = -1
    var gx = 0.30f * pageWidth
    while (gx < 0.70f * pageWidth) {
        gx += maxOf(4f, 0.02f * pageWidth)
        val left = eligible.count { it.x1 <= gx + 2 }
        val right = eligible.count { it.x0 >= gx - 2 }
        val cross = eligible.size - left - right
        if (left >= 0.2f * eligible.size && right >= 0.2f * eligible.size && cross <= 0.1f * eligible.size) {
            val score = minOf(left, right) - cross
            if (score > bestScore) { bestScore = score; bestGutter = gx }
        }
    }
    if (bestGutter < 0) return
    blocks.forEach { it.column = if (it.centerX < bestGutter) 0 else 1 }
}

private fun synthY(indexOnPage: Int): Float = 72f + (indexOnPage % 40) * 14f

// ---------------------------------------------------------------- PDF
object PdfExtractor : DocumentExtractor {
    private class PosStripper : PDFTextStripper() {
        var page: Int = 1
        var pageWidth: Float = 612f
        var pageHeight: Float = 792f
        val lines = mutableListOf<TextBlock>()
        private val buckets = linkedMapOf<Int, MutableList<TextPosition>>()

        fun beginPage() { buckets.clear() }

        fun finishPage() {
            for ((_, positions) in buckets) {
                // Join in x-order, inserting a space where the horizontal gap
                // between fragments is wide enough (number/title columns etc).
                val sb = StringBuilder()
                var prevEnd = Double.NEGATIVE_INFINITY
                for (pos in positions.sortedBy { it.x }) {
                    val unicode = pos.unicode ?: continue
                    if (sb.isNotEmpty() && pos.x - prevEnd > pos.fontSizeInPt * 0.25f &&
                        !sb.last().isWhitespace() && !unicode.startsWith(" ")
                    ) sb.append(' ')
                    sb.append(unicode)
                    prevEnd = maxOf(prevEnd, (pos.x + pos.width).toDouble())
                }
                val text = sb.toString().trim()
                if (text.isEmpty()) continue
                val x0 = positions.minOf { it.x }
                val x1 = positions.maxOf { it.x + it.width }
                val yTop = pageHeight - positions.maxOf { it.y }
                val yBot = yTop + positions.maxOf { it.height }.coerceAtLeast(positions.first().fontSizeInPt)
                val first = positions.first()
                lines += TextBlock(
                    text = text, page = page, x0 = x0, y0 = yTop, x1 = x1, y1 = yBot,
                    pageWidth = pageWidth, pageHeight = pageHeight,
                    fontSize = first.fontSizeInPt,
                    fontName = first.font?.fontDescriptor?.fontName ?: first.font?.subType ?: "",
                )
            }
            buckets.clear()
        }

        override fun writeString(text: String, textPositions: MutableList<TextPosition>) {
            try { super.writeString(text, textPositions) } catch (_: Exception) { }
            for (pos in textPositions) {
                val key = (pos.y / 5f).roundToInt()
                buckets.getOrPut(key) { mutableListOf() } += pos
            }
        }
    }

    override fun extract(name: String, open: () -> InputStream): Pair<DocInfo, List<TextBlock>> {
        val blocks = mutableListOf<TextBlock>()
        var info = DocInfo(pageCount = 0)
        open().use { input ->
            PDDocument.load(input).use { doc ->
                val meta = doc.documentInformation
                info = DocInfo(
                    title = meta?.title ?: "", author = meta?.author ?: "",
                    pageCount = doc.numberOfPages,
                )
                val stripper = PosStripper()
                for (p in 0 until doc.numberOfPages) {
                    val page = doc.getPage(p)
                    val w = page.mediaBox.width; val h = page.mediaBox.height
                    stripper.page = p + 1; stripper.pageWidth = w; stripper.pageHeight = h
                    stripper.startPage = p + 1; stripper.endPage = p + 1
                    stripper.beginPage()
                    stripper.getText(doc)
                    stripper.finishPage()
                    val pageBlocks = stripper.lines.filter { it.page == p + 1 }.toMutableList()
                    assignColumns(pageBlocks, w)
                    blocks += pageBlocks
                }
            }
        }
        assignOrder(blocks)
        return info to blocks
    }
}

// ---------------------------------------------------------------- EPUB
object EpubExtractor : DocumentExtractor {
    override fun extract(name: String, open: () -> InputStream): Pair<DocInfo, List<TextBlock>> {
        val entries = mutableMapOf<String, ByteArray>()
        ZipInputStream(open()).use { zip ->
            var e = zip.nextEntry
            while (e != null) {
                if (!e.isDirectory) entries[e.name] = zip.readBytes()
                e = zip.nextEntry
            }
        }
        fun textOf(path: String) = entries[path]?.decodeToString()
        val container = textOf("META-INF/container.xml") ?: ""
        val opfPath = Regex("full-path=\"([^\"]+)\"").find(container)?.groupValues?.get(1) ?: ""
        val opf = textOf(opfPath) ?: ""
        val base = opfPath.substringBeforeLast('/', "")
        val title = Regex("(?s)<dc:title[^>]*>([^<]*)</dc:title>").find(opf)?.groupValues?.get(1)?.trim() ?: ""
        val author = Regex("(?s)<dc:creator[^>]*>([^<]*)</dc:creator>").find(opf)?.groupValues?.get(1)?.trim() ?: ""
        val manifest = Regex("<item[^>]+id=\"([^\"]+)\"[^>]+href=\"([^\"]+)\"").findAll(opf)
            .associate { it.groupValues[1] to it.groupValues[2] } +
            Regex("<item[^>]+href=\"([^\"]+)\"[^>]+id=\"([^\"]+)\"").findAll(opf)
                .associate { it.groupValues[2] to it.groupValues[1] }
        val spineIds = Regex("<itemref[^>]+idref=\"([^\"]+)\"").findAll(opf).map { it.groupValues[1] }.toList()
        val blocks = mutableListOf<TextBlock>()
        spineIds.forEachIndexed { idx, id ->
            val href = manifest[id] ?: return@forEachIndexed
            val path = if (href.startsWith("/")) href.trimStart('/') else if (base.isEmpty()) href else "$base/$href"
            val html = textOf(path) ?: return@forEachIndexed
            blocks += htmlBlocks(html, idx + 1, "epub")
        }
        assignOrder(blocks)
        return DocInfo(title = title, author = author, pageCount = spineIds.size) to blocks
    }
}

// ---------------------------------------------------------------- DOCX
object DocxExtractor : DocumentExtractor {
    override fun extract(name: String, open: () -> InputStream): Pair<DocInfo, List<TextBlock>> {
        var xml = ""
        ZipInputStream(open()).use { zip ->
            var e = zip.nextEntry
            while (e != null) {
                if (e.name == "word/document.xml") { xml = zip.readBytes().decodeToString(); break }
                e = zip.nextEntry
            }
        }
        val blocks = mutableListOf<TextBlock>()
        var idx = 0
        for (para in Regex("(?s)<w:p[ >].*?</w:p>").findAll(xml)) {
            val chunk = para.value
            val style = Regex("<w:pStyle[^>]*w:val=\"([^\"]+)\"").find(chunk)?.groupValues?.get(1) ?: ""
            val heading = style.lowercase().startsWith("heading") || style.lowercase().startsWith("title")
            val text = Regex("(?s)<w:t[^>]*>([^<]*)</w:t>").findAll(chunk)
                .joinToString("") { it.groupValues[1] }.trim()
                .replace(Regex("\\s+"), " ")
            if (text.isEmpty()) continue
            var size = 11f
            Regex("<w:sz[^>]*w:val=\"(\\d+)\"").find(chunk)?.groupValues?.get(1)?.toFloatOrNull()?.let { size = it / 2f }
            if (heading && size <= 11f) size = if ('1' in style) 18f else 14f
            val y = synthY(idx)
            blocks += TextBlock(text, 1, 36f, y, 576f, y + 14f, fontSize = size, headingHint = heading).also { b ->
                b.order = idx
            }
            idx++
        }
        return DocInfo(pageCount = 1) to blocks
    }
}

// ---------------------------------------------------------------- HTML
object HtmlExtractor : DocumentExtractor {
    override fun extract(name: String, open: () -> InputStream): Pair<DocInfo, List<TextBlock>> {
        val html = open().readBytes().decodeToString()
        val doc = Jsoup.parse(html)
        doc.select("script,style,nav,header,footer").remove()
        val blocks = htmlBlocksFromDoc(doc, 1, "html")
        assignOrder(blocks)
        return DocInfo(title = doc.title(), pageCount = 1) to blocks
    }
}

private fun htmlBlocks(html: String, page: Int, source: String): List<TextBlock> =
    htmlBlocksFromDoc(Jsoup.parse(html), page, source)

private fun htmlBlocksFromDoc(doc: org.jsoup.nodes.Document, page: Int, @Suppress("UNUSED_PARAMETER") source: String): List<TextBlock> {
    doc.select("script,style,nav,header,footer").remove()
    val sizes = mapOf("h1" to 24f, "h2" to 19f, "h3" to 16f, "h4" to 13f, "h5" to 12f, "h6" to 11f)
    val blocks = mutableListOf<TextBlock>()
    var idx = 0
    for (el in doc.select("h1,h2,h3,h4,h5,h6,p,li,blockquote")) {
        val text = el.text().trim()
        if (text.isEmpty()) continue
        val tag = el.tagName().lowercase()
        val y = synthY(idx)
        blocks += TextBlock(text, page, 36f, y, 576f, y + 14f, fontSize = sizes[tag] ?: 11f, headingHint = tag in sizes)
        idx++
    }
    return blocks
}

// ---------------------------------------------------------------- TXT
object TxtExtractor : DocumentExtractor {
    override fun extract(name: String, open: () -> InputStream): Pair<DocInfo, List<TextBlock>> {
        val text = open().readBytes().decodeToString()
        val pages = text.split('\u000C').ifEmpty { listOf(text) }
        val blocks = mutableListOf<TextBlock>()
        var order = 0
        pages.forEachIndexed { pageIdx, pageText ->
            var idx = 0
            for (para in pageText.split(Regex("\n\\s*\n"))) {
                for (line in para.lines()) {
                    val t = line.trim()
                    if (t.isEmpty()) continue
                    val y = synthY(idx)
                    blocks += TextBlock(t, pageIdx + 1, 36f, y, 576f, y + 14f, order = order)
                    order++; idx++
                }
            }
        }
        return DocInfo(pageCount = pages.size) to blocks
    }
}

// Silence unused-import warnings for XmlPullParser in JVM-adjacent configs.
@Suppress("unused") private val _xmlPullMarker: XmlPullParser? = null
