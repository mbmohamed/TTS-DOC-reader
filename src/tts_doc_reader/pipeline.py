"""Document pipeline: Extractor -> Cleaner -> Normalizer -> Segmenter.

Lazy page-ahead: pass 1 computes cleaner statistics by streaming the whole
document once (cheap fingerprints only); pass 2 streams paragraphs again
and segments them, so playback can start from page 1 while later pages are
still being processed. Nothing loads a whole 500-page document's blocks
into memory in stream mode (the web preview uses collect()).
"""
from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field

from .blocks import Block, Chunk, CleanResult, DocInfo, Paragraph
from .cleaner import Cleaner, CleanerConfig
from .extractors import make_extractor
from .normalizer import normalize_text
from .segmenter import segment_paragraphs


@dataclass
class ProcessedDoc:
    info: DocInfo
    chunks: list[Chunk]
    paragraphs: list[Paragraph]
    skipped: list = field(default_factory=list)
    flagged: list = field(default_factory=list)
    intro_text: str = ""  # spoken only if user enabled read-title-and-author


class DocumentPipeline:
    def __init__(self, source, *, filename: str = ""):
        self.source = source
        self.filename = filename
        self.extractor = make_extractor(source, filename)
        self._info: DocInfo | None = None

    def _open(self) -> tuple[DocInfo, Iterator[Block]]:
        return self.extractor.extract(self.source, filename=self.filename)

    @property
    def info(self) -> DocInfo:
        if self._info is None:
            self._info, _ = self._open()
            # materialising the iterator above is avoided: _open returns a
            # generator; we only needed metadata, discard it.
        return self._info

    def collect(self, config: CleanerConfig | None = None,
                *, read_title_and_author: bool = False,
                abbreviations: dict | None = None) -> ProcessedDoc:
        info, _ = self._open()
        self._info = info
        cleaner = Cleaner(config, info)
        result: CleanResult = cleaner.clean_document(lambda: self._open()[1])
        return self._processed(result, read_title_and_author, abbreviations)

    def _processed(self, result: CleanResult, read_title_and_author: bool,
                   abbreviations: dict | None) -> ProcessedDoc:
        norm_paras = [Paragraph(text=normalize_text(p.text, abbreviations),
                                block_ids=p.block_ids, page_start=p.page_start,
                                page_end=p.page_end, kind=p.kind, column=p.column)
                      for p in result.paragraphs]
        chunks = segment_paragraphs(norm_paras)
        intro = ""
        if read_title_and_author and (result.doc_info.title or result.doc_info.author):
            intro = ". ".join(x for x in [result.doc_info.title, result.doc_info.author] if x) + "."
        return ProcessedDoc(info=result.doc_info, chunks=chunks, paragraphs=norm_paras,
                            skipped=result.skipped, flagged=result.flagged, intro_text=intro)

    def stream_chunks(self, config: CleanerConfig | None = None,
                      *, read_title_and_author: bool = False,
                      abbreviations: dict | None = None) -> Iterator[Chunk]:
        """Generator: stats pass, then paragraph-at-a-time segmentation."""
        info, _ = self._open()
        self._info = info
        cleaner = Cleaner(config, info)
        cleaner.analyze(self._open()[1])
        if read_title_and_author and (info.title or info.author):
            intro = normalize_text(". ".join(
                x for x in [info.title, info.author] if x) + ".")
            yield Chunk(text=intro, boundary="heading", index=0)
        index = 1 if (read_title_and_author and (info.title or info.author)) else 0
        for para in cleaner.iter_paragraphs(self._open()[1]):
            npara = Paragraph(text=normalize_text(para.text, abbreviations),
                              block_ids=para.block_ids, page_start=para.page_start,
                              page_end=para.page_end, kind=para.kind, column=para.column)
            for chunk in segment_paragraphs([npara]):
                chunk.index = index
                index += 1
                yield chunk
        self.last_skipped = cleaner.skipped
        self.last_flagged = cleaner.flagged
