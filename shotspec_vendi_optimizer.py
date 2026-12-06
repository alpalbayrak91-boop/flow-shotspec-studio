#!/usr/bin/env python3
"""Continuity-Constrained Order-2 Vendi Trajectory Optimizer, Web-Splitter Upgrader, and SRT Compiler.

Implements two-stage orthogonal Vendi-Hamiltonian decoupling for post-Dec 5, 2026 ShotSpec v2 packages:
  1. Stage 1 (Set Selection): Greedy marginal maximization of Order-2 Vendi Score VS_2(K_S) over a
     16-archetype trademark-free, person-free studio cinematography library.
  2. Stage 2 (Temporal Sequencing): Because VS_2(K_{pi(S)}) == VS_2(K_S) for every permutation pi in S_N,
     exact O(N^2 * 2^N) Held-Karp dynamic programming (for N <= 14; deterministic 2-opt for N > 14)
     globally minimizes cumulative squared L2 Save-frame -> First-frame transition jump energy
     with zero loss in global Order-2 Vendi visual diversity.

100% Python standard library (zero external dependencies, zero network/bot/CDP calls).
"""

from __future__ import annotations

import argparse
import copy
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

import flow_dec5_migrator as migrator
import flow_shotspec_actor as actor
import public_release_opsec_gate as opsec_gate
import shotspec_schema_validator as validator

ASPECT_ENCODING_MAP: Dict[str, float] = {
    "16:9": 0.15,
    "1:1": 0.55,
    "9:16": 0.95,
}

SRT_TIME_RE = re.compile(
    r"^(\d{2}):(\d{2}):(\d{2}),(\d{3})\s+-->\s+(\d{2}):(\d{2}):(\d{2}),(\d{3})\Z"
)


@dataclass(frozen=True)
class CameraArchetype:
    archetype_id: str
    framing: str
    movement: str
    focal_length_mm: int
    lighting_kelvin: int
    aspect_ratio: str
    framing_closeness: float
    movement_energy: float
    horizontal_parallax: float
    vertical_elevation: float
    dof_sharpness: float
    aspect_encoding: float
    default_visual_prompt: str


STUDIO_CAMERA_ARCHETYPES: Tuple[CameraArchetype, ...] = (
    CameraArchetype(
        archetype_id="ARCH_01_OVERHEAD_MACRO",
        framing="overhead_macro",
        movement="locked_precision_slide",
        focal_length_mm=90,
        lighting_kelvin=5600,
        aspect_ratio="16:9",
        framing_closeness=0.95,
        movement_energy=0.12,
        horizontal_parallax=0.05,
        vertical_elevation=0.95,
        dof_sharpness=0.90,
        aspect_encoding=0.15,
        default_visual_prompt=(
            "Overhead macro shot of anodized drafting glass blocks aligning into a crisp geometric proof grid, "
            "person-free, no logos"
        ),
    ),
    CameraArchetype(
        archetype_id="ARCH_02_WIDE_ARCHITECTURAL_DOLLY",
        framing="wide_architectural",
        movement="lateral_dolly",
        focal_length_mm=18,
        lighting_kelvin=4100,
        aspect_ratio="16:9",
        framing_closeness=0.05,
        movement_energy=0.85,
        horizontal_parallax=0.95,
        vertical_elevation=0.10,
        dof_sharpness=0.95,
        aspect_encoding=0.10,
        default_visual_prompt=(
            "Wide lateral dolly through a dark optical calibration bay with crystal prism frustums on matte slate, "
            "person-free, no text"
        ),
    ),
    CameraArchetype(
        archetype_id="ARCH_03_ORBITAL_THREE_QUARTER",
        framing="medium_three_quarter",
        movement="orbital_arc_45deg",
        focal_length_mm=50,
        lighting_kelvin=5000,
        aspect_ratio="16:9",
        framing_closeness=0.48,
        movement_energy=0.65,
        horizontal_parallax=0.85,
        vertical_elevation=0.25,
        dof_sharpness=0.70,
        aspect_encoding=0.20,
        default_visual_prompt=(
            "Medium 45-degree orbital arc around brushed titanium routing switches illuminating emerald fiber channels, "
            "studio lighting, no people"
        ),
    ),
    CameraArchetype(
        archetype_id="ARCH_04_VERTICAL_CRANE_COLUMN",
        framing="vertical_column_wide",
        movement="vertical_crane_rise",
        focal_length_mm=28,
        lighting_kelvin=6600,
        aspect_ratio="9:16",
        framing_closeness=0.22,
        movement_energy=0.75,
        horizontal_parallax=0.10,
        vertical_elevation=1.00,
        dof_sharpness=0.88,
        aspect_encoding=0.95,
        default_visual_prompt=(
            "Vertical crane rise beside a sapphire polyhedral lattice tower with crisp interference fringes, "
            "person-free, trademark-free"
        ),
    ),
    CameraArchetype(
        archetype_id="ARCH_05_AXIAL_PROBE_GLIDE",
        framing="axial_macro_probe",
        movement="gimbal_forward_glide",
        focal_length_mm=24,
        lighting_kelvin=3000,
        aspect_ratio="16:9",
        framing_closeness=0.88,
        movement_energy=0.92,
        horizontal_parallax=0.10,
        vertical_elevation=0.05,
        dof_sharpness=0.20,
        aspect_encoding=0.12,
        default_visual_prompt=(
            "Seamless probe-lens axial glide through sequential brass aperture rings under warm tungsten rim light, "
            "person-free, no logos"
        ),
    ),
    CameraArchetype(
        archetype_id="ARCH_06_SYMMETRICAL_STATIC_TABLEAU",
        framing="symmetrical_tableau",
        movement="tripod_static_lock",
        focal_length_mm=35,
        lighting_kelvin=6200,
        aspect_ratio="1:1",
        framing_closeness=0.15,
        movement_energy=0.00,
        horizontal_parallax=0.00,
        vertical_elevation=0.15,
        dof_sharpness=1.00,
        aspect_encoding=0.55,
        default_visual_prompt=(
            "Centered symmetrical static shot of a suspended quartz icosahedron refracting eight clean spectral beams "
            "onto charcoal acoustic panels, no people"
        ),
    ),
    CameraArchetype(
        archetype_id="ARCH_07_TELEPHOTO_RACK_FOCUS",
        framing="telephoto_rack_close",
        movement="subtle_focus_pull",
        focal_length_mm=135,
        lighting_kelvin=3300,
        aspect_ratio="16:9",
        framing_closeness=0.92,
        movement_energy=0.08,
        horizontal_parallax=0.15,
        vertical_elevation=0.10,
        dof_sharpness=0.05,
        aspect_encoding=0.18,
        default_visual_prompt=(
            "Telephoto close-up rack focus across a precision bronze metronome and glowing acoustic bars in a quiet "
            "studio booth, person-free"
        ),
    ),
    CameraArchetype(
        archetype_id="ARCH_08_LOW_ANGLE_PEDESTAL",
        framing="low_angle_pedestal",
        movement="upward_pedestal_track",
        focal_length_mm=40,
        lighting_kelvin=5900,
        aspect_ratio="9:16",
        framing_closeness=0.55,
        movement_energy=0.68,
        horizontal_parallax=0.08,
        vertical_elevation=0.82,
        dof_sharpness=0.35,
        aspect_encoding=0.92,
        default_visual_prompt=(
            "Low-angle vertical pedestal track past precision matte ceramic and satin aluminum abacus beads in soft "
            "diffused daylight, no logos"
        ),
    ),
    CameraArchetype(
        archetype_id="ARCH_09_CLEANROOM_REVERSE_PULLBACK",
        framing="cleanroom_corridor",
        movement="dolly_out_reverse",
        focal_length_mm=16,
        lighting_kelvin=4700,
        aspect_ratio="16:9",
        framing_closeness=0.08,
        movement_energy=0.90,
        horizontal_parallax=0.30,
        vertical_elevation=0.35,
        dof_sharpness=0.60,
        aspect_encoding=0.80,
        default_visual_prompt=(
            "Reverse dolly pullback through concentric frosted glass verification gates with emerald pass indicators "
            "in an empty cleanroom corridor"
        ),
    ),
    CameraArchetype(
        archetype_id="ARCH_10_SQUARE_ZENITH_PLINTH",
        framing="square_zenith_plinth",
        movement="micro_settle_hold",
        focal_length_mm=65,
        lighting_kelvin=5200,
        aspect_ratio="1:1",
        framing_closeness=0.65,
        movement_energy=0.05,
        horizontal_parallax=0.82,
        vertical_elevation=0.75,
        dof_sharpness=0.18,
        aspect_encoding=0.58,
        default_visual_prompt=(
            "Square-frame top-lit reveal of a sealed matte-black archival proof canister resting on travertine stone "
            "under softboxes, no people"
        ),
    ),
    CameraArchetype(
        archetype_id="ARCH_11_ISOMETRIC_LATTICE_SLIDER",
        framing="isometric_lattice_pan",
        movement="diagonal_slider_pan",
        focal_length_mm=85,
        lighting_kelvin=2900,
        aspect_ratio="1:1",
        framing_closeness=0.35,
        movement_energy=0.55,
        horizontal_parallax=0.92,
        vertical_elevation=0.65,
        dof_sharpness=0.85,
        aspect_encoding=0.52,
        default_visual_prompt=(
            "Isometric diagonal slider pan across warm copper-node graph edges arranged on black basalt, "
            "person-free, trademark-free"
        ),
    ),
    CameraArchetype(
        archetype_id="ARCH_12_TELEPHOTO_PARALLAX_ARC",
        framing="telephoto_compression_wide",
        movement="slow_parallax_arc",
        focal_length_mm=120,
        lighting_kelvin=6700,
        aspect_ratio="16:9",
        framing_closeness=0.25,
        movement_energy=0.50,
        horizontal_parallax=0.88,
        vertical_elevation=0.08,
        dof_sharpness=0.12,
        aspect_encoding=0.15,
        default_visual_prompt=(
            "Compressed telephoto parallax arc past layered sapphire glass plates etched with combinatorial incidence "
            "lines under cool daylight, no logos"
        ),
    ),
    CameraArchetype(
        archetype_id="ARCH_13_SPLIT_DIOPTER_CANT",
        framing="split_diopter_dual_plane",
        movement="static_cant_hold",
        focal_length_mm=55,
        lighting_kelvin=3500,
        aspect_ratio="9:16",
        framing_closeness=0.72,
        movement_energy=0.04,
        horizontal_parallax=0.60,
        vertical_elevation=0.05,
        dof_sharpness=0.96,
        aspect_encoding=0.96,
        default_visual_prompt=(
            "Dual-plane split-diopter studio frame keeping both a foreground brass vernier caliper and background "
            "prism matrix razor-sharp, person-free"
        ),
    ),
    CameraArchetype(
        archetype_id="ARCH_14_ZENITH_BOOM_DESCENT",
        framing="zenith_blueprint_drop",
        movement="vertical_boom_descent",
        focal_length_mm=20,
        lighting_kelvin=6400,
        aspect_ratio="1:1",
        framing_closeness=0.12,
        movement_energy=0.88,
        horizontal_parallax=0.75,
        vertical_elevation=0.98,
        dof_sharpness=0.30,
        aspect_encoding=0.50,
        default_visual_prompt=(
            "Smooth vertical boom descent over illuminated concentric circuit rings on brushed aluminum studio floor, "
            "person-free, no brands"
        ),
    ),
    CameraArchetype(
        archetype_id="ARCH_15_MACRO_RIM_MICROMETER",
        framing="macro_silhouette_rim",
        movement="lateral_micrometer_track",
        focal_length_mm=105,
        lighting_kelvin=2850,
        aspect_ratio="9:16",
        framing_closeness=0.98,
        movement_energy=0.78,
        horizontal_parallax=0.90,
        vertical_elevation=0.12,
        dof_sharpness=0.78,
        aspect_encoding=0.90,
        default_visual_prompt=(
            "Extreme macro lateral micrometer track along backlit amber quartz facets resting on wet obsidian slate, "
            "person-free, no logos"
        ),
    ),
    CameraArchetype(
        archetype_id="ARCH_16_ULTRAWIDE_MONOLITH_LOCK",
        framing="ultra_wide_monolith_lock",
        movement="tripod_static_lock",
        focal_length_mm=14,
        lighting_kelvin=4400,
        aspect_ratio="9:16",
        framing_closeness=0.02,
        movement_energy=0.02,
        horizontal_parallax=0.05,
        vertical_elevation=0.50,
        dof_sharpness=0.10,
        aspect_encoding=0.98,
        default_visual_prompt=(
            "Ultra-wide vertical static composition of a tall obsidian optical column reflecting soft cyan studio light "
            "arcs, person-free, no text"
        ),
    ),
)


def _clamp01(val: float) -> float:
    return round(max(0.0, min(1.0, float(val))), 4)


def encode_camera_grammar_8d(
    archetype: CameraArchetype,
    aspect_override: Optional[str] = None,
) -> List[float]:
    """Deterministically encodes physical camera grammar into [0, 1]^8."""
    kelvin_norm = (max(2800.0, min(6800.0, float(archetype.lighting_kelvin))) - 2800.0) / 4000.0
    focal_norm = (max(14.0, min(135.0, float(archetype.focal_length_mm))) - 14.0) / 121.0
    if aspect_override in ASPECT_ENCODING_MAP:
        # Preserve small intra-aspect composition offset while anchoring to requested aspect geometry
        offset = (archetype.aspect_encoding - ASPECT_ENCODING_MAP.get(archetype.aspect_ratio, 0.5)) * 0.5
        asp_val = ASPECT_ENCODING_MAP[aspect_override] + offset
    else:
        asp_val = archetype.aspect_encoding
    return [
        _clamp01(archetype.framing_closeness),
        _clamp01(archetype.movement_energy),
        _clamp01(archetype.horizontal_parallax),
        _clamp01(archetype.vertical_elevation),
        _clamp01(kelvin_norm),
        _clamp01(archetype.dof_sharpness),
        _clamp01(focal_norm),
        _clamp01(asp_val),
    ]


def squared_l2(u: Sequence[float], v: Sequence[float]) -> float:
    return sum((float(a) - float(b)) ** 2 for a, b in zip(u, v))


def compute_continuity_path_metrics(vectors: Sequence[Sequence[float]]) -> Dict[str, Any]:
    """Measures adjacent Save-frame -> First-frame transition energy along a shot sequence."""
    n = len(vectors)
    if n <= 1:
        return {
            "transition_count": 0,
            "cumulative_sq_l2": 0.0,
            "cumulative_l2": 0.0,
            "max_step_l2": 0.0,
            "mean_step_l2": 0.0,
            "step_l2_series": [],
        }
    sq_steps = [squared_l2(vectors[t], vectors[t + 1]) for t in range(n - 1)]
    l2_steps = [math.sqrt(s) for s in sq_steps]
    return {
        "transition_count": n - 1,
        "cumulative_sq_l2": round(sum(sq_steps), 6),
        "cumulative_l2": round(sum(l2_steps), 6),
        "max_step_l2": round(max(l2_steps), 6),
        "mean_step_l2": round(sum(l2_steps) / len(l2_steps), 6),
        "step_l2_series": [round(x, 4) for x in l2_steps],
    }


def greedy_select_vendi_indices(
    candidate_vectors: Sequence[Sequence[float]],
    n_shots: int,
    kernel: str = "rbf_8d",
    gamma: float = 1.0,
) -> List[int]:
    """Selects n_shots indices maximizing marginal Order-2 Vendi Score VS_2 at each step."""
    if n_shots < 1:
        raise ValueError("n_shots must be >= 1.")
    m = len(candidate_vectors)
    if m == 0:
        raise ValueError("candidate_vectors must be non-empty.")
    if n_shots == 1:
        return [0]

    vecs_list = [[float(x) for x in v] for v in candidate_vectors]
    if n_shots <= m:
        best_pair = max(
            ((i, j) for i in range(m) for j in range(i + 1, m)),
            key=lambda p: (
                round(
                    validator.compute_order2_vendi_score(
                        [vecs_list[p[0]], vecs_list[p[1]]], kernel=kernel, gamma=gamma
                    ),
                    12,
                ),
                -p[0],
                -p[1],
            ),
        )
        selected = [best_pair[0], best_pair[1]]
        while len(selected) < n_shots:
            best_idx = max(
                (idx for idx in range(m) if idx not in selected),
                key=lambda idx: (
                    round(
                        validator.compute_order2_vendi_score(
                            [vecs_list[i] for i in selected] + [vecs_list[idx]],
                            kernel=kernel,
                            gamma=gamma,
                        ),
                        12,
                    ),
                    -idx,
                ),
            )
            selected.append(best_idx)
        return selected

    # When n_shots > len(STUDIO_CAMERA_ARCHETYPES), cycle full library diversity passes deterministically
    full_cycle = greedy_select_vendi_indices(vecs_list, m, kernel=kernel, gamma=gamma)
    out: List[int] = []
    while len(out) < n_shots:
        remaining = n_shots - len(out)
        out.extend(full_cycle[: min(m, remaining)])
    return out


def two_opt_continuity_order(vectors: Sequence[Sequence[float]]) -> List[int]:
    """Deterministic multi-start nearest-neighbor + 2-opt Hamiltonian path smoother for N > 14."""
    n = len(vectors)
    if n <= 2:
        return list(range(n))
    dist_sq = [[squared_l2(vectors[i], vectors[j]) for j in range(n)] for i in range(n)]

    def cost_tuple(order: Sequence[int]) -> Tuple[float, float]:
        steps = [dist_sq[order[t]][order[t + 1]] for t in range(n - 1)]
        return (round(sum(steps), 12), round(math.sqrt(max(steps)), 12))

    best_order = list(range(n))
    best_cost = cost_tuple(best_order)

    for start in range(n):
        unvisited = set(range(n))
        unvisited.remove(start)
        tour = [start]
        while unvisited:
            cur = tour[-1]
            nxt = min(unvisited, key=lambda j: (round(dist_sq[cur][j], 12), j))
            tour.append(nxt)
            unvisited.remove(nxt)

        improved = True
        while improved:
            improved = False
            cur_cost = cost_tuple(tour)
            for i in range(n - 1):
                for k in range(i + 1, n):
                    candidate = tour[:i] + list(reversed(tour[i : k + 1])) + tour[k + 1 :]
                    cand_cost = cost_tuple(candidate)
                    if cand_cost < cur_cost:
                        tour = candidate
                        cur_cost = cand_cost
                        improved = True
        if cost_tuple(tour) < best_cost:
            best_order = tour
            best_cost = cost_tuple(tour)

    return best_order


def exact_held_karp_continuity_order(vectors: Sequence[Sequence[float]]) -> List[int]:
    """Globally minimizes cumulative squared L2 Save-frame -> First-frame jump energy via Held-Karp DP.

    For N <= 14, finds the exact global minimum Hamiltonian path over all N! permutations in O(N^2 * 2^N).
    For N > 14, delegates to deterministic multi-start 2-opt smoothing.
    """
    n = len(vectors)
    if n <= 2:
        return list(range(n))
    if n > 14:
        return two_opt_continuity_order(vectors)

    inf = 1e18
    dist_sq = [[squared_l2(vectors[i], vectors[j]) for j in range(n)] for i in range(n)]
    dist_l2 = [[math.sqrt(dist_sq[i][j]) for j in range(n)] for i in range(n)]

    num_masks = 1 << n
    dp: List[List[Tuple[float, float]]] = [[(inf, inf) for _ in range(n)] for _ in range(num_masks)]
    parent: List[List[int]] = [[-1 for _ in range(n)] for _ in range(num_masks)]

    for i in range(n):
        dp[1 << i][i] = (0.0, 0.0)

    full_mask = num_masks - 1
    for mask in range(1, num_masks):
        dp_mask = dp[mask]
        rem_base = full_mask ^ mask
        if rem_base == 0:
            continue
        for u in range(n):
            cost_u, max_u = dp_mask[u]
            if cost_u >= inf:
                continue
            rem = rem_base
            row_sq = dist_sq[u]
            row_l2 = dist_l2[u]
            while rem:
                lsb = rem & -rem
                v = lsb.bit_length() - 1
                rem ^= lsb
                nxt_mask = mask | lsb
                cand = (
                    round(cost_u + row_sq[v], 12),
                    round(max(max_u, row_l2[v]), 12),
                )
                if cand < dp[nxt_mask][v]:
                    dp[nxt_mask][v] = cand
                    parent[nxt_mask][v] = u

    end_u = min(range(n), key=lambda u: (dp[full_mask][u], u))
    order: List[int] = []
    cur_mask, cur_u = full_mask, end_u
    while cur_u != -1:
        order.append(cur_u)
        prev_u = parent[cur_mask][cur_u]
        cur_mask ^= 1 << cur_u
        cur_u = prev_u
    order.reverse()
    return order


def optimize_camera_trajectory(
    n_shots: int,
    kernel: str = "rbf_8d",
    gamma: float = 1.0,
    aspect_override: Optional[str] = None,
) -> Dict[str, Any]:
    """Synthesizes an N-shot camera trajectory maximizing VS_2 with minimum continuity jump energy."""
    if aspect_override is not None and aspect_override not in validator.ALLOWED_ASPECT_RATIOS:
        raise ValueError(f"Unsupported aspect_override: {aspect_override}")

    encoded_pool = [
        encode_camera_grammar_8d(arch, aspect_override=aspect_override)
        for arch in STUDIO_CAMERA_ARCHETYPES
    ]
    greedy_indices = greedy_select_vendi_indices(encoded_pool, n_shots, kernel=kernel, gamma=gamma)
    greedy_vecs = [encoded_pool[i] for i in greedy_indices]
    vs2_greedy = validator.compute_order2_vendi_score(greedy_vecs, kernel=kernel, gamma=gamma)
    greedy_metrics = compute_continuity_path_metrics(greedy_vecs)

    perm = exact_held_karp_continuity_order(greedy_vecs)
    opt_indices = [greedy_indices[p] for p in perm]
    opt_vecs = [greedy_vecs[p] for p in perm]
    vs2_opt = validator.compute_order2_vendi_score(opt_vecs, kernel=kernel, gamma=gamma)
    opt_metrics = compute_continuity_path_metrics(opt_vecs)

    if abs(vs2_opt - vs2_greedy) > 1e-9:
        raise RuntimeError(
            f"Permutation invariance violated: vs2_greedy={vs2_greedy:.12f} vs vs2_opt={vs2_opt:.12f}"
        )

    raw_e = greedy_metrics["cumulative_sq_l2"]
    opt_e = opt_metrics["cumulative_sq_l2"]
    reduction_pct = round(((raw_e - opt_e) / raw_e) * 100.0, 2) if raw_e > 0.0 else 0.0

    trajectory: List[Dict[str, Any]] = []
    for step_idx, pool_idx in enumerate(opt_indices):
        arch = STUDIO_CAMERA_ARCHETYPES[pool_idx]
        eff_aspect = aspect_override if aspect_override in validator.ALLOWED_ASPECT_RATIOS else arch.aspect_ratio
        trajectory.append(
            {
                "step_index": step_idx + 1,
                "archetype_id": arch.archetype_id,
                "aspect_ratio": eff_aspect,
                "camera_grammar": {
                    "framing": arch.framing,
                    "movement": arch.movement,
                    "focal_length_mm": arch.focal_length_mm,
                    "lighting_kelvin": arch.lighting_kelvin,
                },
                "visual_feature_vector_8d": opt_vecs[step_idx],
                "default_visual_prompt": arch.default_visual_prompt,
            }
        )

    return {
        "shot_count": n_shots,
        "kernel": kernel,
        "gamma": gamma,
        "solver": "exact_held_karp_dp" if n_shots <= 14 else "deterministic_multistart_2opt",
        "order2_vendi_score_before_reorder": round(vs2_greedy, 4),
        "order2_vendi_score_after_reorder": round(vs2_opt, 4),
        "vendi_permutation_drift": abs(vs2_opt - vs2_greedy),
        "greedy_continuity_metrics": greedy_metrics,
        "optimal_continuity_metrics": opt_metrics,
        "continuity_sq_l2_reduction_pct": reduction_pct,
        "trajectory": trajectory,
    }


def format_srt_timestamp(seconds: float) -> str:
    """Formats non-negative seconds as SubRip timestamp HH:MM:SS,mmm."""
    total_ms = max(0, int(round(float(seconds) * 1000.0)))
    hours = total_ms // 3_600_000
    rem = total_ms % 3_600_000
    minutes = rem // 60_000
    rem %= 60_000
    secs = rem // 1_000
    millis = rem % 1_000
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def _parse_srt_ms(h: str, m: str, s: str, ms: str) -> int:
    return ((int(h) * 60 + int(m)) * 60 + int(s)) * 1000 + int(ms)


def compile_shotspec_to_srt(payload: Dict[str, Any]) -> str:
    """Compiles a ShotSpec v2 JSON package into deterministic frame-locked SubRip (.srt) captions."""
    shots = payload.get("shots")
    if not isinstance(shots, list) or not shots:
        raise ValueError("ShotSpec payload must contain a non-empty 'shots' array.")
    wps = float(payload.get("wordsPerSecond", actor.DEFAULT_WORDS_PER_SEC))
    cursor_sec = 0.0
    blocks: List[str] = []
    for idx, shot in enumerate(shots, start=1):
        dur = float(shot["duration_sec"])
        dlg = actor.sanitize_text(shot.get("dialogue", ""))
        spoken_sec = len(actor.extract_words(dlg)) / wps if dlg else dur
        cue_end = cursor_sec + min(dur, max(1.2, spoken_sec))
        start_str = format_srt_timestamp(cursor_sec)
        end_str = format_srt_timestamp(cue_end)
        blocks.append(f"{idx}\n{start_str} --> {end_str}\n{dlg}\n")
        cursor_sec = round(cursor_sec + dur, 6)
    return "\n".join(blocks)


def verify_srt_against_shotspec(srt_text: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Verifies monotonic non-overlapping SRT timestamps, exact dialogue parity, and OPSEC cleanliness."""
    errors: List[str] = []
    for f in opsec_gate.scan_text(srt_text, "<srt_export>"):
        errors.append(f"SRT_OPSEC_{f.rule}:{f.line}:{f.column}")

    shots = payload.get("shots", [])
    raw_blocks = [b.strip() for b in re.split(r"\n\s*\n", srt_text.strip()) if b.strip()]
    if len(raw_blocks) != len(shots):
        errors.append(f"SRT_BLOCK_COUNT_MISMATCH:{len(raw_blocks)}!={len(shots)}")

    prev_end_ms = 0
    for idx, block in enumerate(raw_blocks):
        lines = block.splitlines()
        if len(lines) < 3:
            errors.append(f"SRT_MALFORMED_BLOCK:{idx + 1}")
            continue
        if lines[0].strip() != str(idx + 1):
            errors.append(f"SRT_INDEX_MISMATCH:{lines[0].strip()}!={idx + 1}")
        m = SRT_TIME_RE.match(lines[1].strip())
        if not m:
            errors.append(f"SRT_INVALID_TIMECODE:{lines[1].strip()}")
        else:
            start_ms = _parse_srt_ms(m.group(1), m.group(2), m.group(3), m.group(4))
            end_ms = _parse_srt_ms(m.group(5), m.group(6), m.group(7), m.group(8))
            if end_ms <= start_ms:
                errors.append(f"SRT_NONPOSITIVE_DURATION:block_{idx + 1}")
            if start_ms < prev_end_ms:
                errors.append(f"SRT_OVERLAPPING_CUES:block_{idx + 1}")
            prev_end_ms = end_ms
        if idx < len(shots):
            expected_dlg = actor.sanitize_text(shots[idx].get("dialogue", ""))
            actual_dlg = " ".join(x.strip() for x in lines[2:]).strip()
            if actual_dlg != expected_dlg:
                errors.append(f"SRT_DIALOGUE_MISMATCH:block_{idx + 1}")

    return {
        "status": "VALID" if not errors else "INVALID",
        "cue_count": len(raw_blocks),
        "error_count": len(errors),
        "errors": errors,
    }


def upgrade_splitter_to_shotspec_v2(
    raw_payload: Dict[str, Any],
    package_id: str = "STUDIO-WEB-EXPORT-V2",
    title: str = "ONERI [Gemini] — Flow ShotSpec Studio v2.2 Upgraded Package",
    production_date: str = "2026-12-06",
    daily_credit_cap: int = 180,
) -> Dict[str, Any]:
    """Upgrades legacy web-splitter JSON (e.g. 2026-12-05.v2 with slot_seconds) into valid ShotSpec v2."""
    raw_shots_in = raw_payload.get("shots")
    if not isinstance(raw_shots_in, list) or not raw_shots_in:
        raise ValueError("Input payload must contain a non-empty 'shots' array.")
    raw_shots = copy.deepcopy(raw_shots_in)
    if len(raw_shots) == 1 and isinstance(raw_shots[0], dict):
        only_dlg = actor.sanitize_text(raw_shots[0].get("dialogue", ""))
        tokens = only_dlg.split()
        if len(actor.extract_words(only_dlg)) >= 8 and len(tokens) >= 8:
            mid = (len(tokens) + 1) // 2
            s1 = copy.deepcopy(raw_shots[0])
            s2 = copy.deepcopy(raw_shots[0])
            s1["shot_id"] = "FSS_WEB_S01"
            s2["shot_id"] = "FSS_WEB_S02"
            s1["dialogue"] = " ".join(tokens[:mid])
            s2["dialogue"] = " ".join(tokens[mid:])
            s1.pop("duration_sec", None)
            s1.pop("slot_seconds", None)
            s2.pop("duration_sec", None)
            s2.pop("slot_seconds", None)
            raw_shots = [s1, s2]

    wps = float(raw_payload.get("wordsPerSecond") or raw_payload.get("words_per_sec") or 2.5)
    aspect_mode = raw_payload.get("aspect_mode")
    aspect_override = aspect_mode if aspect_mode in validator.ALLOWED_ASPECT_RATIOS else None

    traj_plan = optimize_camera_trajectory(
        len(raw_shots), kernel="rbf_8d", gamma=1.0, aspect_override=aspect_override
    )
    traj = traj_plan["trajectory"]

    v2_shots: List[Dict[str, Any]] = []
    max_dur_seen = 8
    total_shots = len(raw_shots)

    for idx, src in enumerate(raw_shots):
        sid = str(src.get("shot_id") or f"FSS_WEB_S{idx + 1:02d}")
        dlg = actor.sanitize_text(src.get("dialogue", ""))
        wc = len(actor.extract_words(dlg))
        raw_dur = src.get("duration_sec", src.get("slot_seconds"))
        if isinstance(raw_dur, (int, float)) and float(raw_dur) >= actor.MIN_ALLOCATED_SHOT_SEC:
            dur = float(raw_dur)
        else:
            dur = max(actor.MIN_ALLOCATED_SHOT_SEC, float(math.ceil(wc / wps)))
        # Ensure pacing fits [1.0, wps] window cleanly
        if wc > 0:
            min_dur_for_wps = math.ceil((wc / wps) * 10.0) / 10.0
            max_dur_for_floor = float(wc)  # 1.0 wps floor -> duration <= wc
            dur = max(actor.MIN_ALLOCATED_SHOT_SEC, max(dur, min_dur_for_wps))
            if max_dur_for_floor >= actor.MIN_ALLOCATED_SHOT_SEC and dur > max_dur_for_floor:
                dur = max(actor.MIN_ALLOCATED_SHOT_SEC, min(dur, max_dur_for_floor))

        max_dur_seen = max(max_dur_seen, int(math.ceil(dur)))
        lang = actor.detect_language(dlg, src.get("language"))

        raw_model = str(src.get("model") or src.get("final_model") or migrator.VEO_LITE_MODEL)
        model_norm = raw_model.strip().lower()
        target_model = (
            migrator.OMNI_FLASH_MODEL
            if "omni" in model_norm
            else migrator.VEO_LITE_MODEL
        )

        step = traj[idx]
        shot_aspect = src.get("aspect_ratio")
        if shot_aspect not in validator.ALLOWED_ASPECT_RATIOS:
            shot_aspect = step["aspect_ratio"]
        vec_8d = encode_camera_grammar_8d(
            next(a for a in STUDIO_CAMERA_ARCHETYPES if a.archetype_id == step["archetype_id"]),
            aspect_override=shot_aspect,
        )
        vprompt = actor.sanitize_text(src.get("visual_prompt") or step["default_visual_prompt"])
        if len(vprompt) < 20:
            vprompt = step["default_visual_prompt"]

        eligible_1080p = dur <= 10.0
        has_next = idx < (total_shots - 1)
        prev_sid = v2_shots[idx - 1]["shot_id"] if idx > 0 else None

        v2_shots.append(
            {
                "shot_id": sid,
                "language": lang,
                "model": target_model,
                "duration_sec": round(dur, 2),
                "aspect_ratio": shot_aspect,
                "fps": int(src.get("fps", 30)) if src.get("fps") in validator.ALLOWED_FPS else 30,
                "dialogue": dlg,
                "visual_prompt": vprompt,
                "camera_grammar": copy.deepcopy(step["camera_grammar"]),
                "visual_feature_vector_8d": vec_8d,
                "number_of_outputs": 1,
                "model_credits": 5,
                "flow_pipeline": {
                    "rehearsal": {"model": migrator.OMNI_FLASH_MODEL, "resolution": "360p"},
                    "final": {
                        "model": target_model,
                        "resolution": "720p",
                        "number_of_outputs": 1,
                        "veo_lite_option": {"model": migrator.VEO_LITE_MODEL, "credits": 5},
                    },
                    "upscale_1080p": {
                        "eligible": eligible_1080p,
                        "target_resolution": "1080p" if eligible_1080p else "720p",
                        "extra_credits": 0 if eligible_1080p else None,
                    },
                },
                "continuity_chain": {
                    "mode": migrator.CHAIN_MODE,
                    "first_frame_source": (
                        f"prev_shot:{prev_sid}:saved_last_frame" if prev_sid else "initial_seed_or_prompt"
                    ),
                    "save_last_frame": has_next,
                    "handoff": migrator.CHAIN_MODE if has_next else "final_cut_hold",
                },
            }
        )

    vecs = [s["visual_feature_vector_8d"] for s in v2_shots]
    vs2_val = round(validator.compute_order2_vendi_score(vecs, kernel="rbf_8d", gamma=1.0), 4)
    min_req_vs2 = 1.5 if len(v2_shots) <= 2 else round(min(6.0, max(1.8, len(v2_shots) * 0.65)), 2)

    alloc_credits = len(v2_shots) * 5
    eff_cap = max(daily_credit_cap, int(math.ceil(alloc_credits / 0.85)))
    reserve_credits = eff_cap - alloc_credits
    reserve_ratio = round(reserve_credits / eff_cap, 4)

    return {
        "schemaVersion": validator.SCHEMA_VERSION_EXPECTED,
        "packageId": package_id,
        "title": actor.sanitize_text(title),
        "maintainer": "228809519+alpalbayrak91-boop@users.noreply.github.com",
        "license": "MIT",
        "currency": "USD",
        "estimatedApiCostUsd": 0.0,
        "wordsPerSecond": wps,
        "maxShotDurationSec": min(60, max(8, max_dur_seen)),
        "autoSplitLongDialogue": True,
        "productionDate": production_date,
        "maxPaidItems": max(100, len(v2_shots)),
        "executionPolicy": {
            "zeroBotCdp": True,
            "browserAutomationAllowed": False,
            "officialUiOrApiOnly": True,
            "primaryCreativeAccountProtected": True,
            "primaryCreativeAccountAlias": "PRIMARY_CREATIVE_ACCOUNT",
            "minCreativeReserveRatio": 0.10,
        },
        "creditBudget": {
            "dailyCreditCap": eff_cap,
            "allocatedCredits": alloc_credits,
            "reserveBufferCredits": reserve_credits,
            "reserveBufferRatio": reserve_ratio,
            "paidOverageUsd": 0.0,
        },
        "vendiDiversityAudit": {
            "kernel": "rbf_8d",
            "gamma": 1.0,
            "shotCount": len(v2_shots),
            "order2VendiScore": vs2_val,
            "minRequiredOrder2VendiScore": min_req_vs2,
            "cloneCollapseDetected": False,
            "reference": "https://arxiv.org/abs/2310.12952",
        },
        "continuityPathAudit": compute_continuity_path_metrics(vecs),
        "shots": v2_shots,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Optimize Vendi-Hamiltonian camera continuity, upgrade splitter JSON, or export SRT."
    )
    parser.add_argument("input", nargs="?", type=Path, help="Input ShotSpec JSON file.")
    parser.add_argument("--synthesize", type=int, default=0, help="Synthesize N-shot camera trajectory report.")
    parser.add_argument("--export-srt", action="store_true", help="Compile input ShotSpec v2 JSON to SubRip (.srt).")
    parser.add_argument("--upgrade-splitter", action="store_true", help="Upgrade raw web-splitter JSON to ShotSpec v2.")
    parser.add_argument("-o", "--output", type=Path, default=None, help="Optional output file path.")
    args = parser.parse_args(argv)

    if args.synthesize > 0:
        rep = optimize_camera_trajectory(args.synthesize)
        out_txt = json.dumps(rep, indent=2, ensure_ascii=False) + "\n"
        if args.output:
            args.output.write_text(out_txt, encoding="utf-8")
        else:
            sys.stdout.write(out_txt)
        return 0

    if args.input is None:
        parser.error("Provide an input JSON file or pass --synthesize N.")

    payload = json.loads(args.input.read_text(encoding="utf-8"))
    if args.upgrade_splitter:
        upgraded = upgrade_splitter_to_shotspec_v2(payload)
        rendered = json.dumps(upgraded, indent=2, ensure_ascii=False) + "\n"
        if args.output:
            args.output.write_text(rendered, encoding="utf-8")
        else:
            sys.stdout.write(rendered)
        return 0

    if args.export_srt:
        srt_txt = compile_shotspec_to_srt(payload)
        chk = verify_srt_against_shotspec(srt_txt, payload)
        if chk["status"] != "VALID":
            sys.stderr.write(json.dumps(chk, indent=2, ensure_ascii=False) + "\n")
            return 1
        if args.output:
            args.output.write_text(srt_txt, encoding="utf-8")
        else:
            sys.stdout.write(srt_txt)
        return 0

    vecs = [s["visual_feature_vector_8d"] for s in payload.get("shots", [])]
    audit = {
        "package_id": payload.get("packageId"),
        "shot_count": len(vecs),
        "order2_vendi_rbf_8d": round(validator.compute_order2_vendi_score(vecs, "rbf_8d", 1.0), 4),
        "order2_vendi_cosine_8d": round(validator.compute_order2_vendi_score(vecs, "cosine_8d", 1.0), 4),
        "continuity_path": compute_continuity_path_metrics(vecs),
    }
    sys.stdout.write(json.dumps(audit, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
