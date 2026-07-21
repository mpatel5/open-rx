from __future__ import annotations

import re
import sqlite3

from backend.services.optimization.costplus_loader import (
    DB_PATH,
    ensure_costplus_products,
    init_costplus_table,
    normalize_name,
)


def _tokens(value: str | None) -> set[str]:
    if not value:
        return set()

    cleaned = (
        value.lower()
        .replace("/", " ")
        .replace("-", " ")
        .replace("(", " ")
        .replace(")", " ")
    )

    return {
        token.strip()
        for token in cleaned.split()
        if token.strip()
    }


def _normalize_strength_key(value: str | None) -> str:
    return re.sub(r"\s+", "", str(value or "").strip().lower())


def _catalog_base_name(name: str | None) -> str:
    """Drop embedded strength/dose suffixes for Cost Plus catalog search.

    Autocomplete often returns names like ``Advair Diskus 250-50mcg``; the
    catalog is keyed on the base product name.
    """
    text = str(name or "").strip()
    if not text:
        return ""
    base = re.split(r"\s+\d", text)[0].strip()
    base = re.sub(r"[^a-zA-Z\s\-/()]", "", base).strip()
    return base or text


def _extract_prescribed_strength_mg(raw_name: str | None, generic_name: str | None) -> float | None:
    text = raw_name or generic_name or ""
    match = re.search(r"(\d+(?:\.\d+)?)\s*mg\b", text, re.IGNORECASE)
    if not match:
        return None
    return float(match.group(1))


def _parse_row_strength_mg(strength: str | None) -> float | None:
    if not strength:
        return None
    match = re.search(r"(\d+(?:\.\d+)?)", str(strength))
    if not match:
        return None
    return float(match.group(1))


def _strength_equals(row_strength: str | None, strength: str | None) -> bool:
    if not strength:
        return True
    row_key = _normalize_strength_key(row_strength)
    want_key = _normalize_strength_key(strength)
    if not want_key:
        return True
    if row_key == want_key:
        return True
    # Numeric fallback only for simple strengths (e.g. "20 mg" vs "20mg").
    # Do not equate "500mg" with "500mg/5mL" or combo "10-20mg".
    if any(ch in row_key or ch in want_key for ch in ("/", "-")):
        return False
    row_mg = _parse_row_strength_mg(row_strength)
    want_mg = _parse_row_strength_mg(strength)
    if row_mg is not None and want_mg is not None and abs(row_mg - want_mg) < 0.01:
        return True
    return False


def _form_equals(row_form: str | None, form: str | None) -> bool:
    if not form:
        return True
    return (row_form or "").strip().lower() == str(form).strip().lower()


def _pack_size_equals(row_pack, pack_size) -> bool:
    if pack_size is None or pack_size == "":
        return True
    try:
        return float(row_pack) == float(pack_size)
    except (TypeError, ValueError):
        return str(row_pack).strip() == str(pack_size).strip()


def _score_match(
    query: str,
    row: dict,
    prescribed_strength_mg: float | None = None,
) -> int:
    """
    Assign a relevance score to a Cost Plus product.
    Higher score = better match.
    """

    display_name = (row.get("display_name") or "").lower()
    active_ingredient = (row.get("active_ingredient") or "").lower()
    form = (row.get("form") or "").lower()

    active_tokens = _tokens(active_ingredient)
    display_tokens = _tokens(display_name)

    score = 0

    # ---------------------------------------------------------
    # Exact matches
    # ---------------------------------------------------------

    if active_ingredient == query:
        score += 100

    elif display_name == query:
        score += 90

    elif query in active_tokens:
        score += 70

    elif query in display_tokens:
        score += 60

    else:
        return -999

    # ---------------------------------------------------------
    # Penalize combination products
    # ---------------------------------------------------------

    if "/" in display_name or "-" in display_name:
        score -= 40

    # ---------------------------------------------------------
    # Penalize modified-release formulations slightly
    # ---------------------------------------------------------

    if any(
        term in display_name
        for term in [
            " er",
            " xr",
            " dr",
            "extended release",
            "delayed release",
        ]
    ):
        score -= 5

    # ---------------------------------------------------------
    # Prefer solid oral dosage forms over liquids.
    # ---------------------------------------------------------

    if any(
        term in form
        for term in [
            "solution",
            "suspension",
            "oral liquid",
            "liquid",
        ]
    ):
        score -= 20

    # ---------------------------------------------------------
    # Prefer products that are currently in stock.
    # ---------------------------------------------------------

    if row.get("in_stock"):
        score += 10

    if prescribed_strength_mg is not None:
        row_strength = _parse_row_strength_mg(row.get("strength"))
        if row_strength is not None:
            if abs(row_strength - prescribed_strength_mg) < 0.01:
                score += 45
            elif row_strength > prescribed_strength_mg:
                score -= 8
            else:
                score -= 12

    return score


def _brand_tokens(value: str | None) -> set[str]:
    """Brand fields may be comma-separated (e.g. 'Advil, Motrin')."""
    if not value:
        return set()
    cleaned = value.lower().replace("/", " ").replace("-", " ")
    tokens: set[str] = set()
    for part in cleaned.replace(",", " ").split():
        token = part.strip()
        if token:
            tokens.add(token)
    return tokens


def _score_brand_match(query: str, row: dict, prescribed_strength_mg: float | None = None) -> int:
    """Match user/brand query against Cost Plus brand_name when ingredient match fails."""
    query = normalize_name(query)
    if not query:
        return -999

    brand_tokens = _brand_tokens(row.get("brand_name"))
    brand_blob = " ".join(sorted(brand_tokens))
    score = 0

    if query in brand_tokens:
        score += 85
    elif query and query in brand_blob:
        score += 70
    else:
        return -999

    if row.get("in_stock"):
        score += 10

    if prescribed_strength_mg is not None:
        row_strength = _parse_row_strength_mg(row.get("strength"))
        if row_strength is not None:
            if abs(row_strength - prescribed_strength_mg) < 0.01:
                score += 45
            elif row_strength > prescribed_strength_mg:
                score -= 8
            else:
                score -= 12

    return score


def _pricing_name_candidates(
    generic_name: str | None = None,
    raw_name: str | None = None,
    ingredient_names: list[str] | None = None,
    brand_names: list[str] | None = None,
) -> list[str]:
    """Ordered unique names to try against Cost Plus (ingredient first, then brand)."""
    ordered: list[str] = []
    seen: set[str] = set()

    def add(value: str | None) -> None:
        text = str(value or "").strip()
        if not text:
            return
        variants: list[str] = []
        base = _catalog_base_name(text)
        if base:
            variants.append(base)
        if text not in variants:
            variants.append(text)
        for variant in variants:
            key = variant.lower()
            if key in seen:
                continue
            seen.add(key)
            ordered.append(variant)

    for item in ingredient_names or []:
        add(item)
    add(generic_name)
    for item in brand_names or []:
        add(item)
    add(raw_name)
    return ordered


def _load_costplus_rows() -> list[dict]:
    init_costplus_table()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("SELECT * FROM costplus_products")
    rows = [dict(row) for row in cur.fetchall()]
    conn.close()
    return rows


def _score_row_for_query(
    query: str,
    row: dict,
    prescribed_strength_mg: float | None = None,
) -> int:
    score = _score_match(query, row, prescribed_strength_mg=prescribed_strength_mg)
    if score <= 0:
        score = _score_brand_match(query, row, prescribed_strength_mg=prescribed_strength_mg)
    return score


def _strength_sort_key(label: str) -> tuple:
    mg = _parse_row_strength_mg(label)
    return (0, mg) if mg is not None else (1, _normalize_strength_key(label))


def _pack_label(row: dict) -> str:
    pack_size = row.get("pack_size")
    unit = (row.get("unit") or "count").strip() or "count"
    form = (row.get("form") or "").strip()
    price = row.get("patient_price_no_shipping")
    parts = [f"{pack_size} {unit}" if pack_size is not None else unit]
    if form:
        parts.append(form)
    label = " · ".join(parts)
    if price is not None:
        try:
            label = f"{label} (${float(price):.2f})"
        except (TypeError, ValueError):
            pass
    return label


def list_costplus_options(
    query: str,
    *,
    strength: str | None = None,
    form: str | None = None,
    limit: int = 80,
) -> dict:
    """
    Return catalog strengths / forms / packs for a medication name.

    Used by the progressive cost intake to chip-ask for strength, dosage form,
    and package size before price lookup.
    """
    ensure_costplus_products()
    init_costplus_table()

    raw_query = (query or "").strip()
    catalog_query = _catalog_base_name(raw_query) or raw_query
    norm_query = normalize_name(catalog_query)
    empty = {
        "query": raw_query,
        "matched_names": [],
        "strengths": [],
        "forms": [],
        "packs": [],
        "auto_strength": None,
        "auto_form": None,
        "auto_pack": None,
    }
    if not norm_query:
        return empty

    rows = _load_costplus_rows()
    matched_names: list[str] = []
    seen_names: set[str] = set()
    scored_rows: list[dict] = []

    # Prefer exact medication_name / active_ingredient, then fuzzy score.
    for row in rows:
        med_name = normalize_name(row.get("medication_name") or "")
        active = normalize_name(row.get("active_ingredient") or "")
        display = normalize_name(row.get("display_name") or "")
        brand = normalize_name(row.get("brand_name") or "")

        exact = norm_query in {med_name, active} and bool(norm_query)
        score = _score_row_for_query(norm_query, row)
        if not exact and score <= 0:
            # Soft LIKE-style containment fallback for listing only.
            blob = " ".join([med_name, active, display, brand])
            if norm_query not in blob and not any(
                norm_query in part for part in (med_name, active, display, brand) if part
            ):
                continue
            score = max(score, 1)

        if score <= 0 and not exact:
            continue

        scored = dict(row)
        scored["match_score"] = score + (50 if exact else 0)
        scored.pop("raw_json", None)
        scored_rows.append(scored)

        for label in (
            row.get("medication_name"),
            row.get("active_ingredient"),
            row.get("display_name"),
        ):
            text = str(label or "").strip()
            key = text.lower()
            if text and key not in seen_names and (
                normalize_name(text) == norm_query or norm_query in normalize_name(text)
            ):
                seen_names.add(key)
                matched_names.append(text)

    scored_rows.sort(
        key=lambda item: (
            -item.get("match_score", 0),
            -(item.get("in_stock") or 0),
            item.get("patient_price_no_shipping")
            or item.get("patient_price_with_shipping")
            or 999999,
        )
    )
    # When exact ingredient/medication matches exist, drop weaker combo noise.
    exact_rows = [
        row for row in scored_rows
        if normalize_name(row.get("medication_name") or "") == norm_query
        or normalize_name(row.get("active_ingredient") or "") == norm_query
    ]
    if exact_rows:
        scored_rows = exact_rows
    scored_rows = scored_rows[: max(limit * 4, limit)]

    form_filter = (form or "").strip() or None
    if form_filter:
        filtered = [r for r in scored_rows if _form_equals(r.get("form"), form_filter)]
        if filtered:
            scored_rows = filtered

    strength_filter = (strength or "").strip() or None
    if strength_filter:
        filtered = [r for r in scored_rows if _strength_equals(r.get("strength"), strength_filter)]
        if filtered:
            scored_rows = filtered

    form_map: dict[str, dict] = {}
    for row in scored_rows:
        label = str(row.get("form") or "").strip()
        if not label:
            continue
        key = label.lower()
        if key not in form_map:
            form_map[key] = {"id": label, "label": label, "pack_count": 0}
        form_map[key]["pack_count"] += 1
    forms = sorted(form_map.values(), key=lambda item: item["label"].lower())

    strength_map: dict[str, dict] = {}
    for row in scored_rows:
        label = str(row.get("strength") or "").strip()
        if not label:
            continue
        key = _normalize_strength_key(label)
        if key not in strength_map:
            strength_map[key] = {"id": label, "label": label, "pack_count": 0}
        strength_map[key]["pack_count"] += 1

    strengths = sorted(strength_map.values(), key=lambda item: _strength_sort_key(item["label"]))

    packs: list[dict] = []
    seen_packs: set[tuple] = set()
    for row in scored_rows:
        pack_size = row.get("pack_size")
        row_strength = str(row.get("strength") or "").strip()
        row_form = str(row.get("form") or "").strip()
        if form_filter and not _form_equals(row_form, form_filter):
            continue
        if strength_filter and not _strength_equals(row_strength, strength_filter):
            continue
        key = (
            row_form.lower(),
            _normalize_strength_key(row_strength),
            pack_size,
            row.get("external_sku") or row.get("display_name"),
        )
        if key in seen_packs:
            continue
        seen_packs.add(key)
        packs.append({
            "id": str(row.get("external_sku") or f"{row_form}-{row_strength}-{pack_size}"),
            "label": _pack_label(row),
            "strength": row_strength or None,
            "pack_size": pack_size,
            "quantity": row.get("quantity"),
            "unit": row.get("unit"),
            "form": row_form or None,
            "price_no_shipping": row.get("patient_price_no_shipping"),
            "external_sku": row.get("external_sku"),
            "in_stock": bool(row.get("in_stock")),
        })
        if len(packs) >= limit:
            break

    auto_form = forms[0]["id"] if len(forms) == 1 else None
    auto_strength = strengths[0]["id"] if len(strengths) == 1 else None
    auto_pack = None
    packs_for = packs
    if form_filter or auto_form:
        fixed_form = form_filter or auto_form
        packs_for = [p for p in packs_for if _form_equals(p.get("form"), fixed_form)]
    if strength_filter or auto_strength:
        fixed_strength = strength_filter or auto_strength
        packs_for = [p for p in packs_for if _strength_equals(p.get("strength"), fixed_strength)]
    if len(packs_for) == 1:
        auto_pack = packs_for[0]
    elif not strengths and not forms and len(packs) == 1:
        auto_pack = packs[0]

    return {
        "query": raw_query,
        "matched_names": matched_names[:12],
        "forms": forms,
        "strengths": strengths,
        "packs": packs,
        "auto_form": auto_form,
        "auto_strength": auto_strength,
        "auto_pack": auto_pack,
    }


def lookup_costplus_price(
    generic_name: str,
    raw_name: str | None = None,
    limit: int = 5,
    *,
    strength: str | None = None,
    form: str | None = None,
    pack_size: float | int | str | None = None,
    ingredient_names: list[str] | None = None,
    brand_names: list[str] | None = None,
) -> list[dict]:
    init_costplus_table()

    candidates = _pricing_name_candidates(
        generic_name=generic_name,
        raw_name=raw_name,
        ingredient_names=ingredient_names,
        brand_names=brand_names,
    )
    prescribed_strength_mg = _parse_row_strength_mg(strength) if strength else None
    if prescribed_strength_mg is None:
        prescribed_strength_mg = _extract_prescribed_strength_mg(raw_name, generic_name)
    if prescribed_strength_mg is None:
        for name in candidates:
            prescribed_strength_mg = _extract_prescribed_strength_mg(name, None)
            if prescribed_strength_mg is not None:
                break

    rows = _load_costplus_rows()
    best_by_sku: dict[str, dict] = {}

    for candidate in candidates:
        query = normalize_name(candidate)
        if not query:
            continue
        for row in rows:
            score = _score_row_for_query(query, row, prescribed_strength_mg=prescribed_strength_mg)
            if score <= 0:
                continue

            sku = row.get("external_sku") or row.get("display_name") or candidate
            existing = best_by_sku.get(sku)
            if existing is None or score > existing["match_score"]:
                matched = dict(row)
                matched["match_score"] = score
                matched.pop("raw_json", None)
                best_by_sku[sku] = matched

    scored = list(best_by_sku.values())
    scored.sort(
        key=lambda item: (
            -item["match_score"],
            -(item.get("in_stock") or 0),
            item.get("patient_price_no_shipping")
            or item.get("patient_price_with_shipping")
            or 999999,
        )
    )

    form_filter = (form or "").strip() or None
    strength_filter = (strength or "").strip() or None
    pack_filter = pack_size

    if form_filter:
        hard_forms = [row for row in scored if _form_equals(row.get("form"), form_filter)]
        if hard_forms:
            scored = hard_forms

    if strength_filter:
        hard = [row for row in scored if _strength_equals(row.get("strength"), strength_filter)]
        if hard:
            scored = hard

    if pack_filter is not None and pack_filter != "":
        hard_packs = [row for row in scored if _pack_size_equals(row.get("pack_size"), pack_filter)]
        if hard_packs:
            scored = hard_packs

    return scored[:limit]


def _summarize_match(match: dict | None) -> dict | None:
    if not match:
        return None

    return {
        "display_name": match.get("display_name"),
        "strength": match.get("strength"),
        "form": match.get("form"),
        "brand_generic": match.get("brand_generic"),
        "price_with_shipping": match.get("patient_price_with_shipping"),
        "price_without_shipping": match.get("patient_price_no_shipping"),
        "in_stock": bool(match.get("in_stock")),
        "url": match.get("url"),
        "match_score": match.get("match_score"),
        "pack_size": match.get("pack_size"),
    }


def _summarize_alternatives(matches: list[dict]) -> list[dict]:
    return [
        _summarize_match(match)
        for match in matches[1:5]
        if match
    ]


def build_cost_report(normalized_result: dict) -> dict:
    refresh_meta = ensure_costplus_products()
    cost_items = []

    for med in normalized_result.get("medications", []):
        # Price every entered medication so full reviews can show a cash
        # estimate or an explicit unavailable state — not only RxNorm hits.
        generic_name = med.get("generic_name") or med.get("raw_name")
        raw_name = med.get("raw_name")
        if not (str(generic_name or "").strip() or str(raw_name or "").strip()):
            continue

        related = med.get("related") or {}
        ingredient_names = [
            str(item).strip()
            for item in (related.get("IN") or [])
            if str(item or "").strip()
        ]
        brand_names = [
            str(item).strip()
            for item in (related.get("BN") or [])
            if str(item or "").strip()
        ]
        # Brand-only RxNorm rows still carry the typed brand on raw_name /
        # generic_name — include them for Cost Plus brand_name match.
        if med.get("term_type") == "BN":
            for candidate in (raw_name, generic_name):
                text = str(candidate or "").strip()
                if text and text.lower() not in {b.lower() for b in brand_names}:
                    brand_names.append(text)

        strength = med.get("prescribed_strength") or med.get("strength")
        form = med.get("prescribed_form") or med.get("form")
        pack_size = med.get("prescribed_pack_size")
        if pack_size is None:
            pack_size = med.get("pack_size")

        matches = lookup_costplus_price(
            generic_name or raw_name,
            raw_name=raw_name,
            strength=strength,
            form=form,
            pack_size=pack_size,
            ingredient_names=ingredient_names,
            brand_names=brand_names,
        )

        best_match = matches[0] if matches else None
        report_generic = ingredient_names[0] if ingredient_names else generic_name

        cost_items.append({
            "raw_name": raw_name,
            "generic_name": report_generic,
            "rxcui": med.get("rxcui"),
            "source": "Cost Plus Drugs",
            "match_count": len(matches),
            "best_match": _summarize_match(best_match),
            "alternatives": _summarize_alternatives(matches),
        })

    return {
        "source": "Cost Plus Drugs Local Database",
        "catalog_refresh": refresh_meta,
        "total_medications_checked": len(cost_items),
        "medications_with_costplus_matches": sum(
            1 for item in cost_items if item["match_count"] > 0
        ),
        "cost_items": cost_items,
    }
