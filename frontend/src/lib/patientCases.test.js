import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  buildPatientCase,
  deletePatientCase,
  loadPatientCases,
  upsertPatientCase,
} from "./patientCases.js";

describe("patientCases", () => {
  it("builds a saved review entry", () => {
    const analysis = {
      summary: {
        patient: { name: "Jane Doe", age: 65 },
        medication_count: 3,
        risk: { display: "LOW RISK" },
      },
      result: {},
    };
    const profile = { medications: ["metformin", "lisinopril"] };
    const entry = buildPatientCase({
      id: "review-1",
      name: "My diabetes meds",
      analysis,
      intakeProfile: profile,
      helpIntent: "review_all",
      findingsVariant: "full",
    });
    assert.equal(entry.id, "review-1");
    assert.equal(entry.name, "My diabetes meds");
    assert.equal(entry.helpIntent, "review_all");
    assert.equal(entry.medCount, 3);
  });

  it("upserts and deletes reviews by id", () => {
    const original = global.localStorage;
    const store = new Map();
    global.localStorage = {
      getItem: (key) => store.get(key) || null,
      setItem: (key, value) => store.set(key, value),
      removeItem: (key) => store.delete(key),
    };
    try {
      upsertPatientCase(buildPatientCase({
        id: "review-1",
        analysis: { summary: { medication_count: 2 } },
        intakeProfile: { medications: ["aspirin"] },
      }));
      upsertPatientCase(buildPatientCase({
        id: "review-2",
        analysis: { summary: { medication_count: 1 } },
        intakeProfile: { medications: ["warfarin"] },
      }));
      const cases = deletePatientCase("review-1");
      assert.deepEqual(cases.map((item) => item.id), ["review-2"]);
      assert.deepEqual(loadPatientCases().map((item) => item.id), ["review-2"]);
    } finally {
      global.localStorage = original;
    }
  });
});
