import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { readFileSync } from "node:fs";
import { screeningSessionProgress } from "./screeningSessionProgress.js";

describe("screeningSessionProgress", () => {
  it("starts with a low percentage before sex gate", () => {
    const progress = screeningSessionProgress({ sexGateResolved: false });
    assert.equal(progress.percent, 4);
    assert.equal(progress.phaseLabel, "4%");
    assert.equal(progress.detail, null);
  });

  it("advances with answers and never drops below floor when totals grow", () => {
    const early = screeningSessionProgress({
      sexGateResolved: true,
      answeredCount: 2,
      pendingCount: 2,
      visibleTotal: 4,
      progressFloor: 0,
    });
    const later = screeningSessionProgress({
      sexGateResolved: true,
      answeredCount: 2,
      pendingCount: 10,
      visibleTotal: 12,
      progressFloor: early.percent,
    });
    assert.ok(later.percent >= early.percent);
    assert.equal(later.phaseLabel, `${later.percent}%`);
    assert.match(later.detail, /TAPS follow-ups/i);
  });

  it("shows percentage only without remaining-question copy", () => {
    const progress = screeningSessionProgress({
      sexGateResolved: true,
      answeredCount: 17,
      pendingCount: 14,
      visibleTotal: 31,
    });
    assert.equal(progress.phaseLabel, `${progress.percent}%`);
    assert.match(progress.detail, /more questions may appear/i);
    assert.match(progress.detail, /TAPS/i);
    assert.doesNotMatch(progress.phaseLabel, /answered|left/i);
    assert.doesNotMatch(progress.detail, /\d+ left/i);
  });

  it("omits the follow-up note outside active questioning", () => {
    assert.equal(screeningSessionProgress({ sexGateResolved: false }).detail, null);
    assert.equal(
      screeningSessionProgress({ sexGateResolved: true, confirmSubmit: true }).detail,
      null,
    );
    assert.equal(screeningSessionProgress({ completed: true }).detail, null);
  });

  it("reaches almost done then complete", () => {
    const almost = screeningSessionProgress({ sexGateResolved: true, confirmSubmit: true });
    assert.equal(almost.percent, 96);
    assert.equal(almost.phaseLabel, "96%");
    const done = screeningSessionProgress({ completed: true });
    assert.equal(done.percent, 100);
    assert.equal(done.phaseLabel, "100%");
  });
});

describe("screening progress UI", () => {
  it("renders FormProgressBar at the top of the screening window", () => {
    const flow = readFileSync(
      new URL("../components/substance/ScreeningSessionFlow.jsx", import.meta.url),
      "utf8",
    );
    assert.match(flow, /FormProgressBar/);
    assert.match(flow, /screening-flow-progress/);
    const modal = readFileSync(
      new URL("../components/substance/MedicationAbuseAlertModal.jsx", import.meta.url),
      "utf8",
    );
    assert.match(modal, /FormProgressBar/);
    assert.match(modal, /percent=\{100\}/);
  });
});
