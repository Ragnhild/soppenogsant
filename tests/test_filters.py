"""Tests for the filters added to reach parity with artsobservasjoner.no.

The precision and red list semantics here were established by probing the live
API; the numbers quoted in the comments are what it returned for kantarell and
fungi in Nordland at the time.
"""

from argparse import Namespace
from datetime import date

import pytest

from soppenogsant.cli import _apply_season, _in_season, _redlist_status
from soppenogsant.client import ObservationFilter
from soppenogsant.models import Observation


def _obs(iso_date):
    return Observation(
        id="x", scientific_name="Cantharellus cibarius",
        date=date.fromisoformat(iso_date) if iso_date else None,
    )


class TestPrecision:
    """filter.precision is bucketed, not metres: 0 = exact, 1 = 0-10 m,
    2 = 10-100 m, 3 = 100-1000 m, 4 = over 1000 m."""

    @pytest.mark.parametrize("metres, buckets", [
        (10, ["0", "1"]),
        (100, ["0", "1", "2"]),
        (1000, ["0", "1", "2", "3"]),
    ])
    def test_metres_expand_to_buckets(self, metres, buckets):
        params = ObservationFilter(taxon_ids=[1], max_precision_m=metres).to_params()
        assert params["filter.precision"] == buckets

    def test_omitted_when_unset(self):
        params = ObservationFilter(taxon_ids=[1]).to_params()
        assert params["filter.precision"] is None

    def test_rejects_arbitrary_distances(self):
        with pytest.raises(ValueError, match="10, 100 or 1000"):
            ObservationFilter(taxon_ids=[1], max_precision_m=250).to_params()

    def test_counts_as_a_filter(self):
        assert not ObservationFilter(max_precision_m=100).is_empty()


class TestRedlist:
    def test_shorthands_expand(self):
        assert _redlist_status(["threatened"]) == ["CR", "EN", "VU"]
        assert _redlist_status(["redlisted"]) == ["CR", "EN", "VU", "NT", "DD"]

    def test_plain_categories_are_upcased(self):
        assert _redlist_status(["vu", "NT"]) == ["VU", "NT"]

    def test_reaches_the_query(self):
        params = ObservationFilter(taxon_ids=[1], redlist_status=["VU"]).to_params()
        assert params["filter.status"] == ["VU"]

    def test_empty_stays_empty(self):
        assert _redlist_status(None) == []


class TestSeason:
    def test_plain_range(self):
        assert _in_season(_obs("2024-08-15"), 8, 10)
        assert _in_season(_obs("2024-10-31"), 8, 10)
        assert not _in_season(_obs("2024-07-31"), 8, 10)
        assert not _in_season(_obs("2024-11-01"), 8, 10)

    def test_single_month(self):
        assert _in_season(_obs("2024-09-02"), 9, 9)
        assert not _in_season(_obs("2024-08-02"), 9, 9)

    def test_range_wrapping_new_year(self):
        assert _in_season(_obs("2024-12-20"), 11, 2)
        assert _in_season(_obs("2024-01-20"), 11, 2)
        assert not _in_season(_obs("2024-06-20"), 11, 2)

    def test_open_ended(self):
        assert _in_season(_obs("2024-12-01"), 8, None)
        assert not _in_season(_obs("2024-03-01"), 8, None)
        assert _in_season(_obs("2024-03-01"), None, 5)

    def test_no_season_keeps_everything(self):
        assert _in_season(_obs(None), None, None)

    def test_undated_records_drop_out_of_a_season(self):
        assert not _in_season(_obs(None), 8, 10)

    def test_apply_season_is_a_noop_without_months(self):
        rows = [_obs("2024-01-01"), _obs(None)]
        args = Namespace(from_month=None, to_month=None)
        assert _apply_season(rows, args) == rows

    def test_apply_season_filters(self):
        rows = [_obs("2024-08-05"), _obs("2024-02-05"), _obs("2024-09-30")]
        args = Namespace(from_month=8, to_month=9)
        assert [o.date.month for o in _apply_season(rows, args)] == [8, 9]
