import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { readFileSync } from "node:fs";
import { screeningSessionProgress } from "./screeningSessionProgress.js";

describe("screeningSessionProgress", () => {
  it("starts low before sex gate", () => {
    const progress = screeningSessionProgress({ sexGateResolved: false });
    assert.equal(progress.percent, 4);
    assert.match(progress.phaseLabel, /Getting started/i);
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
    assert.match(later.phaseLabel, /left/i);
  });

  it("reaches almost done then complete", () => {
    assert.equal(
      screeningSessionProgress({ sexGateResolved: true, confirmSubmit: true }).percent,
      96,
    );
    assert.equal(screeningSessionProgress({ completed: true }).percent, 100);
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
