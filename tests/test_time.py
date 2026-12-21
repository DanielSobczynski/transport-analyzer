import pytest

from transport_analyzer.gtfs.time import service_seconds


@pytest.mark.parametrize(
    "value, expected",
    [
        ("0:00:00", 0),
        ("7:30:01", 27001),
        ("23:59:59", 86399),
        ("24:00:00", 86400),
        ("25:15:00", 90900),
    ],
)
def test_offsets(value: str, expected: int) -> None:
    assert service_seconds(value) == expected


def test_night_trip_duration() -> None:
    assert service_seconds("24:05:00") - service_seconds("23:55:00") == 600


@pytest.mark.parametrize("value", ["", "08:60:00", "12:09:60", "-1:15:00", "12:5:00", "08:30"])
def test_invalid_time(value: str) -> None:
    with pytest.raises(ValueError):
        service_seconds(value)
