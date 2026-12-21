"""TTS engine layer. One InferenceSession per engine for the app lifetime;
inference runs in a worker thread (StreamingPlayer producer), never on the
UI thread. Audio only ever exists as in-memory float32 arrays."""
from .base import CancelToken, EngineUnavailable, TtsEngine, default_threads
from .junco import JuncoEngine
from .pocket import PocketEngine
from .kokoro import KokoroEngine
from .system import FakeEngine, SystemEngine

BUILDERS = {
    "junco": JuncoEngine,
    "pocket": PocketEngine,
    "kokoro": KokoroEngine,
    "system": SystemEngine,
    "fake": FakeEngine,
}
__all__ = ["CancelToken", "EngineUnavailable", "TtsEngine", "default_threads",
           "JuncoEngine", "PocketEngine", "KokoroEngine", "SystemEngine", "FakeEngine", "BUILDERS"]


def get_engine(engine_id: str) -> TtsEngine:
    cls = BUILDERS.get(engine_id)
    if cls is None:
        raise EngineUnavailable(f"unknown engine: {engine_id} (available: {sorted(BUILDERS)})")
    return cls()


def resolve_engine(preferred: str, opts: dict | None = None) -> tuple[TtsEngine, list[str]]:
    """Try preferred engine, then Junco (lite), then system. Returns (engine, events)."""
    events: list[str] = []
    chain = [preferred] + [e for e in ("junco", "system") if e != preferred]
    for engine_id in chain:
        try:
            engine = get_engine(engine_id)
            engine.load(opts or {})
            if engine_id != preferred:
                events.append(f"engine fallback: {preferred} unavailable, using {engine_id}")
            return engine, events
        except Exception as exc:
            events.append(f"engine {engine_id} failed to load: {exc}")
            continue
    raise EngineUnavailable("no TTS engine could be loaded: " + "; ".join(events))
