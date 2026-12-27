import duckdb
import pytest

from transport_analyzer.gtfs.quality import compare, timeline


def test_farthest_pair_per_code():
    stops = {
        k: [("001", k, "Station", lon, 50)]
        for k, lon in zip("AMT", [19.9, 19.9001, 19.901], strict=True)
    }
    (row,) = compare(stops)
    assert row[:4] == ("001", pytest.approx(71.65, abs=0.2), 3, 1)
    assert (row[4], row[9]) == ("A", "T")


def test_no_same_feed_matches():
    assert not compare({"A": [("X", "1", "Park", 20, 50), ("X", "2", "Park", 20, 50)]})


def test_zero_offset():
    record = ("X", "1", "Park", 20, 50)
    assert compare({"A": [record], "M": [record]})[0][1] == 0


@pytest.mark.parametrize(
    "arrival,delta", [("24:03:00", 300), ("23:57:00", -60), ("25:60:00", None)]
)
def test_numeric_sequence_and_midnight(arrival, delta):
    with duckdb.connect() as db:
        db.execute(
            """CREATE TABLE stop_times AS SELECT * FROM (VALUES
            ('T','B','10',?,'24:05:00'),('T','A','2','23:55:00','23:58:00'))
            AS t(trip_id,stop_id,stop_sequence,arrival_time,departure_time)""",
            [arrival],
        )
        timeline(db)
        assert db.execute("SELECT arr-prev_dep FROM events WHERE seq=10").fetchone()[0] == delta
