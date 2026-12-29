"""Enumerate a tiny synthetic timetable to check earliest-arrival reasoning."""

import argparse
from dataclasses import dataclass

from transport_analyzer.gtfs.time import service_seconds


@dataclass(frozen=True)
class Ride:
    trip: str
    origin: str
    target: str
    dep: int
    arr: int


# Every row is a separate vehicle. C is a same-platform interchange.
RIDES = (
    Ride("direct", "A", "D", service_seconds("07:33:00"), service_seconds("08:02:00")),
    Ride("feeder", "B", "C", service_seconds("07:36:00"), service_seconds("07:45:00")),
    Ride("early", "C", "D", service_seconds("07:46:00"), service_seconds("07:52:00")),
    Ride("express", "C", "D", service_seconds("07:47:00"), service_seconds("07:55:00")),
)
ACCESS = {"A": 120, "B": 360}
EGRESS = 240


def clock(seconds):
    hours, rem = divmod(seconds, 3600)
    minutes, sec = divmod(rem, 60)
    return f"{hours:02}:{minutes:02}:{sec:02}"


def enumerate_journeys(start, minimum=120):
    """List feasible (door arrival, trip chain) pairs for this acyclic example."""
    if minimum < 0:
        raise ValueError("Negative transfer time")
    results = []

    def visit(stop, ready, chain):
        if stop == "D":
            results.append((ready + EGRESS, chain))
            return
        for ride in RIDES:
            if ride.origin == stop and ready <= ride.dep:
                change = 0 if ride.target == "D" else minimum
                visit(ride.target, ride.arr + change, (*chain, ride.trip))

    for stop, seconds in ACCESS.items():
        visit(stop, start + seconds, ())
    return sorted(results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=service_seconds, default="07:30:00")
    parser.add_argument("--minimum", type=int, default=120)
    args = parser.parse_args()
    if args.minimum < 0:
        parser.error("Use a nonnegative transfer minimum")
    for stop, seconds in ACCESS.items():
        print(f"Ready at {stop}  {clock(args.start + seconds)}")
    results = enumerate_journeys(args.start, args.minimum)
    for arrival, rides in results:
        print(f"{clock(arrival)}  {' -> '.join(rides)}")
    if results:
        best = results[0][0]
        print(f"Earliest door arrival  {clock(best)}  ({best - args.start} s)")
    else:
        print("No feasible journey in this example")


if __name__ == "__main__":
    main()
