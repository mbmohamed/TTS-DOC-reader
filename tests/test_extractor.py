import zipfile
from pathlib import Path

from tts_doc_reader.extractors import make_extractor
from tts_doc_reader.extractors.base import is_garbage_text


def test_txt_and_html(tmp_path):
    txt = tmp_path / "a.txt"
    txt.write_text("First paragraph line one.\nstill same para.\n\nSecond para here.\fNew page para.", encoding="utf-8")
    info, blocks = make_extractor(str(txt)).extract(str(txt))
    blocks = list(blocks)
    assert info.page_count == 2
    assert any("First paragraph" in b.text for b in blocks)

    html = tmp_path / "a.html"
    html.write_text("<html><head><title>T</title></head><body><h1>Heading</h1><p>Body text para.</p></body></html>")
    info, blocks = make_extractor(str(html)).extract(str(html))
    blocks = list(blocks)
    assert info.title == "T"
    assert any(b.kind == "heading" for b in blocks)


def test_docx(tmp_path):
    import docx
    d = docx.Document()
    d.add_heading("My Heading", level=1)
    d.add_paragraph("A docx body paragraph.")
    p = tmp_path / "a.docx"
    d.save(str(p))
    info, blocks = make_extractor(str(p)).extract(str(p))
    blocks = list(blocks)
    assert any("My Heading" in b.text for b in blocks)
    assert any("docx body" in b.text for b in blocks)


def test_epub(tmp_path):
    epub = tmp_path / "a.epub"
    container = ('<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendds:comp:container">'
                 '<rootfiles><rootfile full-path="OEBPS/content.opf"/></rootfiles></container>')
    opf = ('<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf">'
           '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
           '<dc:title>EPUB Title</dc:title><dc:creator>EPUB Author</dc:creator></metadata>'
           '<manifest><item id="c1" href="c1.xhtml"/></manifest>'
           '<spine><itemref idref="c1"/></spine></package>')
    xhtml = "<html><body><h1>Chapter</h1><p>Epub body sentence.</p></body></html>"
    with zipfile.ZipFile(epub, "w") as z:
        z.writestr("META-INF/container.xml", container)
        z.writestr("OEBPS/content.opf", opf)
        z.writestr("OEBPS/c1.xhtml", xhtml)
    info, blocks = make_extractor(str(epub)).extract(str(epub))
    blocks = list(blocks)
    assert info.title == "EPUB Title"
    assert any("Epub body" in b.text for b in blocks)


def test_garbage_detection():
    assert is_garbage_text("!!!!@@@@####$$$$^^^^")
    assert is_garbage_text("")
    assert not is_garbage_text("This is a perfectly normal English sentence with words.")
