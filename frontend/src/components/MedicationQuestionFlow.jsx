import { useMemo, useRef, useState } from "react";
import { autocompleteMedications, extractMedicationsFile } from "../api";
import {
  applyMqFreeTextQuestion,
  applyMqGateAnswer,
  applyMqMedication,
  applyMqTopicChoice,
  clearMqQuestion,
  emptyMqForm,
  mqAskPayload,
  mqFormReadyToAsk,
  mqQuestionChoices,
  mqQuestionPrompt,
  visibleMqCards,
} from "../lib/medicationQuestionForm";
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

function mqCardBaseId(cardId) {
  const id = String(cardId || "");
  if (id.startsWith("gate:")) return "gate";
  return id;
}

function mqProgressForCards(cards, answered) {
  if (answered) {
    return {
      phaseLabel: "Complete",
      percent: 100,
      detail: "Your answers are still here — edit a section to ask again.",
    };
  }
  const completedCount = cards.filter((card) => card.complete).length;
  const active = cards.find((card) => !card.complete) || cards[cards.length - 1];
  const baseId = mqCardBaseId(active?.id);
  const labels = {
    medication: "Medication",
    question: "Your question",
    gate: "A few details first",
    ask: "Ready to ask",
  };
  const percents = {
    medication: 25,
    question: 50,
    gate: 70,
    ask: 90,
  };
  return {
    phaseLabel: labels[baseId] || "Medication question",
    percent: percents[baseId] || 15,
    detail: completedCount
      ? `${completedCount} step${completedCount === 1 ? "" : "s"} completed`
      : "Let’s get started",
  };
}

/**
 * Progressive form for medication Q&A. On ask, calls onAsk with the same
 * { medication, question, questionId, facts } payload PatientHome used before.
 */
export default function MedicationQuestionFlow({
  disabled = false,
  hidden = false,
  answered = false,
  onAsk,
  onNotice,
}) {
  const [form, setForm] = useState(() => emptyMqForm());
  const [editing, setEditing] = useState(null);
  const [freeText, setFreeText] = useState("");
  const [cardError, setCardError] = useState(null);
  const [fileBusy, setFileBusy] = useState(false);
  const fileRef = useRef(null);
  const medCatalogRef = useRef(new Map());

  const cards = useMemo(() => visibleMqCards(form), [form]);
  const mqProgress = mqProgressForCards(cards, answered);
  const busy = disabled || fileBusy;
  const choices = mqQuestionChoices(form);
  const awaitingOwnQuestion = form.questionId === "other" && !form.questionText;
  const onTopicScreen = form.questionMenu !== "topics";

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
      setForm(applyMqMedication(emptyMqForm(), names[0]));
      setEditing(null);
      onNotice?.(
        names.length > 1
          ? `From your file we selected ${names[0]}. Edit if that isn't the medicine you meant.`
          : `From your file we selected ${names[0]}.`
      );
    } catch (err) {
      setCardError(err.message);
    } finally {
      setFileBusy(false);
    }
  }

  function submitAsk() {
    if (!mqFormReadyToAsk(form) || busy) return;
    onAsk?.(mqAskPayload(form));
  }

  return (
    <div
      className={[
        "intake-form-stack",
        answered ? "intake-form-stack--reviewed" : "",
        hidden ? "intake-form-stack--screen-hide" : "",
      ].filter(Boolean).join(" ")}
      aria-label="Medication question form"
    >
      {answered ? (
        <p className="review-form-retained">
          {mqProgress.detail}
        </p>
      ) : (
        <FormProgressBar
          title="Medication question"
          phaseLabel={mqProgress.phaseLabel}
          percent={mqProgress.percent}
          detail={mqProgress.detail}
        />
      )}

      {cards.map((card, index) => {
        const step = index + 1;
        if (card.id === "medication") {
          return (
            <CardFrame
              key={card.id}
              step={step}
              title="Which medication?"
              hint="Search and pick the medicine you have a question about — or upload a photo or PDF."
              status={editing === "medication" ? "active" : card.status}
              summary={form.medication || ""}
              onEdit={() => {
                setForm(emptyMqForm());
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
                  setForm(applyMqMedication(form, name));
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

        if (card.id === "question") {
          return (
            <CardFrame
              key={card.id}
              step={step}
              title="Your question"
              hint={mqQuestionPrompt(form)}
              status={editing === "question" ? "active" : card.status}
              summary={form.questionLabel || form.questionText}
              onEdit={() => {
                setForm(clearMqQuestion(form));
                setFreeText("");
                setEditing("question");
              }}
              disabled={busy}
            >
              {onTopicScreen && (
                <button
                  type="button"
                  className="intake-inline-action"
                  disabled={busy}
                  onClick={() => setForm((prev) => ({
                    ...prev,
                    questionMenu: "topics",
                    questionId: null,
                    questionText: "",
                    questionLabel: "",
                  }))}
                >
                  ← All topics
                </button>
              )}
              {!awaitingOwnQuestion && (
                <OptionButtons
                  options={choices}
                  disabled={busy}
                  onPick={(suggestion) => {
                    setForm(applyMqTopicChoice(form, suggestion));
                    setEditing(null);
                  }}
                />
              )}
              {awaitingOwnQuestion && (
                <form
                  className="intake-field-row"
                  onSubmit={(e) => {
                    e.preventDefault();
                    const next = applyMqFreeTextQuestion(form, freeText);
                    if (!next.questionText) return;
                    setForm(next);
                    setFreeText("");
                    setEditing(null);
                  }}
                >
                  <input
                    type="text"
                    placeholder="Type your question about this medication…"
                    aria-label="Your own question"
                    value={freeText}
                    disabled={busy}
                    onChange={(e) => setFreeText(e.target.value)}
                  />
                  <button
                    type="submit"
                    className="primary-button intake-continue"
                    disabled={busy || !freeText.trim()}
                  >
                    Continue
                  </button>
                </form>
              )}
            </CardFrame>
          );
        }

        if (card.id.startsWith("gate:")) {
          const gate = card.gate;
          return (
            <CardFrame
              key={card.id}
              step={step}
              title="A few details first"
              hint={gate.prompt}
              status="active"
              disabled={busy}
            >
              {gate.freeText ? (
                <CardSearchInput
                  placeholder={gate.placeholder || "Type to search, then pick a medication…"}
                  ariaLabel={gate.prompt}
                  disabled={busy}
                  fetchSuggestions={fetchMedSuggestions}
                  renderLabel={(item) => suggestionDisplay(item) || suggestionName(item)}
                  onPick={(item) => {
                    const name = suggestionName(item);
                    if (!name) return;
                    rememberMedicationNames(medCatalogRef.current, [name]);
                    setForm(applyMqGateAnswer(form, gate.id, name, name));
                  }}
                />
              ) : (
                <OptionButtons
                  options={gate.options || []}
                  disabled={busy}
                  onPick={(option) => {
                    setForm(applyMqGateAnswer(
                      form,
                      gate.id,
                      option.value,
                      option.label
                    ));
                  }}
                />
              )}
            </CardFrame>
          );
        }

        if (card.id === "ask") {
          return (
            <CardFrame
              key={card.id}
              step={step}
              title={answered ? "Ask again" : "Ready to ask"}
              hint={
                answered
                  ? "Edit any section above, then ask again with your updated details."
                  : "Check the answers above — tap any section to edit."
              }
              status="active"
              disabled={busy}
            >
              <div className="intake-card-actions">
                <button
                  type="button"
                  className="primary-button intake-continue intake-submit"
                  disabled={busy || editing != null || !mqFormReadyToAsk(form)}
                  onClick={submitAsk}
                >
                  {answered ? "Ask again" : "Get my answer"}
                </button>
              </div>
            </CardFrame>
          );
        }

        return null;
      })}

      {cardError && <p className="intake-card-error" role="alert">{cardError}</p>}
    </div>
  );
}
