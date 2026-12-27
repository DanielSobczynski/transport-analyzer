import pytest

from transport_analyzer.gtfs.integrate import fingerprint, resolve

A = ("A", "1", "123-01", "Park", 19.9, 50.1)
M = ("M", "2", *A[2:])
T = ("T", "3", *A[2:4], 19.901, 50.1)


def approval():
    return {
        "status": "approved",
        "preferred_feed": "T",
        "corrected_lon": "",
        "corrected_lat": "",
        "group_hash": fingerprint([A, T]),
        "source_url": "https://example.org",
        "verification_date": "2026-12-27",
    }


def test_exact_pair():
    assert resolve([A, M]) == ("exact", A)


def test_partial_match_stays_separate():
    assert resolve([A, M, T]) == ("review", None)


def test_keep_single():
    assert resolve([A]) == ("single", A)


def test_same_feed_blocked():
    assert resolve([A, ("A", "2", *A[2:])]) == ("review", None)


def test_preferred_source():
    assert resolve([T, A], approval()) == ("approved", T)


def test_stale_group():
    assert resolve([A, M, T], approval()) == ("stale", None)


def test_pending():
    assert resolve([A, M], {"status": "pending"}) == ("review", None)


def test_correction():
    rule = approval() | {
        "preferred_feed": "",
        "corrected_lon": "19.88",
        "corrected_lat": "50.12",
    }
    assert resolve([A, T], rule) == ("corrected", (*A[:4], 19.88, 50.12))


def test_missing_evidence():
    with pytest.raises(ValueError, match="evidence"):
        resolve([A, T], approval() | {"source_url": ""})
