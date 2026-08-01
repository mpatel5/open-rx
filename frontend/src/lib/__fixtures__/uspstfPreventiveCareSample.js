export const sampleUspstfItems = [
  {
    id: 1,
    title_html: "<b>Breast Cancer Screening</b>",
    text_html: "<p>Screen women aged 40 to 74 years for breast cancer.</p>",
    grade: "B",
    topic: "Breast Cancer",
    url: "https://www.uspreventiveservicestaskforce.org/uspstf/recommendation/breast-cancer-screening",
  },
  {
    id: 2,
    title_html: "<p><strong>Tobacco cessation</strong></p>",
    text_html: "<p>Provide tobacco cessation interventions.</p>",
    grade: "A",
    topic: "Tobacco",
    url: "https://www.uspreventiveservicestaskforce.org/uspstf/recommendation/tobacco-use-in-adults",
  },
];

export function buildSamplePreventiveCareReport(overrides = {}) {
  return {
    uspstf_status: "ready",
    primary_prevention: [],
    uspstf_recommendations: {
      status: "ready",
      citation:
        "U.S. Preventive Services Task Force. Recommendation text reproduced verbatim from the authorized Prevention TaskForce API.",
      copyright_notice_url:
        "https://www.uspreventiveservicestaskforce.org/uspstf/recommendation-topics/copyright-notice",
      retrieved_at: "2026-08-01T01:34:01Z",
      dataset_version: "json-1|||||||1785524922",
      items: sampleUspstfItems,
      recommendation_count: sampleUspstfItems.length,
    },
    ...overrides,
  };
}
