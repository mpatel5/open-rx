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
        official_source_label: "View official NIDA TAPS source (opens in new tab)",
        official_source_url: "https://nida.nih.gov/taps2",
        attribution_label: "Questions from the National Institute on Drug Abuse (NIDA) TAPS Tool",
      },
    };
    const card = screeningPresentationFromOption(option);
    assert.equal(card.startLabel, "Start screening");
    assert.equal(shouldShowStartScreening(option), true);
    assert.equal(card.attributionLabel, "Questions from the National Institute on Drug Abuse (NIDA) TAPS Tool");
    assert.equal(card.officialSourceUrl, "https://nida.nih.gov/taps2");
  });

  it("hides start when declined in current context", () => {
    assert.equal(
      shouldShowStartScreening({
        offered: true,
        optional_screening_available: true,
        declined_current_context: true,
      }),
      false,
    );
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

  it("renders per-dimension TAPS bands from completed intake result", () => {
    const card = completedScreeningPresentation({
      patient_title: "Screening completed",
      instrument_id: "inst_nida_taps_v1",
      interpretation: {
        by_dimension: {
          tobacco: { dimension_id: "tobacco", label: "Problem Use", score: 1 },
          alcohol: { dimension_id: "alcohol", label: "Higher Risk", score: 3 },
          cocaine_meth: { dimension_id: "cocaine_meth", label: "Higher Risk", score: 2 },
        },
      },
    });
    assert.equal(card.instrumentLabel, "NIDA TAPS Tool");
    assert.match(card.summary, /healthcare provider/i);
    assert.match(card.summary, /not a diagnosis/i);
    assert.doesNotMatch(card.summary, /Higher Risk|Problem Use/);
    assert.match(card.clinicianSummary, /Higher Risk/);
    assert.ok(card.dimensionRows.some((row) => row.name === "Tobacco" && row.bandLabel === "Problem Use"));
    assert.ok(card.dimensionRows.some((row) => row.name === "Alcohol" && row.bandLabel === "Higher Risk"));
    assert.ok(card.dimensionRows.some((row) => (
      row.name === "Cocaine, crack, or methamphetamine" && row.bandLabel === "Higher Risk"
    )));
    assert.ok(card.dimensionLines.every((line) => !line.includes("cocaine_meth")));
    assert.ok(card.bandExplanations.length >= 3);
  });

  it("marks intake-handled sections so Start can be demoted", () => {
    const section = buildAdditionalToolsPresentation({
      section_title: "Medicine and substance safety",
      items: [{ what_openrx_detected: "CNS stack" }],
      additional_tools: [
        {
          instrument_id: "inst_nida_taps_v1",
          offered: true,
          optional_screening_available: true,
        },
      ],
      screening_results: [{ instrument_id: "inst_nida_taps_v1", session_id: "sess-1" }],
      intake_taps_handled: true,
      optional_screening_available: false,
    });
    assert.equal(section.intakeTapsHandled, true);
    assert.equal(section.screeningResults.length, 1);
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

  it("renders attribution and official source on the patient offer card", () => {
    const section = readFileSync(new URL("../components/substance/PatientSubstanceRelatedRiskSection.jsx", import.meta.url), "utf8");
    assert.match(section, /attributionLabel/);
    assert.match(section, /officialSourceUrl/);
    assert.match(section, /Substance use screening/);
    assert.doesNotMatch(section, /Substance-use screening/);
  });

  it("collects sex before starting TAPS questions", () => {
    const flow = readFileSync(new URL("../components/substance/ScreeningSessionFlow.jsx", import.meta.url), "utf8");
    assert.match(flow, /appropriate alcohol screening question/);
    assert.match(flow, /Prefer not to say/);
    assert.match(flow, /demographicSex/);
  });

  it("demotes post-review Start when intake already handled TAPS", () => {
    const section = readFileSync(
      new URL("../components/substance/PatientSubstanceRelatedRiskSection.jsx", import.meta.url),
      "utf8",
    );
    assert.match(section, /intake_taps_handled/);
    assert.match(section, /showStartTools/);
    const intake = readFileSync(
      new URL("../components/ReviewIntakeFlow.jsx", import.meta.url),
      "utf8",
    );
    assert.match(intake, /taps_intro/);
    assert.match(intake, /startScreeningSession|completeScreeningSession/);
    assert.match(intake, /handleTapsSkip/);
    assert.match(intake, /handleTapsEdit/);
    assert.match(intake, /Not now/);
    assert.match(intake, /finishTapsSession|tapsStatus: "completed"/);
    assert.match(intake, /taps-qa-pair/);
    assert.match(intake, /taps-qa-thread|Screening answers so far/);
  });

  it("supports free-text TAPS follow-up questions in intake and modal flows", () => {
    const intake = readFileSync(new URL("../components/ReviewIntakeFlow.jsx", import.meta.url), "utf8");
    const flow = readFileSync(new URL("../components/substance/ScreeningSessionFlow.jsx", import.meta.url), "utf8");
    assert.match(intake, /isTapsTextQuestion/);
    assert.match(intake, /Skip question/);
    assert.match(flow, /isTapsTextQuestion/);
    assert.match(flow, /Skip question/);
  });

  it("renders understandable result details and discuss scroll targets", () => {
    const section = readFileSync(
      new URL("../components/substance/PatientSubstanceRelatedRiskSection.jsx", import.meta.url),
      "utf8",
    );
    const findings = readFileSync(
      new URL("../components/PatientFindingCards.jsx", import.meta.url),
      "utf8",
    );
    assert.match(section, /What these results mean/);
    assert.match(section, /scrollToClinicianDiscussionTarget/);
    assert.doesNotMatch(section, /Instrument:/);
    assert.match(findings, /id="patient-questions-to-ask"/);
    assert.match(findings, /id="questions-for-your-doctor"/);
  });
});
