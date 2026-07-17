import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  flattenLabFields,
  recommendAllergyOptions,
  recommendAllergyReactionOptions,
  recommendLabPanels,
  recommendMedFollowUps,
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

  it("asks ciprofloxacin follow-up questions", () => {
    const followUps = recommendMedFollowUps(["ciprofloxacin", "atorvastatin"]);
    assert.equal(followUps.length, 1);
    assert.equal(followUps[0].id, "ciprofloxacin");
    assert.ok(followUps[0].questions.some((q) => q.id === "indication"));
  });
});
