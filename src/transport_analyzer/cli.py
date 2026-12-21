"""Small experiments for the routing pipeline."""

from argparse import ArgumentParser

from transport_analyzer.gtfs.time import service_seconds


def main() -> None:
    parser = ArgumentParser(description="Convert GTFS times to service-day seconds.")
    parser.add_argument("times", nargs="+", metavar="H:MM:SS")
    args = parser.parse_args()
    for value in args.times:
        try:
            offset = service_seconds(value)
        except ValueError as exc:
            parser.error(str(exc))
        print(f"{value} -> {offset} s")


if __name__ == "__main__":
    main()
