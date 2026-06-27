"""
ISMP- and CPIC-informed allergy cross-reactivity tables.

These tables supplement RxNorm and curated keyword maps with structured
clinical cross-reactivity rules commonly used in medication safety review.

Sources (summarized for deterministic MVP rules):
  - ISMP high-alert / look-alike sound-alike allergy documentation patterns
  - CPIC and clinical literature on beta-lactam, sulfonamide, opioid, and
    antiepileptic cross-reactivity

Each entry defines:
  - allergen_keywords: free-text allergy labels that activate the rule
  - avoid_ingredients: ingredients that should flag a conflict
  - avoid_class_keywords: RxClass substrings that should flag a conflict
  - severity: high | moderate | low
  - source: citation label for the report
  - note: patient-friendly rationale
"""

CROSS_REACTIVITY_RULES = [
    {
        "rule_id": "ismp_penicillin_cephalosporin",
        "allergen_keywords": ["penicillin", "pcn", "beta-lactam", "amoxicillin", "ampicillin"],
        "avoid_ingredients": [
            "cephalexin", "cefazolin", "cefuroxime", "ceftriaxone", "ceftazidime",
            "cefepime", "cefdinir", "cefpodoxime", "cefprozil", "cefixime",
            "cefotetan", "cefoxitin", "ceftobiprole", "cefadroxil",
        ],
        "avoid_class_keywords": ["cephalosporin", "cephamycin"],
        "severity": "moderate",
        "source": "ISMP / beta-lactam cross-reactivity literature",
        "note": "Penicillin allergy may cross-react with cephalosporins; verify allergy history.",
    },
    {
        "rule_id": "ismp_penicillin_carbapenem",
        "allergen_keywords": ["penicillin", "pcn", "beta-lactam", "anaphylaxis penicillin"],
        "avoid_ingredients": ["meropenem", "imipenem", "ertapenem", "doripenem"],
        "avoid_class_keywords": ["carbapenem"],
        "severity": "moderate",
        "source": "ISMP / beta-lactam cross-reactivity literature",
        "note": "Severe penicillin allergy may require caution with carbapenems.",
    },
    {
        "rule_id": "ismp_sulfa_antibiotic_nonantibiotic",
        "allergen_keywords": [
            "sulfa", "sulfonamide", "sulfamethoxazole", "bactrim", "septra",
            "trimethoprim-sulfamethoxazole",
        ],
        "avoid_ingredients": [
            "sulfamethoxazole", "sulfasalazine", "sulfadiazine", "sulfisoxazole",
            "hydrochlorothiazide", "furosemide", "bumetanide", "torsemide",
            "metolazone", "indapamide", "chlorthalidone", "celecoxib", "sumatriptan",
            "dapsone", "probenecid",
        ],
        "avoid_class_keywords": [
            "sulfonamide", "thiazide", "loop diuretic", "carbonic anhydrase inhibitor",
        ],
        "severity": "moderate",
        "source": "ISMP / sulfonamide allergy review",
        "note": "Sulfa antibiotic allergy may overlap with non-antibiotic sulfonamide-containing drugs.",
    },
    {
        "rule_id": "cpic_opioid_class",
        "allergen_keywords": [
            "codeine", "morphine", "hydrocodone", "oxycodone", "opioid", "opiate",
            "tramadol", "fentanyl", "hydromorphone", "meperidine",
        ],
        "avoid_ingredients": [
            "codeine", "morphine", "hydrocodone", "hydromorphone", "oxycodone",
            "oxymorphone", "fentanyl", "tramadol", "tapentadol", "methadone",
            "buprenorphine", "nalbuphine", "butorphanol", "meperidine",
        ],
        "avoid_class_keywords": ["opioid", "opiate"],
        "severity": "high",
        "source": "CPIC / opioid pharmacogenomics and class allergy patterns",
        "note": "Documented reaction to one opioid may warrant caution with others in the class.",
    },
    {
        "rule_id": "cpic_aromatic_antiepileptic_hla",
        "allergen_keywords": [
            "carbamazepine", "oxcarbazepine", "phenytoin", "fosphenytoin",
            "lamotrigine", "phenobarbital",
        ],
        "avoid_ingredients": [
            "carbamazepine", "oxcarbazepine", "phenytoin", "fosphenytoin",
            "lamotrigine", "phenobarbital", "eslicarbazepine",
        ],
        "avoid_class_keywords": ["antiepileptic", "aromatic antiepileptic"],
        "severity": "high",
        "source": "CPIC aromatic antiepileptic hypersensitivity guidance",
        "note": "Cross-reactivity is common among aromatic antiepileptic drugs.",
    },
    {
        "rule_id": "ismp_nsaid_class",
        "allergen_keywords": [
            "nsaid", "ibuprofen", "naproxen", "aspirin", "salicylate",
            "diclofenac", "ketorolac", "meloxicam",
        ],
        "avoid_ingredients": [
            "ibuprofen", "naproxen", "ketorolac", "indomethacin", "meloxicam",
            "diclofenac", "aspirin", "celecoxib", "piroxicam", "sulindac",
            "ketoprofen", "flurbiprofen", "nabumetone", "etodolac", "oxaprozin",
        ],
        "avoid_class_keywords": [
            "nonsteroidal anti-inflammatory", "cyclooxygenase inhibitor", "salicylate",
        ],
        "severity": "moderate",
        "source": "ISMP / NSAID cross-reactivity",
        "note": "NSAID hypersensitivity may cross-react within the class, including aspirin.",
    },
    {
        "rule_id": "ismp_acei_arb_angioedema",
        "allergen_keywords": [
            "ace inhibitor", "lisinopril", "enalapril", "ramipril", "benazepril",
            "angioedema", "acei angioedema",
        ],
        "avoid_ingredients": [
            "lisinopril", "enalapril", "ramipril", "benazepril", "captopril",
            "quinapril", "fosinopril", "moexipril", "perindopril", "trandolapril",
            "losartan", "valsartan", "irbesartan", "candesartan", "olmesartan",
            "telmisartan", "azilsartan", "eprosartan",
        ],
        "avoid_class_keywords": [
            "ace inhibitor", "angiotensin receptor blocker", "angiotensin ii receptor",
        ],
        "severity": "high",
        "source": "ISMP / ACEi-ARB angioedema cross-reactivity",
        "note": "ACE inhibitor angioedema may recur with another ACEi or ARB.",
    },
    {
        "rule_id": "ismp_local_anesthetic_ester_amide",
        "allergen_keywords": [
            "procaine", "benzocaine", "tetracaine", "local anesthetic", "lidocaine",
        ],
        "avoid_ingredients": [
            "procaine", "benzocaine", "tetracaine", "chloroprocaine",
            "lidocaine", "bupivacaine", "ropivacaine", "mepivacaine", "articaine",
        ],
        "avoid_class_keywords": ["local anesthetic", "amide anesthetic", "ester anesthetic"],
        "severity": "moderate",
        "source": "ISMP / local anesthetic allergy patterns",
        "note": "Local anesthetic allergy documentation may require class review.",
    },
    {
        "rule_id": "ismp_contrast_iodine",
        "allergen_keywords": ["iodine", "contrast", "iodinated contrast", "iohexol", "iodixanol"],
        "avoid_ingredients": [
            "iodixanol", "iohexol", "iopamidol", "ioversol", "iodipamide",
            "amiodarone", "povidone-iodine", "iodine",
        ],
        "avoid_class_keywords": ["contrast media", "iodine"],
        "severity": "moderate",
        "source": "ISMP / contrast media allergy review",
        "note": "Iodine or contrast allergy may warrant premedication review for iodinated agents.",
    },
    {
        "rule_id": "ismp_statin_class",
        "allergen_keywords": [
            "statin", "simvastatin", "atorvastatin", "rosuvastatin", "myopathy statin",
        ],
        "avoid_ingredients": [
            "simvastatin", "atorvastatin", "rosuvastatin", "pravastatin",
            "lovastatin", "fluvastatin", "pitavastatin",
        ],
        "avoid_class_keywords": ["hmg-coa reductase inhibitor", "statin"],
        "severity": "low",
        "source": "ISMP / statin intolerance patterns",
        "note": "Statin intolerance may require caution when switching within the class.",
    },
    {
        "rule_id": "ismp_fluoroquinolone_class",
        "allergen_keywords": [
            "fluoroquinolone", "ciprofloxacin", "levofloxacin", "moxifloxacin", "quinolone",
        ],
        "avoid_ingredients": [
            "ciprofloxacin", "levofloxacin", "moxifloxacin", "ofloxacin",
            "gemifloxacin", "delafloxacin", "norfloxacin",
        ],
        "avoid_class_keywords": ["fluoroquinolone", "quinolone"],
        "severity": "moderate",
        "source": "ISMP / fluoroquinolone class reactions",
        "note": "Fluoroquinolone hypersensitivity may cross-react within the class.",
    },
    {
        "rule_id": "ismp_macrolide_class",
        "allergen_keywords": ["macrolide", "azithromycin", "clarithromycin", "erythromycin"],
        "avoid_ingredients": ["azithromycin", "clarithromycin", "erythromycin", "fidaxomicin"],
        "avoid_class_keywords": ["macrolide"],
        "severity": "moderate",
        "source": "ISMP / macrolide class allergy patterns",
        "note": "Macrolide allergy may cross-react among erythromycin-derived agents.",
    },
]
