"""Times as people read them: 4:12.3, or 1:04:12.345 to the millisecond."""


def clock(seconds, ms=False):
    s = max(seconds, 0)
    h, rem = divmod(int(s), 3600)
    m, sec = divmod(rem, 60)
    frac = f"{s - int(s):.3f}"[1:] if ms else f".{int((s - int(s)) * 10)}"
    return f"{h}:{m:02d}:{sec:02d}{frac}" if h else f"{m}:{sec:02d}{frac}"
