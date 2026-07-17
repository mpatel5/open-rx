/**
 * Local medication autocomplete for patient intake.
 * Typing filters by prefix; the patient must pick a listed name.
 */

/** Exact names that must never appear as medication picks (food allergens, etc.). */
const NON_MEDICATION_NAMES = new Set([
  "almond",
  "apple",
  "banana",
  "beef",
  "cashew",
  "cashew nut",
  "catfish",
  "chicken",
  "clam",
  "cod",
  "codfish",
  "corn",
  "cow milk",
  "cows milk",
  "crab",
  "egg",
  "egg white",
  "egg yolk",
  "eggplant",
  "fish",
  "goat milk",
  "goats milk",
  "hazelnut",
  "milk",
  "peanut",
  "peanut food",
  "pecan",
  "pecan nut",
  "pork",
  "shrimp",
  "soy",
  "soybean",
  "tuna",
  "tuna fish",
  "walnut",
  "wheat",
  "whole egg",
  "whole wheat",
]);

const COMMON_MEDICATIONS = [
  "acetaminophen",
  "albuterol",
  "allopurinol",
  "alprazolam",
  "amiodarone",
  "amlodipine",
  "amoxicillin",
  "amoxicillin-clavulanate",
  "apixaban",
  "aspirin",
  "atenolol",
  "atorvastatin",
  "azithromycin",
  "baclofen",
  "budesonide",
  "bumetanide",
  "buspirone",
  "canagliflozin",
  "captopril",
  "carbamazepine",
  "carvedilol",
  "celecoxib",
  "cetirizine",
  "chlorthalidone",
  "citalopram",
  "clopidogrel",
  "cyclobenzaprine",
  "dapagliflozin",
  "diazepam",
  "digoxin",
  "diltiazem",
  "doxycycline",
  "duloxetine",
  "empagliflozin",
  "enalapril",
  "escitalopram",
  "esomeprazole",
  "estradiol",
  "ezetimibe",
  "famotidine",
  "fentanyl",
  "fexofenadine",
  "finasteride",
  "flagyl",
  "fluoxetine",
  "fluticasone",
  "furosemide",
  "gabapentin",
  "glipizide",
  "hydrochlorothiazide",
  "hydrocodone",
  "hydroxyzine",
  "ibuprofen",
  "insulin",
  "isosorbide",
  "ketorolac",
  "labetalol",
  "lansoprazole",
  "levothyroxine",
  "lisinopril",
  "lithium",
  "loratadine",
  "lorazepam",
  "losartan",
  "meloxicam",
  "metformin",
  "methotrexate",
  "metoprolol",
  "metronidazole",
  "montelukast",
  "morphine",
  "naproxen",
  "nifedipine",
  "nitrofurantoin",
  "nitroglycerin",
  "omeprazole",
  "ondansetron",
  "oxycodone",
  "pantoprazole",
  "paroxetine",
  "phentermine",
  "phenytoin",
  "pioglitazone",
  "potassium",
  "pravastatin",
  "prednisone",
  "pregabalin",
  "propranolol",
  "quetiapine",
  "ramipril",
  "risperidone",
  "rivaroxaban",
  "rosuvastatin",
  "sertraline",
  "sildenafil",
  "simvastatin",
  "sitagliptin",
  "spironolactone",
  "sulfamethoxazole",
  "sumatriptan",
  "tamsulosin",
  "tramadol",
  "trazodone",
  "trimethoprim",
  "valsartan",
  "venlafaxine",
  "verapamil",
  "warfarin",
  "zolpidem",
];

/** Current medication token being typed (text after the last newline). */
export function currentMedToken(text) {
  const value = text || "";
  const parts = value.split("\n");
  return (parts[parts.length - 1] || "").trim();
}

/**
 * Replace the last line of a multi-line medication list with a suggestion.
 */
export function applyMedSuggestion(text, suggestion) {
  const value = text || "";
  const lines = value.split("\n");
  lines[lines.length - 1] = suggestion;
  return lines.join("\n");
}

/**
 * Prefix-only medication matches (local common names + any extra DailyMed names).
 * Used so patients can only type toward real list entries, then pick one.
 */
export function filterMedicationsByPrefix(token, { limit = 600, extraNames = [] } = {}) {
  const t = String(token || "").trim().toLowerCase();
  if (!t) return [];

  const seen = new Set();
  const out = [];
  for (const name of [...extraNames, ...COMMON_MEDICATIONS]) {
    const trimmed = String(name || "").trim();
    if (!trimmed) continue;
    const key = trimmed.toLowerCase();
    if (seen.has(key) || NON_MEDICATION_NAMES.has(key) || !key.startsWith(t)) continue;
    seen.add(key);
    out.push(trimmed);
  }
  out.sort((a, b) => a.localeCompare(b));
  return out.slice(0, Math.max(1, limit));
}

/** True when token is empty or a prefix of at least one known medication name. */
export function isMedicationPrefix(token, extraNames = []) {
  if (!String(token || "").trim()) return true;
  return filterMedicationsByPrefix(token, { limit: 1, extraNames }).length > 0;
}

/**
 * Ranked autocomplete suggestions for the token currently being typed.
 * Prefer strict prefix matches so the list stays aligned with pick-only entry.
 */
export function suggestMedications(text, { limit = 6, extraNames = [] } = {}) {
  const token = currentMedToken(text);
  if (token.length < 1) return [];
  return filterMedicationsByPrefix(token, { limit, extraNames });
}

/** Add suggestion names to a lowercase → canonical map. */
export function rememberMedicationNames(catalog, names) {
  const map = catalog instanceof Map ? catalog : new Map();
  for (const name of names || []) {
    const trimmed = String(name || "").trim();
    if (!trimmed) continue;
    map.set(trimmed.toLowerCase(), trimmed);
  }
  return map;
}
