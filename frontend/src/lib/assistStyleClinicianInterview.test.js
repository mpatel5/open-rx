import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";
import {
  assistStyleIntervention,
  assistStyleRiskFromScore,
  buildAssistStyleClinicianFeedback,
  computeAssistStyleSubstanceScore,
  shouldSkipAssistStyleStep,
} from "./assistStyleClinicianInterview.js";

describe("assistStyleClinicianInterview", () => {
  it("scores tobacco without role-failure and maps ASSIST-like bands", () => {
    const score = computeAssistStyleSubstanceScore("tobacco", {
      frequency: 6,
      urge: 6,
      problems: 7,
      roleFailure: 8, // ignored for tobacco
      othersConcerned: 6,
      failedControl: 6,
    });
    assert.equal(score, 31);
    assert.equal(assistStyleRiskFromScore("tobacco", score), "high");
    assert.equal(assistStyleRiskFromScore("alcohol", 10), "low");
    assert.equal(assistStyleRiskFromScore("alcohol", 11), "moderate");
    assert.equal(assistStyleRiskFromScore("other", 4), "moderate");
  });

  it("skips follow-ups when past-3-month frequency is never", () => {
    assert.equal(
      shouldSkipAssistStyleStep(
        { type: "urge", substanceId: "cannabis" },
        { cannabis: { frequency: 0 } },
      ),
      true,
    );
    assert.equal(
      shouldSkipAssistStyleStep(
        { type: "urge", substanceId: "cannabis" },
        { cannabis: { frequency: 2 } },
      ),
      false,
    );
  });

  it("builds clinician feedback with interventions and no DSM diagnosis language", () => {
    const report = buildAssistStyleClinicianFeedback({
      lifetimeUsedIds: ["alcohol", "opioids"],
      answersBySubstance: {
        alcohol: {
          frequency: 4,
          urge: 5,
          problems: 5,
          roleFailure: 5,
          othersConcerned: 3,
          failedControl: 3,
        },
        opioids: {
          frequency: 6,
          urge: 6,
          problems: 7,
          roleFailure: 8,
          othersConcerned: 6,
          failedControl: 6,
        },
      },
      injection: "recent",
    });
    assert.equal(report.substances[0].dimensionId, "opioids");
    assert.equal(report.substances[0].risk, "high");
    assert.match(report.substances[0].intervention, /Further assessment/i);
    assert.equal(assistStyleIntervention("moderate").includes("Brief intervention"), true);
    assert.doesNotMatch(report.disclaimer, /DSM-5/);
    assert.match(report.disclaimer, /not a WHO ASSIST reprint/i);
    assert.equal(report.injection, "recent");
  });

  it("wires interview entry point into clinician screening panel", () => {
    const source = readFileSync(
      new URL("../components/substance/ClinicianSubstanceScreeningPanel.jsx", import.meta.url),
      "utf8",
    );
    assert.match(source, /Conduct ASSIST-style interview/);
    assert.match(source, /AssistStyleClinicianInterviewModal/);
    assert.match(source, /Offer TAPS/);
  });
});
