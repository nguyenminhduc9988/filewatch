# filewatch

**Simple file/directory change monitor using polling. Zero dependencies.**

`filewatch` is a lightweight, cross-platform Python library that monitors files and directories for changes using a simple polling approach (`os.listdir` + `os.stat`). It supports glob pattern matching, recursive directory watching, event debouncing, and multiple callbacks — all with the Python standard library only.

## Features

- 🔄 **Polling-based** — uses `os.listdir` + `os.stat mtime`, works everywhere
- 📁 **Recursive watching** — monitor subdirectories automatically
- 🎯 **Glob patterns** — filter events with `*.py`, `data_*.csv`, etc.
- ⏱️ **Configurable debounce** — suppress rapid duplicate events
- 🧵 **Non-blocking or blocking** — use `start()` for background or `run()` to block
- 🔗 **Multiple callbacks** — attach many handlers per pattern
- 📦 **Zero dependencies** — pure Python standard library
- 🔧 **Context manager** — `with FileWatcher() as w: ...`

## Installation

```bash
pip install filewatch
```

## Quick Start

```python
from filewatch import FileWatcher, FileEvent

watcher = FileWatcher()

@watcher.on("*.py", recursive=True)
def on_change(event: FileEvent):
    print(f"{event.type}: {event.path}")

watcher.start()  # Non-blocking, polls every 1s by default
# ... your app runs here ...
watcher.stop()
```

Or use the blocking `run()` method:

```python
from filewatch import FileWatcher

watcher = FileWatcher()

@watcher.on("*.log", path="/var/log/myapp")
def on_log_change(event):
    if event.type == "modified":
        print(f"Log updated: {event.path}")

watcher.run()  # Blocks until watcher.stop() is called from another thread
```

## API Reference

### `FileWatcher(poll_interval=1.0, debounce_ms=0)`

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `poll_interval` | `float` | `1.0` | Seconds between filesystem polls |
| `debounce_ms` | `int` | `0` | Minimum ms between duplicate events (0 = off) |

### Methods

| Method | Description |
|--------|-------------|
| `watch(callback, path=".", pattern="*", recursive=False)` | Register a callback for file changes |
| `on(pattern, path=None, recursive=False)` | Decorator to register a callback |
| `start()` | Start watching in a background thread (non-blocking) |
| `run()` | Start watching and block until `stop()` is called |
| `stop()` | Stop watching and clean up |
| `watches` | Return registered watches (property) |
| `running` | Whether the watcher is active (property) |

### Event Types

| Type | Description |
|------|-------------|
| `EventType.CREATED` | A new file was created |
| `EventType.MODIFIED` | An existing file was changed |
| `EventType.DELETED` | A file was removed |
| `EventType.MOVED` | A file changed type (file ↔ directory) |

### `FileEvent`

| Attribute | Type | Description |
|-----------|------|-------------|
| `type` | `EventType` | The event type |
| `path` | `str` | Path of the affected file |
| `old_path` | `str \| None` | Previous path (for moved events) |
| `is_directory` | `bool` | Whether the item is a directory |

## Context Manager

```python
with FileWatcher(poll_interval=0.5) as watcher:
    watcher.watch(my_callback, path="./src", pattern="*.py", recursive=True)
    # ... watcher auto-stops when exiting the block
```

## Advanced: Debounce

```python
# Suppress rapid duplicate events within 500ms
watcher = FileWatcher(poll_interval=0.1, debounce_ms=500)
```

## Requirements

- Python 3.8+
- No external dependencies

## License

MIT License — see [LICENSE](LICENSE) for details.

---
Built by [BigWinner.work](https://bigwinner.work) — AI Tools & Tax Consulting
Join our [Discord](https://discord.gg/bigwinner) for community support
