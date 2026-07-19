/**
 * Patient intake progress for finite conversational flows.
 *
 * Structured medication review uses fixed major phases (optional branches are
 * reserved, then skipped forward). Open-ended medication Q&A only surfaces
 * progress while MIP gates are active — never a false finite total for free-form chat.
 *
 * Locked gather order:
 * medications → age → sex → reproductive → ob_care (if pregnant or
 * breastfeeding) → allergies (chips) → per-med follow-ups (incl. allergy
 * deep-dive) → labs → confirm → review
 */

import { requiredGatesForMedicationQuestion } from "./medicationQuestion.js";

function countFollowUpQuestions(queue) {
  return (queue || []).reduce((sum, item) => sum + (item?.questions?.length || 0), 0);
}

function answeredFollowUpCount(queue, medIndex, questionIndex) {
  let answered = 0;
  for (let i = 0; i < (queue || []).length; i += 1) {
    const questions = queue[i]?.questions || [];
    if (i < medIndex) {
      answered += questions.length;
    } else if (i === medIndex) {
      answered += Math.max(0, questionIndex);
    }
  }
  return answered;
}

/**
 * Build ordered major phases for a structured (non–med-Q&A) intake.
 * Optional branches stay reserved until skipped so progress only jumps forward.
 */
export function buildStructuredIntakePhases({ gatherStep, profile } = {}) {
  const phases = [
    { id: "medications", label: "Medications" },
    { id: "age", label: "Age" },
    { id: "sex", label: "Sex" },
  ];

  if (
    profile?.sex === "female"
    || gatherStep === "reproductive"
    || gatherStep === "ob_care"
  ) {
    phases.push({ id: "reproductive", label: "About you" });
  }

  phases.push(
    { id: "allergies", label: "Allergies" },
    { id: "followups", label: "A few more questions" },
    { id: "labs", label: "Labs" },
    { id: "confirm", label: "Confirm" },
    { id: "reviewing", label: "Review" },
  );

  return phases;
}

function phaseIdForGatherStep(gatherStep) {
  if (gatherStep === "intent") return "medications";
  if (gatherStep === "age") return "age";
  if (gatherStep === "sex") return "sex";
  if (gatherStep === "reproductive" || gatherStep === "ob_care") return "reproductive";
  if (gatherStep === "allergies" || gatherStep === "allergy_other" || gatherStep === "allergy_list_pick") {
    return "allergies";
  }
  if (gatherStep === "med_followup") return "followups";
  if (gatherStep === "labs" || gatherStep === "lab_enter") return "labs";
  if (gatherStep === "confirm") return "confirm";
  if (gatherStep === "reviewing") return "reviewing";
  return null;
}

function phaseFraction({
  phaseId,
  gatherStep,
  followUpQueue,
  followUpMedIndex,
  followUpQuestionIndex,
}) {
  if (phaseId === "labs") {
    if (gatherStep === "lab_enter") return 0.5;
    return 0;
  }
  if (phaseId === "followups") {
    const total = countFollowUpQuestions(followUpQueue);
    if (!total) return 0;
    return answeredFollowUpCount(followUpQueue, followUpMedIndex, followUpQuestionIndex) / total;
  }
  return 0;
}

/**
 * @returns {{
 *   visible: boolean,
 *   mode: "structured" | "medication_qa_gate" | null,
 *   label: string,
 *   current: number,
 *   total: number,
 *   percent: number,
 *   detail: string | null,
 * } | null}
 */
export function computePatientIntakeProgress({
  helpIntent = null,
  gatherStep = null,
  profile = {},
  followUpQueue = [],
  followUpMedIndex = 0,
  followUpQuestionIndex = 0,
  mqMedication = null,
  mqQuestion = "",
  mqQuestionId = null,
  mqFacts = {},
  mqGate = null,
} = {}) {
  if (!gatherStep) return null;

  if (helpIntent === "questions") {
    return computeMedicationQaGateProgress({
      gatherStep,
      mqMedication,
      mqQuestion,
      mqQuestionId,
      mqFacts,
      mqGate,
    });
  }

  // Structured intake: full review and other non–open-ended intents.
  const phaseId = phaseIdForGatherStep(gatherStep);
  if (!phaseId) return null;

  const phases = buildStructuredIntakePhases({ gatherStep, profile });
  const index = phases.findIndex((phase) => phase.id === phaseId);
  if (index < 0) return null;

  const total = phases.length;
  const current = Math.min(index + 1, total);
  const phase = phases[index];
  const fraction = phaseId === "reviewing"
    ? 1
    : phaseFraction({
      phaseId,
      gatherStep,
      followUpQueue,
      followUpMedIndex,
      followUpQuestionIndex,
    });
  // Fill the current phase slot; reviewing lands at 100%.
  const rawPercent = phaseId === "reviewing"
    ? 100
    : ((index + fraction) / total) * 100;
  const percent = Math.round(Math.max(0, Math.min(100, rawPercent)));

  let detail = null;
  if (phaseId === "followups") {
    const totalQs = countFollowUpQuestions(followUpQueue);
    if (totalQs > 0) {
      const answered = answeredFollowUpCount(
        followUpQueue,
        followUpMedIndex,
        followUpQuestionIndex
      );
      detail = `Question ${Math.min(answered + 1, totalQs)} of ${totalQs}`;
    }
  }

  return {
    visible: true,
    mode: "structured",
    label: phase.label,
    current,
    total,
    percent,
    detail,
  };
}

export function computeMedicationQaGateProgress({
  gatherStep,
  mqMedication,
  mqQuestion,
  mqQuestionId,
  mqFacts = {},
  mqGate = null,
} = {}) {
  if (gatherStep !== "mq_gate" || !mqGate || !mqMedication) return null;

  const allGates = requiredGatesForMedicationQuestion({
    medication: mqMedication,
    questionText: mqQuestion,
    questionId: mqQuestionId,
    facts: {},
  });
  if (!allGates.length) return null;

  const answered = allGates.filter((gate) => {
    const value = mqFacts?.[gate.id];
    return value !== undefined && value !== "";
  }).length;
  const total = allGates.length;
  const current = Math.min(answered + 1, total);
  const percent = Math.round(((current - 1) / total) * 100);

  return {
    visible: true,
    mode: "medication_qa_gate",
    label: "A few details first",
    current,
    total,
    percent: Math.max(0, Math.min(100, percent)),
    detail: null,
  };
}
