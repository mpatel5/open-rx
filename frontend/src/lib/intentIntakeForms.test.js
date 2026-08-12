import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  applyMqFreeTextQuestion,
  applyMqGateAnswer,
  applyMqMedication,
  applyMqTopicChoice,
  emptyMqForm,
  mqAskPayload,
  mqFormReadyToAsk,
  visibleMqCards,
} from "./medicationQuestionForm.js";
import {
  addCostMedication,
  applyCostStrength,
  costFormReadyToSubmit,
  costProfileFromForm,
  detailFromCostplusOptions,
  emptyCostForm,
  setCostMedDetail,
  visibleCostCards,
} from "./costIntakeForm.js";
import {
  applySeMedication,
  applySeSymptom,
  applySeSymptomOther,
  applySeTiming,
  emptySeForm,
  seAskPayload,
  seFormReadyToAsk,
  visibleSeCards,
} from "./sideEffectForm.js";
import {
  emptyReviewForm,
  reviewProfileFromForm,
  visibleReviewCards,
} from "./reviewIntakeForm.js";

describe("medicationQuestionForm", () => {
  it("grows medication → question → ask", () => {
    let form = emptyMqForm();
    const initial = visibleMqCards(form);
    assert.deepEqual(initial.map((c) => c.id), ["medication", "question", "ask"]);
    assert.equal(initial[0].status, "active");
    assert.equal(initial[1].status, "pending");
    form = applyMqMedication(form, "atorvastatin");
    assert.equal(visibleMqCards(form).find((c) => c.status === "active")?.id, "question");
    form = applyMqTopicChoice(form, {
      id: "why_prescribed",
      label: "Why was I prescribed this?",
      category: "indication",
    });
    assert.equal(mqFormReadyToAsk(form), true);
    assert.equal(visibleMqCards(form).at(-1).id, "ask");
    const payload = mqAskPayload(form);
    assert.equal(payload.medication, "atorvastatin");
    assert.ok(payload.question.includes("atorvastatin") || payload.question.length > 0);
  });

  it("asks for other medication on interaction free-text questions", () => {
    let form = applyMqMedication(emptyMqForm(), "warfarin");
    form = applyMqFreeTextQuestion(form, "Can I take this with another medicine?");
    const cards = visibleMqCards(form);
    assert.ok(cards.some((c) => c.id === "gate:other_medication" && c.status === "active"));
    form = applyMqGateAnswer(form, "other_medication", "ibuprofen", "ibuprofen");
    assert.equal(mqFormReadyToAsk(form), true);
  });
});

describe("sideEffectForm", () => {
  it("requires medication, symptom, and timing", () => {
    let form = emptySeForm();
    assert.deepEqual(visibleSeCards(form).map((c) => c.id), ["medication"]);
    form = applySeMedication(form, "metformin");
    assert.equal(visibleSeCards(form).at(-1).id, "symptom");
    form = applySeSymptom(form, { id: "nausea", label: "Nausea" });
    assert.equal(visibleSeCards(form).at(-1).id, "timing");
    form = applySeTiming(form, { id: "today", label: "Today" });
    assert.equal(seFormReadyToAsk(form), true);
    const payload = seAskPayload(form);
    assert.match(payload.question, /metformin/i);
    assert.match(payload.question, /nausea/i);
  });

  it("collects free-text other symptom", () => {
    let form = applySeMedication(emptySeForm(), "lisinopril");
    form = applySeSymptom(form, { id: "other", label: "Something else…", freeText: true });
    assert.equal(seFormReadyToAsk(form), false);
    form = applySeSymptomOther(form, "dry cough");
    form = applySeTiming(form, { id: "this_week", label: "This week" });
    assert.match(seAskPayload(form).question, /dry cough/);
  });

  it("shows after card once answered", () => {
    let form = applySeMedication(emptySeForm(), "metformin");
    form = applySeSymptom(form, { id: "nausea", label: "Nausea" });
    form = applySeTiming(form, { id: "today", label: "Today" });
    assert.equal(visibleSeCards(form, { answered: true }).at(-1).id, "after");
  });
});

describe("costIntakeForm", () => {
  it("requires at least one confirmed medication", () => {
    let form = emptyCostForm();
    assert.equal(visibleCostCards(form).at(-1).id, "medications");
    form = addCostMedication(form, "atorvastatin");
    form = setCostMedDetail(
      { ...form, medsConfirmed: true },
      "atorvastatin",
      { optionsStatus: "empty", skipped: true, strengths: [], packs: [] },
    );
    assert.equal(costFormReadyToSubmit(form), true);
    assert.equal(visibleCostCards(form).at(-1).id, "submit");
    assert.equal(visibleCostCards(form, { answered: true }).at(-1).id, "submit");
  });

  it("asks strength when multiple strengths are available", () => {
    let form = addCostMedication(emptyCostForm(), "atorvastatin");
    form = {
      ...form,
      medsConfirmed: true,
      details: {
        atorvastatin: {
          optionsStatus: "ready",
          strengths: [
            { id: "10mg", label: "10mg" },
            { id: "20mg", label: "20mg" },
          ],
          packs: [],
        },
      },
    };
    assert.equal(visibleCostCards(form).at(-1).id, "strength:atorvastatin");
    assert.equal(costFormReadyToSubmit(form), false);
    form = applyCostStrength(form, "atorvastatin", "20mg");
    form = setCostMedDetail(form, "atorvastatin", {
      packs: [{ id: "a", label: "1000 ea", pack_size: 1000, strength: "20mg" }],
      pack_size: 1000,
    });
    assert.equal(costFormReadyToSubmit(form), true);
    assert.deepEqual(costProfileFromForm(form).medications, [
      { name: "atorvastatin", strength: "20mg", pack_size: 1000 },
    ]);
  });

  it("auto-completes single strength and pack from options", () => {
    const detail = detailFromCostplusOptions({
      forms: [{ id: "Tablet", label: "Tablet", pack_count: 1 }],
      strengths: [{ id: "20mg", label: "20mg", pack_count: 1 }],
      packs: [{ id: "sku", label: "1000 ea", pack_size: 1000, strength: "20mg", form: "Tablet" }],
      auto_form: "Tablet",
      auto_strength: "20mg",
      auto_pack: { pack_size: 1000, strength: "20mg", form: "Tablet" },
    });
    assert.equal(detail.form, "Tablet");
    assert.equal(detail.strength, "20mg");
    assert.equal(detail.pack_size, 1000);
    let form = addCostMedication(emptyCostForm(), "atorvastatin");
    form = { ...form, medsConfirmed: true, details: { atorvastatin: detail } };
    assert.equal(costFormReadyToSubmit(form), true);
    assert.equal(visibleCostCards(form).at(-1).id, "submit");
  });
});

describe("new_med review form mode", () => {
  it("starts with new medication card and allows empty other list", () => {
    let form = emptyReviewForm([], {});
    assert.equal(visibleReviewCards(form, { mode: "new_med" }).at(-1).id, "new_medication");
    form = {
      ...form,
      newMedication: "apixaban",
      newMedConfirmed: true,
    };
    assert.equal(visibleReviewCards(form, { mode: "new_med" }).at(-1).id, "medications");
    form = { ...form, medsConfirmed: true };
    assert.equal(visibleReviewCards(form, { mode: "new_med" }).at(-1).id, "age");
    const profile = reviewProfileFromForm({
      ...form,
      age: 70,
      sex: "male",
      allergiesReviewed: true,
    });
    assert.equal(profile.newMedication, "apixaban");
    assert.deepEqual(profile.medications, ["apixaban"]);
  });
});
