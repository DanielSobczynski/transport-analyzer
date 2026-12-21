"""Load and check the Kraków pilot configuration without reading GIS data."""

import argparse
import math
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path


@dataclass(frozen=True)
class StudyArea:
    city: str
    timezone: str
    analysis_crs: str
    web_crs: str
    grid_resolution_m: int
    city_boundary: str
    analysis_boundary: str
    population: str
    poi: str

    def __post_init__(self) -> None:
        if (self.city, self.timezone, self.analysis_crs, self.web_crs) != (
            "Kraków",
            "Europe/Warsaw",
            "EPSG:2180",
            "EPSG:4326",
        ):
            raise ValueError("Expected Kraków, Europe/Warsaw, EPSG:2180 and EPSG:4326")
        if type(self.grid_resolution_m) is not int or self.grid_resolution_m != 125:
            raise ValueError("Expected a 125 m grid for the GeoRoute pilot")
        for value in self.inputs:
            if (
                not isinstance(value, str)
                or not value.strip()
                or Path(value).is_absolute()
                or ".." in Path(value).parts
            ):
                raise ValueError("Input paths must be relative to the project directory")
        if len(set(self.inputs)) != 4:
            raise ValueError("Provide four distinct input paths")

    @property
    def inputs(self) -> tuple[str, ...]:
        return self.city_boundary, self.analysis_boundary, self.population, self.poi


@dataclass(frozen=True)
class Routing:
    walking_speed_kmh: float
    max_access_m: int
    max_egress_m: int
    max_transfer_walk_m: int
    min_transfer_s: int
    max_journey_min: int
    thresholds_min: tuple[int, ...]

    def __post_init__(self) -> None:
        speed = self.walking_speed_kmh
        if type(speed) not in (float, int) or not math.isfinite(speed) or speed <= 0:
            raise ValueError("walking_speed_kmh must be finite and positive")
        for key in (
            "max_access_m",
            "max_egress_m",
            "max_transfer_walk_m",
            "min_transfer_s",
            "max_journey_min",
        ):
            value = getattr(self, key)
            if type(value) is not int or value < 0:
                raise ValueError(f"{key} must be a non-negative integer")
        t = self.thresholds_min
        if (
            not t
            or any(type(v) is not int or v <= 0 for v in t)
            or tuple(sorted(set(t))) != t
            or t[-1] > self.max_journey_min
        ):
            raise ValueError(
                "thresholds_min must increase strictly from positive values up to max_journey_min"
            )

    def walk_seconds(self, distance_m: float) -> int:
        """Round up so a fractional second never enables an impossible boarding."""
        if not math.isfinite(distance_m) or distance_m < 0:
            raise ValueError("Distance must be finite and non-negative")
        return math.ceil(distance_m * 3.6 / self.walking_speed_kmh)

    def transfer_seconds(self, distance_m: float) -> int | None:
        """Default boarding rule for a change of vehicle without a GTFS override."""
        seconds = self.walk_seconds(distance_m)
        if distance_m > self.max_transfer_walk_m:
            return None
        return max(self.min_transfer_s, seconds)


def load_settings(root: Path) -> tuple[StudyArea, Routing]:
    def read(name: str, table: str, schema: type) -> dict:
        path = root / "config" / f"{name}.toml"
        data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
        if set(data) != {table} or not isinstance(data[table], dict):
            raise ValueError(f"{path}: expected [{table}]")
        diff = set(data[table]) ^ {f.name for f in fields(schema)}
        if diff:
            raise ValueError(f"{path}: missing or unknown keys {sorted(diff)}")
        return data[table]

    area = StudyArea(**read("study_area", "area", StudyArea))
    values = read("routing", "routing", Routing)
    if not isinstance(values["thresholds_min"], list):
        raise TypeError("thresholds_min must be an array")
    values["thresholds_min"] = tuple(values["thresholds_min"])
    return area, Routing(**values)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument(
        "--require-files", action="store_true", help="Require all four GIS files"
    )
    args = parser.parse_args()
    try:
        area, routing = load_settings(args.root)
    except (OSError, TypeError, ValueError) as error:
        parser.error(str(error))
    print("Configuration OK")
    print(area)
    print(routing)
    print(f"Access limit at current speed: {routing.walk_seconds(routing.max_access_m)} s")
    missing = [p for p in area.inputs if not (args.root / p).is_file()]
    print(f"GIS files present: {4 - len(missing)}/4 (contents unchecked)")
    for path in missing:
        print(f"Pending: {path}")
    if args.require_files and missing:
        parser.error("Missing GIS inputs")


if __name__ == "__main__":
    main()
