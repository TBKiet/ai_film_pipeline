"""Quản lý kết nối WebSocket thời gian thực cho từng Episode (/ws/episodes/{episode_id})."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket


class EpisodeWebSocketHub:
    """Phát sự kiện trạng thái khối, tiến độ dây dẫn & chi phí kèm sequence number và replay."""

    def __init__(self, *, max_history_per_episode: int = 500) -> None:
        self._subscribers: dict[str, set[WebSocket]] = defaultdict(set)
        self.history: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self._seq_counter: dict[str, int] = defaultdict(int)
        self._max_history = max(50, int(max_history_per_episode))

    async def connect(self, episode_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self._subscribers[episode_id].add(websocket)

    def disconnect(self, episode_id: str, websocket: WebSocket) -> None:
        subs = self._subscribers.get(episode_id)
        if subs and websocket in subs:
            subs.remove(websocket)

    def latest_seq(self, episode_id: str) -> int:
        return int(self._seq_counter.get(episode_id, 0))

    def get_events_since(self, episode_id: str, last_seq: int) -> list[dict[str, Any]]:
        cutoff = max(0, int(last_seq))
        return [
            evt
            for evt in self.history.get(episode_id, [])
            if int(evt.get("seq", 0)) > cutoff
        ]

    async def broadcast(self, episode_id: str, payload: dict[str, Any]) -> None:
        self._seq_counter[episode_id] += 1
        seq = self._seq_counter[episode_id]
        envelope: dict[str, Any] = {
            **payload,
            "seq": seq,
            "ts": datetime.now(timezone.utc).isoformat(),
        }
        self.history[episode_id].append(envelope)
        if len(self.history[episode_id]) > self._max_history:
            self.history[episode_id] = self.history[episode_id][-self._max_history :]

        stale_sockets: list[WebSocket] = []
        for ws in list(self._subscribers.get(episode_id, set())):
            try:
                await ws.send_json(envelope)
            except Exception:
                stale_sockets.append(ws)
        for ws in stale_sockets:
            self.disconnect(episode_id, ws)
