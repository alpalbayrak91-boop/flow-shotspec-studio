"""Zero-float integer cent/kurus suite for Code 302 exports & domestic B2B."""
from dataclasses import dataclass

BPS_DENOM = 10_000
EXPORT_TAX_CODE = "3065-KDVK-11/1-a-KOD-302"
DOMESTIC_TAX_CODE = "3065-KDVK-GENEL-20"
GVK_EXEMPTION_BPS = 8_000
DOMESTIC_VAT_BPS = 2_000
DEFAULT_INCOME_TAX_BPS = 1_500


def mul_bps_half_up(amount_minor: int, rate_bps: int) -> int:
    if type(amount_minor) is not int or type(rate_bps) is not int:
        raise TypeError("Strict int minor units and basis points required.")
    if amount_minor < 0 or rate_bps < 0:
        raise ValueError("Non-negative integer inputs required.")
    return (amount_minor * rate_bps + 5_000) // BPS_DENOM


def format_minor(amount_minor: int, currency: str) -> str:
    if type(amount_minor) is not int:
        raise TypeError("amount_minor must be int.")
    sign = "-" if amount_minor < 0 else ""
    major, rem = divmod(abs(amount_minor), 100)
    return f"{sign}{major}.{rem:02d} {currency}"


@dataclass(frozen=True)
class ExportSettlement:
    channel: str
    sku_code: str
    gross_cents: int
    fee_bps: int
    fixed_fee_cents: int
    platform_fee_cents: int
    payout_cents: int
    vat_bps: int
    vat_cents: int
    gvk_exempt_cents: int
    taxable_base_cents: int
    income_tax_bps: int
    income_tax_cents: int
    net_take_home_cents: int
    tax_code: str


@dataclass(frozen=True)
class DomesticB2BQuote:
    package_key: str
    title: str
    duration_spec: str
    subtotal_kurus: int
    vat_bps: int
    vat_kurus: int
    gross_total_kurus: int
    max_revisions: int
    extra_rev_fee_kurus: int
    scope_lock_rule: str
    tax_code: str


@dataclass(frozen=True)
class RevisionCharge:
    package_key: str
    included_limit: int
    requested_total: int
    billable_extra_count: int
    extra_subtotal_kurus: int
    extra_vat_kurus: int
    extra_gross_kurus: int


CHANNEL_SPECS = {
    "polar": {"tiers_usd": (29, 59), "fee_bps": 400, "fixed_fee_cents": 40},
    "upwork": {"tiers_usd": (220, 349, 590), "fee_bps": 1_000, "fixed_fee_cents": 0},
    "contra": {"tiers_usd": (220, 349, 590), "fee_bps": 0, "fixed_fee_cents": 0},
}

DOMESTIC_PACKAGES = {
    "RESTORAN_5D_QR_MENU": {
        "title": "5D Restoran QR Menu Sinematik Paket (20 Urun)",
        "duration_spec": "20x 6sn 9:16 + 1:1 MP4",
        "subtotal_kurus": 1_850_000,
        "max_revisions": 2,
        "extra_rev_fee_kurus": 250_000,
        "scope_lock_rule": "Tabak stil onayi sonrasi menu/tabak degisimi ek revizyona tabidir.",
    },
    "OSB_60S_FABRIKA_FILMI": {
        "title": "OSB Sanayi 60sn Hibrit Fabrika Tanitim Filmi",
        "duration_spec": "60sn 1920x1080 + 1080x1920 + SRT",
        "subtotal_kurus": 3_200_000,
        "max_revisions": 2,
        "extra_rev_fee_kurus": 400_000,
        "scope_lock_rule": "Senaryo/hat kilidi sonrasi ek kurgu talepleri ek ucrete tabidir.",
    },
    "LUKS_VILLA_YURUYUS_TURU": {
        "title": "Luks Villa Sinematik Yuruyus Turu",
        "duration_spec": "45sn 16:9 4K-Ready + 9:16 Reels",
        "subtotal_kurus": 2_400_000,
        "max_revisions": 1,
        "extra_rev_fee_kurus": 300_000,
        "scope_lock_rule": "Mimari rota onayi sonrasi yalniz 1 tur toplu renk/gecis revizyonu dahildir.",
    },
}


def compute_export_code302(channel: str, gross_usd: int, income_tax_bps: int = DEFAULT_INCOME_TAX_BPS) -> ExportSettlement:
    key = channel.lower()
    if key not in CHANNEL_SPECS:
        raise KeyError(f"Unsupported channel: {channel}")
    if type(gross_usd) is not int or gross_usd <= 0:
        raise ValueError("gross_usd must be a positive int.")
    spec = CHANNEL_SPECS[key]
    gross = gross_usd * 100
    fee = mul_bps_half_up(gross, spec["fee_bps"]) + spec["fixed_fee_cents"]
    payout = gross - fee
    exempt = mul_bps_half_up(payout, GVK_EXEMPTION_BPS)
    taxable = payout - exempt
    tax = mul_bps_half_up(taxable, income_tax_bps)
    return ExportSettlement(key, f"{key.upper()}_{gross_usd}_USD", gross, spec["fee_bps"], spec["fixed_fee_cents"], fee, payout, 0, 0, exempt, taxable, income_tax_bps, tax, payout - tax, EXPORT_TAX_CODE)


def build_all_export_matrix(income_tax_bps: int = DEFAULT_INCOME_TAX_BPS) -> list[ExportSettlement]:
    return [compute_export_code302(ch, tier, income_tax_bps=income_tax_bps) for ch, spec in CHANNEL_SPECS.items() for tier in spec["tiers_usd"]]


def quote_domestic_b2b(package_key: str) -> DomesticB2BQuote:
    if package_key not in DOMESTIC_PACKAGES:
        raise KeyError(f"Unknown package: {package_key}")
    p = DOMESTIC_PACKAGES[package_key]
    sub = p["subtotal_kurus"]
    vat = mul_bps_half_up(sub, DOMESTIC_VAT_BPS)
    return DomesticB2BQuote(package_key, p["title"], p["duration_spec"], sub, DOMESTIC_VAT_BPS, vat, sub + vat, p["max_revisions"], p["extra_rev_fee_kurus"], p["scope_lock_rule"], DOMESTIC_TAX_CODE)


def evaluate_domestic_revisions(package_key: str, requested_total: int) -> RevisionCharge:
    if type(requested_total) is not int or requested_total < 0:
        raise ValueError("requested_total must be a non-negative int.")
    q = quote_domestic_b2b(package_key)
    extra = requested_total - q.max_revisions if requested_total > q.max_revisions else 0
    sub = extra * q.extra_rev_fee_kurus
    vat = mul_bps_half_up(sub, DOMESTIC_VAT_BPS)
    return RevisionCharge(package_key, q.max_revisions, requested_total, extra, sub, vat, sub + vat)


def render_summary_report() -> str:
    out = ["=== EXPORT CODE 302 (0% VAT + GVK 89/1-13 80% EXEMPTION, 15% BRACKET) ==="]
    for r in build_all_export_matrix():
        out.append(f"{r.sku_code:14s} | Gross: {format_minor(r.gross_cents, 'USD'):10s} | Payout: {format_minor(r.payout_cents, 'USD'):10s} | Net: {format_minor(r.net_take_home_cents, 'USD')}")
    for k in DOMESTIC_PACKAGES:
        q = quote_domestic_b2b(k)
        out.append(f"{q.package_key:23s} | Net: {format_minor(q.subtotal_kurus, 'TRY'):12s} | Gross: {format_minor(q.gross_total_kurus, 'TRY'):12s}")
    return "\n".join(out)
