from __future__ import annotations

from datetime import date, time

from app.domain.comparison import (
    clock_ranges_overlap,
    date_ranges_overlap,
    field_overlap_score,
    normalize_name,
    normalized_names_match,
    required_area_in_excluded,
    resource_claims_match,
    spatial_scopes_overlap,
    time_windows_overlap,
)
from app.schemas.requirement_analysis import (
    DayType,
    ResourceClaim,
    ResourceUsageMode,
    SpatialScope,
    TimeWindow,
)


class TestNormalizeName:
    def test_strips_whitespace_and_lowercases(self) -> None:
        assert normalize_name("  江北 CBD ") == "江北cbd"

    def test_strips_one_known_suffix(self) -> None:
        assert normalize_name("江北片区") == "江北"
        assert normalize_name("老城区域") == "老城"

    def test_does_not_strip_suffix_when_it_is_the_whole_name(self) -> None:
        assert normalize_name("片区") == "片区"

    def test_names_match_after_normalization(self) -> None:
        assert normalized_names_match("江北片区", "江北")
        assert not normalized_names_match("江北", "江南")
        assert not normalized_names_match(None, "江北")


class TestDateRanges:
    def test_unknown_when_one_side_has_no_dates(self) -> None:
        assert date_ranges_overlap(None, None, date(2026, 1, 1), date(2026, 2, 1)) is None

    def test_overlap_and_disjoint(self) -> None:
        assert (
            date_ranges_overlap(
                date(2026, 1, 1), date(2026, 6, 30), date(2026, 3, 1), date(2026, 4, 1)
            )
            is True
        )
        assert (
            date_ranges_overlap(
                date(2026, 1, 1), date(2026, 2, 1), date(2026, 3, 1), date(2026, 4, 1)
            )
            is False
        )

    def test_open_end_is_unbounded(self) -> None:
        assert date_ranges_overlap(date(2026, 1, 1), None, date(2030, 1, 1), None) is True


class TestClockRanges:
    def test_unknown_when_any_bound_missing(self) -> None:
        assert clock_ranges_overlap(time(8), None, time(9), time(10)) is None

    def test_plain_overlap(self) -> None:
        assert clock_ranges_overlap(time(8), time(12), time(11), time(13)) is True
        assert clock_ranges_overlap(time(8), time(9), time(9), time(10)) is False

    def test_cross_midnight_window(self) -> None:
        assert clock_ranges_overlap(time(22), time(2), time(1), time(3)) is True
        assert clock_ranges_overlap(time(22), time(2), time(10), time(12)) is False

    def test_equal_bounds_mean_full_day(self) -> None:
        assert clock_ranges_overlap(time(0), time(0), time(3), time(4)) is True


class TestTimeWindows:
    def test_none_windows_are_unknown(self) -> None:
        assert time_windows_overlap(None, TimeWindow()) is None

    def test_disjoint_dates_win_over_clock(self) -> None:
        left = TimeWindow(
            start_date=date(2026, 1, 1),
            end_date=date(2026, 1, 31),
            start_time=time(8),
            end_time=time(12),
        )
        right = TimeWindow(
            start_date=date(2026, 3, 1),
            end_date=date(2026, 3, 31),
            start_time=time(9),
            end_time=time(11),
        )
        assert time_windows_overlap(left, right) is False

    def test_disjoint_day_types_never_overlap(self) -> None:
        left = TimeWindow(day_types=frozenset({DayType.WEEKDAY}))
        right = TimeWindow(day_types=frozenset({DayType.WEEKEND}))
        assert time_windows_overlap(left, right) is False

    def test_clock_overlap_with_unknown_dates_is_true(self) -> None:
        left = TimeWindow(start_time=time(8), end_time=time(12))
        right = TimeWindow(start_time=time(11), end_time=time(13))
        assert time_windows_overlap(left, right) is True

    def test_empty_windows_are_unknown(self) -> None:
        assert time_windows_overlap(TimeWindow(), TimeWindow()) is None


class TestSpatialScopes:
    def test_empty_scope_is_unknown(self) -> None:
        scope = SpatialScope(region_codes=frozenset({"region-a"}))
        assert spatial_scopes_overlap(SpatialScope(), scope) is None

    def test_region_code_overlap(self) -> None:
        left = SpatialScope(region_codes=frozenset({"region-a"}))
        right = SpatialScope(region_codes=frozenset({"region-a", "region-b"}))
        assert spatial_scopes_overlap(left, right) is True

    def test_named_area_overlap_uses_normalization(self) -> None:
        left = SpatialScope(named_areas=frozenset({"江北片区"}))
        right = SpatialScope(named_areas=frozenset({"江北"}))
        assert spatial_scopes_overlap(left, right) is True

    def test_no_overlap(self) -> None:
        left = SpatialScope(named_areas=frozenset({"江北"}))
        right = SpatialScope(named_areas=frozenset({"江南"}))
        assert spatial_scopes_overlap(left, right) is False

    def test_same_area_reference_in_description_is_resolved(self) -> None:
        left = SpatialScope(
            region_codes=frozenset({"unknown"}),
            description="济南市某低空应用示范区域",
        )
        right = SpatialScope(
            region_codes=frozenset({"unknown"}),
            description="同一低空应用示范区域",
        )
        assert spatial_scopes_overlap(left, right) is True

    def test_unknown_region_codes_alone_do_not_overlap(self) -> None:
        left = SpatialScope(region_codes=frozenset({"unknown"}))
        right = SpatialScope(region_codes=frozenset({"unknown"}))
        assert spatial_scopes_overlap(left, right) is None

    def test_required_area_in_excluded(self) -> None:
        required = SpatialScope(named_areas=frozenset({"江北片区"}))
        excluding = SpatialScope(excluded_areas=frozenset({"江北"}))
        assert required_area_in_excluded(required, excluding) == frozenset({"江北片区"})
        assert required_area_in_excluded(excluding, required) == frozenset()


class TestResourceClaims:
    def test_missing_id_never_matches(self) -> None:
        left = ResourceClaim(resource_type="起降场", resource_id=None)
        right = ResourceClaim(resource_type="起降场", resource_id="site-01")
        assert resource_claims_match(left, right) is False

    def test_same_type_and_id_matches(self) -> None:
        left = ResourceClaim(
            resource_type="起降场",
            resource_id="site-01",
            usage_mode=ResourceUsageMode.EXCLUSIVE,
        )
        right = ResourceClaim(
            resource_type="起降场",
            resource_id="site-01",
            usage_mode=ResourceUsageMode.SHARED,
        )
        assert resource_claims_match(left, right) is True

    def test_different_type_does_not_match(self) -> None:
        left = ResourceClaim(resource_type="起降场", resource_id="x-01")
        right = ResourceClaim(resource_type="通信频段", resource_id="x-01")
        assert resource_claims_match(left, right) is False


class TestFieldOverlapScore:
    def test_empty_sets_score_zero(self) -> None:
        assert field_overlap_score(frozenset(), frozenset({"a"})) == 0.0

    def test_jaccard_score(self) -> None:
        left = frozenset({"a", "b", "c", "d"})
        right = frozenset({"a", "b", "c"})
        assert field_overlap_score(left, right) == 0.75
