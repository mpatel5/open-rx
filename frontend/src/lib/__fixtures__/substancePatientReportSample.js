export function buildSampleSubstancePatientReport(overrides = {}) {
  const items = overrides.items ?? [
    {
      finding_kind: "clinical_safety_finding",
      what_openrx_detected: "Medicine combination safety",
      why_it_may_matter: "Some medicine combinations can increase sedation or breathing risk.",
      source_supported_next_step: "Ask your clinician whether both medicines are still needed.",
      optional_screening_available: false,
      clinician_review_required: true,
    },
  ];

  const screeningOptions = overrides.screening_options ?? [
    {
      instrument_id: "inst_nida_taps_v1",
      offered: false,
      optional_screening_available: false,
      patient_title: "Optional confidential screening",
      tool_card: {
        title: "Optional confidential screening",
        description: "Answer a short set of questions about tobacco, alcohol, and other substance use.",
        start_label: "Start screening",
        decline_label: "Not now",
        official_source_label: "View official source (opens in new tab)",
        official_source_url: "https://nida.nih.gov/taps2",
      },
    },
  ];

  const substanceReport = {
    status: overrides.status ?? "active",
    summary: overrides.summary ?? {
      finding_count: items.length,
      overall_severity: overrides.overall_severity ?? "moderate",
    },
    display_config: {
      patient_section_title: "Medicine and substance safety",
      collapsible_default_expanded: overrides.collapsible_default_expanded ?? false,
      ...(overrides.display_config || {}),
    },
    patient: {
      section_title: "Medicine and substance safety",
      items,
    },
    screening_options: screeningOptions,
    screening_results: overrides.screening_results ?? [],
    patient_education: overrides.patient_education ?? {
      section_label: "Learn about medicine safety",
      view_resources_label: "View trusted resources",
      resources: overrides.patient_education_resources ?? [
        {
          resource_id: "medlineplus_opioids_oud",
          title: "Opioids and Opioid Use Disorder",
          publisher: "MedlinePlus",
          publisher_attribution: "MedlinePlus, National Library of Medicine",
          topic_url: "https://medlineplus.gov/opioidsandopioidusedisorderoud.html",
          learn_topics: [
            "What opioids are",
            "Common prescription opioids",
            "Risks of opioid use",
          ],
          read_label: "Read trusted resource",
        },
      ],
    },
    patient_education_resources: overrides.patient_education_resources ?? [
      {
        resource_id: "medlineplus_opioids_oud",
        title: "Opioids and Opioid Use Disorder",
        publisher: "MedlinePlus",
        publisher_attribution: "MedlinePlus, National Library of Medicine",
        topic_url: "https://medlineplus.gov/opioidsandopioidusedisorderoud.html",
        learn_topics: [
          "What opioids are",
          "Common prescription opioids",
          "Risks of opioid use",
        ],
        read_label: "Read trusted resource",
      },
    ],
    evidence: overrides.evidence ?? [],
    ...overrides.substance_report,
  };

  return {
    summary: {
      medication_count: 2,
      patient: { age: 40 },
      actions: overrides.actions ?? [
        {
          id: "substance-combo-1",
          priority: "High",
          category: "substance_combination_safety",
          finding_family: "substance_related_risk",
          medication: "Oxycodone And Acetaminophen",
          plain_language: "Some medicine combinations can increase sedation or breathing risk.",
        },
        {
          id: "med-review-1",
          priority: "Medium",
          category: "medication_review",
          medication: "Xanax",
          plain_language: "Your doctor should review your medicines to make sure each one is still needed.",
        },
      ],
      ...(overrides.summary || {}),
    },
    result: {
      patient_report: {
        substance_related_risk: overrides.patient_section ?? {
          section_title: "Medicine and substance safety",
          items,
          additional_tools: screeningOptions.map((option) => ({
            instrument_id: option.instrument_id,
            tool_kind: "screening_instrument",
            title: option.tool_card?.title,
            offered: option.offered,
            optional_screening_available: option.optional_screening_available,
            tool_card: option.tool_card,
          })),
          optional_screening_available: false,
          screening_results: overrides.screening_results ?? [],
          patient_education: substanceReport.patient_education,
          patient_education_resources: substanceReport.patient_education_resources,
          collapsible_default_expanded: overrides.collapsible_default_expanded ?? false,
        },
      },
      substance_related_risk_report: substanceReport,
      ...(overrides.result || {}),
    },
    ...overrides.analysis,
  };
}
