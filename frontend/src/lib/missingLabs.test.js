import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  applyLabsToProfile,
  intakeProfileFromReport,
  labFieldsFromMissingLabs,
  mergeLabPanels,
  missingLabsFromReport,
} from "./missingLabs.js";

describe("missingLabs", () => {
  const report = {
    summary: {
      patient: {
        age: 78,
        sex: "female",
        labs: { potassium: 4.1 },
      },
      medications: [{ generic_name: "warfarin" }, { generic_name: "metformin" }],
      missing_labs: [
        { lab: "inr", label: "INR", reason: "Needed for anticoagulation monitoring." },
        { lab: "egfr", label: "Creatinine or eGFR", reason: "Needed for renal dosing." },
      ],
    },
    result: {
      patient: {
        age: 78,
        sex: "female",
        conditions: ["Atrial fibrillation"],
        labs: { potassium: 4.1 },
      },
    },
  };

  it("reads missing labs from the summary payload", () => {
    const rows = missingLabsFromReport(report);
    assert.equal(rows.length, 2);
    assert.equal(rows[0].lab, "inr");
  });

  it("builds an intake profile for rerun from report data", () => {
    const profile = intakeProfileFromReport(report);
    assert.deepEqual(profile.medications, ["warfarin", "metformin"]);
    assert.equal(profile.age, 78);
    assert.equal(profile.labs.potassium, 4.1);
  });

  it("merges edited lab values into a profile", () => {
    const profile = intakeProfileFromReport(report);
    const next = applyLabsToProfile(profile, { inr: "2.4", egfr: "55" });
    assert.equal(next.labs.inr, 2.4);
    assert.equal(next.labs.egfr, 55);
    assert.equal(next.labs.potassium, 4.1);
  });

  it("builds intake lab fields from missing lab findings", () => {
    const fields = labFieldsFromMissingLabs([
      { lab: "inr", label: "INR", reason: "Needed for anticoagulation monitoring." },
    ]);
    assert.equal(fields[0].key, "inr");
    assert.equal(fields[0].label, "INR");
    assert.match(fields[0].why, /anticoagulation/i);
  });

  it("merges missing labs into adaptive lab panels without duplicates", () => {
    const merged = mergeLabPanels(
      [{ id: "renal", title: "Renal", labs: [{ key: "creatinine", label: "Creatinine" }] }],
      [{ lab: "inr", label: "INR" }, { lab: "creatinine", label: "Creatinine" }],
    );
    assert.equal(merged.length, 2);
    assert.equal(merged[1].labs.map((lab) => lab.key).join(","), "inr");
  });

  it("returns only adaptive panels when no missing labs are provided", () => {
    const merged = mergeLabPanels([], []);
    assert.deepEqual(merged, []);
  });
});
