# tinyttl

A tiny, dependency-free TTL cache for Python 3.8+. One file, standard library only.

- Per-entry or default expiry (TTL)
- Optional LRU size limit
- Thread-safe
- Optional JSON persistence with atomic writes
- Hit/miss/eviction stats
- Runs on Linux, macOS, Windows and Android (Termux / Pydroid 3)

## Install

Copy `tinyttl.py` into your project. No dependencies.

## Usage

```python
from tinyttl import TTLCache

cache = TTLCache(default_ttl=60, max_size=1000)

cache.set("user:1", {"name": "Bokang"})
cache.set("token", "abc", ttl=5)      # per-entry TTL
cache.set("config", "x", ttl=None)    # never expires

cache.get("user:1")                   # {'name': 'Bokang'}
cache.get("missing", default=0)       # 0
"token" in cache                      # True until it expires
cache.get_many(["user:1", "token"])   # {key: value} for live keys
cache.delete("token")
cache.purge_expired()                 # returns number removed
cache.stats()                         # size, hits, misses, hit_rate, evictions, expired
```

## Persistence

```python
cache = TTLCache(default_ttl=3600, persist_path="cache.json")
cache.set("a", 1)
cache.save()                          # atomic write, creates folders if needed
# next run: TTLCache(persist_path="cache.json") reloads live entries
```

Values must be JSON-serialisable. On Android, use an app-writable path
(Termux `$HOME` or shared storage).

## API

| Method | Purpose |
|---|---|
| `set(key, value, ttl=...)` | Store a value |
| `get(key, default=None)` | Fetch a live value |
| `get_many(keys)` | Fetch several at once |
| `delete(key)` / `clear()` | Remove entries |
| `keys()` / `len(cache)` / `key in cache` | Inspect live entries |
| `purge_expired()` | Drop expired entries |
| `stats()` | Hit/miss/eviction counters |
| `save()` | Write to `persist_path` |

## Notes

Expiry uses wall-clock time (`time.time()`), so persisted entries stay
correct across restarts. Expired entries are removed lazily on access or
via `purge_expired()`.

## License

MIT. See LICENSE.
