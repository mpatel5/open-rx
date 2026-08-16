import { buildFindingsSummaryFromReport, hasReportFindingsData } from "./clinicalMissionControl.js";
import { clinicianCaseLabel } from "./clinicianCases.js";
import { sortAttentionRows } from "./clinicalCommandCenter.js";

const SEVERITY_RANK = { high: 0, medium: 1, low: 2, none: 3, unknown: 4 };

/**
 * @typedef {object} PatientReviewSummary
 * @property {string} patientId
 * @property {string} reviewId
 * @property {number|null} urgentFindingsCount
 * @property {"high"|"medium"|"low"|"none"|"unknown"} highestSeverity
 * @property {string|null} lastReviewedAt
 * @property {string|null} dueSortAt
 */

export function isCompletedReviewRecord(entry) {
  const report = entry?.report;
  return hasReportFindingsData(report);
}

export function diagnosisSummary(report, intakeProfile = null) {
  const profile = intakeProfile || report?.intakeProfile || null;
  const conditions = profile?.conditions?.length
    ? profile.conditions
    : (report?.summary?.patient?.conditions || []);
  if (!conditions.length) return "No diagnoses listed";
  if (conditions.length <= 2) return conditions.join(", ");
  return `${conditions.slice(0, 2).join(", ")} +${conditions.length - 2}`;
}

export function reviewStatusLabel(summary) {
  if (!summary?.findingsAvailable) return "Findings unavailable";
  if (summary.highestSeverity === "high" && (summary.urgentFindingsCount ?? 0) > 0) {
    return "Needs attention";
  }
  if (summary.highestSeverity === "none") return "No active priorities";
  if ((summary.urgentFindingsCount ?? 0) === 0) return "Review complete";
  return "No urgent findings";
}

export function buildPatientReviewSummary(caseEntry) {
  const report = caseEntry?.report;
  const patient = report?.summary?.patient || {};
  const findings = buildFindingsSummaryFromReport(report);

  const actions = report?.summary?.actions || [];
  let dueSortAt = null;
  for (const action of actions) {
    if (!action?.due) continue;
    if (!dueSortAt || action.due < dueSortAt) dueSortAt = action.due;
  }

  return {
    patientId: patient.name || caseEntry?.id || "patient",
    reviewId: caseEntry?.id || report?.caseId || "review",
    urgentFindingsCount: findings.urgentFindingsCount,
    highestSeverity: findings.highestSeverity,
    lastReviewedAt: caseEntry?.savedAt || report?.reviewedAt || null,
    dueSortAt,
    findingsAvailable: findings.findingsAvailable,
  };
}

export function buildCompletedReviewRow(caseEntry) {
  const report = caseEntry?.report;
  const profile = caseEntry?.intakeProfile || report?.intakeProfile || null;
  const patient = report?.summary?.patient || {};
  const summary = buildPatientReviewSummary(caseEntry);

  return {
    recordType: "completed_review",
    id: caseEntry.id,
    caseEntry,
    summary,
    display: {
      name: patient.name && patient.name !== "Unknown patient"
        ? patient.name
        : caseEntry.name || clinicianCaseLabel(report, profile),
      age: patient.age ?? profile?.age ?? null,
      sex: patient.sex ?? profile?.sex ?? null,
      diagnoses: diagnosisSummary(report, profile),
      statusLabel: reviewStatusLabel(summary),
    },
  };
}

export function loadCompletedReviewRows(clinicianCases = []) {
  return clinicianCases
    .filter(isCompletedReviewRecord)
    .map(buildCompletedReviewRow);
}

/**
 * Reports / Analytics source of truth: saved completed reviews, plus the
 * in-memory Mission Control report when persist has not caught up yet.
 */
export function clinicianReportRowsFromCases(clinicianCases = [], current = null) {
  const cases = Array.isArray(clinicianCases) ? [...clinicianCases] : [];
  const currentReport = current?.report;
  const currentEntry = current?.caseEntry?.report
    ? current.caseEntry
    : (hasReportFindingsData(currentReport)
      ? {
        id: currentReport.caseId || current?.caseId || "current-review",
        name: current?.displayName
          || currentReport.summary?.patient?.name
          || "Current review",
        report: current.intakeProfile
          ? { ...currentReport, intakeProfile: current.intakeProfile }
          : currentReport,
        intakeProfile: current.intakeProfile || currentReport.intakeProfile || null,
        savedAt: currentReport.reviewedAt || new Date().toISOString(),
      }
      : null);

  if (currentEntry?.id && !cases.some((entry) => entry?.id === currentEntry.id)) {
    cases.unshift(currentEntry);
  }

  try {
    return sortAttentionRows(loadCompletedReviewRows(cases));
  } catch {
    return loadCompletedReviewRows(cases);
  }
}

export function compareCompletedReviewRows(a, b) {
  const severityDelta = (SEVERITY_RANK[a.summary.highestSeverity] ?? 9)
    - (SEVERITY_RANK[b.summary.highestSeverity] ?? 9);
  if (severityDelta !== 0) return severityDelta;

  const urgentA = a.summary.urgentFindingsCount;
  const urgentB = b.summary.urgentFindingsCount;
  if (urgentA == null && urgentB != null) return 1;
  if (urgentA != null && urgentB == null) return -1;
  if (urgentA != null && urgentB != null && urgentA !== urgentB) {
    return urgentB - urgentA;
  }

  const dueA = a.summary.dueSortAt || a.summary.lastReviewedAt || "";
  const dueB = b.summary.dueSortAt || b.summary.lastReviewedAt || "";
  if (dueA && dueB && dueA !== dueB) return dueA.localeCompare(dueB);
  if (dueA && !dueB) return -1;
  if (!dueA && dueB) return 1;

  const reviewedA = a.summary.lastReviewedAt || "";
  const reviewedB = b.summary.lastReviewedAt || "";
  if (reviewedA && reviewedB && reviewedA !== reviewedB) {
    return reviewedA.localeCompare(reviewedB);
  }
  return a.display.name.localeCompare(b.display.name);
}

export function sortCompletedReviewRows(rows) {
  return [...rows].sort(compareCompletedReviewRows);
}

export function urgencyBadgeText(summary) {
  if (!summary?.findingsAvailable || summary.urgentFindingsCount == null) {
    return "Urgent findings unavailable";
  }
  if (summary.urgentFindingsCount === 0) {
    return `No urgent findings · ${severityLabel(summary.highestSeverity)} severity`;
  }
  const countLabel = summary.urgentFindingsCount === 1
    ? "1 urgent finding"
    : `${summary.urgentFindingsCount} urgent findings`;
  return `${countLabel} · ${severityLabel(summary.highestSeverity)} severity`;
}

export function severityLabel(severity) {
  if (severity === "high") return "High";
  if (severity === "medium") return "Medium";
  if (severity === "low") return "Low";
  if (severity === "none") return "None";
  return "Unknown";
}

export function formatPanelTimestamp(iso) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

/**
 * API gap note: there is no backend aggregated review-summary endpoint.
 * Clinician Home derives row summaries from stored completed-review reports
 * using the same buildFindingsSummaryFromReport helper as Mission Control.
 */
