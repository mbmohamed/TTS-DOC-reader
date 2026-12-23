package com.ttsdocreader.mobile.domain

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NormalizerTest {
    @Test fun cases() {
        val cases = mapOf(
            "p. 14" to "page fourteen",
            "pp. 14-15" to "pages fourteen to fifteen",
            "3.5%" to "three point five percent",
            "\$1,234.56" to "one thousand two hundred thirty-four dollars and fifty-six cents",
            "March 5, 2024" to "March fifth, twenty twenty-four",
            "2024-03-05" to "March fifth, twenty twenty-four",
            "Chapter XII" to "Chapter twelve",
            "XIX century" to "nineteenth century",
            "World War II" to "World War two",
            "et al." to "and others",
            "Dr. Smith" to "Doctor Smith",
            "e.g. this" to "for example this",
            "Fig. 3" to "Figure three",
            "3/4 mile" to "three quarters mile",
            "1st place" to "first place",
            "2024" to "twenty twenty-four",
            "5 km" to "five kilometers",
            "72°F" to "seventy-two degrees Fahrenheit",
            "the USA and NASA" to "the U S A and NASA",
            "No. 5" to "number five",
            "XII" to "twelve",
            "I think so" to "I think so",
        )
        for ((src, expected) in cases) assertEquals(src, expected, Normalizer.normalize(src))
    }
}

class SegmenterTest {
    @Test fun noSplitOnAbbrevInitialsDecimals() {
        val s = Segmenter.splitSentences("Dr. Smith met J. R. R. Tolkien. It cost 3.5 dollars. Fig. 3 shows e.g. cats.")
        assertEquals(
            listOf("Dr. Smith met J. R. R. Tolkien.", "It cost 3.5 dollars.", "Fig. 3 shows e.g. cats."),
            s,
        )
    }

    @Test fun chunkBounds() {
        val text = List(12) { "This is a reasonably long sentence that keeps going and going here." }.joinToString(" ")
        val chunks = Segmenter.segmentParagraph(Paragraph(text, 3, 3))
        assertTrue(chunks.isNotEmpty())
        assertTrue(chunks.all { it.text.length <= 250 })
        assertEquals(Boundary.PARAGRAPH, chunks.first().boundary)
    }
}

class CleanerTest {
    private fun block(text: String, page: Int, y: Float, size: Float = 11f, font: String = "Serif", x: Float = 72f, w: Float = 468f, rot: Float = 0f): TextBlock =
        TextBlock(text, page, x, y, x + w, y + size * 1.2f, fontSize = size, fontName = font, rotation = rot, order = 0)

    @Test fun alternatingHeadersRemovedHeadingKept() {
        val blocks = mutableListOf<TextBlock>()
        var order = 0
        for (page in 1..6) {
            val header = if (page % 2 == 1) "Left Book Title" else "Right Chapter Title"
            blocks += block(header, page, 30f, size = 9f).also { it.order = order++ }
            if (page == 3) blocks += block("Real Chapter Heading", page, 110f, size = 20f, font = "Serif-Bold").also { it.order = order++ }
            blocks += block("The quick brown fox jumps over the lazy dog repeatedly.", page, 140f).also { it.order = order++ }
            blocks += block("Pack my box with five dozen liquor jugs for the show.", page, 158f).also { it.order = order++ }
            blocks += block(page.toString(), page, 760f, size = 9f).also { it.order = order++ }
        }
        val res = Cleaner.clean(blocks)
        val body = res.paragraphs.joinToString(" ") { it.text }
        assertFalse(body.contains("Left Book Title"))
        assertFalse(body.contains("Right Chapter Title"))
        assertTrue(body.contains("quick brown fox"))
        assertTrue(body.contains("Real Chapter Heading"))
        assertTrue(res.skipped.any { it.reason == "header" })
    }

    @Test fun watermarkAndDownloadedFooterRemoved() {
        val blocks = mutableListOf<TextBlock>()
        var order = 0
        for (page in 1..6) {
            blocks += block("A genuine body sentence lives here now.", page, 140f).also { it.order = order++ }
            blocks += block("DRAFT-WATERMARK", page, 400f, size = 36f, font = "Serif-Bold", rot = 45f).also { it.order = order++ }
            blocks += block("Downloaded from spam.example on Jan 1", page, 750f, size = 8f).also { it.order = order++ }
        }
        val res = Cleaner.clean(blocks)
        val body = res.paragraphs.joinToString(" ") { it.text }
        assertFalse(body.contains("DRAFT-WATERMARK"))
        assertFalse(body.contains("Downloaded from"))
        assertTrue(res.skipped.any { it.reason == "watermark" })
    }

    @Test fun dehyphenationAndFootnoteMarker() {
        val blocks = listOf(
            block("The informa-", 1, 140f).also { it.order = 0 },
            block("tion is unsupported[2] here.", 1, 158f).also { it.order = 1 },
        )
        val res = Cleaner.clean(blocks)
        val body = res.paragraphs.joinToString(" ") { it.text }
        assertTrue(body.contains("The information is unsupported here."))
    }
}
