"""Event types for file system change notifications."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class EventType(str, Enum):
    """Types of file system events."""

    CREATED = "created"
    MODIFIED = "modified"
    DELETED = "deleted"
    MOVED = "moved"


@dataclass
class FileEvent:
    """Represents a file system change event.

    Attributes:
        type: The type of event (created, modified, deleted, moved).
        path: The path of the file that triggered the event.
        old_path: For 'moved' events, the previous path of the file.
        is_directory: Whether the changed item is a directory.
    """

    type: EventType
    path: str
    old_path: Optional[str] = None
    is_directory: bool = False

    def __repr__(self) -> str:
        if self.old_path:
            return f"FileEvent({self.type.value}, {self.old_path!r} -> {self.path!r})"
        return f"FileEvent({self.type.value}, {self.path!r})"
