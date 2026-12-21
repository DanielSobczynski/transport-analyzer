"""Service-day offsets used in GTFS stop_times.txt."""

import re


def service_seconds(value: str) -> int:
    """Parse H:MM:SS or HH:MM:SS without wrapping hours at midnight."""
    if not re.fullmatch(r"[0-9]{1,2}:[0-5][0-9]:[0-5][0-9]", value):
        raise ValueError(f"Invalid GTFS time: {value!r}")
    hours, minutes, seconds = map(int, value.split(":"))
    return hours * 3600 + minutes * 60 + seconds
