import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  adaptiveIntakePayload,
  detectAllergenClassMedications,
  flattenLabFields,
  recommendAllergyOptions,
  recommendAllergyReactionOptions,
  recommendLabPanels,
} from "./adaptiveIntake.js";

describe("adaptiveIntake", () => {
  it("suggests fluoroquinolone allergy for ciprofloxacin", () => {
    const options = recommendAllergyOptions(["ciprofloxacin", "salicylic acid"]);
    const labels = options.map((o) => o.label);
    assert.ok(labels.includes("Fluoroquinolones"));
    assert.ok(labels.includes("Salicylates"));
    assert.ok(labels.includes("No known medication allergies"));
    assert.ok(labels.includes("Other medication allergy"));
  });

  it("detects allergen-class medications for early prompting", () => {
    const hits = detectAllergenClassMedications(["Penicillin G Potassium"]);
    assert.equal(hits[0].classId, "penicillins");
  });

  it("adds tendon reaction for fluoroquinolone allergies", () => {
    const reactions = recommendAllergyReactionOptions(["Fluoroquinolones"]);
    assert.ok(reactions.includes("Tendon pain or rupture"));
    assert.ok(reactions.includes("Hives"));
    assert.ok(reactions.includes("Other"));
  });

  it("recommends kidney and electrolyte labs for metformin + lisinopril + spironolactone", () => {
    const panels = recommendLabPanels(["metformin", "lisinopril", "spironolactone"]);
    const ids = panels.map((p) => p.id);
    assert.ok(ids.includes("kidney"));
    assert.ok(ids.includes("electrolytes"));
    assert.ok(ids.includes("diabetes"));
    assert.ok(!ids.includes("cholesterol"));
    assert.ok(!ids.includes("liver"));
    const creatinine = flattenLabFields(panels).find((f) => f.key === "creatinine");
    assert.match(creatinine.why, /doses should be adjusted/i);
  });

  it("recommends liver and cholesterol labs for statins", () => {
    const panels = recommendLabPanels(["atorvastatin", "rosuvastatin"]);
    const ids = panels.map((p) => p.id);
    assert.ok(ids.includes("liver"));
    assert.ok(ids.includes("cholesterol"));
    assert.ok(!ids.includes("diabetes"));
    const fields = flattenLabFields(panels).map((f) => f.key);
    assert.ok(fields.includes("ast"));
    assert.ok(fields.includes("ldl"));
  });

  it("builds adaptive intake payload from profile", () => {
    const payload = adaptiveIntakePayload(
      {
        medications: ["methotrexate"],
        age: 32,
        sex: "female",
        pregnant: true,
        labs: { ast: 200, alt: 4000 },
        allergies: [],
        medFollowUps: { methotrexate: { currently_taking: "Yes" } },
      },
      { answeredQuestionIds: ["currently_taking"] }
    );
    assert.deepEqual(payload.medications, ["methotrexate"]);
    assert.equal(payload.pregnant, true);
    assert.equal(payload.labs.alt, 4000);
    assert.deepEqual(payload.answered_question_ids, ["currently_taking"]);
  });
});
