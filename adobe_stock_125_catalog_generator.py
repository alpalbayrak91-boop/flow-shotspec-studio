#!/usr/bin/env python3
"""Adobe Stock 2026 Generative AI B-Roll 125-Clip CSV Generator & Compliance Auditor."""

import csv
from pathlib import Path
import re

MAX_TITLE_LEN = 190
MAX_KEYWORDS = 49

BANNED_PERSONS = {"elon musk", "sam altman", "steve jobs", "tim cook", "jensen huang", "jeff bezos", "greg rutkowski", "wes anderson", "roger deakins", "zaha hadid", "tadao ando", "norman foster", "frank gehry", "le corbusier", "santiago calatrava"}
BANNED_BRANDS = {"google", "apple", "microsoft", "amazon", "aws", "tesla", "nvidia", "intel", "amd", "cisco", "ibm", "oracle", "meta", "openai", "sora", "midjourney", "runway", "adobe", "siemens", "fanuc", "kuka", "abb", "boston dynamics", "maersk", "dhl", "fedex", "ups", "scania", "volvo", "mercedes", "iphone", "macbook", "ipad", "windows", "youtube"}
BANNED_LANDMARKS = {"eiffel tower", "burj khalifa", "empire state building", "chrysler building", "louvre pyramid", "sydney opera house", "marina bay sands", "guggenheim", "space needle", "hollywood sign", "disneyland", "taipei 101", "the shard", "one world trade", "golden gate bridge", "tower bridge", "petronas towers"}

CAMERAS = [("Slow dolly shot of", "dolly shot"), ("Smooth tracking view across", "tracking shot"), ("Macro close-up capturing", "macro"), ("Wide cinematic angle showing", "wide shot"), ("Low-angle perspective of", "low angle")]
LIGHTING = [("under soft diffused studio lighting", "soft lighting"), ("illuminated by warm golden rim light", "warm light"), ("with crisp tungsten and cyan accents", "cool lighting"), ("bathed in clean natural daylight", "daylight"), ("with subtle volumetric atmospheric haze", "volumetric light")]
COMMON_KW = "b-roll, 4k, no people, commercial, generative ai, modern"

VERTICALS = [
    ("industrial_automation", "11", "industrial automation, manufacturing, industry 4.0, robotics, engineering, factory, smart factory, precision, machinery, production line, workflow, innovation", [
        ("six-axis robotic arm welding brushed steel chassis", "robotic arm, welding, steel, chassis"),
        ("automated optical scanner inspecting circuit boards", "optical inspection, pcb, circuit board, quality control"),
        ("precision CNC spindle milling anodized aluminum block", "cnc, milling, aluminum, machining"),
        ("synchronized gantry sorting sterile glass vials", "pick and place, gantry, vials, cleanroom"),
        ("autonomous mobile robot gliding on clean factory floor", "amr, autonomous robot, factory floor, smart manufacturing"),
    ]),
    ("clean_energy", "19", "clean energy, renewable energy, sustainability, green power, net zero, decarbonization, electricity, environment, climate tech, infrastructure, energy transition, utility", [
        ("bifacial solar panels tilting toward morning horizon", "solar panels, photovoltaic, solar farm, sunlight"),
        ("offshore wind turbine blades rotating above ocean swells", "wind turbine, offshore wind, ocean, blades"),
        ("utility-scale battery storage units in desert substation", "battery storage, grid storage, substation, energy storage"),
        ("green hydrogen electrolyzer stainless piping and gauges", "green hydrogen, electrolyzer, piping, clean fuel"),
        ("geothermal steam heat exchanger condensers in valley", "geothermal, heat exchanger, steam, valley"),
    ]),
    ("logistics_supply_chain", "21", "logistics, supply chain, warehouse, distribution, shipping, freight, cargo, transportation, fulfillment center, global trade, automation, inventory, efficiency", [
        ("high-bay automated shuttle retrieving barcoded pallets", "asrs, pallet, high bay, storage shuttle"),
        ("conveyor diverter routing brown cardboard parcels", "conveyor belt, parcels, sorting, fulfillment"),
        ("intermodal container gantry cranes at twilight port", "container port, gantry crane, intermodal, dock"),
        ("electric freight trucks docked at cross-docking bays", "electric truck, loading dock, cross docking, fleet"),
        ("cold-chain insulated aisle with digital telemetry display", "cold chain, refrigerated, telemetry, storage"),
    ]),
    ("minimalist_architectural_light", "2", "minimalist architecture, architectural light, interior design, sunlight, shadow play, modern architecture, minimalism, serene, calm, clean lines, aesthetic, zen", [
        ("sunbeams casting sharp geometric shadows on concrete wall", "concrete wall, sunbeams, geometric shadows, brutalist"),
        ("travertine stone colonnade reflecting calm courtyard basin", "travertine, colonnade, courtyard, water reflection"),
        ("minimalist white spiral staircase under circular skylight", "spiral staircase, skylight, white interior, curves"),
        ("frosted glass corridor panels diffusing warm sunrays", "frosted glass, corridor, diffused light, translucent"),
        ("slatted timber pavilion louvers casting rhythmic floor lines", "timber louvers, pavilion, wood slats, shadow lines"),
    ]),
    ("abstract_data_center", "19", "data center, cloud computing, cybersecurity, network, digital infrastructure, artificial intelligence, big data, server room, enterprise, futuristic, computing, high speed", [
        ("fiber optic patch cables pulsing with cyan light in rack", "fiber optic, server rack, light trails, patch cables"),
        ("liquid-cooled compute blades humming inside dark aisle", "liquid cooling, compute blades, server aisle, hardware"),
        ("symmetric rows of matte black servers with amber LEDs", "cloud servers, led indicators, aisle, data hall"),
        ("optical transceiver modules gleaming on network switch", "transceiver, network switch, bandwidth, connectivity"),
        ("modular supercomputer cabinets in clean containment pod", "supercomputer, containment pod, modular, hpc"),
    ]),
]


class ComplianceError(ValueError):
    """Raised when an Adobe Stock catalog entry fails compliance rules."""


def _rx(terms: set[str]) -> re.Pattern[str]:
    return re.compile(r"\b(?:" + "|".join(sorted((re.escape(t) for t in terms), key=len, reverse=True)) + r")\b", re.I)


CHECKS = (("person name", _rx(BANNED_PERSONS)), ("trademark/brand", _rx(BANNED_BRANDS)), ("copyrighted landmark", _rx(BANNED_LANDMARKS)))


def validate_row(row: dict[str, str], seen_titles: set[str], seen_files: set[str]) -> None:
    if any(ord(ch) == 36 for v in row.values() for ch in str(v)):
        raise ComplianceError(f"Forbidden currency char in {row.get('Filename')}")
    fname, title = row.get("Filename", "").strip(), row.get("Title", "").strip()
    kw_raw, cat = row.get("Keywords", "").strip(), row.get("Category", "").strip()
    if not fname or fname in seen_files:
        raise ComplianceError(f"Invalid or duplicate Filename: {fname}")
    if not (1 <= len(title) <= MAX_TITLE_LEN) or title.lower() in seen_titles:
        raise ComplianceError(f"Invalid or duplicate Title: {title}")
    if not cat.isdigit() or not (1 <= int(cat) <= 21):
        raise ComplianceError(f"Invalid Category ID: {cat}")
    kws = [k.strip() for k in kw_raw.split(",") if k.strip()]
    if not (5 <= len(kws) <= MAX_KEYWORDS) or len({k.lower() for k in kws}) != len(kws):
        raise ComplianceError(f"Invalid keywords in {fname}")
    haystack = f"{title} , {kw_raw}"
    for kind, pattern in CHECKS:
        hit = pattern.search(haystack)
        if hit:
            raise ComplianceError(f"Prohibited {kind} '{hit.group(0)}' in {fname}")
    seen_files.add(fname)
    seen_titles.add(title.lower())


def validate_catalog(rows: list[dict[str, str]], expected_count: int | None = 125) -> None:
    if expected_count is not None and len(rows) != expected_count:
        raise ComplianceError(f"Expected {expected_count} rows, got {len(rows)}")
    seen_t, seen_f = set(), set()
    for row in rows:
        validate_row(row, seen_t, seen_f)


def build_catalog() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    idx = 1
    for slug, cat, v_kw, subjects in VERTICALS:
        for s_i, (subj, s_kw) in enumerate(subjects):
            for c_i, (cam, c_kw) in enumerate(CAMERAS):
                light, l_kw = LIGHTING[(s_i * 2 + c_i) % len(LIGHTING)]
                kws: list[str] = []
                for tok in f"{s_kw}, {c_kw}, {l_kw}, {v_kw}, {COMMON_KW}".split(","):
                    norm = tok.strip().lower()
                    if norm and norm not in kws:
                        kws.append(norm)
                rows.append({"Filename": f"as2026_{idx:03d}_{slug}.mp4", "Title": f"{cam} {subj} {light}, 4K commercial B-roll", "Keywords": ", ".join(kws[:MAX_KEYWORDS]), "Category": cat, "Releases": ""})
                idx += 1
    validate_catalog(rows, expected_count=125)
    return rows


def write_catalog_csv(output_path: Path) -> list[dict[str, str]]:
    rows = build_catalog()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["Filename", "Title", "Keywords", "Category", "Releases"])
        writer.writeheader()
        writer.writerows(rows)
    return rows
