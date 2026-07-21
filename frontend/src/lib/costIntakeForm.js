/**
 * Progressive form state for "I'm looking for a lower-cost medication or alternative".
 * Collects medications, then form/strength/pack via Cost Plus options, then cost lookup.
 */

export function costMedKey(name) {
  return String(name || "").trim();
}

/** Base product name for Cost Plus catalog search (strip embedded strength). */
export function costCatalogQueryName(name) {
  const text = String(name || "").trim();
  if (!text) return "";
  const base = text.split(/\s+\d/)[0].trim().replace(/[^a-zA-Z\s\-/()]/g, "").trim();
  return base || text;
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
  const packSize = pack?.pack_size != null ? pack.pack_size : pack?.id;
  return setCostMedDetail(form, name, {
    pack_size: packSize,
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

export function strengthsForDetail(detail) {
  const strengths = detail?.strengths || [];
  const form = detail?.form;
  if (!form) return strengths;
  const packs = detail?.packs || [];
  const allowed = new Set(
    packs
      .filter((pack) => !pack.form || String(pack.form).toLowerCase() === String(form).toLowerCase())
      .map((pack) => strengthKey(pack.strength))
      .filter(Boolean),
  );
  if (!allowed.size) return strengths;
  return strengths.filter((item) => allowed.has(strengthKey(item.id || item.label)));
}

export function packsForStrength(detail) {
  return packsForDetail(detail);
}

export function packsForDetail(detail) {
  const packs = detail?.packs || [];
  const form = detail?.form;
  const strength = detail?.strength;
  return packs.filter((pack) => {
    if (form && pack.form && String(pack.form).toLowerCase() !== String(form).toLowerCase()) {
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
  if (options?.auto_pack?.pack_size != null) {
    detail.pack_size = options.auto_pack.pack_size;
  } else if (filtered.length === 1 && (detail.strength || detail.form || !strengths.length)) {
    detail.pack_size = filtered[0].pack_size;
  }

  return detail;
}
