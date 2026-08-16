import { buildFindingsFromReport } from "./clinicalMissionControl.js";
import { guidelineNavigationUrl } from "./guidelineRegistry.js";

export function normalizeClinicalEvidenceLinks(items) {
  if (!Array.isArray(items)) return [];

  return items.map((item, index) => {
    if (typeof item === "string") {
      const label = item.trim();
      if (!label) return null;
      return {
        id: `evidence-${index}`,
        label,
        url: guidelineNavigationUrl({ title: label }),
      };
    }
    if (!item || typeof item !== "object") return null;

    const label = (
      item.label
      || item.sourceTitle
      || item.source_title
      || item.document_title
      || item.documentTitle
      || item.title
      || item.source
      || "View source"
    );
    const url = (
      item.url
      || item.reference_url
      || item.referenceUrl
      || item.navigationUrl
      || item.navigation_url
      || guidelineNavigationUrl({
        sourceId: item.sourceId || item.source_id,
        title: label,
        organization: item.organization,
      })
    );

    return {
      id: item.id || `${label}-${index}`,
      label: String(label),
      url: typeof url === "string" && /^https?:\/\//i.test(url) ? url : null,
      section: typeof item.section === "string" ? item.section
        : (typeof item.sectionTitle === "string" ? item.sectionTitle
          : (typeof item.section_title === "string" ? item.section_title : null)),
      relationship: item.relationship || null,
      excerpt: typeof item.excerpt === "string" ? item.excerpt
        : (typeof item.evidence_excerpt === "string" ? item.evidence_excerpt
          : (typeof item.citation === "string" ? item.citation : null)),
      chart: Boolean(item.chart),
    };
  }).filter(Boolean);
}

export const PRIORITY_TIERS = {
  immediate: { label: "Immediate", emoji: "🔴", rank: 0 },
  high: { label: "High", emoji: "🟠", rank: 1 },
  medium: { label: "Medium", emoji: "🟡", rank: 2 },
  low: { label: "Low", emoji: "🟢", rank: 3 },
};

function executiveSummary(report) {
  return report?.summary?.executive_summary || report?.result?.executive_summary || {};
}

export function priorityTierForSummary(summary, report) {
  const arbitration = report?.summary?.arbitration || {};
  if ((arbitration.hard_stop_count || 0) > 0) return "immediate";
  if (!summary?.findingsAvailable) return "low";
  if (summary.highestSeverity === "high" && (summary.urgentFindingsCount ?? 0) > 0) {
    return "immediate";
  }
  if (summary.highestSeverity === "high" || (summary.urgentFindingsCount ?? 0) > 0) {
    return "high";
  }
  if (summary.highestSeverity === "medium") return "medium";
  return "low";
}

export function primaryAttentionReason(report) {
  try {
    const findings = buildFindingsFromReport(report);
    if (!findings.length) return "No active priorities";
    return findings[0].subtitle || findings[0].title;
  } catch {
    return "Review available";
  }
}

export function buildAttentionRow(completedRow) {
  const report = completedRow.caseEntry?.report;
  const tier = priorityTierForSummary(completedRow.summary, report);
  const meta = PRIORITY_TIERS[tier] || PRIORITY_TIERS.low;
  return {
    ...completedRow,
    priorityTier: tier,
    priorityLabel: meta.label,
    priorityEmoji: meta.emoji,
    priorityRank: meta.rank,
    attentionReason: primaryAttentionReason(report),
  };
}

function reviewedToday(iso) {
  if (!iso) return false;
  const reviewed = new Date(iso);
  const now = new Date();
  return reviewed.toDateString() === now.toDateString();
}

export function buildPanelDashboardMetrics(completedRows = [], draftIntakes = []) {
  const attentionRows = completedRows.map(buildAttentionRow);
  const patientsToday = completedRows.filter((row) => reviewedToday(row.summary?.lastReviewedAt)).length;

  return {
    patientsToday: patientsToday || completedRows.length,
    immediateRisks: attentionRows.filter((row) => row.priorityTier === "immediate").length,
    medicationReviews: completedRows.length,
    awaitingFollowUp: draftIntakes.length + attentionRows.filter(
      (row) => row.priorityTier === "immediate" || row.priorityTier === "high"
    ).length,
    criticalAlerts: completedRows.reduce(
      (sum, row) => sum + (row.caseEntry?.report?.summary?.arbitration?.hard_stop_count || 0),
      0
    ),
  };
}

export function sortAttentionRows(rows) {
  return [...rows]
    .map(buildAttentionRow)
    .sort((a, b) => {
      const rankDelta = a.priorityRank - b.priorityRank;
      if (rankDelta !== 0) return rankDelta;
      const urgentA = a.summary.urgentFindingsCount ?? -1;
      const urgentB = b.summary.urgentFindingsCount ?? -1;
      return urgentB - urgentA;
    });
}

export function buildExecutiveWorkspaceFromReport(report, findings = null) {
  const exec = executiveSummary(report);
  let resolvedFindings = findings;
  if (!resolvedFindings) {
    try {
      resolvedFindings = buildFindingsFromReport(report);
    } catch {
      resolvedFindings = [];
    }
  }
  const recommendations = report?.summary?.clinical_recommendations || [];
  const pillBurden = exec.pill_burden;
  const history = report?.summary?.clinical_history || report?.result?.clinical_history || {};
  const narrativeParts = [];

  if (exec.clinical_narrative) {
    narrativeParts.push(exec.clinical_narrative);
  }

  if (history.ckd_stage_prior && history.ckd_stage_current) {
    const line = `CKD has progressed from Stage ${history.ckd_stage_prior} to ${history.ckd_stage_current} over the past year.`;
    if (!narrativeParts.some((part) => part.includes("CKD has progressed"))) {
      narrativeParts.push(line);
    }
  }

  const potassiumTrend = history.potassium_trend || [];
  if (potassiumTrend.length >= 2) {
    const latest = potassiumTrend[potassiumTrend.length - 1];
    const line = `Potassium has gradually increased to ${latest.value} mmol/L while on RAAS-blocking therapy.`;
    if (!narrativeParts.some((part) => part.includes("Potassium has gradually increased"))) {
      narrativeParts.push(line);
    }
  }

  const clinicalStory = [...new Set(narrativeParts.filter(Boolean))].join("\n\n") || null;

  const overallRisk = (
    (typeof exec.overall_risk === "string" && exec.overall_risk)
    || exec.overall_risk?.display
    || (typeof report?.summary?.risk?.display === "string" && report.summary.risk.display)
    || "Unknown"
  );

  return {
    clinicalStory,
    overallRisk,
    overallRiskLabel: (
      (typeof exec.overall_risk_label === "string" && exec.overall_risk_label)
      || (typeof report?.summary?.risk?.display === "string" && report.summary.risk.display)
      || null
    ),
    findingCount: resolvedFindings.length,
    recommendationCount: recommendations.length,
    immediateReviewCount: resolvedFindings.filter((finding) => finding.severity === "high").length,
    pillBurden: typeof pillBurden === "string" ? pillBurden : pillBurden?.display || null,
    keyFindings: exec.key_findings || [],
  };
}

export function groupFindingsByClinicalBand(findings) {
  const bands = {
    immediate: [],
    review: [],
    monitor: [],
    continue: [],
  };

  for (const finding of findings || []) {
    if (finding.severity === "high" || finding.hasPreventableRisk) {
      bands.immediate.push(finding);
    } else if (
      finding.severity === "medium"
      || finding.kind === "optimization"
      || finding.kind === "cost"
    ) {
      bands.review.push(finding);
    } else if (finding.kind === "clinical") {
      bands.monitor.push(finding);
    } else {
      bands.continue.push(finding);
    }
  }

  return bands;
}

export function buildImmediateActions(report, findings = []) {
  const exec = executiveSummary(report);
  const fromPriorities = (exec.top_priorities || [])
    .map((item) => {
      if (typeof item === "string") return item;
      return item.action || item.title || item.label || item.text;
    })
    .filter(Boolean);

  if (fromPriorities.length) return fromPriorities.slice(0, 8);

  return findings
    .filter((finding) => finding.severity === "high")
    .map((finding) => finding.recommendation || finding.title)
    .slice(0, 8);
}

export function buildClinicalTimeline(report) {
  const timeline = report?.summary?.timeline || report?.result?.patient_report?.change_timeline || {};
  const sections = [];

  if (timeline.today?.length) {
    sections.push({ label: "Today", items: timeline.today });
  }
  if (timeline.yesterday?.length) {
    sections.push({ label: "Yesterday", items: timeline.yesterday });
  }
  if (timeline.next_week?.length) {
    sections.push({ label: "This week", items: timeline.next_week });
  }
  if (timeline.last_week?.length) {
    sections.push({ label: "Last week", items: timeline.last_week });
  }
  if (timeline.later?.length) {
    sections.push({ label: "Later", items: timeline.later });
  }

  return sections;
}

export function buildRecommendationCards(report, findings = []) {
  const governed = (report?.summary?.clinical_recommendations || []).map((rec) => ({
    id: rec.id || rec.recommendation_id || rec.title,
    title: rec.title || rec.summary || rec.providerSummary || rec.action || "Recommendation",
    expectedBenefit: (
      rec.expected_benefit
      || rec.expectedBenefit
      || rec.estimatedBenefit
      || rec.governance?.estimatedBenefit
      || rec.benefit
      || rec.rationale
      || null
    ),
    evidence: normalizeClinicalEvidenceLinks(rec.evidence || rec.sources || []),
    supportingFindings: rec.supporting_findings || rec.supportingFindings || [],
  }));

  if (governed.length) return governed;

  return findings
    .filter((finding) => finding.kind === "optimization")
    .map((finding) => ({
      id: finding.id,
      title: finding.title,
      expectedBenefit: finding.subtitle || finding.reason,
      evidence: normalizeClinicalEvidenceLinks(finding.evidence || []),
      supportingFindings: [finding.reason].filter(Boolean),
    }));
}

export function buildMedicationReviewCards(report, findings = []) {
  const meds = report?.summary?.medications || [];

  return meds.map((med) => {
    const name = med.generic_name || med.raw_name || "Medication";
    const token = name.toLowerCase();
    const related = findings.filter((finding) => {
      const medication = String(finding.medication || "").toLowerCase();
      const blob = `${finding.title} ${finding.reason}`.toLowerCase();
      return medication === token || blob.includes(token);
    });

    return {
      name,
      disposition: med.disposition_display || med.disposition || "Review",
      status: med.status || null,
      concerns: related
        .filter((finding) => finding.hasPreventableRisk || finding.severity === "high")
        .map((finding) => finding.title),
      benefits: related
        .filter((finding) => /continue|benefit|control/i.test(finding.recommendation || ""))
        .map((finding) => finding.title),
      interactionCount: related.filter((finding) => /interact|bleed|contraindic/i.test(
        `${finding.title} ${finding.reason}`
      )).length,
      monitoring: related.map((finding) => finding.recommendation).filter(Boolean).slice(0, 2),
      evidence: normalizeClinicalEvidenceLinks(
        related.flatMap((finding) => finding.evidence || []).slice(0, 4)
      ),
    };
  });
}

export function buildExtendedPatientInfo(patientInfo, report, intakeProfile = null) {
  const profile = intakeProfile || report?.intakeProfile || {};
  const patient = report?.summary?.patient || {};
  const labs = patientInfo?.labs || [];
  const egfr = patient.labs?.egfr;
  const potassium = patient.labs?.potassium;

  const renalStatus = egfr == null
    ? "Not documented"
    : egfr < 30
      ? `Severe (eGFR ${egfr})`
      : egfr < 60
        ? `Reduced (eGFR ${egfr})`
        : `Preserved (eGFR ${egfr})`;

  const hepaticKeywords = ["cirrhosis", "hepatic", "liver"];
  const conditions = profile.conditions?.length
    ? profile.conditions
    : (patient.conditions || []);
  const hepaticStatus = conditions.some((item) => hepaticKeywords.some(
    (keyword) => String(item).toLowerCase().includes(keyword)
  ))
    ? "Monitor closely"
    : potassium != null && potassium >= 5.0
      ? "Electrolyte caution"
      : "No hepatic flags";

  return {
    ...patientInfo,
    conditions,
    renalStatus,
    hepaticStatus,
    vitals: profile.vitals || null,
    pregnancyStatus: profile.pregnant ? "Pregnant" : profile.pregnancy_status || "Not documented",
    insurance: profile.insurance || profile.coverage || null,
    pharmacy: profile.preferred_pharmacy || profile.pharmacy || null,
    flaggedLabs: labs.filter((lab) => lab.flagged),
  };
}
