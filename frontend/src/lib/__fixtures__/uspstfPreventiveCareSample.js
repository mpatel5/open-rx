export const sampleUspstfItems = [
  {
    id: 1,
    title_html: "<b>Cervical Cancer: Screening -- Women aged 21 to 65 years</b>",
    text_html: "<p>The USPSTF recommends screening for cervical cancer every 3 years with cervical cytology alone in women aged 21 to 29 years.</p>",
    grade: "A",
    topic: "Cervical Cancer: Screening",
    url: "https://www.uspreventiveservicestaskforce.org/uspstf/recommendation/cervical-cancer-screening",
    consumer: {
      title_html: "<p>Cervical Cancer: Screening</p>",
      summary_html: "<p>The USPSTF recommends screening for cervical cancer every 3 years with cervical cytology alone in women aged 21 to 29 years.</p>",
      text_html: "",
      url: "https://www.uspreventiveservicestaskforce.org/uspstf/recommendation/cervical-cancer-screening",
      material_title: "Cervical Cancer Screening: What You Should Know",
      material_type: "consumer_tool",
    },
  },
  {
    id: 2,
    title_html: "<p><strong>Tobacco Use in Adults: Counseling</strong></p>",
    text_html: "<p>The USPSTF recommends that clinicians provide tobacco cessation interventions.</p>",
    grade: "A",
    topic: "Tobacco Use in Adults",
    url: "https://www.uspreventiveservicestaskforce.org/uspstf/recommendation/tobacco-use-in-adults",
    consumer: {
      title_html: "<p>Tobacco Use in Adults</p>",
      summary_html: "<p>Quitting tobacco can improve your health. Talk with your doctor about support options.</p>",
      text_html: "",
      url: "https://www.uspreventiveservicestaskforce.org/uspstf/recommendation/tobacco-use-in-adults",
      material_title: "Tobacco Use in Adults: What You Should Know",
      material_type: "consumer_tool",
    },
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
