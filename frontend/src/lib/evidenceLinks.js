/**
 * Normalize action evidence into clickable source links for finding cards.
 */

function friendlyLabel(raw) {
  const text = String(raw || "").trim();
  if (!text) return "View source";
  const lower = text.toLowerCase();
  if (lower.includes("dailymed") || lower.includes("fda label") || lower === "fda") {
    return "FDA DailyMed";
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
  const url = item.url || item.reference_url || item.source_url || item.document_url;
  if (!url || !/^https?:\/\//i.test(String(url))) return null;
  return String(url);
}

function shortDocumentTitle(title) {
  const text = String(title || "").trim();
  if (!text) return "";
  // Prefer the product name before long parenthetical / dosage trails.
  const clipped = text.split(/\s+[–—-]\s+/)[0].trim();
  if (clipped.length <= 48) return clipped;
  return `${clipped.slice(0, 45).trim()}…`;
}

function isSupportingReference(item) {
  const role = String(item?.role || "").toLowerCase();
  if (role === "patient_education" || role === "supporting") return true;
  const source = String(item?.source || "").toLowerCase();
  return source.includes("medlineplus") || source.includes("medline plus");
}

/**
 * Calm domain · source line for finding cards when provenance is present.
 * @param {object} action
 * @returns {string|null}
 */
export function evidenceProvenanceLabel(action) {
  const domain = String(action?.evidence_domain || "").trim();
  const source = String(action?.evidence_source || "").trim();
  if (domain && source) return `${domain} · ${source}`;
  if (domain) return domain;
  if (source) return source;
  return null;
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
 */
export function evidenceDisplayLabel(item) {
  const source = friendlyLabel(
    item?.source
    || item?.document_title
    || item?.source_type
    || item?.type
    || "View source"
  );
  const section = String(item?.section || item?.section_name || "").trim();
  const docTitle = shortDocumentTitle(
    item?.document_title || item?.label_title || item?.title || ""
  );
  const isDailyMed = /dailymed|fda label/i.test(source) || /dailymed/i.test(String(item?.reference_url || item?.url || ""));
  const supporting = isSupportingReference(item);

  let base;
  if (isDailyMed && section && docTitle) {
    base = `${source} · ${docTitle} · ${section}`;
  } else if (section && docTitle) {
    base = `${source} · ${docTitle} · ${section}`;
  } else if (section) {
    base = `${source} · ${section}`;
  } else if (isDailyMed && docTitle) {
    base = `${source} · ${docTitle}`;
  } else {
    base = source;
  }

  // MedlinePlus is supporting patient education — never implied as the alert source.
  if (supporting && /medlineplus/i.test(source)) {
    return `Supporting · ${base}`;
  }
  return base;
}

/**
 * @param {object} action
 * @returns {{ label: string, url: string, section?: string, documentTitle?: string, role?: string }[]}
 */
export function evidenceLinksForAction(action) {
  const links = [];
  const seen = new Set();

  function add(item, { forceSupporting = false } = {}) {
    const url = evidenceUrl(item);
    if (!url) return;
    const key = url.toLowerCase();
    if (seen.has(key)) return;
    seen.add(key);
    const payload = forceSupporting
      ? { ...item, role: item.role || "patient_education" }
      : item;
    links.push({
      label: evidenceDisplayLabel(payload),
      url,
      section: item.section || item.section_name || undefined,
      documentTitle:
        item.document_title || item.label_title || item.title || undefined,
      role: payload.role || (isSupportingReference(payload) ? "patient_education" : "primary"),
    });
  }

  for (const item of action?.evidence || []) {
    add(item);
  }

  for (const item of action?.supporting_references || []) {
    add(item, { forceSupporting: true });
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

  // Keep both a primary clinical link and a supporting (MedlinePlus) link when
  // present — never let a long evidence list crowd either one out of the card.
  if (links.length <= 4) return links;
  const primary = links.filter((link) => link.role !== "patient_education");
  const supporting = links.filter((link) => link.role === "patient_education");
  const kept = [];
  if (primary[0]) kept.push(primary[0]);
  if (supporting[0]) kept.push(supporting[0]);
  for (const link of links) {
    if (kept.length >= 4) break;
    if (!kept.some((item) => item.url === link.url)) kept.push(link);
  }
  return kept;
}
