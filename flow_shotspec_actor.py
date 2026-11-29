"""Apify Store Pay-Per-Event (PPE) Actor: flow-shotspec-validator.

100% offline deterministic ShotSpec JSON validator (zero external web calls).
"""

from __future__ import annotations

import asyncio
import inspect
import json
import math
import os
import re
import sys
from datetime import date
from typing import Any, Dict, List, Optional

PPE_EVENT_NAME = "shot-validated"
PPE_EVENT_PRICE_USD = 0.05
DEVELOPER_SHARE_RATIO = 0.80
DEVELOPER_NET_USD_PER_EVENT = round(PPE_EVENT_PRICE_USD * DEVELOPER_SHARE_RATIO, 4)

DEFAULT_WORDS_PER_SEC = 2.5
DEFAULT_MAX_SHOT_SEC = 8.0
MIN_ALLOCATED_SHOT_SEC = 4.0

SCHEDULE_CUTOFF_DATE = date(2026, 12, 5)
STANDARD_VEO_CREDITS_PER_SEC = 12.5
OMNI_FLASH_1_2_CREDITS_PER_SHOT = 2.0
VEO_3_1_LITE_CREDITS_PER_SEC_PRE = 1.25
VEO_3_1_LITE_CREDITS_PER_SEC_POST = 1.50

WORD_PATTERN = re.compile(r"[0-9A-Za-zÇĞİÖŞÜçğıöşü]+(?:['’][0-9A-Za-zÇĞİÖŞÜçğıöşü]+)?")
TR_SPECIFIC_CHARS = set("çğıöşüÇĞİÖŞÜ")
TR_COMMON_WORDS = {"ve", "bir", "bu", "için", "ile", "olarak", "gibi", "daha", "çok", "ama", "veya", "kadar", "sonra", "önce", "yeni", "merhaba", "bugün", "sahne", "çekim", "üretim", "ekip"}
FORBIDDEN_CURRENCY_SIGN = "\u0024"


def sanitize_text(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if FORBIDDEN_CURRENCY_SIGN in text:
        text = text.replace(FORBIDDEN_CURRENCY_SIGN, "USD ")
    return re.sub(r"\s+", " ", text).strip()


def extract_words(dialogue: str) -> List[str]:
    cleaned = sanitize_text(dialogue)
    return WORD_PATTERN.findall(cleaned) if cleaned else []


def detect_language(dialogue: str, explicit_lang: Optional[str] = None) -> str:
    if explicit_lang:
        norm = sanitize_text(explicit_lang).lower()
        if norm in ("tr", "turkish", "tr-tr", "türkçe", "turkce"):
            return "tr"
        if norm in ("en", "english", "en-us", "en-gb"):
            return "en"
    if any(ch in TR_SPECIFIC_CHARS for ch in dialogue):
        return "tr"
    if {w.lower() for w in extract_words(dialogue)} & TR_COMMON_WORDS:
        return "tr"
    return "en"


def parse_schedule_date(raw_date: Optional[str]) -> date:
    if not raw_date:
        return SCHEDULE_CUTOFF_DATE
    try:
        parts = [int(p) for p in sanitize_text(raw_date)[:10].split("-")]
        if len(parts) == 3:
            return date(parts[0], parts[1], parts[2])
    except ValueError:
        pass
    return SCHEDULE_CUTOFF_DATE


def compute_flow_credits(duration_sec: float, prod_date: date) -> Dict[str, Any]:
    eff_duration = max(float(duration_sec), MIN_ALLOCATED_SHOT_SEC)
    is_post = prod_date >= SCHEDULE_CUTOFF_DATE
    lite_rate = VEO_3_1_LITE_CREDITS_PER_SEC_POST if is_post else VEO_3_1_LITE_CREDITS_PER_SEC_PRE
    standard_credits = round(eff_duration * STANDARD_VEO_CREDITS_PER_SEC, 2)
    omni_flash_credits = round(OMNI_FLASH_1_2_CREDITS_PER_SHOT, 2)
    veo_lite_credits = round(eff_duration * lite_rate, 2)
    total_flow_credits = round(omni_flash_credits + veo_lite_credits, 2)
    saved_credits = round(max(0.0, standard_credits - total_flow_credits), 2)
    savings_pct = round((saved_credits / standard_credits) * 100.0, 2) if standard_credits > 0 else 0.0
    return {
        "pricing_schedule": "2026-12-05_VEO_3_1_LITE_OFFICIAL" if is_post else "PRE_2026-12-05_EARLY_ACCESS",
        "production_date": prod_date.isoformat(),
        "omni_flash_1_2_credits": omni_flash_credits,
        "veo_3_1_lite_credits": veo_lite_credits,
        "total_flow_credits": total_flow_credits,
        "standard_veo_3_1_credits": standard_credits,
        "saved_credits": saved_credits,
        "credit_savings_pct": savings_pct,
    }


def split_dialogue_into_chunks(dialogue: str, max_words_per_shot: int) -> List[str]:
    cleaned = sanitize_text(dialogue)
    if not cleaned:
        return [""]
    max_words = max(1, max_words_per_shot)
    if len(extract_words(cleaned)) <= max_words:
        return [cleaned]
    clauses = [c.strip() for c in re.split(r"(?<=[.!?;,:])\s+", cleaned) if c.strip()]
    chunks: List[str] = []
    current_parts: List[str] = []
    current_count = 0
    for clause in clauses:
        c_len = len(extract_words(clause))
        if c_len == 0:
            continue
        if c_len > max_words:
            if current_parts:
                chunks.append(" ".join(current_parts))
                current_parts, current_count = [], 0
            buf: List[str] = []
            buf_words = 0
            for tok in clause.split():
                tok_w = len(extract_words(tok))
                if buf and (buf_words + tok_w) > max_words:
                    chunks.append(" ".join(buf))
                    buf, buf_words = [tok], tok_w
                else:
                    buf.append(tok)
                    buf_words += tok_w
            if buf:
                current_parts, current_count = [" ".join(buf)], buf_words
        elif current_count + c_len <= max_words:
            current_parts.append(clause)
            current_count += c_len
        else:
            if current_parts:
                chunks.append(" ".join(current_parts))
            current_parts, current_count = [clause], c_len
    if current_parts:
        chunks.append(" ".join(current_parts))
    return chunks if chunks else [cleaned]


def resolve_budget_ceiling(payload: Dict[str, Any], env: Optional[Dict[str, str]] = None) -> Optional[int]:
    active_env = env if env is not None else os.environ
    candidates: List[int] = []
    raw_env_cap = active_env.get("ACTOR_MAX_PAID_DATASET_ITEMS")
    if raw_env_cap is not None and str(raw_env_cap).strip() != "":
        try:
            candidates.append(max(0, int(str(raw_env_cap).strip())))
        except ValueError:
            candidates.append(0)
    raw_input_cap = payload.get("maxPaidItems")
    if raw_input_cap is not None and str(raw_input_cap).strip() != "":
        try:
            candidates.append(max(0, int(raw_input_cap)))
        except (ValueError, TypeError):
            pass
    return min(candidates) if candidates else None


def build_validated_item(base_shot_id: str, part_index: int, total_parts: int, dialogue_chunk: str, requested_duration: Optional[float], max_shot_sec: float, words_per_sec: float, lang: str, visual_prompt: str, prod_date: date, was_split: bool) -> Dict[str, Any]:
    word_count = len(extract_words(dialogue_chunk))
    required_sec = round(word_count / words_per_sec, 2) if word_count > 0 else 0.0
    if was_split:
        allocated_sec = min(max_shot_sec, max(MIN_ALLOCATED_SHOT_SEC, float(math.ceil(required_sec))))
    elif requested_duration is not None and requested_duration > 0:
        allocated_sec = float(requested_duration)
    else:
        allocated_sec = min(max_shot_sec, max(MIN_ALLOCATED_SHOT_SEC, float(math.ceil(max(required_sec, MIN_ALLOCATED_SHOT_SEC)))))
    warnings: List[str] = []
    if required_sec > allocated_sec:
        warnings.append("DIALOGUE_EXCEEDS_ALLOCATED_DURATION")
    if allocated_sec > max_shot_sec:
        warnings.append("ALLOCATED_DURATION_EXCEEDS_MAX_SHOT_SEC")
    return {
        "shot_id": f"{base_shot_id}_P{part_index:02d}" if total_parts > 1 else base_shot_id,
        "parent_shot_id": base_shot_id,
        "part_index": part_index,
        "total_parts": total_parts,
        "language": lang,
        "dialogue": sanitize_text(dialogue_chunk),
        "visual_prompt": sanitize_text(visual_prompt),
        "word_count": word_count,
        "words_per_sec_rule": words_per_sec,
        "required_duration_sec": required_sec,
        "allocated_duration_sec": round(allocated_sec, 2),
        "max_shot_duration_sec": round(max_shot_sec, 2),
        "was_split": was_split,
        "is_valid": len(warnings) == 0,
        "warnings": warnings,
        **compute_flow_credits(allocated_sec, prod_date),
        "ppe_event_name": PPE_EVENT_NAME,
        "ppe_event_price_usd": PPE_EVENT_PRICE_USD,
        "developer_net_usd": DEVELOPER_NET_USD_PER_EVENT,
    }


def validate_shotspec_payload(payload: Optional[Dict[str, Any]], env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    safe_payload = payload if isinstance(payload, dict) else {}
    raw_shots = safe_payload.get("shots")
    if not isinstance(raw_shots, list) or len(raw_shots) == 0:
        return {"items": [], "summary": {"status": "EMPTY_INPUT_NO_CHARGE", "emitted_paid_items_count": 0, "dropped_by_budget_lock_count": 0, "budget_ceiling": resolve_budget_ceiling(safe_payload, env), "budget_lock_triggered": False, "total_ppe_gross_usd": 0.0, "total_developer_net_usd": 0.0}}
    words_per_sec = float(safe_payload.get("wordsPerSecond") or DEFAULT_WORDS_PER_SEC)
    max_shot_sec = max(MIN_ALLOCATED_SHOT_SEC, float(safe_payload.get("maxShotDurationSec") or DEFAULT_MAX_SHOT_SEC))
    auto_split = bool(safe_payload.get("autoSplitLongDialogue", True))
    prod_date = parse_schedule_date(safe_payload.get("productionDate"))
    budget_ceiling = resolve_budget_ceiling(safe_payload, env)
    max_words_per_shot = max(1, int(math.floor(max_shot_sec * words_per_sec)))

    candidate_items: List[Dict[str, Any]] = []
    for idx, raw_shot in enumerate(raw_shots, start=1):
        if not isinstance(raw_shot, dict):
            continue
        base_id = sanitize_text(raw_shot.get("shot_id")) or f"SHOT_{idx:03d}"
        dialogue = sanitize_text(raw_shot.get("dialogue"))
        visual_prompt = sanitize_text(raw_shot.get("visual_prompt"))
        lang = detect_language(dialogue, raw_shot.get("language"))
        req_dur = float(raw_shot["duration_sec"]) if raw_shot.get("duration_sec") is not None else None
        req_sec = len(extract_words(dialogue)) / words_per_sec if dialogue else 0.0
        if auto_split and req_sec > max_shot_sec:
            chunks = split_dialogue_into_chunks(dialogue, max_words_per_shot)
            for p_idx, chunk in enumerate(chunks, start=1):
                candidate_items.append(build_validated_item(base_id, p_idx, len(chunks), chunk, None, max_shot_sec, words_per_sec, lang, visual_prompt, prod_date, True))
        else:
            candidate_items.append(build_validated_item(base_id, 1, 1, dialogue, req_dur, max_shot_sec, words_per_sec, lang, visual_prompt, prod_date, False))

    emitted: List[Dict[str, Any]] = []
    dropped = 0
    locked = False
    for item in candidate_items:
        if budget_ceiling is not None and len(emitted) >= budget_ceiling:
            locked = True
            dropped += 1
            continue
        emitted.append(item)

    return {
        "items": emitted,
        "summary": {
            "status": "COMPLETED_WITH_BUDGET_LOCK" if locked else "COMPLETED_OK",
            "emitted_paid_items_count": len(emitted),
            "dropped_by_budget_lock_count": dropped,
            "budget_ceiling": budget_ceiling,
            "budget_lock_triggered": locked,
            "total_ppe_gross_usd": round(len(emitted) * PPE_EVENT_PRICE_USD, 4),
            "total_developer_net_usd": round(len(emitted) * DEVELOPER_NET_USD_PER_EVENT, 4),
        },
    }


async def run_apify_actor() -> Dict[str, Any]:
    try:
        from apify import Actor  # type: ignore
    except ImportError:
        raw_in = sys.stdin.read() if not sys.stdin.isatty() else "{}"
        res = validate_shotspec_payload(json.loads(raw_in or "{}"))
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return res

    async with Actor:
        actor_input = await Actor.get_input() or {}
        result = validate_shotspec_payload(actor_input)
        charge_fn = getattr(Actor, "charge", None)
        for item in result["items"]:
            if callable(charge_fn):
                c_res = charge_fn(event_name=PPE_EVENT_NAME, count=1)
                c_obj = await c_res if inspect.isawaitable(c_res) else c_res
                await Actor.push_data(item)
                if getattr(c_obj, "event_charge_limit_reached", False):
                    break
            else:
                await Actor.push_data(item)
        await Actor.set_value("VALIDATION_SUMMARY", result["summary"])
        return result


if __name__ == "__main__":
    asyncio.run(run_apify_actor())
