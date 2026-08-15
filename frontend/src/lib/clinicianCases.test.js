import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  buildClinicianCase,
  clinicianCaseLabel,
  deleteClinicianCase,
  loadClinicianCases,
  upsertClinicianCase,
} from "./clinicianCases.js";

function mockStorage() {
  const store = new Map();
  return {
    getItem: (key) => store.get(key) || null,
    setItem: (key, value) => store.set(key, value),
    removeItem: (key) => store.delete(key),
  };
}

function sampleAnalysis(name) {
  return {
    summary: {
      patient: { name, age: 78, sex: "female" },
      medication_count: 1,
      clinical_findings: [{ id: "f1", title: "Test finding" }],
    },
  };
}

describe("clinicianCases", () => {
  it("builds a saved case entry with intake profile", () => {
    const analysis = {
      summary: {
        patient: { name: "Jane Doe", age: 78, sex: "female" },
        medication_count: 4,
        risk: { display: "LOW RISK" },
      },
      result: { patient: { age: 78 } },
    };
    const profile = {
      medications: [{ name: "warfarin", strength: "5 mg" }],
      age: 78,
      sex: "female",
    };
    const entry = buildClinicianCase({ id: "case-1", analysis, intakeProfile: profile });
    assert.equal(entry.id, "case-1");
    assert.equal(entry.name, "Jane Doe · 78 · F");
    assert.equal(entry.medCount, 4);
    assert.equal(entry.intakeProfile.age, 78);
    assert.equal(entry.report.intakeProfile.age, 78);
  });

  it("labels cases as New patient when analysis has no patient name", () => {
    const label = clinicianCaseLabel(
      { summary: { patient: { name: "Unknown patient" } } },
      { medications: ["warfarin", "metformin", "aspirin"] },
    );
    assert.equal(label, "New patient");
  });

  it("uses a preferred fallback name when provided", () => {
    const label = clinicianCaseLabel(
      { summary: { patient: { name: "Unknown patient" } } },
      { medications: ["Librax"] },
      { fallbackName: "New patient" },
    );
    assert.equal(label, "New patient");
  });

  it("uses a custom name when provided", () => {
    const entry = buildClinicianCase({
      id: "case-1",
      name: "78F warfarin review",
      analysis: { summary: { patient: { name: "Unknown patient" } } },
      intakeProfile: { medications: ["warfarin"] },
    });
    assert.equal(entry.name, "78F warfarin review");
  });

  it("upserts cases by id", () => {
    const original = global.localStorage;
    global.localStorage = mockStorage();
    try {
      const first = buildClinicianCase({
        id: "case-1",
        analysis: sampleAnalysis("A"),
        intakeProfile: { medications: ["warfarin"] },
      });
      upsertClinicianCase(first);
      const updated = buildClinicianCase({
        id: "case-1",
        name: "Updated case",
        analysis: sampleAnalysis("B"),
        intakeProfile: { medications: ["warfarin", "aspirin"] },
      });
      const cases = upsertClinicianCase(updated);
      assert.equal(cases.length, 1);
      assert.equal(cases[0].name, "Updated case");
      assert.deepEqual(loadClinicianCases().map((item) => item.id), ["case-1"]);
    } finally {
      global.localStorage = original;
    }
  });

  it("archives cases instead of deleting them", () => {
    const original = global.localStorage;
    global.localStorage = mockStorage();
    try {
      upsertClinicianCase(buildClinicianCase({
        id: "case-1",
        analysis: sampleAnalysis("A"),
        intakeProfile: { medications: ["warfarin"] },
      }));
      upsertClinicianCase(buildClinicianCase({
        id: "case-2",
        analysis: sampleAnalysis("B"),
        intakeProfile: { medications: ["aspirin"] },
      }));
      const cases = deleteClinicianCase("case-1");
      assert.deepEqual(cases.map((item) => item.id), ["case-2"]);
      assert.deepEqual(loadClinicianCases().map((item) => item.id), ["case-2"]);
    } finally {
      global.localStorage = original;
    }
  });
});
