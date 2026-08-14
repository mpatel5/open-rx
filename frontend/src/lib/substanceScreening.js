const SUBSTANCE_RISK_CATEGORIES = new Set([
  "substance_related_risk",
  "substance_combination_safety",
  "substance_medication_safety",
]);

const SUBSTANCE_EMPTY_STATUSES = new Set([
  "no_findings",
  "not_evaluated",
  "unavailable",
  "wired",
]);

export function isScreeningToolOffered(tool) {
  return Boolean(tool?.offered || tool?.optional_screening_available);
}

export function substanceRelatedRiskReportFromAnalysis(analysis) {
  return analysis?.result?.substance_related_risk_report
    || analysis?.substance_related_risk_report
    || null;
}

export function isSubstanceRelatedRiskAction(action) {
  const family = String(
    action?.finding_family
    || action?.extra?.finding_family
    || "",
  ).toLowerCase();
  if (family === "substance_related_risk") return true;
  const category = String(action?.category || action?.finding_type || "").toLowerCase();
  return SUBSTANCE_RISK_CATEGORIES.has(category);
}

function substanceSectionDefaultExpanded(governed, embeddedSection) {
  const display = governed?.display_config || {};
  if (display.collapsible_default_expanded === true) return true;
  if (embeddedSection?.collapsible_default_expanded === true) return true;

  const severity = String(
    governed?.summary?.overall_severity
    || governed?.overall_severity
    || governed?.priority
    || "",
  ).toLowerCase();
  if (severity === "high" || severity === "critical") return true;

  if (display.collapsible_default_expanded === false) return false;
  if (embeddedSection?.collapsible_default_expanded === false) return false;
  return false;
}

function buildAdditionalToolsFromScreeningOptions(screeningOptions) {
  return (screeningOptions || []).map((option) => ({
    instrument_id: option.instrument_id,
    tool_id: option.instrument_id,
    tool_kind: "screening_instrument",
    title: option.tool_card?.title || option.patient_title,
    description: option.tool_card?.description,
    offered: Boolean(option.offered),
    optional_screening_available: Boolean(option.optional_screening_available),
    declined_current_context: Boolean(option.declined_current_context),
    tool_card: option.tool_card || {},
    patient_title: option.patient_title,
    sex_pre_screen: option.sex_pre_screen || null,
  }));
}

function buildPatientSubstanceSectionFromGoverned(governed, embeddedSection = null) {
  if (!governed) return null;

  const patient = embeddedSection || governed.patient || {};
  const items = patient.items || [];
  const screeningResults = patient.screening_results || governed.screening_results || [];
  const screeningOptions = patient.screening_options || governed.screening_options || [];
  const status = String(governed.status || "").toLowerCase();
  const patientEducation = patient.patient_education || governed.patient_education || null;
  const patientEducationResources = patient.patient_education_resources
    || governed.patient_education_resources
    || patientEducation?.resources
    || [];

  const additionalTools = patient.additional_tools?.length
    ? patient.additional_tools
    : buildAdditionalToolsFromScreeningOptions(screeningOptions);
  const hasOfferedScreening = additionalTools.some(
    (tool) => tool.offered || tool.optional_screening_available,
  );

  const hasSafetyContent = items.length > 0 || screeningResults.length > 0;
  const hasEducationContent = patientEducationResources.length > 0;
  const intakeHandled = Boolean(
    patient.intake_taps_handled || governed.intake_taps_handled,
  );
  if (!hasSafetyContent && !hasEducationContent && !hasOfferedScreening && !intakeHandled) {
    return null;
  }
  if (
    !items.length
    && !hasOfferedScreening
    && !screeningResults.length
    && !intakeHandled
    && SUBSTANCE_EMPTY_STATUSES.has(status)
  ) {
    return null;
  }

  return {
    section_title: patient.section_title
      || governed.display_config?.patient_section_title
      || "Medicine and substance safety",
    items,
    screening_options: screeningOptions.filter(
      (option) => option.patient_title || option.tool_card?.title,
    ),
    additional_tools: additionalTools,
    optional_screening_available: patient.optional_screening_available
      ?? additionalTools.some((tool) => tool.optional_screening_available),
    intake_taps_handled: intakeHandled,
    screening_results: screeningResults,
    patient_education: patientEducation,
    patient_education_resources: patientEducationResources,
    collapsible_default_expanded: substanceSectionDefaultExpanded(governed, embeddedSection)
      || screeningResults.length > 0,
    summary: governed.summary || null,
    status: governed.status || null,
    evidence: governed.evidence || patient.evidence || [],
  };
}

/**
 * Canonical patient-facing substance section from governed analysis payload.
 */
export function patientSubstanceSectionFromAnalysis(analysis) {
  const governed = substanceRelatedRiskReportFromAnalysis(analysis);
  if (!governed) return null;

  const embedded = analysis?.result?.patient_report?.substance_related_risk;
  if (embedded) {
    return buildPatientSubstanceSectionFromGoverned(governed, embedded);
  }

  return buildPatientSubstanceSectionFromGoverned(governed);
}

export function actionsWithoutDedicatedSubstanceFindings(actions, substanceSection) {
  if (!substanceSection) return actions || [];
  if (!buildAdditionalToolsPresentation(substanceSection).showSection) {
    return actions || [];
  }
  return (actions || []).filter((action) => !isSubstanceRelatedRiskAction(action));
}

export function buildAdditionalToolsPresentation(section) {
  const items = section?.items || [];
  const tools = section?.additional_tools || section?.screening_options || [];
  const results = section?.screening_results || [];
  const patientEducationResources = section?.patient_education_resources
    || section?.patient_education?.resources
    || [];
  return {
    showSection: Boolean(
      items.length
      || tools.length
      || results.length
      || patientEducationResources.length
      || section?.intake_taps_handled,
    ),
    header: section?.section_title || "Medicine and substance safety",
    items,
    additionalTools: tools,
    screeningResults: results,
    patientEducation: section?.patient_education || null,
    patientEducationResources,
    optionalScreeningAvailable: Boolean(section?.optional_screening_available),
    intakeTapsHandled: Boolean(section?.intake_taps_handled),
  };
}

export function patientEducationPresentation(section) {
  const resources = section?.patient_education_resources
    || section?.patient_education?.resources
    || [];
  const education = section?.patient_education || {};
  return {
    showSection: resources.length > 0,
    sectionLabel: education.section_label || "Learn about medicine safety",
    viewResourcesLabel: education.view_resources_label || "View trusted resources",
    resources: resources.map((resource) => ({
      resourceId: resource.resource_id,
      title: resource.title,
      publisher: resource.publisher || "MedlinePlus",
      publisherAttribution:
        resource.publisher_attribution || "MedlinePlus, National Library of Medicine",
      topicUrl: resource.topic_url,
      learnTopics: resource.learn_topics || [],
      readLabel: resource.read_label || "Read trusted resource",
    })),
  };
}

export function buildPatientSubstanceRelatedRiskPresentation(section) {
  return buildAdditionalToolsPresentation(section || {});
}

export function shouldShowStartScreening(tool) {
  if (tool?.declined_current_context) return false;
  if (tool?.intake_completed) return false;
  return isScreeningToolOffered(tool);
}

export function screeningRoutePath(instrumentId, sessionId) {
  return `/patient/screening/${encodeURIComponent(instrumentId)}/session/${encodeURIComponent(sessionId)}`;
}

const SCREENING_ACCESS_PREFIX = "openrx-screening:";
const SCREENING_DECLINE_PREFIX = "openrx-screening-decline:";

export function saveScreeningSessionAccess(sessionId, access) {
  if (typeof sessionStorage === "undefined" || !sessionId || !access?.ownerToken) return;
  sessionStorage.setItem(
    `${SCREENING_ACCESS_PREFIX}${sessionId}`,
    JSON.stringify({
      ownerToken: access.ownerToken,
      instrumentId: access.instrumentId,
      presentation: access.presentation || null,
    }),
  );
}

export function loadScreeningSessionAccess(sessionId) {
  if (typeof sessionStorage === "undefined" || !sessionId) return null;
  const raw = sessionStorage.getItem(`${SCREENING_ACCESS_PREFIX}${sessionId}`);
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

export function declineContextKey({ instrumentId, clinicianReviewId, guestSessionId }) {
  return [instrumentId || "", clinicianReviewId || "", guestSessionId || ""].join(":");
}

const GUEST_CONTEXT_KEY = "openrx-screening-guest-context-id";

/** Durable guest context for decline/start when no clinician_review_id/patient_id exists. */
export function ensureGuestScreeningContextId() {
  if (typeof sessionStorage === "undefined") {
    return `guest-${Date.now()}`;
  }
  const existing = sessionStorage.getItem(GUEST_CONTEXT_KEY);
  if (existing) return existing;
  const next = `guest-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  sessionStorage.setItem(GUEST_CONTEXT_KEY, next);
  return next;
}

export function markScreeningDeclinedLocally(contextKey) {
  if (typeof sessionStorage === "undefined" || !contextKey) return;
  sessionStorage.setItem(`${SCREENING_DECLINE_PREFIX}${contextKey}`, "1");
}

export function isScreeningDeclinedLocally(contextKey) {
  if (typeof sessionStorage === "undefined" || !contextKey) return false;
  return sessionStorage.getItem(`${SCREENING_DECLINE_PREFIX}${contextKey}`) === "1";
}

export function usesFullScreenStepper(viewportWidth = 768) {
  if (typeof window !== "undefined" && window.matchMedia) {
    return window.matchMedia(`(max-width: ${viewportWidth}px)`).matches;
  }
  return false;
}

export function screeningPresentationFromOption(option) {
  const card = option?.tool_card || {};
  return {
    instrumentId: option?.instrument_id || option?.tool_id,
    title: card.title || option?.patient_title || option?.title,
    description: card.description,
    disclaimer: card.disclaimer,
    startLabel: card.start_label || "Start screening",
    declineLabel: card.decline_label || "Not now",
    officialSourceLabel: card.official_source_label || "View official source (opens in new tab)",
    officialSourceUrl: card.official_source_url,
    attributionLabel: card.attribution_label || option?.attribution_label || null,
    sexPreScreen: option?.sex_pre_screen || null,
    offered: shouldShowStartScreening(option),
    declinedCurrentContext: Boolean(option?.declined_current_context),
  };
}

/** Patient-facing substance class names for TAPS dimension ids. */
export const TAPS_DIMENSION_LABELS = {
  tobacco: "Tobacco",
  alcohol: "Alcohol",
  marijuana: "Marijuana",
  cocaine_meth: "Cocaine, crack, or methamphetamine",
  heroin: "Heroin",
  opioid_rx: "Prescription opioid pain relievers",
  sedative_rx: "Anxiety or sleep medications",
  stimulant_rx: "ADHD medications",
  other_recreational: "Other recreational drugs",
};

const BAND_EXPLANATIONS = [
  {
    id: "higher_risk",
    label: "Higher Risk",
    meaning: "Score of 2 or more for that substance in the past 3 months.",
  },
  {
    id: "problem_use",
    label: "Problem Use",
    meaning: "Score of 1 for that substance in the past 3 months.",
  },
  {
    id: "no_use",
    label: "No Use in Past 3 Months",
    meaning: "Score of 0 for that substance in the past 3 months.",
  },
];

export function tapsDimensionDisplayName(dimensionId, row = null) {
  if (row?.dimension_label || row?.display_name || row?.title) {
    return String(row.dimension_label || row.display_name || row.title);
  }
  const key = String(dimensionId || "").trim();
  if (TAPS_DIMENSION_LABELS[key]) return TAPS_DIMENSION_LABELS[key];
  if (!key) return "Substance";
  return key
    .split("_")
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

function bandRank(label) {
  const text = String(label || "").toLowerCase();
  if (text.includes("higher")) return 0;
  if (text.includes("problem")) return 1;
  if (text.includes("no use") || text.includes("no_use")) return 3;
  return 2;
}

export function completedScreeningPresentation(result) {
  if (!result) return null;
  const interpretation = result.interpretation || null;
  const byDimension = interpretation?.by_dimension || {};
  const dimensionRows = Object.values(byDimension)
    .map((row) => {
      const bandLabel = row?.label || row?.band_id;
      if (!bandLabel) return null;
      const dimensionId = row?.dimension_id || row?.dimension || "";
      const name = tapsDimensionDisplayName(dimensionId, row);
      return {
        dimensionId: String(dimensionId || ""),
        name,
        bandLabel: String(bandLabel),
        line: `${name} — ${bandLabel}`,
        rank: bandRank(bandLabel),
        score: row?.score,
      };
    })
    .filter(Boolean)
    .sort((a, b) => a.rank - b.rank || a.name.localeCompare(b.name));

  const elevated = dimensionRows.filter((row) => row.rank <= 1);
  const displayRows = elevated.length ? elevated : dimensionRows;
  const dimensionLines = displayRows.map((row) => row.line);

  const higherCount = dimensionRows.filter((row) => row.rank === 0).length;
  const problemCount = dimensionRows.filter((row) => row.rank === 1).length;
  // Patient-facing summary follows NIDA's patient framing: explain that answers
  // help a healthcare provider guide care, without scoring jargon like
  // "Higher Risk" / "Problem Use" (those labels are for clinicians).
  let summary = null;
  if (higherCount && problemCount) {
    summary = (
      `Your answers suggest ${higherCount} ${higherCount === 1 ? "area" : "areas"} `
      + "that may need a closer look with your healthcare provider, and "
      + `${problemCount} ${problemCount === 1 ? "area" : "areas"} with some recent use `
      + "to review together. Please consult your provider to discuss your responses. "
      + "This screening is not a diagnosis."
    );
  } else if (higherCount) {
    summary = (
      `Your answers suggest ${higherCount} ${higherCount === 1 ? "area" : "areas"} `
      + "that may need a closer look with your healthcare provider. "
      + "Please consult your provider to discuss your responses. "
      + "This screening is not a diagnosis."
    );
  } else if (problemCount) {
    summary = (
      `Your answers suggest ${problemCount} ${problemCount === 1 ? "area" : "areas"} `
      + "with some recent use that is worth discussing with your healthcare provider. "
      + "Please consult your provider to discuss your responses. "
      + "This screening is not a diagnosis."
    );
  } else if (dimensionRows.length) {
    summary = (
      "Based on your answers, no recent substance-use concerns were flagged by this screening. "
      + "You can still discuss your responses with your healthcare provider if you have questions. "
      + "This screening is not a diagnosis."
    );
  }

  const clinicianSummary = higherCount && problemCount
    ? `Higher Risk in ${higherCount} ${higherCount === 1 ? "area" : "areas"}, Problem Use in ${problemCount}.`
    : higherCount
      ? `Higher Risk was flagged in ${higherCount} ${higherCount === 1 ? "area" : "areas"}.`
      : problemCount
        ? `Problem Use was flagged in ${problemCount} ${problemCount === 1 ? "area" : "areas"}.`
        : (dimensionRows.length
          ? "No past-3-month substance use was flagged by this screening."
          : null);

  const officialSourceUrl = result.source_provenance?.official_source_url
    || result.official_source_url
    || null;
  const instrumentLabel = result.instrument_title
    || result.attribution_label
    || (String(result.instrument_id || "").includes("taps")
      ? "NIDA TAPS Tool"
      : null);

  return {
    title: result.patient_title || result.title || "Screening completed",
    instrument: result.instrument_id,
    instrumentLabel,
    completedAt: result.completed_at,
    summary,
    clinicianSummary,
    sourceDefinedResult: result.source_defined_result
      || (dimensionLines.length ? dimensionLines.join(" · ") : null),
    dimensionLines,
    dimensionRows: displayRows,
    allDimensionRows: dimensionRows,
    recommendedNextStep: result.recommended_next_step,
    disclaimer: result.disclaimer || "This screening is not a diagnosis.",
    showNumericScore: Boolean(result.show_numeric_score),
    score: result.show_numeric_score ? result.score : null,
    viewDetailsLabel: result.view_details_label || "View screening details",
    hideDetailsLabel: "Hide screening details",
    discussWithClinicianLabel: result.discuss_with_clinician_label || "Discuss with clinician",
    bandExplanations: BAND_EXPLANATIONS,
    officialSourceUrl,
    officialSourceLabel: result.official_source_label
      || "View official NIDA TAPS source (opens in new tab)",
    interpretation,
  };
}

export function scrollToClinicianDiscussionTarget() {
  if (typeof document === "undefined") return false;
  const target = document.getElementById("patient-questions-to-ask")
    || document.getElementById("questions-for-your-doctor")
    || document.querySelector(".patient-ask-cards")
    || document.querySelector(".patient-cta");
  if (!target) return false;
  target.scrollIntoView({ behavior: "smooth", block: "start" });
  if (typeof target.focus === "function") {
    try {
      target.focus({ preventScroll: true });
    } catch {
      // ignore focus failures on non-focusable nodes
    }
  }
  return true;
}
