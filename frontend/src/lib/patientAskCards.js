function asTextList(items) {
  return (items || [])
    .map((item) => {
      if (typeof item === "string") return item.trim();
      if (item && typeof item === "object") {
        return String(item.text || item.label || item.question || "").trim();
      }
      return "";
    })
    .filter(Boolean);
}

function titleCaseMed(name) {
  const raw = String(name || "").trim();
  if (!raw) return null;
  if (/^[A-Z0-9]{2,6}$/.test(raw)) return raw;
  return raw.charAt(0).toUpperCase() + raw.slice(1);
}

function firstMedName(value) {
  if (!value) return null;
  const text = String(value);
  const primary = text.split(/\s*[+,/|&]\s*|\s+and\s+/i)[0]?.trim();
  return titleCaseMed(primary || text);
}

function medNamesFromSummary(summary) {
  const names = [];
  const seen = new Set();
  for (const med of summary?.medications || []) {
    const name = titleCaseMed(med.generic_name || med.raw_name || med.name);
    if (!name) continue;
    const key = name.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    names.push({
      name,
      disposition: String(med.disposition || "").toLowerCase(),
    });
  }
  return names;
}

function actionCategory(action) {
  return String(
    action?.category || action?.headline || action?.finding_type || action?.action || ""
  ).toLowerCase();
}

/**
 * Per-medication cash/generic prices for review results UI.
 * Prefers summary.cost, then patient_report; includes unavailable rows.
 */
export function medicationPricesForDisplay(analysis) {
  const summary = analysis?.summary;
  const patientReport = analysis?.result?.patient_report || {};
  const raw = summary?.cost?.medication_prices?.length
    ? summary.cost.medication_prices
    : (patientReport.medication_prices || []);
  const prices = [];
  const seen = new Set();
  for (const item of raw) {
    if (!item?.medication) continue;
    const key = String(item.medication).trim().toLowerCase();
    if (!key || seen.has(key)) continue;
    seen.add(key);
    const monthly = item.estimated_monthly_cost;
    const hasPrice = item.has_price != null ? Boolean(item.has_price) : monthly != null;
    prices.push({
      medication: item.medication,
      estimated_monthly_cost: monthly,
      has_price: hasPrice,
    });
  }
  prices.sort((a, b) => {
    if (a.has_price !== b.has_price) return a.has_price ? -1 : 1;
    return Number(b.estimated_monthly_cost || 0) - Number(a.estimated_monthly_cost || 0);
  });
  return prices;
}

export function formatMonthlyCost(amount) {
  if (amount == null || Number.isNaN(Number(amount))) return null;
  return `$${Number(amount).toFixed(2)}`;
}

function buildCostQuestion(summary, patientMessages, patientReport) {
  const prices = [...(summary?.cost?.medication_prices || [])]
    .filter((item) => item?.medication && item.estimated_monthly_cost != null)
    .sort((a, b) => Number(b.estimated_monthly_cost) - Number(a.estimated_monthly_cost));
  const hasCost = Boolean(
    summary?.cost?.estimated_monthly_regimen_cost != null
    || prices.length
    || patientMessages?.cost_note
    || patientReport?.cost_note
  );
  if (!hasCost) return null;

  if (prices.length > 1) {
    const top = titleCaseMed(prices[0].medication);
    if (top) return `How much does ${top} cost compared with my other medicines?`;
  }
  if (prices.length === 1) {
    const top = titleCaseMed(prices[0].medication);
    if (top) return `How much does ${top} cost each month?`;
  }
  return "How much do my medicines cost each month?";
}

/**
 * Suggested follow-up questions adapted to this review's medicines,
 * findings, labs, and cost — not a fixed generic list.
 */
export function buildAskCards(analysis) {
  const summary = analysis?.summary;
  const patient = summary?.patient || {};
  const patientReport = analysis?.result?.patient_report || {};
  const patientMessages = summary?.patient_messages || {};
  const actions = [...(summary?.actions || [])].sort((a, b) => {
    const rank = { Critical: 0, High: 1, Medium: 2, Low: 3 };
    return (rank[a.priority] ?? 9) - (rank[b.priority] ?? 9);
  });
  const meds = medNamesFromSummary(summary);
  const costQuestion = buildCostQuestion(summary, patientMessages, patientReport);

  const cards = [];
  const seen = new Set();
  const coveredMeds = new Set();

  function add(question, medName = null) {
    const normalized = String(question || "").trim().toLowerCase();
    if (!normalized || seen.has(normalized)) return false;
    seen.add(normalized);
    cards.push(String(question).trim());
    if (medName) coveredMeds.add(String(medName).toLowerCase());
    return true;
  }

  // Always reserve a follow-up slot for cost when price data exists.
  if (costQuestion) add(costQuestion);

  // Engine-personalized doctor questions for this regimen.
  for (const question of asTextList(
    patientMessages.questions_for_your_doctor?.length
      ? patientMessages.questions_for_your_doctor
      : patientReport.questions_for_your_doctor
  )) {
    if (cards.length >= 6) break;
    add(question);
  }

  // Finding-driven, medication-specific questions.
  for (const action of actions) {
    if (cards.length >= 6) break;
    const med = firstMedName(action.medication);
    if (!med) continue;
    const category = actionCategory(action);
    const blob = `${category} ${action.action || ""} ${action.reason || ""}`.toLowerCase();

    if (/pregnan/.test(blob)) {
      add(`Why is ${med} a concern in pregnancy?`, med);
      continue;
    }
    if (/lactation|breastfeed/.test(blob)) {
      add(`Is ${med} safe while breastfeeding?`, med);
      continue;
    }
    if (/interaction/.test(blob) || /\+/.test(String(action.medication || ""))) {
      add(`Why was ${med} flagged for an interaction?`, med);
      continue;
    }
    if (/allerg/.test(blob)) {
      add(`What should I know about the allergy concern with ${med}?`, med);
      continue;
    }
    if (/renal|kidney|egfr|creatinine/.test(blob)) {
      add(`Does my kidney function change how I should take ${med}?`, med);
      continue;
    }
    if (/hepatic|liver|ast|alt/.test(blob)) {
      add(`Do my liver tests change how I should take ${med}?`, med);
      continue;
    }
    if (/stop|avoid|hold|discontinue/i.test(String(action.action || ""))) {
      add(`Why does the review suggest avoiding ${med}?`, med);
      continue;
    }
    add(`What should I ask my doctor about ${med}?`, med);
  }

  for (const med of meds) {
    if (cards.length >= 6) break;
    if (coveredMeds.has(med.name.toLowerCase())) continue;
    if (med.disposition === "stop" || med.disposition === "hold") {
      add(
        `Why does the review suggest ${med.disposition === "hold" ? "holding" : "stopping"} ${med.name}?`,
        med.name
      );
    }
  }

  if (patient.pregnant === true) {
    for (const med of meds) {
      if (cards.length >= 6) break;
      if (coveredMeds.has(med.name.toLowerCase())) continue;
      add(`Is ${med.name} safe for me to take while pregnant?`, med.name);
      break;
    }
  }
  if (patient.breastfeeding === true) {
    for (const med of meds) {
      if (cards.length >= 6) break;
      if (coveredMeds.has(med.name.toLowerCase())) continue;
      add(`Is ${med.name} safe while breastfeeding?`, med.name);
      break;
    }
  }

  const missingLabs = (summary?.data_quality?.missing || []).some(
    (item) => String(item.domain || "").toLowerCase() === "labs"
      || /lab|creatinine|inr|potassium|ast|alt/i.test(String(item.label || ""))
  );
  if (missingLabs && meds.length && cards.length < 6) {
    const focus = meds.find((m) => !coveredMeds.has(m.name.toLowerCase())) || meds[0];
    add(`What lab results would help review ${focus.name} more carefully?`);
  }

  if (cards.length < 3 && meds.length >= 2) {
    add(`Are ${meds[0].name} and ${meds[1].name} safe to take together?`);
  }
  if (cards.length < 4 && meds.length) {
    add(`Are all of my medicines, including ${meds[0].name}, still necessary?`);
  }
  if (cards.length < 5 && meds.length > 1) {
    add(`Is there a safer or simpler option than ${meds[0].name}?`);
  }

  const regimenBlob = meds.map((m) => m.name.toLowerCase()).join(" ");
  const hasDiabetesMed = /\b(metformin|glipizide|glyburide|glimepiride|sitagliptin|empagliflozin|dapagliflozin|canagliflozin|semaglutide|liraglutide|dulaglutide|insulin|pioglitazone|jardiance|farxiga|ozempic)\b/.test(regimenBlob);
  const hasAnticoagulant = /\b(warfarin|apixaban|rivaroxaban|dabigatran|edoxaban|enoxaparin)\b/.test(regimenBlob);
  const hasStatin = /\b(atorvastatin|rosuvastatin|simvastatin|pravastatin|lovastatin|pitavastatin|fluvastatin)\b/.test(regimenBlob);

  let filtered = cards.filter((question) => {
    const q = question.toLowerCase();
    if (!hasDiabetesMed && /\bdiabetes medicine\b/.test(q)) return false;
    if (!hasAnticoagulant && /\bblood thinner\b/.test(q)) return false;
    if (!hasStatin && /\bcholesterol medicines?\b/.test(q)) return false;
    return true;
  });

  // If filtering dropped the cost card, put it back.
  if (costQuestion && !filtered.some((q) => /cost/i.test(q))) {
    filtered = [costQuestion, ...filtered];
  }

  return filtered.slice(0, 6);
}
