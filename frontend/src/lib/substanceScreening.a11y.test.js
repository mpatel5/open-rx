import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";

describe("TAPS accessibility markers", () => {
  it("screening dialog exposes dialog semantics and focus management", () => {
    const flow = readFileSync(
      new URL("../components/substance/ScreeningSessionFlow.jsx", import.meta.url),
      "utf8",
    );
    assert.match(flow, /role="dialog"/);
    assert.match(flow, /aria-modal/);
    assert.match(flow, /aria-labelledby/);
    assert.match(flow, /Escape/);
    assert.match(flow, /Prefer not to say/);
    assert.match(flow, /aria-label=\{sexPreScreen\.prefer_not_label/);
    assert.match(flow, /role="group"/);
    assert.match(flow, /role="alert"/);
    assert.match(flow, /Exit without submitting/);
  });

  it("patient offer card exposes accessible action names", () => {
    const section = readFileSync(
      new URL("../components/substance/PatientSubstanceRelatedRiskSection.jsx", import.meta.url),
      "utf8",
    );
    assert.match(section, /aria-label=\{card\.startLabel/);
    assert.match(section, /aria-label=\{card\.declineLabel/);
    assert.match(section, /Screening actions/);
    assert.match(section, /ensureGuestScreeningContextId/);
  });

  it("clinician panel exposes offer controls and expand state", () => {
    const panel = readFileSync(
      new URL("../components/substance/ClinicianSubstanceScreeningPanel.jsx", import.meta.url),
      "utf8",
    );
    assert.match(panel, /Offer TAPS/);
    assert.match(panel, /Re-offer TAPS/);
    assert.match(panel, /aria-expanded/);
    assert.doesNotMatch(panel, /abuse screening/i);
    assert.doesNotMatch(panel, /addiction concern/i);
  });
});
