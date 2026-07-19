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

/** Public site for Cost Plus Drugs (API host: api.costplusdrugs.com). */
export const COST_PLUS_DRUGS_URL = "https://www.costplusdrugs.com";

function normalizeCostSource(value) {
  const raw = String(value || "").trim();
  if (!raw) return "Cost Plus Drugs";
  return raw.replace(/\s+(Local Database|API)$/i, "").trim() || "Cost Plus Drugs";
}

/**
 * Display name for the cash/catalog price source (e.g. Cost Plus Drugs).
 */
export function costPriceSource(analysis) {
  const summary = analysis?.summary;
  const cost = summary?.cost || {};
  const patientReport = analysis?.result?.patient_report || {};
  const prices = cost.medication_prices?.length
    ? cost.medication_prices
    : (patientReport.medication_prices || []);
  const fromItem = (prices || []).find((item) => item?.price_source || item?.source);
  return normalizeCostSource(
    cost.source || fromItem?.price_source || fromItem?.source || "Cost Plus Drugs"
  );
}

/** Short attribution line for cost lists: "Cash estimate · Cost Plus Drugs · before shipping". */
export function costSourceAttribution(analysis) {
  return `Cash estimate · ${costPriceSource(analysis)} · before shipping`;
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
  const defaultSource = costPriceSource(analysis);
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
      price_source: normalizeCostSource(item.price_source || item.source || defaultSource),
    });
  }
  prices.sort((a, b) => {
    if (a.has_price !== b.has_price) return a.has_price ? -1 : 1;
    return Number(b.estimated_monthly_cost || 0) - Number(a.estimated_monthly_cost || 0);
  });
  return prices;
}

/**
 * Cheaper / combination alternatives for the patient Cost section.
 * Prefers summary.cost.cheaper_alternatives, then patient_report.
 */
export function cheaperAlternativesForDisplay(analysis) {
  const summary = analysis?.summary;
  const patientReport = analysis?.result?.patient_report || {};
  const block = summary?.cost?.cheaper_alternatives
    || patientReport.cheaper_alternatives
    || null;
  const suggestions = (block?.suggestions || [])
    .filter((item) => item && (item.plain_language || item.title || item.alternative_name))
    .slice(0, 5);
  if (!suggestions.length) return null;
  return {
    headline: block.headline
      || "Cheaper alternatives to discuss with your doctor or pharmacist",
    coverage_note: block.coverage_note || null,
    suggestions,
  };
}

export function formatMonthlyCost(amount) {
  if (amount == null || Number.isNaN(Number(amount))) return null;
  return `$${Number(amount).toFixed(2)}`;
}

function buildCostQuestion(summary, patientMessages, patientReport) {
  const cheaper = summary?.cost?.cheaper_alternatives?.suggestions?.length
    || patientReport?.cheaper_alternatives?.suggestions?.length;
  if (cheaper) {
    return "Are there cheaper alternatives for any of my medicines?";
  }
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

function questionFromAction(action) {
  const med = firstMedName(action.medication);
  if (!med) return null;
  const category = actionCategory(action);
  const blob = `${category} ${action.action || ""} ${action.reason || ""} ${action.plain_language || ""}`.toLowerCase();

  if (/allerg/.test(blob) && /anaphylaxis|severe|hypersensitiv|immediate/.test(blob)) {
    return `Should I still be taking ${med} if I previously experienced anaphylaxis to this medication class?`;
  }
  if (/allerg/.test(blob)) {
    return `What should I know about the allergy concern with ${med}?`;
  }
  if (/pregnan/.test(blob)) {
    return `Why is ${med} a concern in pregnancy?`;
  }
  if (/lactation|breastfeed/.test(blob)) {
    return `Is ${med} safe while breastfeeding?`;
  }
  if (/interaction/.test(blob) || /\+/.test(String(action.medication || ""))) {
    return `Why was ${med} flagged for an interaction?`;
  }
  if (/renal|kidney|egfr|creatinine/.test(blob)) {
    return `Does my kidney function change how I should take ${med}?`;
  }
  if (/hepatic|liver|ast|alt/.test(blob)) {
    return `Do my liver tests change how I should take ${med}?`;
  }
  if (/stop|avoid|hold|discontinue/i.test(String(action.action || ""))) {
    return `Why does the review suggest avoiding ${med}?`;
  }
  return `What should I ask my doctor about ${med}?`;
}

/**
 * Suggested follow-up questions adapted to this review's medicines,
 * findings, labs, and cost — finding-derived first, generics only as fallback.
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
  const hasFindings = actions.length > 0;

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

  // Finding-driven questions first (prefer over generic necessity prompts).
  for (const action of actions) {
    if (cards.length >= 5) break;
    const med = firstMedName(action.medication);
    const question = questionFromAction(action);
    if (question) add(question, med);
  }

  // Engine-personalized doctor questions for this regimen.
  for (const question of asTextList(
    patientMessages.questions_for_your_doctor?.length
      ? patientMessages.questions_for_your_doctor
      : patientReport.questions_for_your_doctor
  )) {
    if (cards.length >= 5) break;
    // Skip generic fillers when we already have finding-specific cards.
    if (
      hasFindings
      && /are all of my medicines.*still necessary|safer or simpler option/i.test(question)
    ) {
      continue;
    }
    add(question);
  }

  for (const med of meds) {
    if (cards.length >= 5) break;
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
      if (cards.length >= 5) break;
      if (coveredMeds.has(med.name.toLowerCase())) continue;
      add(`Is ${med.name} safe for me to take while pregnant?`, med.name);
      break;
    }
  }
  if (patient.breastfeeding === true) {
    for (const med of meds) {
      if (cards.length >= 5) break;
      if (coveredMeds.has(med.name.toLowerCase())) continue;
      add(`Is ${med.name} safe while breastfeeding?`, med.name);
      break;
    }
  }

  const missingLabs = (summary?.data_quality?.missing || []).some(
    (item) => String(item.domain || "").toLowerCase() === "labs"
      || /lab|creatinine|inr|potassium|ast|alt/i.test(String(item.label || ""))
  );
  if (missingLabs && meds.length && cards.length < 5) {
    const focus = meds.find((m) => !coveredMeds.has(m.name.toLowerCase())) || meds[0];
    add(`What lab results would help review ${focus.name} more carefully?`);
  }

  // Generic fallbacks only when findings did not fill the list.
  if (!hasFindings && cards.length < 3 && meds.length >= 2) {
    add(`Are ${meds[0].name} and ${meds[1].name} safe to take together?`);
  }
  if (!hasFindings && cards.length < 4 && meds.length) {
    add(`Are all of my medicines, including ${meds[0].name}, still necessary?`);
  }
  if (!hasFindings && cards.length < 5 && meds.length > 1) {
    add(`Is there a safer or simpler option than ${meds[0].name}?`);
  }

  // Cost comes last among ask-cards (safety before economics).
  if (costQuestion) add(costQuestion);

  let filtered = cards;

  // Keep a single cost card at the end if filtering dropped/reordered it.
  if (costQuestion) {
    filtered = filtered.filter((q) => q !== costQuestion && !/^how much does .+ cost/i.test(q));
    if (filtered.length < 6) filtered.push(costQuestion);
  }

  return filtered.slice(0, 6);
}
