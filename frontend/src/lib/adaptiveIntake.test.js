import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  adaptiveIntakePayload,
  buildEarlyAllergyChecks,
  earlyAllergyPrompt,
  flattenLabFields,
  recommendAllergyOptions,
  recommendAllergyReactionOptions,
  recommendLabPanels,
} from "./adaptiveIntake.js";

describe("adaptiveIntake", () => {
  it("allergy chips are NKDA/Other only — no curated class suggestions", () => {
    const options = recommendAllergyOptions(["ciprofloxacin", "salicylic acid", "atorvastatin"]);
    const labels = options.map((o) => o.label);
    assert.deepEqual(labels, [
      "No known medication allergies",
      "Other medication allergy",
    ]);
    assert.ok(!labels.includes("Fluoroquinolones"));
    assert.ok(!labels.includes("Statins"));
    assert.ok(!labels.includes("Salicylates"));
  });

  it("builds early allergy checks from entered meds without curated classes", () => {
    const hits = buildEarlyAllergyChecks(["Penicillin G Potassium", "metformin"]);
    assert.equal(hits.length, 2);
    assert.equal(hits[0].medication, "Penicillin G Potassium");
    assert.equal(hits[0].allergenLabel, "Penicillin G Potassium");
    assert.match(
      earlyAllergyPrompt(hits[0]),
      /You entered Penicillin G Potassium\. Before we continue, are you allergic to Penicillin G Potassium \(or related medicines\)\?/
    );
  });

  it("prefers RxNorm class labels when provided for early prompts", () => {
    const hits = buildEarlyAllergyChecks(["Penicillin G Potassium"], {
      resolvedByMed: {
        "penicillin g potassium": {
          allergenLabel: "Penicillins",
          allergenId: "penicillins",
        },
      },
    });
    assert.equal(hits.length, 1);
    assert.equal(hits[0].allergenLabel, "Penicillins");
    assert.match(
      earlyAllergyPrompt(hits[0]),
      /You entered Penicillin G Potassium\. Before we continue, are you allergic to Penicillins\?/
    );
  });

  it("dedupes early checks by resolved allergen id", () => {
    const hits = buildEarlyAllergyChecks(
      ["Penicillin G Potassium", "Amoxicillin"],
      {
        resolvedByMed: {
          "penicillin g potassium": { allergenLabel: "Penicillins", allergenId: "penicillins" },
          amoxicillin: { allergenLabel: "Penicillins", allergenId: "penicillins" },
        },
      }
    );
    assert.equal(hits.length, 1);
    assert.equal(hits[0].medication, "Penicillin G Potassium");
  });

  it("adds tendon reaction for fluoroquinolone allergies", () => {
    const reactions = recommendAllergyReactionOptions(["Fluoroquinolones"]);
    assert.ok(reactions.includes("Tendon pain or rupture"));
    assert.ok(reactions.includes("Hives"));
    assert.ok(reactions.includes("Other"));
  });

  it("does not invent local med→lab panels (DailyMed engine only)", () => {
    assert.deepEqual(recommendLabPanels(["metformin", "lisinopril", "atorvastatin"]), []);
    assert.deepEqual(flattenLabFields([]), []);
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
