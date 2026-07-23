const CLINICIAN_CASES_KEY = "openrx.clinician_cases";
export const MAX_CLINICIAN_CASES = 25;

export function clinicianCaseLabel(analysis, profile) {
  const patient = analysis?.summary?.patient || {};
  if (patient.name && patient.name !== "Unknown patient") {
    const bits = [patient.name];
    if (patient.age != null) bits.push(String(patient.age));
    if (patient.sex) bits.push(patient.sex === "female" ? "F" : "M");
    return bits.join(" · ");
  }

  const meds = (profile?.medications || [])
    .map((item) => (typeof item === "string" ? item : item?.name))
    .filter(Boolean);
  if (meds.length) {
    const preview = meds.slice(0, 2).join(", ");
    return meds.length > 2 ? `${preview} +${meds.length - 2}` : preview;
  }

  return "Saved case";
}

export function normalizeCaseName(name) {
  const trimmed = String(name || "").trim();
  return trimmed || null;
}

export function buildClinicianCase({ id, analysis, intakeProfile, name }) {
  const profile = intakeProfile || analysis?.intakeProfile || null;
  const report = profile ? { ...analysis, intakeProfile: profile } : analysis;
  const resolvedName = normalizeCaseName(name) || clinicianCaseLabel(analysis, profile);
  return {
    id: id || `case-${Date.now()}`,
    savedAt: new Date().toISOString(),
    name: resolvedName,
    medCount: analysis?.summary?.medication_count ?? profile?.medications?.length ?? null,
    risk: analysis?.summary?.risk?.display || null,
    report,
    intakeProfile: profile,
  };
}

export function loadClinicianCases() {
  try {
    return JSON.parse(localStorage.getItem(CLINICIAN_CASES_KEY)) || [];
  } catch {
    return [];
  }
}

export function deleteClinicianCase(id) {
  const cases = loadClinicianCases().filter((item) => item.id !== id);
  try {
    localStorage.setItem(CLINICIAN_CASES_KEY, JSON.stringify(cases));
  } catch {
    return loadClinicianCases();
  }
  return cases;
}

export function upsertClinicianCase(entry) {
  const cases = [
    entry,
    ...loadClinicianCases().filter((item) => item.id !== entry.id),
  ].slice(0, MAX_CLINICIAN_CASES);
  try {
    localStorage.setItem(CLINICIAN_CASES_KEY, JSON.stringify(cases));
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
      localStorage.setItem(CLINICIAN_CASES_KEY, JSON.stringify(slim));
      return slim;
    } catch {
      return loadClinicianCases();
    }
  }
}
