"""File watcher implementation using polling."""

from __future__ import annotations

import fnmatch
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .events import EventType, FileEvent


class FileWatcher:
    """Polling-based file system watcher.

    Monitors files and directories for changes using os.listdir + os.stat,
    making it cross-platform with zero dependencies.

    Args:
        poll_interval: Time between polls in seconds (default: 1.0).
        debounce_ms: Minimum time between duplicate events in milliseconds (default: 0).
    """

    def __init__(self, poll_interval: float = 1.0, debounce_ms: int = 0) -> None:
        self.poll_interval = poll_interval
        self.debounce_ms = debounce_ms
        self._watches: List[Dict[str, Any]] = []
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        # Snapshot of path -> mtime/size for change detection
        self._snapshot: Dict[str, Tuple[float, int, bool]] = {}
        # Debounce tracking: event key -> last fire time
        self._last_event: Dict[str, float] = {}

    def on(
        self,
        pattern: str = "*",
        path: Optional[str] = None,
        recursive: bool = False,
    ) -> Callable:
        """Decorator to register a callback for a file pattern.

        Args:
            pattern: Glob pattern to match filenames (default: "*").
            path: Directory to watch (default: current directory).
            recursive: Watch subdirectories recursively (default: False).

        Returns:
            Decorator function.
        """

        def decorator(callback: Callable[[FileEvent], None]) -> Callable[[FileEvent], None]:
            self.watch(path=path or ".", callback=callback, pattern=pattern, recursive=recursive)
            return callback

        return decorator

    def watch(
        self,
        callback: Callable[[FileEvent], None],
        path: str = ".",
        pattern: str = "*",
        recursive: bool = False,
    ) -> None:
        """Register a callback for file changes.

        Args:
            callback: Function to call when matching files change.
            path: Directory to watch.
            pattern: Glob pattern to match filenames (default: "*").
            recursive: Watch subdirectories recursively (default: False).
        """
        self._watches.append(
            {
                "path": os.path.abspath(path),
                "pattern": pattern,
                "recursive": recursive,
                "callback": callback,
            }
        )

    def _scan_path(self, watch_path: str, recursive: bool) -> Dict[str, Tuple[float, int, bool]]:
        """Scan a path and return a dict of file_path -> (mtime, size, is_dir)."""
        result: Dict[str, Tuple[float, int, bool]] = {}
        if not os.path.isdir(watch_path):
            return result
        try:
            for entry in os.listdir(watch_path):
                full = os.path.join(watch_path, entry)
                try:
                    stat = os.stat(full)
                    is_dir = os.path.isdir(full)
                    result[full] = (stat.st_mtime, stat.st_size, is_dir)
                    if is_dir and recursive:
                        result.update(self._scan_path(full, recursive))
                except OSError:
                    continue
        except OSError:
            pass
        return result

    def _matches_pattern(self, filepath: str, pattern: str) -> bool:
        """Check if a filepath matches the given glob pattern."""
        basename = os.path.basename(filepath)
        return fnmatch.fnmatch(basename, pattern)

    def _should_debounce(self, key: str) -> bool:
        """Check if an event should be debounced. Returns True if suppressed."""
        if self.debounce_ms <= 0:
            return False
        now = time.monotonic()
        last = self._last_event.get(key, 0.0)
        if (now - last) * 1000 < self.debounce_ms:
            return True
        self._last_event[key] = now
        return False

    def _dispatch(self, event: FileEvent) -> None:
        """Dispatch an event to all matching callbacks."""
        for watch in self._watches:
            if self._matches_pattern(event.path, watch["pattern"]):
                watch["callback"](event)

    def _poll(self) -> None:
        """Perform a single poll cycle and dispatch events."""
        # Build current snapshot from all watches
        current: Dict[str, Tuple[float, int, bool]] = {}
        for watch in self._watches:
            current.update(self._scan_path(watch["path"], watch["recursive"]))

        # Detect changes
        current_paths = set(current.keys())
        previous_paths = set(self._snapshot.keys())

        # Created files
        for path in current_paths - previous_paths:
            mtime, size, is_dir = current[path]
            key = f"created:{path}"
            if self._should_debounce(key):
                continue
            self._dispatch(FileEvent(type=EventType.CREATED, path=path, is_directory=is_dir))

        # Deleted files
        for path in previous_paths - current_paths:
            key = f"deleted:{path}"
            if self._should_debounce(key):
                continue
            self._dispatch(FileEvent(type=EventType.DELETED, path=path))

        # Modified files
        for path in current_paths & previous_paths:
            old_mtime, old_size, old_is_dir = self._snapshot[path]
            new_mtime, new_size, new_is_dir = current[path]
            if new_mtime != old_mtime or new_size != old_size:
                # If it changed from file to dir or vice versa, consider it a move
                if old_is_dir != new_is_dir:
                    key = f"moved:{path}"
                    if not self._should_debounce(key):
                        self._dispatch(
                            FileEvent(
                                type=EventType.MOVED,
                                path=path,
                                old_path=path,
                                is_directory=new_is_dir,
                            )
                        )
                else:
                    key = f"modified:{path}"
                    if self._should_debounce(key):
                        continue
                    self._dispatch(
                        FileEvent(type=EventType.MODIFIED, path=path, is_directory=new_is_dir)
                    )

        self._snapshot = current

    def start(self) -> None:
        """Start watching in a background thread (non-blocking).

        Raises:
            RuntimeError: If the watcher is already running.
        """
        if self._running:
            raise RuntimeError("FileWatcher is already running")
        self._running = True
        self._stop_event.clear()
        # Initialize snapshot
        for watch in self._watches:
            self._snapshot.update(self._scan_path(watch["path"], watch["recursive"]))
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def _run_loop(self) -> None:
        """Internal polling loop."""
        while not self._stop_event.is_set():
            self._poll()
            self._stop_event.wait(self.poll_interval)

    def run(self) -> None:
        """Start watching and block until stop() is called."""
        self.start()
        if self._thread is not None:
            self._thread.join()

    def stop(self) -> None:
        """Stop watching and wait for the polling thread to finish."""
        if not self._running:
            return
        self._running = False
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None

    def __enter__(self) -> FileWatcher:
        """Context manager entry — starts the watcher."""
        self.start()
        return self

    def __exit__(self, *args: Any) -> None:
        """Context manager exit — stops the watcher."""
        self.stop()

    @property
    def running(self) -> bool:
        """Whether the watcher is currently running."""
        return self._running

    @property
    def watches(self) -> List[Dict[str, Any]]:
        """Return a copy of registered watches."""
        return list(self._watches)
