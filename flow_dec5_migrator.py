#!/usr/bin/env python3
"""Flow ShotSpec Dec 5, 2026 Model Migrator (Zero-Dependency CLI)."""

import argparse
import copy
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

DEPRECATION_DATE = "2026-12-05"
SCHEMA_VERSION = "shotspec-dec5-2026-v2"

VEO_LITE_MODEL = "Veo 3.1 Lite"
VEO_LITE_CREDITS = 5
OMNI_FLASH_MODEL = "Gemini Omni Flash 1.2"
OMNI_FINAL_CREDITS = 5
CHAIN_MODE = "Save frame -> First frame"

FAST_ALIASES = {
    "veo 3.1 fast",
    "veo-3.1-fast",
    "veo_3.1_fast",
    "veo_3_1_fast",
    "veo3.1fast",
    "veo3.1-fast",
}

QUALITY_ALIASES = {
    "veo 3.1 quality",
    "veo-3.1-quality",
    "veo_3.1_quality",
    "veo_3_1_quality",
    "veo3.1quality",
    "veo3.1-quality",
}

LEGACY_CREDIT_MAP = {"fast": 20, "quality": 100}


def normalize_model_key(raw_name: Any) -> str:
    if not isinstance(raw_name, str):
        return ""
    return re.sub(r"[\s_-]+", " ", raw_name.strip().lower())


def classify_legacy_model(raw_name: Any) -> Optional[str]:
    norm = normalize_model_key(raw_name)
    compact = norm.replace(" ", "")
    if norm in FAST_ALIASES or compact == "veo3.1fast":
        return "fast"
    if norm in QUALITY_ALIASES or compact == "veo3.1quality":
        return "quality"
    return None


def parse_duration_seconds(shot: Dict[str, Any]) -> float:
    raw = shot.get("duration_sec", shot.get("duration", 8.0))
    if isinstance(raw, (int, float)):
        return float(raw)
    if isinstance(raw, str):
        match = re.search(r"([0-9]+(?:\.[0-9]+)?)", raw.strip())
        if match:
            return float(match.group(1))
    return 8.0


def extract_shot_list(spec: Dict[str, Any]) -> Tuple[str, List[Dict[str, Any]]]:
    for key in ("shots", "clips", "scenes"):
        val = spec.get(key)
        if isinstance(val, list):
            return key, val
    if "model" in spec or "prompt" in spec or "shot_id" in spec:
        return "_single", [spec]
    spec["shots"] = []
    return "shots", spec["shots"]


def select_target_model(legacy_kind: Optional[str], current_model: str, strategy: str) -> Tuple[str, int]:
    if strategy == "lite":
        return VEO_LITE_MODEL, VEO_LITE_CREDITS
    if strategy == "omni":
        return OMNI_FLASH_MODEL, OMNI_FINAL_CREDITS
    if legacy_kind == "fast":
        return VEO_LITE_MODEL, VEO_LITE_CREDITS
    if legacy_kind == "quality":
        return OMNI_FLASH_MODEL, OMNI_FINAL_CREDITS
    if normalize_model_key(current_model) == normalize_model_key(OMNI_FLASH_MODEL):
        return OMNI_FLASH_MODEL, OMNI_FINAL_CREDITS
    return VEO_LITE_MODEL, VEO_LITE_CREDITS


def migrate_spec(spec: Dict[str, Any], strategy: str = "auto") -> Dict[str, Any]:
    if strategy not in ("auto", "lite", "omni"):
        raise ValueError(f"Unsupported migration strategy: {strategy}")

    out = copy.deepcopy(spec)
    container_key, shots = extract_shot_list(out)
    retired_replaced: List[str] = []
    migrated_count = 0
    legacy_credits_total = 0
    new_credits_total = 0
    total_shots = len(shots)

    for idx, shot in enumerate(shots):
        shot_id = str(shot.get("shot_id") or shot.get("id") or f"shot_{idx + 1:02d}")
        shot["shot_id"] = shot_id
        raw_model = str(shot.get("model", VEO_LITE_MODEL))
        legacy_kind = classify_legacy_model(raw_model)

        prev_outputs_raw = shot.get("number_of_outputs", shot.get("num_outputs", 1))
        try:
            prev_outputs = max(1, int(prev_outputs_raw))
        except (TypeError, ValueError):
            prev_outputs = 1

        if "num_outputs" in shot:
            del shot["num_outputs"]
        shot["number_of_outputs"] = 1

        duration_sec = parse_duration_seconds(shot)
        shot["duration_sec"] = duration_sec
        target_model, unit_credits = select_target_model(legacy_kind, raw_model, strategy)

        if legacy_kind is not None:
            legacy_credits_total += LEGACY_CREDIT_MAP[legacy_kind] * prev_outputs
            retired_replaced.append(raw_model)
            migrated_count += 1
            shot["migrated_from"] = {
                "legacy_model": raw_model,
                "legacy_number_of_outputs": prev_outputs,
                "deprecation_date": DEPRECATION_DATE,
            }
        else:
            existing_credits = int(shot.get("model_credits", unit_credits))
            legacy_credits_total += existing_credits * prev_outputs

        shot["model"] = target_model
        shot["model_credits"] = unit_credits
        new_credits_total += unit_credits

        eligible_1080p = duration_sec <= 10.0
        shot["flow_pipeline"] = {
            "rehearsal": {"model": OMNI_FLASH_MODEL, "resolution": "360p"},
            "final": {
                "model": target_model,
                "resolution": "720p",
                "number_of_outputs": 1,
                "veo_lite_option": {"model": VEO_LITE_MODEL, "credits": VEO_LITE_CREDITS},
            },
            "upscale_1080p": {
                "eligible": eligible_1080p,
                "target_resolution": "1080p" if eligible_1080p else "720p",
                "extra_credits": 0 if eligible_1080p else None,
            },
        }
        prev_shot_id = shots[idx - 1]["shot_id"] if idx > 0 else None
        has_next = idx < (total_shots - 1)
        shot["continuity_chain"] = {
            "mode": CHAIN_MODE,
            "first_frame_source": f"prev_shot:{prev_shot_id}:saved_last_frame" if prev_shot_id else "initial_seed_or_prompt",
            "save_last_frame": has_next,
            "handoff": CHAIN_MODE if has_next else "final_cut_hold",
        }

    savings_pct = round(((legacy_credits_total - new_credits_total) / legacy_credits_total) * 100.0, 2) if legacy_credits_total > 0 and legacy_credits_total >= new_credits_total else 0.0
    report = {
        "schema_version": SCHEMA_VERSION,
        "deprecation_deadline": DEPRECATION_DATE,
        "strategy": strategy,
        "total_shots": total_shots,
        "migrated_legacy_shots": migrated_count,
        "retired_models_replaced": retired_replaced,
        "credit_summary": {
            "legacy_estimated_credits": legacy_credits_total,
            "migrated_estimated_credits": new_credits_total,
            "estimated_savings_pct": savings_pct,
        },
        "compliance": {"license": "MIT", "tool_cost": "0 USD"},
    }
    if container_key == "_single":
        out = shots[0]
    out["migration_report"] = report
    return out


def find_unmigrated_models(spec: Dict[str, Any]) -> List[str]:
    _, shots = extract_shot_list(copy.deepcopy(spec))
    return [str(s.get("model", "")) for s in shots if classify_legacy_model(s.get("model", "")) is not None]


def iter_json_targets(input_path: Path) -> List[Path]:
    if input_path.is_file():
        return [input_path]
    if input_path.is_dir():
        return sorted(p for p in input_path.rglob("*.json") if p.is_file())
    raise FileNotFoundError(f"Input path not found: {input_path}")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Migrate retiring Dec-5 ShotSpec JSON files.")
    parser.add_argument("input", help="Path to JSON file or directory.")
    parser.add_argument("-o", "--output", help="Output JSON file or directory.")
    parser.add_argument("--in-place", action="store_true")
    parser.add_argument("--strategy", choices=("auto", "lite", "omni"), default="auto")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    src_path = Path(args.input)
    targets = iter_json_targets(src_path)

    if args.check:
        hits = [f"{p.name}:{h}" for p in targets for h in find_unmigrated_models(json.loads(p.read_text(encoding="utf-8")))]
        return 2 if hits else 0

    for path in targets:
        migrated = migrate_spec(json.loads(path.read_text(encoding="utf-8")), strategy=args.strategy)
        rendered = json.dumps(migrated, indent=2, ensure_ascii=False) + "\n"
        if args.dry_run:
            sys.stdout.write(rendered)
            continue
        dest = path if args.in_place else (Path(args.output) if args.output else path.with_name(f"{path.stem}.migrated.json"))
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(rendered, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
