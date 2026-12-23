package com.ttsdocreader.mobile.domain

import kotlin.math.abs
import kotlin.math.roundToInt

/** Cleaner configuration (mirrors backend config/patterns.yaml toggles). */
data class CleanerConfig(
    val skipTitlePage: Boolean = true,
    val skipTableOfContents: Boolean = true,
    val skipDedications: Boolean = false,
    val skipFootnotes: Boolean = true,
    val skipCaptions: Boolean = true,
    val announceFigures: Boolean = false,
    val skipSidebars: Boolean = true,
    val skipBibliography: Boolean = true,
    /** Mid-page learned boilerplate: keep + flag (default) or skip. */
    val learnedMidpageSkip: Boolean = false,
    /** Fingerprints the user explicitly restored — always kept. */
    val restoredFingerprints: Set<String> = emptySet(),
    /** Extra always-skip regex patterns for this document. */
    val extraPatterns: List<String> = emptyList(),
)

/**
 * Port of the backend Cleaner (cleaner/cleaner.py) main rules:
 * adaptive positional header/footer bands clustered by page parity,
 * page numbers, front matter/TOC/bibliography state machines, parasite
 * patterns, watermarks, learned boilerplate (kept + flagged by default),
 * footnotes/captions/sidebars, heading detection, and paragraph assembly
 * with dehyphenation, first-line-indent breaks, drop-cap merging and
 * cross-page sentence joins. Conservative failure throughout.
 */
object Cleaner {

    private val PARASITE_PATTERNS = listOf(
        Regex("^copyright\\b.*", RegexOption.IGNORE_CASE),
        Regex("all rights reserved", RegexOption.IGNORE_CASE),
        Regex("^printed in\\b.*", RegexOption.IGNORE_CASE),
        Regex("\\bISBN\\b[: ]", RegexOption.IGNORE_CASE),
        Regex("\\bLCCN\\b[: ]", RegexOption.IGNORE_CASE),
        Regex("scanned by\\b.*", RegexOption.IGNORE_CASE),
        Regex("digitized by google", RegexOption.IGNORE_CASE),
        Regex("digitised by google", RegexOption.IGNORE_CASE),
        Regex("downloaded from\\b.*", RegexOption.IGNORE_CASE),
        Regex("uploaded by\\b.*", RegexOption.IGNORE_CASE),
        Regex("licensed to\\b.*", RegexOption.IGNORE_CASE),
        Regex("^confidential\\b.*", RegexOption.IGNORE_CASE),
        Regex("free ebooks? at\\b.*", RegexOption.IGNORE_CASE),
        Regex("download .*ebooks? (at|from)\\b.*", RegexOption.IGNORE_CASE),
        Regex("subscribe to .*newsletter", RegexOption.IGNORE_CASE),
        Regex("^www\\.\\S+\\s*$", RegexOption.IGNORE_CASE),
        Regex("^\\S+@\\S+\\.\\S+\\s*$"),
        Regex("^doi:\\s*\\S+\\s*$", RegexOption.IGNORE_CASE),
    )
    private val PAGE_NUMBER_RE = Regex(
        "^\\s*(-?\\s*\\d+\\s*-?|\\d+\\s*(of|/)\\s*\\d+|page\\s+\\d+(\\s+of\\s+\\d+)?|[ivxlcdm]+|\\d+\\s*[|]\\s*.{1,60}|.{1,60}\\s*[|]\\s*\\d+)\\s*$",
        RegexOption.IGNORE_CASE,
    )
    private val DOT_LEADER_RE = Regex("\\.{3,}\\s*\\d{0,4}\\s*$")
    private val TOC_HEADING_RE = Regex("^(table of contents|contents|list of figures|list of tables)\\s*$", RegexOption.IGNORE_CASE)
    private val BIB_HEADING_RE = Regex("^(bibliography|references|works cited|literature cited)\\s*$", RegexOption.IGNORE_CASE)
    private val DEDICATION_RE = Regex("^dedication\\s*$", RegexOption.IGNORE_CASE)
    private val CAPTION_RE = Regex("^(figure|fig\\.|table|plate|illustration)\\s*[\\dIVX]+(\\s*[:.])?\\s+", RegexOption.IGNORE_CASE)
    private val COPYRIGHT_LINE_RE = Regex("\\b(copyright|isbn|lccn|library of congress|all rights reserved|printed in)\\b", RegexOption.IGNORE_CASE)
    private val FOOTNOTE_MARKER_RE = Regex("^(\\d+[.)]|[*\u2020\u2021])\\s")
    private val TERMINAL_RE = Regex("[.!?:;\"'\u201d)]\\s*$")
    private val SUPERSCRIPTS = mapOf(
        '\u2070' to '0', '\u00b9' to '1', '\u00b2' to '2', '\u00b3' to '3', '\u2074' to '4',
        '\u2075' to '5', '\u2076' to '6', '\u2077' to '7', '\u2078' to '8', '\u2079' to '9', '\u207f' to 'n',
    )

    fun fingerprint(text: String): String =
        text.lowercase()
            .replace(Regex("\\d+"), "#")
            .replace(Regex("[^a-z# ]+"), " ")
            .replace(Regex("\\s+"), " ")
            .trim()

    fun cleanTextInline(raw: String): String {
        var t = raw.map { SUPERSCRIPTS[it] ?: it }.joinToString("")
        t = t.replace(Regex("\\[\\d+]"), "")
        t = t.replace(Regex("https?://\\S+|www\\.\\S+"), "")
        t = t.replace(Regex("\\S+@\\S+\\.\\S+"), "")
        t = DOT_LEADER_RE.replace(t, "")
        t = t.filter { it.code >= 0x20 && !(it.code in 0xE000..0xF8FF) }
        return t.replace(Regex("\\s+"), " ").trim()
    }

    private fun median(values: Collection<Float>): Float {
        if (values.isEmpty()) return 11f
        val s = values.sorted()
        return if (s.size % 2 == 1) s[s.size / 2] else (s[s.size / 2 - 1] + s[s.size / 2]) / 2f
    }

    fun clean(blocksSorted: List<TextBlock>, config: CleanerConfig = CleanerConfig()): CleanResult {
        val extraRegexes = config.extraPatterns.mapNotNull { runCatching { Regex(it, RegexOption.IGNORE_CASE) }.getOrNull() }
        val blocks = blocksSorted.sortedBy { it.order }
        val pages = blocks.map { it.page }.distinct()
        val pageCount = pages.maxOrNull() ?: 0
        val medianFont = median(blocks.filter { it.text.isNotBlank() }.map { it.fontSize })
        val med = if (medianFont > 0) medianFont else 11f

        // Adaptive body extent (mirrors backend): median per-page extent of
        // body-like lines (font >= 0.9*median).
        val tops = mutableMapOf<Int, Float>()
        val bottoms = mutableMapOf<Int, Float>()
        for (b in blocks) {
            if (b.fontSize >= 0.9f * med) {
                tops[b.page] = minOf(tops.getOrDefault(b.page, 1f), b.topFraction)
                bottoms[b.page] = maxOf(bottoms.getOrDefault(b.page, 0f), b.bottomFraction)
            }
        }
        val bodyTop = tops.values.takeIf { it.isNotEmpty() }?.let { median(it) } ?: 0.10f
        val bodyBottom = bottoms.values.takeIf { it.isNotEmpty() }?.let { median(it) } ?: 0.90f

        fun bandOf(b: TextBlock): String? = when {
            b.bottomFraction > bodyBottom + 0.015f || b.bottomFraction > 0.90f -> "footer"
            b.topFraction < bodyTop - 0.015f || b.topFraction < 0.10f -> "header"
            else -> null
        }

        val pagesByParity = pages.groupBy { it % 2 }.mapValues { it.value.size }
        fun threshold(parity: Int): Int {
            val denom = pagesByParity[parity] ?: pageCount
            if (denom <= 0) return 3
            return maxOf(minOf(3, denom), (0.30f * denom).roundToInt())
        }

        val bandCounts = mutableMapOf<Triple<String, Int, String>, MutableSet<Int>>()
        val linePages = mutableMapOf<String, MutableSet<Int>>()
        val pageChars = mutableMapOf<Int, Int>()
        val pageMaxFont = mutableMapOf<Int, Float>()
        for (b in blocks) {
            val fp = fingerprint(b.text)
            if (fp.isNotEmpty()) {
                linePages.getOrPut(fp) { mutableSetOf() }.add(b.page)
                bandOf(b)?.let { band -> bandCounts.getOrPut(Triple(band, b.page % 2, fp)) { mutableSetOf() }.add(b.page) }
            }
            if (b.text.isNotBlank()) {
                pageChars[b.page] = (pageChars[b.page] ?: 0) + b.text.length
                pageMaxFont[b.page] = maxOf(pageMaxFont[b.page] ?: 0f, b.fontSize)
            }
        }
        val titlePages = pages.filter { p ->
            p <= 2 && (pageChars[p] ?: 0) < 400 && (pageMaxFont[p] ?: 0f) >= 1.5f * med
        }.toSet()

        fun isHeadingSized(b: TextBlock): Boolean {
            val name = b.fontName.lowercase()
            return b.headingHint || b.fontSize >= 1.2f * med ||
                (("bold" in name || "black" in name || "heavy" in name) && b.text.length < 120)
        }

        val skipped = mutableListOf<SkipRecord>()
        val flagged = mutableListOf<SkipRecord>()
        val kept = mutableListOf<TextBlock>()
        var inToc = false; var tocPage = -1
        var inBib = false; var inDed = false

        fun isTocLine(text: String): Boolean =
            DOT_LEADER_RE.containsMatchIn(text) ||
                (text.length < 110 && Regex("\\d+\\s*$").containsMatchIn(text))

        for (b in blocks) {
            val text = cleanTextInline(b.text)
            val fp = fingerprint(b.text)
            fun skip(reason: String, score: Float) {
                skipped += SkipRecord(b.page, reason, b.text.trim(), score, fp)
            }
            if (text.isEmpty()) { skip("page_number", 1f); continue }
            if (fp in config.restoredFingerprints) { kept += b; continue }
            if (abs(b.rotation) > 15f) { skip("watermark", 0.92f); continue }
            val repeatedAnywhere = (linePages[fp]?.size ?: 0) >= maxOf(3, (0.3f * maxOf(1, pageCount)).roundToInt())
            val r = (b.color shr 16) and 0xFF; val g = (b.color shr 8) and 0xFF; val bl = b.color and 0xFF
            if (b.color != 0 && r > 200 && g > 200 && bl > 200 && repeatedAnywhere) { skip("watermark", 0.85f); continue }

            val heading = isHeadingSized(b)
            if (config.skipBibliography && BIB_HEADING_RE.matches(text)) { inBib = true; skip("bibliography", 0.95f); continue }
            if (inBib) {
                if (heading && !BIB_HEADING_RE.matches(text)) inBib = false else { skip("bibliography", 0.9f); continue }
            }
            if (config.skipTableOfContents && TOC_HEADING_RE.matches(text)) { inToc = true; tocPage = b.page; skip("toc", 0.95f); continue }
            if (inToc) {
                if (DOT_LEADER_RE.containsMatchIn(text) || isTocLine(text)) { skip("toc", 0.9f); continue }
                if (heading && b.page > tocPage) inToc = false
                else if (b.page > tocPage + 8) inToc = false
                else if (text.length < 110) { skip("toc", 0.75f); continue }
                else inToc = false
            }
            if (config.skipDedications && DEDICATION_RE.matches(text)) { inDed = true; skip("front_matter", 0.9f); continue }
            if (inDed) {
                if (heading) inDed = false else { skip("front_matter", 0.85f); continue }
            }
            if (config.skipTitlePage && b.page in titlePages && pageCount > 3) { skip("front_matter", 0.9f); continue }
            if (COPYRIGHT_LINE_RE.containsMatchIn(text) && text.length < 220) { skip("metadata", 0.92f); continue }

            val band = bandOf(b)
            if (band != null && PAGE_NUMBER_RE.matches(text) && (!heading || text.any { it.isDigit() })) {
                skip("page_number", 0.98f); continue
            }
            if (PAGE_NUMBER_RE.matches(text) && text.length <= 90 && (band != null || b.page > 1) && !heading) {
                skip("page_number", 0.9f); continue
            }
            if (band != null && fp.isNotEmpty() && !heading) {
                val count = bandCounts[Triple(band, b.page % 2, fp)]?.size ?: 0
                if (count >= threshold(b.page % 2)) { skip(band, 0.95f); continue }
            }
            if (text.length <= 200 && (PARASITE_PATTERNS + extraRegexes).any { it.containsMatchIn(text) }) { skip("parasite", 0.93f); continue }
            if (Regex("^(https?://|www\\.)\\S+$").matches(text) || Regex("^\\S+@\\S+\\.\\S+$").matches(text)) {
                skip("parasite", 0.95f); continue
            }
            if (text.length >= 12) {
                val nonalnum = text.count { !it.isLetterOrDigit() && !it.isWhitespace() }.toFloat() / text.length
                val alpha = text.count { it.isLetter() }.toFloat() / text.length
                if (nonalnum > 0.40f && alpha < 0.40f) { skip("ocr_noise", 0.82f); continue }
            }
            if (fp.isNotEmpty() && repeatedAnywhere && !heading) {
                val rec = SkipRecord(b.page, "learned_boilerplate", b.text.trim(), 0.8f, fp, flaggedOnly = true)
                if (config.learnedMidpageSkip) { skipped += rec.copy(flaggedOnly = false); continue }
                flagged += rec // keep + flag (conservative), fall through
            }
            if (config.skipFootnotes && b.fontSize < 0.85f * med && b.bottomFraction > 0.78f &&
                FOOTNOTE_MARKER_RE.containsMatchIn(text)
            ) { skip("footnote", 0.88f); continue }
            if (CAPTION_RE.containsMatchIn(text)) {
                if (config.announceFigures) { /* keep, announced as-is */ }
                else if (config.skipCaptions) { skip("caption", 0.85f); continue }
            }
            if (config.skipSidebars && !heading) {
                val narrow = b.width < 0.45f * b.pageWidth
                val marginal = b.x0 > 0.55f * b.pageWidth || b.x0 < 0.08f * b.pageWidth
                val offsize = b.fontSize < 0.85f * med || b.fontSize > 1.15f * med
                if (narrow && marginal && offsize && text.length < 300) { skip("sidebar", 0.7f); continue }
            }
            if (heading) b.headingHint = true
            kept += b
        }

        // Paragraph assembly
        val paragraphs = mutableListOf<Paragraph>()
        val cur = mutableListOf<TextBlock>()
        var pendingPrefix = ""
        fun join(a: String, bText: String): String {
            if (a.isEmpty()) return bText
            if (Regex("[A-Za-z]-$").containsMatchIn(a) && bText.firstOrNull()?.isLowerCase() == true) return a.dropLast(1) + bText
            if ((a.endsWith("\u2014") || a.endsWith("\u2013")) && bText.firstOrNull()?.isLowerCase() == true) return a + bText
            return "$a $bText"
        }
        fun flush(kind: String) {
            if (cur.isEmpty()) return
            var text = ""
            for (blk in cur) text = join(text, cleanTextInline(blk.text))
            text = cleanTextInline(text)
            if (text.isNotEmpty()) paragraphs += Paragraph(text, cur.first().page, cur.last().page, kind)
            cur.clear()
        }
        for (b in kept) {
            val cleanTxt = cleanTextInline(b.text)
            val heading = b.headingHint || isHeadingSized(b)
            if (cleanTxt.length <= 2 && b.fontSize >= 2f * med && cleanTxt.all { it.isLetter() }) {
                if (pendingPrefix.isNotEmpty()) {
                    flush("body")
                    paragraphs += Paragraph(pendingPrefix, b.page, b.page, "heading")
                }
                pendingPrefix = cleanTxt
                continue
            }
            var effective = b
            if (pendingPrefix.isNotEmpty() && !heading) {
                effective = b.copy(text = "$pendingPrefix ${b.text}")
                pendingPrefix = ""
            }
            if (heading) {
                flush("body")
                cur += b
                flush("heading")
                continue
            }
            if (cur.isNotEmpty()) {
                val prev = cur.last()
                val gap = b.y0 - prev.y1
                val breakPara = when {
                    b.column != prev.column -> true
                    b.page == prev.page && gap > maxOf(12f, 1.9f * maxOf(1f, prev.height)) -> true
                    b.page == prev.page && b.x0 > prev.x0 + 10 && TERMINAL_RE.containsMatchIn(prev.text) -> true
                    b.page != prev.page && TERMINAL_RE.containsMatchIn(prev.text) -> true
                    else -> false
                }
                if (breakPara) flush("body")
            }
            cur += effective
        }
        flush("body")
        return CleanResult(paragraphs, skipped, flagged, med)
    }
}
