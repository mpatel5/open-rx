function titleCaseWord(word) {
  const text = String(word || "").trim();
  if (!text) return "";
  return text.charAt(0).toUpperCase() + text.slice(1).toLowerCase();
}

/**
 * Clinician-facing display name: "Smith, A" from NPPES-style provider names.
 */
export function formatClinicianDisplayName(provider) {
  const raw = String(provider?.name || "").trim();
  if (!raw) return null;

  if (raw.includes(",")) {
    const [last, rest] = raw.split(",", 2);
    const firstToken = rest.trim().split(/\s+/).filter(Boolean)[0] || "";
    const initial = firstToken.charAt(0).toUpperCase();
    const family = titleCaseWord(last);
    if (family && initial) return `${family}, ${initial}`;
    return family || null;
  }

  const parts = raw.split(/\s+/).filter(Boolean);
  if (!parts.length) return null;
  if (parts.length === 1) return titleCaseWord(parts[0]);

  const last = titleCaseWord(parts[parts.length - 1]);
  const initial = parts[0].charAt(0).toUpperCase();
  return `${last}, ${initial}`;
}
