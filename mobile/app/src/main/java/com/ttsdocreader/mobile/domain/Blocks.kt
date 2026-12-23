package com.ttsdocreader.mobile.domain

/** Layout-carrying text block (mirrors the backend Block model). */
data class TextBlock(
    val text: String,
    val page: Int, // 1-based
    val x0: Float, val y0: Float, val x1: Float, val y1: Float,
    val pageWidth: Float = 612f, val pageHeight: Float = 792f,
    val fontSize: Float = 11f,
    val fontName: String = "",
    val rotation: Float = 0f,
    val color: Int = 0,
    val column: Int = 0,
    var order: Int = 0,
    var headingHint: Boolean = false,
) {
    val width: Float get() = (x1 - x0).coerceAtLeast(0f)
    val height: Float get() = (y1 - y0).coerceAtLeast(0f)
    val topFraction: Float get() = if (pageHeight > 0) y0 / pageHeight else 0f
    val bottomFraction: Float get() = if (pageHeight > 0) y1 / pageHeight else 1f
    val centerX: Float get() = (x0 + x1) / 2f
}

data class Paragraph(
    val text: String,
    val pageStart: Int,
    val pageEnd: Int,
    val kind: String = "body", // body | heading
)

enum class Boundary { SENTENCE, PARAGRAPH, HEADING }

data class Chunk(
    val text: String,
    val pageStart: Int,
    val pageEnd: Int,
    val boundary: Boundary,
    var index: Int = 0,
)

data class SkipRecord(
    val page: Int,
    val reason: String,
    val text: String,
    val score: Float = 1f,
    val fingerprint: String = "",
    val flaggedOnly: Boolean = false,
)

data class CleanResult(
    val paragraphs: List<Paragraph>,
    val skipped: List<SkipRecord>,
    val flagged: List<SkipRecord>,
    val medianFontSize: Float,
)

data class DocInfo(val title: String = "", val author: String = "", val pageCount: Int = 0)
