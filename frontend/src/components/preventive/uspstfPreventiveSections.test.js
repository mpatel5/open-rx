import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";
import { buildSamplePreventiveCareReport } from "../../lib/__fixtures__/uspstfPreventiveCareSample.js";
import {
  CLINICIAN_USPSTF_CARD_LIMIT,
  PATIENT_USPSTF_CARD_LIMIT,
  buildClinicianPreventivePresentation,
  buildPatientPreventivePresentation,
  buildUspstfPreventiveCareModel,
} from "../../lib/uspstfPreventiveCare.js";

function manyCards(count) {
  return Array.from({ length: count }, (_, index) => ({
    id: index + 1,
    title_html: `<p>Clinician recommendation ${index + 1}</p>`,
    text_html: `<p>The USPSTF recommends service ${index + 1} for clinicians.</p>`,
    grade: "A",
    topic: `Topic ${index + 1}`,
    url: "https://www.uspreventiveservicestaskforce.org/uspstf/recommendation/example",
    consumer: {
      title_html: `<p>Topic ${index + 1}</p>`,
      summary_html: `<p>USPSTF recommends preventive service ${index + 1} for this patient.</p>`,
      text_html: "",
      material_title: `Consumer guide ${index + 1}`,
      url: "https://www.uspreventiveservicestaskforce.org/uspstf/recommendation/example",
      material_type: "consumer_tool",
    },
  }));
}

describe("USPSTF preventive section presentation", () => {
  const readyModel = buildUspstfPreventiveCareModel(buildSamplePreventiveCareReport({
    uspstf_recommendations: {
      status: "ready",
      citation: "Citation line",
      copyright_notice_url:
        "https://www.uspreventiveservicestaskforce.org/uspstf/recommendation-topics/copyright-notice",
      items: manyCards(14),
    },
  }));

  it("shows clinician grade badges and hides them for patients", () => {
    const clinician = buildClinicianPreventivePresentation(readyModel);
    const patient = buildPatientPreventivePresentation(readyModel);
    assert.equal(clinician.showGradeBadges, true);
    assert.equal(patient.showGradeBadges, false);
    assert.equal(clinician.visibleCards[0].grade, "A");
  });

  it("applies clinician limit of 12 and patient limit of 5", () => {
    const clinician = buildClinicianPreventivePresentation(readyModel);
    const patient = buildPatientPreventivePresentation(readyModel);
    const patientExpanded = buildPatientPreventivePresentation(readyModel, { expanded: true });
    assert.equal(clinician.visibleCards.length, CLINICIAN_USPSTF_CARD_LIMIT);
    assert.equal(patient.visibleCards.length, PATIENT_USPSTF_CARD_LIMIT);
    assert.equal(patientExpanded.visibleCards.length, 14);
    assert.equal(clinician.hiddenCount, 2);
    assert.equal(patient.hiddenCount, 9);
    assert.equal(patient.expandLabel, "Show 9 more recommendations");
    assert.match(patient.visibilitySummary, /Showing 5 of 14 recommendations/);
    assert.match(patient.visibleCards[0].titleHtml, /Topic 1/i);
    assert.doesNotMatch(patient.visibleCards[0].summaryHtml || "", /USPSTF recommends service/i);
  });

  it("keeps displayed recommendation text complete and verbatim", () => {
    const clinician = buildClinicianPreventivePresentation(readyModel);
    const patient = buildPatientPreventivePresentation(readyModel);
    assert.match(clinician.visibleCards[0].textHtml, /USPSTF recommends service 1/);
    assert.match(patient.visibleCards[0].titleHtml, /Topic 1/i);
    assert.match(patient.visibleCards[0].summaryHtml, /USPSTF recommends preventive service 1/i);
    assert.match(clinician.visibleCards[11].textHtml, /USPSTF recommends service 12/);
  });

  it("renders citation and copyright links in patient presentation", () => {
    const patient = buildPatientPreventivePresentation(readyModel);
    assert.match(patient.citation, /Citation line/);
    assert.match(patient.copyrightUrl, /copyright-notice/);
    assert.match(patient.sourceLabel, /U\.S\. Preventive Services Task Force/);
    assert.match(patient.intro, /USPSTF consumer materials/i);
    assert.match(patient.consumerLinkLabel, /information for consumers/i);
  });

  it("hides patient operational failures but keeps clinician notices", () => {
    const unavailable = buildUspstfPreventiveCareModel({
      uspstf_status: "unavailable",
      uspstf_recommendations: null,
    });
    const clinician = buildClinicianPreventivePresentation(unavailable);
    const patient = buildPatientPreventivePresentation(unavailable);
    assert.equal(clinician.showOperationalMessage, true);
    assert.match(clinician.operationalMessage, /not available/i);
    assert.equal(patient.showSection, false);
  });

  it("does not expose Accept, Modify, or Dismiss controls in section source", () => {
    const source = readFileSync(
      new URL("./PreventiveCareSection.jsx", import.meta.url),
      "utf8",
    );
    assert.doesNotMatch(source, /\bonAccept\b|\bonModify\b|\bonDismiss\b/);
  });

  it("places clinician section after Immediate Actions and before Medication Review", () => {
    const source = readFileSync(
      new URL("../../screens/ClinicalMissionControl.jsx", import.meta.url),
      "utf8",
    );
    const immediateIdx = source.indexOf("<ImmediateActionsSection");
    const preventiveIdx = source.indexOf("<PreventiveCareSection");
    const medicationIdx = source.indexOf("<MedicationReviewSection");
    assert.ok(immediateIdx >= 0 && preventiveIdx > immediateIdx && medicationIdx > preventiveIdx);
  });

  it("places patient preventive section after substance safety in inline review", () => {
    const inlineSource = readFileSync(
      new URL("../PatientFindingCards.jsx", import.meta.url),
      "utf8",
    );
    const headerIdx = inlineSource.indexOf("inline-findings-header");
    const inlineSubstanceIdx = inlineSource.indexOf("<PatientSubstanceRelatedRiskSection");
    const inlinePreventiveIdx = inlineSource.indexOf("<PatientPreventiveSection");
    const inlineFindingsIdx = inlineSource.indexOf("secondaryFindingSections.map");
    assert.ok(
      headerIdx >= 0
      && inlineSubstanceIdx > headerIdx
      && inlinePreventiveIdx > inlineSubstanceIdx
      && inlineFindingsIdx > inlinePreventiveIdx,
    );
  });

  it("places patient substance section after key messages and before findings on full report", () => {
    const reportSource = readFileSync(
      new URL("../../screens/PatientReport.jsx", import.meta.url),
      "utf8",
    );
    const keyMessagesIdx = reportSource.indexOf("The most important things");
    const preventiveIdx = reportSource.indexOf("<PatientPreventiveSection");
    const substanceIdx = reportSource.indexOf("<PatientSubstanceRelatedRiskSection");
    const findingsIdx = reportSource.indexOf("What we found");
    assert.ok(
      keyMessagesIdx >= 0
      && preventiveIdx > keyMessagesIdx
      && substanceIdx > preventiveIdx
      && findingsIdx > substanceIdx,
    );
  });

  it("uses collapsible section with accessibility attributes", () => {
    const collapsible = readFileSync(
      new URL("./PreventiveCollapsibleSection.jsx", import.meta.url),
      "utf8",
    );
    assert.match(collapsible, /aria-expanded=\{expanded\}/);
    assert.match(collapsible, /aria-controls=\{panelId\}/);
    assert.match(collapsible, /type="button"/);
    assert.match(collapsible, /hidden=\{!expanded\}/);
  });

  it("defaults clinician section expanded and patient section collapsed", () => {
    const clinicianSource = readFileSync(
      new URL("./PreventiveCareSection.jsx", import.meta.url),
      "utf8",
    );
    const patientSource = readFileSync(
      new URL("./PatientPreventiveSection.jsx", import.meta.url),
      "utf8",
    );
    assert.match(clinicianSource, /clinicianPreventiveSectionDefaultExpanded/);
    assert.match(patientSource, /patientPreventiveSectionDefaultExpanded/);
    assert.match(patientSource, /collapsedPreview/);
    assert.match(patientSource, /cardsExpanded/);
    assert.match(patientSource, /expandLabel/);
    assert.doesNotMatch(patientSource, /cmc-preventive-grade|Grade \{card\.grade\}/);
  });

  it("renders print styles that expand hidden preventive panels", () => {
    const clinicianCss = readFileSync(
      new URL("../../styles/clinical-mission-control.css", import.meta.url),
      "utf8",
    );
    const patientCss = readFileSync(
      new URL("../../App.css", import.meta.url),
      "utf8",
    );
    assert.match(clinicianCss, /@media print[\s\S]*\.uspstf-collapsible-panel\[hidden\][\s\S]*display:\s*block/);
    assert.match(patientCss, /@media print[\s\S]*\.uspstf-collapsible-panel\[hidden\][\s\S]*display:\s*block/);
    assert.match(patientCss, /@media print[\s\S]*\.uspstf-collapsible-preview[\s\S]*display:\s*none/);
  });

  it("includes clinician grade summary in collapsed header presentation", () => {
    const clinician = buildClinicianPreventivePresentation(readyModel);
    assert.match(clinician.header, /\(14\)/);
    assert.equal(clinician.gradeSummary, "14 Grade A");
    assert.equal(clinician.defaultSectionExpanded, true);
    const patient = buildPatientPreventivePresentation(readyModel);
    assert.match(patient.header, /\(14\)/);
    assert.match(patient.collapsedPreview, /14 preventive care recommendations are available/);
    assert.equal(patient.defaultSectionExpanded, false);
  });
});
