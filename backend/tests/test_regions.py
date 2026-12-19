import pytest

from app.regions import REGION_TYPES, RegionError, polygon_area, validate_region

RECTANGLE = [(0.0, 0.0), (100.0, 0.0), (100.0, 50.0), (0.0, 50.0)]


def test_rectangle_100_by_50_area_is_5000():
    assert polygon_area(RECTANGLE) == pytest.approx(5000)


def test_right_triangle_with_legs_30_and_40_area_is_600():
    triangle = [(0.0, 0.0), (30.0, 0.0), (0.0, 40.0)]

    assert polygon_area(triangle) == pytest.approx(600)


def test_reversed_point_order_gives_same_area():
    assert polygon_area(list(reversed(RECTANGLE))) == pytest.approx(5000)


def test_validation_returns_area_for_valid_polygon():
    area = validate_region("wall", [(10, 10), (110, 10), (110, 60), (10, 60)], 800, 600)

    assert area == pytest.approx(5000)


def test_validation_accepts_points_on_image_border():
    area = validate_region("roof_edge", [(0, 0), (800, 0), (800, 600)], 800, 600)

    assert area == pytest.approx(240000)


def test_all_region_types_are_valid():
    triangle = [(10, 10), (110, 10), (110, 60)]

    for region_type in REGION_TYPES:
        assert validate_region(region_type, triangle, 800, 600) == pytest.approx(2500)


def test_validation_rejects_invalid_type():
    with pytest.raises(RegionError, match="Invalid region type"):
        validate_region("chimney", [(10, 10), (110, 10), (110, 60)], 800, 600)


@pytest.mark.parametrize(
    "points",
    [
        [],
        [(10, 10)],
        [(10, 10), (110, 10)],
    ],
)
def test_validation_rejects_fewer_than_three_points(points):
    with pytest.raises(RegionError, match="at least 3 points"):
        validate_region("wall", points, 800, 600)


@pytest.mark.parametrize(
    "bad_point",
    [(-1, 10), (801, 10), (10, -1), (10, 601)],
)
def test_validation_rejects_points_outside_image(bad_point):
    points = [(10, 10), (110, 10), (110, 60), bad_point]

    with pytest.raises(RegionError, match="inside the image"):
        validate_region("wall", points, 800, 600)


@pytest.mark.parametrize(
    "bad_point",
    [(float("nan"), 10), (10, float("inf")), (10, float("-inf"))],
)
def test_validation_rejects_non_finite_points(bad_point):
    points = [(10, 10), bad_point, (110, 60)]

    with pytest.raises(RegionError, match="finite"):
        validate_region("wall", points, 800, 600)


def test_validation_rejects_zero_area_collinear_points():
    with pytest.raises(RegionError, match="non-zero area"):
        validate_region("wall", [(10, 10), (20, 20), (30, 30)], 800, 600)


def test_validation_rejects_duplicate_points_that_collapse_area():
    with pytest.raises(RegionError, match="non-zero area"):
        validate_region("wall", [(10, 10), (10, 10), (10, 10), (10, 10)], 800, 600)
