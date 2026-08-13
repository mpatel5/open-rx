import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  clinicalFindingsToPatientActions,
  patientActionsFromAnalysis,
} from "./patientReviewPresentation.js";

describe("patientActionsFromAnalysis", () => {
  it("prefers legacy actions when present", () => {
    const analysis = {
      summary: {
        actions: [{ id: "a1", medication: "Warfarin", plain_language: "Bleed risk" }],
        clinical_findings: [{ id: "cf1", title: "Ignored", severity: "high" }],
      },
    };
    const actions = patientActionsFromAnalysis(analysis);
    assert.equal(actions.length, 1);
    assert.equal(actions[0].id, "a1");
  });

  it("falls back to clinical_findings for interaction-only reviews", () => {
    const analysis = {
      summary: {
        actions: [],
        clinical_findings: [
          {
            id: "INTERACTION_ALPRAZOLAM",
            severity: "medium",
            category: "interaction",
            title: "Alprazolam + Oxycodone",
            summary: "These medicines can both slow the nervous system.",
            reason: "CNS depressant overlap",
            patientFacts: [
              { type: "medication", displayName: "Alprazolam 0.5 mg" },
            ],
            evidence: [
              {
                id: "ev1",
                sourceType: "dailymed_label",
                sourceTitle: "FDA DailyMed",
                excerpt: "Review concurrent use.",
              },
            ],
          },
        ],
      },
    };
    const actions = patientActionsFromAnalysis(analysis);
    assert.equal(actions.length, 1);
    assert.equal(actions[0].medication, "Alprazolam 0.5 mg");
    assert.match(actions[0].plain_language, /nervous system/i);
    assert.equal(actions[0].priority, "Medium");
    assert.ok(actions[0].evidence?.[0]?.url?.includes("dailymed.nlm.nih.gov"));
  });
});

describe("clinicalFindingsToPatientActions", () => {
  it("adds a DailyMed search link when evidence has no URL", () => {
    const [action] = clinicalFindingsToPatientActions([
      {
        id: "f1",
        title: "Cyclobenzaprine + Oxycodone",
        severity: "medium",
        patientFacts: [{ type: "medication", displayName: "Cyclobenzaprine" }],
        evidence: [],
      },
    ]);
    assert.match(action.reference_url, /query=Cyclobenzaprine/);
  });
});
