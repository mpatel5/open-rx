from __future__ import annotations

import json
import re
import sqlite3

from backend.services.optimization.costplus_loader import (
    DB_PATH,
    ensure_costplus_products,
    init_costplus_table,
    normalize_name,
)
from backend.services.optimization.substitutability import (
    classify_catalog_match,
    extract_release_profile,
    release_profiles_equivalent,
    tier_label,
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
    key = re.sub(r"\s+", "", str(value or "").strip().lower())
    return key.replace("/", "-")


def _extract_prescribed_strength(
    raw_name: str | None,
    generic_name: str | None,
    explicit: str | None = None,
) -> str | None:
    """Pull a full strength token from the prescription (including combo doses)."""
    if explicit is not None and str(explicit).strip():
        return str(explicit).strip()
    text = raw_name or generic_name or ""
    combo = re.search(
        r"(\d+(?:\.\d+)?(?:\s*/\s*|\s*-\s*)\d+(?:\.\d+)?\s*(?:mcg|mg|g|%)?)",
        text,
        re.IGNORECASE,
    )
    if combo:
        return re.sub(r"\s+", "", combo.group(1).lower())
    simple = re.search(r"(\d+(?:\.\d+)?\s*(?:mg|mcg|g|%)\b)", text, re.IGNORECASE)
    if simple:
        return re.sub(r"\s+", "", simple.group(1).lower())
    return None


def _catalog_ingredient_source(row: dict) -> str:
    """Prefer parenthetical ingredient lists over brand-prefixed active_ingredient blobs."""
    raw = str(row.get("active_ingredient") or row.get("display_name") or "")
    paren = re.search(r"\(([^)]+)\)", raw)
    if paren:
        inner = paren.group(1)
        if re.search(r"\s*(?:/|\+|&| and |-)\s*", inner, re.I):
            return inner
    return raw


def _split_ingredient_parts(raw: str) -> list[str]:
    parts = re.split(r"\s*(?:/|\+|&| and )\s*", str(raw).lower())
    expanded: list[str] = []
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if "-" in part and not re.search(r"\d", part):
            subparts = [segment.strip() for segment in part.split("-") if segment.strip()]
            if len(subparts) > 1 and all(normalize_name(segment) for segment in subparts):
                expanded.extend(subparts)
                continue
        expanded.append(part)
    return expanded


def _catalog_ingredient_set(row: dict) -> frozenset[str]:
    return frozenset(
        normalize_name(part)
        for part in _split_ingredient_parts(_catalog_ingredient_source(row))
        if normalize_name(part)
    )


def _ingredients_equivalent(
    row: dict,
    ingredient_names: list[str] | None,
) -> bool:
    if not ingredient_names:
        return True
    want = frozenset(normalize_name(item) for item in ingredient_names if normalize_name(item))
    if not want:
        return True
    row_ings = _catalog_ingredient_set(row)
    if not row_ings:
        return True
    return row_ings == want


def _route_equals(row_route: str | None, route: str | None) -> bool:
    if not route:
        return True
    row_key = normalize_name(row_route)
    want_key = normalize_name(route)
    if not want_key:
        return True
    if not row_key:
        return True
    return row_key == want_key


def is_therapeutically_equivalent(
    row: dict,
    *,
    strength: str | None = None,
    form: str | None = None,
    route: str | None = None,
    release_profile: str | None = None,
    ingredient_names: list[str] | None = None,
) -> bool:
    """Tier 1/2 gate: same ingredient(s), strength, dosage form, route, and release profile."""
    if strength and not _strength_equals(row.get("strength"), strength):
        return False
    if form and not _form_equals(row.get("form"), form):
        return False
    if not _route_equals(row.get("route_label") or row.get("route_code"), route):
        return False
    if not _ingredients_equivalent(row, ingredient_names):
        return False
    row_release = extract_release_profile(
        row.get("display_name"),
        row.get("medication_name"),
        row.get("form"),
        row.get("strength"),
    )
    if release_profile and not release_profiles_equivalent(release_profile, row_release):
        return False
    return True


def _brand_to_generic_token(name: str | None) -> str | None:
    """Map a US brand name to generic for Cost Plus catalog search."""
    from backend.services.llm.brand_map import BRAND_TO_GENERIC

    token = normalize_name(_catalog_base_name(name) or name).split()
    if not token:
        return None
    return BRAND_TO_GENERIC.get(token[0])


def _catalog_search_names(raw_query: str) -> list[str]:
    """Ordered names to try against the Cost Plus catalog (brand → generic fallback)."""
    ordered: list[str] = []
    seen: set[str] = set()

    def add(value: str | None) -> None:
        text = str(value or "").strip()
        if not text:
            return
        for variant in (_catalog_base_name(text), text):
            key = variant.lower()
            if key and key not in seen:
                seen.add(key)
                ordered.append(variant)

    add(raw_query)
    generic = _brand_to_generic_token(raw_query)
    if generic:
        add(generic)
    return ordered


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


_INHALER_FORM_GROUPS: tuple[frozenset[str], ...] = (
    frozenset({
        "diskus",
        "aerosol powder inhaler",
        "aerosol powder",
        "dry powder inhaler",
        "dpi",
    }),
    frozenset({
        "aerosol inhalation",
        "metered dose inhaler",
        "mdi",
        "hfa",
        "inhalation aerosol",
    }),
)


def _form_canonical_key(form: str | None) -> str:
    key = (form or "").strip().lower()
    if not key:
        return ""
    for group in _INHALER_FORM_GROUPS:
        if key in group:
            return next(iter(sorted(group)))
    return key


def _form_equals(row_form: str | None, form: str | None) -> bool:
    if not form:
        return True
    row_key = _form_canonical_key(row_form)
    want_key = _form_canonical_key(form)
    if row_key == want_key:
        return True
    return (row_form or "").strip().lower() == str(form).strip().lower()


def _pack_size_equals(row_pack, pack_size) -> bool:
    if pack_size is None or pack_size == "":
        return True
    want = str(pack_size).strip().lower()
    row_text = str(row_pack or "").strip().lower()
    if row_text == want:
        return True
    try:
        return float(row_pack) == float(pack_size)
    except (TypeError, ValueError):
        return row_text == want


def _row_raw_json(row: dict) -> dict:
    raw = row.get("raw_json")
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {}
    return {}


def _to_float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _quantity_sort_key(sample_pack_size: str) -> tuple:
    text = str(sample_pack_size or "").strip().lower()
    match = re.search(r"(\d+(?:\.\d+)?)", text)
    if match:
        return (0, float(match.group(1)), text)
    return (1, 0.0, text)


def _quantity_options_for_catalog_row(row: dict) -> list[dict]:
    """Patient-facing quantity choices from Cost Plus sample_pricing."""
    raw = _row_raw_json(row)
    channel = raw.get("cpd_channel") or {}
    pricing = channel.get("sample_pricing") or []
    external_sku = row.get("external_sku")
    row_strength = str(row.get("strength") or "").strip()
    row_form = str(row.get("form") or "").strip()
    options: list[dict] = []

    if pricing:
        for entry in pricing:
            sample_pack_size = str(entry.get("sample_pack_size") or "").strip()
            if not sample_pack_size:
                continue
            price = _to_float(entry.get("sample_pack_price_total_to_patient_without_shipping"))
            options.append({
                "id": f"{external_sku}:{sample_pack_size}",
                "label": sample_pack_size,
                "sample_pack_size": sample_pack_size,
                "pack_size": sample_pack_size,
                "catalog_pack_size": row.get("pack_size"),
                "strength": row_strength or None,
                "form": row_form or None,
                "price_no_shipping": price,
                "external_sku": external_sku,
                "in_stock": bool(row.get("in_stock")),
            })
        return options

    pack_size = row.get("pack_size")
    unit = (row.get("unit") or "count").strip() or "count"
    fallback_size = str(pack_size) if pack_size is not None else unit
    if pack_size is not None:
        fallback_size = f"{pack_size} {unit}".strip()
    return [{
        "id": str(external_sku or f"{row_form}-{row_strength}-{pack_size}"),
        "label": fallback_size,
        "sample_pack_size": fallback_size,
        "pack_size": pack_size if pack_size is not None else fallback_size,
        "catalog_pack_size": row.get("pack_size"),
        "strength": row_strength or None,
        "form": row_form or None,
        "price_no_shipping": row.get("patient_price_no_shipping"),
        "external_sku": external_sku,
        "in_stock": bool(row.get("in_stock")),
    }]


def _quantity_label_matches(row: dict, quantity) -> bool:
    if quantity is None or quantity == "":
        return True
    want = str(quantity).strip().lower()
    for opt in _quantity_options_for_catalog_row(row):
        for field in ("sample_pack_size", "pack_size"):
            value = opt.get(field)
            if value is not None and str(value).strip().lower() == want:
                return True
    return _pack_size_equals(row.get("pack_size"), quantity)


def _apply_selected_quantity(row: dict, quantity) -> dict:
    if quantity is None or quantity == "":
        return row
    updated = dict(row)
    for opt in _quantity_options_for_catalog_row(row):
        for field in ("sample_pack_size", "pack_size"):
            value = opt.get(field)
            if value is not None and str(value).strip().lower() == str(quantity).strip().lower():
                if opt.get("price_no_shipping") is not None:
                    updated["patient_price_no_shipping"] = opt["price_no_shipping"]
                updated["selected_sample_pack_size"] = opt.get("sample_pack_size")
                return updated
    return updated


def _quantity_option_unit_count(option: dict) -> float:
    match = re.search(
        r"(\d+(?:\.\d+)?)",
        str(option.get("sample_pack_size") or option.get("pack_size") or ""),
    )
    if not match:
        return 9999.0
    return float(match.group(1))


def _default_quantity_option(row: dict) -> dict | None:
    """Pick a representative Cost Plus pack when the patient did not choose quantity."""
    options = _quantity_options_for_catalog_row(row)
    if not options:
        return None
    for opt in options:
        label = str(opt.get("sample_pack_size") or "").strip().lower()
        if re.match(r"30\s*(count|tablets?|capsules?|tabs?|ea)\b", label):
            return opt
    return min(
        options,
        key=lambda opt: (abs(_quantity_option_unit_count(opt) - 30), _quantity_option_unit_count(opt)),
    )


def _apply_default_pricing_quantity(row: dict) -> dict:
    if row.get("selected_sample_pack_size"):
        return row
    opt = _default_quantity_option(row)
    if not opt:
        return row
    updated = dict(row)
    if opt.get("price_no_shipping") is not None:
        updated["patient_price_no_shipping"] = opt["price_no_shipping"]
    updated["selected_sample_pack_size"] = opt.get("sample_pack_size")
    return updated


def _score_match(
    query: str,
    row: dict,
    prescribed_strength: str | None = None,
    prescribed_strength_mg: float | None = None,
) -> int:
    """
    Assign a relevance score to a Cost Plus product.
    Higher score = better match.
    """
    if prescribed_strength and not _strength_equals(row.get("strength"), prescribed_strength):
        return -999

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

    elif query in display_name or query in active_ingredient:
        score += 65

    else:
        query_tokens = _tokens(query)
        row_tokens = active_tokens | display_tokens
        if not query_tokens or not query_tokens <= row_tokens:
            return -999
        score += 60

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


def _score_brand_match(
    query: str,
    row: dict,
    prescribed_strength: str | None = None,
    prescribed_strength_mg: float | None = None,
) -> int:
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

    if prescribed_strength and not _strength_equals(row.get("strength"), prescribed_strength):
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
    prescribed_strength: str | None = None,
    prescribed_strength_mg: float | None = None,
) -> int:
    score = _score_match(
        query,
        row,
        prescribed_strength=prescribed_strength,
        prescribed_strength_mg=prescribed_strength_mg,
    )
    if score <= 0:
        score = _score_brand_match(
            query,
            row,
            prescribed_strength=prescribed_strength,
            prescribed_strength_mg=prescribed_strength_mg,
        )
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
    search_names = _catalog_search_names(raw_query)
    catalog_query = search_names[0] if search_names else raw_query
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
    if not search_names:
        return empty

    rows = _load_costplus_rows()
    matched_names: list[str] = []
    seen_names: set[str] = set()
    scored_rows: list[dict] = []

    for search_name in search_names:
        norm_query = normalize_name(search_name)
        if not norm_query:
            continue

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

            sku = row.get("external_sku") or row.get("display_name") or search_name
            existing = next((item for item in scored_rows if (item.get("external_sku") or item.get("display_name")) == sku), None)
            scored = dict(row)
            scored["match_score"] = score + (50 if exact else 0)
            if existing is None or scored["match_score"] > existing.get("match_score", 0):
                if existing is not None:
                    scored_rows.remove(existing)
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

    strengths_in_scope = {
        str(row.get("strength") or "").strip()
        for row in scored_rows
        if row.get("strength")
    }
    effective_strength_filter = strength_filter
    if not effective_strength_filter and len(strengths_in_scope) == 1:
        effective_strength_filter = next(iter(strengths_in_scope))

    packs: list[dict] = []
    if len(strengths_in_scope) <= 1 or strength_filter:
        seen_packs: set[tuple] = set()
        for row in scored_rows:
            row_strength = str(row.get("strength") or "").strip()
            row_form = str(row.get("form") or "").strip()
            if form_filter and not _form_equals(row_form, form_filter):
                continue
            if effective_strength_filter and not _strength_equals(row_strength, effective_strength_filter):
                continue
            for qty in _quantity_options_for_catalog_row(row):
                key = (
                    row_form.lower(),
                    _normalize_strength_key(row_strength),
                    str(qty.get("sample_pack_size") or "").lower(),
                    qty.get("external_sku"),
                )
                if key in seen_packs:
                    continue
                seen_packs.add(key)
                packs.append(qty)
                if len(packs) >= limit:
                    break
            if len(packs) >= limit:
                break

        packs.sort(
            key=lambda item: (
                _quantity_sort_key(str(item.get("sample_pack_size") or "")),
                item.get("price_no_shipping") or 999999,
            )
        )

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
    route: str | None = None,
    pack_size: float | int | str | None = None,
    ingredient_names: list[str] | None = None,
    brand_names: list[str] | None = None,
    require_equivalent: bool = True,
) -> list[dict]:
    init_costplus_table()

    candidates = _pricing_name_candidates(
        generic_name=generic_name,
        raw_name=raw_name,
        ingredient_names=ingredient_names,
        brand_names=brand_names,
    )
    strength_filter = _extract_prescribed_strength(raw_name, generic_name, strength)
    release_profile = extract_release_profile(raw_name, generic_name, form)
    prescribed_strength_mg = _parse_row_strength_mg(strength_filter) if strength_filter else None
    if prescribed_strength_mg is None:
        prescribed_strength_mg = _extract_prescribed_strength_mg(raw_name, generic_name)
    if prescribed_strength_mg is None:
        for name in candidates:
            prescribed_strength_mg = _extract_prescribed_strength_mg(name, None)
            if prescribed_strength_mg is not None:
                break

    rows = _load_costplus_rows()
    best_by_sku: dict[str, dict] = {}

    expanded_candidates: list[str] = []
    seen_candidates: set[str] = set()
    for candidate in candidates:
        for name in _catalog_search_names(candidate):
            key = name.lower()
            if key not in seen_candidates:
                seen_candidates.add(key)
                expanded_candidates.append(name)

    form_filter = (form or "").strip() or None
    route_filter = (route or "").strip() or None
    pack_filter = pack_size

    for candidate in expanded_candidates:
        query = normalize_name(candidate)
        if not query:
            continue
        for row in rows:
            if require_equivalent and not is_therapeutically_equivalent(
                row,
                strength=strength_filter,
                form=form_filter,
                route=route_filter,
                release_profile=release_profile,
                ingredient_names=ingredient_names,
            ):
                continue

            score = _score_row_for_query(
                query,
                row,
                prescribed_strength=strength_filter,
                prescribed_strength_mg=prescribed_strength_mg,
            )
            if score <= 0:
                continue

            sku = row.get("external_sku") or row.get("display_name") or candidate
            existing = best_by_sku.get(sku)
            if existing is None or score > existing["match_score"]:
                matched = dict(row)
                matched["match_score"] = score
                best_by_sku[sku] = matched

    scored = list(best_by_sku.values())
    scored.sort(
        key=lambda item: (
            -item["match_score"],
            0 if (item.get("brand_generic") or "").lower() == "generic" else 1,
            -(item.get("in_stock") or 0),
            item.get("patient_price_no_shipping")
            or item.get("patient_price_with_shipping")
            or 999999,
        )
    )

    if form_filter:
        scored = [row for row in scored if _form_equals(row.get("form"), form_filter)]

    if strength_filter:
        scored = [row for row in scored if _strength_equals(row.get("strength"), strength_filter)]

    if pack_filter is not None and pack_filter != "":
        scored = [row for row in scored if _quantity_label_matches(row, pack_filter)]
        scored = [_apply_selected_quantity(row, pack_filter) for row in scored]
    else:
        scored = [_apply_default_pricing_quantity(row) for row in scored]

    cleaned: list[dict] = []
    for row in scored[:limit]:
        item = dict(row)
        item.pop("raw_json", None)
        cleaned.append(item)
    return cleaned


def _summarize_match(
    match: dict | None,
    *,
    strength: str | None = None,
    form: str | None = None,
    route: str | None = None,
    release_profile: str | None = None,
    reference_brand_generic: str | None = None,
) -> dict | None:
    if not match:
        return None

    tier = classify_catalog_match(
        match,
        strength=strength,
        form=form,
        route=route,
        release_profile=release_profile,
        reference_brand_generic=reference_brand_generic,
    )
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
        "pack_size": match.get("selected_sample_pack_size") or match.get("pack_size"),
        "sample_pack_size": match.get("selected_sample_pack_size"),
        "route_label": match.get("route_label"),
        "substitutability_tier": tier,
        "substitutability_label": tier_label(tier),
    }


def _summarize_alternatives(
    matches: list[dict],
    *,
    strength: str | None = None,
    form: str | None = None,
    route: str | None = None,
    release_profile: str | None = None,
    ingredient_names: list[str] | None = None,
    reference_brand_generic: str | None = None,
) -> list[dict]:
    alternatives = []
    for match in matches[1:5]:
        if not match:
            continue
        if not is_therapeutically_equivalent(
            match,
            strength=strength,
            form=form,
            route=route,
            release_profile=release_profile,
            ingredient_names=ingredient_names,
        ):
            continue
        summarized = _summarize_match(
            match,
            strength=strength,
            form=form,
            route=route,
            release_profile=release_profile,
            reference_brand_generic=reference_brand_generic,
        )
        if summarized:
            alternatives.append(summarized)
    return alternatives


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
        route = med.get("prescribed_route") or med.get("route")
        pack_size = med.get("prescribed_pack_size")
        if pack_size is None:
            pack_size = med.get("pack_size")

        matches = lookup_costplus_price(
            generic_name or raw_name,
            raw_name=raw_name,
            strength=strength,
            form=form,
            route=route,
            pack_size=pack_size,
            ingredient_names=ingredient_names,
            brand_names=brand_names,
        )

        best_match = matches[0] if matches else None
        report_generic = ingredient_names[0] if ingredient_names else generic_name
        strength_key = _extract_prescribed_strength(raw_name, generic_name, strength)
        release_profile = extract_release_profile(raw_name, generic_name, form)

        cost_items.append({
            "raw_name": raw_name,
            "generic_name": report_generic,
            "rxcui": med.get("rxcui"),
            "source": "Cost Plus Drugs",
            "match_count": len(matches),
            "best_match": _summarize_match(
                best_match,
                strength=strength_key,
                form=form,
                route=route,
                release_profile=release_profile,
            ),
            "alternatives": _summarize_alternatives(
                matches,
                strength=strength_key,
                form=form,
                route=route,
                release_profile=release_profile,
                ingredient_names=ingredient_names,
                reference_brand_generic=(best_match or {}).get("brand_generic"),
            ),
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
