import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  addMedicationToForm,
  answeredFollowUpQuestionIds,
  answeredFollowUpRows,
  applyFollowUpAnswer,
  clearFollowUpBlockAnswers,
  confirmMedStrength,
  emptyReviewForm,
  applyReviewMedForm,
  applyReviewMedStrength,
  formatMedicationListSummary,
  medicationListItems,
  otherMedicationListItems,
  setReviewMedStrengthDetail,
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

describe("otherMedicationListItems", () => {
  it("excludes the new medication from the other-meds display list", () => {
    const form = {
      ...emptyReviewForm(["Lisinopril", "Metformin"]),
      newMedication: "Lisinopril",
    };
    assert.deepEqual(
      otherMedicationListItems(form).map((item) => item.name),
      ["Metformin"]
    );
    assert.deepEqual(
      medicationListItems(form).map((item) => item.name),
      ["Lisinopril", "Metformin"]
    );
  });
});

describe("visibleReviewCards", () => {
  it("starts with only the medications card", () => {
    const cards = visibleReviewCards(emptyReviewForm());
    assert.deepEqual(cards.map((c) => c.id), ["medications"]);
    assert.equal(cards[0].status, "active");
  });

  it("inserts per-medication strength cards for clinician intake before age", () => {
    let form = { ...emptyReviewForm(["Warfarin"]), medsConfirmed: true };
    assert.deepEqual(
      visibleReviewCards(form, { collectMedStrengths: true }).map((c) => c.id),
      ["medications", "strength_options_loading"]
    );
    form = setReviewMedStrengthDetail(form, "Warfarin", {
      optionsStatus: "ready",
      forms: [
        { id: "Tablet", label: "Tablet" },
        { id: "Capsule", label: "Capsule" },
      ],
      strengths: [
        { id: "5 mg", label: "5 mg" },
        { id: "10 mg", label: "10 mg" },
      ],
    });
    assert.deepEqual(
      visibleReviewCards(form, { collectMedStrengths: true }).map((c) => c.id),
      ["medications", "form:Warfarin"]
    );
    form = applyReviewMedForm(form, "Warfarin", "Tablet");
    assert.deepEqual(
      visibleReviewCards(form, { collectMedStrengths: true }).map((c) => c.id),
      ["medications", "form:Warfarin", "strength:Warfarin"]
    );
    form = confirmMedStrength(applyReviewMedStrength(form, "Warfarin", "5 mg"), "Warfarin");
    assert.deepEqual(
      visibleReviewCards(form, { collectMedStrengths: true }).map((c) => c.id),
      ["medications", "form:Warfarin", "strength:Warfarin", "age"]
    );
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

  it("skips reproductive branch for older female", () => {
    const form = {
      ...emptyReviewForm(["Warfarin"]),
      medsConfirmed: true,
      age: 80,
      sex: "female",
      reproductiveDone: true,
      pregnant: false,
      breastfeeding: false,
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

  it("shows loading placeholders for labs then follow-ups", () => {
    const form = {
      ...emptyReviewForm(["Warfarin"]),
      medsConfirmed: true,
      age: 68,
      sex: "male",
      allergiesReviewed: true,
    };
    assert.equal(
      visibleReviewCards(form, { labPanels: [], labPanelsLoading: true }).at(-1).id,
      "labs_loading",
    );
    assert.equal(
      visibleReviewCards(form, { followUpQueue: null, labPanels: [], labPanelsLoading: false }).at(-1).id,
      "followups_loading",
    );
    const cards = visibleReviewCards(form, { followUpQueue: [WARFARIN_BLOCK], labPanels: [] });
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

  it("shows labs card before follow-ups when panels exist", () => {
    const form = {
      ...emptyReviewForm(["Warfarin"]),
      medsConfirmed: true,
      age: 68,
      sex: "male",
      allergiesReviewed: true,
      labsDone: true,
      medFollowUps: { warfarin: { currently_taking: "Yes", last_dose: "Today" } },
    };
    const cards = visibleReviewCards(form, {
      followUpQueue: [WARFARIN_BLOCK],
      labPanels: [{ id: "inr", title: "Coagulation", labs: [{ key: "inr", label: "INR" }] }],
    });
    const ids = cards.map((card) => card.id);
    assert.ok(ids.includes("labs"));
    assert.ok(ids.indexOf("labs") < ids.indexOf(followUpCardKey(WARFARIN_BLOCK)));
    assert.equal(cards.at(-1).id, "submit");
  });

  it("starts lab intake after allergies when regimen labs are known", () => {
    let form = emptyReviewForm();
    form = addMedicationToForm(form, "warfarin 5 mg daily");
    form = { ...form, medsConfirmed: true, age: 68, sex: "male", allergiesReviewed: true };
    form = setReviewMedStrengthDetail(form, "warfarin", { optionsStatus: "ready", strengths: [], forms: [] });
    const cards = visibleReviewCards(form, {
      followUpQueue: [],
      labPanels: [{ id: "coagulation", title: "Coagulation", labs: [{ key: "inr", label: "INR" }] }],
      labPanelsLoading: false,
      collectMedStrengths: true,
    });
    assert.equal(cards.at(-1).id, "labs");
  });

  it("skips labs card for clinicians when no regimen labs are needed", () => {
    let form = emptyReviewForm();
    form = addMedicationToForm(form, "warfarin 5 mg daily");
    form = { ...form, medsConfirmed: true, age: 68, sex: "male", allergiesReviewed: true };
    form = setReviewMedStrengthDetail(form, "warfarin", { optionsStatus: "ready", strengths: [], forms: [] });
    const cards = visibleReviewCards(form, {
      followUpQueue: [],
      labPanels: [],
      labPanelsLoading: false,
      collectMedStrengths: true,
    });
    assert.ok(!cards.some((card) => card.id === "labs"));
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
    assert.deepEqual(form.medications, ["lisinopril"]);
    assert.equal(form.medStrengths.lisinopril, "10mg");
    assert.equal(captured.length, 1);
  });

  it("normalizes chart-style medication strings and keeps strength hints", () => {
    const { form } = mergeExtractedIntoForm(emptyReviewForm(), {
      medications: [
        "warfarin 5 mg daily",
        "aspirin 81 mg",
        "ibuprofen PRN",
        "metformin 1000 mg BID",
      ],
    });
    assert.deepEqual(form.medications, ["warfarin", "aspirin", "ibuprofen", "metformin"]);
    assert.equal(form.medStrengths.warfarin, "5mg");
    assert.equal(form.medStrengths.aspirin, "81mg");
    assert.equal(form.medStrengths.metformin, "1000mg");
    assert.equal(form.medStrengthConfirmed?.warfarin, true);
    assert.equal(form.medStrengthProvided?.warfarin, true);
    assert.equal(form.medStrengthConfirmed?.ibuprofen, undefined);
  });

  it("lists known strengths in the medication summary when requested", () => {
    let form = emptyReviewForm();
    form = addMedicationToForm(form, "warfarin 5 mg daily");
    form = addMedicationToForm(form, "ibuprofen PRN");
    assert.deepEqual(medicationListItems(form, { includeStrengths: true }), [
      { name: "warfarin", strength: "5mg" },
      { name: "ibuprofen", strength: "" },
    ]);
    assert.equal(
      formatMedicationListSummary(form, { includeStrengths: true }),
      "warfarin 5mg, ibuprofen",
    );
  });

  it("skips strength cards when chart text already includes strength", () => {
    let form = emptyReviewForm();
    for (const raw of ["warfarin 5 mg daily", "ibuprofen PRN"]) {
      form = addMedicationToForm(form, raw);
    }
    form = { ...form, medsConfirmed: true };
    form = setReviewMedStrengthDetail(form, "ibuprofen", {
      optionsStatus: "ready",
      forms: [{ id: "Tablet", label: "Tablet" }],
      strengths: [
        { id: "200mg", label: "200mg" },
        { id: "400mg", label: "400mg" },
      ],
    });
    const ids = visibleReviewCards(form, { collectMedStrengths: true }).map((card) => card.id);
    assert.ok(!ids.some((id) => id.startsWith("strength:warfarin")));
    assert.ok(ids.includes("strength:ibuprofen"));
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

  it("includes medication strengths when the strengths card is complete", () => {
    let form = {
      ...emptyReviewForm(["Metformin", "Warfarin"]),
      medsConfirmed: true,
      medStrengths: { Metformin: "500 mg", Warfarin: "5 mg" },
    };
    form = confirmMedStrength(confirmMedStrength(form, "Metformin"), "Warfarin");
    const profile = reviewProfileFromForm(form, { collectMedStrengths: true });
    assert.deepEqual(profile.medications, [
      { name: "Metformin", strength: "500 mg" },
      { name: "Warfarin", strength: "5 mg" },
    ]);
  });

  it("preserves known strengths in a draft while a new medication is incomplete", () => {
    const form = {
      ...emptyReviewForm(["Warfarin", "Atorvastatin"]),
      medsConfirmed: true,
      medStrengths: { Warfarin: "5 mg", Atorvastatin: "" },
      medStrengthConfirmed: { Warfarin: true },
    };
    const profile = reviewProfileFromForm(form, {
      collectMedStrengths: true,
      includeKnownStrengths: true,
    });
    assert.deepEqual(profile.medications, [
      { name: "Warfarin", strength: "5 mg" },
      "Atorvastatin",
    ]);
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
