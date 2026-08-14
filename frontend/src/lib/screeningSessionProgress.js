/**
 * Progress for the Medication Abuse Alert / screening popup.
 * Uses a high-water floor so TAPS branching never moves the bar backward.
 * Shows percentage only; while questions are in flight, include a short note
 * that TAPS follow-ups can add more questions.
 */
export function screeningSessionProgress({
  sexGateResolved = false,
  confirmSubmit = false,
  completed = false,
  answeredCount = 0,
  pendingCount = 0,
  visibleTotal = 0,
  progressFloor = 0,
} = {}) {
  const floor = Math.max(0, Number(progressFloor) || 0);
  let percent = floor;
  let detail = null;

  if (completed) {
    percent = 100;
  } else if (!sexGateResolved) {
    percent = Math.max(floor, 4);
  } else if (confirmSubmit) {
    percent = Math.max(floor, 96);
  } else {
    const answered = Math.max(0, Number(answeredCount) || 0);
    const pending = Math.max(0, Number(pendingCount) || 0);
    const total = Math.max(Number(visibleTotal) || 0, answered + pending, 1);
    const ratio = Math.min(1, answered / total);
    const raw = Math.round(8 + ratio * 84); // 8–92 while answering
    percent = Math.max(floor, Math.min(92, raw));
    detail = "More questions may appear based on your answers (TAPS follow-ups).";
  }

  percent = Math.max(0, Math.min(100, percent));
  return {
    percent,
    phaseLabel: `${percent}%`,
    detail,
  };
}
