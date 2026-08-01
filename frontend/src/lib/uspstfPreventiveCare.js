export const CLINICIAN_USPSTF_CARD_LIMIT = 12;
export const PATIENT_USPSTF_CARD_LIMIT = 5;

export const USPSTF_SOURCE_NAME = "U.S. Preventive Services Task Force";
export const USPSTF_INDEX_URL =
  "https://www.uspreventiveservicestaskforce.org/uspstf/recommendation-topics";
export const USPSTF_COPYRIGHT_FALLBACK_URL =
  "https://www.uspreventiveservicestaskforce.org/uspstf/recommendation-topics/copyright-notice";
export const USPSTF_CITATION_FALLBACK =
  "U.S. Preventive Services Task Force. Recommendation text reproduced verbatim from the authorized Prevention TaskForce API.";

const ALLOWED_TAGS = new Set(["p", "strong", "em", "ul", "ol", "li", "br", "a"]);
const TAG_ALIASES = { b: "strong", i: "em" };
const BLOCKED_TAGS =
  /<(script|style|iframe|object|embed|form|input|button|svg|math|link|meta|base|video|audio|img)[^>]*>[\s\S]*?<\/\1>/gi;
const BLOCKED_SELF_CLOSING =
  /<(script|style|iframe|object|embed|form|input|button|svg|math|link|meta|base|video|audio|img)[^>]*\/?>/gi;

function normalizeSex(value) {
  const sex = String(value || "").trim().toLowerCase();
  if (sex === "m" || sex === "male") return "male";
  if (sex === "f" || sex === "female") return "female";
  return "";
}

export function normalizeUspstfSourceUrl(url) {
  if (!url || typeof url !== "string") return null;
  const trimmed = url.trim();
  if (!/^https?:\/\//i.test(trimmed)) return null;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
    return parsed.toString();
  } catch {
    return null;
  }
}

function sanitizeAnchorAttributes(rawAttrs) {
  const hrefMatch = rawAttrs.match(/\bhref\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))/i);
  const href = normalizeUspstfSourceUrl(hrefMatch?.[1] || hrefMatch?.[2] || hrefMatch?.[3] || "");
  if (!href) return "";
  return ` href="${href.replace(/"/g, "&quot;")}" rel="noreferrer" target="_blank"`;
}

function sanitizeTag(match, tagName, attrs, selfClosing) {
  const normalizedTag = TAG_ALIASES[tagName] || tagName;
  if (!ALLOWED_TAGS.has(normalizedTag)) return "";

  if (normalizedTag === "br") return "<br />";

  const cleanedAttrs = String(attrs || "")
    .replace(/\s+on\w+\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)/gi, "")
    .replace(/\s+style\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)/gi, "");

  if (normalizedTag === "a") {
    const anchorAttrs = sanitizeAnchorAttributes(cleanedAttrs);
    if (!anchorAttrs) return "";
    return selfClosing ? "" : `<a${anchorAttrs}>`;
  }

  if (selfClosing) return `<${normalizedTag} />`;
  return `<${normalizedTag}>`;
}

export function sanitizeUspstfHtml(html) {
  if (!html || typeof html !== "string") return "";

  let working = html
    .replace(BLOCKED_TAGS, "")
    .replace(BLOCKED_SELF_CLOSING, "")
    .replace(/<!--[\s\S]*?-->/g, "");

  working = working.replace(
    /<\s*(\/?)\s*([a-z0-9]+)([^>]*?)(\/?)\s*>/gi,
    (match, closing, tagName, attrs, selfClosing) => {
      const lower = tagName.toLowerCase();
      if (closing) {
        const normalizedTag = TAG_ALIASES[lower] || lower;
        return ALLOWED_TAGS.has(normalizedTag) ? `</${normalizedTag}>` : "";
      }
      return sanitizeTag(match, lower, attrs, Boolean(selfClosing));
    },
  );

  if (!/<a\s/i.test(working)) {
    working = working.replace(/<\/a>/gi, "");
  }

  return working.replace(/\s{2,}/g, " ").trim();
}

function pickHtml(item, primaryKey, fallbackKey) {
  const primary = item?.[primaryKey];
  if (typeof primary === "string" && primary.trim()) {
    return sanitizeUspstfHtml(primary);
  }
  const legacy = item?.[fallbackKey];
  if (typeof legacy === "string" && legacy.trim()) {
    return sanitizeUspstfHtml(legacy);
  }
  return "";
}

function normalizeCard(item, index) {
  if (!item || typeof item !== "object") return null;

  const titleHtml = pickHtml(item, "title_html", "title");
  const textHtml = pickHtml(item, "text_html", "text");
  if (!titleHtml && !textHtml) return null;

  const id = item.id ?? item.recommendation_id ?? `uspstf-${index}`;
  const grade = String(item.grade || "").trim().toUpperCase() || null;
  const topic = String(item.topic || "").trim() || null;
  const sourceUrl = normalizeUspstfSourceUrl(item.url || item.source_url || item.sourceUrl);

  return {
    id: String(id),
    grade,
    topic,
    titleHtml,
    textHtml,
    sourceUrl,
  };
}

function normalizePatientCard(item, index) {
  if (!item || typeof item !== "object") return null;

  const grade = String(item.grade || "").trim().toUpperCase();
  if (grade && grade !== "A" && grade !== "B") return null;
  const id = item.id ?? item.recommendation_id ?? `uspstf-${index}`;
  const topic = String(item.topic || "").trim() || null;
  const consumer = item.consumer && typeof item.consumer === "object" ? item.consumer : null;

  if (consumer) {
    const titleHtml = pickHtml(consumer, "title_html", "title");
    const summaryHtml = pickHtml(consumer, "summary_html", "summary");
    const textHtml = pickHtml(consumer, "text_html", "text");
    const sourceUrl = normalizeUspstfSourceUrl(
      consumer.url || consumer.source_url || consumer.sourceUrl,
    );
    if (!titleHtml && !summaryHtml && !textHtml && !sourceUrl) return null;
    return {
      id: String(id),
      grade: grade || null,
      topic,
      titleHtml,
      summaryHtml,
      textHtml,
      sourceUrl,
      materialType: consumer.material_type || consumer.materialType || null,
      materialTitle: consumer.material_title || consumer.materialTitle || null,
    };
  }

  const legacyTitle = pickHtml(item, "consumer_title_html", "consumer_title");
  const legacySummary = pickHtml(item, "consumer_summary_html", "consumer_summary");
  const legacyText = pickHtml(item, "consumer_text_html", "consumer_text");
  const sourceUrl = normalizeUspstfSourceUrl(
    item.consumer_url || item.consumerUrl || item.url || item.source_url,
  );
  if (legacyTitle || legacySummary || legacyText) {
    return {
      id: String(id),
      grade: grade || null,
      topic,
      titleHtml: legacyTitle,
      summaryHtml: legacySummary || legacyText,
      textHtml: legacyText && legacyText !== legacySummary ? legacyText : "",
      sourceUrl,
      materialType: "consumer_tool",
    };
  }

  if (!topic && !sourceUrl) return null;
  return {
    id: String(id),
    grade,
    topic,
    titleHtml: topic ? sanitizeUspstfHtml(`<p>${topic}</p>`) : "",
    summaryHtml: "",
    textHtml: "",
    sourceUrl,
    materialType: "topic_link",
  };
}

function dedupeCards(cards) {
  const seen = new Set();
  const output = [];
  for (const card of cards) {
    const key = card.id || `${card.titleHtml}-${card.textHtml}`;
    if (seen.has(key)) continue;
    seen.add(key);
    output.push(card);
  }
  return output;
}

function resolveStatus(preventiveCareReport, uspstf) {
  const report = preventiveCareReport && typeof preventiveCareReport === "object"
    ? preventiveCareReport
    : {};
  const explicit = report.uspstf_status || uspstf?.status;
  if (explicit === "ready" || explicit === "unavailable" || explicit === "incomplete_profile" || explicit === "none_due") {
    return explicit;
  }
  if (!uspstf) return "unavailable";
  if (report.profile_incomplete || uspstf.profile_incomplete) return "incomplete_profile";
  return "unavailable";
}

export function buildUspstfPreventiveCareModel(preventiveCareReport) {
  const report = preventiveCareReport && typeof preventiveCareReport === "object"
    ? preventiveCareReport
    : null;

  if (!report) {
    return {
      status: "unavailable",
      cards: [],
      patientCards: [],
      totalCount: 0,
      patientTotalCount: 0,
      citation: USPSTF_CITATION_FALLBACK,
      copyrightUrl: USPSTF_COPYRIGHT_FALLBACK_URL,
      sourceName: USPSTF_SOURCE_NAME,
      retrievedAt: null,
      datasetVersion: null,
      message: "USPSTF preventive recommendation data is not available in this environment.",
    };
  }

  const uspstf = report.uspstf_recommendations;
  const status = resolveStatus(report, uspstf);
  const rawItems = Array.isArray(uspstf?.items) ? uspstf.items : [];
  const cards = dedupeCards(
    rawItems.map((item, index) => normalizeCard(item, index)).filter(Boolean),
  );
  const patientCards = dedupeCards(
    rawItems.map((item, index) => normalizePatientCard(item, index)).filter(Boolean),
  );

  const citation = String(
    uspstf?.citation || report.uspstf_citation || USPSTF_CITATION_FALLBACK,
  ).trim();
  const copyrightUrl = normalizeUspstfSourceUrl(
    uspstf?.copyright_notice_url || report.uspstf_copyright_notice_url,
  ) || USPSTF_COPYRIGHT_FALLBACK_URL;

  const model = {
    status: status === "ready" && cards.length === 0 ? "none_due" : status,
    cards,
    patientCards,
    totalCount: cards.length,
    patientTotalCount: patientCards.length,
    citation,
    copyrightUrl,
    sourceName: String(uspstf?.organization || USPSTF_SOURCE_NAME),
    retrievedAt: uspstf?.retrieved_at || uspstf?.synced_at || null,
    datasetVersion: uspstf?.dataset_version || uspstf?.etag || null,
    message: null,
  };

  if (model.status === "unavailable") {
    model.message = "USPSTF preventive recommendation data is not available in this environment.";
  } else if (model.status === "incomplete_profile") {
    model.message = "Add patient age and sex to load USPSTF preventive recommendations.";
  }

  return model;
}

export function selectUspstfCards(model, { limit = CLINICIAN_USPSTF_CARD_LIMIT, expanded = false } = {}) {
  if (!model?.cards?.length) return [];
  if (expanded || !Number.isFinite(limit)) return model.cards;
  return model.cards.slice(0, Math.max(0, limit));
}

export function shouldShowClinicianPreventiveSection(model) {
  if (!model) return false;
  return model.status === "ready" || model.status === "unavailable" || model.status === "incomplete_profile";
}

export function shouldShowPatientPreventiveSection(model) {
  return model?.status === "ready" && (model.patientCards?.length || 0) > 0;
}

export function selectUspstfPatientCards(model, { limit = PATIENT_USPSTF_CARD_LIMIT, expanded = false } = {}) {
  const cards = model?.patientCards || [];
  if (!cards.length) return [];
  if (expanded || !Number.isFinite(limit)) return cards;
  return cards.slice(0, Math.max(0, limit));
}

export function summarizeUspstfGrades(cards) {
  const counts = {};
  for (const card of cards || []) {
    const grade = String(card.grade || "").trim().toUpperCase();
    if (!grade) continue;
    counts[grade] = (counts[grade] || 0) + 1;
  }
  const parts = Object.keys(counts)
    .sort()
    .map((grade) => `${counts[grade]} Grade ${grade}`);
  return parts.length ? parts.join(" · ") : null;
}

export function clinicianPreventiveSectionDefaultExpanded(model) {
  return model?.status === "ready" && (model?.totalCount || 0) > 0;
}

export function patientPreventiveSectionDefaultExpanded() {
  return false;
}

export function formatClinicianPreventiveHeader(model) {
  const base = "USPSTF preventive recommendations";
  if (model?.status === "ready" && model.totalCount > 0) {
    return `${base} (${model.totalCount})`;
  }
  return base;
}

export function formatPatientPreventiveHeader(model) {
  const base = "Screenings and preventive care to discuss with your doctor";
  const count = model?.patientTotalCount ?? model?.totalCount ?? 0;
  if (count > 0) {
    return `${base} (${count})`;
  }
  return base;
}

export function formatPatientPreventiveCollapsedPreview(count) {
  if (!count || count < 1) return null;
  const label = count === 1 ? "recommendation is" : "recommendations are";
  return `${count} preventive care ${label} available based on the information in your profile.`;
}

export function formatPatientPreventiveVisibilitySummary(visibleCount, totalCount) {
  if (!totalCount || visibleCount >= totalCount) return null;
  const label = totalCount === 1 ? "recommendation" : "recommendations";
  return `Showing ${visibleCount} of ${totalCount} ${label}.`;
}

export function buildClinicianPreventivePresentation(model, { expanded = false } = {}) {
  const visibleCards = selectUspstfCards(model, {
    limit: CLINICIAN_USPSTF_CARD_LIMIT,
    expanded,
  });
  const hiddenCount = Math.max(0, (model?.totalCount || 0) - visibleCards.length);
  return {
    showSection: shouldShowClinicianPreventiveSection(model),
    showCards: model?.status === "ready" && visibleCards.length > 0,
    showOperationalMessage: model?.status === "unavailable" || model?.status === "incomplete_profile",
    operationalMessage: model?.message || null,
    visibleCards,
    hiddenCount,
    showGradeBadges: true,
    cardLimit: CLINICIAN_USPSTF_CARD_LIMIT,
    header: formatClinicianPreventiveHeader(model),
    gradeSummary: model?.status === "ready" ? summarizeUspstfGrades(model.cards) : null,
    defaultSectionExpanded: clinicianPreventiveSectionDefaultExpanded(model),
    expandLabel: hiddenCount > 0 ? `Show ${hiddenCount} more USPSTF recommendations` : null,
    indexUrl: USPSTF_INDEX_URL,
  };
}

export function buildPatientPreventivePresentation(model, { expanded = false } = {}) {
  const visibleCards = selectUspstfPatientCards(model, {
    limit: PATIENT_USPSTF_CARD_LIMIT,
    expanded,
  });
  const totalCount = model?.patientTotalCount ?? model?.totalCount ?? 0;
  const hiddenCount = Math.max(0, totalCount - visibleCards.length);
  return {
    showSection: shouldShowPatientPreventiveSection(model),
    visibleCards,
    hiddenCount,
    showGradeBadges: false,
    cardLimit: PATIENT_USPSTF_CARD_LIMIT,
    header: formatPatientPreventiveHeader(model),
    collapsedPreview: formatPatientPreventiveCollapsedPreview(totalCount),
    visibilitySummary: formatPatientPreventiveVisibilitySummary(visibleCards.length, totalCount),
    defaultSectionExpanded: patientPreventiveSectionDefaultExpanded(),
    expandLabel: hiddenCount > 0
      ? `Show ${hiddenCount} more recommendation${hiddenCount === 1 ? "" : "s"}`
      : null,
    indexUrl: USPSTF_INDEX_URL,
    intro:
      "Based on the information available in your profile, these USPSTF consumer materials may be helpful to discuss with your healthcare professional.",
    sourceLabel: `Source: ${USPSTF_SOURCE_NAME}`,
    consumerLinkLabel: "View USPSTF information for consumers ↗",
    copyrightUrl: model?.copyrightUrl || USPSTF_COPYRIGHT_FALLBACK_URL,
    citation: model?.citation || USPSTF_CITATION_FALLBACK,
  };
}

export function buildUspstfAskPrompt(card) {
  const title = card?.titleHtml?.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim()
    || card?.topic
    || "this USPSTF preventive recommendation";
  return [
    `Explain this USPSTF preventive recommendation for this patient: ${title}.`,
    "Do not create a new recommendation or claim eligibility beyond the supplied matching information.",
  ].join(" ");
}

export function preventiveCareReportFromAnalysis(report) {
  return report?.result?.preventive_care_report || null;
}

export function patientHasUspstfDemographics(patient) {
  if (!patient || patient.age == null) return false;
  return Boolean(normalizeSex(patient.sex));
}
