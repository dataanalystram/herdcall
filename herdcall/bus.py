"""Tiny in-process pub/sub that feeds the dashboard's live view (SSE)."""

from __future__ import annotations

import asyncio
import json
from collections import deque
from typing import Any


class Bus:
    def __init__(self, history: int = 200, max_subscribers: int = 50):
        self._subs: set[asyncio.Queue] = set()
        self.history: deque[dict[str, Any]] = deque(maxlen=history)
        self.max_subscribers = max_subscribers

    def publish(self, event_type: str, /, **data: Any) -> None:
        msg = {**data, "type": event_type}
        self.history.append(msg)
        for q in list(self._subs):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:  # slow client: drop it rather than block a call
                self._subs.discard(q)

    def subscribe(self) -> asyncio.Queue:
        if len(self._subs) >= self.max_subscribers:
            raise RuntimeError("too many live viewers")
        q: asyncio.Queue = asyncio.Queue(maxsize=500)
        self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subs.discard(q)

    @staticmethod
    def sse(msg: dict[str, Any]) -> str:
        return f"data: {json.dumps(msg, default=str)}\n\n"
