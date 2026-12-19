import json
import re

import pytest

from app import materials as materials_module
from app.assistant import (
    MAX_ASSISTANT_INPUT_CHARS,
    MAX_UNMATCHED_CHARS,
    PROMPT_VERSION,
    WARNING_UNKNOWN_MATERIAL,
    WARNING_UNKNOWN_REGION,
    AssistantParseError,
    build_user_message,
    get_prompt,
    parse_and_validate_assistant_reply,
    parse_assistant_reply,
    validate_assistant_reply,
    validate_user_text,
)
from app.materials import (
    CUSTOM_PAINT_ID,
    MATERIALS,
    allowed_region_types,
    normalize_hex_color,
    resolve_material_reference,
)
from app.render import DesignError, validate_assignments

# Photo is 1600 x 900. Creation order: wall, boundary wall, gate, window.
REGIONS = [
    {"id": "wall-1", "type": "wall", "points": [{"x": 60, "y": 60}, {"x": 700, "y": 60}, {"x": 700, "y": 300}, {"x": 60, "y": 300}]},
    {"id": "wall-boundary", "type": "wall", "points": [{"x": 0, "y": 600}, {"x": 700, "y": 600}, {"x": 700, "y": 900}, {"x": 0, "y": 900}]},
    {"id": "gate-1", "type": "gate", "points": [{"x": 750, "y": 560}, {"x": 950, "y": 560}, {"x": 950, "y": 860}, {"x": 750, "y": 860}]},
    {"id": "window-1", "type": "window", "points": [{"x": 800, "y": 150}, {"x": 950, "y": 150}, {"x": 950, "y": 270}, {"x": 800, "y": 270}]},
]
PHOTO_WIDTH, PHOTO_HEIGHT = 1600, 900
SENTENCE = "warm white walls, charcoal gate, stone tiles on the boundary wall"


def reply_content(assignments, unmatched=None):
    return json.dumps({"assignments": assignments, "unmatched": unmatched or []})


def test_prompt_file_is_versioned_and_describes_positions_aliases_custom_colour_and_reasons():
    prompt = get_prompt()
    flat = " ".join(prompt.split())

    assert prompt.startswith("# design_assistant prompt — version: 2")
    assert PROMPT_VERSION == "design_assistant-v2"
    assert '"assignments"' in prompt and '"unmatched"' in prompt
    assert "region_id" in prompt and "material_id" in prompt
    assert "compact JSON only" in flat
    assert "at most one assignment per region" in flat
    assert "Never compute or output areas, prices, costs, measurements or pixel values" in flat
    assert "Never invent region ids or material ids" in flat
    assert "bottom third is usually the boundary wall" in flat
    assert "aliases" in flat
    assert "allowed on" in flat
    assert "paint_custom" in flat
    assert "#RRGGBB" in flat
    assert "short reason" in flat


def test_build_user_message_has_position_labels_aliases_and_no_measurements():
    message = build_user_message(SENTENCE, REGIONS, PHOTO_WIDTH, PHOTO_HEIGHT)

    assert SENTENCE in message
    assert "- wall-1: Wall 1 (wall, top, left, medium)" in message
    assert "- wall-boundary: Wall 2 (wall, bottom, left, large)" in message
    assert "- gate-1: Gate 1 (gate, bottom, centre, medium)" in message
    assert "- window-1: Window 1 (window, top, centre, small)" in message

    for material in MATERIALS:
        row = json.dumps(
            {
                "id": material["id"],
                "name": material["name"],
                "category": material["category"],
                "aliases": list(material["aliases"]),
                "allowed_on": sorted(allowed_region_types(material["id"])),
            },
            ensure_ascii=False,
        )
        assert row in message
    ivory_row = next(line for line in message.splitlines() if '"paint_ivory"' in line)
    assert "cream" in ivory_row and "off-white" in ivory_row
    stone_row = next(line for line in message.splitlines() if '"texture_stone"' in line)
    assert "window" not in stone_row

    # No pixel coordinates, areas or measurements are sent.
    assert '"points"' not in message and '"bbox"' not in message
    assert '"x"' not in message and '"y"' not in message
    assert "px" not in message.lower()
    assert "sq ft" not in message and "m2" not in message and "m²" not in message
    assert re.search(r"\d+\.\d+", message) is None
    assert str(PHOTO_WIDTH) not in message and str(PHOTO_HEIGHT) not in message


def test_valid_reply_resolves_aliases_for_cream_walls_and_brick_boundary_wall():
    content = reply_content(
        [
            {"region_id": "wall-boundary", "material_id": "brick"},
            {"region_id": "wall-1", "material_id": "cream"},
        ]
    )

    result = parse_and_validate_assistant_reply(content, REGIONS)

    assert result == {
        "assignments": [
            {"region_id": "wall-boundary", "material_id": "texture_brick"},
            {"region_id": "wall-1", "material_id": "paint_ivory"},
        ],
        "warnings": [],
        "unmatched": [],
    }
    assert set(result) == {"assignments", "warnings", "unmatched"}


def test_alias_name_and_id_resolution():
    assert resolve_material_reference("paint_ivory")["id"] == "paint_ivory"
    assert resolve_material_reference("Ivory")["id"] == "paint_ivory"
    assert resolve_material_reference("  cream  ")["id"] == "paint_ivory"
    assert resolve_material_reference("off-white")["id"] == "paint_ivory"
    assert resolve_material_reference("brick")["id"] == "texture_brick"
    assert resolve_material_reference("Bricks")["id"] == "texture_brick"
    assert resolve_material_reference("tiles")["id"] == "texture_tile"
    assert resolve_material_reference("slate")["id"] == "texture_slate"
    assert resolve_material_reference("concrete")["id"] == "texture_concrete"
    assert resolve_material_reference("mustard")["id"] == "paint_mustard"
    assert resolve_material_reference("custom colour")["id"] == CUSTOM_PAINT_ID
    assert resolve_material_reference("unobtainium") is None
    assert resolve_material_reference("") is None
    assert resolve_material_reference(42) is None


def test_hex_colour_validation():
    assert normalize_hex_color("#A1B2C3") == "#a1b2c3"
    assert normalize_hex_color("  #00ff7f ") == "#00ff7f"
    for bad in ("#abc", "a1b2c3", "#1234567", "#GGGGGG", "#12345g", "red", 123, None, ["#a1b2c3"]):
        assert normalize_hex_color(bad) is None


def test_first_json_object_is_parsed_from_prose_and_code_fences():
    prose = (
        'Sure! Here is the JSON object:\n'
        + reply_content([{"region_id": "wall-1", "material_id": "paint_sage"}], ["x"])
        + "\nHope this helps."
    )
    fenced = "```json\n" + reply_content([], ["nothing"]) + "\n```"
    leading_bad_braces = 'note {not json} then ' + reply_content([], ["ok"])

    assert parse_and_validate_assistant_reply(prose, REGIONS)["assignments"] == [
        {"region_id": "wall-1", "material_id": "paint_sage"}
    ]
    assert parse_assistant_reply(fenced).unmatched == ["nothing"]
    assert parse_and_validate_assistant_reply(leading_bad_braces, REGIONS)["unmatched"] == ["ok"]


def test_unknown_region_material_and_duplicate_show_friendly_warnings_without_raw_ids():
    content = reply_content(
        [
            {"region_id": "ghost-region", "material_id": "paint_sage"},
            {"region_id": "wall-1", "material_id": "paint_neon"},
            {"region_id": "gate-1", "material_id": "paint_charcoal"},
            {"region_id": "gate-1", "material_id": "paint_sand"},
        ]
    )

    result = parse_and_validate_assistant_reply(content, REGIONS)

    assert result["assignments"] == [{"region_id": "gate-1", "material_id": "paint_charcoal"}]
    assert result["warnings"] == [
        WARNING_UNKNOWN_REGION,
        WARNING_UNKNOWN_MATERIAL,
        "Not applied: Sandstone Beige for Gate 1",
    ]
    blob = json.dumps(result)
    assert "ghost-region" not in blob
    assert "paint_neon" not in blob
    assert "ghost-region" not in result["warnings"][0]
    assert "paint_neon" not in result["warnings"][1]


def test_material_rules_are_enforced_with_region_display_names():
    content = reply_content(
        [
            {"region_id": "window-1", "material_id": "texture_stone"},
            {"region_id": "window-1", "material_id": "paint_sage"},
            {"region_id": "wall-1", "material_id": "texture_wood"},
            {"region_id": "gate-1", "material_id": "texture_brick"},
            {"region_id": "wall-1", "material_id": "texture_brick"},
            {"region_id": "gate-1", "material_id": "paint_sage"},
        ]
    )

    result = parse_and_validate_assistant_reply(content, REGIONS)

    assert result["assignments"] == [
        {"region_id": "wall-1", "material_id": "texture_brick"},
        {"region_id": "gate-1", "material_id": "paint_sage"},
    ]
    assert result["warnings"] == [
        "Not applied: Stone Cladding is not allowed on Window 1 (window).",
        "Not applied: Sage Green is not allowed on Window 1 (window).",
        "Not applied: Wood Panels is not allowed on Wall 1 (wall).",
        "Not applied: Brick is not allowed on Gate 1 (gate).",
    ]


def test_custom_colour_hex_rules_for_assistant_replies():
    content = reply_content(
        [
            {"region_id": "wall-1", "material_id": "paint_custom", "color": "#A1B2C3"},
            {"region_id": "wall-boundary", "material_id": "paint_custom", "color": "#12345"},
            {"region_id": "gate-1", "material_id": "paint_custom"},
            {"region_id": "window-1", "material_id": "paint_custom", "color": "#a1b2c3"},
        ]
    )

    result = parse_and_validate_assistant_reply(content, REGIONS)

    assert result["assignments"] == [
        {"region_id": "wall-1", "material_id": "paint_custom", "color": "#a1b2c3"}
    ]
    assert result["warnings"] == [
        "Not applied: invalid colour for Wall 2; only #RRGGBB hex values are allowed.",
        "Not applied: custom colour for Gate 1 needs a #RRGGBB hex value.",
        "Not applied: Custom colour is not allowed on Window 1 (window).",
    ]


def test_fixed_paint_ignores_valid_stray_hex_but_drops_invalid_hex():
    content = reply_content(
        [
            {"region_id": "wall-1", "material_id": "paint_sage", "color": "#A1B2C3"},
            {"region_id": "wall-boundary", "material_id": "paint_sage", "color": "greenish"},
        ]
    )

    result = parse_and_validate_assistant_reply(content, REGIONS)

    assert result["assignments"] == [{"region_id": "wall-1", "material_id": "paint_sage"}]
    assert result["warnings"] == [
        "Not applied: invalid colour for Wall 2; only #RRGGBB hex values are allowed."
    ]


def test_shared_material_region_rule_is_used_by_assistant_and_design_validator(monkeypatch):
    monkeypatch.setattr(
        materials_module,
        "MATERIAL_REGION_RULES",
        {"paint_sage": frozenset({"wall"})},
    )
    content = reply_content(
        [
            {"region_id": "gate-1", "material_id": "paint_sage"},
            {"region_id": "wall-1", "material_id": "paint_sage"},
        ]
    )

    result = parse_and_validate_assistant_reply(content, REGIONS)

    assert result["assignments"] == [{"region_id": "wall-1", "material_id": "paint_sage"}]
    assert result["warnings"] == [
        "Not applied: Sage Green is not allowed on Gate 1 (gate)."
    ]

    with pytest.raises(DesignError, match="not allowed"):
        validate_assignments([{"region_id": "gate-1", "material_id": "paint_sage"}], REGIONS)
    assert validate_assignments(
        [{"region_id": "wall-1", "material_id": "paint_sage"}], REGIONS
    ) == {"wall-1": "paint_sage"}


def test_reply_extra_fields_and_numbers_are_ignored():
    content = json.dumps(
        {
            "assignments": [
                {
                    "region_id": "wall-1",
                    "material_id": "paint_sage",
                    "area_m2": 12.5,
                    "price": 900,
                    "pixels": 42000,
                }
            ],
            "unmatched": ["some words"],
            "totals": {"cost": 9999, "area_sqft": 130.5},
        }
    )

    result = parse_and_validate_assistant_reply(content, REGIONS)

    assert result == {
        "assignments": [{"region_id": "wall-1", "material_id": "paint_sage"}],
        "warnings": [],
        "unmatched": ["some words"],
    }

    def assert_only_strings(value):
        if isinstance(value, dict):
            for item in value.values():
                assert_only_strings(item)
        elif isinstance(value, list):
            for item in value:
                assert_only_strings(item)
        else:
            assert isinstance(value, str)

    assert_only_strings(result)
    blob = json.dumps(result).lower()
    for forbidden in ("area", "price", "pixel", "cost", "total", "12.5", "900", "42000"):
        assert forbidden not in blob


@pytest.mark.parametrize(
    "content",
    [
        "",
        "   ",
        "not json at all",
        "[1, 2, 3]",
        "null",
        '{"assignments": "nope"}',
        '{"assignments": [{"region_id": "wall-1"}]}',
        '{"assignments": [{"region_id": 7, "material_id": "paint_sage"}]}',
        '{"unmatched": [42]}',
        '{"assignments": [{"region_id": "wall-1", "material_id": "paint_sage"',
    ],
)
def test_invalid_replies_raise_parse_error(content):
    with pytest.raises(AssistantParseError):
        parse_assistant_reply(content)


def test_unmatched_entries_are_cleaned_truncated_and_limited():
    entries = ["  lots   of\nspace  ", "", "x" * 400] + [f"item {index}" for index in range(20)]
    reply = parse_assistant_reply(reply_content([], entries))

    result = validate_assistant_reply(reply, REGIONS)

    assert result["unmatched"][0] == "lots of space"
    assert result["unmatched"][1] == "x" * MAX_UNMATCHED_CHARS
    assert len(result["unmatched"]) == 10


def test_validate_user_text_rules():
    assert validate_user_text("  warm white walls  ") == "warm white walls"
    assert len(validate_user_text("a" * MAX_ASSISTANT_INPUT_CHARS)) == 300

    with pytest.raises(ValueError, match="300"):
        validate_user_text("a" * (MAX_ASSISTANT_INPUT_CHARS + 1))
    with pytest.raises(ValueError):
        validate_user_text("   ")
    with pytest.raises(ValueError):
        validate_user_text(None)
