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
import { documentedLabsFromReport, missingLabsFromReport } from "./missingLabs.js";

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

function evidenceFromClinicalFinding(finding) {
  return (finding?.evidence || []).map((item) => ({
    label: item.sourceTitle || item.organization || item.sourceType || "Source",
    url: item.canonicalUrl || null,
    section: item.sectionTitle || null,
  }));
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

function clinicalFindingToMissionControlFinding(finding, rank) {
  const recommendation = finding?.recommendation || {};
  const recommendationText = (
    recommendation.clinicianPrompt
    || recommendation.sourceAction
    || recommendation.patientApplication
    || finding.summary
    || "Review with patient chart."
  );
  const category = String(finding?.category || "").toLowerCase();
  const kind = category.includes("optimization") || category.includes("guideline")
    ? "optimization"
    : "clinical";

  return {
    id: finding.id || `clinical-finding-${rank}`,
    rank: finding.rank ?? rank,
    severity: finding.severity || "low",
    title: finding.title || "Clinical finding",
    subtitle: finding.summary || oneLineSummary({ reason: finding.reason }),
    reason: finding.reason || finding.summary || "—",
    recommendation: recommendationText,
    evidence: evidenceFromClinicalFinding(finding),
    kind,
    hasPreventableRisk: hasPreventableRiskFromCategory(category, finding.severity),
    medication: medicationFromClinicalFinding(finding),
    priority: severityToPriority(finding.severity),
    urgency: null,
    status: "open",
    analysisId: finding.analysisId || null,
    clinicianPrompt: recommendation.clinicianPrompt || null,
    provenanceStatus: finding.provenanceStatus || null,
    sourceAgreement: finding.sourceAgreement || null,
    conflictNote: finding.conflictNote || null,
    structuredCriterionId: finding.structuredCriterionId || null,
    sourceFinding: finding,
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
      .map((finding, index) => clinicalFindingToMissionControlFinding(finding, index + 1));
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

export function buildPatientFromReport(report, intakeProfile = null) {
  const summary = report?.summary || {};
  const patient = summary.patient || {};
  const profile = intakeProfile || report?.intakeProfile || {};
  const status = deriveClinicalStatus(report);

  return {
    id: report?.caseId || patient.name || "patient",
    name: patient.name || "Unknown patient",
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

  const medications = (report?.summary?.medications || []).map((med) => ({
    name: med.generic_name || med.raw_name || med.name || "Medication",
    detail: med.selected_label?.title || med.status || null,
  }));

  const allergies = (profile.allergies?.length
    ? profile.allergies
    : (report?.result?.patient?.allergies || [])
  ).map((item) => (typeof item === "string" ? item : item?.substance || item?.name || "Allergy"));

  return { labs, medications, allergies };
}

export function buildMissionControlModel(report, intakeProfile = null) {
  const { findings, integrityWarnings } = buildFindingsResultFromReport(report);
  const patientInfo = buildPatientInfoFromReport(report, intakeProfile);
  return {
    patient: buildPatientFromReport(report, intakeProfile),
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
