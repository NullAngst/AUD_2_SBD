"""Run a job function on a background thread with progress, status text and cancel.

Heavy jobs (vocal separation, beat matching, lineup, renders, export) run one at a time, in the
order they were started: two at once can use up an 8 GB machine. A waiting job says what it waits
for. Playback, previews and other light jobs are not held up.

Qt-free on purpose: the UI connects its own signals to the callbacks, and tests call jobs
directly.
"""
import threading
import traceback

from aud_2_sbd import constants

_turn = threading.Condition()
_line = []          # heavy jobs in order, (name, token); the first one runs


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


def _wait_for_turn(ctx, token):
    said = None
    with _turn:
        while _line[0][1] is not token:
            if ctx.cancelled:
                raise Cancelled()
            if said != _line[0][0]:
                said = _line[0][0]
                ctx.status(f"Waiting for {said or 'another job'}")
            _turn.wait(constants.HEAVY_POLL_S)


def _leave_line(token):
    with _turn:
        _line[:] = [e for e in _line if e[1] is not token]
        _turn.notify_all()


def start(fn, ctx, on_done=None, on_error=None, name="", heavy=False):
    """fn(ctx) runs on a daemon thread; on_done(result) or on_error(message) is called after. A heavy
    job waits until every heavy job started before it is finished."""
    token = object()
    if heavy:
        with _turn:
            _line.append((name, token))

    def run():
        error = None
        try:
            if heavy:
                _wait_for_turn(ctx, token)
            result = fn(ctx)
        except Cancelled:
            error = "Cancelled"
        except Exception as e:  # noqa: BLE001 - reported to the user, with the traceback in the log
            traceback.print_exc()
            error = f"{type(e).__name__}: {e}"
        _leave_line(token)
        if error is not None:
            if on_error:
                on_error(error)
        elif on_done:
            on_done(result)
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t
