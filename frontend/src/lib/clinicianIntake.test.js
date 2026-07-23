import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { intakePayloadFromProfile, profileToExtracted } from "./clinicianIntake.js";

describe("clinicianIntake", () => {
  it("maps review profile into analyzeManual payload", () => {
    const profile = {
      medications: [
        { name: "Metformin", strength: "500 mg" },
        { name: "Warfarin", strength: "5 mg" },
      ],
      age: 78,
      sex: "female",
      pregnant: false,
      breastfeeding: false,
      allergies: ["Penicillin"],
      allergies_reviewed: true,
      labs: { creatinine: 1.4 },
      medFollowUps: {
        Warfarin: { indication: "Atrial fibrillation" },
      },
    };
    const extracted = profileToExtracted(profile);
    assert.deepEqual(extracted.medications, [
      { name: "Metformin", strength: "500 mg" },
      { name: "Warfarin", strength: "5 mg" },
    ]);
    assert.ok(extracted.conditions.includes("Atrial fibrillation"));
    assert.deepEqual(intakePayloadFromProfile(profile).medications, [
      { name: "Metformin", strength: "500 mg" },
      { name: "Warfarin", strength: "5 mg" },
    ]);
  });
});
