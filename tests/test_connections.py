import duckdb
import pytest

from transport_analyzer.gtfs.calendar import spans
from transport_analyzer.gtfs.connections import scalar, select_dated, templates


@pytest.fixture
def db():
    with duckdb.connect() as con:
        con.execute("""
        CREATE TABLE stop_times AS SELECT * FROM (VALUES
          (245,10,9,90,'24:01:00','24:01:00','1','3'),
          (245,2,8,80,'23:58:00','23:59:00','0','1'),
          (101,1,1,10,'00:00:00','00:00:00',NULL,'1'),
          (101,2,2,20,'00:05:00','00:06:00','1','0'),
          (101,4,3,30,'00:11:00','00:11:00','1','1')
        ) t(trip_key,seq,stop_key,physical_key,arrival_time,departure_time,pickup_type,drop_off_type);
        CREATE TABLE instances AS SELECT * FROM (VALUES
          (DATE '2026-12-21',245,1,'A',-86400),
          (DATE '2026-12-22',101,2,'M',0),
          (DATE '2026-12-23',101,2,'M',86400)
        ) t(service_date,trip_key,route_key,feed,shift_s)
        """)
        spans(con)
        yield con


def test_last_stop_and_sequence_gaps(db):
    assert templates(db) == 3
    assert db.sql(
        "SELECT from_stop,to_stop,dep,arr,pickup,dropoff FROM legs WHERE trip_key=245"
    ).fetchall() == [(80, 90, 86340, 86460, 0, 3)]


def test_dwell_and_restrictions(db):
    templates(db)
    assert db.sql(
        "SELECT dep,arr,pickup,dropoff FROM legs WHERE trip_key=101 ORDER BY seq"
    ).fetchall() == [(0, 300, 0, 0), (360, 660, 1, 1)]


def test_last_leg_already_departed(db):
    templates(db)
    select_dated(db, 0, 7200)
    assert scalar(db, "SELECT count(*) FROM departures WHERE trip_key=245") == 0


def test_half_open_and_arrival_after_end(db):
    templates(db)
    select_dated(db, 0, 360)
    assert db.sql("SELECT dep_s FROM departures").fetchall() == [(0,)]
    select_dated(db, 360, 361)
    assert db.sql("SELECT arr_s FROM departures").fetchall() == [(660,)]


def test_same_template_on_two_days(db):
    templates(db)
    select_dated(db, 300, 86700)
    assert scalar(db, "SELECT count(DISTINCT instance_index) FROM departures") == 2


def test_empty_window(db):
    templates(db)
    select_dated(db, 900, 1000)
    assert scalar(db, "SELECT count(*) FROM departures") == 0


def test_negative_leg(db):
    db.execute("UPDATE stop_times SET arrival_time='00:01:00' WHERE seq=4")
    with pytest.raises(ValueError, match="invalid"):
        templates(db)
