import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { buildFindingsSummaryFromReport } from "./clinicalMissionControl.js";
import { CLINICIAN_NAV_ITEMS } from "./clinicianNav.js";
import {
  buildCompletedReviewRow,
  buildPatientReviewSummary,
  clinicianReportRowsFromCases,
  compareCompletedReviewRows,
  isCompletedReviewRecord,
  loadCompletedReviewRows,
  sortCompletedReviewRows,
  urgencyBadgeText,
} from "./clinicianPatientPanel.js";
import {
  buildDraftIntakeRecord,
  deriveDraftIntakeStep,
  upsertDraftIntake,
} from "./clinicianDraftIntakes.js";
import { CLINICIAN_POST_ANALYSIS_SCREEN } from "./clinicianReview.js";

const highUrgencyCase = {
  id: "case-high",
  savedAt: "2026-07-20T10:00:00.000Z",
  name: "Mary Johnson",
  report: {
    summary: {
      patient: { name: "Mary Johnson", age: 78, sex: "female", conditions: ["AF"] },
      actions: [
        { id: "1", priority: "Critical", action: "Stop ibuprofen", reason: "Bleeding risk" },
      ],
      medications: [{ generic_name: "Warfarin" }],
    },
  },
};

const lowUrgencyCase = {
  id: "case-low",
  savedAt: "2026-07-22T10:00:00.000Z",
  name: "John Smith",
  report: {
    summary: {
      patient: { name: "John Smith", age: 65, sex: "male" },
      actions: [
        { id: "2", priority: "Low", action: "Routine review", reason: "Stable" },
      ],
      medications: [{ generic_name: "Metformin" }],
    },
  },
};

const missingFindingsCase = {
  id: "case-unknown",
  savedAt: "2026-07-21T10:00:00.000Z",
  name: "Unknown findings",
  report: {
    summary: {
      patient: { name: "Pat Lee" },
    },
  },
};

const draftRecord = buildDraftIntakeRecord({
  id: "draft-1",
  label: "78F warfarin draft",
  intakeStep: "medications",
  intakeStepLabel: "Confirm medications",
  updatedAt: "2026-07-23T09:00:00.000Z",
  initialProfile: { medications: ["warfarin"] },
});

describe("clinicianPatientPanel", () => {
  it("backs Your patients with completed-review records only", () => {
    const rows = loadCompletedReviewRows([
      highUrgencyCase,
      missingFindingsCase,
      { id: "not-review", report: null },
    ]);
    assert.equal(rows.length, 1);
    assert.equal(rows[0].recordType, "completed_review");
    assert.equal(isCompletedReviewRecord(highUrgencyCase), true);
    assert.equal(isCompletedReviewRecord(missingFindingsCase), false);
  });

  it("sorts by visible urgency fields rather than recency alone", () => {
    const sorted = sortCompletedReviewRows([
      buildCompletedReviewRow(lowUrgencyCase),
      buildCompletedReviewRow(highUrgencyCase),
    ]);
    assert.equal(sorted[0].id, "case-high");
    assert.ok(compareCompletedReviewRows(sorted[0], sorted[1]) < 0);
  });

  it("matches urgent findings counts with Mission Control summaries", () => {
    const panelSummary = buildPatientReviewSummary(highUrgencyCase);
    const missionSummary = buildFindingsSummaryFromReport(highUrgencyCase.report);
    assert.equal(panelSummary.urgentFindingsCount, missionSummary.urgentFindingsCount);
    assert.equal(panelSummary.highestSeverity, missionSummary.highestSeverity);
  });

  it("renders unavailable findings as unknown, not zero", () => {
    const summary = buildFindingsSummaryFromReport(missingFindingsCase.report);
    assert.equal(summary.urgentFindingsCount, null);
    assert.equal(summary.highestSeverity, "unknown");
    assert.match(urgencyBadgeText({ ...summary, findingsAvailable: false }), /unavailable/i);
  });

  it("keeps completed reviews and draft intakes in separate feeds", () => {
    const completed = loadCompletedReviewRows([highUrgencyCase]);
    const drafts = upsertDraftIntake([], draftRecord);
    assert.equal(completed[0].recordType, "completed_review");
    assert.equal(drafts[0].intakeStep, "medications");
    assert.notEqual(completed[0].recordType, drafts[0].intakeStep);
  });

  it("routes completed reviews to Mission Control and drafts to intake resume metadata", () => {
    assert.equal(CLINICIAN_POST_ANALYSIS_SCREEN, "clinical-mission-control");
    const step = deriveDraftIntakeStep({
      showIntake: true,
      initialProfile: { medications: ["warfarin"], age: 78, sex: "female", allergies_reviewed: true },
    });
    assert.equal(step.intakeStep, "labs");
    assert.ok(step.intakeStepLabel);
  });
});

describe("clinician navigation", () => {
  it("routes clinician workflow screens and keeps knowledge out of the nav", () => {
    const ids = CLINICIAN_NAV_ITEMS.map((item) => item.id);
    assert.deepEqual(ids, [
      "dashboard",
      "patients",
      "inbox",
      "reports",
      "analytics",
      "settings",
    ]);
    assert.ok(!ids.includes("guidelines"));
    assert.equal(CLINICIAN_NAV_ITEMS.find((item) => item.id === "inbox")?.screen, "clinician-inbox");
  });
});

describe("clinician report rows", () => {
  it("includes the in-memory Mission Control report when saved cases are empty", () => {
    const rows = clinicianReportRowsFromCases([], {
      report: highUrgencyCase.report,
      caseEntry: highUrgencyCase,
    });
    assert.ok(rows.length >= 1);
    assert.equal(rows[0].caseEntry.id, "case-high");
    assert.equal(rows[0].display.name, "Mary Johnson");
  });
});
