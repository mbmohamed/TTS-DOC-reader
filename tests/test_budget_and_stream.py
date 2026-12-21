import time

import pytest

from tts_doc_reader.blocks import Chunk
from tts_doc_reader.pipeline import DocumentPipeline
from tts_doc_reader.player import StreamingPlayer
from tts_doc_reader.tts.base import default_threads


def test_threads_capped():
    assert 1 <= default_threads() <= 4


def test_stream_matches_collect(alternating_pdf):
    pipe = DocumentPipeline(str(alternating_pdf))
    collected = [c.text for c in pipe.collect().chunks]
    streamed = [c.text for c in pipe.stream_chunks()]
    assert streamed == collected


def test_junco_budget():
    pytest.importorskip("flockspeech")
    from tts_doc_reader.tts import JuncoEngine
    engine = JuncoEngine()
    t0 = time.perf_counter()
    engine.load({})
    load_s = time.perf_counter() - t0
    assert load_s < 10
    chunks = [Chunk(text="The quick brown fox jumps over the lazy dog again and again.", index=i)
              for i in range(5)]
    stats = StreamingPlayer(engine).play(chunks)
    assert stats.chunks_played == 5
    # Budget: RTF < 0.5 on a mid-range CPU; assert with headroom for CI noise.
    assert stats.rtf < 1.0, f"RTF {stats.rtf:.2f} exceeds budget"
    engine.dispose()
