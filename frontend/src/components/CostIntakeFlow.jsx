import { useEffect, useMemo, useRef, useState } from "react";
import { autocompleteMedications, extractMedicationsFile, fetchCostplusOptions } from "../api";
import {
  addCostMedication,
  applyCostForm,
  applyCostPack,
  applyCostSkipDetail,
  applyCostStrength,
  costCatalogQueryName,
  costDetailSummary,
  costFormFromProfile,
  costFormReadyToSubmit,
  costIntakeReviewMode,
  costProfileFromForm,
  detailPackKey,
  emptyCostForm,
  loadCostplusDetail,
  packSelectionKey,
  packsForDetail,
  removeCostMedication,
  setCostMedDetail,
  strengthsForDetail,
  visibleCostCards,
} from "../lib/costIntakeForm";
import {
  filterMedicationsByPrefix,
  filterMedicationsPreservingOrder,
  rememberMedicationNames,
  suggestionDisplay,
  suggestionName,
} from "../lib/medAutocomplete";
import { medicationNamesFromAnalysis } from "../lib/reviewIntakeForm";
import {
  CardFrame,
  CardSearchInput,
  OptionButtons,
} from "./intake/IntakeCardPrimitives";
import FormProgressBar from "./FormProgressBar";

const COST_AFTER_OPTIONS = [
  { id: "review_all", label: "Review all of my medications for safety too" },
];

const SKIP_OPTION = { id: "__skip__", label: "I'm not sure / skip" };

function costCardBaseId(cardId) {
  const id = String(cardId || "");
  if (id.startsWith("form:")) return "form";
  if (id.startsWith("strength:")) return "strength";
  if (id.startsWith("pack:")) return "pack";
  return id;
}

function costProgressForCards(cards, reviewed) {
  if (reviewed) {
    return {
      phaseLabel: "Complete",
      percent: 100,
      detail: "Your medicines are still here — edit the list or review for safety too.",
    };
  }
  const completedCount = cards.filter((card) => card.complete).length;
  const active = cards.find((card) => !card.complete) || cards[cards.length - 1];
  const baseId = costCardBaseId(active?.id);
  const labels = {
    medications: "Medications",
    form: "Form & strength",
    strength: "Form & strength",
    pack: "Quantity",
    options_loading: "Loading options",
    submit: "Final check",
    after: "Next steps",
  };
  const percents = {
    medications: 15,
    options_loading: 35,
    form: 45,
    strength: 60,
    pack: 75,
    submit: 90,
    after: 100,
  };
  return {
    phaseLabel: labels[baseId] || "Lower-cost check",
    percent: percents[baseId] || 20,
    detail: completedCount
      ? `${completedCount} step${completedCount === 1 ? "" : "s"} completed`
      : "Let’s get started",
  };
}

/**
 * Progressive form for lower-cost alternatives. onSubmit receives
 * { medications } — names and optional form/strength/pack for runCostLookup.
 */
export default function CostIntakeFlow({
  initialMedications = [],
  initialProfile = null,
  disabled = false,
  hidden = false,
  answered = false,
  onSubmit,
  onAfterOption,
  onNotice,
}) {
  const [form, setForm] = useState(() => {
    if (initialProfile?.medications?.length) {
      return costFormFromProfile(initialProfile);
    }
    return emptyCostForm(initialMedications);
  });
  const [editing, setEditing] = useState(null);
  const [cardError, setCardError] = useState(null);
  const [fileBusy, setFileBusy] = useState(false);
  const fileRef = useRef(null);
  const medCatalogRef = useRef(new Map());
  const optionsReqRef = useRef(0);

  useEffect(() => {
    if (!initialProfile?.medications?.length) return;
    setForm((prev) => {
      const restored = costFormFromProfile(initialProfile);
      const missingDetails = prev.medications.some((name) => {
        const detail = prev.details?.[name] || {};
        const fromProfile = restored.details?.[name] || {};
        return !detail.form && Boolean(fromProfile.form);
      });
      if (missingDetails) {
        const details = { ...prev.details };
        for (const name of prev.medications) {
          const detail = prev.details?.[name] || {};
          const fromProfile = restored.details?.[name] || {};
          if (!detail.form && fromProfile.form) {
            details[name] = { ...fromProfile, ...detail };
          }
        }
        return { ...prev, details };
      }
      if (!prev.medsConfirmed && restored.medsConfirmed) {
        return restored;
      }
      if (!prev.medications.length && restored.medications.length) {
        return restored;
      }
      return prev;
    });
  }, [initialProfile]);

  const cards = useMemo(
    () => visibleCostCards(form, { answered }),
    [form, answered]
  );
  const reviewMode = useMemo(
    () => costIntakeReviewMode(form, { answered }),
    [form, answered]
  );
  const costProgress = costProgressForCards(cards, reviewMode);
  const busy = disabled || fileBusy;

  async function fetchMedSuggestions(token) {
    const local = filterMedicationsByPrefix(token, {
      limit: 12,
      extraNames: [...medCatalogRef.current.values()],
    });
    try {
      const response = await autocompleteMedications(token, 12);
      const rows = (response?.suggestions || [])
        .map((item) => {
          if (!item || typeof item === "string") {
            const name = String(item || "").trim();
            return name ? { name, display_name: name } : null;
          }
          const name = String(item.name || "").trim();
          if (!name) return null;
          return {
            name,
            display_name: String(item.display_name || item.label || name).trim() || name,
            ...(item.dose_form_label ? { dose_form_label: item.dose_form_label } : {}),
          };
        })
        .filter(Boolean);
      if (rows.length) {
        rememberMedicationNames(medCatalogRef.current, rows);
        return filterMedicationsPreservingOrder(token, rows, { limit: 12 });
      }
    } catch {
      // Offline fallback.
    }
    return local;
  }

  async function loadOptionsForMedications(medications) {
    const reqId = ++optionsReqRef.current;
    setForm((prev) => {
      let next = { ...prev, medsConfirmed: true };
      for (const name of medications) {
        next = setCostMedDetail(next, name, {
          optionsStatus: "loading",
          form: undefined,
          strength: undefined,
          pack_size: undefined,
          forms: [],
          strengths: [],
          packs: [],
          skipped: false,
        });
      }
      return next;
    });
    setEditing(null);

    const results = await Promise.all(
      medications.map(async (name) => {
        try {
          const detail = await loadCostplusDetail(name, fetchCostplusOptions);
          return { name, detail };
        } catch {
          return {
            name,
            detail: {
              optionsStatus: "error",
              forms: [],
              strengths: [],
              packs: [],
              skipped: true,
            },
          };
        }
      })
    );

    if (reqId !== optionsReqRef.current) return;

    setForm((prev) => {
      let next = prev;
      for (const { name, detail } of results) {
        next = setCostMedDetail(next, name, detail);
      }
      return next;
    });
  }

  async function refreshOptionsAfterChoice(name, { form: dosageForm, strength } = {}) {
    const catalogName = costCatalogQueryName(name) || name;
    try {
      const options = await fetchCostplusOptions(catalogName, {
        ...(dosageForm ? { form: dosageForm } : {}),
        ...(strength ? { strength } : {}),
      });
      setForm((prev) => {
        let next = prev;
        if (dosageForm) next = applyCostForm(next, name, dosageForm);
        if (strength) next = applyCostStrength(next, name, strength);
        next = setCostMedDetail(next, name, {
          forms: options?.forms || [],
          strengths: options?.strengths || [],
          packs: options?.packs || [],
          optionsStatus: "ready",
          skipped: false,
        });
        const detail = next.details?.[name] || {};
        if (!detail.strength) {
          if (options?.auto_strength) {
            next = applyCostStrength(next, name, options.auto_strength);
          } else if ((options?.strengths || []).length === 1) {
            const only = options.strengths[0];
            next = applyCostStrength(next, name, only.id || only.label);
          }
        }
        const refreshed = next.details?.[name] || {};
        const packs = packsForDetail(refreshed);
        if (options?.auto_pack?.sample_pack_size || options?.auto_pack?.pack_size != null) {
          next = applyCostPack(next, name, options.auto_pack);
        } else if (packs.length === 1) {
          next = applyCostPack(next, name, packs[0]);
        }
        return next;
      });
    } catch {
      setForm((prev) => {
        let next = prev;
        if (dosageForm) next = applyCostForm(next, name, dosageForm);
        if (strength) next = applyCostStrength(next, name, strength);
        return next;
      });
    }
  }

  async function handleFileUpload(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file || busy) return;
    setCardError(null);
    setFileBusy(true);
    try {
      const analysis = await extractMedicationsFile(file);
      const names = medicationNamesFromAnalysis(analysis);
      if (!names.length) {
        setCardError(
          "We couldn't read medication names from that file. Try a clearer photo, or search and add them below."
        );
        return;
      }
      rememberMedicationNames(medCatalogRef.current, names);
      setForm((prev) => {
        let next = prev;
        for (const name of names) next = addCostMedication(next, name);
        return next;
      });
      onNotice?.(`From your file we added: ${names.join(", ")}. Remove any that don't belong, then continue.`);
    } catch (err) {
      setCardError(err.message);
    } finally {
      setFileBusy(false);
    }
  }

  function confirmMedications() {
    const meds = form.medications;
    if (!meds.length || busy) return;
    void loadOptionsForMedications(meds);
  }

  return (
    <div
      className={[
        "intake-form-stack",
        reviewMode ? "intake-form-stack--reviewed" : "",
        hidden ? "intake-form-stack--screen-hide" : "",
      ].filter(Boolean).join(" ")}
      aria-label="Lower-cost medication form"
    >
      {reviewMode ? (
        <p className="review-form-retained">
          {costProgress.detail}
        </p>
      ) : (
        <FormProgressBar
          title="Lower-cost options"
          phaseLabel={costProgress.phaseLabel}
          percent={costProgress.percent}
          detail={costProgress.detail}
        />
      )}

      {cards.map((card, index) => {
        const step = index + 1;
        if (card.id === "medications") {
          return (
            <CardFrame
              key={card.id}
              step={step}
              title="Medications to check"
              hint="Search and add each medicine you hope to lower the cost of or replace — or upload a photo or PDF."
              status={editing === "medications" ? "active" : card.status}
              summary={form.medications.join(", ")}
              onEdit={() => {
                optionsReqRef.current += 1;
                setForm((prev) => ({
                  ...prev,
                  medsConfirmed: false,
                  details: Object.fromEntries((prev.medications || []).map((n) => [n, {}])),
                }));
                setEditing("medications");
              }}
              disabled={busy}
            >
              {form.medications.length > 0 && (
                <div className="intake-chiprow" aria-label="Added medications">
                  {form.medications.map((name) => (
                    <span key={name} className="intake-chip">
                      {name}
                      <button
                        type="button"
                        className="intake-chip-remove"
                        aria-label={`Remove ${name}`}
                        disabled={busy}
                        onClick={() => setForm((prev) => removeCostMedication(prev, name))}
                      >
                        ×
                      </button>
                    </span>
                  ))}
                </div>
              )}
              <CardSearchInput
                placeholder="Type to search, then pick a medication…"
                ariaLabel="Medication search"
                disabled={busy}
                fetchSuggestions={fetchMedSuggestions}
                renderLabel={(item) => suggestionDisplay(item) || suggestionName(item)}
                onPick={(item) => {
                  const name = suggestionName(item);
                  if (!name) return;
                  rememberMedicationNames(medCatalogRef.current, [name]);
                  setForm((prev) => addCostMedication(prev, name));
                }}
              />
              <div className="intake-card-actions">
                <button
                  type="button"
                  className="intake-inline-action"
                  disabled={busy}
                  onClick={() => fileRef.current?.click()}
                >
                  {fileBusy ? "Reading your file…" : "📎 Upload photos or a PDF"}
                </button>
                <button
                  type="button"
                  className="primary-button intake-continue"
                  disabled={busy || !form.medications.length}
                  onClick={confirmMedications}
                >
                  {editing === "medications" ? "Save medications" : "That's my full list"}
                </button>
              </div>
              <input
                ref={fileRef}
                type="file"
                accept=".pdf,.txt,.png,.jpg,.jpeg,.webp"
                hidden
                onChange={handleFileUpload}
              />
            </CardFrame>
          );
        }

        if (card.id === "options_loading") {
          return (
            <CardFrame
              key={card.id}
              step={step}
              title="Checking available options…"
              hint="Looking up Cost Plus catalog forms, strengths, and pack sizes."
              status="active"
              disabled={busy}
            >
              <p className="muted">One moment…</p>
            </CardFrame>
          );
        }

        if (card.id.startsWith("form:")) {
          const name = card.name || card.id.slice("form:".length);
          const detail = form.details?.[name] || {};
          const options = [
            ...(detail.forms || []).map((item) => ({
              id: item.id || item.label,
              label: item.label || item.id,
            })),
            SKIP_OPTION,
          ];
          return (
            <CardFrame
              key={card.id}
              step={step}
              title={`Form for ${name}`}
              hint="Pick the dosage form on your prescription bottle or label."
              status={editing === card.id ? "active" : card.status}
              summary={detail.skipped ? "Skipped" : detail.form}
              onEdit={() => {
                setForm((prev) => setCostMedDetail(prev, name, {
                  form: undefined,
                  strength: undefined,
                  pack_size: undefined,
                  skipped: false,
                }));
                setEditing(card.id);
              }}
              disabled={busy}
            >
              <OptionButtons
                options={options}
                disabled={busy}
                selected={detail.form ? [detail.form] : []}
                onPick={(option) => {
                  if (option.id === "__skip__") {
                    setForm((prev) => applyCostSkipDetail(prev, name));
                    setEditing(null);
                    return;
                  }
                  const dosageForm = option.id || option.label;
                  setEditing(null);
                  void refreshOptionsAfterChoice(name, { form: dosageForm });
                }}
              />
            </CardFrame>
          );
        }

        if (card.id.startsWith("strength:")) {
          const name = card.name || card.id.slice("strength:".length);
          const detail = form.details?.[name] || {};
          const strengthOptions = strengthsForDetail(detail);
          const options = [
            ...strengthOptions.map((s) => ({
              id: s.id || s.label,
              label: s.label || s.id,
            })),
            SKIP_OPTION,
          ];
          return (
            <CardFrame
              key={card.id}
              step={step}
              title={`Strength for ${name}`}
              hint={
                detail.form
                  ? `For ${detail.form} — pick the strength on your bottle or label.`
                  : "Pick the strength on your prescription bottle or label."
              }
              status={editing === card.id ? "active" : card.status}
              summary={detail.skipped ? "Skipped" : detail.strength}
              onEdit={() => {
                setForm((prev) => setCostMedDetail(prev, name, {
                  strength: undefined,
                  pack_size: undefined,
                  skipped: false,
                }));
                setEditing(card.id);
              }}
              disabled={busy}
            >
              <OptionButtons
                options={options}
                disabled={busy}
                selected={detail.strength ? [detail.strength] : []}
                onPick={(option) => {
                  if (option.id === "__skip__") {
                    setForm((prev) => applyCostSkipDetail(prev, name));
                    setEditing(null);
                    return;
                  }
                  const strength = option.id || option.label;
                  setEditing(null);
                  void refreshOptionsAfterChoice(name, {
                    form: detail.form,
                    strength,
                  });
                }}
              />
            </CardFrame>
          );
        }

        if (card.id.startsWith("pack:")) {
          const name = card.name || card.id.slice("pack:".length);
          const detail = form.details?.[name] || {};
          const packs = packsForDetail(detail);
          const options = [
            ...packs.map((p) => ({
              id: packSelectionKey(p),
              label: p.label || String(p.sample_pack_size ?? p.pack_size),
              pack_size: p.sample_pack_size ?? p.pack_size,
              sample_pack_size: p.sample_pack_size ?? p.pack_size,
              ...p,
            })),
            SKIP_OPTION,
          ];
          const hintParts = [];
          if (detail.form) hintParts.push(detail.form);
          if (detail.strength) hintParts.push(detail.strength);
          return (
            <CardFrame
              key={card.id}
              step={step}
              title={`Quantity for ${name}`}
              hint={
                hintParts.length
                  ? `For ${hintParts.join(" · ")} — pick the quantity Cost Plus offers.`
                  : "Pick the quantity Cost Plus offers for this medication."
              }
              status={editing === card.id ? "active" : card.status}
              summary={costDetailSummary(detail, "pack")}
              onEdit={() => {
                setForm((prev) => setCostMedDetail(prev, name, {
                  pack_size: undefined,
                  skipped: false,
                }));
                setEditing(card.id);
              }}
              disabled={busy}
            >
              <OptionButtons
                options={options}
                disabled={busy}
                selected={
                  detailPackKey(detail)
                    ? [detailPackKey(detail)]
                    : []
                }
                onPick={(option) => {
                  if (option.id === "__skip__") {
                    setForm((prev) => applyCostSkipDetail(prev, name));
                  } else {
                    setForm((prev) => applyCostPack(prev, name, option));
                  }
                  setEditing(null);
                }}
              />
            </CardFrame>
          );
        }

        if (card.id === "submit") {
          return (
            <CardFrame
              key={card.id}
              step={step}
              title={answered ? "Cost options" : "Ready for cost options"}
              hint={
                answered
                  ? "Edit the list above to look up again, or review these medicines for safety too."
                  : "Check the medicines above — tap the section to edit. Then look up cash prices and lower-cost alternatives."
              }
              status="active"
              disabled={busy}
            >
              <div className="intake-card-actions">
                <button
                  type="button"
                  className="primary-button intake-continue intake-submit"
                  disabled={busy || editing != null || !costFormReadyToSubmit(form)}
                  onClick={() => onSubmit?.(costProfileFromForm(form))}
                >
                  {answered ? "Update cost lookup" : "Find lower-cost options"}
                </button>
              </div>
              {answered && (
                <div className="intake-options" role="group" aria-label="After cost lookup">
                  {COST_AFTER_OPTIONS.map((option) => (
                    <button
                      key={option.id}
                      type="button"
                      className="intake-option"
                      disabled={busy}
                      onClick={() => onAfterOption?.(option)}
                    >
                      {option.label}
                    </button>
                  ))}
                </div>
              )}
            </CardFrame>
          );
        }

        return null;
      })}

      {cardError && <p className="intake-card-error" role="alert">{cardError}</p>}
    </div>
  );
}
