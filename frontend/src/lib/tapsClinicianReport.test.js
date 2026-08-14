import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";
import { buildTapsClinicianReport } from "./tapsClinicianReport.js";

describe("tapsClinicianReport", () => {
  it("builds a clinician TAPS report with score rows and NIDA cards", () => {
    const report = buildTapsClinicianReport({
      status: "completed",
      completed_at: "2026-08-14",
      instrument_version: "taps-v1",
      interpretation: {
        by_dimension: {
          marijuana: { dimension_id: "marijuana", label: "Higher Risk", score: 3 },
          tobacco: { dimension_id: "tobacco", label: "No Use in Past 3 Months", score: 0 },
        },
      },
    });
    assert.equal(report.title, "TAPS clinician report");
    assert.equal(report.substances[0].id, "marijuana");
    assert.equal(report.substances[0].risk, "high");
    assert.ok(report.cards.length >= 1);
    assert.match(report.cards[0].riskLevelTitle, /Cannabis Risk Level/i);
    assert.match(report.attribution, /NIDA/);
  });

  it("wires Offer TAPS and clinician report into the screening panel without ASSIST interview", () => {
    const source = readFileSync(
      new URL("../components/substance/ClinicianSubstanceScreeningPanel.jsx", import.meta.url),
      "utf8",
    );
    assert.match(source, /Offer TAPS/);
    assert.match(source, /TapsClinicianReport/);
    assert.match(source, /buildTapsClinicianReport/);
    assert.match(source, /PreventiveCollapsibleSection/);
    assert.match(source, /Medicine & substance safety/);
    assert.match(source, /uspstf-collapsible-toggle/);
    assert.doesNotMatch(source, /ASSIST-style interview/);
    assert.doesNotMatch(source, /AssistStyleClinicianInterviewModal/);
  });
});
