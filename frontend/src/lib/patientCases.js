import { clinicianCaseLabel, normalizeCaseName } from "./clinicianCases.js";

const PATIENT_CASES_KEY = "openrx.patient_cases";
export const MAX_PATIENT_CASES = 25;

const HELP_INTENT_SAVE_LABELS = {
  review_all: "Medication review",
  questions: "Medication question",
  side_effect: "Side effect question",
  new_med: "New medication check",
  lower_cost: "Lower-cost options",
};

export function patientCaseDefaultName({
  helpIntent = null,
  medication = null,
  analysis = null,
  profile = null,
} = {}) {
  const base = HELP_INTENT_SAVE_LABELS[helpIntent] || "Saved session";
  const med = String(medication || "").trim();
  if (med) return `${base} · ${med}`;
  if (analysis) return patientCaseLabel(analysis, profile);
  return base;
}

export function isPatientCaseOpenable(entry) {
  if (!entry) return false;
  if (entry.sessionType === "qa") return Array.isArray(entry.messages) && entry.messages.length > 0;
  return Boolean(entry.report);
}

export function patientCaseLabel(analysis, profile) {
  return clinicianCaseLabel(analysis, profile);
}

export function buildPatientCase({
  id,
  analysis,
  intakeProfile,
  name,
  helpIntent = null,
  findingsVariant = "full",
  sessionType = "analysis",
  messages = null,
  qaMeta = null,
}) {
  const profile = intakeProfile || analysis?.intakeProfile || null;
  const isQa = sessionType === "qa";
  const report = isQa ? null : (profile ? { ...analysis, intakeProfile: profile } : analysis);
  const resolvedName = normalizeCaseName(name)
    || patientCaseDefaultName({
      helpIntent,
      medication: qaMeta?.medication,
      analysis,
      profile,
    });
  return {
    id: id || `review-${Date.now()}`,
    savedAt: new Date().toISOString(),
    name: resolvedName,
    sessionType: isQa ? "qa" : "analysis",
    medCount: isQa
      ? (qaMeta?.medication ? 1 : null)
      : (analysis?.summary?.medication_count ?? profile?.medications?.length ?? null),
    risk: isQa ? null : (analysis?.summary?.risk?.display || null),
    helpIntent,
    findingsVariant,
    messages: isQa ? messages : null,
    qaMeta: isQa ? qaMeta : null,
    report,
    intakeProfile: profile,
  };
}

export function loadPatientCases() {
  try {
    return JSON.parse(localStorage.getItem(PATIENT_CASES_KEY)) || [];
  } catch {
    return [];
  }
}

export function deletePatientCase(id) {
  const cases = loadPatientCases().filter((item) => item.id !== id);
  try {
    localStorage.setItem(PATIENT_CASES_KEY, JSON.stringify(cases));
  } catch {
    return loadPatientCases();
  }
  return cases;
}

export function upsertPatientCase(entry) {
  const cases = [
    entry,
    ...loadPatientCases().filter((item) => item.id !== entry.id),
  ].slice(0, MAX_PATIENT_CASES);
  try {
    localStorage.setItem(PATIENT_CASES_KEY, JSON.stringify(cases));
    return cases;
  } catch {
    try {
      const slim = cases.map((item) => ({
        ...item,
        report: item.report
          ? {
            summary: item.report.summary,
            result: item.report.result,
            intakeProfile: item.intakeProfile,
          }
          : null,
        messages: item.messages?.map((message) => ({
          id: message.id,
          role: message.role,
          kind: message.kind,
          text: message.text,
          evidence: message.evidence,
        })) || null,
      }));
      localStorage.setItem(PATIENT_CASES_KEY, JSON.stringify(slim));
      return slim;
    } catch {
      return loadPatientCases();
    }
  }
}
