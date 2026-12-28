"""Quản lý kết nối WebSocket thời gian thực cho từng Episode (/ws/episodes/{episode_id})."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from fastapi import WebSocket


class EpisodeWebSocketHub:
    """Phát sự kiện trạng thái khối, tiến độ dây dẫn & chi phí GPU/LLM tới trình duyệt."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[WebSocket]] = defaultdict(set)
        self.history: dict[str, list[dict[str, Any]]] = defaultdict(list)

    async def connect(self, episode_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self._subscribers[episode_id].add(websocket)

    def disconnect(self, episode_id: str, websocket: WebSocket) -> None:
        subs = self._subscribers.get(episode_id)
        if subs and websocket in subs:
            subs.remove(websocket)

    async def broadcast(self, episode_id: str, payload: dict[str, Any]) -> None:
        self.history[episode_id].append(payload)
        if len(self.history[episode_id]) > 200:
            self.history[episode_id] = self.history[episode_id][-200:]

        stale_sockets: list[WebSocket] = []
        for ws in list(self._subscribers.get(episode_id, set())):
            try:
                await ws.send_json(payload)
            except Exception:
                stale_sockets.append(ws)
        for ws in stale_sockets:
            self.disconnect(episode_id, ws)
