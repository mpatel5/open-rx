/**
 * TAPS-in-intake helpers: eligibility heuristic, card keys, and result attachment.
 *
 * Medication tokens mirror the production CNS fall-risk infer graph so the take
 * can unlock optional TAPS before analyze runs. Tokens never create a TAPS score.
 */

export const TAPS_INSTRUMENT_ID = "inst_nida_taps_v1";

/** Offer-context tokens aligned with clinical_infer_v1 CNS depressant pattern. */
export const TAPS_MEDICATION_SAFETY_TOKENS = [
  "benzodiazepine",
  "diazepam",
  "lorazepam",
  "alprazolam",
  "clonazepam",
  "zolpidem",
  "zaleplon",
  "eszopiclone",
  "opioid",
  "oxycodone",
  "hydrocodone",
  "morphine",
  "gabapentin",
  "pregabalin",
  "cyclobenzaprine",
  "muscle relaxant",
  "fentanyl",
  "tramadol",
  "codeine",
  "hydromorphone",
  "methadone",
  "buprenorphine",
  "carisoprodol",
  "metaxalone",
  "tizanidine",
  "baclofen",
];

export const TAPS_INTAKE_MIN_SAFETY_MATCHES = 2;

export function emptyTapsIntakeState() {
  return {
    tapsStatus: "idle",
    // false = skip TAPS cards; null = eligibility check in flight (loading card)
    tapsEligibility: false,
    tapsSessionId: null,
    tapsOwnerToken: null,
    tapsCurrentItems: [],
    tapsAnsweredRows: [],
    tapsPendingCount: 0,
    tapsVisibleTotal: 0,
    tapsReadyToComplete: false,
    tapsResult: null,
    tapsError: null,
  };
}

export function medicationNamesForTaps(medications = []) {
  return (medications || [])
    .map((item) => {
      if (typeof item === "string") return item;
      return item?.name || item?.raw_name || item?.generic_name || "";
    })
    .map((name) => String(name || "").trim())
    .filter(Boolean);
}

export function countMedicationSafetyMatches(medications = []) {
  const names = medicationNamesForTaps(medications).map((name) => name.toLowerCase());
  let count = 0;
  for (const name of names) {
    if (TAPS_MEDICATION_SAFETY_TOKENS.some((token) => name.includes(token))) {
      count += 1;
    }
  }
  return count;
}

/**
 * Client-side offer context for the take (not a clinical finding / TAPS score).
 */
export function medicationSafetyContextForTaps(medications = []) {
  return countMedicationSafetyMatches(medications) >= TAPS_INTAKE_MIN_SAFETY_MATCHES;
}

export function tapsIntroCardId() {
  return "taps_intro";
}

export function tapsScreeningCardId() {
  return "taps_screening";
}

export function tapsQuestionCardKey(questionId) {
  return `taps:${questionId}`;
}

export function tapsQuestionIdFromCard(cardId) {
  const id = String(cardId || "");
  if (!id.startsWith("taps:")) return null;
  return id.slice("taps:".length) || null;
}

export function tapsIntakeTerminal(status) {
  return status === "completed" || status === "declined" || status === "skipped";
}

export function tapsAnswerLabel(question, value) {
  const options = question?.answer_options || question?.options || [];
  const match = options.find((option) => {
    const optionValue = option?.value ?? option?.id;
    return String(optionValue) === String(value);
  });
  if (match) return match.label || match.value || String(value);
  if (value && typeof value === "object") {
    return value.label || value.id || value.value || String(value);
  }
  if (value == null || value === "") return "Skipped";
  return String(value);
}

/** Free-text / comments items (e.g. TAPS-2 “what other drugs”). */
export function isTapsTextQuestion(question) {
  if (!question || typeof question !== "object") return false;
  const inputType = String(
    question.presentation?.input_type
    || question.input_type
    || question.type
    || "",
  ).toLowerCase();
  if (inputType === "text" || inputType === "textarea" || inputType === "free_text") {
    return true;
  }
  const options = question.answer_options || question.options || [];
  return Array.isArray(options) && options.length === 0 && Boolean(question.question_id || question.id);
}

export function appendTapsAnswerRow(rows, question, value) {
  const questionId = question?.question_id || question?.id;
  if (!questionId) return rows || [];
  const nextRow = {
    questionId: String(questionId),
    prompt: question.prompt || question.text || "Screening question",
    value,
    display: tapsAnswerLabel(question, value),
  };
  const prior = (rows || []).filter((row) => row.questionId !== nextRow.questionId);
  return [...prior, nextRow];
}

export function tapsProgressFromForm(form = {}) {
  const answered = (form.tapsAnsweredRows || []).length;
  const pending = Math.max(0, Number(form.tapsPendingCount) || 0);
  const visibleTotal = Math.max(
    Number(form.tapsVisibleTotal) || 0,
    answered + pending,
  );
  const total = Math.max(visibleTotal, answered + pending, answered > 0 ? answered : 0);
  return {
    answered,
    pending,
    total,
    remaining: pending,
  };
}

/** Progress bar percent while TAPS is the active step (88–96 before submit).
 * Uses answered-count bumps only so branching (growing totals) never moves the bar backward.
 */
export function tapsIntakeProgressPercent(form = {}) {
  const status = form.tapsStatus || "";
  if (status === "completed") return 96;
  if (status === "skipped" || status === "declined") return 96;
  if (status === "offered" || status === "idle" || status === "") return 88;
  const answered = (form.tapsAnsweredRows || []).length;
  // Soft curve: first answers move more, later ones less; never depends on pending total.
  const bump = Math.min(7, Math.round(Math.sqrt(answered) * 2.2));
  return Math.min(95, 88 + bump);
}

export function tapsIntakeProgressLabel(form = {}) {
  const status = form.tapsStatus || "idle";
  if (status === "completed") return "Optional screening complete";
  if (status === "skipped" || status === "declined") return "Optional screening skipped";
  if (status === "offered" || status === "idle") return "Optional screening";
  const { answered, pending } = tapsProgressFromForm(form);
  if (answered > 0 && pending > 0) {
    return `Optional screening · ${pending} left`;
  }
  if (answered > 0) {
    return `Optional screening · ${answered} answered`;
  }
  if (pending > 0) {
    return `Optional screening · ${pending} left`;
  }
  return "Optional screening";
}

/**
 * High-water progress percent so the intake bar never jumps backward during TAPS branching.
 */
export function tapsMonotonicProgressPercent(form = {}, previousFloor = 0) {
  const next = tapsIntakeProgressPercent(form);
  const floor = Math.max(0, Number(previousFloor) || 0);
  if ((form.tapsStatus || "") === "offered" && floor > 88) {
    // Editing restarts screening — allow reset to the TAPS band floor.
    return 88;
  }
  return Math.max(floor, next);
}

export function tapsProgressMetaFromNext(next = {}, answeredCount = 0) {
  const pending = Math.max(0, Number(next?.pending_count) || (next?.items || []).length || 0);
  const visibleIds = next?.visible_question_ids || [];
  const visibleTotal = Math.max(
    Array.isArray(visibleIds) ? visibleIds.length : 0,
    answeredCount + pending,
  );
  return {
    tapsPendingCount: pending,
    tapsVisibleTotal: visibleTotal,
  };
}

/**
 * Merge a completed intake TAPS result into the analysis payload for display.
 * Skipped/declined marks intake as handled so the post-review Start card stays hidden.
 */
export function attachTapsIntakeToAnalysis(analysis, tapsState = {}) {
  if (!analysis || typeof analysis !== "object") return analysis;
  const status = tapsState.tapsStatus || "idle";
  const result = tapsState.tapsResult || null;
  const handled = tapsIntakeTerminal(status);
  if (!handled && !result) return analysis;

  const next = { ...analysis, result: { ...(analysis.result || {}) } };
  const substance = {
    ...(next.result.substance_related_risk_report || {}),
  };
  const patientReport = {
    ...(next.result.patient_report || {}),
  };
  const patientSubstance = {
    ...(patientReport.substance_related_risk || {}),
  };

  const existingResults = [
    ...(substance.screening_results || []),
    ...(patientSubstance.screening_results || []),
  ];
  const screeningResults = result
    ? [
      result,
      ...existingResults.filter(
        (entry) => entry?.session_id !== result.session_id
          && entry?.instrument_id !== result.instrument_id,
      ),
    ]
    : existingResults;

  const hideStart = handled;
  substance.screening_results = screeningResults;
  substance.intake_taps_handled = hideStart;
  if (hideStart) {
    substance.optional_screening_available = Boolean(result);
    substance.screening_options = (substance.screening_options || []).map((option) => {
      if ((option.instrument_id || option.tool_id) !== TAPS_INSTRUMENT_ID) return option;
      return {
        ...option,
        offered: false,
        optional_screening_available: false,
        declined_current_context: status === "declined" || status === "skipped",
        intake_completed: status === "completed",
      };
    });
  }

  patientSubstance.screening_results = screeningResults;
  patientSubstance.intake_taps_handled = hideStart;
  if (hideStart) {
    patientSubstance.optional_screening_available = Boolean(result);
    patientSubstance.additional_tools = (patientSubstance.additional_tools || []).map((tool) => {
      if ((tool.instrument_id || tool.tool_id) !== TAPS_INSTRUMENT_ID) return tool;
      return {
        ...tool,
        offered: false,
        optional_screening_available: false,
        declined_current_context: status === "declined" || status === "skipped",
      };
    });
  }

  patientReport.substance_related_risk = patientSubstance;
  next.result.substance_related_risk_report = substance;
  next.result.patient_report = patientReport;
  return next;
}
