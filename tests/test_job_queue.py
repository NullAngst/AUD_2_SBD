"""Heavy jobs run one at a time and in order; light ones are not held up."""
import threading
import time

from aud_2_sbd.jobs import job_runner


def test_heavy_jobs_take_turns():
    log, said, gate = [], [], threading.Event()

    def heavy(name):
        def work(_ctx):
            log.append(("start", name))
            if name == "first":
                gate.wait(10)
            log.append(("end", name))
        return work
    a = job_runner.start(heavy("first"), job_runner.JobContext(), name="Export", heavy=True)
    b = job_runner.start(heavy("second"), job_runner.JobContext(on_status=said.append), name="Line up", heavy=True)
    cancelled, errors = job_runner.JobContext(), []
    c = job_runner.start(heavy("third"), cancelled, on_error=errors.append, name="Third", heavy=True)
    light = job_runner.start(lambda ctx: log.append(("light", "")), job_runner.JobContext())
    light.join(5)
    assert ("light", "") in log and ("start", "second") not in log
    cancelled.cancel()
    c.join(5)
    assert errors == ["Cancelled"]
    time.sleep(0.3)
    assert said and said[0] == "Waiting for Export"
    gate.set()
    a.join(5)
    b.join(5)
    order = [e for e in log if e[0] != "light"]
    assert order == [("start", "first"), ("end", "first"), ("start", "second"), ("end", "second")]
