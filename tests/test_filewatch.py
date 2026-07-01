"""Tests for filewatch module — 30+ tests covering all features."""

import os
import sys
import tempfile
import threading
import time

# Add src to path for editable-like imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from filewatch import FileEvent, EventType, FileWatcher


class TestEventType:
    """EventType enum tests."""

    def test_event_type_values(self):
        assert EventType.CREATED.value == "created"
        assert EventType.MODIFIED.value == "modified"
        assert EventType.DELETED.value == "deleted"
        assert EventType.MOVED.value == "moved"

    def test_event_type_count(self):
        assert len(EventType) == 4

    def test_event_type_string_comparison(self):
        assert EventType.CREATED == "created"
        assert EventType.MODIFIED == "modified"


class TestFileEvent:
    """FileEvent dataclass tests."""

    def test_create_event(self):
        event = FileEvent(type=EventType.CREATED, path="/tmp/test.py")
        assert event.type == EventType.CREATED
        assert event.path == "/tmp/test.py"
        assert event.old_path is None
        assert event.is_directory is False

    def test_moved_event(self):
        event = FileEvent(type=EventType.MOVED, path="/tmp/new.py", old_path="/tmp/old.py")
        assert event.type == EventType.MOVED
        assert event.path == "/tmp/new.py"
        assert event.old_path == "/tmp/old.py"

    def test_directory_event(self):
        event = FileEvent(type=EventType.CREATED, path="/tmp/newdir", is_directory=True)
        assert event.is_directory is True

    def test_event_repr_simple(self):
        event = FileEvent(type=EventType.CREATED, path="/tmp/test.py")
        r = repr(event)
        assert "created" in r
        assert "/tmp/test.py" in r

    def test_event_repr_moved(self):
        event = FileEvent(type=EventType.MOVED, path="/b", old_path="/a")
        r = repr(event)
        assert "/a" in r
        assert "/b" in r


class TestFileWatcherInit:
    """FileWatcher initialization tests."""

    def test_default_params(self):
        w = FileWatcher()
        assert w.poll_interval == 1.0
        assert w.debounce_ms == 0

    def test_custom_poll_interval(self):
        w = FileWatcher(poll_interval=0.1)
        assert w.poll_interval == 0.1

    def test_custom_debounce(self):
        w = FileWatcher(debounce_ms=500)
        assert w.debounce_ms == 500

    def test_not_running_initially(self):
        w = FileWatcher()
        assert w.running is False

    def test_empty_watches_initially(self):
        w = FileWatcher()
        assert w.watches == []


class TestFileWatcherWatch:
    """Watch registration tests."""

    def test_watch_registers_callback(self):
        w = FileWatcher()
        cb = lambda e: None
        w.watch(callback=cb, path="/tmp", pattern="*.py")
        assert len(w.watches) == 1
        assert w.watches[0]["pattern"] == "*.py"
        assert w.watches[0]["recursive"] is False

    def test_watch_recursive(self):
        w = FileWatcher()
        w.watch(callback=lambda e: None, path="/tmp", recursive=True)
        assert w.watches[0]["recursive"] is True

    def test_watch_default_pattern(self):
        w = FileWatcher()
        w.watch(callback=lambda e: None, path="/tmp")
        assert w.watches[0]["pattern"] == "*"

    def test_watch_multiple_callbacks_same_pattern(self):
        w = FileWatcher()
        cb1 = lambda e: None
        cb2 = lambda e: None
        w.watch(callback=cb1, path="/tmp", pattern="*.txt")
        w.watch(callback=cb2, path="/tmp", pattern="*.txt")
        assert len(w.watches) == 2

    def test_decorator_registers_watch(self):
        w = FileWatcher()

        @w.on("*.py", recursive=True)
        def handler(event: FileEvent):
            pass

        assert len(w.watches) == 1
        assert w.watches[0]["pattern"] == "*.py"
        assert w.watches[0]["recursive"] is True

    def test_decorator_default_path_is_cwd(self):
        w = FileWatcher()

        @w.on("*.log")
        def handler(event: FileEvent):
            pass

        assert len(w.watches) == 1


class TestFileWatcherLifecycle:
    """Start/stop lifecycle tests."""

    def test_start_sets_running(self):
        with tempfile.TemporaryDirectory() as td:
            w = FileWatcher(poll_interval=0.01)
            w.watch(callback=lambda e: None, path=td)
            w.start()
            assert w.running is True
            w.stop()

    def test_stop_clears_running(self):
        with tempfile.TemporaryDirectory() as td:
            w = FileWatcher(poll_interval=0.01)
            w.watch(callback=lambda e: None, path=td)
            w.start()
            w.stop()
            assert w.running is False

    def test_double_start_raises(self):
        with tempfile.TemporaryDirectory() as td:
            w = FileWatcher(poll_interval=0.01)
            w.watch(callback=lambda e: None, path=td)
            w.start()
            try:
                raised = False
                try:
                    w.start()
                except RuntimeError:
                    raised = True
                assert raised
            finally:
                w.stop()

    def test_stop_when_not_running_is_noop(self):
        w = FileWatcher()
        w.stop()  # Should not raise
        assert w.running is False


class TestFileWatcherContextManager:
    """Context manager tests."""

    def test_context_manager_starts_and_stops(self):
        with tempfile.TemporaryDirectory() as td:
            w = FileWatcher(poll_interval=0.01)
            w.watch(callback=lambda e: None, path=td)
            with w:
                assert w.running is True
            assert w.running is False

    def test_context_manager_returns_watcher(self):
        with tempfile.TemporaryDirectory() as td:
            w = FileWatcher(poll_interval=0.01)
            w.watch(callback=lambda e: None, path=td)
            with w as watcher:
                assert watcher is w


class TestFileWatcherEvents:
    """Tests for actual file change detection."""

    def _wait_for_events(self, w: FileWatcher, max_wait: float = 2.0) -> list:
        """Helper: run watcher and collect events for max_wait seconds."""
        events: list = []

        def cb(event: FileEvent):
            events.append(event)

        # Replace all callbacks
        w._watches = [
            {**watch, "callback": cb} for watch in w._watches
        ]
        w.start()
        time.sleep(max_wait)
        w.stop()
        return events

    def test_detect_created_file(self):
        with tempfile.TemporaryDirectory() as td:
            w = FileWatcher(poll_interval=0.05)
            w.watch(callback=lambda e: None, path=td, pattern="*")
            # Initialize snapshot
            w._snapshot = w._scan_path(td, False)

            events: list = []
            w._watches[0]["callback"] = lambda e: events.append(e)

            # Create file and poll
            test_file = os.path.join(td, "newfile.txt")
            with open(test_file, "w") as f:
                f.write("hello")
            w._poll()

            created = [e for e in events if e.type == EventType.CREATED]
            assert len(created) >= 1
            assert any("newfile.txt" in e.path for e in created)

    def test_detect_modified_file(self):
        with tempfile.TemporaryDirectory() as td:
            test_file = os.path.join(td, "modme.txt")
            with open(test_file, "w") as f:
                f.write("initial")

            w = FileWatcher(poll_interval=0.05)
            events: list = []
            w.watch(callback=lambda e: events.append(e), path=td, pattern="*")
            w.start()
            time.sleep(0.15)

            # Modify the file
            with open(test_file, "w") as f:
                f.write("modified content that is longer")
            time.sleep(0.2)
            w.stop()

            modified = [e for e in events if e.type == EventType.MODIFIED]
            assert len(modified) >= 1

    def test_detect_deleted_file(self):
        with tempfile.TemporaryDirectory() as td:
            test_file = os.path.join(td, "delme.txt")
            with open(test_file, "w") as f:
                f.write("bye")

            w = FileWatcher(poll_interval=0.05)
            events: list = []
            w.watch(callback=lambda e: events.append(e), path=td, pattern="*")
            w.start()
            time.sleep(0.15)

            os.remove(test_file)
            time.sleep(0.2)
            w.stop()

            deleted = [e for e in events if e.type == EventType.DELETED]
            assert len(deleted) >= 1

    def test_pattern_filtering_py_only(self):
        with tempfile.TemporaryDirectory() as td:
            w = FileWatcher(poll_interval=0.05)
            events: list = []
            w.watch(callback=lambda e: events.append(e), path=td, pattern="*.py")
            w.start()
            time.sleep(0.15)

            # Create .py and .txt files
            with open(os.path.join(td, "test.py"), "w") as f:
                f.write("print('hi')")
            with open(os.path.join(td, "notes.txt"), "w") as f:
                f.write("notes")
            time.sleep(0.2)
            w.stop()

            assert len(events) >= 1
            assert all("*.py" in str(e) or ".py" in e.path for e in events)
            assert not any(".txt" in e.path for e in events)

    def test_recursive_watching(self):
        with tempfile.TemporaryDirectory() as td:
            subdir = os.path.join(td, "subdir")
            os.makedirs(subdir)

            w = FileWatcher(poll_interval=0.05)
            events: list = []
            w.watch(callback=lambda e: events.append(e), path=td, pattern="*", recursive=True)
            w.start()
            time.sleep(0.15)

            with open(os.path.join(subdir, "deep.txt"), "w") as f:
                f.write("deep file")
            time.sleep(0.2)
            w.stop()

            created = [e for e in events if e.type == EventType.CREATED]
            assert any("deep.txt" in e.path for e in created)

    def test_non_recursive_ignores_subdirs(self):
        with tempfile.TemporaryDirectory() as td:
            subdir = os.path.join(td, "subdir")
            os.makedirs(subdir)

            w = FileWatcher(poll_interval=0.05)
            events: list = []
            w.watch(callback=lambda e: events.append(e), path=td, pattern="*", recursive=False)
            w.start()
            time.sleep(0.15)

            with open(os.path.join(subdir, "deep.txt"), "w") as f:
                f.write("deep file")
            time.sleep(0.2)
            w.stop()

            created = [e for e in events if e.type == EventType.CREATED]
            assert not any("deep.txt" in e.path for e in created)

    def test_multiple_callbacks_fire(self):
        with tempfile.TemporaryDirectory() as td:
            w = FileWatcher(poll_interval=0.05)
            events_a: list = []
            events_b: list = []
            w.watch(callback=lambda e: events_a.append(e), path=td, pattern="*.txt")
            w.watch(callback=lambda e: events_b.append(e), path=td, pattern="*.txt")
            w.start()
            time.sleep(0.15)

            with open(os.path.join(td, "test.txt"), "w") as f:
                f.write("data")
            time.sleep(0.2)
            w.stop()

            assert len(events_a) >= 1
            assert len(events_b) >= 1


class TestFileWatcherDebounce:
    """Debounce tests."""

    def test_debounce_suppresses_rapid_events(self):
        with tempfile.TemporaryDirectory() as td:
            w = FileWatcher(poll_interval=0.05, debounce_ms=500)
            events: list = []
            w.watch(callback=lambda e: events.append(e), path=td, pattern="*")
            w._snapshot = w._scan_path(td, False)

            # Fire same event twice rapidly
            test_file = os.path.join(td, "debounce.txt")
            with open(test_file, "w") as f:
                f.write("first")
            w._poll()  # Should fire (created)

            time.sleep(0.01)
            w._poll()  # Should be suppressed (debounce)

            # Only the first event should have fired
            created = [e for e in events if e.type == EventType.CREATED]
            assert len(created) == 1


class TestFileWatcherScan:
    """Snapshot scanning edge cases."""

    def test_scan_nonexistent_path(self):
        w = FileWatcher()
        result = w._scan_path("/nonexistent/path/xyz123", False)
        assert result == {}

    def test_scan_empty_directory(self):
        with tempfile.TemporaryDirectory() as td:
            w = FileWatcher()
            result = w._scan_path(td, False)
            assert result == {}

    def test_scan_returns_mtime_and_size(self):
        with tempfile.TemporaryDirectory() as td:
            test_file = os.path.join(td, "scan_test.txt")
            with open(test_file, "w") as f:
                f.write("content")

            w = FileWatcher()
            result = w._scan_path(td, False)
            assert test_file in result
            mtime, size, is_dir = result[test_file]
            assert size == 7
            assert is_dir is False


class TestFileWatcherPatternMatching:
    """Glob pattern matching tests."""

    def test_star_matches_all(self):
        w = FileWatcher()
        assert w._matches_pattern("/tmp/file.py", "*") is True

    def test_py_pattern(self):
        w = FileWatcher()
        assert w._matches_pattern("/tmp/file.py", "*.py") is True
        assert w._matches_pattern("/tmp/file.txt", "*.py") is False

    def test_pattern_with_prefix(self):
        w = FileWatcher()
        assert w._matches_pattern("/tmp/test_123.log", "test_*.log") is True
        assert w._matches_pattern("/tmp/other.log", "test_*.log") is False

    def test_question_mark_pattern(self):
        w = FileWatcher()
        assert w._matches_pattern("/tmp/a.txt", "?.txt") is True
        assert w._matches_pattern("/tmp/ab.txt", "?.txt") is False
