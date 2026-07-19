import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  adaptiveIntakePayload,
  ALLERGY_PROMPT,
  allergyDisplayLabel,
  allergyRecordKey,
  annotateAllergiesForAnalysis,
  buildLabelDerivedAllergyRecord,
  buildPatientReportedAllergyRecord,
  buildRxNormAllergyRecord,
  flattenLabFields,
  mergeAllergyRecords,
  normalizeAllergyOptions,
  recommendAllergyOptions,
  recommendAllergyReactionOptions,
  recommendLabPanels,
} from "./adaptiveIntake.js";

describe("adaptiveIntake", () => {
  it("allergy prompt asks one regimen questionnaire", () => {
    assert.match(ALLERGY_PROMPT, /allergic or serious adverse reaction/i);
    assert.match(ALLERGY_PROMPT, /select all that apply/i);
    assert.ok(!/you entered/i.test(ALLERGY_PROMPT));
    assert.ok(!/before we review your medications/i.test(ALLERGY_PROMPT));
  });

  it("fallback allergy chips are list/Other/NKDA — no curated class suggestions", () => {
    const options = recommendAllergyOptions(["ciprofloxacin", "salicylic acid", "atorvastatin"]);
    const labels = options.map((o) => o.label);
    assert.deepEqual(labels, [
      "Any medication in your current list",
      "Another medication",
      "No known drug allergies",
    ]);
    assert.ok(!labels.includes("Fluoroquinolones"));
    assert.ok(!labels.includes("Statins"));
    assert.ok(!labels.includes("Salicylates"));
  });

  it("normalizes API allergy options including class chips", () => {
    const options = normalizeAllergyOptions([
      { id: "penicillin", label: "Penicillin or related antibiotics", kind: "class", source: "DailyMed" },
      { id: "nkda", label: "No known drug allergies", kind: "nkda" },
      { id: "", label: "bad" },
    ]);
    assert.equal(options.length, 2);
    assert.equal(options[0].kind, "class");
    assert.equal(options[0].source, "DailyMed");
    assert.equal(options[1].kind, "nkda");
  });

  it("stores chip selections as DailyMed label-derived records without RxNorm rename", () => {
    const record = buildLabelDerivedAllergyRecord({
      id: "penicillin",
      label: "Penicillin or related antibiotics",
      kind: "class",
      source: "DailyMed",
    });
    assert.deepEqual(record, {
      allergy: "Penicillin or related antibiotics",
      source: "DailyMed",
      input_method: "label_derived_option",
      concept_id: "penicillin",
    });
    assert.equal(allergyDisplayLabel(record), "Penicillin or related antibiotics");
  });

  it("Other RxNorm pick stores structured fields; can't-find-it requires explicit free-text save", () => {
    const rx = buildRxNormAllergyRecord(
      {
        name: "Augmentin",
        reported_allergen: "Augmentin",
        normalized_name: "amoxicillin/clavulanate",
        rxcui: "19711",
        term_type: "BN",
      },
      { typedText: "Augm" }
    );
    assert.equal(rx.input_method, "rxnorm_autocomplete");
    assert.equal(rx.reported_allergen, "Augmentin");
    assert.equal(rx.normalized_name, "amoxicillin/clavulanate");
    assert.equal(rx.rxcui, "19711");
    assert.equal(rx.original_typed_text, "Augm");

    assert.equal(buildPatientReportedAllergyRecord(""), null);
    const free = buildPatientReportedAllergyRecord("mystery herb");
    assert.deepEqual(free, {
      reported_allergen: "mystery herb",
      input_method: "patient_reported_text",
      normalized_name: null,
      rxcui: null,
      original_typed_text: "mystery herb",
    });
  });

  it("merges chip + Other allergy records by stable key", () => {
    const chip = buildLabelDerivedAllergyRecord({
      id: "sulfa",
      label: "Sulfa antibiotics",
    });
    const other = buildRxNormAllergyRecord({
      reported_allergen: "Augmentin",
      normalized_name: "amoxicillin/clavulanate",
      rxcui: "19711",
    });
    const merged = mergeAllergyRecords([chip], [other, chip]);
    assert.equal(merged.length, 2);
    assert.equal(allergyRecordKey(merged[0]), "concept:sulfa");
    assert.equal(allergyRecordKey(merged[1]), "rxcui:19711");
  });

  it("annotates structured allergies for analysis while keeping input_method", () => {
    const annotated = annotateAllergiesForAnalysis(
      [{
        allergy: "Penicillin or related antibiotics",
        source: "DailyMed",
        input_method: "label_derived_option",
        concept_id: "penicillin",
      }],
      { reactions: ["Anaphylaxis"] }
    );
    assert.equal(annotated[0].input_method, "label_derived_option");
    assert.match(annotated[0].allergy, /anaphylaxis/i);
  });

  it("annotates each allergy from its own med follow-up details", () => {
    const annotated = annotateAllergiesForAnalysis(
      [
        {
          allergy: "Penicillin or related antibiotics",
          concept_id: "penicillin",
          input_method: "label_derived_option",
        },
        {
          allergy: "Sulfa antibiotics",
          concept_id: "sulfa",
          input_method: "label_derived_option",
        },
      ],
      { reactions: ["Swelling of the face, lips, tongue, or throat"] },
      {
        medFollowUps: {
          "Penicillin G Sodium": {
            allergy_reaction: ["Hives", "Itching"],
          },
          "Sulfamethoxazole And Trimethoprim DS": {
            allergy_reaction: ["Trouble breathing or wheezing"],
          },
        },
      }
    );
    assert.equal(annotated[0].allergy, "Penicillin or related antibiotics");
    assert.match(annotated[1].allergy, /anaphylaxis/i);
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
