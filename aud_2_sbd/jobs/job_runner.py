"""Run a job function on a background thread with progress, status text and cancel.

Qt-free on purpose: the UI connects its own signals to the callbacks, and tests call jobs
directly.
"""
import threading
import traceback


class Cancelled(Exception):
    pass


class JobContext:
    def __init__(self, on_progress=None, on_status=None):
        self._cancel = threading.Event()
        self.on_progress = on_progress
        self.on_status = on_status

    def progress(self, fraction, base=0.0, span=1.0):
        if self._cancel.is_set():
            raise Cancelled()
        if self.on_progress:
            self.on_progress(base + span * max(0.0, min(1.0, fraction)))

    def sub(self, base, span):
        return lambda f: self.progress(f, base, span)

    def status(self, text):
        if self.on_status:
            self.on_status(text)

    def cancel(self):
        self._cancel.set()

    @property
    def cancelled(self):
        return self._cancel.is_set()


def start(fn, ctx, on_done=None, on_error=None):
    """fn(ctx) runs on a daemon thread; on_done(result) or on_error(message) is called after."""
    def run():
        try:
            result = fn(ctx)
        except Cancelled:
            if on_error:
                on_error("Cancelled")
            return
        except Exception as e:  # noqa: BLE001 - reported to the user, with the traceback in the log
            traceback.print_exc()
            if on_error:
                on_error(f"{type(e).__name__}: {e}")
            return
        if on_done:
            on_done(result)
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t
