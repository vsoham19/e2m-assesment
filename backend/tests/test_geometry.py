from app.geometry import net_pixel_areas, region_mask


def rect(x0, y0, x1, y1):
    return [
        {"x": x0, "y": y0},
        {"x": x1, "y": y0},
        {"x": x1, "y": y1},
        {"x": x0, "y": y1},
    ]


def region(region_id, region_type, points):
    return {"id": region_id, "type": region_type, "points": points}


def test_rectangle_mask_counts_exact_pixels():
    assert int(region_mask((800, 1200), rect(100, 100, 1100, 700)).sum()) == 1000 * 600
    assert int(region_mask((800, 1200), rect(0, 0, 1000, 600)).sum()) == 1000 * 600


def test_mask_clips_to_image_bounds():
    assert int(region_mask((50, 80), rect(0, 0, 80, 50)).sum()) == 80 * 50


def test_triangle_mask_is_close_to_half_rectangle():
    triangle = [{"x": 0, "y": 0}, {"x": 200, "y": 0}, {"x": 0, "y": 200}]

    count = int(region_mask((300, 300), triangle).sum())

    assert abs(count - 20000) <= 400


def test_net_pixel_areas_subtract_window_and_door_from_wall_only():
    wall = region("wall", "wall", rect(0, 0, 1000, 600))
    window = region("window", "window", rect(100, 100, 400, 300))
    door = region("door", "door", rect(600, 300, 700, 600))

    areas = net_pixel_areas((700, 1200), [wall, window, door])

    assert areas["wall"] == 1000 * 600 - 300 * 200 - 100 * 300
    assert areas["window"] == 300 * 200
    assert areas["door"] == 100 * 300


def test_window_outside_wall_does_not_reduce_it():
    wall = region("wall", "wall", rect(0, 0, 500, 500))
    window = region("window", "window", rect(600, 100, 800, 300))

    areas = net_pixel_areas((700, 1000), [wall, window])

    assert areas["wall"] == 500 * 500
    assert areas["window"] == 200 * 200


def test_all_non_wall_region_types_are_cut_out_of_wall():
    non_wall_types = (
        "window",
        "door",
        "gate",
        "balcony",
        "pillar",
        "parapet",
        "roof_edge",
        "other",
    )
    wall = region("wall", "wall", rect(0, 0, 1000, 600))
    pieces = [
        region(region_type, region_type, rect(20 + index * 100, 100, 90 + index * 100, 300))
        for index, region_type in enumerate(non_wall_types)
    ]

    areas = net_pixel_areas((700, 1200), [wall, *pieces])

    assert areas["wall"] == 1000 * 600 - len(non_wall_types) * 70 * 200
    for piece in pieces:
        assert areas[piece["id"]] == 70 * 200


def test_gate_inside_wall_reduces_wall_by_gate_pixel_count():
    wall = region("wall", "wall", rect(0, 0, 500, 400))
    gate = region("gate", "gate", rect(150, 100, 300, 350))

    areas = net_pixel_areas((500, 600), [wall, gate])

    assert areas["gate"] == 150 * 250
    assert areas["wall"] == 500 * 400 - 150 * 250


def test_later_wall_wins_overlap_with_earlier_wall():
    wall = region("wall-one", "wall", rect(0, 0, 500, 500))
    other_wall = region("wall-two", "wall", rect(200, 200, 600, 500))

    areas = net_pixel_areas((600, 700), [wall, other_wall])

    # Overlap is 300 x 300 and belongs to the wall created later.
    assert areas["wall-one"] == 500 * 500 - 300 * 300
    assert areas["wall-two"] == 400 * 300


def test_later_non_wall_region_hides_earlier_one_in_overlap_areas():
    door = region("door", "door", rect(100, 100, 300, 400))
    gate = region("gate", "gate", rect(200, 200, 350, 350))

    areas = net_pixel_areas((500, 500), [door, gate])

    # Overlap is 100 x 150 and belongs to the later gate.
    assert areas["door"] == 200 * 300 - 100 * 150
    assert areas["gate"] == 150 * 150


def test_non_wall_region_still_cuts_wall_regardless_of_creation_order():
    gate = region("gate", "gate", rect(100, 100, 250, 300))
    wall = region("wall", "wall", rect(0, 0, 400, 400))

    areas = net_pixel_areas((500, 500), [gate, wall])

    assert areas["gate"] == 150 * 200
    assert areas["wall"] == 400 * 400 - 150 * 200


def test_later_wall_cannot_take_overlap_from_earlier_non_wall():
    door = region("door", "door", rect(100, 100, 300, 300))
    wall = region("wall", "wall", rect(50, 50, 350, 350))

    areas = net_pixel_areas((400, 400), [door, wall])

    assert areas["door"] == 200 * 200
    assert areas["wall"] == 300 * 300 - 200 * 200


def test_latest_of_three_overlapping_non_wall_regions_wins():
    door = region("door", "door", rect(0, 0, 200, 200))
    gate = region("gate", "gate", rect(100, 0, 300, 200))
    window = region("window", "window", rect(150, 50, 350, 150))

    areas = net_pixel_areas((400, 400), [door, gate, window])

    # door keeps x 0..100 (100x200); gate keeps x 100..150 plus x 200..300
    # except the window band; window keeps its full 200x100 mask.
    assert areas["window"] == 200 * 100
    assert areas["door"] == 100 * 200
    gate_mask_count = 0
    for x in range(100, 300):
        for y in range(0, 200):
            if 150 <= x < 350 and 50 <= y < 150:
                continue
            gate_mask_count += 1
    assert areas["gate"] == gate_mask_count
