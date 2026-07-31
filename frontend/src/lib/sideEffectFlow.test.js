import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  SIDE_EFFECT_AFTER_OPTIONS,
  SIDE_EFFECT_CHIP_STEPS,
  SIDE_EFFECT_OTHER_OPTION,
  SIDE_EFFECT_QUESTION_ID,
  SIDE_EFFECT_TIMING_OPTIONS,
  buildSideEffectIntakePhases,
  buildSideEffectQuestion,
  sideEffectPhaseIdForGatherStep,
  sideEffectSymptomPhrase,
  sideEffectTimingPhrase,
  mergeSideEffectSymptomOptions,
} from "./sideEffectFlow.js";

describe("sideEffectFlow", () => {
  it("exposes a free-text other symptom option", () => {
    assert.equal(SIDE_EFFECT_OTHER_OPTION.id, "other");
    assert.ok(SIDE_EFFECT_OTHER_OPTION.freeText);
    assert.match(SIDE_EFFECT_OTHER_OPTION.label, /something else/i);
  });

  it("exposes timing chips for today / this week / longer / not sure", () => {
    assert.deepEqual(
      SIDE_EFFECT_TIMING_OPTIONS.map((item) => item.id),
      ["today", "this_week", "longer", "not_sure"]
    );
  });

  it("exposes post-answer chips for another side effect or full review", () => {
    assert.deepEqual(
      SIDE_EFFECT_AFTER_OPTIONS.map((item) => item.id),
      ["another", "review_all"]
    );
  });

  it("builds a grounded experiential question with side-effect wording", () => {
    const question = buildSideEffectQuestion({
      medication: "lisinopril",
      symptom: { id: "dizziness", label: "Dizziness" },
      timing: { id: "this_week", label: "This week" },
    });
    assert.match(question, /lisinopril/i);
    assert.match(question, /dizziness/i);
    assert.match(question, /this week/i);
    assert.match(question, /side effect/i);
    assert.match(question, /pharmacist or doctor/i);
    assert.equal(SIDE_EFFECT_QUESTION_ID, "experiencing_side_effect");
  });

  it("uses free-text other symptom without inventing a diagnosis", () => {
    const question = buildSideEffectQuestion({
      medication: "atorvastatin",
      symptom: { id: "other", freeText: true },
      timing: { id: "today", label: "Today" },
      otherText: "strange muscle aches",
    });
    assert.match(question, /strange muscle aches/i);
    assert.doesNotMatch(question, /\bdiagnos/i);
    assert.doesNotMatch(question, /\byou have\b/i);
    assert.doesNotMatch(question, /\bcaused by\b/i);
  });

  it("maps symptom and timing phrases for chips and free text", () => {
    assert.equal(
      sideEffectSymptomPhrase({ id: "cough", label: "Cough" }),
      "cough"
    );
    assert.equal(sideEffectSymptomPhrase({ id: "other", freeText: true }, "dry mouth"), "dry mouth");
    assert.equal(sideEffectTimingPhrase({ id: "longer" }), "more than a week ago");
    assert.equal(sideEffectTimingPhrase({ id: "not_sure" }), "I'm not sure when it started");
  });

  it("defines progress phases and gather-step mapping", () => {
    assert.deepEqual(
      buildSideEffectIntakePhases().map((p) => p.id),
      ["medication", "symptom", "timing", "answer"]
    );
    assert.equal(sideEffectPhaseIdForGatherStep("se_answering"), "answer");
    assert.equal(sideEffectPhaseIdForGatherStep("form_intake"), null);
    assert.ok(SIDE_EFFECT_CHIP_STEPS.has("se_answering"));
  });

  it("merges fetched MedlinePlus symptoms with Something else", () => {
    const merged = mergeSideEffectSymptomOptions([
      { id: "cough", label: "Cough" },
      { id: "dizziness", label: "Dizziness" },
    ]);
    assert.deepEqual(merged.map((item) => item.id), ["cough", "dizziness", "other"]);
  });

  it("returns only Something else when MedlinePlus is empty", () => {
    const merged = mergeSideEffectSymptomOptions([]);
    assert.deepEqual(merged.map((item) => item.id), ["other"]);
  });
});
