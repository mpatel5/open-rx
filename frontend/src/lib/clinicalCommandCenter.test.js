import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  buildAttentionRow,
  buildClinicalTimeline,
  buildExecutiveWorkspaceFromReport,
  buildPanelDashboardMetrics,
  groupFindingsByClinicalBand,
  priorityTierForSummary,
  sortAttentionRows,
} from "./clinicalCommandCenter.js";
import { buildCompletedReviewRow } from "./clinicianPatientPanel.js";

const highCase = {
  id: "case-high",
  savedAt: new Date().toISOString(),
  report: {
    summary: {
      patient: { name: "Mary Jones", age: 72, sex: "female" },
      arbitration: { hard_stop_count: 0 },
      actions: [
        { id: "1", priority: "Critical", action: "Add SGLT2 inhibitor", reason: "Missing SGLT2 therapy" },
      ],
      executive_summary: {
        clinical_narrative: "CKD has progressed. Patient meets ADA/KDIGO criteria for SGLT2 inhibitor.",
        overall_risk: "HIGH",
        top_priorities: [{ action: "Add SGLT2 inhibitor" }],
      },
      timeline: {
        today: ["Medication review completed"],
        next_week: ["Repeat potassium"],
      },
    },
  },
};

const lowCase = {
  id: "case-low",
  savedAt: "2026-01-01T10:00:00.000Z",
  report: {
    summary: {
      patient: { name: "Susan White", age: 60, sex: "female" },
      actions: [{ id: "2", priority: "Low", action: "Cost optimization", reason: "Generic available" }],
      cost: {
        opportunities: [{ issue: "Brand priced higher than generic", estimated_monthly_savings: 10 }],
      },
    },
  },
};

describe("clinicalCommandCenter", () => {
  it("sorts attention rows by urgency rather than alphabetically", () => {
    const rows = sortAttentionRows([
      buildCompletedReviewRow(lowCase),
      buildCompletedReviewRow(highCase),
    ]);
    assert.equal(rows[0].id, "case-high");
    assert.equal(rows[0].priorityTier, "immediate");
  });

  it("builds panel dashboard metrics from completed reviews and drafts", () => {
    const metrics = buildPanelDashboardMetrics(
      [buildCompletedReviewRow(highCase), buildCompletedReviewRow(lowCase)],
      [{ id: "draft-1" }]
    );
    assert.equal(metrics.medicationReviews, 2);
    assert.ok(metrics.awaitingFollowUp >= 1);
  });

  it("maps executive summary and clinical story from report", () => {
    const executive = buildExecutiveWorkspaceFromReport(highCase.report);
    assert.match(executive.clinicalStory, /SGLT2 inhibitor/);
    assert.equal(executive.overallRisk, "HIGH");
  });

  it("groups findings into clinical workflow bands", () => {
    const bands = groupFindingsByClinicalBand([
      { id: "1", severity: "high", hasPreventableRisk: true, kind: "clinical", title: "Hyperkalemia" },
      { id: "2", severity: "medium", kind: "optimization", title: "Add SGLT2 inhibitor" },
      { id: "3", severity: "low", kind: "cost", title: "Generic savings" },
    ]);
    assert.equal(bands.immediate.length, 1);
    assert.equal(bands.review.length, 2);
  });

  it("builds clinical timeline buckets from summary", () => {
    const timeline = buildClinicalTimeline(highCase.report);
    assert.equal(timeline[0].label, "Today");
    assert.match(timeline[0].items[0], /Medication review completed/);
  });

  it("classifies hard stops as immediate priority", () => {
    const summary = buildAttentionRow(buildCompletedReviewRow({
      ...highCase,
      report: {
        summary: {
          patient: { name: "John Smith" },
          arbitration: { hard_stop_count: 1 },
          actions: [{ priority: "Low", action: "Stable", reason: "Stable" }],
        },
      },
    }));
    assert.equal(
      priorityTierForSummary(summary.summary, summary.caseEntry.report),
      "immediate"
    );
  });
});
