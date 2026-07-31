#!/usr/bin/env python3
"""Ingest DailyMed SPL XML files into PostgreSQL.

Per the "DailyMed PostgreSQL & RAG Implementation" spec, with one addition:
the DailyMed full-release parts unzip into ~54k *inner* label zips
(one XML + image files per zip), so this script reads .xml members directly
out of each inner .zip in memory — no need to extract them to disk.
Loose .xml files under the input dir are also picked up.

Usage:
    python scripts/ingest_dailymed_bulk.py \
        --input-dir data/dailymed/spl/ \
        --database-url $DATABASE_URL
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
import time
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import psycopg2
from psycopg2.extras import execute_values

HL7_NS = {"hl7": "urn:hl7-org:v3"}
PARSER_VERSION = "1.1.0"  # 1.1.0: also parse pre-R2 SPL (<manufacturedMedicine>, <activeIngredient>/<inactiveIngredient>)
DEFAULT_BATCH_SIZE = 250

# LOINC codes for priority sections — fills section_key when known.
# Sections with other LOINC codes are still ingested; section_key is just NULL for them.
SECTION_CODES = {
    "34070-3": "contraindications",
    "34071-1": "warnings",
    "43685-7": "warnings_and_precautions",
    "34066-1": "boxed_warning",
    "34068-7": "dosage_and_administration",
    "34067-9": "indications",
    "42228-7": "pregnancy",
    "34080-2": "lactation",
}


def element_text(el):
    if el is None:
        return ""
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip()


def normalize_name(value: str) -> str:
    value = value.casefold()
    value = re.sub(r"[^\w\s-]", " ", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def parse_effective_date(root):
    # root.find (not .//) — grabs the document-level date, not one of the ~125
    # per-section <effectiveTime> elements also present in a typical label.
    eff = root.find("hl7:effectiveTime", HL7_NS)
    if eff is None:
        return None
    raw = eff.attrib.get("value", "")
    if len(raw) >= 8 and raw[:8].isdigit():
        return f"{raw[0:4]}-{raw[4:6]}-{raw[6:8]}"
    return None


def parse_ingredients(root):
    ingredients = []

    def add(name, is_active):
        if name:
            ingredients.append({
                "name": name,
                "name_norm": normalize_name(name),  # same normalizer as products
                "is_active": is_active,
            })

    # Modern SPL (R2): <ingredient classCode="ACTIB|ACTIM|ACTIR|IACT">
    for ing in root.findall(".//hl7:ingredient", HL7_NS):
        # Active: ACTIB, ACTIM, or ACTIR (varies by file — verified both ACTIR and
        # ACTIB in real DailyMed data). Inactive: IACT.
        class_code = ing.attrib.get("classCode", "")
        add(element_text(ing.find(".//hl7:name", HL7_NS)),
            class_code in {"ACTIB", "ACTIM", "ACTIR"})

    # Pre-R2 SPL (early-2000s labels in the full release): dedicated
    # <activeIngredient>/<inactiveIngredient> elements instead of classCode.
    # Duplicate capture across both shapes is harmless — the UNIQUE
    # (label_id, name_norm, is_active) constraint + ON CONFLICT dedupes.
    for ing in root.findall(".//hl7:activeIngredient", HL7_NS):
        add(element_text(ing.find(".//hl7:name", HL7_NS)), True)
    for ing in root.findall(".//hl7:inactiveIngredient", HL7_NS):
        add(element_text(ing.find(".//hl7:name", HL7_NS)), False)

    return ingredients


def parse_products(root):
    # Structured extraction from <manufacturedProduct>, not a title regex —
    # the regex approach truncated combo products and confused brand/generic names.
    products = []
    for activity in root.findall(".//hl7:manufacturedProduct", HL7_NS):
        # Modern SPL nests <manufacturedProduct> inside <manufacturedProduct>;
        # pre-R2 SPL nests <manufacturedMedicine> instead. Same fields either way.
        # (Explicit None checks — ElementTree elements are falsy when childless.)
        manufactured = activity.find("hl7:manufacturedProduct", HL7_NS)
        if manufactured is None:
            manufactured = activity.find("hl7:manufacturedMedicine", HL7_NS)
        if manufactured is None:
            continue
        name = element_text(manufactured.find("hl7:name", HL7_NS))
        if not name:
            continue

        code_el = manufactured.find("hl7:code", HL7_NS)
        form_el = manufactured.find("hl7:formCode", HL7_NS)
        generic_el = manufactured.find(
            ".//hl7:asEntityWithGeneric/hl7:genericMedicine/hl7:name", HL7_NS)
        # Route lives on the outer "activity" element, not the inner product —
        # verified against real files: <manufacturedProduct><consumedIn>
        # <substanceAdministration><routeCode>. A tablet resolves to ORAL, a
        # vaginal gel resolves to VAGINAL — confirmed correct on real data.
        route_el = activity.find(
            "hl7:consumedIn/hl7:substanceAdministration/hl7:routeCode", HL7_NS)

        products.append({
            "product_name": name,
            "product_name_norm": normalize_name(name),
            "generic_name": element_text(generic_el) or None,
            "product_code": code_el.attrib.get("code") if code_el is not None else None,
            "product_code_system": code_el.attrib.get("codeSystem") if code_el is not None else None,
            "dose_form_code": form_el.attrib.get("code") if form_el is not None else None,
            "dose_form_label": form_el.attrib.get("displayName") if form_el is not None else None,
            "route_code": route_el.attrib.get("code") if route_el is not None else None,
            "route_label": route_el.attrib.get("displayName") if route_el is not None else None,
        })
    return products


def parse_sections(root):
    # Walk recursively (not a flat .//section search) so each section's immediate
    # parent is known — required for dailymed_full_section_text() to reassemble
    # a section plus its nested subsections later, matching how DailyMed renders it.
    sections = []

    def walk_section(section, parent_spl_id):
        id_el = section.find("hl7:id", HL7_NS)
        spl_section_id = id_el.attrib.get("root", "") if id_el is not None else ""
        if not spl_section_id:
            return
        code_el = section.find("hl7:code", HL7_NS)
        code = code_el.attrib.get("code", "") if code_el is not None else ""
        # Stored separately from section_title — the LOINC label as DailyMed defines
        # it, not conflated with whatever <title> text ends up in section_title.
        display_name = code_el.attrib.get("displayName") if code_el is not None else None
        title_el = section.find("hl7:title", HL7_NS)
        # hl7:text ONLY, not the whole <section> subtree — itertext() on the whole
        # section would recursively include nested subsections' text too, duplicating
        # content across both the parent row and each child row. Verified on real
        # data: this caused ~4KB of duplicated text on a single Indications section.
        text = element_text(section.find("hl7:text", HL7_NS))
        sections.append({
            "spl_section_id": spl_section_id,
            "parent_spl_section_id": parent_spl_id,
            "section_code": code or None,
            "section_key": SECTION_CODES.get(code) if code else None,
            "section_display_name": display_name,
            "section_title": element_text(title_el) or (display_name or code or "Section"),
            "section_text": text,  # container sections with no own <text> get '', not skipped
        })
        for comp in section.findall("hl7:component", HL7_NS):
            child = comp.find("hl7:section", HL7_NS)
            if child is not None:
                walk_section(child, spl_section_id)

    body = root.find(".//hl7:structuredBody", HL7_NS)
    if body is not None:
        for comp in body.findall("hl7:component", HL7_NS):
            top_section = comp.find("hl7:section", HL7_NS)
            if top_section is not None:
                walk_section(top_section, None)
    return sections


def parse_label(raw_bytes: bytes, source_file: str, forced_error: str | None = None) -> dict:
    """Parse SPL XML bytes. Always returns a dict — parse_status tells you if it
    worked. Parser metadata (version, wall-clock start/end, duration, namespace) is
    captured on every path, including failures, so a future parser upgrade can tell
    exactly which archived files were parsed by an old version and need reprocessing.

    forced_error: set by the caller when the container itself was bad (corrupt zip,
    zip without an .xml member). The bytes are still archived; parsing is skipped.
    """
    label_hash = hashlib.sha256(raw_bytes).hexdigest()
    started_at = datetime.now(timezone.utc)
    started = time.perf_counter()

    def meta(extra=None):
        return {
            "source_file": source_file,
            "raw_xml": raw_bytes,
            "label_hash": label_hash,
            "parser_version": PARSER_VERSION,
            "parse_started_at": started_at,
            "parse_completed_at": datetime.now(timezone.utc),
            "parse_duration_ms": int((time.perf_counter() - started) * 1000),
            **(extra or {}),
        }

    if forced_error:
        return {**meta({"xml_namespace": None}), "parse_status": "failed",
                "parse_error": forced_error}

    try:
        root = ET.fromstring(raw_bytes)
    except ET.ParseError as exc:
        return {**meta({"xml_namespace": None}), "parse_status": "failed",
                "parse_error": str(exc) or repr(exc)}

    xml_namespace = root.tag.split("}")[0].lstrip("{") if root.tag.startswith("{") else None

    # setId is a CHILD ELEMENT (<setId root="..."/>), not a document attribute.
    # Do NOT fall back to <id root="..."> — that's the per-revision document ID,
    # a completely different value from the Set ID that persists across revisions.
    set_id_el = root.find("hl7:setId", HL7_NS)
    set_id = set_id_el.attrib.get("root", "") if set_id_el is not None else ""
    if not set_id:
        return {**meta({"xml_namespace": xml_namespace}), "parse_status": "failed",
                "parse_error": "no <setId> element found"}

    version_el = root.find(".//hl7:versionNumber", HL7_NS)
    version = int(version_el.attrib.get("value", "1")) if version_el is not None else 1
    title = element_text(root.find("hl7:title", HL7_NS))

    return {
        **meta({"xml_namespace": xml_namespace}),
        "parse_status": "parsed",
        "set_id": set_id,
        "version": version,
        "title": title or source_file,
        "effective_date": parse_effective_date(root),
        "ingredients": parse_ingredients(root),
        "products": parse_products(root),
        "sections": parse_sections(root),
    }


def get_or_create_source_file(cur, source_file: str, label_hash: str, raw_xml: bytes):
    """Returns (source_file_id, existing_status). Does NOT commit — all commits live
    in main() only, never inside helpers. INSERT-first with ON CONFLICT DO NOTHING,
    not SELECT-then-INSERT: two concurrent ingest processes both racing on the same
    file would otherwise both see "no row" from the SELECT and one of them would hit
    a unique-violation on the INSERT. Leading with the INSERT closes that race —
    whichever process loses just falls through to the SELECT below and picks up the
    winner's row."""
    cur.execute(
        """
        INSERT INTO dailymed_source_files (source_file, label_hash, raw_xml)
        VALUES (%s, %s, %s)
        ON CONFLICT (label_hash) DO NOTHING
        RETURNING id, parse_status
        """,
        (source_file, label_hash, psycopg2.Binary(raw_xml)),
    )
    row = cur.fetchone()
    if row:
        return row[0], row[1]  # this call created the row

    cur.execute(
        "SELECT id, parse_status FROM dailymed_source_files WHERE label_hash = %s",
        (label_hash,),
    )
    return cur.fetchone()


def mark_failed(cur, source_file_id: int, data: dict) -> None:
    """No commit here either — see get_or_create_source_file docstring."""
    cur.execute(
        """
        UPDATE dailymed_source_files
        SET parse_status = 'failed',
            parse_error = %s,
            parser_version = %s,
            xml_namespace = %s,
            parse_started_at = %s,
            parse_completed_at = %s,
            parse_duration_ms = %s
        WHERE id = %s
        """,
        (data["parse_error"], data["parser_version"], data["xml_namespace"],
         data["parse_started_at"], data["parse_completed_at"], data["parse_duration_ms"],
         source_file_id),
    )


def mark_parsed(cur, source_file_id: int, data: dict) -> None:
    cur.execute(
        """
        UPDATE dailymed_source_files
        SET parse_status = 'parsed',
            parser_version = %s,
            xml_namespace = %s,
            parse_started_at = %s,
            parse_completed_at = %s,
            parse_duration_ms = %s
        WHERE id = %s
        """,
        (data["parser_version"], data["xml_namespace"], data["parse_started_at"],
         data["parse_completed_at"], data["parse_duration_ms"], source_file_id),
    )


def insert_label_and_related(cur, source_file_id: int, data: dict) -> None:
    """Insert label + all related rows + flip source status to 'parsed', all
    uncommitted — caller commits once, atomically, so a failure anywhere here leaves
    the source row at 'pending' instead of falsely marked 'parsed' with incomplete
    data."""
    set_id, version = data["set_id"], data["version"]

    # ON CONFLICT DO NOTHING, not DO UPDATE: if (set_id, version) already has a label
    # row from a DIFFERENT source_file_id — e.g. the same revision shows up in both a
    # full release and a later monthly update with slightly different bytes — we
    # deliberately don't repoint dailymed_labels.source_file_id to this file.
    # source_file_id is UNIQUE, so repointing it would silently orphan the original
    # file's 'parsed' status from any label row. Recognizing this as a duplicate and
    # skipping re-insertion is simpler and keeps exactly one clear owner per label.
    cur.execute(
        """
        INSERT INTO dailymed_labels (source_file_id, set_id, version, title, effective_date)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (set_id, version) DO NOTHING
        RETURNING id
        """,
        (source_file_id, set_id, version, data["title"], data["effective_date"]),
    )
    row = cur.fetchone()

    if row is None:
        # Duplicate content under a different source_file_id — (set_id, version) is
        # already fully captured (label + ingredients + products + sections) under
        # the original source file. Nothing left to insert here. This file still
        # parsed correctly, so mark it 'parsed' rather than leaving it stuck at
        # 'pending' forever on every future retry — but note that means 'parsed'
        # does NOT imply this source file owns a dailymed_labels row. (See the
        # matching note on dailymed_source_files.parse_status.)
        mark_parsed(cur, source_file_id, data)
        return

    label_id = row[0]

    if data["ingredients"]:
        execute_values(
            cur,
            """
            INSERT INTO dailymed_ingredients (label_id, set_id, name, name_norm, is_active)
            VALUES %s
            ON CONFLICT (label_id, name_norm, is_active) DO NOTHING
            """,
            [(label_id, set_id, i["name"], i["name_norm"], i["is_active"])
             for i in data["ingredients"]],
        )

    if data["products"]:
        execute_values(
            cur,
            """
            INSERT INTO dailymed_products
                (label_id, set_id, product_name, product_name_norm, generic_name,
                 product_code, product_code_system, dose_form_code, dose_form_label,
                 route_code, route_label)
            VALUES %s
            ON CONFLICT (label_id, product_name_norm, COALESCE(product_code, ''), COALESCE(route_code, '')) DO NOTHING
            """,
            [
                (label_id, set_id, p["product_name"], p["product_name_norm"],
                 p["generic_name"], p["product_code"], p["product_code_system"],
                 p["dose_form_code"], p["dose_form_label"], p["route_code"],
                 p["route_label"])
                for p in data["products"]
            ],
        )

    if data["sections"]:
        execute_values(
            cur,
            """
            INSERT INTO dailymed_sections
                (label_id, set_id, version, spl_section_id, parent_spl_section_id,
                 section_code, section_key, section_display_name, section_title,
                 section_text)
            VALUES %s
            """,
            [
                (label_id, set_id, version, s["spl_section_id"],
                 s["parent_spl_section_id"], s["section_code"], s["section_key"],
                 s["section_display_name"], s["section_title"], s["section_text"])
                for s in data["sections"]
            ],
        )
        # Resolve parent_spl_section_id (XML-level) into parent_section_id (real FK),
        # scoped to this label.
        cur.execute(
            """
            UPDATE dailymed_sections child
            SET parent_section_id = parent.id
            FROM dailymed_sections parent
            WHERE child.label_id = %s
              AND child.parent_spl_section_id = parent.spl_section_id
              AND parent.label_id = %s
            """,
            (label_id, label_id),
        )

    mark_parsed(cur, source_file_id, data)


def iter_source_units(input_dir: Path):
    """Yield (source_file, raw_bytes, forced_error) for every label XML.

    - Loose .xml files are yielded as-is.
    - Inner label .zip files (how the DailyMed full release actually unpacks:
      one zip per label, containing the XML + images) have each .xml member read
      in memory and yielded as "relative/zip/path::member.xml".
    - A corrupt zip, or a zip without any .xml member, is yielded with
      forced_error set and the zip's own bytes as the archive payload — the
      "never lose a byte" guarantee applies to those too.
    """
    xml_files = sorted(input_dir.rglob("*.xml"))
    zip_files = sorted(input_dir.rglob("*.zip"))

    for path in xml_files:
        yield str(path.relative_to(input_dir)), path.read_bytes(), None

    for path in zip_files:
        rel = str(path.relative_to(input_dir))
        try:
            with zipfile.ZipFile(path) as zf:
                members = [n for n in zf.namelist() if n.lower().endswith(".xml")]
                if not members:
                    yield rel, path.read_bytes(), "no .xml member found in zip"
                    continue
                for member in members:
                    yield f"{rel}::{member}", zf.read(member), None
        except zipfile.BadZipFile as exc:
            yield rel, path.read_bytes(), f"corrupt zip: {exc}"


def process_unit(cur, source_file: str, raw_bytes: bytes, forced_error: str | None) -> str:
    """Process one label file inside the caller's open transaction — no commit here,
    same rule as every other helper. Returns 'processed', 'skipped', or 'error'.
    Raises on unexpected DB errors so main() can roll back and retry the batch."""
    label_hash = hashlib.sha256(raw_bytes).hexdigest()

    source_file_id, status = get_or_create_source_file(cur, source_file, label_hash, raw_bytes)

    # Only skip rows already fully parsed. A 'pending' row means a previous run was
    # interrupted before finishing — it must be retried, not skipped, or interrupted
    # files get silently and permanently lost.
    if status == "parsed":
        return "skipped"
    if status == "failed":
        return "skipped"  # change to retry-on-failed if you want automatic re-attempts

    data = parse_label(raw_bytes, source_file, forced_error)
    if data["parse_status"] == "failed":
        mark_failed(cur, source_file_id, data)
        print(f"PARSE FAILED {source_file}: {data['parse_error']}", file=sys.stderr)
        return "error"

    insert_label_and_related(cur, source_file_id, data)
    return "processed"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", required=True,
                        help="Folder with unzipped SPL parts (inner label zips and/or loose XML)")
    parser.add_argument("--database-url", required=True, help="Postgres connection string")
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE,
                        help="Commit every N files (default 250)")
    parser.add_argument("--limit", type=int, default=None,
                        help="Stop after N files (for smoke tests)")
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    units = iter_source_units(input_dir)

    conn = psycopg2.connect(args.database_url)
    conn.autocommit = False

    # main() is the ONLY place that calls conn.commit() / conn.rollback() in this
    # whole script — every helper above just issues SQL against the cursor it's
    # given. That's an intentional choice, not an oversight: keeping transaction
    # boundaries in one place makes it obvious exactly what's atomic (a whole
    # batch) versus what isn't.
    processed = skipped = errors = total = 0
    start = time.perf_counter()
    try:
        with conn.cursor() as cur:
            done = False
            while not done:
                batch = []
                while len(batch) < args.batch_size:
                    try:
                        batch.append(next(units))
                    except StopIteration:
                        done = True
                        break
                    if args.limit is not None and total + len(batch) >= args.limit:
                        done = True
                        break
                if not batch:
                    break
                try:
                    # Fast path: the whole batch shares one transaction, one commit —
                    # this is the throughput win over committing every single file.
                    counts = {"processed": 0, "skipped": 0, "error": 0}
                    for source_file, raw_bytes, forced_error in batch:
                        counts[process_unit(cur, source_file, raw_bytes, forced_error)] += 1
                    conn.commit()
                    processed += counts["processed"]
                    skipped += counts["skipped"]
                    errors += counts["error"]
                except Exception as exc:
                    # Something in this batch broke the transaction (e.g. a
                    # constraint violation) — roll back the whole batch and redo it
                    # file-by-file so only the actual bad file gets isolated; the
                    # other ~249 still commit.
                    conn.rollback()
                    print(f"BATCH FAILED (falling back to per-file): {exc}", file=sys.stderr)
                    for source_file, raw_bytes, forced_error in batch:
                        try:
                            result = process_unit(cur, source_file, raw_bytes, forced_error)
                            conn.commit()
                            if result == "processed":
                                processed += 1
                            elif result == "skipped":
                                skipped += 1
                            else:
                                errors += 1
                        except Exception as file_exc:
                            conn.rollback()  # source row stays 'pending' — retried next run
                            errors += 1
                            print(f"INSERT FAILED {source_file}: {file_exc}", file=sys.stderr)

                total += len(batch)
                elapsed = time.perf_counter() - start
                rate = total / elapsed if elapsed > 0 else 0.0
                print(f"{total} files  processed={processed} skipped={skipped} "
                      f"errors={errors}  ({rate:.0f} files/s)")
    finally:
        conn.close()

    print(f"Done. processed={processed} skipped={skipped} errors={errors}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
