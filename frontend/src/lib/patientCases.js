import { clinicianCaseLabel, normalizeCaseName } from "./clinicianCases.js";

const PATIENT_CASES_KEY = "openrx.patient_cases";
export const MAX_PATIENT_CASES = 25;
const MAX_MESSAGE_TEXT_CHARS = 12_000;
const MAX_EVIDENCE_LINKS = 8;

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

function trimText(text, max = MAX_MESSAGE_TEXT_CHARS) {
  const value = String(text || "");
  if (value.length <= max) return value;
  return `${value.slice(0, max)}…`;
}

export function compactPatientCaseMessage(message) {
  if (!message || typeof message !== "object") return null;
  const compact = {
    id: message.id,
    role: message.role,
  };
  if (message.kind) compact.kind = message.kind;
  if (message.inlineQuestion) compact.inlineQuestion = trimText(message.inlineQuestion, 500);
  if (typeof message.text === "string" && message.text.trim()) {
    compact.text = trimText(message.text);
  }
  if (message.formIntent) compact.formIntent = message.formIntent;
  if (message.findingsVariant) compact.findingsVariant = message.findingsVariant;
  if (Array.isArray(message.evidence) && message.evidence.length > 0) {
    compact.evidence = message.evidence
      .slice(0, MAX_EVIDENCE_LINKS)
      .map((link) => ({
        url: link?.url,
        label: typeof link?.label === "string" ? trimText(link.label, 240) : undefined,
      }))
      .filter((link) => link.url);
  }
  if (message.analysis && typeof message.analysis === "object") {
    compact.analysis = {
      summary: message.analysis.summary,
      result: message.analysis.result,
      intakeProfile: message.analysis.intakeProfile,
    };
  }
  return compact;
}

export function compactMessagesForPatientCaseSave(messageList) {
  const compacted = (messageList || [])
    .filter((message) => !message?.streaming)
    .map((message) => compactPatientCaseMessage(message))
    .filter(Boolean);

  const askAnswers = compacted.filter((message) => message.kind === "ask_answer" && message.text);
  const lastAnswer = askAnswers[askAnswers.length - 1];
  if (!lastAnswer) return compacted;

  const welcome = compacted.find((message) => message.id === "welcome")
    || { id: "welcome", role: "system", text: "How can I help you today?" };
  const intent = compacted.find((message) => message.role === "user");
  const analysisMessages = compacted.filter((message) => message.analysis);

  if (analysisMessages.length > 0) {
    return compacted.filter(
      (message) => message.id === welcome.id || message.analysis || message.inlineQuestion
    );
  }

  return [welcome, intent, lastAnswer].filter(Boolean);
}

function compactIntakeProfile(profile) {
  if (!profile || typeof profile !== "object") return null;
  const medications = Array.isArray(profile.medications)
    ? profile.medications.map((item) => String(item || "").trim()).filter(Boolean).slice(0, 50)
    : undefined;
  const allergies = Array.isArray(profile.allergies)
    ? profile.allergies.slice(0, 25)
    : undefined;
  const compact = {};
  if (profile.age != null) compact.age = profile.age;
  if (profile.sex) compact.sex = profile.sex;
  if (medications?.length) compact.medications = medications;
  if (allergies?.length) compact.allergies = allergies;
  if (profile.newMedication) compact.newMedication = String(profile.newMedication);
  return Object.keys(compact).length > 0 ? compact : null;
}

function compactPatientCaseEntry(entry) {
  const isQa = entry.sessionType === "qa";
  return {
    ...entry,
    intakeProfile: compactIntakeProfile(entry.intakeProfile),
    messages: isQa
      ? compactMessagesForPatientCaseSave(entry.messages)
      : entry.messages?.map((message) => compactPatientCaseMessage(message)).filter(Boolean) || null,
    report: entry.report
      ? {
        summary: entry.report.summary,
        result: entry.report.result,
        intakeProfile: compactIntakeProfile(entry.report.intakeProfile || entry.intakeProfile),
      }
      : null,
  };
}

function slimPatientCases(cases) {
  return cases.map((item) => compactPatientCaseEntry(item));
}

function writePatientCases(cases) {
  localStorage.setItem(PATIENT_CASES_KEY, JSON.stringify(cases));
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
  return compactPatientCaseEntry({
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
    messages: messages || null,
    qaMeta: isQa ? qaMeta : null,
    report,
    intakeProfile: profile,
  });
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
    writePatientCases(cases);
  } catch {
    return loadPatientCases();
  }
  return cases;
}

export function replacePatientCases(cases) {
  try {
    writePatientCases(cases);
    return cases;
  } catch {
    return loadPatientCases();
  }
}

export function upsertPatientCase(entry) {
  const existing = loadPatientCases().filter((item) => item.id !== entry.id);
  const attempts = [
    [entry, ...existing],
    slimPatientCases([entry, ...existing]),
    [compactPatientCaseEntry(entry), ...existing.map((item) => compactPatientCaseEntry(item))],
  ].map((cases) => cases.slice(0, MAX_PATIENT_CASES));

  for (const cases of attempts) {
    try {
      writePatientCases(cases);
      return { cases, saved: true };
    } catch {
      // try a smaller payload
    }
  }

  return { cases: loadPatientCases(), saved: false };
}
