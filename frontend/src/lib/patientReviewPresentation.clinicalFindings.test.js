import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  clinicalFindingsToPatientActions,
  ensureMedlinePlusPatientEvidence,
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

  it("adds MedlinePlus patient education to Medication Findings without one", () => {
    const analysis = {
      summary: {
        actions: [
          {
            id: "med-1",
            medication: "Lisinopril",
            plain_language: "ACE inhibitors need review in pregnancy.",
            evidence: [
              {
                source: "FDA DailyMed",
                url: "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=abc",
              },
            ],
          },
        ],
      },
    };
    const [action] = patientActionsFromAnalysis(analysis);
    assert.ok(action.evidence.some((item) => /dailymed/i.test(item.url || "")));
    const mp = (action.supporting_references || []).find((item) => (
      /medlineplus/i.test(String(item.source || ""))
    ));
    assert.ok(mp);
    assert.match(mp.reference_url, /connect\.medlineplus\.gov\/application/);
    assert.match(mp.reference_url, /Lisinopril/);
    assert.equal(mp.role, "patient_education");
  });

  it("does not duplicate MedlinePlus when supporting_references already include it", () => {
    const action = ensureMedlinePlusPatientEvidence({
      medication: "Ibuprofen",
      supporting_references: [
        {
          source: "MedlinePlus",
          reference_url: "https://medlineplus.gov/druginfo/meds/a682159.html",
          role: "patient_education",
        },
      ],
    });
    assert.equal(action.supporting_references.length, 1);
    assert.match(action.supporting_references[0].reference_url, /a682159/);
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

  it("includes MedlinePlus alongside DailyMed for patient medication findings", () => {
    const [action] = clinicalFindingsToPatientActions([
      {
        id: "f2",
        title: "Cyclobenzaprine + Oxycodone",
        severity: "medium",
        patientFacts: [{ type: "medication", displayName: "Cyclobenzaprine" }],
        evidence: [
          {
            sourceTitle: "FDA DailyMed",
            url: "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=xyz",
          },
        ],
      },
    ]);
    assert.ok(action.evidence.some((item) => /dailymed/i.test(item.url || "")));
    const mp = (action.supporting_references || []).find((item) => (
      /medlineplus/i.test(String(item.source || ""))
    ));
    assert.ok(mp);
    assert.match(mp.reference_url, /connect\.medlineplus\.gov\/application/);
  });
});
