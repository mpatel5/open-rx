/**
 * Synthetic clinician/patient payload for OpenRx Opioid Safety Trajectory demo.
 * Not a diagnosis. No addiction/OUD probability.
 */
export const OPIOID_SAFETY_TRAJECTORY_DEMO = {
  feature_name: "OpenRx Opioid Safety Trajectory",
  display: {
    state_label: "Increasing Risk",
    direction_label: "Worsening",
    disclaimer:
      "This finding summarizes opioid-related safety trajectory signals for clinical review. It does not diagnose opioid use disorder or misuse.",
  },
  assessment: {
    assessment_date: "2026-08-12",
    trajectory: "increasing_risk",
    direction: "worsening",
    data_completeness: "partial",
    missing: ["opioid_dose", "mme", "prior_overdose_history", "substance_use_history"],
    contributing_factors: [
      {
        factor_id: "opioid_benzo_overlap",
        status: "active",
        change: "new",
        label: "Opioid and benzodiazepine exposure overlap",
        clinical_role: "governed_escalator",
        medications: ["oxycodone", "lorazepam"],
      },
      {
        factor_id: "persistent_pain_despite_therapy",
        status: "active",
        change: "unchanged",
        label: "Persistent documented pain across observations",
        clinical_role: "observational_only",
      },
      {
        factor_id: "prolonged_opioid_exposure",
        status: "active",
        change: "unchanged",
        label: "Repeated opioid exposure across multiple observations",
        clinical_role: "observational_only",
      },
    ],
    clinical_considerations: [
      {
        category: "pain_underlying_condition",
        title: "Reassess the source of pain",
        items: [
          "Reassess the current pain diagnosis and whether symptoms have changed.",
          "Determine whether additional evaluation of the underlying pain condition is appropriate.",
        ],
      },
      {
        category: "opioid_safety",
        title: "Opioid safety",
        items: [
          "Review concurrent benzodiazepine or other CNS depressant exposure when present.",
          "Review naloxone consideration using existing OpenRx substance-related risk guidance when applicable.",
        ],
      },
    ],
    persistent_pain_panel: {
      title: "Persistent Pain / Further Evaluation",
      applicable: true,
      summary:
        "Summarizes available structured information to help ask: why is this patient still in pain?",
      fields: {
        current_pain_diagnosis: "Lumbar radiculopathy",
        pain_score_current: 7,
        pain_score_previous: 7,
        pain_trend: "unchanged",
        functional_status_current: "no_improvement",
        current_opioid_therapy: ["oxycodone"],
        physical_therapy: true,
      },
    },
    patient_presentation: {
      show: true,
      title: "Medication Safety",
      summary:
        "Your medication history includes changes that may be worth discussing with your healthcare professional.",
      bullets: [
        "how well your current treatment is controlling your pain",
        "how your medications are working together",
        "whether your treatment goals are being met",
        "whether other treatment approaches may help",
      ],
      actions: [
        { id: "review_with_clinician", label: "Review with my healthcare professional" },
        { id: "learn_opioid_safety", label: "Learn about opioid medication safety" },
        { id: "trusted_resources", label: "View trusted resources" },
      ],
    },
    rule_version: "opioid_safety_trajectory_v1",
    predictor_status: "disabled",
  },
  trajectory_history: [
    { assessment_date: "2026-01-15", trajectory: "insufficient_data" },
    { assessment_date: "2026-03-15", trajectory: "stable" },
    { assessment_date: "2026-05-15", trajectory: "stable" },
    { assessment_date: "2026-07-15", trajectory: "increasing_risk" },
    { assessment_date: "2026-08-12", trajectory: "increasing_risk" },
  ],
  what_changed: [
    {
      factor_id: "opioid_benzo_overlap",
      label: "Opioid and benzodiazepine exposure overlap",
      change: "new",
      clinical_role: "governed_escalator",
    },
  ],
  predictor: { status: "disabled", probability: null },
};
