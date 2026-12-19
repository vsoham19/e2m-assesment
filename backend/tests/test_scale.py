import pytest

from app.scale import ScaleError, metres_per_pixel


def test_door_2_1m_and_points_420px_apart_gives_0_005_m_per_pixel():
    rate = metres_per_pixel((100.0, 200.0), (100.0, 620.0), 2.1)

    assert rate == pytest.approx(0.005)


def test_diagonal_distance_is_used():
    rate = metres_per_pixel((0.0, 0.0), (300.0, 400.0), 2.0)

    assert rate == pytest.approx(0.004)


def test_identical_points_are_rejected():
    with pytest.raises(ScaleError, match="must be different"):
        metres_per_pixel((250.0, 300.0), (250.0, 300.0), 2.1)


@pytest.mark.parametrize("height", [0, -2.1])
def test_non_positive_height_is_rejected(height):
    with pytest.raises(ScaleError, match="greater than 0"):
        metres_per_pixel((100.0, 200.0), (100.0, 620.0), height)


@pytest.mark.parametrize("height", [float("nan"), float("inf")])
def test_non_finite_height_is_rejected(height):
    with pytest.raises(ScaleError, match="finite"):
        metres_per_pixel((100.0, 200.0), (100.0, 620.0), height)
