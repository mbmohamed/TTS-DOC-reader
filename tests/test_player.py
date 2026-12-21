import time

import numpy as np
import pytest

from tts_doc_reader.blocks import Chunk
from tts_doc_reader.player import (SlowEngineError, StreamingPlayer,
                                   normalize_loudness, resample_linear)
from tts_doc_reader.tts import FakeEngine
from tts_doc_reader.tts.base import TtsEngine


def chunks(n):
    return [Chunk(text="Some reasonably long sentence number %d here." % i, index=i) for i in range(n)]


def test_resample_and_loudness():
    x = np.zeros(24000, dtype=np.float32)
    y = resample_linear(x, 24000, 44100)
    assert len(y) == 44100
    loud = np.full(1000, 0.001, dtype=np.float32)
    out = normalize_loudness(loud)
    assert float(np.max(np.abs(out))) <= 0.89
    assert float(np.sqrt(np.mean(out.astype(np.float64) ** 2))) > 0.01


def test_player_prefetch_and_stats():
    engine = FakeEngine()
    engine.load({})
    played_rates = []
    starts = []
    player = StreamingPlayer(engine, backend=lambda pcm, sr: played_rates.append(sr),
                             on_chunk_start=lambda c: starts.append(c.index))
    stats = player.play(chunks(4))
    assert stats.chunks_played == 4 and starts == [0, 1, 2, 3]
    assert set(played_rates) == {44100}
    assert engine.calls and len(engine.calls) == 4


def test_seek_drops_current_and_resumes():
    engine = FakeEngine()
    engine.load({})

    def on_start(c):
        if c.index == 1:
            player.seek(3)

    player = StreamingPlayer(engine, on_chunk_start=on_start)
    stats = player.play(chunks(6))
    assert player._seek_index == 3
    stats2 = player.play(chunks(6))
    assert stats2.chunks_played == 3


class SlowEngine(TtsEngine):
    id = "slowfake"
    sample_rate = 24000
    voices = ["x"]

    def load(self, opts=None):
        pass

    def synthesize_iter(self, text, *, voice=None, speed=1.0, token=None):
        time.sleep(0.25)
        yield np.zeros(2400, dtype=np.float32)  # 0.1 s of audio -> RTF ~2.5


def test_slow_engine_raises_for_fallback():
    engine = SlowEngine()
    player = StreamingPlayer(engine)
    with pytest.raises(SlowEngineError):
        player.play(chunks(2))
