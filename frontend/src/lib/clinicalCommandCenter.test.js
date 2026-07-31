import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  buildAttentionRow,
  buildClinicalTimeline,
  buildExecutiveWorkspaceFromReport,
  buildPanelDashboardMetrics,
  buildRecommendationCards,
  groupFindingsByClinicalBand,
  normalizeClinicalEvidenceLinks,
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

  it("normalizes recommendation evidence into clickable links", () => {
    const links = normalizeClinicalEvidenceLinks([
      "ACC/AHA 2023 Atrial Fibrillation",
      {
        source: "ADA Standards of Care",
        reference_url: "https://diabetesjournals.org/care/issue/49/Supplement_1",
      },
      {
        label: "FDA DailyMed",
        url: "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=all&query=warfarin",
        section: "Warnings",
      },
    ]);
    assert.equal(links.length, 3);
    assert.match(links[0].url, /^https:\/\//);
    assert.equal(links[0].label, "ACC/AHA 2023 Atrial Fibrillation");
    assert.equal(
      links[1].url,
      "https://diabetesjournals.org/care/issue/49/Supplement_1"
    );
    assert.match(links[2].url, /dailymed/);
  });

  it("builds recommendation cards with normalized evidence links", () => {
    const cards = buildRecommendationCards({
      summary: {
        clinical_recommendations: [{
          id: "rec-1",
          summary: "Triple antithrombotic bleeding risk",
          estimatedBenefit: "Reduce bleeding risk",
          evidence: [{ source: "ACC/AHA 2023 Atrial Fibrillation" }],
          supportingFindings: ["Triple therapy"],
        }],
      },
    });
    assert.equal(cards.length, 1);
    assert.ok(cards[0].evidence[0].url);
    assert.equal(cards[0].evidence[0].label, "ACC/AHA 2023 Atrial Fibrillation");
  });
});
