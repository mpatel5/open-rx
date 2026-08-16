import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  adaptiveIntakePayload,
  ALLERGY_PROMPT,
  allergyDisplayLabel,
  allergyRecordKey,
  annotateAllergiesForAnalysis,
  applyLabDraftToProfile,
  buildLabelDerivedAllergyRecord,
  buildPatientReportedAllergyRecord,
  buildRxNormAllergyRecord,
  enrichFollowUpAnswer,
  flattenLabFields,
  followUpBlockLabel,
  followUpQuestionMessage,
  isNotStartedAnswer,
  labPanelsNeedWeight,
  mergeAllergyRecords,
  nextAskableFollowUpIndex,
  normalizeAllergyOptions,
  profileWeightKg,
  recommendAllergyOptions,
  recommendAllergyReactionOptions,
  recommendLabPanels,
  shouldSkipFollowUpQuestion,
  START_NOT_STARTED,
  START_STATUS_NOT_STARTED,
} from "./adaptiveIntake.js";

describe("adaptiveIntake", () => {
  it("allergy prompt asks one regimen questionnaire", () => {
    assert.match(ALLERGY_PROMPT, /allergic or serious adverse reaction/i);
    assert.match(ALLERGY_PROMPT, /select all that apply/i);
    assert.ok(!/you entered/i.test(ALLERGY_PROMPT));
    assert.ok(!/before we review your medications/i.test(ALLERGY_PROMPT));
  });

  it("fallback allergy chips include common classes plus list/Other/NKDA", () => {
    const options = recommendAllergyOptions(["ciprofloxacin", "salicylic acid", "atorvastatin"]);
    const labels = options.map((o) => o.label);
    assert.deepEqual(labels, [
      "Penicillin or related antibiotics",
      "Sulfa antibiotics",
      "Aspirin or salicylates",
      "NSAIDs",
      "Any medication in your current list",
      "Another medication",
      "No known drug allergies",
    ]);
    // Still do not invent regimen-derived classes like fluoroquinolone/statin offline.
    assert.ok(!labels.includes("Fluoroquinolones"));
    assert.ok(!labels.includes("Statins"));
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
    assert.equal(payload.weight_kg, null);
    assert.deepEqual(payload.answered_question_ids, ["currently_taking"]);
  });

  it("sends clinician strength objects as medication name strings", () => {
    const payload = adaptiveIntakePayload({
      medications: [
        { name: "Warfarin", strength: "5 mg" },
        { name: "Lisinopril", strength: "10 mg" },
        "Metformin",
      ],
      age: 78,
      sex: "female",
      labs: { creatinine: "1.2", egfr: null, skipped: "" },
    });
    assert.deepEqual(payload.medications, ["Warfarin", "Lisinopril", "Metformin"]);
    assert.equal(payload.labs.creatinine, 1.2);
    assert.equal(Object.prototype.hasOwnProperty.call(payload.labs, "egfr"), false);
  });

  it("peels weight from lab draft onto vitals", () => {
    const next = applyLabDraftToProfile(
      { labs: { creatinine: 1.2 } },
      { weight_kg: "72" }
    );
    assert.equal(next.labs.creatinine, 1.2);
    assert.equal(next.labs.weight_kg, undefined);
    assert.equal(profileWeightKg(next), 72);
    assert.equal(
      labPanelsNeedWeight(
        [{ id: "kidney", labs: [{ key: "weight_kg", label: "Weight" }] }],
        next
      ),
      false
    );
    assert.equal(
      labPanelsNeedWeight(
        [{ id: "kidney", labs: [{ key: "weight_kg", label: "Weight" }] }],
        { labs: { creatinine: 1.2 } }
      ),
      true
    );
  });

  it("renders allergy section headers without a standalone med-name line", () => {
    const item = {
      medication: "Sulfamethoxazole and Trimethoprim",
      display_medication: "Sulfamethoxazole and Trimethoprim (Bactrim DS)",
      scope: "medication",
    };
    assert.equal(
      followUpBlockLabel(item),
      "Sulfamethoxazole and Trimethoprim (Bactrim DS)"
    );
    const historyQ = {
      id: "allergy_reaction",
      ui_section: "Allergy History",
      prompt: "You reported an allergy related to Sulfa antibiotics. What reaction did you have?",
    };
    const first = followUpQuestionMessage(item, historyQ);
    assert.equal(
      first,
      "Allergy History\n\nYou reported an allergy related to Sulfa antibiotics. What reaction did you have?"
    );
    assert.doesNotMatch(first, /^Sulfamethoxazole and Trimethoprim \(Bactrim DS\)/);

    const exposureQ = {
      id: "currently_taking",
      ui_section: "Current Exposure",
      prompt: "Are you currently taking Sulfamethoxazole and Trimethoprim (Bactrim DS)?",
    };
    const next = followUpQuestionMessage(item, exposureQ, { previousQuestion: historyQ });
    assert.equal(
      next,
      "Current Exposure\n\nAre you currently taking Sulfamethoxazole and Trimethoprim (Bactrim DS)?"
    );
  });

  it("not-started start_date marks prescribed/not started and skips last_dose", () => {
    assert.equal(START_NOT_STARTED, "I have not started taking it yet");
    const patch = enrichFollowUpAnswer("start_date", START_NOT_STARTED);
    assert.deepEqual(patch, {
      start_date: START_NOT_STARTED,
      start_status: START_STATUS_NOT_STARTED,
      currently_taking: "No",
    });
    assert.equal(isNotStartedAnswer(patch), true);
    assert.equal(shouldSkipFollowUpQuestion("last_dose", patch), true);
    assert.equal(shouldSkipFollowUpQuestion("duration", patch), false);

    const questions = [
      { id: "duration" },
      { id: "last_dose" },
      { id: "allergy_clinician_aware" },
    ];
    assert.equal(nextAskableFollowUpIndex(questions, 0, patch), 0);
    assert.equal(nextAskableFollowUpIndex(questions, 1, patch), 2);
  });

  it("currently_taking No skips last_dose; Today start does not", () => {
    assert.equal(
      shouldSkipFollowUpQuestion("last_dose", { currently_taking: "No" }),
      true
    );
    assert.equal(
      shouldSkipFollowUpQuestion("last_dose", {
        currently_taking: "Yes",
        start_date: "Today",
      }),
      false
    );
    assert.deepEqual(enrichFollowUpAnswer("start_date", "Today"), {
      start_date: "Today",
    });
  });

  it("currently_taking not-started stores status and skips last_dose + start_date", () => {
    const patch = enrichFollowUpAnswer("currently_taking", START_NOT_STARTED);
    assert.deepEqual(patch, {
      currently_taking: START_NOT_STARTED,
      start_status: START_STATUS_NOT_STARTED,
      start_date: START_NOT_STARTED,
    });
    assert.equal(isNotStartedAnswer(patch), true);
    assert.equal(shouldSkipFollowUpQuestion("last_dose", patch), true);
    assert.equal(shouldSkipFollowUpQuestion("start_date", patch), true);
    assert.equal(shouldSkipFollowUpQuestion("duration", patch), false);

    const questions = [
      { id: "start_date" },
      { id: "last_dose" },
      { id: "allergy_clinician_aware" },
    ];
    assert.equal(nextAskableFollowUpIndex(questions, 0, patch), 2);
  });
});
