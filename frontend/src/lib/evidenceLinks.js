/**
 * Normalize action evidence into clickable source links for finding cards.
 *
 * Allergy and pregnancy findings treat DailyMed / MotherToBaby / MedlinePlus as
 * co-decision sources (OR across sources). Display labels are equal — never
 * prefixed with "Supporting ·". Cards prefer clickable Source links;
 * evidenceProvenanceLabel is a fallback when no URLs exist (source only).
 */

import { resolveGuidelineUrl } from "./guidelineUrls.js";

function friendlyLabel(raw) {
  const text = String(raw || "").trim();
  if (!text) return "View source";
  const lower = text.toLowerCase();
  if (
    lower.includes("pharmacist-curated")
    || lower.includes("pharmacist curated")
    || lower.includes("lexicomp")
    || lower.includes("uptodate")
  ) {
    return "FDA DailyMed";
  }
  if (lower.includes("dailymed") || lower.includes("fda label") || lower === "fda") {
    return "FDA DailyMed";
  }
  if (lower.includes("fda drug safety") || lower.includes("drug safety communication")) {
    return "FDA Drug Safety Communication";
  }
  if (lower.includes("openrx infer") || lower.includes("infer graph")) {
    return "FDA Drug Safety Communication";
  }
  if (lower.includes("medlineplus") || lower.includes("medline plus")) {
    return "MedlinePlus";
  }
  if (lower.includes("lactmed")) return "LactMed";
  if (lower.includes("mothertobaby") || lower.includes("mother to baby")) {
    return "MotherToBaby";
  }
  if (lower.includes("beers")) return "AGS Beers Criteria";
  if (lower.includes("acc") || lower.includes("aha")) return "ACC/AHA";
  if (lower.includes("kdigo")) return "KDIGO";
  if (lower.includes("ada")) return "ADA";
  if (text.length > 40) return `${text.slice(0, 37).trim()}…`;
  return text;
}

function evidenceUrl(item) {
  if (!item || typeof item !== "object") return null;
  const raw = item.url || item.reference_url || item.source_url || item.document_url;
  if (!raw || !/^https?:\/\//i.test(String(raw))) return null;
  const source = item.source || item.sourceTitle || item.organization || "";
  const rawUrl = String(raw);
  const blob = `${source} ${rawUrl}`.toLowerCase();

  // Drug label / patient-education sources keep their stored URLs — not KM navigation.
  if (
    /medlineplus\.gov|dailymed\.nlm\.nih\.gov|mothertobaby\.org|lactmed/.test(blob)
    || /medline\s*plus|dailymed|mothertobaby|mother to baby|lactmed|fda label/.test(
      String(source).toLowerCase()
    )
  ) {
    return rawUrl;
  }

  const resolved = resolveGuidelineUrl(rawUrl, source, item.organization);
  if (resolved) return resolved;
  return rawUrl;
}

function shortDocumentTitle(title) {
  const text = String(title || "").trim();
  if (!text) return "";
  // Prefer the product name before long parenthetical / dosage trails.
  const clipped = text.split(/\s+[–—-]\s+/)[0].trim();
  if (clipped.length <= 48) return clipped;
  return `${clipped.slice(0, 45).trim()}…`;
}

/**
 * True when this row should keep a reserved card slot alongside primary links.
 * Does not affect display labels — co-sources are labeled equally.
 */
function isCoSourceReference(item) {
  const role = String(item?.role || "").toLowerCase();
  if (role === "primary") return false;
  if (
    role === "patient_education"
    || role === "supporting"
    || role === "supporting_validation"
    || role === "co_source"
  ) {
    return true;
  }
  const source = String(item?.source || "").toLowerCase();
  // Legacy MedlinePlus enrichment without an explicit role.
  return (
    source.includes("medlineplus")
    || source.includes("medline plus")
    || source.includes("mothertobaby")
    || source.includes("mother to baby")
  );
}

function defaultSectionForSource(source) {
  if (/medlineplus/i.test(source)) return "Patient drug information";
  if (/mothertobaby/i.test(source)) return "Fact sheet";
  return "";
}

/**
 * Plain evidence-source string for finding cards when no clickable links exist.
 * Shows source only (e.g. MedlinePlus, DailyMed) — not evidence_domain.
 * Prefer evidenceLinksForAction; use this only as a no-URL fallback.
 * @param {object} action
 * @returns {string|null}
 */
export function evidenceProvenanceLabel(action) {
  const source = String(action?.evidence_source || "").trim();
  return source || null;
}

/**
 * Soft MedlinePlus consistency note for allergy findings (never hides the alert).
 * @param {object} action
 * @returns {string|null}
 */
export function medlineplusConsistencyNote(action) {
  const status = String(action?.medlineplus_status || "").toLowerCase();
  if (!status || status === "supports") return null;
  if (status === "unavailable") {
    return "Patient education link unavailable — FDA label evidence still applies.";
  }
  if (status === "unclear") {
    return "Patient education page available; allergy language not clearly matched.";
  }
  return null;
}

/**
 * Build a patient-facing label that names the source and, for DailyMed,
 * the specific section (and label title when available).
 * Co-decision sources (MedlinePlus, MotherToBaby, DailyMed) are equal — no
 * "Supporting ·" hierarchy prefix.
 */
export function evidenceDisplayLabel(item) {
  const source = friendlyLabel(
    item?.source
    || item?.document_title
    || item?.source_type
    || item?.type
    || "View source"
  );
  const section = String(
    item?.section || item?.section_name || defaultSectionForSource(source)
  ).trim();
  const docTitle = shortDocumentTitle(
    item?.document_title || item?.label_title || item?.title || ""
  );
  const isDailyMed = /dailymed|fda label/i.test(source) || /dailymed/i.test(String(item?.reference_url || item?.url || ""));

  if (isDailyMed && section && docTitle) {
    return `${source} · ${docTitle} · ${section}`;
  }
  if (section && docTitle) {
    return `${source} · ${docTitle} · ${section}`;
  }
  if (section) {
    return `${source} · ${section}`;
  }
  if (isDailyMed && docTitle) {
    return `${source} · ${docTitle}`;
  }
  return source;
}

/**
 * @param {object} action
 * @returns {{ label: string, url: string, section?: string, documentTitle?: string, role?: string }[]}
 */
export function evidenceLinksForAction(action) {
  const links = [];
  const seen = new Set();

  function add(item, { forceCoSource = false } = {}) {
    const url = evidenceUrl(item);
    if (!url) return;
    const key = url.toLowerCase();
    if (seen.has(key)) return;
    seen.add(key);
    const payload = forceCoSource
      ? { ...item, role: item.role || "co_source" }
      : item;
    const role = payload.role
      || (isCoSourceReference(payload) ? "co_source" : "primary");
    links.push({
      label: evidenceDisplayLabel(payload),
      url,
      section: payload.section || payload.section_name || defaultSectionForSource(
        friendlyLabel(payload.source || "")
      ) || undefined,
      documentTitle:
        item.document_title || item.label_title || item.title || undefined,
      role,
    });
  }

  for (const item of action?.evidence || []) {
    add(item);
  }

  for (const item of action?.supporting_references || []) {
    add(item, { forceCoSource: true });
  }

  const meta = action?.evidence_metadata;
  if (meta && typeof meta === "object") {
    add(meta);
  }

  if (action?.reference_url || action?.evidence_url) {
    add({
      source: action.source_label || action.evidence_source || action.source || "View source",
      section: action.section,
      document_title: action.document_title || action.label_title || action.evidence_document,
      reference_url: action.reference_url || action.evidence_url,
      role: "primary",
    });
  }

  // Keep both a primary clinical link and a co-source (e.g. MedlinePlus) link when
  // present — never let a long evidence list crowd either one out of the card.
  if (links.length <= 4) return links;
  const primary = links.filter((link) => !isReservedCoSourceRole(link.role));
  const coSources = links.filter((link) => isReservedCoSourceRole(link.role));
  const kept = [];
  if (primary[0]) kept.push(primary[0]);
  if (coSources[0]) kept.push(coSources[0]);
  for (const link of links) {
    if (kept.length >= 4) break;
    if (!kept.some((item) => item.url === link.url)) kept.push(link);
  }
  return kept;
}

function isReservedCoSourceRole(role) {
  const value = String(role || "").toLowerCase();
  return (
    value === "patient_education"
    || value === "supporting"
    || value === "supporting_validation"
    || value === "co_source"
  );
}
