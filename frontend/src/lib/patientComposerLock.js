/**
 * Patient composer lock — chip-only steps must disable typing and Send.
 *
 * Locked gatherSteps (and welcome intents):
 *   null (intent chips), sex, reproductive, ob_care, allergies, allergy_list_pick,
 *   labs, lab_enter, confirm, reviewing, mq_answering, mq_gate (option chips),
 *   med_followup (all adaptive follow-ups: allergy reaction/timing/emergency,
 *   currently taking, start_date chips, duration, etc.),
 *   se_symptom / se_timing / se_answering / se_after (side-effect chips)
 *
 * Typing allowed:
 *   age, intent/mq_medication/se_medication/nm_medication (med search),
 *   allergy_other (search),
 *   med_followup + followUpNeedsOtherText (free-text reaction / indication Other),
 *   se_symptom_other (free-text “Something else…” symptom),
 *   mq_question, mq_gate.freeText, post-analysis Q&A
 *
 * Exact dates use a separate <input type="date"> — composer stays locked.
 */

import { SIDE_EFFECT_CHIP_STEPS } from "./sideEffectFlow.js";

/** Steps answered only via option chips (composer locked). */
export const COMPOSER_CHIP_STEPS = new Set([
  "sex",
  "reproductive",
  "ob_care",
  "allergies",
  "allergy_list_pick",
  "labs",
  "confirm",
  ...SIDE_EFFECT_CHIP_STEPS,
]);

/** Adaptive follow-up question ids that are chip-driven (composer locked). */
export const MED_FOLLOWUP_CHIP_QUESTION_IDS = new Set([
  "currently_taking",
  "last_dose",
  "prescriber",
  "ob_care",
  "liver_labs_discussed",
  "lactation_discussed",
  "allergy_reaction",
  "allergy_timing",
  "allergy_emergency",
  "allergy_when",
  "allergy_rechallenge",
  "allergy_clinician_aware",
  "start_date",
  "duration",
  "indication",
  "kidney_labs_discussed",
]);

/**
 * @param {object} args
 * @param {boolean} [args.busy]
 * @param {string|null} [args.gatherStep]
 * @param {string|null} [args.helpIntent]
 * @param {object|null} [args.latestAnalysis]
 * @param {{ freeText?: boolean }|null} [args.mqGate]
 * @param {boolean} [args.followUpNeedsOtherText] free-text "Other" reaction / indication
 */
export function isPatientComposerLocked({
  busy = false,
  gatherStep = null,
  helpIntent = null,
  latestAnalysis = null,
  mqGate = null,
  followUpNeedsOtherText = false,
} = {}) {
  if (busy) return true;

  // After a review, allow typed follow-up questions (unless busy above).
  if (latestAnalysis) return false;

  // Welcome screen: intent chips only — no free typing past the chips.
  if (!gatherStep && !helpIntent) return true;

  if (
    gatherStep === "lab_enter"
    || gatherStep === "reviewing"
    || gatherStep === "mq_answering"
    || gatherStep === "se_answering"
  ) {
    return true;
  }

  if (gatherStep === "mq_gate" && !mqGate?.freeText) return true;

  if (COMPOSER_CHIP_STEPS.has(gatherStep)) return true;

  // All med follow-ups are chip/calendar driven except free-text Other.
  // Do not rely on question.options being present — allergy reaction chips
  // may be sourced from recommendAllergyReactionOptions while options lag.
  if (gatherStep === "med_followup" && !followUpNeedsOtherText) {
    return true;
  }

  return false;
}

/** True when a follow-up question id is expected to show option chips. */
export function isMedFollowUpChipQuestion(questionId) {
  return MED_FOLLOWUP_CHIP_QUESTION_IDS.has(questionId);
}
