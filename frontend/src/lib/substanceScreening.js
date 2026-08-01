export function isScreeningToolOffered(tool) {
  return Boolean(tool?.offered || tool?.optional_screening_available);
}

export function buildAdditionalToolsPresentation(section) {
  const items = section?.items || [];
  const tools = section?.additional_tools || section?.screening_options || [];
  const results = section?.screening_results || [];
  return {
    showSection: Boolean(items.length || tools.length || results.length),
    header: section?.section_title || "Medicine and substance safety",
    items,
    additionalTools: tools,
    screeningResults: results,
    optionalScreeningAvailable: Boolean(section?.optional_screening_available),
  };
}

export function shouldShowStartScreening(tool) {
  return isScreeningToolOffered(tool);
}

export function screeningRoutePath(instrumentId, sessionId) {
  return `/patient/screening/${encodeURIComponent(instrumentId)}/session/${encodeURIComponent(sessionId)}`;
}

const SCREENING_ACCESS_PREFIX = "openrx-screening:";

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

export function usesFullScreenStepper(viewportWidth = 768) {
  if (typeof window !== "undefined" && window.matchMedia) {
    return window.matchMedia(`(max-width: ${viewportWidth}px)`).matches;
  }
  return false;
}

export function screeningPresentationFromOption(option) {
  const card = option?.tool_card || {};
  return {
    instrumentId: option?.instrument_id,
    title: card.title || option?.patient_title || option?.title,
    description: card.description,
    disclaimer: card.disclaimer,
    startLabel: card.start_label || "Start screening",
    declineLabel: card.decline_label || "Not now",
    officialSourceLabel: card.official_source_label || "View official source (opens in new tab)",
    officialSourceUrl: card.official_source_url,
    offered: shouldShowStartScreening(option),
  };
}

export function completedScreeningPresentation(result) {
  if (!result) return null;
  return {
    title: result.patient_title || result.title || "Screening completed",
    instrument: result.instrument_id,
    completedAt: result.completed_at,
    sourceDefinedResult: result.source_defined_result,
    recommendedNextStep: result.recommended_next_step,
    disclaimer: result.disclaimer || "This screening is not a diagnosis.",
    showNumericScore: Boolean(result.show_numeric_score),
    score: result.show_numeric_score ? result.score : null,
    viewDetailsLabel: result.view_details_label,
    discussWithClinicianLabel: result.discuss_with_clinician_label,
    interpretation: result.interpretation || null,
  };
}
