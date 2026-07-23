import { clinicianCaseLabel, normalizeCaseName } from "./clinicianCases.js";

const PATIENT_CASES_KEY = "openrx.patient_cases";
export const MAX_PATIENT_CASES = 25;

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
}) {
  const profile = intakeProfile || analysis?.intakeProfile || null;
  const report = profile ? { ...analysis, intakeProfile: profile } : analysis;
  const resolvedName = normalizeCaseName(name) || patientCaseLabel(analysis, profile);
  return {
    id: id || `review-${Date.now()}`,
    savedAt: new Date().toISOString(),
    name: resolvedName,
    medCount: analysis?.summary?.medication_count ?? profile?.medications?.length ?? null,
    risk: analysis?.summary?.risk?.display || null,
    helpIntent,
    findingsVariant,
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
      }));
      localStorage.setItem(PATIENT_CASES_KEY, JSON.stringify(slim));
      return slim;
    } catch {
      return loadPatientCases();
    }
  }
}
