import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";
import {
  buildSamplePreventiveCareReport,
  sampleUspstfItems,
} from "./__fixtures__/uspstfPreventiveCareSample.js";
import {
  CLINICIAN_USPSTF_CARD_LIMIT,
  PATIENT_USPSTF_CARD_LIMIT,
  buildUspstfAskPrompt,
  buildUspstfPreventiveCareModel,
  clinicianPreventiveSectionDefaultExpanded,
  formatClinicianPreventiveHeader,
  formatPatientPreventiveCollapsedPreview,
  formatPatientPreventiveHeader,
  normalizeUspstfSourceUrl,
  patientPreventiveSectionDefaultExpanded,
  sanitizeUspstfHtml,
  selectUspstfCards,
  shouldShowClinicianPreventiveSection,
  shouldShowPatientPreventiveSection,
  summarizeUspstfGrades,
} from "./uspstfPreventiveCare.js";

function manyCards(count) {
  return Array.from({ length: count }, (_, index) => ({
    id: index + 1,
    title_html: `<p>Recommendation ${index + 1}</p>`,
    text_html: `<p>Full recommendation text ${index + 1} should remain intact.</p>`,
    grade: index % 2 === 0 ? "A" : "B",
    topic: `Topic ${index + 1}`,
    url: "https://www.uspreventiveservicestaskforce.org/uspstf/recommendation/example",
  }));
}

describe("sanitizeUspstfHtml", () => {
  it("preserves allowed HTML tags", () => {
    const html = "<p>Screen <strong>women</strong> aged 40 to 74.</p><ul><li>One</li></ul>";
    const sanitized = sanitizeUspstfHtml(html);
    assert.match(sanitized, /<p>/);
    assert.match(sanitized, /<strong>/);
    assert.match(sanitized, /<ul>/);
    assert.match(sanitized, /Screen/);
  });

  it("removes unsafe HTML and event handlers", () => {
    const html = '<p onclick="alert(1)">Safe</p><script>alert(1)</script><iframe src="x"></iframe>';
    const sanitized = sanitizeUspstfHtml(html);
    assert.doesNotMatch(sanitized, /script/i);
    assert.doesNotMatch(sanitized, /iframe/i);
    assert.doesNotMatch(sanitized, /onclick/i);
    assert.match(sanitized, /Safe/);
  });

  it("allows only http and https links", () => {
    const allowed = sanitizeUspstfHtml(
      '<a href="https://www.uspreventiveservicestaskforce.org/uspstf/recommendation/example">Link</a>',
    );
    assert.match(allowed, /href="https:\/\/www\.uspreventiveservicestaskforce\.org/);
    const blocked = sanitizeUspstfHtml('<a href="javascript:alert(1)">Bad</a>');
    assert.equal(blocked, "Bad");
  });
});

describe("buildUspstfPreventiveCareModel", () => {
  it("normalizes valid A/B recommendations", () => {
    const model = buildUspstfPreventiveCareModel(buildSamplePreventiveCareReport());
    assert.equal(model.status, "ready");
    assert.equal(model.totalCount, 2);
    assert.equal(model.patientTotalCount, 2);
    assert.match(model.cards[0].titleHtml, /Cervical Cancer/);
    assert.match(model.cards[0].textHtml, /USPSTF recommends screening for cervical cancer/i);
    assert.match(model.patientCards[0].titleHtml, /Cervical Cancer: Screening/i);
    assert.match(model.patientCards[0].summaryHtml, /screening for cervical cancer every 3 years/i);
    assert.doesNotMatch(model.patientCards[0].summaryHtml, /high certainty that the net benefit/i);
    assert.equal(model.cards[0].grade, "A");
  });

  it("handles missing recommendation array as unavailable when status is absent", () => {
    const model = buildUspstfPreventiveCareModel({ uspstf_recommendations: null });
    assert.equal(model.status, "unavailable");
    assert.equal(model.cards.length, 0);
  });

  it("uses explicit unavailable status from backend", () => {
    const model = buildUspstfPreventiveCareModel({
      uspstf_status: "unavailable",
      uspstf_recommendations: null,
    });
    assert.equal(model.status, "unavailable");
    assert.match(model.message, /not available/i);
  });

  it("uses explicit incomplete_profile status from backend", () => {
    const model = buildUspstfPreventiveCareModel({
      uspstf_status: "incomplete_profile",
      uspstf_recommendations: { status: "incomplete_profile", items: [] },
    });
    assert.equal(model.status, "incomplete_profile");
  });

  it("uses explicit none_due status from backend", () => {
    const model = buildUspstfPreventiveCareModel({
      uspstf_status: "none_due",
      uspstf_recommendations: { status: "none_due", items: [] },
    });
    assert.equal(model.status, "none_due");
    assert.equal(model.cards.length, 0);
  });

  it("deduplicates recommendations by id", () => {
    const duplicate = buildSamplePreventiveCareReport({
      uspstf_recommendations: {
        status: "ready",
        items: [...sampleUspstfItems, { ...sampleUspstfItems[0] }],
      },
    });
    const model = buildUspstfPreventiveCareModel(duplicate);
    assert.equal(model.totalCount, 2);
  });

  it("keeps unknown grades without breaking the model", () => {
    const model = buildUspstfPreventiveCareModel(buildSamplePreventiveCareReport({
      uspstf_recommendations: {
        status: "ready",
        items: [{
          id: 9,
          title_html: "<p>Unknown grade</p>",
          text_html: "<p>Still verbatim.</p>",
          grade: "Z",
          url: "https://example.com",
        }],
      },
    }));
    assert.equal(model.cards[0].grade, "Z");
  });

  it("drops malformed source URLs", () => {
    const model = buildUspstfPreventiveCareModel(buildSamplePreventiveCareReport({
      uspstf_recommendations: {
        status: "ready",
        items: [{
          id: 3,
          title_html: "<p>Title</p>",
          text_html: "<p>Text</p>",
          grade: "A",
          url: "javascript:alert(1)",
        }],
      },
    }));
    assert.equal(model.cards[0].sourceUrl, null);
  });

  it("supports older item field shapes", () => {
    const model = buildUspstfPreventiveCareModel({
      uspstf_status: "ready",
      uspstf_recommendations: {
        status: "ready",
        items: [{
          recommendation_id: "legacy-1",
          title: "Legacy title",
          text: "Legacy body text remains verbatim.",
          grade: "B",
          source_url: "https://www.uspreventiveservicestaskforce.org/uspstf/recommendation/legacy",
        }],
      },
    });
    assert.equal(model.cards[0].id, "legacy-1");
    assert.match(model.cards[0].textHtml, /Legacy body text remains verbatim/);
  });

  it("falls back when citation or copyright URL are missing", () => {
    const model = buildUspstfPreventiveCareModel({
      uspstf_status: "ready",
      uspstf_recommendations: {
        status: "ready",
        items: sampleUspstfItems,
      },
    });
    assert.match(model.citation, /Preventive Services Task Force/);
    assert.match(model.copyrightUrl, /copyright-notice/);
  });

  it("limits selected cards without truncating recommendation text", () => {
    const model = buildUspstfPreventiveCareModel(buildSamplePreventiveCareReport({
      uspstf_recommendations: {
        status: "ready",
        items: manyCards(15),
      },
    }));
    const clinicianCards = selectUspstfCards(model, { limit: CLINICIAN_USPSTF_CARD_LIMIT });
    const patientCards = selectUspstfCards(model, { limit: PATIENT_USPSTF_CARD_LIMIT });
    assert.equal(clinicianCards.length, 12);
    assert.equal(patientCards.length, 5);
    assert.match(clinicianCards[11].textHtml, /Full recommendation text 12/);
    assert.match(patientCards[4].textHtml, /Full recommendation text 5/);
  });
});

describe("visibility helpers", () => {
  it("shows clinician operational states but hides patient failures", () => {
    const unavailable = buildUspstfPreventiveCareModel({
      uspstf_status: "unavailable",
      uspstf_recommendations: null,
    });
    assert.equal(shouldShowClinicianPreventiveSection(unavailable), true);
    assert.equal(shouldShowPatientPreventiveSection(unavailable), false);

    const ready = buildUspstfPreventiveCareModel(buildSamplePreventiveCareReport());
    assert.equal(shouldShowClinicianPreventiveSection(ready), true);
    assert.equal(shouldShowPatientPreventiveSection(ready), true);

    const noneDue = buildUspstfPreventiveCareModel({
      uspstf_status: "none_due",
      uspstf_recommendations: { status: "none_due", items: [] },
    });
    assert.equal(shouldShowPatientPreventiveSection(noneDue), false);
  });
});

describe("buildUspstfAskPrompt", () => {
  it("scopes Ask OpenRx to the supplied recommendation", () => {
    const prompt = buildUspstfAskPrompt({
      titleHtml: "<p>Breast Cancer Screening</p>",
      topic: "Breast Cancer",
    });
    assert.match(prompt, /Breast Cancer Screening/);
    assert.match(prompt, /Do not create a new recommendation/);
  });
});

describe("normalizeUspstfSourceUrl", () => {
  it("accepts https links and rejects unsafe schemes", () => {
    assert.equal(
      normalizeUspstfSourceUrl("https://www.uspreventiveservicestaskforce.org/uspstf/recommendation/example"),
      "https://www.uspreventiveservicestaskforce.org/uspstf/recommendation/example",
    );
    assert.equal(normalizeUspstfSourceUrl("javascript:alert(1)"), null);
  });
});

describe("collapsible preventive section helpers", () => {
  const readyModel = buildUspstfPreventiveCareModel(buildSamplePreventiveCareReport({
    uspstf_recommendations: {
      status: "ready",
      items: manyCards(5),
    },
  }));

  it("formats clinician header with recommendation count", () => {
    assert.equal(
      formatClinicianPreventiveHeader(readyModel),
      "USPSTF preventive recommendations (5)",
    );
    assert.equal(
      formatClinicianPreventiveHeader({ status: "unavailable", totalCount: 0 }),
      "USPSTF preventive recommendations",
    );
  });

  it("formats patient header and collapsed preview", () => {
    assert.equal(
      formatPatientPreventiveHeader(readyModel),
      "Screenings and preventive care to discuss with your doctor (5)",
    );
    assert.equal(
      formatPatientPreventiveCollapsedPreview(5),
      "5 preventive care recommendations are available based on the information in your profile.",
    );
    assert.equal(
      formatPatientPreventiveCollapsedPreview(1),
      "1 preventive care recommendation is available based on the information in your profile.",
    );
  });

  it("summarizes grade counts for collapsed clinician header", () => {
    assert.equal(summarizeUspstfGrades(readyModel.cards), "3 Grade A · 2 Grade B");
  });

  it("defaults clinician section expanded only when recommendations exist", () => {
    assert.equal(clinicianPreventiveSectionDefaultExpanded(readyModel), true);
    assert.equal(
      clinicianPreventiveSectionDefaultExpanded({ status: "unavailable", totalCount: 0 }),
      false,
    );
    assert.equal(
      clinicianPreventiveSectionDefaultExpanded({ status: "incomplete_profile", totalCount: 0 }),
      false,
    );
  });

  it("defaults patient section to collapsed", () => {
    assert.equal(patientPreventiveSectionDefaultExpanded(), false);
  });
});
