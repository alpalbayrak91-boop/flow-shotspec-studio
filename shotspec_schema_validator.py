#!/usr/bin/env python3
"""Unified ShotSpec JSON Schema, Pacing, Dec-5 Continuity, Order-2 Vendi Diversity, and OPSEC Validator.

100% Python standard library (zero external dependencies, zero network/bot/CDP calls).
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional

import flow_dec5_migrator as migrator
import flow_shotspec_actor as actor
import public_release_opsec_gate as opsec_gate

SCHEMA_VERSION_EXPECTED = "shotspec-dec5-2026-v2"
ACTIVE_MODELS = frozenset({"Veo 3.1 Lite", "Gemini Omni Flash 1.2"})
RETIRED_MODEL_SUBSTRINGS = (
    "veo 3.1 fast",
    "veo-3.1-fast",
    "veo_3_1_fast",
    "veo 3.1 quality",
    "veo-3.1-quality",
    "veo_3_1_quality",
    "omni flash 1.1",
    "omni-flash-1.1",
    "veo extend",
)
ALLOWED_LANGUAGES = frozenset({"tr", "en"})
ALLOWED_ASPECT_RATIOS = frozenset({"16:9", "9:16", "1:1"})
ALLOWED_FPS = frozenset({24, 30, 60})
ALLOWED_KERNELS = frozenset({"rbf_8d", "cosine_8d"})
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\Z")
MIN_WPS_FLOOR = 1.0


def _is_strict_bool(val: Any) -> bool:
    return isinstance(val, bool)


def _is_strict_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def _is_strict_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def compute_order2_vendi_score(
    vectors: List[List[float]],
    kernel: str = "rbf_8d",
    gamma: float = 1.0,
) -> float:
    """Computes exact Order-2 Vendi Score VS_2(K) = N^2 / sum_{i,j} K_{ij}^2 in pure stdlib.

    For an N x N symmetric similarity matrix K with unit diagonal K_{ii} = 1,
    normalized eigenvalues lambda_k of (K / N) satisfy sum_k lambda_k^2 = sum_{i,j} K_{ij}^2 / N^2.
    Therefore VS_2(K) = 1 / sum_k lambda_k^2 requires no external eigensolver and lies in [1, N].
    """
    n = len(vectors)
    if n == 0:
        raise ValueError("At least one feature vector is required to compute Order-2 Vendi Score.")
    dim = len(vectors[0])
    if dim == 0 or any(len(v) != dim for v in vectors):
        raise ValueError("All feature vectors must be non-empty and share identical dimensionality.")
    if any(not _is_strict_number(coord) for v in vectors for coord in v):
        raise ValueError("All feature vector coordinates must be finite numeric values (NaN/Inf/bool forbidden).")
    if kernel not in ALLOWED_KERNELS:
        raise ValueError(f"Unsupported similarity kernel: {kernel}")
    if not _is_strict_number(gamma) or float(gamma) <= 0.0:
        raise ValueError("RBF gamma must be a positive finite number.")

    gamma_f = float(gamma)
    frob_sq = 0.0
    for i in range(n):
        vi = [float(c) for c in vectors[i]]
        norm_i = math.sqrt(sum(x * x for x in vi))
        if kernel == "cosine_8d" and norm_i <= 1e-12:
            raise ValueError(f"Zero-norm feature vector at index {i} is invalid for cosine_8d kernel.")
        for j in range(n):
            if i == j:
                k_ij = 1.0
            elif kernel == "rbf_8d":
                vj = [float(c) for c in vectors[j]]
                sq_dist = sum((vi[d] - vj[d]) ** 2 for d in range(dim))
                k_ij = math.exp(-gamma_f * sq_dist)
            else:
                vj = [float(c) for c in vectors[j]]
                norm_j = math.sqrt(sum(x * x for x in vj))
                if norm_j <= 1e-12:
                    raise ValueError(f"Zero-norm feature vector at index {j} is invalid for cosine_8d kernel.")
                dot = sum(vi[d] * vj[d] for d in range(dim))
                k_ij = max(0.0, min(1.0, dot / (norm_i * norm_j)))
            frob_sq += k_ij * k_ij

    return (n * n) / frob_sq


def load_schema_definition(schema_path: Optional[Path] = None) -> Dict[str, Any]:
    default_path = Path(__file__).resolve().parent / "schemas" / "shotspec_package_v2.schema.json"
    target = schema_path or default_path
    return json.loads(target.read_text(encoding="utf-8"))


def validate_shotspec_package(
    payload: Any,
    raw_text: Optional[str] = None,
    source_label: str = "<shotspec_package>",
    schema_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Runs all 5 deterministic offline validation gates on a ShotSpec JSON package."""
    errors: List[str] = []
    schema_def = load_schema_definition(schema_path)

    if not isinstance(payload, dict):
        return {
            "status": "INVALID",
            "schema_id": schema_def.get("schemaId", SCHEMA_VERSION_EXPECTED),
            "error_count": 1,
            "errors": ["Root JSON value must be an object."],
        }

    serialized = raw_text if raw_text is not None else json.dumps(payload, ensure_ascii=False, indent=2)

    # Gate 5: OPSEC & KURAL-3 Currency Check
    opsec_findings = opsec_gate.scan_text(serialized, source_label)
    for finding in opsec_findings:
        errors.append(f"OPSEC_{finding.rule}:{finding.line}:{finding.column}:{finding.detail}")

    # Gate 1: Structural & Type Schema Validation
    required_root = schema_def.get("required", [])
    for req_key in required_root:
        if req_key not in payload:
            errors.append(f"MISSING_REQUIRED_KEY:{req_key}")

    if payload.get("schemaVersion") != SCHEMA_VERSION_EXPECTED:
        errors.append(f"INVALID_SCHEMA_VERSION:{payload.get('schemaVersion')}")

    if not isinstance(payload.get("packageId"), str) or not payload["packageId"].strip():
        errors.append("INVALID_PACKAGE_ID")

    if not isinstance(payload.get("title"), str) or not payload["title"].strip():
        errors.append("INVALID_TITLE")

    if payload.get("currency") != "USD":
        errors.append(f"INVALID_CURRENCY:{payload.get('currency')} (must be USD)")

    est_cost = payload.get("estimatedApiCostUsd")
    if not _is_strict_number(est_cost) or float(est_cost) < 0.0:
        errors.append("INVALID_ESTIMATED_API_COST_USD")

    wps = payload.get("wordsPerSecond")
    if not _is_strict_number(wps) or not (1.0 <= float(wps) <= 4.0):
        errors.append("INVALID_WORDS_PER_SECOND")
        wps_f = actor.DEFAULT_WORDS_PER_SEC
    else:
        wps_f = float(wps)

    max_shot_sec = payload.get("maxShotDurationSec")
    if not _is_strict_int(max_shot_sec) or not (4 <= int(max_shot_sec) <= 60):
        errors.append("INVALID_MAX_SHOT_DURATION_SEC")
        max_shot_sec_f = actor.DEFAULT_MAX_SHOT_SEC
    else:
        max_shot_sec_f = float(max_shot_sec)

    if not _is_strict_bool(payload.get("autoSplitLongDialogue")):
        errors.append("INVALID_AUTO_SPLIT_BOOL")

    prod_date_str = payload.get("productionDate")
    if not isinstance(prod_date_str, str) or not DATE_RE.match(prod_date_str):
        errors.append("INVALID_PRODUCTION_DATE_FORMAT")
    elif prod_date_str < migrator.DEPRECATION_DATE:
        errors.append(f"PRE_CUTOFF_PRODUCTION_DATE:{prod_date_str} (< {migrator.DEPRECATION_DATE})")

    max_paid = payload.get("maxPaidItems")
    if not _is_strict_int(max_paid) or int(max_paid) < 1:
        errors.append("INVALID_MAX_PAID_ITEMS")

    # Execution policy (zero-bot/CDP + 10% primary creative reserve protection)
    policy = payload.get("executionPolicy")
    if not isinstance(policy, dict):
        errors.append("INVALID_EXECUTION_POLICY_OBJECT")
    else:
        if policy.get("zeroBotCdp") is not True:
            errors.append("POLICY_VIOLATION:zeroBotCdp_must_be_true")
        if policy.get("browserAutomationAllowed") is not False:
            errors.append("POLICY_VIOLATION:browserAutomationAllowed_must_be_false")
        if policy.get("officialUiOrApiOnly") is not True:
            errors.append("POLICY_VIOLATION:officialUiOrApiOnly_must_be_true")
        if policy.get("primaryCreativeAccountProtected") is not True:
            errors.append("POLICY_VIOLATION:primaryCreativeAccountProtected_must_be_true")
        alias = policy.get("primaryCreativeAccountAlias")
        if not isinstance(alias, str) or not alias.strip():
            errors.append("POLICY_VIOLATION:primaryCreativeAccountAlias_missing")
        min_res = policy.get("minCreativeReserveRatio")
        if not _is_strict_number(min_res) or float(min_res) < 0.10 or float(min_res) > 1.0:
            errors.append("POLICY_VIOLATION:minCreativeReserveRatio_below_0_10")

    # Credit budget consistency
    budget = payload.get("creditBudget")
    if not isinstance(budget, dict):
        errors.append("INVALID_CREDIT_BUDGET_OBJECT")
        expected_alloc_credits: Optional[int] = None
    else:
        cap = budget.get("dailyCreditCap")
        alloc = budget.get("allocatedCredits")
        reserve = budget.get("reserveBufferCredits")
        ratio = budget.get("reserveBufferRatio")
        overage = budget.get("paidOverageUsd")
        if not (_is_strict_int(cap) and _is_strict_int(alloc) and _is_strict_int(reserve)):
            errors.append("INVALID_CREDIT_BUDGET_INTEGERS")
            expected_alloc_credits = None
        else:
            expected_alloc_credits = int(alloc)
            if int(cap) <= 0 or int(alloc) < 0 or int(reserve) < 0 or (int(alloc) + int(reserve) != int(cap)):
                errors.append("CREDIT_BUDGET_SUM_MISMATCH")
            if not _is_strict_number(ratio) or abs(float(ratio) - (int(reserve) / int(cap))) > 1e-3:
                errors.append("CREDIT_BUDGET_RATIO_MISMATCH")
        if not _is_strict_number(overage) or float(overage) != 0.0:
            errors.append("CREDIT_BUDGET_NONZERO_PAID_OVERAGE_USD")

    # Shots list validation + Gate 2 (Dec-5 Model & Continuity Chain)
    shots = payload.get("shots")
    if not isinstance(shots, list) or len(shots) == 0:
        errors.append("EMPTY_OR_MISSING_SHOTS_ARRAY")
        shots = []

    unmigrated = migrator.find_unmigrated_models(payload) if shots else []
    if unmigrated:
        errors.append(f"UNMIGRATED_LEGACY_MODELS:{','.join(unmigrated)}")

    seen_ids = set()
    vectors_8d: List[List[float]] = []
    sum_model_credits = 0
    total_shots = len(shots)

    for idx, shot in enumerate(shots):
        if not isinstance(shot, dict):
            errors.append(f"SHOT_{idx}_NOT_OBJECT")
            continue
        sid = shot.get("shot_id")
        if not isinstance(sid, str) or not sid.strip():
            errors.append(f"SHOT_{idx}_INVALID_ID")
            sid = f"INVALID_{idx}"
        elif sid in seen_ids:
            errors.append(f"DUPLICATE_SHOT_ID:{sid}")
        seen_ids.add(sid)

        lang = shot.get("language")
        if lang not in ALLOWED_LANGUAGES:
            errors.append(f"SHOT_{sid}_INVALID_LANGUAGE:{lang}")

        model_name = shot.get("model")
        norm_low = str(model_name or "").strip().lower()
        if any(ret in norm_low for ret in RETIRED_MODEL_SUBSTRINGS):
            errors.append(f"SHOT_{sid}_RETIRED_MODEL:{model_name}")
        elif model_name not in ACTIVE_MODELS:
            errors.append(f"SHOT_{sid}_UNSUPPORTED_ACTIVE_MODEL:{model_name}")

        if shot.get("number_of_outputs") != 1:
            errors.append(f"SHOT_{sid}_NUMBER_OF_OUTPUTS_MUST_BE_1")

        m_credits = shot.get("model_credits")
        if not _is_strict_int(m_credits) or int(m_credits) != 5:
            errors.append(f"SHOT_{sid}_INVALID_MODEL_CREDITS:{m_credits}")
        else:
            sum_model_credits += int(m_credits)

        dur = shot.get("duration_sec")
        if not _is_strict_number(dur) or not (actor.MIN_ALLOCATED_SHOT_SEC <= float(dur) <= max_shot_sec_f):
            errors.append(f"SHOT_{sid}_INVALID_DURATION_SEC:{dur}")
            dur_f = 0.0
        else:
            dur_f = float(dur)

        if shot.get("aspect_ratio") not in ALLOWED_ASPECT_RATIOS:
            errors.append(f"SHOT_{sid}_INVALID_ASPECT_RATIO:{shot.get('aspect_ratio')}")
        if shot.get("fps") not in ALLOWED_FPS:
            errors.append(f"SHOT_{sid}_INVALID_FPS:{shot.get('fps')}")

        dlg = shot.get("dialogue")
        if not isinstance(dlg, str) or not dlg.strip():
            errors.append(f"SHOT_{sid}_EMPTY_DIALOGUE")
        elif dur_f > 0.0:
            wc = len(actor.extract_words(dlg))
            measured_wps = wc / dur_f
            if measured_wps > wps_f + 1e-9:
                errors.append(f"SHOT_{sid}_PACING_OVERFLOW:{measured_wps:.3f}>{wps_f:.3f}")
            elif measured_wps < MIN_WPS_FLOOR - 1e-9:
                errors.append(f"SHOT_{sid}_PACING_SPARSE:{measured_wps:.3f}<{MIN_WPS_FLOOR:.3f}")

        vprompt = shot.get("visual_prompt")
        if not isinstance(vprompt, str) or len(vprompt.strip()) < 20:
            errors.append(f"SHOT_{sid}_INVALID_VISUAL_PROMPT")

        cam = shot.get("camera_grammar")
        if not isinstance(cam, dict):
            errors.append(f"SHOT_{sid}_MISSING_CAMERA_GRAMMAR")
        else:
            for ckey in ("framing", "movement", "focal_length_mm", "lighting_kelvin"):
                if ckey not in cam:
                    errors.append(f"SHOT_{sid}_MISSING_CAMERA_KEY:{ckey}")

        vec = shot.get("visual_feature_vector_8d")
        if (
            not isinstance(vec, list)
            or len(vec) != 8
            or any(not _is_strict_number(v) or not (0.0 <= float(v) <= 1.0) for v in vec)
        ):
            errors.append(f"SHOT_{sid}_INVALID_8D_VECTOR")
        else:
            vectors_8d.append([float(v) for v in vec])

        pipe = shot.get("flow_pipeline")
        if not isinstance(pipe, dict):
            errors.append(f"SHOT_{sid}_MISSING_FLOW_PIPELINE")
        else:
            up = pipe.get("upscale_1080p", {})
            expected_elig = dur_f <= 10.0 if dur_f > 0 else False
            if not isinstance(up, dict) or up.get("eligible") != expected_elig:
                errors.append(f"SHOT_{sid}_UPSCALE_ELIGIBILITY_MISMATCH")
            if expected_elig and up.get("extra_credits") != 0:
                errors.append(f"SHOT_{sid}_UPSCALE_EXTRA_CREDITS_MUST_BE_0")

        chain = shot.get("continuity_chain")
        if not isinstance(chain, dict):
            errors.append(f"SHOT_{sid}_MISSING_CONTINUITY_CHAIN")
        else:
            expected_src = (
                f"prev_shot:{shots[idx - 1].get('shot_id')}:saved_last_frame"
                if idx > 0
                else "initial_seed_or_prompt"
            )
            has_next = idx < (total_shots - 1)
            expected_handoff = migrator.CHAIN_MODE if has_next else "final_cut_hold"
            if chain.get("mode") != migrator.CHAIN_MODE:
                errors.append(f"SHOT_{sid}_INVALID_CHAIN_MODE:{chain.get('mode')}")
            if chain.get("first_frame_source") != expected_src:
                errors.append(f"SHOT_{sid}_BROKEN_CONTINUITY_SOURCE:{chain.get('first_frame_source')}!={expected_src}")
            if chain.get("save_last_frame") != has_next:
                errors.append(f"SHOT_{sid}_INVALID_SAVE_LAST_FRAME")
            if chain.get("handoff") != expected_handoff:
                errors.append(f"SHOT_{sid}_INVALID_HANDOFF:{chain.get('handoff')}")

    if expected_alloc_credits is not None and shots and sum_model_credits != expected_alloc_credits:
        errors.append(f"ALLOCATED_CREDITS_MISMATCH:{sum_model_credits}!={expected_alloc_credits}")

    # Gate 3: Actor Validation Gate (flow_shotspec_actor)
    can_run_actor = (
        bool(shots)
        and all(
            isinstance(s, dict) and (_is_strict_number(s.get("duration_sec")) or s.get("duration_sec") is None)
            for s in shots
        )
        and _is_strict_number(payload.get("wordsPerSecond", 2.5))
        and _is_strict_int(payload.get("maxShotDurationSec", 8))
    )
    actor_result = actor.validate_shotspec_payload(payload, env={}) if can_run_actor else {"items": [], "summary": {}}
    if can_run_actor:
        summary = actor_result.get("summary", {})
        items = actor_result.get("items", [])
        if summary.get("status") != "COMPLETED_OK":
            errors.append(f"ACTOR_SUMMARY_STATUS:{summary.get('status')}")
        if len(items) != len(shots):
            errors.append(f"ACTOR_ITEM_COUNT_MISMATCH:{len(items)}!={len(shots)}")
        for item in items:
            if not item.get("is_valid", False) or item.get("warnings"):
                errors.append(f"ACTOR_INVALID_ITEM:{item.get('shot_id')}:{item.get('warnings')}")
            if item.get("was_split", False):
                errors.append(f"ACTOR_UNEXPECTED_SPLIT:{item.get('shot_id')}")

    # Gate 4: Order-2 Vendi Diversity Gate
    vendi_cfg = payload.get("vendiDiversityAudit")
    computed_vs2: Optional[float] = None
    if not isinstance(vendi_cfg, dict):
        errors.append("INVALID_VENDI_DIVERSITY_AUDIT_OBJECT")
    elif shots and len(vectors_8d) == len(shots):
        kernel = str(vendi_cfg.get("kernel", "rbf_8d"))
        gamma_raw = vendi_cfg.get("gamma", 1.0)
        min_vs2_raw = vendi_cfg.get("minRequiredOrder2VendiScore")
        rec_vs2_raw = vendi_cfg.get("order2VendiScore")
        shot_count_raw = vendi_cfg.get("shotCount")
        collapse_flag = vendi_cfg.get("cloneCollapseDetected")

        if kernel not in ALLOWED_KERNELS:
            errors.append(f"VENDI_INVALID_KERNEL:{kernel}")
        elif not _is_strict_number(gamma_raw) or float(gamma_raw) <= 0.0:
            errors.append("VENDI_INVALID_GAMMA")
        else:
            computed_vs2 = round(compute_order2_vendi_score(vectors_8d, kernel=kernel, gamma=float(gamma_raw)), 4)
            if shot_count_raw != len(shots):
                errors.append(f"VENDI_SHOT_COUNT_MISMATCH:{shot_count_raw}!={len(shots)}")
            if not _is_strict_number(min_vs2_raw) or float(min_vs2_raw) < 1.5:
                errors.append("VENDI_MIN_THRESHOLD_TOO_LOW")
            elif computed_vs2 < float(min_vs2_raw):
                errors.append(f"VENDI_CLONE_COLLAPSE:{computed_vs2:.4f}<{float(min_vs2_raw):.4f}")
            if not _is_strict_number(rec_vs2_raw) or abs(float(rec_vs2_raw) - computed_vs2) > 1e-3:
                errors.append(f"VENDI_RECORDED_SCORE_MISMATCH:{rec_vs2_raw}!={computed_vs2}")
            if collapse_flag is not False:
                errors.append("VENDI_CLONE_COLLAPSE_FLAG_TRUE")

    return {
        "status": "VALID" if not errors else "INVALID",
        "schema_id": schema_def.get("schemaId", SCHEMA_VERSION_EXPECTED),
        "package_id": payload.get("packageId"),
        "shot_count": len(shots),
        "computed_order2_vendi_score": computed_vs2,
        "allocated_model_credits": sum_model_credits,
        "actor_summary": actor_result.get("summary", {}),
        "error_count": len(errors),
        "errors": errors,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Validate a ShotSpec v2 JSON package across all 5 offline gates.")
    parser.add_argument("input", type=Path, help="Path to ShotSpec JSON file.")
    parser.add_argument("--schema", type=Path, default=None, help="Optional custom schema definition JSON path.")
    parser.add_argument("--json", action="store_true", help="Emit JSON validation report.")
    args = parser.parse_args(argv)

    raw = args.input.read_text(encoding="utf-8")
    payload = json.loads(raw)
    report = validate_shotspec_package(payload, raw_text=raw, source_label=str(args.input), schema_path=args.schema)

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(
            f"[{report['status']}] package={report['package_id']} shots={report['shot_count']} "
            f"vs2={report['computed_order2_vendi_score']} errors={report['error_count']}"
        )
        for err in report["errors"]:
            print(f"  - {err}")
    return 0 if report["status"] == "VALID" else 1


if __name__ == "__main__":
    sys.exit(main())
