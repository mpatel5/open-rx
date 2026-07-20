import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  addMedicationToForm,
  answeredFollowUpQuestionIds,
  answeredFollowUpRows,
  applyFollowUpAnswer,
  clearFollowUpBlockAnswers,
  emptyReviewForm,
  followUpBlockComplete,
  followUpCardKey,
  medicationNamesFromAnalysis,
  mergeExtractedIntoForm,
  nextFollowUpQuestion,
  parseReviewAge,
  removeMedicationFromForm,
  reviewFormReadyToSubmit,
  reviewProfileFromForm,
  visibleReviewCards,
  withReviewObCare,
} from "./reviewIntakeForm.js";

const WARFARIN_BLOCK = {
  medication: "warfarin",
  questions: [
    { id: "currently_taking", prompt: "Are you currently taking warfarin?", options: ["Yes", "No"] },
    { id: "last_dose", prompt: "When was your last dose?", options: ["Today", "Pick an exact date"] },
  ],
};

describe("parseReviewAge", () => {
  it("accepts whole ages within 1–120", () => {
    assert.equal(parseReviewAge("68"), 68);
    assert.equal(parseReviewAge(42), 42);
  });

  it("rejects out-of-range and junk", () => {
    assert.equal(parseReviewAge("0"), null);
    assert.equal(parseReviewAge("121"), null);
    assert.equal(parseReviewAge("abc"), null);
    assert.equal(parseReviewAge(""), null);
  });
});

describe("medication list editing", () => {
  it("adds unique names case-insensitively", () => {
    let form = emptyReviewForm();
    form = addMedicationToForm(form, "Warfarin");
    form = addMedicationToForm(form, "warfarin");
    assert.deepEqual(form.medications, ["Warfarin"]);
  });

  it("removes by case-insensitive match", () => {
    let form = emptyReviewForm(["Warfarin", "Metformin"]);
    form = removeMedicationFromForm(form, "warfarin");
    assert.deepEqual(form.medications, ["Metformin"]);
  });
});

describe("visibleReviewCards", () => {
  it("starts with only the medications card", () => {
    const cards = visibleReviewCards(emptyReviewForm());
    assert.deepEqual(cards.map((c) => c.id), ["medications"]);
    assert.equal(cards[0].status, "active");
  });

  it("grows one card at a time as answers land", () => {
    let form = { ...emptyReviewForm(["Warfarin"]), medsConfirmed: true };
    assert.deepEqual(
      visibleReviewCards(form).map((c) => c.id),
      ["medications", "age"]
    );
    form = { ...form, age: 68 };
    assert.deepEqual(
      visibleReviewCards(form).map((c) => c.id),
      ["medications", "age", "sex"]
    );
  });

  it("skips reproductive branch for male", () => {
    const form = {
      ...emptyReviewForm(["Warfarin"]),
      medsConfirmed: true,
      age: 68,
      sex: "male",
    };
    assert.deepEqual(
      visibleReviewCards(form).map((c) => c.id),
      ["medications", "age", "sex", "allergies"]
    );
  });

  it("asks reproductive then OB care for pregnant female", () => {
    let form = {
      ...emptyReviewForm(["Warfarin"]),
      medsConfirmed: true,
      age: 32,
      sex: "female",
    };
    assert.equal(visibleReviewCards(form).at(-1).id, "reproductive");
    form = { ...form, pregnant: true, breastfeeding: false, reproductiveDone: true };
    assert.equal(visibleReviewCards(form).at(-1).id, "ob_care");
    form = withReviewObCare(form, "Yes");
    assert.equal(visibleReviewCards(form).at(-1).id, "allergies");
  });

  it("shows loading placeholder until the adaptive queue arrives", () => {
    const form = {
      ...emptyReviewForm(["Warfarin"]),
      medsConfirmed: true,
      age: 68,
      sex: "male",
      allergiesReviewed: true,
    };
    assert.equal(visibleReviewCards(form).at(-1).id, "followups_loading");
    const cards = visibleReviewCards(form, { followUpQueue: [WARFARIN_BLOCK] });
    assert.equal(cards.at(-1).id, followUpCardKey(WARFARIN_BLOCK));
  });

  it("skips labs card when panels are empty and lands on submit", () => {
    const form = {
      ...emptyReviewForm(["Warfarin"]),
      medsConfirmed: true,
      age: 68,
      sex: "male",
      allergiesReviewed: true,
      medFollowUps: { warfarin: { currently_taking: "Yes", last_dose: "Today" } },
    };
    const cards = visibleReviewCards(form, {
      followUpQueue: [WARFARIN_BLOCK],
      labPanels: [],
    });
    assert.equal(cards.at(-1).id, "submit");
    assert.equal(
      reviewFormReadyToSubmit(form, { followUpQueue: [WARFARIN_BLOCK], labPanels: [] }),
      true
    );
  });

  it("shows labs card when panels exist", () => {
    const form = {
      ...emptyReviewForm(["Warfarin"]),
      medsConfirmed: true,
      age: 68,
      sex: "male",
      allergiesReviewed: true,
      medFollowUps: { warfarin: { currently_taking: "Yes", last_dose: "Today" } },
    };
    const cards = visibleReviewCards(form, {
      followUpQueue: [WARFARIN_BLOCK],
      labPanels: [{ id: "inr", title: "Coagulation", labs: [{ key: "inr", label: "INR" }] }],
    });
    assert.equal(cards.at(-1).id, "labs");
  });
});

describe("follow-up answers", () => {
  it("walks questions and completes the block", () => {
    let form = emptyReviewForm(["Warfarin"]);
    assert.equal(
      nextFollowUpQuestion(WARFARIN_BLOCK, form.medFollowUps).id,
      "currently_taking"
    );
    form = applyFollowUpAnswer(form, "warfarin", "currently_taking", "Yes");
    assert.equal(
      nextFollowUpQuestion(WARFARIN_BLOCK, form.medFollowUps).id,
      "last_dose"
    );
    form = applyFollowUpAnswer(form, "warfarin", "last_dose", "Today");
    assert.equal(followUpBlockComplete(WARFARIN_BLOCK, form.medFollowUps), true);
    assert.equal(answeredFollowUpRows(WARFARIN_BLOCK, form.medFollowUps).length, 2);
  });

  it("skips last_dose when not currently taking", () => {
    let form = emptyReviewForm(["Warfarin"]);
    form = applyFollowUpAnswer(form, "warfarin", "currently_taking", "No");
    assert.equal(followUpBlockComplete(WARFARIN_BLOCK, form.medFollowUps), true);
  });

  it("mirrors allergy answers into per-med detail blobs", () => {
    let form = emptyReviewForm(["Amoxicillin"]);
    form = applyFollowUpAnswer(form, "Amoxicillin", "allergy_reaction", ["Hives", "Rash"]);
    assert.deepEqual(form.allergyDetailsByMed.Amoxicillin.reactions, ["Hives", "Rash"]);
    assert.deepEqual(form.allergyDetails.reactions, ["Hives", "Rash"]);
  });

  it("clears a block for re-asking", () => {
    let form = emptyReviewForm(["Warfarin"]);
    form = applyFollowUpAnswer(form, "warfarin", "currently_taking", "Yes");
    form = clearFollowUpBlockAnswers(form, WARFARIN_BLOCK);
    assert.equal(followUpBlockComplete(WARFARIN_BLOCK, form.medFollowUps), false);
  });

  it("collects answered question ids including ob_care", () => {
    let form = emptyReviewForm(["Warfarin"]);
    form = applyFollowUpAnswer(form, "warfarin", "currently_taking", "Yes");
    form = withReviewObCare(form, "Yes");
    const ids = answeredFollowUpQuestionIds(form);
    assert.ok(ids.includes("currently_taking"));
    assert.ok(ids.includes("ob_care"));
  });
});

describe("mergeExtractedIntoForm (conversational input)", () => {
  it("fills medications, age, sex, and reproductive flags", () => {
    const { form, captured } = mergeExtractedIntoForm(emptyReviewForm(), {
      medications: ["Warfarin", "Metformin"],
      age: 68,
      sex: "female",
      pregnant: false,
      breastfeeding: false,
      menopausal: true,
    });
    assert.deepEqual(form.medications, ["Warfarin", "Metformin"]);
    assert.equal(form.medsConfirmed, true);
    assert.equal(form.age, 68);
    assert.equal(form.sex, "female");
    assert.equal(form.menopausal, true);
    assert.equal(form.reproductiveDone, true);
    assert.ok(captured.length >= 3);
  });

  it("rejects sentence-like medication candidates from heuristic fallback", () => {
    const { form, captured } = mergeExtractedIntoForm(emptyReviewForm(), {
      medications: ["I'm a 68 year old man and I also take lisinopril 10mg daily", "lisinopril 10mg"],
    });
    assert.deepEqual(form.medications, ["lisinopril 10mg"]);
    assert.equal(captured.length, 1);
  });

  it("captures nothing from empty extraction", () => {
    const { form, captured } = mergeExtractedIntoForm(emptyReviewForm(), {});
    assert.equal(form.medsConfirmed, false);
    assert.deepEqual(captured, []);
  });

  it("merges labs and allergies without duplicating", () => {
    const base = { ...emptyReviewForm(), allergies: ["penicillin"], allergiesReviewed: true };
    const { form } = mergeExtractedIntoForm(base, {
      allergies: ["Penicillin", "sulfa"],
      labs: { creatinine: 1.2, egfr: null },
    });
    assert.deepEqual(form.allergies, ["penicillin", "sulfa"]);
    assert.deepEqual(form.labs, { creatinine: 1.2 });
  });
});

describe("reviewProfileFromForm", () => {
  it("builds the analysis profile shape", () => {
    let form = {
      ...emptyReviewForm(["Warfarin"]),
      medsConfirmed: true,
      age: 68,
      sex: "male",
      pregnant: false,
      breastfeeding: false,
      allergies: [{ allergy: "penicillin", input_method: "label_derived_option" }],
      allergiesReviewed: true,
      labs: { inr: 2.4 },
    };
    form = applyFollowUpAnswer(form, "warfarin", "currently_taking", "Yes");
    const profile = reviewProfileFromForm(form);
    assert.deepEqual(profile.medications, ["Warfarin"]);
    assert.equal(profile.age, 68);
    assert.equal(profile.allergies_reviewed, true);
    assert.equal(profile.labs.inr, 2.4);
    assert.equal(profile.medFollowUps.warfarin.currently_taking, "Yes");
  });
});

describe("medicationNamesFromAnalysis", () => {
  it("prefers generic names and dedupes", () => {
    const names = medicationNamesFromAnalysis({
      summary: {
        medications: [
          { raw_name: "Coumadin 5mg", generic_name: "warfarin" },
          { raw_name: "warfarin" },
          { raw_name: "metformin 500 mg", generic_name: "metformin" },
        ],
      },
    });
    assert.deepEqual(names, ["warfarin", "metformin"]);
  });

  it("returns empty for missing payloads", () => {
    assert.deepEqual(medicationNamesFromAnalysis(null), []);
    assert.deepEqual(medicationNamesFromAnalysis({}), []);
  });
});
