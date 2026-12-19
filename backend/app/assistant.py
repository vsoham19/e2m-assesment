"""Design assistant: turn one sentence into validated region -> material proposals.

The LLM only picks ids from the provided lists; validation reuses the same material /
region rules as the design endpoints (materials.MATERIAL_REGION_RULES).
"""

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from .config import ASSISTANT_PROMPT_PATH
from .materials import (
    CUSTOM_PAINT_ID,
    MATERIALS,
    allowed_region_types,
    material_allowed_on_region,
    normalize_hex_color,
    resolve_material_reference,
)
from .positions import position_hint
from .report_data import region_labels

PROMPT_VERSION = "design_assistant-v2"
MAX_ASSISTANT_INPUT_CHARS = 300
MAX_UNMATCHED_ITEMS = 10
MAX_UNMATCHED_CHARS = 120

WARNING_UNKNOWN_REGION = "Not applied: the assistant suggested a region that is not on this photo."
WARNING_UNKNOWN_MATERIAL = (
    "Not applied: the assistant suggested a material that is not in the catalog."
)


class AssistantParseError(ValueError):
    pass


class AssistantAssignment(BaseModel):
    model_config = ConfigDict(extra="ignore")

    region_id: str
    material_id: str
    # Kept as Any on purpose: a malformed colour only drops that assignment with a
    # warning instead of rejecting the whole reply.
    color: Any = None


class AssistantReply(BaseModel):
    model_config = ConfigDict(extra="ignore")

    assignments: list[AssistantAssignment] = []
    unmatched: list[str] = []


def get_prompt() -> str:
    return Path(ASSISTANT_PROMPT_PATH).read_text(encoding="utf-8")


def validate_user_text(text: Any) -> str:
    if not isinstance(text, str):
        raise ValueError("Describe the look you want as text.")
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("Describe the look you want first.")
    if len(text) > MAX_ASSISTANT_INPUT_CHARS or len(cleaned) > MAX_ASSISTANT_INPUT_CHARS:
        raise ValueError(
            f"Keep the description to {MAX_ASSISTANT_INPUT_CHARS} characters or fewer."
        )
    return cleaned


def build_user_message(
    text: str,
    regions: list[dict[str, Any]],
    image_width: float,
    image_height: float,
    materials: list[dict[str, Any]] | None = None,
) -> str:
    labels = region_labels(list(regions))
    lines = [
        "User request:",
        json.dumps(text, ensure_ascii=False),
        "",
        "Regions of this photo (use only these region_id values):",
    ]
    if regions:
        for region in regions:
            region_id = region["id"]
            region_type = region.get("type", "other")
            hint = position_hint(region, image_width, image_height)
            label = labels.get(region_id, "Region")
            lines.append(
                f"- {region_id}: {label} ({region_type}, {hint['vertical']}, "
                f"{hint['horizontal']}, {hint['size']})"
            )
    else:
        lines.append("- none (no regions have been drawn on this photo yet)")
    lines.extend(
        [
            "",
            "Materials (use only these material_id values; aliases are hints; "
            "allowed_on lists the region types each material may be used on):",
        ]
    )
    catalog = materials if materials is not None else MATERIALS
    for material in catalog:
        row = {
            "id": material["id"],
            "name": material["name"],
            "category": material["category"],
            "aliases": list(material.get("aliases", [])),
            "allowed_on": sorted(allowed_region_types(material["id"])),
        }
        lines.append(json.dumps(row, ensure_ascii=False))
    lines.extend(["", "Return the JSON object described in the instructions."])
    return "\n".join(lines)


def _strip_code_fence(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines).strip()
    return stripped


def _load_first_json_object(text: str) -> Any:
    decoder = json.JSONDecoder()
    start = text.find("{")
    while start != -1:
        try:
            payload, _end = decoder.raw_decode(text, start)
            return payload
        except ValueError:
            start = text.find("{", start + 1)
    raise AssistantParseError("The reply did not contain a valid JSON object.")


def parse_assistant_reply(content: str) -> AssistantReply:
    text = (content or "").strip()
    if not text:
        raise AssistantParseError("The reply was empty.")
    stripped = _strip_code_fence(text)
    try:
        payload = json.loads(stripped)
    except ValueError:
        payload = _load_first_json_object(text)
    if not isinstance(payload, dict):
        raise AssistantParseError("The reply JSON was not an object.")
    try:
        return AssistantReply.model_validate(payload)
    except ValidationError as exc:
        raise AssistantParseError("The reply did not match the expected format.") from exc


def validate_assistant_reply(
    reply: AssistantReply, regions: list[dict[str, Any]]
) -> dict[str, Any]:
    region_by_id = {region["id"]: region for region in regions}
    labels = region_labels(list(regions))
    accepted: dict[str, dict[str, Any]] = {}
    warnings: list[str] = []

    for item in reply.assignments:
        region_id = item.region_id.strip()
        region = region_by_id.get(region_id)
        if region is None:
            warnings.append(WARNING_UNKNOWN_REGION)
            continue
        region_name = labels.get(region_id, "Region")
        region_type = region.get("type", "other")

        material = resolve_material_reference(item.material_id)
        if material is None:
            warnings.append(WARNING_UNKNOWN_MATERIAL)
            continue
        material_id = material["id"]
        material_name = material["name"]

        if not material_allowed_on_region(material_id, region_type):
            warnings.append(
                f"Not applied: {material_name} is not allowed on {region_name} "
                f"({region_type})."
            )
            continue

        color: str | None = None
        if item.color is not None:
            color = normalize_hex_color(item.color)
            if color is None:
                warnings.append(
                    f"Not applied: invalid colour for {region_name}; only #RRGGBB "
                    "hex values are allowed."
                )
                continue
        if material_id == CUSTOM_PAINT_ID:
            if color is None:
                warnings.append(
                    f"Not applied: custom colour for {region_name} needs a #RRGGBB "
                    "hex value."
                )
                continue
        else:
            # A valid stray hex on a normal material is ignored; the colour is dropped.
            color = None

        if region_id in accepted:
            warnings.append(f"Not applied: {material_name} for {region_name}")
            continue

        entry: dict[str, Any] = {"region_id": region_id, "material_id": material_id}
        if color is not None:
            entry["color"] = color
        accepted[region_id] = entry

    unmatched: list[str] = []
    for entry in reply.unmatched:
        cleaned = " ".join(str(entry).split())[:MAX_UNMATCHED_CHARS]
        if cleaned:
            unmatched.append(cleaned)
        if len(unmatched) >= MAX_UNMATCHED_ITEMS:
            break

    return {
        "assignments": list(accepted.values()),
        "warnings": warnings,
        "unmatched": unmatched,
    }


def parse_and_validate_assistant_reply(
    content: str, regions: list[dict[str, Any]]
) -> dict[str, Any]:
    return validate_assistant_reply(parse_assistant_reply(content), regions)
