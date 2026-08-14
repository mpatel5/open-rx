/**
 * Patient medication-review presentation helpers:
 * intake enrichment, section ordering, completeness, ask-card inputs.
 */

import { pregnancyIntakeApplicable } from "./pregnancyIntake.js";
import { attachTapsIntakeToAnalysis } from "./tapsIntake.js";

const SEVERE_REACTION_RE = /anaphylaxis|trouble breathing|wheezing|swelling of the face|tongue|throat/i;
const CLINICIAN_UNAWARE_RE = /^(no|n)$/i;

function titleCaseMed(name) {
  const raw = String(name || "").trim();
  if (!raw) return null;
  if (/^[A-Z0-9]{2,6}$/.test(raw)) return raw;
  return raw.charAt(0).toUpperCase() + raw.slice(1);
}

function actionBlob(action) {
  return [
    action?.category,
    action?.finding_type,
    action?.headline,
    action?.action,
    action?.reason,
    action?.plain_language,
    action?.urgency,
    action?.priority,
  ]
    .map((v) => String(v || "").toLowerCase())
    .join(" ");
}

export function isSevereAllergyReaction(allergyDetails) {
  const reactions = allergyDetails?.reactions || [];
  return reactions.some((item) => SEVERE_REACTION_RE.test(String(item || "")));
}

export function collectAllergyDetailBags(profile) {
  const bags = [];
  for (const details of Object.values(profile?.allergyDetailsByMed || {})) {
    if (details) bags.push(details);
  }
  for (const answers of Object.values(profile?.medFollowUps || {})) {
    const reactions = Array.isArray(answers?.allergy_reaction) ? answers.allergy_reaction : [];
    if (!reactions.length) continue;
    bags.push({
      reactions,
      timing: answers.allergy_timing,
      emergency: answers.allergy_emergency,
      when: answers.allergy_when,
      rechallenge: answers.allergy_rechallenge,
      otherDescription: answers.allergy_reaction_other,
    });
  }
  if (profile?.allergyDetails) bags.push(profile.allergyDetails);
  return bags;
}

export function profileHasSevereAllergyReaction(profile) {
  return collectAllergyDetailBags(profile).some((details) => isSevereAllergyReaction(details));
}

export function clinicianUnawareOfAllergy(medFollowUps) {
  for (const answers of Object.values(medFollowUps || {})) {
    const value = answers?.allergy_clinician_aware;
    if (value != null && CLINICIAN_UNAWARE_RE.test(String(value).trim())) {
      return true;
    }
  }
  return false;
}

export function medicationsWithClinicianUnaware(medFollowUps) {
  const meds = [];
  for (const [medication, answers] of Object.entries(medFollowUps || {})) {
    const value = answers?.allergy_clinician_aware;
    if (value != null && CLINICIAN_UNAWARE_RE.test(String(value).trim())) {
      meds.push(medication);
    }
  }
  return meds;
}

function dailymedSearchUrl(medication) {
  const query = encodeURIComponent(String(medication || "").trim());
  return `https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=all&query=${query}`;
}

function allergyFindingForMedication(analysis, medication) {
  const medKey = String(medication || "").toLowerCase();
  const medToken = medKey.split(/\s+/)[0];
  return (analysis?.summary?.actions || []).find((action) => {
    const type = String(action?.finding_type || action?.category || "").toLowerCase();
    if (!type.includes("allerg")) return false;
    const actionMed = String(action?.medication || action?.display_name || "").toLowerCase();
    if (!actionMed) return false;
    return (
      actionMed === medKey
      || actionMed.includes(medToken)
      || medKey.includes(actionMed.split(/\s+/)[0])
    );
  }) || null;
}

function immediateAllergyEvidence(matched, medication) {
  const referenceUrl = matched?.reference_url
    || matched?.evidence_url
    || (matched?.evidence || []).find((item) => item?.reference_url || item?.url)?.reference_url
    || (matched?.evidence || []).find((item) => item?.reference_url || item?.url)?.url
    || dailymedSearchUrl(medication);

  const evidence = Array.isArray(matched?.evidence) && matched.evidence.length
    ? matched.evidence
    : [{
      source: "FDA DailyMed",
      section: matched?.section || "contraindications",
      reference_url: referenceUrl,
      role: "primary",
    }];

  const supporting = Array.isArray(matched?.supporting_references)
    ? matched.supporting_references
    : [];

  return { referenceUrl, evidence, supporting };
}

/**
 * Elevate severe allergy + clinician-unaware answers into an Immediate Action.
 * Always carries DailyMed provenance + clickable sources.
 */
export function buildImmediateAllergyAction(profile, analysis = null) {
  if (!profileHasSevereAllergyReaction(profile)) return null;
  const unawareMeds = medicationsWithClinicianUnaware(profile?.medFollowUps);
  if (!unawareMeds.length) return null;

  const allergy = (profile?.allergies || [])[0] || "this allergy";
  const allergyLabel = typeof allergy === "object"
    ? (allergy.allergy || allergy.reported_allergen || allergy.normalized_name || "this allergy")
    : allergy;
  const med = titleCaseMed(unawareMeds[0]) || unawareMeds[0];
  const reactionBag = collectAllergyDetailBags(profile).find((details) => (
    isSevereAllergyReaction(details)
  ));
  const reaction = (reactionBag?.reactions || []).find((r) => (
    SEVERE_REACTION_RE.test(String(r || ""))
  )) || "a severe allergic reaction";

  const matched = allergyFindingForMedication(analysis, med);
  const { referenceUrl, evidence, supporting } = immediateAllergyEvidence(matched, med);

  return {
    id: `immediate-allergy-${String(med).toLowerCase().replace(/\s+/g, "-")}`,
    priority: "Critical",
    urgency: "Immediate",
    category: "allergy",
    finding_type: "allergy_conflict",
    section: "immediate",
    medication: matched?.display_name || matched?.medication || med,
    action: `Immediate action: review ${med} with your clinician`,
    reason: (
      `You reported ${reaction} related to ${allergyLabel} and said the clinician who `
      + `prescribed ${med} may not know about this allergy.`
    ),
    plain_language: (
      `You previously experienced ${String(reaction).toLowerCase()} and are taking ${med}. `
      + `Tell the prescribing clinician about this allergy right away before the next dose when possible.`
    ),
    evidence_domain: matched?.evidence_domain || "Medication Safety",
    evidence_source: matched?.evidence_source || "DailyMed",
    evidence,
    supporting_references: supporting,
    reference_url: referenceUrl,
    evidence_url: referenceUrl,
    medlineplus_status: matched?.medlineplus_status,
    document_title: matched?.document_title || matched?.label_title || med,
    label_section: matched?.section || "contraindications",
  };
}

export function enrichAnalysisWithIntake(analysis, profile) {
  if (!analysis?.summary) return analysis;
  const withTaps = attachTapsIntakeToAnalysis(analysis, {
    tapsStatus: profile?.tapsStatus,
    tapsResult: profile?.tapsResult,
  });
  const immediate = buildImmediateAllergyAction(profile, withTaps);
  if (!immediate) {
    return {
      ...withTaps,
      summary: {
        ...withTaps.summary,
        intake_profile: profile || null,
      },
    };
  }

  const actions = [...(withTaps.summary.actions || [])];
  if (!actions.some((a) => a.id === immediate.id)) {
    actions.unshift(immediate);
  }

  const keyMessages = [
    immediate.plain_language,
    ...((withTaps.summary.patient_messages?.key_messages) || []),
  ].filter((msg, index, arr) => msg && arr.indexOf(msg) === index);

  return {
    ...withTaps,
    summary: {
      ...withTaps.summary,
      actions,
      intake_profile: profile || null,
      patient_messages: {
        ...(withTaps.summary.patient_messages || {}),
        key_messages: keyMessages,
      },
    },
  };
}

export function categorizeFindingSection(action) {
  if (action?.section) return action.section;
  const blob = actionBlob(action);
  const urgency = String(action?.urgency || "").toLowerCase();
  const priority = String(action?.priority || "").toLowerCase();

  if (
    urgency === "immediate"
    || priority === "critical"
    || (/allerg/.test(blob) && /anaphylaxis|severe|hypersensitiv/.test(blob))
  ) {
    return "immediate";
  }
  if (/monitor|lab|kidney|renal|egfr|creatinine|liver|hepatic|ast|alt|inr|potassium/.test(blob)) {
    return "monitoring";
  }
  if (/optim|deprescrib|duplicate|guideline|simplify|pill burden|sglt2/.test(blob)) {
    return "optimization";
  }
  if (/cost|price|copay|savings/.test(blob)) {
    return "cost";
  }
  return "medication";
}

const SECTION_META = [
  { id: "immediate", title: "Immediate Findings" },
  { id: "medication", title: "Medication Findings" },
  { id: "monitoring", title: "Monitoring" },
  { id: "optimization", title: "Optimization" },
  { id: "cost", title: "Cost" },
];

function severityToPatientPriority(severity) {
  const value = String(severity || "").toLowerCase();
  if (value === "critical" || value === "high") return "High";
  if (value === "medium") return "Medium";
  return "Low";
}

function medicationFromClinicalFinding(finding) {
  const medFact = (finding?.patientFacts || finding?.patient_facts || []).find(
    (fact) => String(fact?.type || "").toLowerCase() === "medication"
  );
  return medFact?.displayName || medFact?.display_name || null;
}

function dailyMedSearchUrl(medication) {
  const query = String(medication || "").trim();
  if (!query) return "https://dailymed.nlm.nih.gov/";
  return `https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=all&query=${encodeURIComponent(query)}`;
}

/** MedlinePlus Connect application URL — redirects to the best patient drug page. */
function medlinePlusConnectUrl(medication) {
  const query = String(medication || "").trim();
  if (!query) return "https://medlineplus.gov/druginformation.html";
  const params = new URLSearchParams({
    "mainSearchCriteria.v.cs": "2.16.840.1.113883.6.69",
    "mainSearchCriteria.v.dn": query,
    "informationRecipient.languageCode.c": "en",
  });
  return `https://connect.medlineplus.gov/application?${params.toString()}`;
}

function evidenceItemBlob(item) {
  return [
    item?.source,
    item?.sourceTitle,
    item?.sourceType,
    item?.source_type,
    item?.type,
    item?.url,
    item?.reference_url,
    item?.source_url,
  ]
    .map((value) => String(value || "").toLowerCase())
    .join(" ");
}

function hasMedlinePlusEvidence(action) {
  const items = [
    ...(action?.evidence || []),
    ...(action?.supporting_references || []),
  ];
  if (items.some((item) => /medlineplus|medline plus/.test(evidenceItemBlob(item)))) {
    return true;
  }
  const meta = `${action?.evidence_source || ""} ${action?.reference_url || ""} ${action?.evidence_url || ""}`;
  return /medlineplus|medline plus/.test(meta.toLowerCase());
}

/**
 * Patient Medication Findings should always expose MedlinePlus patient education
 * alongside DailyMed (or other primary clinical sources) when a medication is known.
 */
export function ensureMedlinePlusPatientEvidence(action) {
  if (!action || typeof action !== "object") return action;
  const medication = String(action.medication || action.display_name || "").trim();
  if (!medication || /^a medicine$/i.test(medication)) return action;
  if (hasMedlinePlusEvidence(action)) return action;

  const supporting = Array.isArray(action.supporting_references)
    ? [...action.supporting_references]
    : [];
  supporting.push({
    source: "MedlinePlus",
    section: "Patient drug information",
    document_title: medication,
    reference_url: medlinePlusConnectUrl(medication),
    role: "patient_education",
  });
  return {
    ...action,
    supporting_references: supporting,
  };
}

/**
 * Map canonical clinical_findings into the legacy patient action shape used by
 * PatientFindingCards (title, plain_language, evidence links).
 */
export function clinicalFindingsToPatientActions(findings) {
  return (findings || []).map((finding, index) => {
    const medication = medicationFromClinicalFinding(finding)
      || finding?.medication
      || finding?.title
      || "A medicine";
    const evidence = (finding?.evidence || []).map((item, evidenceIndex) => {
      const source = item.sourceTitle
        || item.source
        || item.sourceType
        || item.source_type
        || "FDA DailyMed";
      const url = item.url
        || item.reference_url
        || item.source_url
        || item.canonicalUrl
        || dailyMedSearchUrl(medication);
      return {
        ...item,
        source,
        url,
        section: item.sectionTitle || item.section || item.section_name || null,
        excerpt: item.excerpt || null,
        id: item.id || `ev_${finding?.id || index}_${evidenceIndex}`,
      };
    });
    if (!evidence.length) {
      evidence.push({
        source: "FDA DailyMed",
        url: dailyMedSearchUrl(medication),
        section: null,
      });
    }
    const supporting = Array.isArray(finding?.supporting_references)
      ? finding.supporting_references
      : [];
    return ensureMedlinePlusPatientEvidence({
      id: finding?.id || `clinical-finding-${index + 1}`,
      priority: severityToPatientPriority(finding?.severity),
      category: finding?.category || "interaction",
      action: finding?.title || finding?.recommendation?.sourceAction || "Review finding",
      medication,
      plain_language: finding?.summary
        || finding?.recommendation?.patientApplication
        || finding?.reason
        || "Something about this medicine may need a closer look.",
      reason: finding?.reason || finding?.summary || "",
      urgency: String(finding?.severity || "").toLowerCase() === "high" ? "Immediate" : null,
      evidence,
      supporting_references: supporting,
      medlineplus_status: finding?.medlineplus_status,
      evidence_source: evidence[0]?.source || "FDA DailyMed",
      reference_url: evidence[0]?.url || null,
      _fromClinicalFinding: true,
    });
  });
}

/**
 * Patient-facing findings: prefer legacy summary.actions when present; otherwise
 * surface clinical_findings (Danny-style interaction-only reviews).
 * Always keep MedlinePlus patient education on medication cards when possible.
 */
export function patientActionsFromAnalysis(analysis) {
  const summary = analysis?.summary || analysis || {};
  const actions = Array.isArray(summary.actions) ? summary.actions.filter(Boolean) : [];
  const base = actions.length > 0
    ? actions
    : clinicalFindingsToPatientActions(summary.clinical_findings || []);
  return base.map((action) => ensureMedlinePlusPatientEvidence(action));
}

/**
 * Group actions into pharmacist-style summary sections.
 * Cost is always last among finding sections (ask-cards follow separately).
 */
export function buildPatientFindingSections(actions) {
  const buckets = {
    immediate: [],
    medication: [],
    monitoring: [],
    optimization: [],
    cost: [],
  };
  for (const action of actions || []) {
    const section = categorizeFindingSection(action);
    (buckets[section] || buckets.medication).push(action);
  }
  return SECTION_META
    .map((meta) => ({ ...meta, actions: buckets[meta.id] || [] }))
    .filter((section) => section.actions.length > 0);
}

/**
 * Calm post-review completeness from intake answers + engine data quality.
 */
export function computeReviewCompleteness({ profile = {}, analysis = null } = {}) {
  const checklist = [];
  const meds = profile.medications || analysis?.summary?.medications || [];
  const hasMeds = Array.isArray(meds) && meds.length > 0;
  checklist.push({
    id: "med_list",
    label: "Medication list",
    complete: hasMeds,
  });

  const allergiesReviewed = Boolean(
    profile.allergies_reviewed
    || (profile.allergies && profile.allergies.length)
    || profile.allergyDetails
    || (profile.allergyDetailsByMed && Object.keys(profile.allergyDetailsByMed).length)
  );
  checklist.push({
    id: "allergies",
    label: "Allergies",
    complete: allergiesReviewed,
  });

  const pregnancyComplete = profile.sex !== "female"
    || !pregnancyIntakeApplicable(profile)
    || profile.pregnant != null
    || profile.menopausal != null
    || profile.breastfeeding != null;
  checklist.push({
    id: "pregnancy",
    label: "Pregnancy / reproductive status",
    complete: Boolean(pregnancyComplete),
  });

  const followUps = Object.values(profile.medFollowUps || {});
  const durationsAnswered = followUps.some((answers) => (
    answers?.duration || answers?.start_date || answers?.indication
  ));
  const hadFollowUps = followUps.length > 0;
  checklist.push({
    id: "durations",
    label: "Medication course details",
    complete: !hadFollowUps || durationsAnswered || followUps.some((a) => Object.keys(a || {}).length > 0),
  });

  const labs = profile.labs || analysis?.summary?.patient?.labs || {};
  const labKeys = Object.keys(labs).filter((key) => labs[key] != null && labs[key] !== "");
  const dq = analysis?.summary?.data_quality || {};
  const labsMissing = Boolean(dq.critical_labs_missing)
    || (dq.missing || []).some((item) => {
      const domain = String(item.domain || "").toLowerCase();
      return domain === "labs" || /lab|creatinine|inr|potassium|ast|alt/i.test(String(item.label || ""));
    });
  const labsComplete = labKeys.length > 0 || (allergiesReviewed && !labsMissing);
  checklist.push({
    id: "labs",
    label: labKeys.length ? "Labs available" : "Labs available / unavailable noted",
    complete: labsComplete || labKeys.length === 0,
  });

  // Prefer engine completeness when present; blend with intake checklist.
  const enginePct = dq.completeness_pct;
  const done = checklist.filter((item) => item.complete).length;
  const intakePct = Math.round((done / checklist.length) * 100);
  const percent = enginePct != null
    ? Math.round((Number(enginePct) * 0.6) + (intakePct * 0.4))
    : intakePct;

  return {
    percent: Math.max(0, Math.min(100, percent)),
    checklist,
    confidence: dq.confidence_level || (percent >= 80 ? "high" : percent >= 55 ? "moderate" : "limited"),
  };
}
