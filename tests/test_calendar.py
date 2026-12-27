from datetime import date

import duckdb
import pytest

from transport_analyzer.gtfs.calendar import DAY, active_services, offsets, resolve


@pytest.fixture
def db():
    with duckdb.connect() as con:
        con.execute("""
            CREATE TABLE calendar AS SELECT * FROM (VALUES
            (1,'20261221','20261228','1','0','0','0','0','0','0'),
            (2,'20261221','20261221','1','0','0','0','0','0','0'))
            AS t(service_key,start_date,end_date,monday,tuesday,wednesday,thursday,friday,saturday,sunday);
            CREATE TABLE calendar_dates(service_key INTEGER,date VARCHAR,exception_type VARCHAR);
            INSERT INTO calendar_dates VALUES (1,'20261221','2'),(2,'20261221','1'),
                (3,'20261221','1'),(3,'20261222','1');
        """)
        yield con


@pytest.mark.parametrize(
    "day,expected",
    [
        ("2026-12-14", []),
        ("2026-12-21", [2, 3]),
        ("2026-12-22", [3]),
        ("2026-12-23", []),
        ("2026-12-28", [1]),
        ("2027-01-04", []),
    ],
)
def test_exceptions_and_inclusive_range(db, day, expected):
    assert active_services(db, date.fromisoformat(day)) == expected


@pytest.mark.parametrize(
    "start,end,horizon,expected",
    [
        (0, 7200, 90000, [-1, 0]),
        (3600, 7200, 90000, [0]),
        (0, DAY, DAY, [0]),
        (0, 100, 2 * DAY + 1, [-2, -1, 0]),
        (DAY - 60, DAY + 60, 90000, [0, 1]),
    ],
)
def test_candidate_days(start, end, horizon, expected):
    assert list(offsets(start, end, horizon)) == expected


def test_dated_instances_and_boundaries(db):
    db.execute("""
        CREATE TABLE services AS SELECT 3 service_key,'x' service_id;
        CREATE TABLE trips AS SELECT 3 service_key, 'A' feed,i trip_key,'A:'||i trip_uid,5 route_key FROM range(1,5) t(i);
        CREATE TABLE stop_times AS SELECT * FROM (VALUES
        (1,1,'23:50:00','23:50:00'),(1,2,'24:10:00','24:10:00'),
        (2,1,'00:00:00','00:00:00'),(2,2,'00:02:00','00:02:00'),
        (3,1,'23:55:00','23:55:00'),(3,2,'24:00:00','24:00:00'),
        (4,1,'02:00:00','02:00:00'),(4,2,'02:05:00','02:05:00'))
        t(trip_key,seq,arrival_time,departure_time)
    """)
    resolve(db, date(2026, 12, 22), 0, 7200)
    assert db.execute(
        "SELECT trip_key, start_s,end_s FROM candidates ORDER BY 1"
    ).fetchall() == [(1, -600, 600), (2, 0, 120)]
