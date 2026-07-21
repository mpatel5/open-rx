import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { intakePayloadFromProfile, profileToExtracted } from "./clinicianIntake.js";

describe("clinicianIntake", () => {
  it("maps review profile into analyzeManual payload", () => {
    const profile = {
      medications: ["Metformin", "Warfarin"],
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
    assert.deepEqual(extracted.medications, ["Metformin", "Warfarin"]);
    assert.ok(extracted.conditions.includes("Atrial fibrillation"));
    assert.deepEqual(intakePayloadFromProfile(profile).medications, ["Metformin", "Warfarin"]);
  });
});
