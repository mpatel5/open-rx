import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";
import {
  buildAdditionalToolsPresentation,
  completedScreeningPresentation,
  screeningPresentationFromOption,
  screeningRoutePath,
  shouldShowStartScreening,
  usesFullScreenStepper,
} from "./substanceScreening.js";

describe("substanceScreening presentation", () => {
  it("does not show start screening when tool is inactive", () => {
    const section = buildAdditionalToolsPresentation({
      section_title: "Medicine and substance safety",
      items: [{ what_openrx_detected: "Example finding" }],
      additional_tools: [
        {
          instrument_id: "inst_nida_taps_v1",
          offered: false,
          optional_screening_available: false,
          tool_card: { title: "Optional confidential screening", start_label: "Start screening" },
        },
      ],
      optional_screening_available: false,
    });
    assert.equal(section.optionalScreeningAvailable, false);
    assert.equal(shouldShowStartScreening(section.additionalTools[0]), false);
  });

  it("shows governed tool card labels for active synthetic instrument", () => {
    const option = {
      instrument_id: "inst_synthetic_screening_v1",
      offered: true,
      optional_screening_available: true,
      tool_card: {
        title: "Optional confidential screening",
        description: "Answer a short set of questions about tobacco, alcohol, prescription medication, and other substance use.",
        disclaimer: "This screening is optional and is not a diagnosis.",
        start_label: "Start screening",
        decline_label: "Not now",
        official_source_label: "View official source (opens in new tab)",
      },
    };
    const card = screeningPresentationFromOption(option);
    assert.equal(card.startLabel, "Start screening");
    assert.equal(shouldShowStartScreening(option), true);
  });

  it("uses in-app route without query parameters", () => {
    const path = screeningRoutePath("inst_synthetic_screening_v1", "abc123");
    assert.equal(path, "/patient/screening/inst_synthetic_screening_v1/session/abc123");
    assert.doesNotMatch(path, /[?&]/);
  });

  it("shows governed result action labels when provided", () => {
    const card = completedScreeningPresentation({
      patient_title: "Screening completed",
      instrument_id: "inst_synthetic_screening_v1",
      source_defined_result: "Lower concern",
      view_details_label: "View screening details",
      discuss_with_clinician_label: "Discuss with clinician",
    });
    assert.equal(card.viewDetailsLabel, "View screening details");
    assert.equal(card.discussWithClinicianLabel, "Discuss with clinician");
  });
});

describe("screening UI files", () => {
  it("opens in-app flow rather than window.open", () => {
    const section = readFileSync(new URL("../components/substance/PatientSubstanceRelatedRiskSection.jsx", import.meta.url), "utf8");
    const flow = readFileSync(new URL("../components/substance/ScreeningSessionFlow.jsx", import.meta.url), "utf8");
    assert.doesNotMatch(flow, /window\.open\(/);
    assert.match(section, /screening-flow-overlay/);
  });

  it("uses full-screen stepper class on mobile", () => {
    const flow = readFileSync(new URL("../components/substance/ScreeningSessionFlow.jsx", import.meta.url), "utf8");
    assert.match(flow, /screening-flow--fullscreen/);
    assert.equal(typeof usesFullScreenStepper, "function");
  });

  it("keeps external official source link separate", () => {
    const flow = readFileSync(new URL("../components/substance/ScreeningSessionFlow.jsx", import.meta.url), "utf8");
    assert.match(flow, /target="_blank"/);
    assert.match(flow, /opens in new tab/i);
  });
});
