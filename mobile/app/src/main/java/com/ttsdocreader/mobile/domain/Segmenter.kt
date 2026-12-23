package com.ttsdocreader.mobile.domain

/** Port of the backend segmenter: sentence chunks of ~100–250 chars that do
 * not split on abbreviations (Fig., e.g., Dr.), initials, or decimals. */
object Segmenter {

    private val ABBREV = setOf(
        "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "etc", "e.g", "i.e",
        "fig", "figs", "no", "nos", "vol", "pp", "p", "ed", "al", "ca", "cf", "approx",
        "dept", "est", "inc", "ltd", "u.s", "u.k", "u.s.a", "jan", "feb", "mar", "apr",
        "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
    )
    private const val MIN_CHARS = 100
    private const val MAX_CHARS = 250
    private const val TARGET_CHARS = 150

    fun splitSentences(text: String): List<String> {
        val sentences = mutableListOf<String>()
        var start = 0
        var i = 0
        val n = text.length
        while (i < n) {
            val ch = text[i]
            if (ch == '.' || ch == '!' || ch == '?') {
                if (ch == '.' && i > 0 && i < n - 1 && text[i - 1].isDigit() && text[i + 1].isDigit()) {
                    i++; continue
                }
                if (ch == '.') {
                    val before = text.substring(maxOf(start, i - 12), i)
                    val tok = Regex("([A-Za-z.]+)$").find(before)?.groupValues?.get(1) ?: ""
                    val low = tok.lowercase().trimEnd('.')
                    if (low in ABBREV || Regex("[A-Z]").matches(tok)) { i++; continue }
                    var j = i
                    while (j < n && text[j] == '.') j++
                    if (j - i > 1) { // ellipsis
                        i = j
                        if (i >= n || text[i].isWhitespace()) {
                            val seg = text.substring(start, i).trim()
                            if (seg.isNotEmpty()) sentences += seg
                            start = i
                        }
                        continue
                    }
                }
                var j = i + 1
                if (j < n && text[j] in "\"')\u201d\u2019") j++
                if (j >= n) {
                    val seg = text.substring(start, j).trim()
                    if (seg.isNotEmpty()) sentences += seg
                    start = j
                    break
                }
                if (text[j].isWhitespace()) {
                    var k = j
                    while (k < n && text[k].isWhitespace()) k++
                    if (k >= n || text[k].isUpperCase() || text[k].isDigit() || text[k] in "\"'\u201c(") {
                        val seg = text.substring(start, j).trim()
                        if (seg.isNotEmpty()) sentences += seg
                        start = k
                        i = k
                        continue
                    }
                }
                i++
            } else {
                i++
            }
        }
        val tail = text.substring(start).trim()
        if (tail.isNotEmpty()) sentences += tail
        return sentences
    }

    private fun hardSplit(sentence: String): List<String> {
        if (sentence.length <= MAX_CHARS) return listOf(sentence)
        val parts = mutableListOf<String>()
        var cur = ""
        for (clause in sentence.split(Regex("(?<=[;,])\\s+"))) {
            if (cur.length + clause.length + 1 <= MAX_CHARS) {
                cur = if (cur.isEmpty()) clause else "$cur $clause"
            } else {
                if (cur.isNotEmpty()) parts += cur
                cur = clause
                while (cur.length > MAX_CHARS) {
                    var cut = cur.lastIndexOf(' ', MAX_CHARS)
                    if (cut <= 0) cut = MAX_CHARS
                    parts += cur.substring(0, cut).trim()
                    cur = cur.substring(cut).trim()
                }
            }
        }
        if (cur.isNotEmpty()) parts += cur
        return parts.filter { it.isNotEmpty() }
    }

    fun segmentParagraph(para: Paragraph, startIndex: Int = 0): List<Chunk> {
        if (para.kind == "heading") {
            val text = para.text.trim()
            return if (text.isEmpty()) emptyList() else listOf(
                Chunk(text, para.pageStart, para.pageEnd, Boundary.HEADING, startIndex))
        }
        val chunks = mutableListOf<Chunk>()
        var buf = ""
        for (sent in splitSentences(para.text)) {
            for (piece in hardSplit(sent)) {
                if (buf.isNotEmpty() && buf.length + 1 + piece.length > MAX_CHARS && buf.length >= MIN_CHARS) {
                    chunks += Chunk(buf, para.pageStart, para.pageEnd,
                        if (chunks.isEmpty()) Boundary.PARAGRAPH else Boundary.SENTENCE, startIndex + chunks.size)
                    buf = ""
                }
                buf = if (buf.isEmpty()) piece else "$buf $piece"
                if (buf.length >= TARGET_CHARS) {
                    chunks += Chunk(buf, para.pageStart, para.pageEnd,
                        if (chunks.isEmpty()) Boundary.PARAGRAPH else Boundary.SENTENCE, startIndex + chunks.size)
                    buf = ""
                }
            }
        }
        if (buf.isNotEmpty()) {
            chunks += Chunk(buf, para.pageStart, para.pageEnd,
                if (chunks.isEmpty()) Boundary.PARAGRAPH else Boundary.SENTENCE, startIndex + chunks.size)
        }
        return chunks
    }

    fun segmentAll(paragraphs: List<Paragraph>): List<Chunk> {
        val out = mutableListOf<Chunk>()
        for (p in paragraphs) out += segmentParagraph(p, out.size)
        out.forEachIndexed { i, c -> c.index = i }
        return out
    }
}
