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
  const docTitle = shortDocumentTitle(item?.document_title || item?.label_title || "");
  const isDailyMed = /dailymed|fda label/i.test(source) || /dailymed/i.test(String(item?.reference_url || item?.url || ""));

  if (isDailyMed && section && docTitle) {
    return `${source} · ${docTitle} · ${section}`;
  }
  if (section && docTitle) {
    return `${source} · ${docTitle} · ${section}`;
  }
  if (section) return `${source} · ${section}`;
  if (isDailyMed && docTitle) return `${source} · ${docTitle}`;
  return source;
}

/**
 * @param {object} action
 * @returns {{ label: string, url: string, section?: string, documentTitle?: string }[]}
 */
export function evidenceLinksForAction(action) {
  const links = [];
  const seen = new Set();

  function add(item) {
    const url = evidenceUrl(item);
    if (!url) return;
    const key = url.toLowerCase();
    if (seen.has(key)) return;
    seen.add(key);
    links.push({
      label: evidenceDisplayLabel(item),
      url,
      section: item.section || item.section_name || undefined,
      documentTitle: item.document_title || item.label_title || undefined,
    });
  }

  for (const item of action?.evidence || []) {
    add(item);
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
    });
  }

  return links.slice(0, 4);
}
