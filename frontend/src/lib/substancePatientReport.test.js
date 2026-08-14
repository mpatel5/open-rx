import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";
import { buildSampleSubstancePatientReport } from "./__fixtures__/substancePatientReportSample.js";
import {
  actionsWithoutDedicatedSubstanceFindings,
  buildAdditionalToolsPresentation,
  buildPatientSubstanceRelatedRiskPresentation,
  isSubstanceRelatedRiskAction,
  patientEducationPresentation,
  patientSubstanceSectionFromAnalysis,
  shouldShowStartScreening,
} from "./substanceScreening.js";

describe("patient substance report presentation", () => {
  it("builds the canonical patient section from governed payload", () => {
    const analysis = buildSampleSubstancePatientReport();
    const section = patientSubstanceSectionFromAnalysis(analysis);
    assert.equal(section.section_title, "Medicine and substance safety");
    assert.equal(section.items[0].what_openrx_detected, "Medicine combination safety");
    assert.equal(section.optional_screening_available, false);
    assert.equal(section.patient_education_resources.length, 1);
    assert.equal(section.patient_education_resources[0].title, "Opioids and Opioid Use Disorder");
  });

  it("renders governed MedlinePlus education cards for patient review", () => {
    const section = patientSubstanceSectionFromAnalysis(buildSampleSubstancePatientReport());
    const education = patientEducationPresentation(section);
    assert.equal(education.showSection, true);
    assert.equal(education.sectionLabel, "Learn about medicine safety");
    assert.equal(education.resources[0].readLabel, "Read trusted resource");
    assert.ok(education.resources[0].learnTopics.length >= 3);
  });

  it("returns null when governed patient items are empty", () => {
    const analysis = buildSampleSubstancePatientReport({
      items: [],
      screening_results: [],
      status: "no_findings",
      patient_section: null,
      substance_report: {
        patient: { section_title: "Medicine and substance safety", items: [] },
        screening_options: [
          {
            instrument_id: "inst_nida_taps_v1",
            offered: false,
            optional_screening_available: false,
            tool_card: { title: "Optional confidential screening" },
          },
        ],
      },
    });
    assert.equal(patientSubstanceSectionFromAnalysis(analysis), null);
  });

  it("shows safety findings while TAPS remains unavailable", () => {
    const analysis = buildSampleSubstancePatientReport();
    const section = patientSubstanceSectionFromAnalysis(analysis);
    const presentation = buildPatientSubstanceRelatedRiskPresentation(section);
    assert.equal(presentation.showSection, true);
    assert.equal(presentation.optionalScreeningAvailable, false);
    assert.equal(shouldShowStartScreening(presentation.additionalTools[0]), false);
  });

  it("expands high-priority sections and collapses normal-priority sections by default", () => {
    const high = patientSubstanceSectionFromAnalysis(buildSampleSubstancePatientReport({
      overall_severity: "high",
      collapsible_default_expanded: undefined,
      display_config: {},
    }));
    const normal = patientSubstanceSectionFromAnalysis(buildSampleSubstancePatientReport({
      overall_severity: "moderate",
      collapsible_default_expanded: false,
    }));
    assert.equal(high.collapsible_default_expanded, true);
    assert.equal(normal.collapsible_default_expanded, false);
  });

  it("excludes dedicated substance findings from generic action cards", () => {
    const analysis = buildSampleSubstancePatientReport();
    const section = patientSubstanceSectionFromAnalysis(analysis);
    const filtered = actionsWithoutDedicatedSubstanceFindings(analysis.summary.actions, section);
    assert.equal(isSubstanceRelatedRiskAction(analysis.summary.actions[0]), true);
    assert.equal(filtered.length, 1);
    assert.equal(filtered[0].category, "medication_review");
  });

  it("uses governed patient wording without medication-name conditionals", () => {
    const analysis = buildSampleSubstancePatientReport({
      items: [
        {
          what_openrx_detected: "Governed patient title from backend",
          why_it_may_matter: "Governed patient summary from backend",
        },
      ],
    });
    const presentation = buildAdditionalToolsPresentation(
      patientSubstanceSectionFromAnalysis(analysis),
    );
    assert.equal(presentation.items[0].what_openrx_detected, "Governed patient title from backend");
    assert.equal(presentation.items[0].why_it_may_matter, "Governed patient summary from backend");
  });
});

describe("inline and full patient surfaces", () => {
  it("does not render PatientSubstanceRelatedRiskSection in PatientFindingCards", () => {
    const source = readFileSync(
      new URL("../components/PatientFindingCards.jsx", import.meta.url),
      "utf8",
    );
    assert.doesNotMatch(source, /PatientSubstanceRelatedRiskSection/);
    assert.doesNotMatch(source, /PatientOpioidSafetyTrajectorySection/);
    assert.match(source, /isSubstanceRelatedRiskAction/);
    assert.match(source, /MedicationAbuseAlertModal/);
    assert.match(source, /attachMedicationAbuseAlertToAnalysis/);
    assert.doesNotMatch(source, /oxycodone|xanax|lorazepam|benzodiazepine/i);
  });

  it("places preventive care after medication review without substance section", () => {
    const source = readFileSync(
      new URL("../components/PatientFindingCards.jsx", import.meta.url),
      "utf8",
    );
    const medicationIdx = source.indexOf('aria-label="Medication Review"');
    const substanceIdx = source.indexOf("<PatientSubstanceRelatedRiskSection");
    const preventiveIdx = source.indexOf("<PatientPreventiveSection");
    const costIdx = source.indexOf("<MedicationCostSection");
    assert.ok(medicationIdx >= 0);
    assert.equal(substanceIdx, -1);
    assert.ok(preventiveIdx > medicationIdx);
    assert.ok(costIdx > preventiveIdx);
  });

  it("does not render PatientSubstanceRelatedRiskSection on full PatientReport", () => {
    const source = readFileSync(
      new URL("../screens/PatientReport.jsx", import.meta.url),
      "utf8",
    );
    assert.doesNotMatch(source, /PatientSubstanceRelatedRiskSection/);
    assert.doesNotMatch(source, /PatientOpioidSafetyTrajectorySection/);
    assert.match(source, /isSubstanceRelatedRiskAction/);
  });

  it("keeps Medication Abuse Alert left of Print in save actions", () => {
    const source = readFileSync(
      new URL("../components/PatientReviewSaveActions.jsx", import.meta.url),
      "utf8",
    );
    const abuseIdx = source.indexOf("onMedicationAbuseAlert");
    const printIdx = source.indexOf("Print for your provider");
    assert.ok(abuseIdx >= 0);
    assert.ok(printIdx > abuseIdx);
    assert.match(source, /MEDICATION_ABUSE_VIEW_REPORT_LABEL/);
  });

  it("shows only Medication Abuse Alert and Print at the bottom of findings", () => {
    const source = readFileSync(
      new URL("../components/PatientFindingCards.jsx", import.meta.url),
      "utf8",
    );
    assert.doesNotMatch(source, /patient-print-actions/);
    assert.match(source, /PatientReviewSaveActions/);
    assert.doesNotMatch(source, /onRequestSaveReview=/);
    assert.doesNotMatch(source, /onSubmitToClinician=/);
    assert.match(source, /onMedicationAbuseAlert=/);
    assert.match(source, /onPrint=\{onPrint\}/);
  });

  it("keeps official source links external and safe in screening flow", () => {
    const flow = readFileSync(
      new URL("../components/substance/ScreeningSessionFlow.jsx", import.meta.url),
      "utf8",
    );
    assert.match(flow, /target="_blank"/);
    assert.match(flow, /rel="noopener noreferrer"/);
  });
});
