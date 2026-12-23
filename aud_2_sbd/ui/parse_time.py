"""Times as people type them: 1:02:15, 62:15, 3:07.5 or plain seconds."""


def seconds(text):
    """Seconds, or None when it is not a time."""
    parts = str(text).strip().replace(",", ".").split(":")
    if not parts or not parts[0] or len(parts) > 3:
        return None
    out = 0.0
    try:
        for p in parts:
            out = out * 60 + float(p)
    except ValueError:
        return None
    return out if out >= 0 else None
