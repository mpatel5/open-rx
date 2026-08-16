import {
  buildClinicalTimeline,
  buildExecutiveWorkspaceFromReport,
  buildExtendedPatientInfo,
  buildImmediateActions,
  buildMedicationReviewCards,
  buildRecommendationCards,
  groupFindingsByClinicalBand,
} from "./clinicalCommandCenter.js";
import { evidenceLinksForAction } from "./evidenceLinks.js";
import {
  guidelineNavigationUrl,
  inferSourceId,
  normalizeSupportingGuideline,
} from "./guidelineRegistry.js";
import { resolveKnowledgeSource, normalizeEvidenceRecord } from "./knowledgeSourceRegistry.js";
import { documentedLabsFromReport, missingLabsFromReport } from "./missingLabs.js";
import {
  buildUspstfPreventiveCareModel,
  preventiveCareReportFromAnalysis,
} from "./uspstfPreventiveCare.js";

const PRIORITY_RANK = { Critical: 0, High: 1, Medium: 2, Low: 3 };

export const INTENT_SHORTCUTS = [
  {
    id: "explain_findings",
    label: "Explain these findings",
    prompt: "Explain today's prioritized findings and how they relate to this patient's chart.",
  },
  {
    id: "optimize_regimen",
    label: "Optimize this regimen",
    prompt: "What regimen optimizations would have the highest impact for this patient today?",
  },
  {
    id: "build_assessment",
    label: "Build today's assessment",
    prompt: "Draft a concise assessment paragraph I can paste into today's visit note.",
  },
  {
    id: "find_guidelines",
    label: "Find supporting guidelines",
    prompt: "Which guidelines and label sections support the top findings for this patient?",
  },
];

function severityToPriority(severity) {
  const value = String(severity || "").toLowerCase();
  if (value === "high") return "Critical";
  if (value === "medium") return "Medium";
  return "Low";
}

function medicationFromClinicalFinding(finding) {
  const medFact = (finding?.patientFacts || []).find(
    (fact) => String(fact?.type || "").toLowerCase() === "medication"
  );
  return medFact?.displayName || null;
}

function isGuidelineEvidence(item) {
  return String(item?.sourceType || item?.source_type || "").toLowerCase() === "guideline_rag";
}

const ZOLPIDEM_DAILYMED_URL =
  "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=2abdcf77-d3ed-42bc-acd9-545aab75d567";

function isPlaceholderDailyMedUrl(url) {
  if (!url) return true;
  const value = String(url);
  return /^https:\/\/dailymed\.nlm\.nih\.gov\/?$/i.test(value) || value.includes("/fixture/");
}

function asDisplayText(value) {
  if (value == null || value === "") return null;
  if (typeof value === "string" || typeof value === "number") return String(value);
  if (typeof value === "object") {
    const nested = value.text || value.excerpt || value.citation || value.display || value.label;
    return nested && nested !== value ? asDisplayText(nested) : null;
  }
  return null;
}

function resolveEvidenceUrl(item, finding) {
  if (!item || typeof item !== "object") return null;
  if (item.sourceId === "ags_beers_2023") {
    return item.originalSourceUrl
      || item.url
      || "https://agsjournals.onlinelibrary.wiley.com/doi/abs/10.1111/jgs.18372";
  }
  if (item.relationship === "supporting") {
    return item.navigationUrl
      || guidelineNavigationUrl({
        sourceId: item.sourceId,
        title: item.label,
        organization: item.organization,
      });
  }
  const isFdaLabel = item.label === "FDA label"
    || item.source_type === "fda_label"
    || item.sourceType === "dailymed_label";
  if (!isFdaLabel || !isPlaceholderDailyMedUrl(item.url)) {
    return item.url;
  }
  const criterionId = findingCriterionId(finding);
  if (criterionId === "crit_dose_override_zolpidem_geriatric_max") {
    return ZOLPIDEM_DAILYMED_URL;
  }
  const medication = medicationFromClinicalFinding(finding)
    || finding?.medication
    || (finding?.supportingGuidelines || finding?.supporting_guidelines || [])[0]?.medication;
  const medKey = String(medication || "").toLowerCase();
  if (medKey === "zolpidem") return ZOLPIDEM_DAILYMED_URL;
  if (typeof medication === "string" && medication.trim()) {
    return `https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=all&query=${encodeURIComponent(medication.trim())}`;
  }
  return item.url || null;
}

function pickUrl(...candidates) {
  for (const value of candidates) {
    if (typeof value === "string" && /^https?:\/\//i.test(value)) {
      return value;
    }
  }
  return null;
}

const BEERS_ZOLPIDEM_SUPPORTING = [
  {
    id: "crit_src_beers_zolpidem_elderly",
    sourceType: "guideline",
    relationship: "supporting",
    sourceId: "ags_beers_2023",
    organization: "American Geriatrics Society",
    title: "AGS Beers Criteria",
    guideline: "AGS Beers Criteria",
    guidelineDisplay: "AGS Beers Criteria",
    guidelineConcern:
      "Nonbenzodiazepine benzodiazepine-receptor agonist hypnotics may increase the risk of delirium, falls, fractures, emergency department visits, and hospitalizations in older adults.",
    howItSupports:
      "The FDA label establishes the recommended geriatric dose. The AGS Beers Criteria provides additional geriatric safety context supporting review of continued use and dose burden.",
    recommendationRelationship: "Supporting evidence only",
    recommendationNote:
      "This guideline did not independently generate the FDA dose-exceedance finding.",
    document: "AGS Beers Criteria",
    version: "2023",
    sectionLocator: "Deprescribe",
    snapshotId: "snap_2026_08_guideline_taps_combined_v1",
    knowledgeSnapshotId: "snap_2026_08_guideline_taps_combined_v1",
    criterionId: "crit_src_beers_zolpidem_elderly",
    excerpt:
      "Nonbenzodiazepine hypnotics increase falls, fractures, and delirium in older adults.",
  },
];

const KNOWN_SUPPORTING_BY_CRITERION = {
  crit_dose_override_zolpidem_geriatric_max: BEERS_ZOLPIDEM_SUPPORTING,
  crit_src_beers_zolpidem_elderly: BEERS_ZOLPIDEM_SUPPORTING,
  crit_deprescribing_beers_zolpidem_elderly: BEERS_ZOLPIDEM_SUPPORTING,
};

function findingCriterionId(finding) {
  return (
    finding?.structuredCriterionId
    || finding?.structured_criterion_id
    || finding?.id
    || null
  );
}

function knownSupportingGuidelinesForFinding(finding) {
  const criterionId = findingCriterionId(finding);
  if (!criterionId) return [];
  const known = KNOWN_SUPPORTING_BY_CRITERION[criterionId];
  return known ? known.map((guideline) => normalizeSupportingGuideline(guideline)) : [];
}

function enrichClinicalFindingForDisplay(finding, report = null) {
  const enriched = { ...finding };
  const explicit = enriched.supportingGuidelines || enriched.supporting_guidelines;
  if (Array.isArray(explicit) && explicit.length) {
    enriched.supportingGuidelines = explicit.map(normalizeSupportingGuideline);
    return enriched;
  }

  const fromKnown = knownSupportingGuidelinesForFinding(enriched);
  if (fromKnown.length) {
    enriched.supportingGuidelines = fromKnown;
    return enriched;
  }

  const catalog = report?.result?.findings_catalog || report?.summary?.findings_catalog || {};
  const catalogEntry = catalog[findingCriterionId(enriched) || ""];
  if (catalogEntry?.supporting_references?.length) {
    enriched.supportingGuidelines = catalogEntry.supporting_references.map((ref, index) => normalizeSupportingGuideline({
      id: ref.criterion_id || ref.id || `catalog-supporting-${index}`,
      sourceId: ref.source_id || ref.sourceId,
      guidelineDisplay: ref.source || ref.title || "Supporting guideline",
      guidelineConcern: ref.excerpt || ref.section || "",
      relationship: "supporting",
    }));
  }

  return enriched;
}

function humanizeSourceLabel(item) {
  if (!item || typeof item !== "object") {
    return typeof item === "string" && item.trim() ? item.trim() : "Source";
  }
  const explicit = (
    item.sourceTitle
    || item.source_title
    || item.organization
    || item.guidelineDisplay
    || item.guideline
    || item.source
  );
  if (explicit && !/^(fda_label|dailymed_label|guideline_rag|guideline)$/i.test(String(explicit))) {
    return String(explicit);
  }
  const type = String(item.sourceType || item.source_type || explicit || "").toLowerCase();
  if (type === "fda_label" || type === "dailymed_label" || type === "label") return "FDA label";
  if (type === "guideline" || type === "guideline_rag") return "Guideline";
  if (type === "medlineplus") return "MedlinePlus";
  return explicit || "Source";
}

function isPlaceholderSection(value) {
  const text = String(value || "").trim();
  return !text || text === "—";
}

function mapEvidenceItem(item, relationship = "primary") {
  if (item == null || typeof item !== "object") {
    const label = humanizeSourceLabel(item);
    return {
      label,
      url: null,
      navigationUrl: null,
      originalSourceUrl: null,
      sourceId: null,
      doi: null,
      publisher: null,
      publicationDate: null,
      localPdf: null,
      section: null,
      excerpt: null,
      relationship,
    };
  }
  const preservedUrl = pickUrl(
    item.url,
    item.reference_url,
    item.canonicalUrl,
    item.canonical_url,
    item.originalSourceUrl,
    item.original_source_url,
  );
  const provenance = normalizeEvidenceRecord(item);
  const source = resolveKnowledgeSource(provenance);
  const isSupporting = relationship === "supporting";
  const beersUrl = source.sourceId === "ags_beers_2023"
    ? (source.originalSourceUrl || preservedUrl)
    : null;
  const section = item.sectionTitle || item.section_title || item.section || item.sectionLocator || null;
  return {
    label: humanizeSourceLabel(item),
    url: beersUrl
      || (isSupporting
        ? (source.navigationUrl || preservedUrl)
        : (source.originalSourceUrl || preservedUrl)),
    navigationUrl: source.navigationUrl,
    originalSourceUrl: source.originalSourceUrl,
    sourceId: source.sourceId || null,
    doi: source.doi,
    publisher: source.publisher,
    publicationDate: source.publicationDate,
    localPdf: source.localPdf,
    section: isPlaceholderSection(section) ? null : asDisplayText(section),
    excerpt: asDisplayText(
      item.excerpt || item.citation || item.evidence_excerpt || item.guidelineConcern,
    ),
    relationship,
  };
}

function supportingGuidelineToEvidenceItem(guideline) {
  return mapEvidenceItem({
    ...guideline,
    sourceTitle: guideline.guidelineDisplay || guideline.guideline_display || guideline.guideline,
    excerpt: guideline.guidelineConcern || guideline.guideline_concern || guideline.excerpt,
  }, "supporting");
}

function buildPrimaryEvidenceItems(finding) {
  const rawEvidence = Array.isArray(finding?.evidence) ? finding.evidence : [];
  const primaryMeta = finding?.primaryEvidence || finding?.primary_evidence || [];

  if (primaryMeta.length) {
    return primaryMeta.map((item, index) => {
      const match = rawEvidence.find((candidate) => {
        const candidateLabel = candidate.sourceTitle || candidate.source_title || candidate.source;
        const primaryLabel = item.sourceTitle || item.source_title;
        return candidateLabel && primaryLabel && candidateLabel === primaryLabel;
      }) || rawEvidence[index];
      return mapEvidenceItem({
        ...match,
        ...item,
        sourceId: item.sourceId || item.source_id || match?.sourceId,
        sourceTitle: item.sourceTitle || item.source_title || match?.sourceTitle || match?.source,
        sectionTitle: item.sectionTitle || item.section_title || match?.sectionTitle || match?.section,
        excerpt: match?.excerpt || item.excerpt,
      });
    });
  }

  return rawEvidence
    .filter((item) => !isGuidelineEvidence(item))
    .map((item) => mapEvidenceItem(item));
}

function mergeEvidenceItem(existing, incoming) {
  if (!existing) return incoming;
  const section = !isPlaceholderSection(incoming.section)
    ? incoming.section
    : (!isPlaceholderSection(existing.section) ? existing.section : null);
  return {
    ...existing,
    ...incoming,
    label: incoming.label || existing.label,
    url: incoming.url || existing.url || null,
    section,
    excerpt: incoming.excerpt || existing.excerpt || null,
    relationship: incoming.relationship === "primary" || existing.relationship === "primary"
      ? "primary"
      : (incoming.relationship || existing.relationship || "primary"),
  };
}

function evidenceFromClinicalFinding(finding) {
  const rawEvidence = Array.isArray(finding?.evidence) ? finding.evidence : [];
  const supporting = supportingGuidelinesFromClinicalFinding(finding);
  const merged = new Map();

  function add(item) {
    if (!item || typeof item !== "object") return;
    const labelKey = String(item.label || "").toLowerCase();
    const existing = merged.get(labelKey);
    if (
      existing
      && existing.excerpt
      && item.excerpt
      && String(existing.excerpt) !== String(item.excerpt)
    ) {
      merged.set(`${labelKey}::${String(item.excerpt).slice(0, 40).toLowerCase()}`, item);
      return;
    }
    merged.set(labelKey, mergeEvidenceItem(existing, item));
  }

  for (const raw of rawEvidence) {
    const relationship = isGuidelineEvidence(raw) ? "supporting" : "primary";
    add(mapEvidenceItem(raw, relationship));
  }

  for (const guideline of supporting) {
    add(supportingGuidelineToEvidenceItem(guideline));
  }

  for (const item of buildPrimaryEvidenceItems(finding)) {
    add(item);
  }

  const ordered = [...merged.values()];
  if (ordered.length) {
    return ordered
      .sort((a, b) => {
        if (a.relationship === b.relationship) return 0;
        return a.relationship === "primary" ? -1 : 1;
      })
      .map((item) => ({
        ...item,
        url: resolveEvidenceUrl(item, finding),
      }));
  }

  return rawEvidence.map((item) => {
    const mapped = mapEvidenceItem(item);
    return { ...mapped, url: resolveEvidenceUrl(mapped, finding) };
  });
}

function supportingGuidelineFromEvidenceItem(item, index) {
  const source = resolveKnowledgeSource(item);
  const label = item.sourceTitle || item.source_title || item.organization || "Guideline";
  const excerpt = item.excerpt || item.citation || item.evidence_excerpt || "";
  return {
    id: item.id || `guideline-evidence-${index}`,
    sourceType: "guideline",
    relationship: "supporting",
    sourceId: source.sourceId,
    organization: source.organization || label,
    guideline: label,
    guidelineDisplay: label,
    title: source.title || label,
    guidelineConcern: excerpt,
    howItSupports: excerpt || "Provides supporting clinical context for this finding.",
    recommendationRelationship: "Supporting evidence only",
    recommendationNote: "This guideline supports clinical context but did not independently generate the primary finding.",
    document: label,
    sectionLocator: item.sectionTitle || item.section_title || item.section || null,
    originalSourceUrl: source.originalSourceUrl,
    navigationUrl: source.navigationUrl,
    doi: source.doi,
    publisher: source.publisher,
    publicationDate: source.publicationDate,
    localPdf: source.localPdf,
    excerpt,
  };
}

function supportingGuidelinesFromClinicalFinding(finding) {
  const explicit = finding?.supportingGuidelines || finding?.supporting_guidelines;
  if (Array.isArray(explicit) && explicit.length) {
    return explicit.map(normalizeSupportingGuideline);
  }

  const fromKnown = knownSupportingGuidelinesForFinding(finding);
  if (fromKnown.length) return fromKnown;

  const rawEvidence = Array.isArray(finding?.evidence) ? finding.evidence : [];
  const primaryMeta = finding?.primaryEvidence || finding?.primary_evidence || [];
  if (!primaryMeta.length) {
    return rawEvidence
      .filter(isGuidelineEvidence)
      .map((item, index) => supportingGuidelineFromEvidenceItem(item, index));
  }

  return rawEvidence
    .filter(isGuidelineEvidence)
    .map((item, index) => supportingGuidelineFromEvidenceItem(item, index));
}

function hasPreventableRiskFromCategory(category, severity) {
  const normalized = String(category || "").toLowerCase();
  if (["interaction", "allergy", "renal", "pregnancy", "safety", "contraindication"].some(
    (token) => normalized.includes(token)
  )) {
    return true;
  }
  return String(severity || "").toLowerCase() === "high";
}

function clinicalFindingToMissionControlFinding(finding, rank, report = null) {
  const enriched = enrichClinicalFindingForDisplay(finding, report);
  const recommendation = enriched?.recommendation || {};
  const recommendationText = (
    recommendation.clinicianPrompt
    || recommendation.sourceAction
    || recommendation.patientApplication
    || finding.summary
    || "Review with patient chart."
  );
  const category = String(enriched?.category || "").toLowerCase();
  const kind = category.includes("optimization") || category.includes("guideline")
    ? "optimization"
    : "clinical";

  return {
    id: enriched.id || `clinical-finding-${rank}`,
    rank: enriched.rank ?? rank,
    severity: enriched.severity || "low",
    title: enriched.title || "Clinical finding",
    subtitle: enriched.summary || oneLineSummary({ reason: enriched.reason }),
    reason: enriched.reason || enriched.summary || "—",
    recommendation: recommendationText,
    evidence: evidenceFromClinicalFinding(enriched),
    supportingGuidelines: supportingGuidelinesFromClinicalFinding(enriched),
    kind,
    hasPreventableRisk: hasPreventableRiskFromCategory(category, enriched.severity),
    medication: medicationFromClinicalFinding(enriched),
    priority: severityToPriority(enriched.severity),
    urgency: null,
    status: "open",
    analysisId: enriched.analysisId || null,
    clinicianPrompt: recommendation.clinicianPrompt || null,
    provenanceStatus: enriched.provenanceStatus || null,
    sourceAgreement: enriched.sourceAgreement || null,
    conflictNote: enriched.conflictNote || null,
    structuredCriterionId: findingCriterionId(enriched),
    sourceFinding: enriched,
  };
}

export function shouldPreferClinicalFindings(summary) {
  const clinical = summary?.clinical_findings;
  if (!Array.isArray(clinical)) return false;
  return clinical.length > 0;
}

export function hasReportFindingsData(report) {
  const summary = report?.summary;
  if (!summary) return false;
  if (Array.isArray(summary.clinical_findings)) return true;
  if (Array.isArray(summary.actions)) return true;
  return false;
}

function priorityToSeverity(priority) {
  const value = String(priority || "").toLowerCase();
  if (value === "critical" || value === "high") return "high";
  if (value === "medium") return "medium";
  return "low";
}

function isOptimizationAction(action) {
  const category = String(action?.category || "").toLowerCase();
  const source = String(action?.source || "").toLowerCase();
  return Boolean(
    action?.rule_id
    || category.includes("optimization")
    || category.includes("guideline")
    || source.includes("guideline")
  );
}

function hasPreventableRisk(action) {
  if (action?.risk_if_ignored) return true;
  const category = String(action?.category || "").toLowerCase();
  return ["interaction", "allergy", "renal", "pregnancy", "safety"].some(
    (token) => category.includes(token)
  );
}

function sortActions(actions) {
  return [...(actions || [])].sort(
    (a, b) => (PRIORITY_RANK[a.priority] ?? 9) - (PRIORITY_RANK[b.priority] ?? 9)
  );
}

function oneLineSummary(action) {
  const text = action?.plain_language || action?.reason || "";
  const trimmed = String(text).trim();
  if (!trimmed) return "";
  const firstSentence = trimmed.split(/(?<=[.!?])\s+/)[0];
  return firstSentence.length > 140 ? `${firstSentence.slice(0, 137).trim()}…` : firstSentence;
}

function actionToFinding(action, rank) {
  const evidence = evidenceLinksForAction(action).map((link) => ({
    label: link.label,
    url: link.url,
    section: link.section,
  }));

  const kind = isOptimizationAction(action) ? "optimization" : "clinical";
  return {
    id: action.id || `finding-${rank}`,
    rank,
    severity: priorityToSeverity(action.priority),
    title: action.action || action.title || "Review finding",
    subtitle: oneLineSummary(action),
    reason: action.reason || action.plain_language || "—",
    recommendation: action.plain_language || action.action || "Review with patient chart.",
    evidence,
    kind,
    hasPreventableRisk: hasPreventableRisk(action),
    medication: action.medication || null,
    priority: action.priority || "Medium",
    urgency: action.urgency || null,
    status: action.status || "open",
    sourceAction: action,
  };
}

function costOpportunityToFinding(opportunity, rank) {
  const title = opportunity.issue
    ? opportunity.issue
    : `Cost savings: ${opportunity.medication || "regimen"}`;
  return {
    id: `cost-${rank}-${opportunity.medication || "regimen"}`,
    rank,
    severity: "low",
    title,
    subtitle: opportunity.suggestion || opportunity.alternative || "Review lower-cost alternative.",
    reason: opportunity.rationale || opportunity.issue || "Cash-price optimization opportunity identified.",
    recommendation: opportunity.suggestion || opportunity.alternative || "Discuss lower-cost equivalent with patient.",
    evidence: opportunity.url
      ? [{ label: "Cost Plus Drugs", url: opportunity.url }]
      : [{ label: "Cost Plus Drugs pricing", url: null, chart: true }],
    kind: "cost",
    hasPreventableRisk: false,
    medication: opportunity.medication || null,
    priority: "Low",
    urgency: "Routine",
    status: "open",
    sourceAction: null,
  };
}

function isCashCostOpportunity(opportunity) {
  return opportunity && opportunity.clinical_value !== true;
}

function findingDedupKeys(finding) {
  const keys = new Set();
  if (finding?.id) keys.add(`id:${finding.id}`);
  if (finding?.structuredCriterionId) keys.add(`crit:${finding.structuredCriterionId}`);
  const source = finding?.sourceFinding || finding?.sourceAction;
  if (source?.id) keys.add(`id:${source.id}`);
  if (source?.rule_id) keys.add(`rule:${source.rule_id}`);
  if (source?.structuredCriterionId) keys.add(`crit:${source.structuredCriterionId}`);
  return keys;
}

function opportunityDedupKeys(opportunity) {
  const keys = new Set();
  if (opportunity?.id) keys.add(`id:${opportunity.id}`);
  if (opportunity?.rule_id) keys.add(`rule:${opportunity.rule_id}`);
  const criterionId = (
    opportunity?.structured_criterion_id
    || opportunity?.structuredCriterionId
    || opportunity?.criterion_id
  );
  if (criterionId) keys.add(`crit:${criterionId}`);
  return keys;
}

function sharesStableFindingKey(opportunity, findings) {
  const oppKeys = opportunityDedupKeys(opportunity);
  if (!oppKeys.size) return false;
  const clinicalKeys = new Set();
  for (const finding of findings) {
    if (finding.kind === "cost") continue;
    for (const key of findingDedupKeys(finding)) clinicalKeys.add(key);
  }
  for (const key of oppKeys) {
    if (clinicalKeys.has(key)) return true;
  }
  return false;
}

function duplicatesClinicalFinding(opportunity, findings) {
  if (sharesStableFindingKey(opportunity, findings)) return true;
  const issue = String(opportunity?.issue || "").toLowerCase().trim();
  if (!issue) return false;
  return findings.some((finding) => {
    if (finding.kind === "cost") return false;
    const hay = `${finding.title} ${finding.reason} ${finding.recommendation}`.toLowerCase();
    return hay.includes(issue) || (issue.includes("sglt2") && hay.includes("sglt2"));
  });
}

function clinicalValueOpportunityToFinding(opportunity, rank) {
  return {
    id: opportunity.rule_id
      ? `clinical-value-${opportunity.rule_id}`
      : `clinical-value-${rank}`,
    rank,
    severity: "medium",
    title: opportunity.issue || opportunity.medication || "Clinical optimization",
    subtitle: opportunity.alternative || opportunity.rationale || "Review clinical optimization.",
    reason: opportunity.rationale || opportunity.issue || "Clinical-value optimization identified.",
    recommendation: opportunity.alternative || opportunity.recommendation || "Review with patient chart.",
    evidence: [],
    kind: "optimization",
    hasPreventableRisk: false,
    medication: opportunity.medication || null,
    priority: "Medium",
    urgency: "Routine",
    status: "open",
    integrityWarning: "Clinical-value item surfaced from cost pipeline without a canonical clinical finding.",
    sourceAction: opportunity,
  };
}

const SEVERITY_RANK = { high: 0, medium: 1, low: 2, none: 3, unknown: 4 };

export function highestSeverityFromFindings(findings) {
  if (!findings?.length) return "none";
  let best = "low";
  for (const finding of findings) {
    if ((SEVERITY_RANK[finding.severity] ?? 9) < (SEVERITY_RANK[best] ?? 9)) {
      best = finding.severity;
    }
  }
  return best;
}

/**
 * Findings summary shared by Clinician Home rows and Clinical Mission Control.
 * Returns null counts when findings data is unavailable — never coerces to zero.
 */
export function buildFindingsSummaryFromReport(report) {
  if (!hasReportFindingsData(report)) {
    return {
      urgentFindingsCount: null,
      highestSeverity: "unknown",
      findingsAvailable: false,
    };
  }

  const findings = buildFindingsFromReport(report);
  if (!findings.length) {
    return {
      urgentFindingsCount: 0,
      highestSeverity: "none",
      findingsAvailable: true,
    };
  }

  return {
    urgentFindingsCount: findings.filter((finding) => finding.severity === "high").length,
    highestSeverity: highestSeverityFromFindings(findings),
    findingsAvailable: true,
  };
}

export function buildFindingsFromReport(report) {
  return buildFindingsResultFromReport(report).findings;
}

export function buildFindingsResultFromReport(report) {
  const summary = report?.summary || {};
  let findings = [];
  const integrityWarnings = [...(summary.cost?.integrity_warnings || [])];

  if (shouldPreferClinicalFindings(summary)) {
    findings = [...summary.clinical_findings]
      .sort((a, b) => (a.rank ?? 999) - (b.rank ?? 999))
      .map((finding, index) => {
        try {
          return clinicalFindingToMissionControlFinding(finding, index + 1, report);
        } catch {
          return {
            id: finding?.id || `clinical-finding-${index + 1}`,
            rank: finding?.rank ?? index + 1,
            severity: finding?.severity || "low",
            title: asDisplayText(finding?.title) || "Clinical finding",
            subtitle: asDisplayText(finding?.summary) || "",
            reason: asDisplayText(finding?.reason) || "—",
            recommendation: "Review with patient chart.",
            evidence: [],
            supportingGuidelines: [],
            kind: "clinical",
            hasPreventableRisk: false,
            medication: null,
            priority: "Low",
            urgency: null,
            status: "open",
            analysisId: null,
            clinicianPrompt: null,
            provenanceStatus: null,
            sourceAgreement: null,
            conflictNote: null,
            structuredCriterionId: finding?.id || null,
            sourceFinding: finding,
          };
        }
      });
  } else {
    const actions = sortActions(summary.actions || []);
    findings = actions.map((action, index) => actionToFinding(action, index + 1));
  }

  const coveredMeds = new Set(
    findings
      .map((finding) => String(finding.medication || "").toLowerCase())
      .filter(Boolean)
  );
  const costOps = summary.cost?.opportunities || [];
  let rank = findings.length;
  for (const opportunity of costOps) {
    if (!isCashCostOpportunity(opportunity)) {
      if (!sharesStableFindingKey(opportunity, findings) && !duplicatesClinicalFinding(opportunity, findings)) {
        rank += 1;
        findings.push(clinicalValueOpportunityToFinding(opportunity, rank));
        integrityWarnings.push({
          code: "clinical_value_orphan",
          message: "Clinical-value cost opportunity had no matching canonical clinical finding.",
          medication: opportunity.medication,
          issue: opportunity.issue,
          rule_id: opportunity.rule_id || null,
          structured_criterion_id: (
            opportunity.structured_criterion_id
            || opportunity.structuredCriterionId
            || opportunity.criterion_id
            || null
          ),
        });
      }
      continue;
    }
    if (duplicatesClinicalFinding(opportunity, findings)) continue;
    const med = String(opportunity?.medication || "").toLowerCase();
    if (med && coveredMeds.has(med)) continue;
    rank += 1;
    findings.push(costOpportunityToFinding(opportunity, rank));
  }

  return {
    findings: findings.map((finding, index) => ({ ...finding, rank: index + 1 })),
    integrityWarnings,
  };
}

export function estimatedAnnualSavings(report) {
  const cost = report?.summary?.cost || {};
  if (cost.estimated_monthly_savings != null) {
    return Math.round(Number(cost.estimated_monthly_savings) * 12);
  }
  const suggestions = cost.cheaper_alternatives?.suggestions || [];
  const monthly = suggestions.reduce(
    (sum, item) => sum + (Number(item.estimated_monthly_savings) || 0),
    0
  );
  if (monthly > 0) return Math.round(monthly * 12);
  return null;
}

export function buildMetricsFromFindings(findings, report) {
  const urgentFindings = findings.filter((finding) => finding.severity === "high").length;
  const optimizationOpportunities = findings.filter(
    (finding) => finding.kind === "optimization" || finding.kind === "cost"
  ).length;
  const preventableRisks = findings.filter((finding) => finding.hasPreventableRisk).length;
  return {
    urgentFindings,
    optimizationOpportunities,
    preventableRisks,
    estimatedAnnualSavings: estimatedAnnualSavings(report),
  };
}

function deriveClinicalStatus(report) {
  const arbitration = report?.summary?.arbitration || {};
  if ((arbitration.hard_stop_count || 0) > 0) {
    return { label: "Needs attention", tone: "danger" };
  }
  if ((arbitration.warning_count || 0) > 0) {
    return { label: "Review recommended", tone: "warn" };
  }
  if (report?.summary?.data_quality?.critical_labs_missing) {
    return { label: "Incomplete data", tone: "warn" };
  }
  return { label: "Stable", tone: "ok" };
}

function deriveNextReviewDate(report) {
  const dueDates = (report?.summary?.actions || [])
    .map((action) => action.due)
    .filter(Boolean)
    .map((value) => new Date(value))
    .filter((date) => !Number.isNaN(date.getTime()));
  if (dueDates.length) {
    dueDates.sort((a, b) => a - b);
    return dueDates[0].toISOString().slice(0, 10);
  }
  const fallback = new Date();
  fallback.setMonth(fallback.getMonth() + 3);
  return fallback.toISOString().slice(0, 10);
}

export function buildPatientFromReport(report, intakeProfile = null, options = {}) {
  const summary = report?.summary || {};
  const patient = summary.patient || {};
  const profile = intakeProfile || report?.intakeProfile || {};
  const status = deriveClinicalStatus(report);
  const reportName = String(patient.name || "").trim();
  const overrideName = String(options.displayName || options.patientDisplayName || "").trim();
  const resolvedName = (
    (reportName && reportName !== "Unknown patient" && reportName)
    || overrideName
    || "Unknown patient"
  );

  return {
    id: report?.caseId || patient.name || "patient",
    name: resolvedName,
    age: patient.age ?? profile.age ?? null,
    sex: patient.sex ?? profile.sex ?? null,
    diagnoses: profile.conditions?.length
      ? profile.conditions
      : (patient.conditions || []),
    status,
    nextReviewDate: deriveNextReviewDate(report),
  };
}

export function buildPatientInfoFromReport(report, intakeProfile = null) {
  const profile = intakeProfile || report?.intakeProfile || {};
  const missing = new Set(
    missingLabsFromReport(report).map((item) => item.lab)
  );
  const labs = documentedLabsFromReport(report).map((item) => ({
    name: item.label,
    value: item.value,
    flagged: missing.has(item.lab),
  }));

  for (const missingLab of missingLabsFromReport(report)) {
    if (labs.some((lab) => lab.name === (missingLab.label || missingLab.lab))) {
      continue;
    }
    labs.push({
      name: missingLab.label || missingLab.lab,
      value: "Missing",
      flagged: true,
    });
  }

  const reportMedications = Array.isArray(report?.summary?.medications)
    ? report.summary.medications
    : [];
  const profileMedications = Array.isArray(profile.medications)
    ? profile.medications
    : [];
  const medicationSource = reportMedications.length ? reportMedications : profileMedications;
  const medications = medicationSource.map((med) => {
    if (typeof med === "string") {
      return { name: med, detail: null };
    }
    return {
      name: med?.generic_name || med?.raw_name || med?.name || "Medication",
      detail: med?.selected_label?.title || med?.strength || med?.status || null,
    };
  });

  const allergies = (profile.allergies?.length
    ? profile.allergies
    : (report?.result?.patient?.allergies || [])
  ).map((item) => (typeof item === "string" ? item : item?.substance || item?.name || "Allergy"));

  return { labs, medications, allergies };
}

export function buildMissionControlModel(report, intakeProfile = null, options = {}) {
  const { findings, integrityWarnings } = buildFindingsResultFromReport(report);
  const patientInfo = buildPatientInfoFromReport(report, intakeProfile);
  const preventiveCare = buildUspstfPreventiveCareModel(
    preventiveCareReportFromAnalysis(report),
  );
  return {
    patient: buildPatientFromReport(report, intakeProfile, options),
    findings,
    integrityWarnings,
    metrics: buildMetricsFromFindings(findings, report),
    patientInfo: buildExtendedPatientInfo(patientInfo, report, intakeProfile),
    executive: buildExecutiveWorkspaceFromReport(report, findings),
    findingBands: groupFindingsByClinicalBand(findings),
    immediateActions: buildImmediateActions(report, findings),
    recommendations: buildRecommendationCards(report, findings),
    medicationReviews: buildMedicationReviewCards(report, findings),
    timeline: buildClinicalTimeline(report),
    preventiveCare,
  };
}

export function formatCurrency(amount) {
  if (amount == null || Number.isNaN(Number(amount))) return "—";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0,
  }).format(Number(amount));
}

export function formatReviewDate(isoDate) {
  if (!isoDate) return "—";
  try {
    return new Date(`${isoDate}T12:00:00`).toLocaleDateString(undefined, {
      month: "short",
      day: "numeric",
      year: "numeric",
    });
  } catch {
    return isoDate;
  }
}

export function scopedPromptForFinding(finding) {
  if (finding.clinicianPrompt) {
    return finding.clinicianPrompt;
  }
  return [
    `Finding #${finding.rank}: ${finding.title}`,
    `Reason: ${finding.reason}`,
    `Recommendation: ${finding.recommendation}`,
    "Explain the clinical rationale and cite supporting evidence from this review.",
  ].join("\n");
}

export function assistantContextFromReport(report, intakeProfile, patientInfo) {
  return {
    ...report.summary,
    intake_profile: intakeProfile || report.intakeProfile || null,
    chart_rail: patientInfo,
  };
}
