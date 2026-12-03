"""tinyttl - a tiny, dependency-free TTL cache for Python 3.8+.

Pure standard library. Works on Linux, macOS, Windows and Android
(Termux / Pydroid 3). Thread-safe, optional LRU size limit, optional
JSON persistence with atomic writes.

    from tinyttl import TTLCache

    cache = TTLCache(default_ttl=60, max_size=1000)
    cache.set("user:1", {"name": "Bokang"})
    cache.set("token", "abc", ttl=5)          # per-entry TTL
    cache.get("user:1")                        # -> {'name': 'Bokang'}
    cache.get("missing", default=None)         # -> None

MIT License. Copyright (c) 2026 Bokang Lekgoe.
"""

import json
import os
import tempfile
import threading
import time
from collections import OrderedDict
from typing import Any, Dict, Iterable, List, Optional

__version__ = "0.2.0"
__all__ = ["TTLCache"]

_MISSING = object()


class TTLCache:
    """Key-value cache whose entries expire after a time-to-live (seconds)."""

    def __init__(
        self,
        default_ttl: Optional[float] = 300.0,
        max_size: Optional[int] = None,
        persist_path: Optional[str] = None,
    ) -> None:
        """
        default_ttl:  seconds before an entry expires; None = never expires.
        max_size:     max live entries; least recently used is evicted first.
        persist_path: JSON file to save to / load from (values must be
                      JSON-serialisable). On Android use an app-writable
                      folder, e.g. ~/storage/shared or Termux's $HOME.
        """
        if default_ttl is not None and default_ttl <= 0:
            raise ValueError("default_ttl must be positive or None")
        if max_size is not None and max_size < 1:
            raise ValueError("max_size must be >= 1 or None")
        self.default_ttl = default_ttl
        self.max_size = max_size
        self.persist_path = persist_path
        self._data: "OrderedDict[str, tuple]" = OrderedDict()  # key -> (value, expires_at)
        self._lock = threading.RLock()
        self._hits = 0
        self._misses = 0
        self._evictions = 0
        self._expired = 0
        if persist_path:
            self._load()

    # ---------- core API ----------
    def set(self, key: str, value: Any, ttl: Optional[float] = _MISSING) -> None:  # type: ignore[assignment]
        """Store value. ttl overrides default_ttl; ttl=None means no expiry."""
        if ttl is _MISSING:
            ttl = self.default_ttl
        if ttl is not None and ttl <= 0:
            raise ValueError("ttl must be positive or None")
        expires = None if ttl is None else time.time() + ttl
        with self._lock:
            self._data[key] = (value, expires)
            self._data.move_to_end(key)
            self._enforce_size()

    def get(self, key: str, default: Any = None) -> Any:
        """Return the value, or default if missing/expired."""
        with self._lock:
            item = self._data.get(key)
            if item is None:
                self._misses += 1
                return default
            value, expires = item
            if expires is not None and expires <= time.time():
                del self._data[key]
                self._expired += 1
                self._misses += 1
                return default
            self._data.move_to_end(key)
            self._hits += 1
            return value

    def get_many(self, keys: Iterable[str]) -> Dict[str, Any]:
        """Return {key: value} for keys that are present and live."""
        out: Dict[str, Any] = {}
        for k in keys:
            v = self.get(k, _MISSING)
            if v is not _MISSING:
                out[k] = v
        return out

    def delete(self, key: str) -> bool:
        """Remove a key. Returns True if it existed."""
        with self._lock:
            return self._data.pop(key, None) is not None

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def keys(self) -> List[str]:
        """Live keys, oldest-used first."""
        self.purge_expired()
        with self._lock:
            return list(self._data.keys())

    def purge_expired(self) -> int:
        """Delete all expired entries. Returns how many were removed."""
        now = time.time()
        with self._lock:
            dead = [k for k, (_, e) in self._data.items() if e is not None and e <= now]
            for k in dead:
                del self._data[k]
            self._expired += len(dead)
            return len(dead)

    def stats(self) -> Dict[str, Any]:
        with self._lock:
            total = self._hits + self._misses
            return {
                "size": len(self._data),
                "hits": self._hits,
                "misses": self._misses,
                "hit_rate": (self._hits / total) if total else 0.0,
                "evictions": self._evictions,
                "expired": self._expired,
            }

    # ---------- persistence ----------
    def save(self) -> None:
        """Atomically write live entries to persist_path as JSON."""
        if not self.persist_path:
            raise ValueError("persist_path was not set")
        self.purge_expired()
        with self._lock:
            payload = {
                "version": 2,
                "items": {k: [v, e] for k, (v, e) in self._data.items()},
            }
        directory = os.path.dirname(os.path.abspath(self.persist_path))
        os.makedirs(directory, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f)
            os.replace(tmp, self.persist_path)
        except BaseException:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise

    def _load(self) -> None:
        path = self.persist_path
        if not path or not os.path.exists(path):
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                payload = json.load(f)
            items = payload.get("items", payload) if isinstance(payload, dict) else {}
            now = time.time()
            for k, pair in items.items():
                if isinstance(pair, list) and len(pair) == 2:
                    value, expires = pair
                    if expires is None or expires > now:
                        self._data[k] = (value, expires)
            self._enforce_size()
        except (OSError, ValueError):
            self._data.clear()  # corrupt file: start empty

    # ---------- dunder ----------
    def __contains__(self, key: object) -> bool:
        with self._lock:
            item = self._data.get(key)  # type: ignore[arg-type]
            if item is None:
                return False
            expires = item[1]
            return expires is None or expires > time.time()

    def __len__(self) -> int:
        self.purge_expired()
        with self._lock:
            return len(self._data)

    def __repr__(self) -> str:
        return f"TTLCache(size={len(self)}, default_ttl={self.default_ttl}, max_size={self.max_size})"

    def _enforce_size(self) -> None:
        if self.max_size is None:
            return
        while len(self._data) > self.max_size:
            self._data.popitem(last=False)
            self._evictions += 1


if __name__ == "__main__":
    c = TTLCache(default_ttl=1, max_size=2)
    c.set("a", 1)
    c.set("b", 2)
    c.set("c", 3)  # evicts "a"
    assert c.get("a") is None and c.get("c") == 3
    time.sleep(1.1)
    assert c.get("b") is None
    print("tinyttl", __version__, "OK", c.stats())
