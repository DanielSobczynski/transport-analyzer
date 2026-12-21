from dataclasses import replace
from pathlib import Path
from shutil import copytree

import pytest

from transport_analyzer.settings import Routing, load_settings

ROOT = Path(__file__).resolve().parents[1]
MODEL = Routing(4.8, 1200, 1200, 500, 120, 120, (15, 30, 45, 60))


def test_project_settings() -> None:
    area, routing = load_settings(ROOT)
    assert len(area.inputs) == 4
    assert routing.thresholds_min[-1] <= routing.max_journey_min


@pytest.mark.parametrize("distance, expected", [(0, 0), (1, 1), (1200, 900)])
def test_walk(distance: int, expected: int) -> None:
    assert MODEL.walk_seconds(distance) == expected


@pytest.mark.parametrize(
    "distance, expected", [(0, 120), (80, 120), (240, 180), (500, 375), (501, None)]
)
def test_transfer(distance: int, expected: int | None) -> None:
    assert MODEL.transfer_seconds(distance) == expected


@pytest.mark.parametrize("speed", [0, -1, True, float("inf"), float("nan")])
def test_speed(speed: float) -> None:
    with pytest.raises(ValueError):
        replace(MODEL, walking_speed_kmh=speed)


@pytest.mark.parametrize("thresholds", [(), (0,), (15, 15), (30, 15), (15, 121), (True,)])
def test_thresholds(thresholds: tuple[int, ...]) -> None:
    with pytest.raises(ValueError):
        replace(MODEL, thresholds_min=thresholds)


def test_unknown_key(tmp_path: Path) -> None:
    copytree(ROOT / "config", tmp_path / "config")
    with (tmp_path / "config/routing.toml").open("a", encoding="utf-8") as file:
        file.write("\nmin_transfr_s = 5\n")
    with pytest.raises(ValueError, match="min_transfr_s"):
        load_settings(tmp_path)
