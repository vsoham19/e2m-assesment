import cv2
import numpy as np
import pytest

from app.geometry import net_pixel_areas, region_mask
from app.materials import hex_to_lab, generate_textures, get_material
from app.render import DesignError, render_design, validate_assignments

WALL_POINTS = [(20, 20), (140, 20), (140, 100), (20, 100)]
INNER_WALL_POINTS = [(10, 10), (150, 10), (150, 110), (10, 110)]
WINDOW_POINTS = [(50, 40), (100, 40), (100, 90), (50, 90)]
GATE_POINTS = [(80, 40), (130, 40), (130, 100), (80, 100)]


@pytest.fixture(scope="module")
def textures_dir(tmp_path_factory):
    directory = tmp_path_factory.mktemp("textures")
    generate_textures(directory)
    return directory


def make_photo(width=160, height=120):
    ys, xs = np.mgrid[0:height, 0:width].astype(np.float32)
    blue = 70 + 90 * xs / (width - 1)
    green = 60 + 110 * ys / (height - 1)
    red = 80 + 80 * (xs + ys) / (width + height - 2)
    return np.clip(np.dstack([blue, green, red]), 0, 255).astype(np.uint8)


def make_region(region_id, region_type, points):
    return {
        "id": region_id,
        "type": region_type,
        "points": [{"x": x, "y": y} for x, y in points],
    }


def polygon_mask(shape, points):
    return region_mask(shape, [{"x": x, "y": y} for x, y in points])


def lightness(bgr_image):
    lab = cv2.cvtColor(bgr_image.astype(np.float32) / 255.0, cv2.COLOR_BGR2LAB)
    return lab[..., 0]


@pytest.fixture()
def photo():
    return make_photo()


def test_paint_outside_mask_is_exactly_unchanged_and_inside_changes(photo, textures_dir):
    region = make_region("wall-1", "wall", WALL_POINTS)
    inside = polygon_mask(photo.shape, WALL_POINTS)

    output = render_design(photo, [region], {"wall-1": "paint_sage"}, textures_dir)

    assert output.shape == photo.shape
    assert output.dtype == np.uint8
    assert np.array_equal(output[~inside], photo[~inside])
    assert not np.array_equal(output[inside], photo[inside])
    difference = np.abs(output.astype(np.int16) - photo.astype(np.int16))
    assert difference[inside].max() > 10


def test_texture_outside_mask_is_exactly_unchanged_and_inside_changes(photo, textures_dir):
    region = make_region("wall-1", "wall", WALL_POINTS)
    inside = polygon_mask(photo.shape, WALL_POINTS)

    output = render_design(photo, [region], {"wall-1": "texture_stone"}, textures_dir)

    assert np.array_equal(output[~inside], photo[~inside])
    assert not np.array_equal(output[inside], photo[inside])


@pytest.mark.parametrize("material_id", ["paint_blue_grey", "texture_stone", "texture_wood"])
def test_same_input_gives_same_output(photo, textures_dir, material_id):
    region = make_region("wall-1", "wall", WALL_POINTS)

    first = render_design(photo, [region], {"wall-1": material_id}, textures_dir)
    second = render_design(photo, [region], {"wall-1": material_id}, textures_dir)

    assert np.array_equal(first, second)


@pytest.mark.parametrize("material_id", ["paint_warm_white", "paint_charcoal"])
def test_painted_lightness_follows_original(photo, textures_dir, material_id):
    region = make_region("wall-1", "wall", WALL_POINTS)
    inside = polygon_mask(photo.shape, WALL_POINTS)

    output = render_design(photo, [region], {"wall-1": material_id}, textures_dir)

    original_lightness = lightness(photo)[inside]
    rendered_lightness = lightness(output)[inside]
    correlation = np.corrcoef(original_lightness, rendered_lightness)[0, 1]

    assert correlation > 0.9
    assert np.abs(rendered_lightness - original_lightness).mean() < 1.0


def test_texture_preserves_photo_shading(photo, textures_dir):
    region = make_region("wall-1", "wall", WALL_POINTS)
    deep_inside = polygon_mask(photo.shape, [(30, 30), (130, 30), (130, 90), (30, 90)])

    output = render_design(photo, [region], {"wall-1": "texture_stone"}, textures_dir)

    def shading(image):
        lightness_map = lightness(image)
        return cv2.GaussianBlur(lightness_map, (0, 0), sigmaX=6.0, sigmaY=6.0)

    correlation = np.corrcoef(
        shading(photo)[deep_inside], shading(output)[deep_inside]
    )[0, 1]
    pixel_correlation = np.corrcoef(
        lightness(photo)[deep_inside], lightness(output)[deep_inside]
    )[0, 1]

    assert correlation > 0.85
    assert pixel_correlation > 0.6
    assert np.abs(lightness(output)[deep_inside] - lightness(photo)[deep_inside]).mean() > 1.0


def test_paint_sets_target_hue_while_keeping_lightness(photo, textures_dir):
    region = make_region("wall-1", "wall", WALL_POINTS)
    inside = polygon_mask(photo.shape, WALL_POINTS)
    material = get_material("paint_terracotta")
    _, target_a, target_b = hex_to_lab(material["hex"])

    output = render_design(photo, [region], {"wall-1": "paint_terracotta"}, textures_dir)

    rendered_lab = cv2.cvtColor(output.astype(np.float32) / 255.0, cv2.COLOR_BGR2LAB)
    deep_inside = polygon_mask(photo.shape, [(30, 30), (130, 30), (130, 90), (30, 90)])
    assert np.abs(rendered_lab[..., 1][deep_inside] - target_a).mean() < 2.0
    assert np.abs(rendered_lab[..., 2][deep_inside] - target_b).mean() < 2.0

    original_lightness = lightness(photo)[inside]
    rendered_lightness = lightness(output)[inside]
    assert np.abs(rendered_lightness - original_lightness).mean() < 1.0


@pytest.mark.parametrize("material_id", ["paint_terracotta", "texture_tile"])
def test_window_inside_wall_stays_unpainted(photo, textures_dir, material_id):
    regions = [
        make_region("wall-1", "wall", INNER_WALL_POINTS),
        make_region("window-1", "window", WINDOW_POINTS),
    ]
    window_mask = polygon_mask(photo.shape, WINDOW_POINTS)
    wall_only = polygon_mask(photo.shape, INNER_WALL_POINTS) & ~window_mask

    output = render_design(photo, regions, {"wall-1": material_id}, textures_dir)

    assert np.array_equal(output[window_mask], photo[window_mask])
    assert not np.array_equal(output[wall_only], photo[wall_only])


@pytest.mark.parametrize("material_id", ["paint_terracotta", "texture_tile"])
def test_gate_inside_wall_stays_unpainted(photo, textures_dir, material_id):
    regions = [
        make_region("wall-1", "wall", INNER_WALL_POINTS),
        make_region("gate-1", "gate", GATE_POINTS),
    ]
    gate_mask = polygon_mask(photo.shape, GATE_POINTS)
    effective_wall = polygon_mask(photo.shape, INNER_WALL_POINTS) & ~gate_mask

    output = render_design(photo, regions, {"wall-1": material_id}, textures_dir)

    assert np.array_equal(output[gate_mask], photo[gate_mask])
    assert not np.array_equal(output[effective_wall], photo[effective_wall])
    changed = np.any(output != photo, axis=2)
    assert not (changed & ~effective_wall).any()


def test_gate_with_its_own_material_is_painted(photo, textures_dir):
    regions = [
        make_region("wall-1", "wall", INNER_WALL_POINTS),
        make_region("gate-1", "gate", GATE_POINTS),
    ]
    gate_mask = polygon_mask(photo.shape, GATE_POINTS)
    effective_wall = polygon_mask(photo.shape, INNER_WALL_POINTS) & ~gate_mask

    output = render_design(
        photo,
        regions,
        {"wall-1": "paint_warm_white", "gate-1": "paint_blue_grey"},
        textures_dir,
    )

    assert not np.array_equal(output[gate_mask], photo[gate_mask])
    assert not np.array_equal(output[effective_wall], photo[effective_wall])
    changed = np.any(output != photo, axis=2)
    assert not (changed & ~(effective_wall | gate_mask)).any()


DOOR_POINTS = [(20, 15), (90, 15), (90, 105), (20, 105)]
GATE_POINTS = [(60, 40), (120, 40), (120, 100), (60, 100)]


def _lab_mean(image, mask):
    lab = cv2.cvtColor(image.astype(np.float32) / 255.0, cv2.COLOR_BGR2LAB)
    return float(lab[..., 1][mask].mean()), float(lab[..., 2][mask].mean())


def _assert_colour(image, mask, material_id):
    target_a, target_b = hex_to_lab(get_material(material_id)["hex"])[1:]
    mean_a, mean_b = _lab_mean(image, mask)
    assert abs(mean_a - target_a) < 1.5, f"a {mean_a} vs {target_a}"
    assert abs(mean_b - target_b) < 1.5, f"b {mean_b} vs {target_b}"


def test_later_region_hides_overlap_of_earlier_region_in_render(photo, textures_dir):
    door = make_region("door-1", "door", DOOR_POINTS)
    gate = make_region("gate-1", "gate", GATE_POINTS)
    assignments = {"door-1": "paint_terracotta", "gate-1": "paint_blue_grey"}
    overlap = polygon_mask(photo.shape, [(64, 44), (86, 44), (86, 96), (64, 96)])
    gate_only = polygon_mask(photo.shape, [(96, 50), (114, 50), (114, 90), (96, 90)])
    door_only = polygon_mask(photo.shape, [(30, 25), (50, 25), (50, 95), (30, 95)])

    gate_later = render_design(photo, [door, gate], assignments, textures_dir)
    door_later = render_design(photo, [gate, door], assignments, textures_dir)

    _assert_colour(gate_later, overlap, "paint_blue_grey")
    _assert_colour(gate_later, gate_only, "paint_blue_grey")
    _assert_colour(gate_later, door_only, "paint_terracotta")

    _assert_colour(door_later, overlap, "paint_terracotta")
    _assert_colour(door_later, door_only, "paint_terracotta")
    _assert_colour(door_later, gate_only, "paint_blue_grey")


def test_later_unassigned_region_keeps_overlap_unpainted_and_hides_earlier_paint(
    photo, textures_dir
):
    door = make_region("door-1", "door", DOOR_POINTS)
    gate = make_region("gate-1", "gate", GATE_POINTS)
    gate_mask = polygon_mask(photo.shape, GATE_POINTS)
    door_only = polygon_mask(photo.shape, [(30, 25), (50, 25), (50, 95), (30, 95)])

    output = render_design(
        photo, [door, gate], {"door-1": "paint_blue_grey"}, textures_dir
    )

    assert np.array_equal(output[gate_mask], photo[gate_mask])
    assert not np.array_equal(output[door_only], photo[door_only])
    changed = np.any(output != photo, axis=2)
    door_effective = polygon_mask(photo.shape, DOOR_POINTS) & ~gate_mask
    assert not (changed & ~door_effective).any()
    assert int(changed.sum()) <= net_pixel_areas(photo.shape, [door, gate])["door-1"]


def test_render_cutout_uses_shared_net_pixel_areas(photo, textures_dir):
    regions = [
        make_region("wall-1", "wall", INNER_WALL_POINTS),
        make_region("gate-1", "gate", GATE_POINTS),
        make_region("window-1", "window", WINDOW_POINTS),
    ]
    effective_wall = polygon_mask(photo.shape, INNER_WALL_POINTS) & ~polygon_mask(
        photo.shape, GATE_POINTS
    ) & ~polygon_mask(photo.shape, WINDOW_POINTS)

    output = render_design(photo, regions, {"wall-1": "paint_terracotta"}, textures_dir)

    changed = np.any(output != photo, axis=2)
    assert int(changed.sum()) <= net_pixel_areas(photo.shape, regions)["wall-1"]
    assert not (changed & ~effective_wall).any()
    assert np.array_equal(output[polygon_mask(photo.shape, GATE_POINTS)], photo[polygon_mask(photo.shape, GATE_POINTS)])
    assert np.array_equal(output[polygon_mask(photo.shape, WINDOW_POINTS)], photo[polygon_mask(photo.shape, WINDOW_POINTS)])


def test_window_with_its_own_material_is_painted(photo, textures_dir):
    regions = [
        make_region("wall-1", "wall", INNER_WALL_POINTS),
        make_region("window-1", "window", WINDOW_POINTS),
    ]
    window_mask = polygon_mask(photo.shape, WINDOW_POINTS)
    wall_only = polygon_mask(photo.shape, INNER_WALL_POINTS) & ~window_mask

    output = render_design(
        photo,
        regions,
        {"wall-1": "paint_warm_white", "window-1": "paint_blue_grey"},
        textures_dir,
    )

    assert not np.array_equal(output[window_mask], photo[window_mask])
    assert not np.array_equal(output[wall_only], photo[wall_only])


def test_mask_edges_are_feathered_inwards(textures_dir):
    uniform_photo = np.full((60, 80, 3), 128, dtype=np.uint8)
    region = make_region("wall-1", "wall", [(10, 10), (70, 10), (70, 50), (10, 50)])

    output = render_design(uniform_photo, [region], {"wall-1": "paint_terracotta"}, textures_dir)

    assert np.array_equal(output[30, 9], uniform_photo[30, 9])
    assert not np.array_equal(output[30, 10], uniform_photo[30, 10])
    assert not np.array_equal(output[30, 10], output[30, 30])
    assert np.array_equal(output[30, 30], output[30, 20])


def test_validate_assignments_rejects_unknown_material_and_region():
    regions = [make_region("wall-1", "wall", WALL_POINTS)]

    with pytest.raises(DesignError, match="Unknown material id"):
        validate_assignments([{"region_id": "wall-1", "material_id": "nope"}], regions)
    with pytest.raises(DesignError, match="Unknown region id"):
        validate_assignments([{"region_id": "nope", "material_id": "paint_sage"}], regions)
    with pytest.raises(DesignError, match="one material"):
        validate_assignments(
            [
                {"region_id": "wall-1", "material_id": "paint_sage"},
                {"region_id": "wall-1", "material_id": "paint_sand"},
            ],
            regions,
        )


def test_validate_assignments_resolves_valid_design():
    regions = [make_region("wall-1", "wall", WALL_POINTS)]

    resolved = validate_assignments(
        [{"region_id": "wall-1", "material_id": "texture_stone"}], regions
    )

    assert resolved == {"wall-1": "texture_stone"}
