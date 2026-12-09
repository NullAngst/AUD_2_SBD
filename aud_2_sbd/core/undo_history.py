"""Undo and redo for every settings change: snapshots of the settings parts of the project."""
import copy

KEYS = ("sources", "live", "matrix_settings", "markers", "tags", "splits_enabled")


class UndoHistory:
    def __init__(self, limit=200):
        self.limit = limit
        self.undo_stack, self.redo_stack = [], []

    def snapshot(self, project):
        return {k: copy.deepcopy(project.get(k)) for k in KEYS}

    def record(self, project):
        """Call before changing the project."""
        self.undo_stack.append(self.snapshot(project))
        self.undo_stack = self.undo_stack[-self.limit:]
        self.redo_stack.clear()

    def undo(self, project):
        if not self.undo_stack:
            return False
        self.redo_stack.append(self.snapshot(project))
        project.update(self.undo_stack.pop())
        return True

    def redo(self, project):
        if not self.redo_stack:
            return False
        self.undo_stack.append(self.snapshot(project))
        project.update(self.redo_stack.pop())
        return True
