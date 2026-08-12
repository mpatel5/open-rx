import { useEffect, useMemo, useRef, useState } from "react";
import { autocompleteMedications, extractMedicationsFile, fetchSideEffectSymptoms } from "../api";
import {
  filterMedicationsByPrefix,
  filterMedicationsPreservingOrder,
  rememberMedicationNames,
  suggestionDisplay,
  suggestionName,
} from "../lib/medAutocomplete";
import { medicationNamesFromAnalysis } from "../lib/reviewIntakeForm";
import {
  SIDE_EFFECT_AFTER_OPTIONS,
  SIDE_EFFECT_TIMING_OPTIONS,
  mergeSideEffectSymptomOptions,
} from "../lib/sideEffectFlow";
import {
  applySeMedication,
  applySeSymptom,
  applySeSymptomOther,
  applySeTiming,
  clearSeAfterMedication,
  emptySeForm,
  seAskPayload,
  seFormReadyToAsk,
  seSymptomSummary,
  seTimingSummary,
  visibleSeCards,
} from "../lib/sideEffectForm";
import {
  CardFrame,
  CardSearchInput,
  OptionButtons,
} from "./intake/IntakeCardPrimitives";
import FormProgressBar from "./FormProgressBar";

function seProgressForCards(cards, answered) {
  if (answered) {
    return {
      phaseLabel: "Complete",
      percent: 100,
      detail: "Your answers are still here — edit a section or choose what to do next.",
    };
  }
  const completedCount = cards.filter((card) => card.complete).length;
  const active = cards.find((card) => !card.complete) || cards[cards.length - 1];
  const id = active?.id || "medication";
  const labels = {
    medication: "Medication",
    symptom: "What you're noticing",
    timing: "When it started",
    ask: "Ready to ask",
    after: "Next steps",
  };
  const percents = {
    medication: 20,
    symptom: 50,
    timing: 75,
    ask: 90,
    after: 100,
  };
  return {
    phaseLabel: labels[id] || "Side effect check",
    percent: percents[id] || 15,
    detail: completedCount
      ? `${completedCount} step${completedCount === 1 ? "" : "s"} completed`
      : "Let’s get started",
  };
}

/**
 * Progressive form for the side-effect path. Calls onAsk with
 * { medication, question } — same grounded question as the prior chat flow.
 */
export default function SideEffectIntakeFlow({
  disabled = false,
  hidden = false,
  answered = false,
  onAsk,
  onAfterOption,
  onNotice,
}) {
  const [form, setForm] = useState(() => emptySeForm());
  const [symptomOptions, setSymptomOptions] = useState([]);
  const [symptomsLoading, setSymptomsLoading] = useState(false);
  const [symptomsFetchError, setSymptomsFetchError] = useState(null);
  const [editing, setEditing] = useState(null);
  const [otherDraft, setOtherDraft] = useState("");
  const [cardError, setCardError] = useState(null);
  const [fileBusy, setFileBusy] = useState(false);
  const fileRef = useRef(null);
  const medCatalogRef = useRef(new Map());
  const autoAskedRef = useRef(null);
  const onAskRef = useRef(onAsk);
  onAskRef.current = onAsk;

  const cards = useMemo(
    () => visibleSeCards(form, { answered }),
    [form, answered]
  );
  const seProgress = seProgressForCards(cards, answered);
  const busy = disabled || fileBusy;
  const needsOtherText = form.symptom?.id === "other"
    && !String(form.symptomOther || "").trim()
    && !(form.symptom?.freeText && form.symptom?.label && form.symptom.label !== "Something else…");

  useEffect(() => {
    const medication = String(form.medication || "").trim();
    if (!form.medConfirmed || !medication) {
      setSymptomOptions([]);
      setSymptomsLoading(false);
      setSymptomsFetchError(null);
      return undefined;
    }
    let cancelled = false;
    setSymptomsLoading(true);
    setSymptomsFetchError(null);
    setSymptomOptions([]);
    fetchSideEffectSymptoms(medication)
      .then((response) => {
        if (cancelled) return;
        const options = mergeSideEffectSymptomOptions(response?.symptoms || []);
        setSymptomOptions(options);
        if ((response?.symptoms || []).length === 0) {
          setSymptomsFetchError(
            "We could not find common side effects for this medicine on MedlinePlus."
          );
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setSymptomOptions(mergeSideEffectSymptomOptions([]));
          setSymptomsFetchError(
            err?.message || "Could not load common side effects for this medicine."
          );
        }
      })
      .finally(() => {
        if (!cancelled) setSymptomsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [form.medication, form.medConfirmed]);

  // Auto-ask once a unique medication/symptom/timing set is complete
  // (matches prior chip flow: pick timing → stream answer).
  useEffect(() => {
    if (busy || !seFormReadyToAsk(form)) return;
    const key = `${form.medication}|${seSymptomSummary(form)}|${form.timing?.id || form.timing?.label}`;
    if (autoAskedRef.current === key) return;
    autoAskedRef.current = key;
    onAskRef.current?.(seAskPayload(form));
  }, [form, busy]);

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
      const analysis = await extractMedicationsFile(file);
      const names = medicationNamesFromAnalysis(analysis);
      if (!names.length) {
        setCardError(
          "We couldn't read a medication name from that file. Try a clearer photo, or search below."
        );
        return;
      }
      rememberMedicationNames(medCatalogRef.current, names);
      autoAskedRef.current = null;
      setForm(applySeMedication(emptySeForm(), names[0]));
      setEditing(null);
      onNotice?.(`From your file we selected ${names[0]}.`);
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
      aria-label="Side effect form"
    >
      {answered ? (
        <p className="review-form-retained">
          {seProgress.detail}
        </p>
      ) : (
        <FormProgressBar
          title="Side effect check"
          phaseLabel={seProgress.phaseLabel}
          percent={seProgress.percent}
          detail={seProgress.detail}
        />
      )}

      {cards.map((card, index) => {
        const step = index + 1;
        if (card.id === "medication") {
          return (
            <CardFrame
              key={card.id}
              step={step}
              title="Which medicine?"
              hint="Search and pick the medicine you're asking about — or upload a photo or PDF."
              status={editing === "medication" ? "active" : card.status}
              summary={form.medication || ""}
              onEdit={() => {
                autoAskedRef.current = null;
                setForm(emptySeForm());
                setEditing("medication");
              }}
              disabled={busy}
            >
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
                  autoAskedRef.current = null;
                  setForm(applySeMedication(form, name));
                  setEditing(null);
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

        if (card.id === "symptom") {
          return (
            <CardFrame
              key={card.id}
              step={step}
              title="What are you noticing?"
              hint={
                symptomsLoading
                  ? "Loading common side effects from MedlinePlus…"
                  : symptomsFetchError
                    ? `${symptomsFetchError} Choose Something else… and describe what you are noticing.`
                    : "Pick the closest common side effect for this medicine from MedlinePlus, or choose Something else…"
              }
              status={editing === "symptom" || needsOtherText ? "active" : card.status}
              summary={seSymptomSummary(form)}
              onEdit={() => {
                autoAskedRef.current = null;
                setForm((prev) => ({ ...prev, symptom: null, symptomOther: "", timing: null }));
                setOtherDraft("");
                setEditing("symptom");
              }}
              disabled={busy}
            >
              {!needsOtherText && symptomsLoading && (
                <p className="intake-loading muted" role="status">
                  Loading common side effects…
                </p>
              )}
              {!needsOtherText && !symptomsLoading && (
                <OptionButtons
                  options={symptomOptions}
                  disabled={busy}
                  onPick={(option) => {
                    autoAskedRef.current = null;
                    setForm(applySeSymptom(form, option));
                    setOtherDraft("");
                    setEditing(null);
                  }}
                />
              )}
              {needsOtherText && (
                <form
                  className="intake-field-row"
                  onSubmit={(e) => {
                    e.preventDefault();
                    const next = applySeSymptomOther(form, otherDraft);
                    if (!next.symptomOther && !next.symptom?.label) return;
                    autoAskedRef.current = null;
                    setForm(next);
                    setOtherDraft("");
                    setEditing(null);
                  }}
                >
                  <input
                    type="text"
                    placeholder="Describe what you're noticing…"
                    aria-label="Describe your symptom"
                    value={otherDraft}
                    disabled={busy}
                    onChange={(e) => setOtherDraft(e.target.value)}
                  />
                  <button
                    type="submit"
                    className="primary-button intake-continue"
                    disabled={busy || !otherDraft.trim()}
                  >
                    Continue
                  </button>
                </form>
              )}
            </CardFrame>
          );
        }

        if (card.id === "timing") {
          return (
            <CardFrame
              key={card.id}
              step={step}
              title="When did this start?"
              hint={null}
              status={editing === "timing" ? "active" : card.status}
              summary={seTimingSummary(form)}
              onEdit={() => {
                autoAskedRef.current = null;
                setForm((prev) => ({ ...prev, timing: null }));
                setEditing("timing");
              }}
              disabled={busy}
            >
              <OptionButtons
                options={SIDE_EFFECT_TIMING_OPTIONS}
                disabled={busy}
                onPick={(option) => {
                  autoAskedRef.current = null;
                  setForm(applySeTiming(form, option));
                  setEditing(null);
                }}
              />
            </CardFrame>
          );
        }

        if (card.id === "ask") {
          return (
            <CardFrame
              key={card.id}
              step={step}
              title="Getting your answer"
              status="active"
              disabled
            >
              <p className="intake-loading" role="status">
                <span className="intake-loading-dot" aria-hidden="true" />
                Checking the medication label…
              </p>
            </CardFrame>
          );
        }

        if (card.id === "after") {
          return (
            <CardFrame
              key={card.id}
              step={step}
              title="What's next?"
              hint="Would you like to ask about another side effect, or review all of your medications?"
              status="active"
              disabled={busy}
            >
              <OptionButtons
                options={SIDE_EFFECT_AFTER_OPTIONS}
                disabled={busy}
                onPick={(option) => {
                  if (option.id === "another") {
                    autoAskedRef.current = null;
                    setForm(clearSeAfterMedication(form));
                    setEditing(null);
                  }
                  onAfterOption?.(option);
                }}
              />
            </CardFrame>
          );
        }

        return null;
      })}

      {cardError && <p className="intake-card-error" role="alert">{cardError}</p>}
    </div>
  );
}
