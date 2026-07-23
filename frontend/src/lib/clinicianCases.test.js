import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  buildClinicianCase,
  clinicianCaseLabel,
  deleteClinicianCase,
  loadClinicianCases,
  upsertClinicianCase,
} from "./clinicianCases.js";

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

  it("labels cases from medications when patient name is unknown", () => {
    const label = clinicianCaseLabel(
      { summary: { patient: { name: "Unknown patient" } } },
      { medications: ["warfarin", "metformin", "aspirin"] },
    );
    assert.match(label, /warfarin/);
    assert.match(label, /\+1/);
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
    const store = new Map();
    global.localStorage = {
      getItem: (key) => store.get(key) || null,
      setItem: (key, value) => store.set(key, value),
      removeItem: (key) => store.delete(key),
    };
    try {
      const first = buildClinicianCase({
        id: "case-1",
        analysis: { summary: { patient: { name: "A" }, medication_count: 1 } },
        intakeProfile: { medications: ["warfarin"] },
      });
      upsertClinicianCase(first);
      const updated = buildClinicianCase({
        id: "case-1",
        analysis: { summary: { patient: { name: "B" }, medication_count: 2 } },
        intakeProfile: { medications: ["warfarin", "aspirin"] },
      });
      const cases = upsertClinicianCase(updated);
      assert.equal(cases.length, 1);
      assert.equal(cases[0].name, "B");
      assert.deepEqual(loadClinicianCases().map((item) => item.id), ["case-1"]);
    } finally {
      global.localStorage = original;
    }
  });

  it("deletes cases by id", () => {
    const original = global.localStorage;
    const store = new Map();
    global.localStorage = {
      getItem: (key) => store.get(key) || null,
      setItem: (key, value) => store.set(key, value),
      removeItem: (key) => store.delete(key),
    };
    try {
      upsertClinicianCase(buildClinicianCase({
        id: "case-1",
        analysis: { summary: { patient: { name: "A" }, medication_count: 1 } },
        intakeProfile: { medications: ["warfarin"] },
      }));
      upsertClinicianCase(buildClinicianCase({
        id: "case-2",
        analysis: { summary: { patient: { name: "B" }, medication_count: 2 } },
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
