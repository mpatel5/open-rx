import { buildFindingsSummaryFromReport } from "./clinicalMissionControl.js";
import { buildAttentionRow } from "./clinicalCommandCenter.js";
import {
  PATIENT_STATUS_LABELS,
  REVIEW_STATUS,
  REVIEW_STATUS_LABELS,
  listPatients,
  listReviewsForPatient,
  repairRegistryPatientLinks,
} from "./clinicianRegistry.js";
import { clinicianCaseLabel } from "./clinicianCases.js";
import { buildDraftIntakeRecord } from "./clinicianDraftIntakes.js";
import { diagnosisSummary, formatPanelTimestamp } from "./clinicianPatientPanel.js";

export function buildPatientPanelRow(registry, patient) {
  const reviews = listReviewsForPatient(registry, patient.id);
  const latestCompleted = reviews.find((review) => review.status === "completed" && review.report);
  const latestOpen = reviews.find((review) => (
    review.status === "draft"
    || review.status === "running_analysis"
    || review.status === "needs_review"
  ));
  const caseEntry = latestCompleted
    ? {
      id: latestCompleted.id,
      patientId: patient.id,
      report: latestCompleted.report,
      intakeProfile: latestCompleted.intakeProfile,
      savedAt: latestCompleted.completedAt || latestCompleted.savedAt,
      name: patient.displayName,
    }
    : null;
  const summary = caseEntry?.report
    ? buildFindingsSummaryFromReport(caseEntry.report)
    : { findingsAvailable: false, urgentFindingsCount: null, highestSeverity: "unknown" };

  const latestReview = patient.latestReview || latestOpen || latestCompleted || reviews[0] || null;
  const row = {
    id: patient.id,
    patientId: patient.id,
    patient,
    reviews,
    latestReview,
    workflowBucket: patient.workflowBucket,
    caseEntry,
    summary,
    display: {
      name: patient.displayName,
      age: patient.demographics?.age ?? caseEntry?.report?.summary?.patient?.age ?? null,
      sex: patient.demographics?.sex ?? caseEntry?.report?.summary?.patient?.sex ?? null,
      diagnoses: caseEntry?.report
        ? diagnosisSummary(caseEntry.report, caseEntry.intakeProfile)
        : "No diagnoses listed",
      patientStatusLabel: PATIENT_STATUS_LABELS[patient.status] || patient.status,
      latestReviewStatusLabel: latestReview
        ? (REVIEW_STATUS_LABELS[latestReview.status] || latestReview.status)
        : "No reviews",
      lastReviewedAt: latestCompleted
        ? `Last reviewed: ${formatPanelTimestamp(latestCompleted.completedAt || latestCompleted.savedAt)}`
        : null,
      statusLabel: PATIENT_STATUS_LABELS[patient.status] || patient.status,
      environment: patient.environment,
      assignedClinician: patient.assignedClinician,
    },
  };

  if (caseEntry) {
    return {
      ...buildAttentionRow({
        id: latestCompleted?.id || patient.id,
        caseEntry,
        summary: {
          ...summary,
          lastReviewedAt: caseEntry.savedAt,
        },
        display: row.display,
        patientId: patient.id,
        recordType: "patient",
      }),
      workflowBucket: patient.workflowBucket,
      latestReview,
      patient,
      reviews,
    };
  }

  const openReview = latestOpen || (latestReview?.status === REVIEW_STATUS.DRAFT ? latestReview : null);
  return {
    ...row,
    workflowBucket: patient.workflowBucket,
    priorityTier: openReview ? "medium" : "low",
    priorityLabel: openReview ? "In progress" : (PATIENT_STATUS_LABELS[patient.status] || "Low"),
    priorityEmoji: openReview ? "🟡" : "🟢",
    priorityRank: openReview ? 2 : 3,
    attentionReason: openReview?.lifecycleNote || openReview?.intakeStep || "Review in progress",
  };
}

export function loadPatientPanelRows(registry, options = {}) {
  const repaired = repairRegistryPatientLinks(registry);
  return listPatients(repaired, options).map((patient) => buildPatientPanelRow(repaired, patient));
}

export function listDraftIntakesFromRegistry(registry) {
  return (registry.reviews || [])
    .filter((review) => review.status === REVIEW_STATUS.DRAFT)
    .map((review) => {
      const patient = registry.patients?.find((item) => item.id === review.patientId);
      return buildDraftIntakeRecord({
        id: review.id,
        label: patient?.displayName || clinicianCaseLabel(null, review.intakeProfile) || "Intake draft",
        intakeStep: review.intakeStep || "describe_patient",
        initialProfile: review.intakeProfile || null,
        workspace: review.workspace || null,
        updatedAt: review.savedAt,
      });
    })
    .sort((a, b) => String(b.updatedAt).localeCompare(String(a.updatedAt)));
}

export function formatReviewHistoryLine(review) {
  const date = formatPanelTimestamp(review.completedAt || review.savedAt);
  const status = REVIEW_STATUS_LABELS[review.status] || review.status;
  const version = review.version ? `Version ${review.version}` : "";
  return {
    id: review.id,
    date,
    status,
    version,
    note: review.lifecycleNote || status,
    readOnly: review.readOnly,
  };
}
