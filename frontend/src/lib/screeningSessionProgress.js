/**
 * Progress for the Medication Abuse Alert / screening popup.
 * Uses a high-water floor so TAPS branching never moves the bar backward.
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
  if (completed) {
    return {
      percent: 100,
      phaseLabel: "Complete",
      detail: "Screening complete",
    };
  }
  if (!sexGateResolved) {
    return {
      percent: Math.max(floor, 4),
      phaseLabel: "Getting started",
      detail: "One detail before you begin",
    };
  }
  if (confirmSubmit) {
    return {
      percent: Math.max(floor, 96),
      phaseLabel: "Almost done",
      detail: "Ready to submit",
    };
  }

  const answered = Math.max(0, Number(answeredCount) || 0);
  const pending = Math.max(0, Number(pendingCount) || 0);
  const total = Math.max(Number(visibleTotal) || 0, answered + pending, 1);
  const ratio = Math.min(1, answered / total);
  const raw = Math.round(8 + ratio * 84); // 8–92 while answering
  const percent = Math.max(floor, Math.min(92, raw));
  const phaseLabel = pending > 0
    ? `${pending} left`
    : (answered > 0 ? `${answered} answered` : "In progress");
  return {
    percent,
    phaseLabel,
    detail: answered > 0 && pending > 0
      ? `${answered} answered · ${pending} left`
      : null,
  };
}
