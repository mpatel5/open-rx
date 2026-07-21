"""Clinical-value cost optimization findings for the clinician report."""

from __future__ import annotations

import re

_STRENGTH_UNIT_RE = re.compile(
    r"(\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?)?)\s*(mg|mcg|g|ml|unit|units|%)(?=/|\b)",
    re.IGNORECASE,
)
_STRENGTH_FROM_RAW_RE = re.compile(
    r"(\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?)?\s*(?:mg|mcg|g|ml|unit|units|%)(?:/\w+)?)",
    re.IGNORECASE,
)
_NAME_BEFORE_STRENGTH_RE = re.compile(r"^(.+?)\s+(?=\d)")


def _monthly_price(item: dict) -> float | None:
    return monthly_price(item)


def estimate_regimen_monthly_cost(cost_report: dict | None) -> float | None:
    """Sum one monthly fill per priced medication in the cost report."""
    total = 0.0
    priced = 0
    for item in (cost_report or {}).get("cost_items") or []:
        monthly = monthly_price(item)
        if monthly is not None:
            total += monthly
            priced += 1
    return round(total, 2) if priced else None


def filter_cost_report(cost_report: dict | None, remove_tokens: set[str]) -> dict:
    """Return a cost report with removed medications excluded."""
    report = dict(cost_report or {})
    items = []
    for item in report.get("cost_items") or []:
        generic = (item.get("generic_name") or "").lower()
        raw = (item.get("raw_name") or "").lower()
        if any(token in generic or token in raw for token in remove_tokens):
            continue
        items.append(item)
    report["cost_items"] = items
    report["total_medications_checked"] = len(items)
    report["medications_with_costplus_matches"] = sum(
        1 for item in items if item.get("match_count", 0) > 0
    )
    report["estimated_monthly_regimen_cost"] = estimate_regimen_monthly_cost(report)
    return report


def _normalize_strength_display(strength: str | None) -> str:
    if not strength:
        return ""
    text = re.sub(r"\s+", " ", str(strength).strip())
    text = _STRENGTH_UNIT_RE.sub(
        lambda match: f"{match.group(1)} {match.group(2).lower()}",
        text,
    )
    return re.sub(r"\s+", " ", text).strip()


def _normalize_form_display(form: str | None) -> str:
    if not form:
        return ""
    return re.sub(r"\s+", " ", str(form).strip()).lower()


def _product_name_base(raw: str | None) -> str:
    text = str(raw or "").strip()
    if not text:
        return ""
    match = _NAME_BEFORE_STRENGTH_RE.match(text)
    if match:
        return match.group(1).strip()
    return text


def _strength_from_raw(raw: str | None) -> str | None:
    match = _STRENGTH_FROM_RAW_RE.search(str(raw or ""))
    return match.group(1).strip() if match else None


def _detail_in_text(text: str, detail: str) -> bool:
    if not text or not detail:
        return False
    compact_text = re.sub(r"\s+", "", text.lower())
    compact_detail = re.sub(r"\s+", "", detail.lower())
    return compact_detail in compact_text


def format_product_label(
    display: str | None,
    strength: str | None = None,
    form: str | None = None,
) -> str:
    """Patient-facing name + strength + form with consistent spacing and casing."""
    name = str(display or "").strip()
    parts: list[str] = []
    if name:
        parts.append(name)
    strength_disp = _normalize_strength_display(strength)
    if strength_disp and not _detail_in_text(name, strength_disp):
        parts.append(strength_disp)
    form_disp = _normalize_form_display(form)
    if form_disp and not _detail_in_text(name, form_disp):
        parts.append(form_disp)
    return " ".join(parts)


def _catalog_product_label(best: dict | None) -> str | None:
    if not best:
        return None
    display = str(best.get("display_name") or "").strip()
    if not display:
        return None
    return format_product_label(
        display,
        best.get("strength"),
        best.get("form"),
    ) or None


def _user_quantity_label(med: dict | None) -> str | None:
    med = med or {}
    for key in ("pack_label", "sample_pack_size", "prescribed_pack_size", "pack_size"):
        value = med.get(key)
        if value is not None and str(value).strip():
            return str(value).strip().lower()
    return None


def _catalog_quantity_label(price_match: dict | None) -> str | None:
    match = price_match or {}
    for key in ("sample_pack_size", "pack_size"):
        value = match.get(key)
        if value is not None and str(value).strip():
            return str(value).strip().lower()
    return None


def _days_supply_from_quantity_label(label: str | None, form: str | None = None) -> int | None:
    text = str(label or "").strip().lower()
    if not text:
        return None
    day_match = re.search(r"(\d+)\s*-?\s*day", text)
    if day_match:
        return int(day_match.group(1))
    count_match = re.search(r"(\d+)\s*(count|tablets?|capsules?|caps?|tabs?|ea)\b", text)
    if count_match:
        return int(float(count_match.group(1)))
    if re.search(r"\b1\b", text) and any(
        token in text for token in ("inhaler", "pen", "device", "actuat", "diskus", "ellipta")
    ):
        return 30
    form_text = str(form or "").strip().lower()
    if re.search(r"\b1\b", text) and any(
        token in form_text for token in ("inhaler", "pen", "device", "actuat")
    ):
        return 30
    return None


def _days_supply_label(days: int | None) -> str | None:
    if days is None:
        return None
    return f"{days}-day supply"


def _pricing_basis_fields(med: dict | None, price_match: dict | None) -> dict[str, str | None]:
    user_quantity = _user_quantity_label(med)
    catalog_quantity = _catalog_quantity_label(price_match)
    form = (price_match or {}).get("form")
    if user_quantity:
        return {
            "quantity_label": user_quantity,
            "days_supply_label": _days_supply_label(
                _days_supply_from_quantity_label(user_quantity, form),
            ),
        }
    days = _days_supply_from_quantity_label(catalog_quantity, form)
    return {
        "quantity_label": None,
        "days_supply_label": _days_supply_label(days),
    }


def _is_generic_catalog_match(match: dict | None) -> bool:
    if not match:
        return False
    brand_generic = (match.get("brand_generic") or "").strip().lower()
    return brand_generic in {"generic", "gen"}


def _match_monthly_price(match: dict | None) -> float | None:
    if not match:
        return None
    price = match.get("price_without_shipping") or match.get("price_with_shipping")
    if price is None:
        return None
    return float(price)


def _first_token(name: str | None) -> str:
    return str(name or "").strip().lower().split()[0] if str(name or "").strip() else ""


def classify_prescription_kind(
    med: dict | None,
    *,
    item: dict | None = None,
) -> str:
    """Return ``brand`` or ``generic`` for how the patient named their medicine."""
    med = med or {}
    item = item or {}
    tty = (med.get("term_type") or "").upper()
    if tty in {"BN", "SBD"}:
        return "brand"

    from backend.services.llm.brand_map import BRAND_TO_GENERIC

    raw = str(med.get("raw_name") or item.get("raw_name") or "").strip().lower()
    generic = str(med.get("generic_name") or item.get("generic_name") or "").strip().lower()

    token = _first_token(raw)
    if token in BRAND_TO_GENERIC:
        return "brand"

    for brand in (med.get("related") or {}).get("BN") or []:
        brand_low = str(brand).strip().lower()
        if brand_low and (raw == brand_low or raw.startswith(f"{brand_low} ") or brand_low in raw):
            return "brand"

    if any(marker in raw for marker in (" diskus", " ellipta", " respimat")):
        if not generic or generic.split()[0] not in raw.split():
            return "brand"

    if tty in {"IN", "SCD", "SCDC", "GPCK"}:
        return "generic"
    if generic and raw and (raw == generic or raw.startswith(f"{generic} ")):
        return "generic"
    return "generic"


def _generic_catalog_match(item: dict) -> dict | None:
    best = item.get("best_match") or {}
    if _is_generic_catalog_match(best):
        return best
    for alt in item.get("alternatives") or []:
        if _is_generic_catalog_match(alt):
            return alt
    return None


def _brand_catalog_match(item: dict) -> dict | None:
    best = item.get("best_match") or {}
    if best and not _is_generic_catalog_match(best):
        return best
    for alt in item.get("alternatives") or []:
        if alt and not _is_generic_catalog_match(alt):
            return alt
    return None


def _medication_for_cost_item(medications: list[dict] | None, item: dict) -> dict | None:
    raw = str(item.get("raw_name") or "").strip().lower()
    generic = str(item.get("generic_name") or "").strip().lower()
    for med in medications or []:
        med_raw = str(med.get("raw_name") or "").strip().lower()
        med_gen = str(med.get("generic_name") or "").strip().lower()
        if raw and med_raw == raw:
            return med
        if generic and med_gen == generic and (not raw or raw == med_raw):
            return med
    return None


def _patient_medication_label(
    med: dict | None,
    item: dict,
    price_match: dict | None = None,
) -> str:
    med = med or {}
    item = item or {}
    price_match = price_match or {}
    raw = str(med.get("raw_name") or item.get("raw_name") or "").strip()
    fallback = str(item.get("raw_name") or item.get("generic_name") or "Medication").strip()
    display = _product_name_base(raw) if raw else fallback
    if not display:
        display = fallback

    strength = (
        med.get("prescribed_strength")
        or med.get("strength")
        or price_match.get("strength")
        or _strength_from_raw(raw)
    )
    form = (
        med.get("prescribed_form")
        or med.get("form")
        or price_match.get("form")
    )
    label = format_product_label(display, strength, form)
    return label or fallback


def priced_match_for_cost_item(item: dict, med: dict | None = None) -> dict | None:
    """Pick the catalog row used for patient-facing cash price."""
    prescription_kind = classify_prescription_kind(med, item=item)
    generic_match = _generic_catalog_match(item)
    brand_match = _brand_catalog_match(item)
    if prescription_kind == "brand":
        if generic_match:
            return generic_match
        if brand_match:
            return brand_match
        return item.get("best_match")
    return generic_match or brand_match or item.get("best_match")


def monthly_price(item: dict, med: dict | None = None) -> float | None:
    """Treat the selected Cost Plus match as one monthly fill estimate."""
    return _match_monthly_price(priced_match_for_cost_item(item, med))


def build_medication_price_list(
    cost_report: dict | None,
    medications: list[dict] | None = None,
) -> list[dict]:
    """Per-medication monthly fill estimates from Cost Plus matches."""
    prices: list[dict] = []
    for item in (cost_report or {}).get("cost_items") or []:
        med = _medication_for_cost_item(medications, item)
        prescription_kind = classify_prescription_kind(med, item=item)
        generic_match = _generic_catalog_match(item)
        price_match = priced_match_for_cost_item(item, med)

        if prescription_kind == "brand":
            generic_available = generic_match is not None
            equivalent_generic_product = (
                _catalog_product_label(generic_match) if generic_match else None
            )
        else:
            generic_available = None
            equivalent_generic_product = None

        monthly = _match_monthly_price(price_match)
        catalog_product = _catalog_product_label(price_match)
        pricing_basis = _pricing_basis_fields(med, price_match)
        prices.append({
            "medication": _patient_medication_label(med, item, price_match),
            "generic_name": item.get("generic_name"),
            "prescription_kind": prescription_kind,
            "generic_available": generic_available,
            "equivalent_generic_product": equivalent_generic_product,
            "estimated_monthly_cost": round(monthly, 2) if monthly is not None else None,
            "match_display": (price_match or {}).get("display_name"),
            "catalog_product": catalog_product,
            "strength": (price_match or {}).get("strength"),
            "form": (price_match or {}).get("form"),
            "quantity_label": pricing_basis["quantity_label"],
            "days_supply_label": pricing_basis["days_supply_label"],
            "catalog_price": (price_match or {}).get("price_without_shipping")
            or (price_match or {}).get("price_with_shipping"),
            "price_source": item.get("source") or "Cost Plus Drugs",
            "has_price": monthly is not None,
        })
    prices.sort(
        key=lambda entry: (
            entry.get("estimated_monthly_cost") is None,
            -(entry.get("estimated_monthly_cost") or 0),
            (entry.get("medication") or "").lower(),
        ),
    )
    return prices


def _med_key(med: dict) -> str:
    return (med.get("generic_name") or med.get("raw_name") or "").strip().lower()


def build_cost_optimization_report(
    *,
    cost_report: dict | None,
    medications: list[dict] | None,
    duplicate_therapy_report: dict | None = None,
    guideline_report: dict | None = None,
    patient: dict | None = None,
    deprescribing_report: dict | None = None,
    combination_report: dict | None = None,
) -> dict:
    cost_items = (cost_report or {}).get("cost_items") or []
    patient = patient or {}
    conditions = " ".join(patient.get("conditions") or []).lower()
    egfr = (patient.get("labs") or {}).get("egfr")

    opportunities: list[dict] = []
    monthly_total = 0.0
    priced_count = 0

    price_by_generic = {
        (item.get("generic_name") or "").lower(): item
        for item in cost_items
        if item.get("generic_name")
    }

    for item in cost_items:
        monthly = _monthly_price(item)
        if monthly is not None:
            monthly_total += monthly
            priced_count += 1

    for dup in (duplicate_therapy_report or {}).get("duplicates") or []:
        classes = dup.get("shared_therapeutic_classes") or []
        if "statin" not in classes:
            continue
        drug1 = dup.get("drug1") or dup.get("generic1") or "Statin A"
        drug2 = dup.get("drug2") or dup.get("generic2") or "Statin B"
        opportunities.append({
            "priority": "high",
            "medication": f"{drug1} + {drug2}",
            "issue": "Duplicate statin therapy",
            "current": "Two HMG-CoA reductase inhibitors on the regimen",
            "alternative": "Continue one guideline-appropriate statin; discontinue the other",
            "estimated_savings_note": "Eliminates duplicate acquisition cost and reduces myopathy risk",
            "rationale": (
                "Duplicate statin therapy is rarely indicated. Removing one agent reduces "
                "cost and safety burden without sacrificing lipid management if the remaining "
                "statin is appropriately dosed."
            ),
            "clinical_value": True,
        })

    glipizide_item = price_by_generic.get("glipizide")
    if glipizide_item and ("ckd" in conditions or (egfr is not None and egfr < 60)):
        opportunities.append({
            "priority": "moderate",
            "medication": glipizide_item.get("raw_name") or "Glipizide",
            "issue": "Low acquisition cost but higher hypoglycemia risk",
            "current": "Sulfonylurea therapy",
            "alternative": "Consider cardiorenal-benefit agent (e.g., SGLT2 inhibitor) when appropriate",
            "estimated_savings_note": "Higher-cost alternative may be justified by reduced hypoglycemia and CKD benefit",
            "rationale": (
                "Glipizide is inexpensive, but in older patients with CKD and hepatic disease, "
                "the lower drug cost may not justify hypoglycemia risk. Evaluate whether a "
                "guideline-preferred cardiorenal agent is appropriate despite higher acquisition cost."
            ),
            "clinical_value": True,
        })

    for finding in (guideline_report or {}).get("findings") or []:
        text = " ".join([
            str(finding.get("recommendation") or ""),
            str(finding.get("rule_id") or ""),
        ]).lower()
        if "sglt2" not in text:
            continue
        opportunities.append({
            "priority": "moderate",
            "medication": "Diabetes regimen",
            "issue": "Missing SGLT2 inhibitor for diabetic kidney disease",
            "current": "Regimen without SGLT2 inhibitor",
            "alternative": "Add empagliflozin, dapagliflozin, or other guideline-supported SGLT2 inhibitor",
            "estimated_savings_note": "Higher monthly cost may be offset by fewer complications and hospitalizations",
            "rationale": (
                "ADA/KDIGO recommend SGLT2 inhibitors with proven cardiorenal benefit in type 2 diabetes "
                "and CKD. This is a clinical-value optimization, not a lowest-cost substitution."
            ),
            "clinical_value": True,
        })
        break

    omeprazole_item = price_by_generic.get("omeprazole")
    if omeprazole_item:
        best = omeprazole_item.get("best_match") or {}
        opportunities.append({
            "priority": "low",
            "medication": omeprazole_item.get("raw_name") or "Omeprazole",
            "issue": "Verify lowest-cost PPI option",
            "current": f"{best.get('display_name') or 'Omeprazole'} ({best.get('strength') or 'dose not matched'})",
            "alternative": "Compare Cost Plus/generic cash pricing and deprescribing if no ongoing indication",
            "estimated_monthly_cost": _monthly_price(omeprazole_item),
            "rationale": "Generic PPIs are widely available at low cash price; confirm indication duration.",
            "clinical_value": False,
        })

    for item in deprescribing_report.get("findings") or [] if deprescribing_report else []:
        matched = item.get("matched_medications") or []
        if not matched:
            continue
        med_name = matched[0]
        price_item = price_by_generic.get(med_name.lower())
        opportunities.append({
            "priority": "moderate",
            "medication": med_name,
            "issue": "Deprescribing opportunity",
            "current": f"Continue {med_name}",
            "alternative": "Taper/discontinue if no longer indicated",
            "estimated_monthly_cost": _monthly_price(price_item) if price_item else None,
            "estimated_savings_note": "Reduces pill burden and sedative/fall risk in addition to drug cost",
            "rationale": item.get("recommendation") or item.get("recommendation_excerpt") or "Review need for continued therapy.",
            "clinical_value": True,
        })

    savings_rows: list[dict] = []
    simvastatin_price = _monthly_price(price_by_generic.get("simvastatin") or {})
    ibuprofen_price = _monthly_price(price_by_generic.get("ibuprofen") or {})
    zolpidem_price = _monthly_price(price_by_generic.get("zolpidem") or {})

    statin_dup = next(
        (
            dup for dup in (duplicate_therapy_report or {}).get("duplicates") or []
            if "statin" in (dup.get("shared_therapeutic_classes") or [])
        ),
        None,
    )
    if statin_dup and simvastatin_price is not None:
        savings_rows.append({
            "current": f"Two statins ({statin_dup.get('drug1')} + {statin_dup.get('drug2')})",
            "alternative": "One statin (discontinue simvastatin)",
            "monthly_savings": round(simvastatin_price, 2),
        })

    if ibuprofen_price is not None and price_by_generic.get("ibuprofen"):
        savings_rows.append({
            "current": "Ibuprofen with anticoagulation",
            "alternative": "Acetaminophen / stop NSAID",
            "monthly_savings": round(ibuprofen_price, 2),
        })

    zolpidem_dep = any(
        "zolpidem" in (med or "").lower()
        for item in (deprescribing_report or {}).get("findings") or []
        for med in (item.get("matched_medications") or [])
    )
    if zolpidem_dep and zolpidem_price is not None:
        savings_rows.append({
            "current": "Continue zolpidem",
            "alternative": "Deprescribe / taper",
            "monthly_savings": round(zolpidem_price, 2),
        })

    if omeprazole_item and _monthly_price(omeprazole_item):
        savings_rows.append({
            "current": "Continue omeprazole if no indication",
            "alternative": "Deprescribe or lowest-cost generic",
            "monthly_savings": 0.0,
            "note": "Confirm indication; generic already low cost",
        })

    total_savings = round(sum(row.get("monthly_savings") or 0 for row in savings_rows), 2)
    projected_cost = round(monthly_total - total_savings, 2) if priced_count else None

    sglt2_gap = any(
        "sglt2" in (item.get("recommendation") or item.get("reason") or "").lower()
        for item in (guideline_report or {}).get("findings") or []
    )

    total_cost_of_care: list[dict] = []
    if statin_dup:
        total_cost_of_care.append({
            "label": "Avoided Hospitalizations",
            "category": "Avoided Hospitalizations",
            "note": "Removing duplicate statin therapy may reduce myopathy-related hospitalizations.",
            "estimated_annual_value": "Qualitative — lower myopathy and lab monitoring burden",
        })
    if any(_med_key(med) == "ibuprofen" for med in medications or [] if med.get("status") in (None, "found")):
        total_cost_of_care.append({
            "label": "Avoided Hospitalizations",
            "category": "Avoided Hospitalizations",
            "note": "Stopping NSAID with anticoagulation may reduce GI bleeding and emergency visits.",
            "estimated_annual_value": "Qualitative — major bleeding events often exceed drug savings",
        })
    if sglt2_gap:
        total_cost_of_care.append({
            "label": "Avoided CKD Progression",
            "category": "Avoided CKD Progression",
            "note": "SGLT2 inhibitors may slow CKD progression and reduce heart failure hospitalizations.",
            "estimated_annual_value": "Qualitative — total cost of care often favors cardiorenal agents",
        })
    if zolpidem_dep:
        total_cost_of_care.append({
            "label": "Avoided Falls",
            "category": "Avoided Falls",
            "note": "Deprescribing sedative-hypnotics may reduce fall-related hospitalizations.",
            "estimated_annual_value": "Qualitative — fall-related costs often exceed hypnotic acquisition cost",
        })

    annual_drug_savings = round(total_savings * 12, 2) if total_savings else None
    annual_financial_impact = {
        "title": "Estimated Annual Financial Impact",
        "annual_savings_labeled": [
            {
                "label": "Drug Savings",
                "annual_savings": annual_drug_savings,
            },
        ],
        "clinical_value": [
            {
                "label": item["label"],
                "note": item.get("note"),
                "estimated_annual_value": item.get("estimated_annual_value"),
            }
            for item in total_cost_of_care
        ],
        "rows": [],
    }

    from backend.services.reports.cheaper_alternatives import build_cheaper_alternatives

    cheaper_alternatives = build_cheaper_alternatives(
        medications=medications,
        cost_report=cost_report,
        combination_report=combination_report,
    )

    return {
        "title": "Cost Optimization Findings",
        "source": (cost_report or {}).get("source") or "Cost Plus Drugs",
        "estimated_monthly_regimen_cost": round(monthly_total, 2) if priced_count else None,
        "projected_monthly_regimen_cost": projected_cost,
        "estimated_monthly_savings": total_savings if total_savings else None,
        "estimated_monthly_savings_label": "Savings from cost-only changes",
        "estimated_annual_savings": annual_drug_savings,
        "annual_financial_impact": annual_financial_impact,
        "total_cost_of_care": total_cost_of_care,
        "savings_opportunities": savings_rows,
        "medications_priced": priced_count,
        "medications_checked": len(cost_items),
        "medication_prices": build_medication_price_list(cost_report, medications),
        "cheaper_alternatives": cheaper_alternatives,
        "coverage_note": (
            "Estimates use Cost Plus cash list prices (medication + pharmacy fee, before shipping) "
            "as a proxy, not insurance formulary tiers. Shipping is separate on Cost Plus checkout "
            "and may be waived with membership. "
            "Recommendations prioritize clinical value over lowest acquisition cost."
        ),
        "opportunities": opportunities[:8],
    }


def format_medication_prices_lines(
    medication_prices: list[dict] | None,
    *,
    patient_facing: bool = False,
) -> list[str]:
    if not medication_prices:
        return []

    if patient_facing:
        header = "Estimated cost per medicine (cash/generic prices, one fill per month):"
    else:
        header = "Medication prices (Cost Plus proxy, estimated monthly fill):"

    lines = [header]
    for item in medication_prices:
        med = item.get("medication") or item.get("generic_name") or "Medication"
        monthly = item.get("estimated_monthly_cost")
        if monthly is not None:
            detail = f"${monthly:g}/month"
            if item.get("match_display") and not patient_facing:
                detail += f" ({item['match_display']})"
            lines.append(f"  • {med}: {detail}")
        else:
            if patient_facing:
                lines.append(f"  • {med}: price not available in catalog")
            else:
                lines.append(f"  • {med}: no Cost Plus match")
    return lines


def format_cost_savings_table(report: dict | None) -> list[str]:
    cost_report = report or {}
    rows = cost_report.get("savings_opportunities") or []
    current = cost_report.get("estimated_monthly_regimen_cost")
    projected = cost_report.get("projected_monthly_regimen_cost")
    if not rows and current is None:
        return []

    lines = ["Cost optimization summary", ""]
    if rows:
        lines.append("Current\tAlternative\tMonthly Savings")
        for row in rows:
            savings = row.get("monthly_savings")
            savings_text = f"~${savings:g}" if savings else "—"
            lines.append(
                f"{row.get('current', '—')}\t{row.get('alternative', '—')}\t{savings_text}"
            )
        lines.append("")

    if current is not None:
        lines.append(f"Current monthly cost: ${current:g}")
    if projected is not None:
        lines.append(f"Projected monthly cost: ${projected:g}")
    monthly_savings = cost_report.get("estimated_monthly_savings")
    annual_savings = cost_report.get("estimated_annual_savings")
    savings_label = cost_report.get("estimated_monthly_savings_label") or "Estimated savings"
    if monthly_savings:
        lines.append(f"{savings_label}: ${monthly_savings:g}/month")
    if annual_savings:
        lines.append("Annual savings")
        labeled = cost_report.get("annual_financial_impact", {}).get("annual_savings_labeled") or []
        if labeled:
            for row in labeled:
                amount = row.get("annual_savings")
                if amount is not None:
                    lines.append(f"  • {row.get('label')}: +${amount:g}")
        else:
            lines.append(f"  • Drug Savings: +${annual_savings:g}")
        lines.append("")
    return lines
