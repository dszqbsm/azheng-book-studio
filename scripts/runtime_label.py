"""Shared duration wording for covers and platform titles (not spoken at 00:00)."""
import math


def runtime_label(seconds):
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("Duration must be finite and positive")
    minutes = max(10, 10 * (math.floor(seconds + 300) // 600))
    cover_short_line = f"{minutes}分钟听完"
    cover_line = f"{minutes}分钟听完一本书"
    return {
        "duration_seconds": seconds,
        "display_minutes": minutes,
        "cover_short_line": cover_short_line,
        "cover_line": cover_line,
    }
