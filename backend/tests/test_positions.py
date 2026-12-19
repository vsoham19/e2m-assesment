import pytest

from app.positions import (
    POSITION_LARGE_AREA_SHARE,
    POSITION_SMALL_AREA_SHARE,
    POSITION_THIRD_HIGH,
    POSITION_THIRD_LOW,
    position_hint,
    position_words,
)


def rect(x0, y0, x1, y1):
    return [
        {"x": x0, "y": y0},
        {"x": x1, "y": y0},
        {"x": x1, "y": y1},
        {"x": x0, "y": y1},
    ]


def region(points):
    return {"id": "region-1", "type": "wall", "points": points}


def test_threshold_constants_live_in_one_place():
    assert POSITION_THIRD_LOW == pytest.approx(1.0 / 3.0)
    assert POSITION_THIRD_HIGH == pytest.approx(2.0 / 3.0)
    assert POSITION_SMALL_AREA_SHARE == pytest.approx(0.02)
    assert POSITION_LARGE_AREA_SHARE == pytest.approx(0.12)


def test_left_bottom_wide_polygon_is_bottom_left_large():
    polygon = [
        {"x": 0, "y": 500},
        {"x": 900, "y": 650},
        {"x": 950, "y": 900},
        {"x": 0, "y": 900},
    ]

    hint = position_hint(region(polygon), 1600, 900)

    # Bounding-box centre (475, 700) -> left/bottom; area share ~0.207 -> large.
    assert hint == {"vertical": "bottom", "horizontal": "left", "size": "large"}
    assert position_words(hint) == "bottom, left, large"


def test_top_right_small_region_is_top_right_small():
    hint = position_hint(region(rect(1000, 40, 1100, 100)), 1200, 800)

    # Centre (1050, 70) -> right/top; area 6,000 / 960,000 = 0.00625 -> small.
    assert hint == {"vertical": "top", "horizontal": "right", "size": "small"}


def test_centre_third_region_is_middle_centre_medium():
    # Photo 300x300, region 200x200 at top-left: centre (100, 100) is exactly 1/3
    # of the photo in both axes, and area share 40,000/90,000 is large.
    low_edge = position_hint(region(rect(0, 0, 200, 200)), 300, 300)
    assert low_edge == {"vertical": "middle", "horizontal": "centre", "size": "large"}

    # Centre (200, 200) is exactly 2/3 of the photo: still middle/centre.
    high_edge = position_hint(region(rect(0, 0, 400, 400)), 300, 300)
    assert high_edge == {"vertical": "middle", "horizontal": "centre", "size": "large"}

    # Strictly inside the outer thirds: top-left and bottom-right.
    assert position_hint(region(rect(0, 0, 198, 198)), 300, 300) == {
        "vertical": "top",
        "horizontal": "left",
        "size": "large",
    }
    assert position_hint(region(rect(102, 102, 300, 300)), 300, 300) == {
        "vertical": "bottom",
        "horizontal": "right",
        "size": "large",
    }


def test_size_boundaries_are_medium_at_exact_thresholds():
    # Photo 1000x1000 (area 1,000,000 px2).
    exact_small = position_hint(region(rect(400, 450, 600, 550)), 1000, 1000)
    assert exact_small["size"] == "medium"  # 20,000 px2 = exactly 2 %

    below_small = position_hint(region(rect(400, 450, 599, 550)), 1000, 1000)
    assert below_small["size"] == "small"  # 19,900 px2 < 2 %

    exact_large = position_hint(region(rect(300, 350, 700, 650)), 1000, 1000)
    assert exact_large["size"] == "medium"  # 120,000 px2 = exactly 12 %

    above_large = position_hint(region(rect(300, 349, 700, 650)), 1000, 1000)
    assert above_large["size"] == "large"  # 120,400 px2 > 12 %

    for hint in (exact_small, below_small, exact_large, above_large):
        assert hint["vertical"] == "middle"
        assert hint["horizontal"] == "centre"


def test_missing_or_degenerate_points_default_safely():
    assert position_hint({"id": "r", "type": "wall"}, 1000, 1000) == {
        "vertical": "middle",
        "horizontal": "centre",
        "size": "small",
    }
    assert position_hint(region([]), 1000, 1000) == {
        "vertical": "middle",
        "horizontal": "centre",
        "size": "small",
    }
    two_points = position_hint(region([{"x": 10, "y": 10}, {"x": 20, "y": 20}]), 1000, 1000)
    assert two_points == {"vertical": "top", "horizontal": "left", "size": "small"}
    assert position_hint(region(rect(0, 0, 10, 10)), 0, 0)["size"] == "small"
