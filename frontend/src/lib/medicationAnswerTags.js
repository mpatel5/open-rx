/**
 * Highlight medication names inside "Why was I prescribed?" style answers.
 */

function escapeRegExp(value) {
  return String(value).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

export function collectMedicationNames(...sources) {
  const names = [];
  const seen = new Set();
  for (const source of sources) {
    const list = Array.isArray(source) ? source : [source];
    for (const item of list) {
      const name = String(
        (item && typeof item === "object"
          ? (item.name || item.generic_name || item.display || item.label)
          : item) || ""
      ).trim();
      if (!name) continue;
      const key = name.toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      names.push(name);
    }
  }
  return names.sort((a, b) => b.length - a.length);
}

/**
 * Split text into plain / medication tag segments for rendering.
 */
export function segmentMedicationMentions(text, medicationNames = []) {
  const source = String(text || "");
  const names = collectMedicationNames(medicationNames).filter((name) => name.length >= 3);
  if (!source || names.length === 0) {
    return source ? [{ type: "text", value: source }] : [];
  }

  const pattern = new RegExp(`\\b(${names.map(escapeRegExp).join("|")})\\b`, "gi");
  const segments = [];
  let lastIndex = 0;
  let match = pattern.exec(source);
  while (match) {
    if (match.index > lastIndex) {
      segments.push({ type: "text", value: source.slice(lastIndex, match.index) });
    }
    segments.push({ type: "medication", value: match[0] });
    lastIndex = match.index + match[0].length;
    match = pattern.exec(source);
  }
  if (lastIndex < source.length) {
    segments.push({ type: "text", value: source.slice(lastIndex) });
  }
  return segments.length ? segments : [{ type: "text", value: source }];
}
