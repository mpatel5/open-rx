/**
 * Local medication autocomplete for patient intake.
 * Instant fuzzy suggestions while typing; RxNorm still confirms after submit.
 */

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

function similarity(a, b) {
  const left = a.toLowerCase();
  const right = b.toLowerCase();
  if (!left || !right) return 0;
  if (right.startsWith(left)) return 0.92 + Math.min(left.length, 8) * 0.01;
  if (right.includes(left)) return 0.75;

  // Dice coefficient on bigrams — good enough for short drug names.
  if (left.length < 2 || right.length < 2) {
    return left === right ? 1 : 0;
  }
  const bigrams = new Map();
  for (let i = 0; i < left.length - 1; i += 1) {
    const gram = left.slice(i, i + 2);
    bigrams.set(gram, (bigrams.get(gram) || 0) + 1);
  }
  let overlap = 0;
  for (let i = 0; i < right.length - 1; i += 1) {
    const gram = right.slice(i, i + 2);
    const count = bigrams.get(gram) || 0;
    if (count > 0) {
      bigrams.set(gram, count - 1);
      overlap += 1;
    }
  }
  return (2 * overlap) / (left.length - 1 + (right.length - 1));
}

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
 * Ranked autocomplete suggestions for the token currently being typed.
 */
export function suggestMedications(text, { limit = 6 } = {}) {
  const token = currentMedToken(text);
  if (token.length < 1) return [];

  const ranked = COMMON_MEDICATIONS
    .map((name) => {
      if (token.length === 1) {
        return name.startsWith(token.toLowerCase())
          ? { name, score: 1 }
          : { name, score: 0 };
      }
      return { name, score: similarity(token, name) };
    })
    .filter((item) => item.score >= (token.length === 1 ? 1 : 0.45))
    .sort((a, b) => b.score - a.score || a.name.localeCompare(b.name));

  const seen = new Set();
  const out = [];
  for (const item of ranked) {
    if (seen.has(item.name)) continue;
    seen.add(item.name);
    out.push(item.name);
    if (out.length >= limit) break;
  }
  return out;
}
