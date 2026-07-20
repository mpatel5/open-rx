import { useMemo, useRef, useState } from "react";
import { analyzeFile, autocompleteMedications } from "../api";
import {
  addCostMedication,
  costFormReadyToSubmit,
  costProfileFromForm,
  emptyCostForm,
  removeCostMedication,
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
} from "./intake/IntakeCardPrimitives";

const COST_AFTER_OPTIONS = [
  { id: "review_all", label: "Review all of my medications for safety too" },
];

/**
 * Progressive form for lower-cost alternatives. onSubmit receives
 * { medications } — same shape runCostLookup expects.
 */
export default function CostIntakeFlow({
  initialMedications = [],
  disabled = false,
  hidden = false,
  answered = false,
  onSubmit,
  onAfterOption,
  onNotice,
}) {
  const [form, setForm] = useState(() => emptyCostForm(initialMedications));
  const [editing, setEditing] = useState(null);
  const [cardError, setCardError] = useState(null);
  const [fileBusy, setFileBusy] = useState(false);
  const fileRef = useRef(null);
  const medCatalogRef = useRef(new Map());

  const cards = useMemo(
    () => visibleCostCards(form, { answered }),
    [form, answered]
  );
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

  async function handleFileUpload(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file || busy) return;
    setCardError(null);
    setFileBusy(true);
    try {
      const analysis = await analyzeFile(file);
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

  return (
    <div
      className={[
        "intake-form-stack",
        answered ? "intake-form-stack--reviewed" : "",
        hidden ? "intake-form-stack--screen-hide" : "",
      ].filter(Boolean).join(" ")}
      aria-label="Lower-cost medication form"
    >
      <p className="intake-form-progress muted">
        {answered
          ? "Your medicines are still here — edit the list or review for safety too."
          : `${cards.filter((c) => c.complete).length} of ${cards.length}${
            cards.at(-1)?.id === "submit" || cards.at(-1)?.id === "after" ? "" : "+"
          } steps done`}
      </p>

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
                setForm((prev) => ({ ...prev, medsConfirmed: false }));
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
                  onClick={() => {
                    setForm((prev) => ({ ...prev, medsConfirmed: true }));
                    setEditing(null);
                  }}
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
