"""WebSocket transport adapter: wraps a FastAPI WebSocket in the
PlaybackSink port used by the application playback service."""
from __future__ import annotations


class WebSocketSink:
    def __init__(self, websocket):
        self._ws = websocket

    async def send_json(self, data: dict) -> None:
        await self._ws.send_json(data)

    async def send_bytes(self, data: bytes) -> None:
        await self._ws.send_bytes(data)
