/**
 * Progressive form state for "I'm looking for a lower-cost medication or alternative".
 * Collects medications, then form/strength/pack via Cost Plus options, then cost lookup.
 */

export function costMedKey(name) {
  return String(name || "").trim();
}

/** Base product name for Cost Plus catalog search (strip embedded strength and sig). */
const MED_SIG_PATTERN = /\s+(?:prn|daily|qd|bid|tid|qid|qhs|qam|qod|weekly|monthly|po|oral|subq|iv|im|topical|inhale?(?:d)?|tabs?|tablets?|caps?(?:ules?)?)\b/gi;

export function costCatalogQueryName(name) {
  const text = String(name || "").trim();
  if (!text) return "";
  const cleaned = text.replace(MED_SIG_PATTERN, " ").replace(/\s+/g, " ").trim();
  const base = cleaned.split(/\s+\d/)[0].trim().replace(/[^a-zA-Z0-9\s\-/()]/g, "").trim();
  return base || cleaned.split(/\s+\d/)[0].trim() || text;
}

/** Split a chart-style medication string into catalog name + optional strength hint. */
export function parseMedicationEntry(text) {
  const raw = String(text || "").trim();
  if (!raw) return { name: "", strengthHint: undefined };
  const strengthHint = extractCatalogStrength(raw);
  const name = costCatalogQueryName(raw);
  return { name: name || raw, strengthHint };
}

export function emptyCostForm(initialMedications = []) {
  const medications = (initialMedications || [])
    .map((name) => costMedKey(typeof name === "string" ? name : name?.name))
    .filter(Boolean);
  return {
    medications,
    medsConfirmed: false,
    details: Object.fromEntries(medications.map((n) => [n, {}])),
  };
}

/** Restore cost intake state from a submitted cost profile. */
export function costFormFromProfile(profile) {
  const medications = medicationNamesFromCostProfile(profile);
  const details = {};
  for (const item of profile?.medications || []) {
    if (typeof item !== "object" || item == null) continue;
    const name = costMedKey(item.name);
    if (!name) continue;
    const packLabel = item.pack_label
      || item.sample_pack_size
      || (item.pack_size != null && item.pack_size !== "" ? String(item.pack_size) : "");
    details[name] = {
      optionsStatus: "ready",
      skipped: false,
      form: item.form,
      strength: item.strength,
      pack_size: item.pack_size,
      sample_pack_size: item.sample_pack_size,
      pack_label: packLabel || undefined,
      forms: item.form ? [{ id: item.form, label: item.form }] : [],
      strengths: item.strength ? [{ id: item.strength, label: item.strength }] : [],
      packs: packLabel
        ? [{
          id: item.pack_id || String(item.pack_size ?? packLabel),
          label: packLabel,
          pack_size: item.pack_size ?? item.sample_pack_size ?? packLabel,
          sample_pack_size: item.sample_pack_size ?? item.pack_size,
          strength: item.strength,
          form: item.form,
        }]
        : [],
    };
  }
  return {
    medications,
    medsConfirmed: medications.length > 0,
    details: Object.fromEntries(medications.map((name) => [name, details[name] || {}])),
  };
}

export function costDetailSummary(detail, kind) {
  const row = detail || {};
  if (row.skipped) return "Skipped";
  if (kind === "form") return row.form || "";
  if (kind === "strength") return row.strength || "";
  if (kind === "pack") {
    return row.pack_label || row.sample_pack_size || (
      row.pack_size != null && row.pack_size !== "" ? String(row.pack_size) : ""
    );
  }
  return "";
}

function sameName(a, b) {
  return String(a || "").trim().toLowerCase() === String(b || "").trim().toLowerCase();
}

function syncDetails(medications, details = {}) {
  const next = {};
  for (const name of medications) {
    next[name] = details[name] ? { ...details[name] } : {};
  }
  return next;
}

export function addCostMedication(form, name) {
  const canonical = costMedKey(name);
  if (!canonical) return form;
  if (form.medications.some((item) => sameName(item, canonical))) return form;
  const medications = [...form.medications, canonical];
  return {
    ...form,
    medications,
    details: {
      ...syncDetails(medications, form.details),
      [canonical]: form.details?.[canonical] || {},
    },
  };
}

export function removeCostMedication(form, name) {
  const medications = form.medications.filter((item) => !sameName(item, name));
  return {
    ...form,
    medications,
    details: syncDetails(medications, form.details),
  };
}

export function setCostMedDetail(form, name, patch) {
  const key = costMedKey(name);
  if (!key) return form;
  return {
    ...form,
    details: {
      ...(form.details || {}),
      [key]: { ...(form.details?.[key] || {}), ...patch },
    },
  };
}

export function applyCostForm(form, name, dosageForm) {
  return setCostMedDetail(form, name, {
    form: dosageForm,
    strength: undefined,
    pack_size: undefined,
    skipped: false,
  });
}

export function applyCostStrength(form, name, strength) {
  return setCostMedDetail(form, name, {
    strength,
    pack_size: undefined,
    skipped: false,
  });
}

export function applyCostPack(form, name, pack) {
  const packSize = pack?.sample_pack_size ?? pack?.pack_size ?? pack?.id;
  return setCostMedDetail(form, name, {
    pack_size: packSize,
    sample_pack_size: pack?.sample_pack_size ?? packSize,
    pack_id: pack?.id,
    pack_label: pack?.label,
    skipped: false,
  });
}

export function applyCostSkipDetail(form, name) {
  return setCostMedDetail(form, name, { skipped: true });
}

export function optionsPending(detail) {
  const status = detail?.optionsStatus;
  return !status || status === "loading" || status === "pending";
}

export function needsFormChoice(detail) {
  if (!detail || detail.skipped) return false;
  if (detail.optionsStatus !== "ready") return false;
  const forms = detail.forms || [];
  return forms.length > 1 && !detail.form;
}

export function needsStrengthChoice(detail) {
  if (!detail || detail.skipped) return false;
  if (detail.optionsStatus !== "ready") return false;
  if (needsFormChoice(detail)) return false;
  const strengths = strengthsForDetail(detail);
  return strengths.length > 1 && !detail.strength;
}

export function needsPackChoice(detail) {
  if (!detail || detail.skipped) return false;
  if (detail.optionsStatus !== "ready") return false;
  if (needsFormChoice(detail)) return false;
  if (needsStrengthChoice(detail)) return false;
  const packs = packsForDetail(detail);
  return packs.length > 1 && (detail.pack_size == null || detail.pack_size === "");
}

function strengthKey(value) {
  return String(value || "").replace(/\s+/g, "").toLowerCase();
}

const INHALER_FORM_GROUPS = [
  ["diskus", "aerosol powder inhaler", "aerosol powder", "dry powder inhaler", "dpi"],
  ["aerosol inhalation", "metered dose inhaler", "mdi", "hfa", "inhalation aerosol"],
];

function formKeysMatch(a, b) {
  const left = String(a || "").trim().toLowerCase();
  const right = String(b || "").trim().toLowerCase();
  if (!left || !right) return true;
  if (left === right) return true;
  return INHALER_FORM_GROUPS.some(
    (group) => group.includes(left) && group.includes(right),
  );
}

function packSelectionKey(pack) {
  return String(pack?.id ?? pack?.sample_pack_size ?? pack?.pack_size ?? "");
}

function detailPackKey(detail) {
  return String(detail?.pack_id ?? detail?.sample_pack_size ?? detail?.pack_size ?? "");
}

export function strengthsForDetail(detail) {
  const strengths = detail?.strengths || [];
  const form = detail?.form;
  if (!form) return strengths;
  const packs = detail?.packs || [];
  const allowed = new Set(
    packs
      .filter((pack) => !form || !pack.form || formKeysMatch(pack.form, form))
      .map((pack) => strengthKey(pack.strength))
      .filter(Boolean),
  );
  if (!allowed.size) return strengths;
  return strengths.filter((item) => allowed.has(strengthKey(item.id || item.label)));
}

export function packsForStrength(detail) {
  return packsForDetail(detail);
}

export { packSelectionKey, detailPackKey };

export function packsForDetail(detail) {
  const packs = detail?.packs || [];
  const form = detail?.form;
  const strength = detail?.strength;
  if (!strength) {
    const availableStrengths = strengthsForDetail(detail);
    if (availableStrengths.length > 1) {
      return [];
    }
  }
  return packs.filter((pack) => {
    if (form && pack.form && !formKeysMatch(pack.form, form)) {
      return false;
    }
    if (!strength) return true;
    const packKey = strengthKey(pack.strength);
    return !pack.strength || packKey === strengthKey(strength);
  });
}

export function medDetailComplete(form, name) {
  const detail = form.details?.[costMedKey(name)] || {};
  if (detail.skipped) return true;
  if (optionsPending(detail)) return false;
  if (detail.optionsStatus === "empty" || detail.optionsStatus === "error") return true;
  if (needsFormChoice(detail)) return false;
  if (needsStrengthChoice(detail)) return false;
  if (needsPackChoice(detail)) return false;
  return true;
}

function markCards(cards) {
  return cards.map((card, index) => ({
    ...card,
    status: card.complete
      ? "complete"
      : (index === cards.length - 1 ? "active" : "pending"),
  }));
}

/** Show collapsed form/strength/quantity summaries (not just the active step). */
export function costIntakeReviewMode(form, { answered = false } = {}) {
  if (answered) return true;
  if (!form.medsConfirmed || !form.medications.length) return false;
  return form.medications.every((name) => medDetailComplete(form, name));
}

export function visibleCostCards(form, { answered = false } = {}) {
  const cards = [];
  const medsDone = form.medsConfirmed && form.medications.length > 0;
  cards.push({ id: "medications", complete: medsDone });
  if (!medsDone) return markCards(cards);

  const loadingAny = form.medications.some((name) => {
    const detail = form.details?.[name] || {};
    return detail.optionsStatus === "loading" || detail.optionsStatus === "pending";
  });
  if (loadingAny) {
    cards.push({ id: "options_loading", complete: false });
    return markCards(cards);
  }

  const showDetailSummaries = costIntakeReviewMode(form, { answered });
  if (showDetailSummaries) {
    for (const name of form.medications) {
      const detail = form.details?.[name] || {};
      if (detail.skipped) {
        cards.push({ id: `form:${name}`, name, complete: true });
        continue;
      }
      if (detail.form) {
        cards.push({ id: `form:${name}`, name, complete: true });
      }
      if (detail.strength) {
        cards.push({ id: `strength:${name}`, name, complete: true });
      }
      const packSummary = costDetailSummary(detail, "pack");
      if (packSummary) {
        cards.push({ id: `pack:${name}`, name, complete: true });
      }
    }
    cards.push({ id: "submit", complete: false, answered: true });
    return markCards(cards);
  }

  for (const name of form.medications) {
    const detail = form.details?.[name] || {};
    if (needsFormChoice(detail)) {
      cards.push({
        id: `form:${name}`,
        name,
        complete: Boolean(detail.form) || Boolean(detail.skipped),
      });
      return markCards(cards);
    }
    if (needsStrengthChoice(detail)) {
      cards.push({
        id: `strength:${name}`,
        name,
        complete: Boolean(detail.strength) || Boolean(detail.skipped),
      });
      return markCards(cards);
    }
    if (needsPackChoice(detail)) {
      cards.push({
        id: `pack:${name}`,
        name,
        complete: (detail.pack_size != null && detail.pack_size !== "") || Boolean(detail.skipped),
      });
      return markCards(cards);
    }
  }

  cards.push({ id: "submit", complete: false, answered: Boolean(answered) });
  return markCards(cards);
}

export function costFormReadyToSubmit(form) {
  if (!form.medsConfirmed || !form.medications.length) return false;
  return form.medications.every((name) => medDetailComplete(form, name));
}

export function costProfileFromForm(form) {
  return {
    medications: (form.medications || []).map((name) => {
      const d = form.details?.[name] || {};
      if (d.skipped) return name;
      const hasDetail = Boolean(
        d.form
        || d.strength
        || (d.pack_size != null && d.pack_size !== ""),
      );
      if (hasDetail) {
        return {
          name,
          ...(d.form ? { form: d.form } : {}),
          ...(d.strength ? { strength: d.strength } : {}),
          ...(d.pack_size != null && d.pack_size !== "" ? { pack_size: d.pack_size } : {}),
          ...(d.sample_pack_size ? { sample_pack_size: d.sample_pack_size } : {}),
          ...(d.pack_id ? { pack_id: d.pack_id } : {}),
          ...(d.pack_label ? { pack_label: d.pack_label } : {}),
        };
      }
      return name;
    }),
  };
}

export function medicationNamesFromCostProfile(profile) {
  return (profile?.medications || [])
    .map((m) => (typeof m === "string" ? m : String(m?.name || "").trim()))
    .filter(Boolean);
}

/** Strength token embedded in a typed medication name (e.g. Advair Diskus 250-50mcg). */
export function extractCatalogStrength(name) {
  const text = String(name || "").trim();
  const combo = text.match(
    /(\d+(?:\.\d+)?(?:\s*\/\s*|\s*-\s*)\d+(?:\.\d+)?\s*(?:mcg|mg|g|%)?)/i,
  );
  if (combo) return combo[1].replace(/\s+/g, "").toLowerCase();
  const simple = text.match(/(\d+(?:\.\d+)?\s*(?:mg|mcg|g|%)\b)/i);
  if (simple) return simple[1].replace(/\s+/g, "").toLowerCase();
  return undefined;
}

/**
 * Load Cost Plus catalog detail for a medication, refetching quantities from the
 * API once form and/or strength are known so pack choices match costplusdrugs.com.
 */
export async function loadCostplusDetail(name, fetchOptions) {
  const catalogName = costCatalogQueryName(name) || name;
  const hintStrength = extractCatalogStrength(name);

  let options = await fetchOptions(catalogName, {
    ...(hintStrength ? { strength: hintStrength } : {}),
  });
  let detail = detailFromCostplusOptions(options);

  const form = detail.form;
  const strength = detail.strength || hintStrength;
  if (!form && !strength) {
    return detail;
  }

  options = await fetchOptions(catalogName, {
    ...(form ? { form } : {}),
    ...(strength ? { strength } : {}),
  });
  const filtered = detailFromCostplusOptions({
    ...options,
    auto_form: form || options?.auto_form,
    auto_strength: strength || options?.auto_strength,
  });
  const {
    pack_size: _oldPack,
    sample_pack_size: _oldSample,
    pack_id: _oldPackId,
    pack_label: _oldPackLabel,
    ...baseDetail
  } = detail;
  return {
    ...baseDetail,
    ...filtered,
    form: form || filtered.form,
    strength: strength || filtered.strength,
    packs: options?.packs || [],
    forms: options?.forms?.length ? options.forms : detail.forms,
    strengths: options?.strengths?.length ? options.strengths : detail.strengths,
    optionsStatus: "ready",
    skipped: false,
  };
}

/**
 * Apply Cost Plus options payload onto a med detail (auto form/strength/pack when unique).
 */
export function detailFromCostplusOptions(options) {
  const forms = options?.forms || [];
  const strengths = options?.strengths || [];
  const packs = options?.packs || [];
  if (!forms.length && !strengths.length && !packs.length) {
    return {
      optionsStatus: "empty",
      forms: [],
      strengths: [],
      packs: [],
      skipped: true,
    };
  }

  const detail = {
    optionsStatus: "ready",
    forms,
    strengths,
    packs,
    skipped: false,
  };

  if (options?.auto_form) {
    detail.form = options.auto_form;
  } else if (forms.length === 1) {
    detail.form = forms[0].id || forms[0].label;
  }

  if (options?.auto_strength) {
    detail.strength = options.auto_strength;
  } else if (strengths.length === 1) {
    detail.strength = strengths[0].id || strengths[0].label;
  }

  const filtered = packsForDetail(detail);
  if (options?.auto_pack?.sample_pack_size || options?.auto_pack?.pack_size != null) {
    detail.pack_size = options.auto_pack.sample_pack_size ?? options.auto_pack.pack_size;
    detail.sample_pack_size = options.auto_pack.sample_pack_size ?? detail.pack_size;
    detail.pack_id = options.auto_pack.id;
    detail.pack_label = options.auto_pack.label;
  } else if (filtered.length === 1 && (detail.strength || detail.form || !strengths.length)) {
    detail.pack_size = filtered[0].sample_pack_size ?? filtered[0].pack_size;
    detail.sample_pack_size = filtered[0].sample_pack_size ?? detail.pack_size;
    detail.pack_id = filtered[0].id;
    detail.pack_label = filtered[0].label;
  }

  return detail;
}
