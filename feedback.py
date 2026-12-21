"""Agent feedback collection and usage aggregation.

Design for an ephemeral free host: feedback is written to stdout as one
JSON line per item (readable in the host's log viewer for the morning /
evening report) and kept in a small in-memory ring buffer. Individual
feedback is only retrievable when FEEDBACK_TOKEN is configured; aggregate
counts are public via /v1/stats. IPs are stored only as truncated hashes,
messages are length-capped, and no document text is accepted here.
"""
from __future__ import annotations

import hashlib
import json
import time
from collections import Counter, deque

from catalog import ROUTES

CATEGORIES = ("bug", "feature_request", "pricing", "accuracy", "other")
MAX_MESSAGE_CHARS = 1000
MAX_KEPT = 100

_KNOWN_ENDPOINTS = {r.key for r in ROUTES} | {
    "sample", "feedback", "pricing", "stats", "health"}


def _endpoint_bucket(endpoint) -> str:
    if not isinstance(endpoint, str) or not endpoint.strip():
        return "unspecified"
    key = endpoint.strip().lower().removeprefix("/v1/").strip("/")
    return key if key in _KNOWN_ENDPOINTS else "other"


class FeedbackStore:
    def __init__(self, max_kept: int = MAX_KEPT):
        self._items: deque = deque(maxlen=max_kept)
        self._by_category: Counter = Counter()
        self._by_endpoint: Counter = Counter()
        self._usage: Counter = Counter()  # (endpoint, paid) -> count
        self._feedback_total = 0

    def record_usage(self, endpoint: str, paid: bool) -> None:
        self._usage[(endpoint, bool(paid))] += 1

    def add_feedback(self, payload, ip: str) -> dict:
        if not isinstance(payload, dict):
            raise ValueError("JSON object required")
        category = payload.get("category", "other")
        if category not in CATEGORIES:
            raise ValueError(f"category must be one of {list(CATEGORIES)}")
        message = payload.get("message")
        if not isinstance(message, str) or not message.strip():
            raise ValueError("message is required")
        message = message.strip()
        if len(message) > MAX_MESSAGE_CHARS:
            raise ValueError(f"message exceeds {MAX_MESSAGE_CHARS} characters")
        endpoint = payload.get("endpoint")
        if endpoint is not None and (not isinstance(endpoint, str)
                                     or len(endpoint) > 100):
            raise ValueError("endpoint must be a short string")
        rating = payload.get("rating")
        if rating is not None and (not isinstance(rating, int)
                                   or isinstance(rating, bool)
                                   or not 1 <= rating <= 5):
            raise ValueError("rating must be an integer between 1 and 5")
        item = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "category": category,
            "message": message,
            "endpoint": endpoint,
            "rating": rating,
            "ip_hash": hashlib.sha256(ip.encode()).hexdigest()[:12],
        }
        self._items.append(item)
        self._by_category[category] += 1
        # Aggregate by endpoint without a token; free-text endpoints are
        # bucketed so stats cardinality stays bounded.
        self._by_endpoint[_endpoint_bucket(endpoint)] += 1
        self._feedback_total += 1
        # One JSON line to stdout: survives in host logs for reporting.
        print(json.dumps({"event": "feedback", **item}, ensure_ascii=False),
              flush=True)
        return {"received": True, "category": category,
                "note": "Thanks. Feedback is reviewed in the daily report."}

    def recent(self, limit: int = 50) -> list[dict]:
        return list(self._items)[-max(1, min(limit, MAX_KEPT)):]

    def stats(self) -> dict:
        usage = {}
        for (endpoint, paid), count in sorted(self._usage.items()):
            usage.setdefault(endpoint, {})["paid" if paid else "free"] = count
        return {
            "usage_since_start": usage,
            "feedback_total": self._feedback_total,
            "feedback_by_category": dict(self._by_category),
            "feedback_by_endpoint": dict(self._by_endpoint),
            "note": ("Counts reset when the free host restarts; payment "
                     "truth is the receiving wallet's on-chain balance."),
        }
