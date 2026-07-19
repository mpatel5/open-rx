import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  COMPOSER_CHIP_STEPS,
  MED_FOLLOWUP_CHIP_QUESTION_IDS,
  isMedFollowUpChipQuestion,
  isPatientComposerLocked,
} from "./patientComposerLock.js";

describe("isPatientComposerLocked", () => {
  it("locks welcome intent chips (no gatherStep)", () => {
    assert.equal(isPatientComposerLocked({}), true);
    assert.equal(isPatientComposerLocked({ gatherStep: null, helpIntent: null }), true);
  });

  it("unlocks age and medication search steps", () => {
    assert.equal(isPatientComposerLocked({ gatherStep: "age", helpIntent: "review_all" }), false);
    assert.equal(isPatientComposerLocked({ gatherStep: "intent", helpIntent: "review_all" }), false);
    assert.equal(isPatientComposerLocked({ gatherStep: "mq_medication", helpIntent: "questions" }), false);
    assert.equal(isPatientComposerLocked({ gatherStep: "allergy_other", helpIntent: "review_all" }), false);
  });

  it("locks every demographic / allergy / labs / confirm chip step", () => {
    for (const step of COMPOSER_CHIP_STEPS) {
      assert.equal(
        isPatientComposerLocked({ gatherStep: step, helpIntent: "review_all" }),
        true,
        `expected locked: ${step}`
      );
    }
  });

  it("locks med_followup for all documented chip question ids", () => {
    for (const id of MED_FOLLOWUP_CHIP_QUESTION_IDS) {
      assert.equal(isMedFollowUpChipQuestion(id), true);
      assert.equal(
        isPatientComposerLocked({
          gatherStep: "med_followup",
          helpIntent: "review_all",
          followUpNeedsOtherText: false,
        }),
        true,
        `expected locked follow-up: ${id}`
      );
    }
  });

  it("locks start_date even when Pick an exact date calendar is active", () => {
    assert.equal(
      isPatientComposerLocked({
        gatherStep: "med_followup",
        helpIntent: "review_all",
        followUpNeedsOtherText: false,
      }),
      true
    );
  });

  it("unlocks free-text Other reaction / indication on med_followup", () => {
    assert.equal(
      isPatientComposerLocked({
        gatherStep: "med_followup",
        helpIntent: "review_all",
        followUpNeedsOtherText: true,
      }),
      false
    );
  });

  it("locks mq_gate option chips but unlocks freeText gates", () => {
    assert.equal(
      isPatientComposerLocked({
        gatherStep: "mq_gate",
        helpIntent: "questions",
        mqGate: { freeText: false },
      }),
      true
    );
    assert.equal(
      isPatientComposerLocked({
        gatherStep: "mq_gate",
        helpIntent: "questions",
        mqGate: { freeText: true },
      }),
      false
    );
  });

  it("unlocks after analysis for typed follow-ups", () => {
    assert.equal(
      isPatientComposerLocked({
        gatherStep: null,
        helpIntent: "review_all",
        latestAnalysis: { summary: "ok" },
      }),
      false
    );
  });

  it("locks while busy even after analysis", () => {
    assert.equal(
      isPatientComposerLocked({
        busy: true,
        latestAnalysis: { summary: "ok" },
      }),
      true
    );
  });

  it("locks side-effect chip steps but unlocks free-text other symptom", () => {
    assert.equal(
      isPatientComposerLocked({ gatherStep: "se_symptom", helpIntent: "side_effect" }),
      true
    );
    assert.equal(
      isPatientComposerLocked({ gatherStep: "se_timing", helpIntent: "side_effect" }),
      true
    );
    assert.equal(
      isPatientComposerLocked({ gatherStep: "se_after", helpIntent: "side_effect" }),
      true
    );
    assert.equal(
      isPatientComposerLocked({ gatherStep: "se_answering", helpIntent: "side_effect" }),
      true
    );
    assert.equal(
      isPatientComposerLocked({ gatherStep: "se_symptom_other", helpIntent: "side_effect" }),
      false
    );
    assert.ok(COMPOSER_CHIP_STEPS.has("se_symptom"));
    assert.ok(COMPOSER_CHIP_STEPS.has("se_timing"));
  });

  it("unlocks se_medication and nm_medication search steps", () => {
    assert.equal(
      isPatientComposerLocked({ gatherStep: "se_medication", helpIntent: "side_effect" }),
      false
    );
    assert.equal(
      isPatientComposerLocked({ gatherStep: "nm_medication", helpIntent: "new_med" }),
      false
    );
  });
});
