from pathlib import Path

import pytest

from app.cleanup import DEFAULT_PAINT_CLEANUP
from app.designs import (
    DEFAULT_DESIGN_NAME,
    DesignNameError,
    default_design_name,
    ensure_design_defaults,
    find_design,
    migrate_photo,
    new_design,
    render_file_path,
    render_relative_path,
    validate_design_name,
    validate_paint_cleanup,
)


def test_new_design_has_expected_shape_and_copies_assignments():
    assignments = [{"region_id": "r1", "material_id": "paint_sage"}]

    design = new_design("Front", assignments, created_at="2026-01-01T00:00:00+00:00")

    assert design["id"]
    assert design["name"] == "Front"
    assert design["assignments"] == assignments
    assert design["assignments"] is not assignments
    assert design["paint_cleanup"] == DEFAULT_PAINT_CLEANUP == 60
    assert design["render"] is None
    assert design["created_at"] == "2026-01-01T00:00:00+00:00"
    assert new_design("Bare", paint_cleanup=0)["paint_cleanup"] == 0
    assert new_design("Full", paint_cleanup=100)["paint_cleanup"] == 100


def test_validate_paint_cleanup_accepts_only_whole_percentages_0_to_100():
    assert validate_paint_cleanup(0) == 0
    assert validate_paint_cleanup(60) == 60
    assert validate_paint_cleanup(100) == 100
    for bad in (-1, 101, 60.5, "60", True, False, None):
        with pytest.raises(ValueError):
            validate_paint_cleanup(bad)


def test_ensure_design_defaults_backfills_paint_cleanup_without_touching_custom_values():
    photo = {
        "designs": [
            {"id": "a", "name": "Design 1", "assignments": [], "render": None},
            {"id": "b", "name": "Old custom", "assignments": [], "render": None, "paint_cleanup": 0},
        ]
    }

    assert ensure_design_defaults(photo) is True
    assert photo["designs"][0]["paint_cleanup"] == 60
    assert photo["designs"][1]["paint_cleanup"] == 0
    assert ensure_design_defaults(photo) is False


def test_migrate_photo_moves_legacy_design_and_render_into_designs():
    photo = {
        "id": "p1",
        "created_at": "2026-01-01T00:00:00+00:00",
        "design": [{"region_id": "r1", "material_id": "paint_sage"}],
        "render": {
            "updated_at": "2026-01-02T00:00:00+00:00",
            "duration_ms": 12.5,
            "input_hash": "abc",
        },
        "regions": [],
        "scale": None,
    }

    assert migrate_photo(photo) is True

    assert "design" not in photo
    assert "render" not in photo
    assert len(photo["designs"]) == 1
    design = photo["designs"][0]
    assert design["name"] == DEFAULT_DESIGN_NAME == "Design 1"
    assert design["assignments"] == [{"region_id": "r1", "material_id": "paint_sage"}]
    assert design["paint_cleanup"] == 60
    assert design["render"] == {
        "updated_at": "2026-01-02T00:00:00+00:00",
        "duration_ms": 12.5,
        "input_hash": "abc",
        "file": "renders/p1.jpg",
    }
    assert design["created_at"] == "2026-01-01T00:00:00+00:00"

    assert migrate_photo(photo) is False
    assert len(photo["designs"]) == 1


def test_migrate_photo_without_legacy_design_creates_empty_design_one():
    photo = {"id": "p2", "created_at": "2026-01-01T00:00:00+00:00"}

    assert migrate_photo(photo) is True

    design = photo["designs"][0]
    assert design["name"] == "Design 1"
    assert design["assignments"] == []
    assert design["render"] is None
    assert design["created_at"] == "2026-01-01T00:00:00+00:00"


def test_migration_keeps_existing_legacy_file_on_the_old_render_path():
    photo = {
        "id": "p1",
        "design": [],
        "render": {"updated_at": "2026-01-02T00:00:00+00:00", "duration_ms": 5.0},
    }

    migrate_photo(photo)

    design = photo["designs"][0]
    assert design["render"]["file"] == "renders/p1.jpg"
    assert render_file_path(Path("/storage"), "p1", design) == Path("/storage/renders/p1.jpg")


def test_default_design_name_picks_next_free_number():
    assert default_design_name([]) == "Design 1"
    assert default_design_name([{"name": "Design 1"}, {"name": "Design 2"}]) == "Design 3"
    assert default_design_name([{"name": "Design 1"}, {"name": "Design 3"}]) == "Design 4"
    assert default_design_name([{"name": "Front"}]) == "Design 2"


def test_validate_design_name_rules():
    designs = [{"id": "a", "name": "Design 1"}, {"id": "b", "name": "Front"}]

    assert validate_design_name("  Side view  ", designs) == "Side view"
    assert validate_design_name("Front", designs, ignore_design_id="b") == "Front"

    for bad_name in ("", "   ", "F" * 61, 123, None):
        with pytest.raises(DesignNameError):
            validate_design_name(bad_name, designs)

    with pytest.raises(DesignNameError, match="already exists"):
        validate_design_name(" front ", designs)


def test_find_design_and_render_paths():
    designs = [new_design("Design 1"), new_design("Design 2")]

    assert find_design({"designs": designs}, designs[1]["id"]) is designs[1]
    assert find_design({"designs": designs}, "missing") is None
    assert render_relative_path("p1", "d1") == "renders/p1/d1.jpg"
    assert render_file_path(Path("/storage"), "p1", {"id": "d1", "render": None}) == Path(
        "/storage/renders/p1/d1.jpg"
    )
