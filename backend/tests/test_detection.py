import json

import pytest

from app.detection import (
    DUPLICATE_IOU_THRESHOLD,
    GRID_SIZE,
    LABEL_TO_REGION_TYPE,
    MIN_BOX_HEIGHT_PX,
    MIN_BOX_WIDTH_PX,
    PROMPT_VERSION,
    DetectionParseError,
    cleanup_proposals,
    detect_regions_from_content,
    get_prompt,
    parse_regions_reply,
)


def reply(regions):
    return json.dumps({"regions": regions})


def test_prompt_file_is_versioned_and_describes_labels_and_grid():
    prompt = get_prompt()

    assert prompt.startswith("# detect_regions prompt — version: 4")
    assert PROMPT_VERSION == "detect_regions-v4"
    for label in (
        "window",
        "door",
        "balcony",
        "gate",
        "pillar",
        "facade",
        "boundary_wall",
    ):
        assert f'"{label}"' in prompt
    assert "low compound or boundary wall" in prompt
    assert "left and right of the gate" in prompt
    assert "JSON" in prompt
    assert "0-1000" in prompt
    assert "compact JSON only" in prompt
    assert "no reasons" in prompt and "no extra text" in prompt
    assert "at most 25 regions" in prompt
    assert "always square" in prompt
    assert "0-1000 grid on both axes" in prompt
    assert "top-left corner" in prompt
    assert "padding" in prompt
    assert GRID_SIZE == 1000


def test_valid_reply_becomes_four_point_polygons_and_maps_labels():
    content = reply(
        [
            {"label": "window", "bbox_2d": [100, 200, 300, 400]},
            {"label": "facade", "bbox_2d": [50, 50, 950, 950]},
            {"label": "door", "bbox_2d": [0, 500, 100, 900]},
            {"label": "balcony", "bbox_2d": [500, 100, 800, 300]},
            {"label": "gate", "bbox_2d": [700, 500, 950, 900]},
            {"label": "pillar", "bbox_2d": [400, 300, 450, 800]},
        ]
    )

    proposals, warnings = detect_regions_from_content(content, 1000, 1000)

    assert warnings == []
    # Ordered largest first: facade, gate, balcony, window, door, pillar.
    assert [proposal["type"] for proposal in proposals] == [
        "wall",
        "gate",
        "balcony",
        "window",
        "door",
        "pillar",
    ]
    assert proposals[0]["label"] == "facade"
    assert [proposal["id"] for proposal in proposals] == [
        f"proposal-{index}" for index in range(1, 7)
    ]
    window = proposals[3]
    assert window["label"] == "window"
    assert window["bbox"] == [100.0, 200.0, 300.0, 400.0]
    assert window["points"] == [
        {"x": 100.0, "y": 200.0},
        {"x": 300.0, "y": 200.0},
        {"x": 300.0, "y": 400.0},
        {"x": 100.0, "y": 400.0},
    ]


def test_bare_list_reply_and_code_fence_are_accepted():
    content = (
        "```json\n"
        + json.dumps([{"label": "door", "bbox_2d": [0, 0, 500, 500]}])
        + "\n```"
    )

    proposals, warnings = detect_regions_from_content(content, 800, 600)

    assert warnings == []
    assert len(proposals) == 1
    assert proposals[0]["type"] == "door"
    # 800x600 photo: the 0-1000 grid spans the longest side (800 px) on both axes.
    assert proposals[0]["bbox"] == [0.0, 0.0, 400.0, 400.0]


def test_landscape_1600x900_box_maps_from_padded_square_grid_to_original_pixels():
    # 1600x900 -> 1280x720 (scale 0.8), padded top-left into a 1280x1280 square.
    # One grid unit = 1280 / 0.8 / 1000 = 1.6 original pixels on BOTH axes.
    content = reply(
        [
            {"label": "window", "bbox_2d": [100, 100, 600, 400]},
            {"label": "facade", "bbox_2d": [50, 50, 550, 500]},
        ]
    )

    proposals, warnings = detect_regions_from_content(
        content, 1600, 900, padded_size=1280, scale=0.8
    )

    assert warnings == []
    facade, window = proposals  # facade is larger, so it comes first
    assert window["bbox"] == [160.0, 160.0, 960.0, 640.0]
    assert window["points"] == [
        {"x": 160.0, "y": 160.0},
        {"x": 960.0, "y": 160.0},
        {"x": 960.0, "y": 640.0},
        {"x": 160.0, "y": 640.0},
    ]
    assert facade["bbox"] == [80.0, 80.0, 880.0, 800.0]
    assert facade["type"] == "wall"


def test_portrait_900x1600_box_maps_from_padded_square_grid_to_original_pixels():
    # 900x1600 -> 720x1280 (scale 0.8), padded top-left into a 1280x1280 square.
    # Same 1.6 original pixels per grid unit on both axes; photo ends at grid x 562.5.
    content = reply(
        [
            {"label": "door", "bbox_2d": [100, 200, 400, 500]},
            {"label": "window", "bbox_2d": [400, 100, 600, 300]},
        ]
    )

    proposals, warnings = detect_regions_from_content(
        content, 900, 1600, padded_size=1280, scale=0.8
    )

    assert warnings == []
    door, window = proposals
    assert door["bbox"] == [160.0, 320.0, 640.0, 800.0]
    # Window crosses into the right padding: 260 of 320 px wide inside the photo,
    # so it is kept and clamped to the photo width (900).
    assert window["bbox"] == [640.0, 160.0, 900.0, 480.0]


def test_boxes_are_clamped_to_image_and_reversed_corners_normalized():
    content = reply(
        [
            {"label": "gate", "bbox_2d": [-50, -20, 1100, 900]},
            {"label": "door", "bbox_2d": [600, 500, 100, 200]},
        ]
    )

    proposals, warnings = detect_regions_from_content(
        content, 1600, 900, padded_size=1280, scale=0.8
    )

    assert warnings == []
    gate, door = proposals
    assert gate["bbox"] == [0.0, 0.0, 1600.0, 900.0]
    assert door["bbox"] == [160.0, 320.0, 960.0, 800.0]


def test_boxes_in_or_mostly_in_padding_are_dropped():
    # Landscape 1600x900: the photo covers grid y 0..562.5, below is gray padding.
    content = reply(
        [
            {"label": "window", "bbox_2d": [200, 600, 500, 800]},  # fully in padding
            {"label": "window", "bbox_2d": [100, 520, 500, 620]},  # ~42% inside photo
            {"label": "door", "bbox_2d": [100, 400, 400, 550]},  # inside the photo
        ]
    )

    proposals, warnings = detect_regions_from_content(
        content, 1600, 900, padded_size=1280, scale=0.8
    )

    assert warnings == []
    assert [proposal["label"] for proposal in proposals] == ["door"]
    assert proposals[0]["bbox"] == [160.0, 640.0, 640.0, 880.0]


def test_portrait_box_fully_in_right_padding_is_dropped():
    # Portrait 900x1600: the photo covers grid x 0..562.5, right of that is padding.
    content = reply(
        [
            {"label": "window", "bbox_2d": [650, 100, 800, 400]},  # fully in padding
            {"label": "door", "bbox_2d": [100, 100, 400, 400]},  # inside the photo
        ]
    )

    proposals, warnings = detect_regions_from_content(
        content, 900, 1600, padded_size=1280, scale=0.8
    )

    assert warnings == []
    assert [proposal["label"] for proposal in proposals] == ["door"]
    assert proposals[0]["bbox"] == [160.0, 160.0, 640.0, 640.0]


def test_tiny_boxes_are_dropped():
    assert MIN_BOX_WIDTH_PX == 12
    assert MIN_BOX_HEIGHT_PX == 12
    content = reply(
        [
            {"label": "window", "bbox_2d": [100, 100, 105, 105]},  # 8 x 4.5 px
            {"label": "door", "bbox_2d": [100, 100, 100.5, 105]},  # 0.8 px wide
            {"label": "gate", "bbox_2d": [200, 200, 400, 400]},
        ]
    )

    proposals, warnings = detect_regions_from_content(content, 1600, 900)

    assert [proposal["type"] for proposal in proposals] == ["gate"]
    assert warnings == []


def test_same_label_duplicates_are_merged_by_iou_keeping_the_first():
    assert DUPLICATE_IOU_THRESHOLD == 0.65
    content = reply(
        [
            {"label": "window", "bbox_2d": [100, 100, 400, 400]},
            {"label": "window", "bbox_2d": [110, 110, 410, 410]},  # IoU ~0.88
            {"label": "window", "bbox_2d": [600, 100, 900, 400]},  # separate
            {"label": "door", "bbox_2d": [100, 100, 400, 400]},  # other label
        ]
    )

    proposals, warnings = detect_regions_from_content(content, 1000, 1000)

    assert warnings == []
    assert [proposal["label"] for proposal in proposals] == ["window", "window", "door"]
    assert proposals[0]["bbox"] == [100.0, 100.0, 400.0, 400.0]
    assert proposals[1]["bbox"] == [600.0, 100.0, 900.0, 400.0]


def test_low_overlap_same_label_boxes_are_kept():
    content = reply(
        [
            {"label": "window", "bbox_2d": [0, 0, 300, 100]},
            {"label": "window", "bbox_2d": [200, 0, 500, 100]},  # IoU ~0.2
        ]
    )

    proposals, warnings = detect_regions_from_content(content, 1000, 1000)

    assert len(proposals) == 2
    assert warnings == []


def test_unknown_labels_are_dropped_and_reported_as_warnings():
    content = reply(
        [
            {"label": "window", "bbox_2d": [100, 100, 300, 300]},
            {"label": "roof", "bbox_2d": [0, 0, 1000, 200]},
            {"label": "sky", "bbox_2d": [0, 0, 1000, 100]},
        ]
    )

    proposals, warnings = detect_regions_from_content(content, 1000, 1000)

    assert [proposal["label"] for proposal in proposals] == ["window"]
    assert len(warnings) == 2
    assert "'roof'" in warnings[0] and "unsupported label" in warnings[0].lower()
    assert "'sky'" in warnings[1]


def test_labels_are_trimmed_and_matched_case_insensitively():
    assert LABEL_TO_REGION_TYPE == {
        "window": "window",
        "door": "door",
        "balcony": "balcony",
        "gate": "gate",
        "pillar": "pillar",
        "facade": "wall",
        "boundary_wall": "wall",
    }
    content = reply(
        [
            {"label": " Window ", "bbox_2d": [100, 100, 300, 300]},
            {"label": "FACADE", "bbox_2d": [0, 0, 1000, 1000]},
        ]
    )

    proposals, warnings = detect_regions_from_content(content, 1000, 1000)

    assert warnings == []
    assert [proposal["type"] for proposal in proposals] == ["wall", "window"]


def test_boundary_wall_maps_to_wall_region():
    content = reply(
        [
            {"label": "boundary_wall", "bbox_2d": [0, 700, 300, 900]},
            {"label": "boundary_wall", "bbox_2d": [700, 700, 1000, 900]},
        ]
    )

    proposals, warnings = detect_regions_from_content(content, 1000, 1000)

    assert warnings == []
    assert [proposal["label"] for proposal in proposals] == [
        "boundary_wall",
        "boundary_wall",
    ]
    assert [proposal["type"] for proposal in proposals] == ["wall", "wall"]
    assert proposals[0]["bbox"] == [0.0, 700.0, 300.0, 900.0]
    assert proposals[1]["bbox"] == [700.0, 700.0, 1000.0, 900.0]


def test_proposals_are_ordered_largest_first_for_accept_all():
    content = reply(
        [
            {"label": "window", "bbox_2d": [100, 100, 200, 200]},
            {"label": "boundary_wall", "bbox_2d": [0, 700, 300, 900]},
            {"label": "facade", "bbox_2d": [50, 50, 950, 900]},
            {"label": "boundary_wall", "bbox_2d": [700, 700, 1000, 900]},
        ]
    )

    proposals, warnings = detect_regions_from_content(content, 1000, 1000)

    assert warnings == []
    assert [(proposal["label"], proposal["type"]) for proposal in proposals] == [
        ("facade", "wall"),
        ("boundary_wall", "wall"),
        ("boundary_wall", "wall"),
        ("window", "window"),
    ]
    areas = [
        (proposal["bbox"][2] - proposal["bbox"][0])
        * (proposal["bbox"][3] - proposal["bbox"][1])
        for proposal in proposals
    ]
    assert areas == sorted(areas, reverse=True)
    assert areas[0] == 765000.0
    assert [proposal["id"] for proposal in proposals] == [
        "proposal-1",
        "proposal-2",
        "proposal-3",
        "proposal-4",
    ]


def test_malformed_items_are_dropped_with_warnings():
    content = json.dumps(
        {
            "regions": [
                "not-an-object",
                {"label": "window"},
                {"label": "door", "bbox_2d": [1, 2, 3]},
                {"label": "gate", "bbox_2d": ["a", 2, 3, 4]},
                {"label": "window", "bbox_2d": [100, 100, 300, 300]},
            ]
        }
    )

    proposals, warnings = detect_regions_from_content(content, 1000, 1000)

    assert len(proposals) == 1
    assert len(warnings) == 4
    assert all("unreadable" in warning.lower() for warning in warnings)


@pytest.mark.parametrize(
    "content",
    ["", "   ", "not json", '{"foo": []}', '{"regions": "nope"}', "[1, 2", "null", "42"],
)
def test_invalid_replies_raise_parse_error(content):
    with pytest.raises(DetectionParseError):
        parse_regions_reply(content)


def test_cleanup_proposals_accepts_preparsed_items():
    proposals, warnings = cleanup_proposals(
        [{"label": "facade", "bbox_2d": [0, 0, 1000, 1000]}], 500, 250
    )
    assert warnings == []
    assert proposals[0]["type"] == "wall"
    assert proposals[0]["bbox"] == [0.0, 0.0, 500.0, 250.0]
