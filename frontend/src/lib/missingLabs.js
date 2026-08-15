export const LAB_FIELD_META = {
  egfr: { label: "eGFR", unit: "mL/min/1.73m²" },
  creatinine: { label: "Creatinine", unit: "mg/dL" },
  weight_kg: { label: "Weight", unit: "kg" },
  inr: { label: "INR", unit: "" },
  potassium: { label: "Potassium", unit: "mEq/L" },
  hba1c: { label: "HbA1c", unit: "%" },
  alt: { label: "ALT", unit: "U/L" },
  ast: { label: "AST", unit: "U/L" },
  sodium: { label: "Sodium", unit: "mEq/L" },
  crcl: { label: "CrCl", unit: "mL/min" },
};

export function missingLabsFromReport(report) {
  const summaryMissing = report?.summary?.missing_labs || [];
  if (summaryMissing.length) {
    return summaryMissing.filter((item) => item?.lab);
  }
  return (report?.summary?.data_quality?.missing || [])
    .filter((item) => item?.domain === "Labs" && item?.key)
    .map((item) => ({
      lab: item.key,
      label: item.label || item.key,
      reason: item.recommendation,
    }));
}

export function documentedLabsFromReport(report) {
  const labs = report?.summary?.patient?.labs || {};
  return Object.entries(labs)
    .filter(([, value]) => value != null && value !== "")
    .map(([lab, value]) => ({
      lab,
      label: LAB_FIELD_META[lab]?.label || lab,
      value,
    }));
}

export function intakeProfileFromReport(report, storedProfile = null) {
  if (storedProfile) {
    return {
      ...storedProfile,
      labs: { ...(storedProfile.labs || {}) },
    };
  }

  const summary = report?.summary || {};
  const patient = report?.result?.patient || {};
  const medications = (summary.medications || [])
    .map((med) => med?.generic_name || med?.raw_name || med?.name)
    .filter(Boolean);

  return {
    medications,
    age: summary.patient?.age ?? patient.age ?? null,
    sex: summary.patient?.sex ?? patient.sex ?? null,
    pregnant: patient.pregnant ?? null,
    breastfeeding: patient.breastfeeding ?? null,
    menopausal: patient.menopausal ?? null,
    conditions: patient.conditions || summary.patient?.conditions || [],
    allergies: patient.allergies || [],
    allergies_reviewed: true,
    labs: {
      ...(patient.labs || {}),
      ...(summary.patient?.labs || {}),
    },
    medFollowUps: {},
  };
}

export function applyLabsToProfile(profile, labDraft) {
  const labs = { ...(profile.labs || {}) };
  for (const [key, raw] of Object.entries(labDraft || {})) {
    const trimmed = String(raw ?? "").trim();
    if (!trimmed) continue;
    const value = Number(trimmed);
    if (!Number.isFinite(value)) continue;
    labs[key] = value;
  }
  return { ...profile, labs };
}

export function labFieldMeta(labKey) {
  const key = String(labKey || "").trim().toLowerCase();
  return LAB_FIELD_META[key] || {
    label: key.replace(/_/g, " ").replace(/\b\w/g, (ch) => ch.toUpperCase()),
    unit: "",
  };
}

/** Intake lab fields built from engine missing-lab findings. */
export function labFieldsFromMissingLabs(missingLabs) {
  return (missingLabs || [])
    .filter((item) => item?.lab)
    .map((item) => {
      const meta = labFieldMeta(item.lab);
      return {
        key: item.lab,
        label: item.label || meta.label,
        unit: meta.unit || undefined,
        why: item.reason,
      };
    });
}

export function mergeLabPanels(panels, missingLabs) {
  const base = Array.isArray(panels) ? panels : [];
  const existingKeys = new Set(
    base.flatMap((panel) => (panel.labs || []).map((lab) => lab.key)).filter(Boolean),
  );
  const extraLabs = labFieldsFromMissingLabs(missingLabs)
    .filter((field) => field.key && !existingKeys.has(field.key));
  if (extraLabs.length) {
    return [
      ...base,
      {
        id: "missing_labs",
        title: "Labs",
        labs: extraLabs,
      },
    ];
  }
  return base;
}
