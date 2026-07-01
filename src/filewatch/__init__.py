"""filewatch — Simple file/directory change monitor using polling."""

from .events import FileEvent, EventType
from .watcher import FileWatcher

__all__ = ["FileWatcher", "FileEvent", "EventType"]
__version__ = "0.1.0"
