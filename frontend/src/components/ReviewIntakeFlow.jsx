import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  analyzeFile,
  autocompleteAllergyAllergens,
  autocompleteMedications,
  evaluateAdaptiveIntake,
  extractCase,
  fetchAllergyOptions,
} from "../api";
import {
  adaptiveIntakePayload,
  allergyDisplayLabel,
  allergyRecordKey,
  buildLabelDerivedAllergyRecord,
  buildPatientReportedAllergyRecord,
  buildRxNormAllergyRecord,
  flattenLabFields,
  followUpBlockLabel,
  labWhyForKey,
  mergeAllergyRecords,
  normalizeAllergyOptions,
  PICK_EXACT_DATE,
  recommendAllergyOptions,
  recommendAllergyReactionOptions,
  reproductiveLabel,
} from "../lib/adaptiveIntake";
import {
  filterMedicationsByPrefix,
  filterMedicationsPreservingOrder,
  rememberMedicationNames,
  suggestionDisplay,
  suggestionName,
} from "../lib/medAutocomplete";
import {
  addMedicationToForm,
  answeredFollowUpQuestionIds,
  answeredFollowUpRows,
  applyFollowUpAnswer,
  clearFollowUpBlockAnswers,
  emptyReviewForm,
  followUpAnswerBagKey,
  medicationNamesFromAnalysis,
  mergeExtractedIntoForm,
  nextFollowUpQuestion,
  parseReviewAge,
  removeMedicationFromForm,
  REVIEW_OB_CARE_OPTIONS,
  REVIEW_REPRODUCTIVE_OPTIONS,
  REVIEW_SEX_OPTIONS,
  reviewProfileFromForm,
  visibleReviewCards,
  withReviewObCare,
} from "../lib/reviewIntakeForm";

const SEARCH_DEBOUNCE_MS = 180;

const CARD_COPY = {
  medications: {
    title: "Your medications",
    hint: "Search and add each medicine you take — or upload photos of your bottles or a PDF of your list.",
  },
  age: { title: "Your age", hint: "Dosing and safety checks change with age." },
  sex: { title: "Your sex", hint: "Some medicine risks differ by sex." },
  reproductive: {
    title: "About you",
    hint: "Which of these best describes you right now?",
  },
  ob_care: {
    title: "OB care",
    hint: "Are you currently under the care of an obstetrician (OB/GYN)?",
  },
  allergies: {
    title: "Medication allergies",
    hint: "Have you ever had an allergic or serious adverse reaction to any of the following? Select all that apply.",
  },
  labs: {
    title: "Recent lab results",
    hint: "Your medications' labeling recommends monitoring these labs. Enter what you know — leave the rest blank.",
  },
  submit: {
    title: "Ready to review",
    hint: "Check the answers above — tap any section to edit. Then run your review.",
  },
};

/** Debounced typeahead input with a suggestion listbox, scoped to one card. */
function CardSearchInput({
  placeholder,
  ariaLabel,
  disabled,
  fetchSuggestions,
  renderLabel,
  onPick,
  emptyAction,
}) {
  const [query, setQuery] = useState("");
  const [options, setOptions] = useState([]);
  const [active, setActive] = useState(0);
  const timerRef = useRef(null);
  const requestRef = useRef(0);

  useEffect(() => () => {
    if (timerRef.current) clearTimeout(timerRef.current);
  }, []);

  function update(next) {
    setQuery(next);
    setActive(0);
    if (timerRef.current) clearTimeout(timerRef.current);
    const token = next.trim();
    if (!token) {
      setOptions([]);
      return;
    }
    const requestId = ++requestRef.current;
    timerRef.current = setTimeout(async () => {
      try {
        const rows = await fetchSuggestions(token);
        if (requestId !== requestRef.current) return;
        setOptions(rows || []);
        setActive(0);
      } catch {
        if (requestId === requestRef.current) setOptions([]);
      }
    }, SEARCH_DEBOUNCE_MS);
  }

  function pick(item) {
    onPick(item, query);
    setQuery("");
    setOptions([]);
    setActive(0);
  }

  return (
    <div className="intake-search">
      <input
        type="text"
        value={query}
        placeholder={placeholder}
        aria-label={ariaLabel}
        autoComplete="off"
        disabled={disabled}
        onChange={(e) => update(e.target.value)}
        onKeyDown={(e) => {
          if (!options.length) return;
          if (e.key === "ArrowDown") {
            e.preventDefault();
            setActive((i) => (i + 1) % options.length);
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            setActive((i) => (i - 1 + options.length) % options.length);
          } else if (e.key === "Enter" || e.key === "Tab") {
            e.preventDefault();
            if (options[active]) pick(options[active]);
          } else if (e.key === "Escape") {
            setOptions([]);
          }
        }}
      />
      {options.length > 0 && (
        <div className="intake-search-options" role="listbox" aria-label={ariaLabel}>
          {options.map((item, index) => {
            const label = renderLabel(item);
            return (
              <button
                key={`${label}::${index}`}
                type="button"
                role="option"
                aria-selected={index === active}
                className={
                  index === active
                    ? "intake-search-option intake-search-option--active"
                    : "intake-search-option"
                }
                onMouseDown={(event) => {
                  event.preventDefault();
                  pick(item);
                }}
              >
                {label}
              </button>
            );
          })}
        </div>
      )}
      {emptyAction && query.trim() && (
        <button
          type="button"
          className="intake-inline-action"
          disabled={disabled}
          onClick={() => {
            emptyAction.onSave(query.trim());
            setQuery("");
            setOptions([]);
          }}
        >
          {emptyAction.label}
        </button>
      )}
    </div>
  );
}

function CardFrame({ step, title, hint, status, summary, onEdit, disabled, children }) {
  const complete = status === "complete";
  return (
    <section className={`intake-card intake-card--${status}`}>
      <header className="intake-card-head">
        <span className="intake-card-step" aria-hidden="true">
          {complete ? "✓" : step}
        </span>
        <div className="intake-card-heading">
          <h3 className="intake-card-title">{title}</h3>
          {!complete && hint && <p className="intake-card-hint">{hint}</p>}
        </div>
        {complete && onEdit && (
          <button
            type="button"
            className="intake-card-edit"
            disabled={disabled}
            onClick={onEdit}
          >
            Edit
          </button>
        )}
      </header>
      {complete ? (
        summary ? <div className="intake-card-summary">{summary}</div> : null
      ) : (
        <div className="intake-card-body">{children}</div>
      )}
    </section>
  );
}

function OptionButtons({ prompt, options, onPick, disabled, selected = [] }) {
  return (
    <div className="intake-choice-block">
      {prompt ? <p className="intake-current-q">{prompt}</p> : null}
      <div className="intake-options" role="group">
        {options.map((option) => {
          const label = typeof option === "string" ? option : option.label;
          const key = typeof option === "string" ? option : option.id || option.label;
          const isSelected = selected.includes(label);
          return (
            <button
              key={key}
              type="button"
              className={
                isSelected
                  ? "intake-option intake-option--selected"
                  : "intake-option"
              }
              disabled={disabled}
              onClick={() => onPick(option)}
            >
              {label}
            </button>
          );
        })}
      </div>
    </div>
  );
}

/**
 * Progressive intake form for "Review all of my medications".
 *
 * Renders a growing stack of form cards inside the chat thread. Exposes
 * `ingestFreeText(text)` so the chat composer can feed conversational input
 * through `/api/extract/case` into the same form.
 */
const ReviewIntakeFlow = forwardRef(function ReviewIntakeFlow(
  {
    initialMedications = [],
    disabled = false,
    hidden = false,
    reviewed = false,
    onNotice,
    onSubmit,
  },
  ref
) {
  const [form, setForm] = useState(() => emptyReviewForm(initialMedications));
  const [editing, setEditing] = useState(null);
  const [followUpQueue, setFollowUpQueue] = useState(null);
  const [labPanels, setLabPanels] = useState(null);
  const [allergyOptions, setAllergyOptions] = useState([]);
  const [cardError, setCardError] = useState(null);
  const [fileBusy, setFileBusy] = useState(false);
  const [parsing, setParsing] = useState(false);

  // Card-local drafts
  const [ageDraft, setAgeDraft] = useState("");
  const [labDraft, setLabDraft] = useState({});
  const [allergySelectedIds, setAllergySelectedIds] = useState([]);
  const [allergyOtherRecords, setAllergyOtherRecords] = useState([]);
  const [allergyListPick, setAllergyListPick] = useState([]);
  const [followUpMulti, setFollowUpMulti] = useState([]);
  const [followUpOtherText, setFollowUpOtherText] = useState(null);
  const [followUpDate, setFollowUpDate] = useState(null);
  const [followUpFreeText, setFollowUpFreeText] = useState("");

  const fileRef = useRef(null);
  const formRef = useRef(form);
  formRef.current = form;
  const medCatalogRef = useRef(new Map());
  const followUpFetchRef = useRef(null);
  const labFetchRef = useRef(null);

  const cards = useMemo(
    () => visibleReviewCards(form, { followUpQueue, labPanels }),
    [form, followUpQueue, labPanels]
  );
  const visibleIds = useMemo(() => cards.map((card) => card.id).join("|"), [cards]);
  const allergiesVisible = visibleIds.split("|").includes("allergies");
  const medsKey = form.medications.join("|");

  /** Answers changed upstream — adaptive follow-ups and labs must re-evaluate. */
  const invalidateAdaptive = useCallback(() => {
    setFollowUpQueue(null);
    setLabPanels(null);
    followUpFetchRef.current = null;
    labFetchRef.current = null;
  }, []);

  // Allergy chip options: DailyMed regimen questionnaire, fallback chips offline.
  useEffect(() => {
    if (!allergiesVisible || !form.medications.length) return undefined;
    let live = true;
    setAllergyOptions((prev) => (prev.length ? prev : recommendAllergyOptions(form.medications)));
    fetchAllergyOptions(form.medications)
      .then((result) => {
        if (!live) return;
        const normalized = normalizeAllergyOptions(result?.options);
        if (normalized.length) setAllergyOptions(normalized);
      })
      .catch(() => {});
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [allergiesVisible, medsKey]);

  // Adaptive follow-up queue — fetched once per profile snapshot.
  useEffect(() => {
    if (!visibleIds.split("|").includes("followups_loading")) return undefined;
    const snapshotKey = JSON.stringify(adaptiveIntakePayload(reviewProfileFromForm(form), {
      answeredQuestionIds: answeredFollowUpQuestionIds(form),
    }));
    if (followUpFetchRef.current === snapshotKey) return undefined;
    followUpFetchRef.current = snapshotKey;
    let live = true;
    evaluateAdaptiveIntake(JSON.parse(snapshotKey))
      .then((result) => {
        if (!live) return;
        // Persist derived numeric labs, but never surface eGFR / CrCl as inputs.
        if (result?.labs && typeof result.labs === "object") {
          const derived = {};
          for (const [key, value] of Object.entries(result.labs)) {
            if (key === "egfr" || key === "crcl") continue;
            if (typeof value === "number" && Number.isFinite(value)) derived[key] = value;
          }
          if (Object.keys(derived).length) {
            setForm((prev) => ({ ...prev, labs: { ...(prev.labs || {}), ...derived } }));
          }
        }
        setFollowUpQueue(Array.isArray(result?.follow_ups) ? result.follow_ups : []);
      })
      .catch(() => {
        if (live) setFollowUpQueue([]);
      });
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [visibleIds]);

  // Lab panels — re-evaluated after follow-up answers are in.
  useEffect(() => {
    if (!visibleIds.split("|").includes("labs_loading")) return undefined;
    const snapshotKey = JSON.stringify(adaptiveIntakePayload(reviewProfileFromForm(form), {
      answeredQuestionIds: answeredFollowUpQuestionIds(form),
    }));
    if (labFetchRef.current === snapshotKey) return undefined;
    labFetchRef.current = snapshotKey;
    let live = true;
    evaluateAdaptiveIntake(JSON.parse(snapshotKey))
      .then((result) => {
        if (!live) return;
        const panels = (Array.isArray(result?.lab_panels) ? result.lab_panels : [])
          .map((panel) => ({
            id: panel.id,
            title: panel.title,
            labs: (panel.labs || [])
              .filter((lab) => lab?.key !== "egfr")
              .map((lab) => ({ ...lab, why: lab.why || labWhyForKey(lab.key) })),
          }))
          .filter((panel) => panel.labs.length > 0);
        setLabPanels(panels);
      })
      .catch(() => {
        if (live) setLabPanels([]);
      });
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [visibleIds]);

  // Prefill lab fields with values already known (derived or extracted).
  useEffect(() => {
    if (!visibleIds.split("|").includes("labs") || form.labsDone) return;
    setLabDraft((prev) => {
      if (Object.keys(prev).length) return prev;
      const draft = {};
      for (const field of flattenLabFields(labPanels || [])) {
        if (form.labs?.[field.key] != null) draft[field.key] = String(form.labs[field.key]);
      }
      return draft;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [visibleIds]);

  useImperativeHandle(ref, () => ({
    /** Conversational input from the chat composer → structured form fields. */
    async ingestFreeText(text) {
      setParsing(true);
      try {
        const result = await extractCase(text);
        const { form: nextForm, captured } = mergeExtractedIntoForm(
          formRef.current,
          result?.extracted || {}
        );
        if (captured.length) {
          setForm(nextForm);
          invalidateAdaptive();
          setEditing(null);
          onNotice?.(
            `Thanks — I filled in ${captured.join(", ")} for you. `
            + "Check the form and keep going from the highlighted step."
          );
        } else {
          onNotice?.(
            "I couldn't pull structured details from that. "
            + "Use the form to search for each medicine, or upload a photo or PDF."
          );
        }
      } catch (err) {
        onNotice?.(err.message);
      } finally {
        setParsing(false);
      }
    },
  }), [invalidateAdaptive, onNotice]);

  const busy = disabled || fileBusy || parsing;

  function activateEdit(cardId) {
    setCardError(null);
    if (cardId === "age") setAgeDraft(form.age != null ? String(form.age) : "");
    if (cardId === "labs") {
      const draft = {};
      for (const field of flattenLabFields(labPanels || [])) {
        if (form.labs?.[field.key] != null) draft[field.key] = String(form.labs[field.key]);
      }
      setLabDraft(draft);
    }
    setEditing(cardId);
  }

  function completeCard(mutate, { invalidate = false } = {}) {
    setCardError(null);
    setForm((prev) => mutate(prev));
    if (invalidate) invalidateAdaptive();
    setEditing(null);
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
      setForm((prev) => {
        let next = prev;
        for (const name of names) next = addMedicationToForm(next, name);
        return next;
      });
      invalidateAdaptive();
      onNotice?.(`From your file we added: ${names.join(", ")}. Remove any that don't belong, then continue.`);
    } catch (err) {
      setCardError(err.message);
    } finally {
      setFileBusy(false);
    }
  }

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
      // Offline — fall back to the local prefix catalog.
    }
    return local;
  }

  async function fetchAllergySuggestions(token) {
    const response = await autocompleteAllergyAllergens(token, 8);
    return (response?.suggestions || []).filter(Boolean);
  }

  // ---- Allergy card helpers -------------------------------------------------

  const allergyChips = allergyOptions.length
    ? allergyOptions
    : recommendAllergyOptions(form.medications);

  function toggleAllergyChip(option) {
    setCardError(null);
    if (option.kind === "nkda") {
      setAllergySelectedIds([]);
      setAllergyOtherRecords([]);
      setAllergyListPick([]);
      completeCard((prev) => ({
        ...prev,
        allergies: [],
        allergiesReviewed: true,
        allergyDetails: undefined,
        allergyDetailsByMed: undefined,
      }), { invalidate: true });
      return;
    }
    setAllergySelectedIds((prev) => (
      prev.includes(option.id)
        ? prev.filter((id) => id !== option.id)
        : [...prev, option.id]
    ));
  }

  function saveAllergySelection() {
    const selected = new Set(allergySelectedIds);
    const records = [];
    let listOption = null;
    for (const option of allergyChips) {
      if (!selected.has(option.id)) continue;
      if (option.kind === "other") continue;
      if (option.kind === "medication" && option.id === "current_list") {
        listOption = option;
        continue;
      }
      const record = option.kind === "class"
        ? buildLabelDerivedAllergyRecord(option)
        : {
          allergy: option.label,
          source: option.source || "regimen",
          input_method: "label_derived_option",
          concept_id: option.id,
        };
      if (record) records.push(record);
    }

    if (listOption) {
      const meds = (listOption.medications?.length ? listOption.medications : form.medications)
        .map((name) => String(name || "").trim())
        .filter(Boolean);
      if (meds.length === 1) {
        records.push({
          allergy: meds[0],
          source: "regimen",
          input_method: "label_derived_option",
          concept_id: allergyRecordKey(meds[0]),
        });
      } else if (!allergyListPick.length) {
        setCardError("Select which medication(s) from your list caused a reaction.");
        return;
      } else {
        for (const name of allergyListPick) {
          records.push({
            allergy: name,
            source: "regimen",
            input_method: "label_derived_option",
            concept_id: allergyRecordKey(name),
          });
        }
      }
    }

    const merged = mergeAllergyRecords(records, allergyOtherRecords);
    if (!merged.length) {
      setCardError("Select at least one option — or choose “No known drug allergies”.");
      return;
    }
    completeCard((prev) => ({
      ...prev,
      allergies: merged,
      allergiesReviewed: true,
    }), { invalidate: true });
  }

  // ---- Follow-up card helpers ----------------------------------------------

  function resetFollowUpDrafts() {
    setFollowUpMulti([]);
    setFollowUpOtherText(null);
    setFollowUpDate(null);
    setFollowUpFreeText("");
  }

  function answerFollowUpQuestion(item, question, value) {
    const medKey = followUpAnswerBagKey(item);
    completeCard((prev) => applyFollowUpAnswer(prev, medKey, question.id, value));
    resetFollowUpDrafts();
  }

  function saveFollowUpMulti(item, question) {
    if (!followUpMulti.length) return;
    if (question.id === "allergy_reaction" && followUpMulti.includes("Other")) {
      if (!String(followUpOtherText || "").trim()) {
        setFollowUpOtherText("");
        return;
      }
      const medKey = followUpAnswerBagKey(item);
      const description = followUpOtherText.trim();
      completeCard((prev) => applyFollowUpAnswer(
        applyFollowUpAnswer(prev, medKey, question.id, followUpMulti),
        medKey,
        "allergy_reaction_other",
        description
      ));
      resetFollowUpDrafts();
      return;
    }
    answerFollowUpQuestion(item, question, followUpMulti);
  }

  function toggleFollowUpMulti(question, option) {
    const exclusive = question.id === "allergy_emergency" && option === "No emergency treatment";
    setFollowUpMulti((prev) => {
      if (exclusive) return prev.includes(option) ? [] : [option];
      const base = question.id === "allergy_emergency"
        ? prev.filter((item) => item !== "No emergency treatment")
        : prev;
      return base.includes(option)
        ? base.filter((item) => item !== option)
        : [...base, option];
    });
  }

  // ---- Card rendering -------------------------------------------------------

  function renderMedicationsCard(card, step) {
    const summary = form.medications.join(", ");
    return (
      <CardFrame
        key={card.id}
        step={step}
        title={CARD_COPY.medications.title}
        hint={CARD_COPY.medications.hint}
        status={editing === "medications" ? "active" : card.status}
        summary={summary}
        onEdit={() => activateEdit("medications")}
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
                  onClick={() => setForm((prev) => removeMedicationFromForm(prev, name))}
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
            setForm((prev) => addMedicationToForm(prev, name));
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
            onClick={() => completeCard(
              (prev) => ({ ...prev, medsConfirmed: true }),
              { invalidate: editing === "medications" }
            )}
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

  function renderAgeCard(card, step) {
    const valid = parseReviewAge(ageDraft) != null;
    return (
      <CardFrame
        key={card.id}
        step={step}
        title={CARD_COPY.age.title}
        hint={CARD_COPY.age.hint}
        status={editing === "age" ? "active" : card.status}
        summary={form.age != null ? `${form.age} years old` : ""}
        onEdit={() => activateEdit("age")}
        disabled={busy}
      >
        <form
          className="intake-field-row"
          onSubmit={(e) => {
            e.preventDefault();
            const age = parseReviewAge(ageDraft);
            if (age == null) return;
            completeCard((prev) => ({ ...prev, age }), { invalidate: editing === "age" });
          }}
        >
          <input
            type="text"
            inputMode="numeric"
            pattern="[0-9]*"
            placeholder="e.g. 68"
            aria-label="Your age"
            value={ageDraft}
            disabled={busy}
            onChange={(e) => setAgeDraft(e.target.value.replace(/\D/g, "").slice(0, 3))}
          />
          <button type="submit" className="primary-button intake-continue" disabled={busy || !valid}>
            Continue
          </button>
        </form>
      </CardFrame>
    );
  }

  function renderSexCard(card, step) {
    return (
      <CardFrame
        key={card.id}
        step={step}
        title={CARD_COPY.sex.title}
        hint={null}
        status={editing === "sex" ? "active" : card.status}
        summary={form.sex ? form.sex[0].toUpperCase() + form.sex.slice(1) : ""}
        onEdit={() => activateEdit("sex")}
        disabled={busy}
      >
        <OptionButtons
          prompt={CARD_COPY.sex.hint}
          options={REVIEW_SEX_OPTIONS}
          disabled={busy}
          onPick={(option) => completeCard((prev) => {
            const next = { ...prev, sex: option.sex };
            if (option.sex === "male") {
              next.pregnant = false;
              next.breastfeeding = false;
              next.menopausal = null;
              next.reproductiveDone = false;
              next.obCare = null;
            } else if (prev.sex !== "female") {
              next.reproductiveDone = false;
              next.obCare = null;
            }
            return next;
          }, { invalidate: editing === "sex" })}
        />
      </CardFrame>
    );
  }

  function renderReproductiveCard(card, step) {
    const summary = reproductiveLabel({
      sex: form.sex,
      pregnant: form.pregnant,
      breastfeeding: form.breastfeeding,
      menopausal: form.menopausal,
    }) || "";
    return (
      <CardFrame
        key={card.id}
        step={step}
        title={CARD_COPY.reproductive.title}
        hint={null}
        status={editing === "reproductive" ? "active" : card.status}
        summary={summary}
        onEdit={() => activateEdit("reproductive")}
        disabled={busy}
      >
        <OptionButtons
          prompt={CARD_COPY.reproductive.hint}
          options={REVIEW_REPRODUCTIVE_OPTIONS}
          disabled={busy}
          onPick={(option) => completeCard((prev) => ({
            ...prev,
            pregnant: option.pregnant,
            breastfeeding: option.breastfeeding,
            menopausal: option.menopausal,
            reproductiveDone: true,
            // OB is re-asked whenever Pregnant or Breastfeeding is chosen.
            obCare: (option.pregnant || option.breastfeeding) ? null : prev.obCare,
          }), { invalidate: editing === "reproductive" })}
        />
      </CardFrame>
    );
  }

  function renderObCareCard(card, step) {
    return (
      <CardFrame
        key={card.id}
        step={step}
        title={CARD_COPY.ob_care.title}
        hint={null}
        status={editing === "ob_care" ? "active" : card.status}
        summary={form.obCare || ""}
        onEdit={() => activateEdit("ob_care")}
        disabled={busy}
      >
        <OptionButtons
          prompt={CARD_COPY.ob_care.hint}
          options={REVIEW_OB_CARE_OPTIONS}
          disabled={busy}
          onPick={(option) => completeCard(
            (prev) => withReviewObCare(prev, option.label),
            { invalidate: editing === "ob_care" }
          )}
        />
      </CardFrame>
    );
  }

  function renderAllergiesCard(card, step) {
    const summary = form.allergiesReviewed
      ? (form.allergies.length
        ? form.allergies.map((item) => allergyDisplayLabel(item)).join(", ")
        : "No known drug allergies")
      : "";
    const otherSelected = allergySelectedIds.includes("other");
    const listOption = allergyChips.find((option) => option.id === "current_list");
    const listSelected = listOption && allergySelectedIds.includes("current_list");
    const listMeds = listSelected
      ? (listOption.medications?.length ? listOption.medications : form.medications)
      : [];
    const hasSelection = allergySelectedIds.some((id) => id !== "other")
      || allergyOtherRecords.length > 0;
    return (
      <CardFrame
        key={card.id}
        step={step}
        title={CARD_COPY.allergies.title}
        hint={null}
        status={editing === "allergies" ? "active" : card.status}
        summary={summary}
        onEdit={() => activateEdit("allergies")}
        disabled={busy}
      >
        <OptionButtons
          prompt={CARD_COPY.allergies.hint}
          options={allergyChips}
          disabled={busy}
          selected={allergyChips
            .filter((option) => allergySelectedIds.includes(option.id))
            .map((option) => option.label)}
          onPick={toggleAllergyChip}
        />
        {listSelected && listMeds.length > 1 && (
          <div className="intake-subgroup">
            <OptionButtons
              prompt="Which medication(s) from your list caused a reaction? Select all that apply."
              options={listMeds}
              disabled={busy}
              selected={allergyListPick}
              onPick={(name) => setAllergyListPick((prev) => (
                prev.includes(name)
                  ? prev.filter((item) => item !== name)
                  : [...prev, name]
              ))}
            />
          </div>
        )}
        {otherSelected && (
          <div className="intake-subgroup">
            <p className="intake-subgroup-hint">
              Search for the medication, then pick a suggestion. If it isn't listed, save what you typed.
            </p>
            {allergyOtherRecords.length > 0 && (
              <div className="intake-chiprow">
                {allergyOtherRecords.map((record) => {
                  const label = allergyDisplayLabel(record);
                  return (
                    <span key={allergyRecordKey(record)} className="intake-chip">
                      {label}
                      <button
                        type="button"
                        className="intake-chip-remove"
                        aria-label={`Remove ${label}`}
                        disabled={busy}
                        onClick={() => setAllergyOtherRecords((prev) => prev.filter(
                          (item) => allergyRecordKey(item) !== allergyRecordKey(record)
                        ))}
                      >
                        ×
                      </button>
                    </span>
                  );
                })}
              </div>
            )}
            <CardSearchInput
              placeholder="Type to search allergies…"
              ariaLabel="Allergy search"
              disabled={busy}
              fetchSuggestions={fetchAllergySuggestions}
              renderLabel={(item) => allergyDisplayLabel(item) || item.name}
              onPick={(item, typed) => {
                const record = buildRxNormAllergyRecord(item, { typedText: typed });
                if (record) {
                  setAllergyOtherRecords((prev) => mergeAllergyRecords(prev, [record]));
                }
              }}
              emptyAction={{
                label: "I can't find it — save as typed",
                onSave: (text) => {
                  const record = buildPatientReportedAllergyRecord(text);
                  if (record) {
                    setAllergyOtherRecords((prev) => mergeAllergyRecords(prev, [record]));
                  }
                },
              }}
            />
          </div>
        )}
        <div className="intake-card-actions">
          <button
            type="button"
            className="primary-button intake-continue"
            disabled={busy || !hasSelection}
            onClick={saveAllergySelection}
          >
            Continue
          </button>
        </div>
      </CardFrame>
    );
  }

  function renderFollowUpCard(card, step) {
    const item = card.followUp;
    const isEditing = editing === card.id;
    const question = nextFollowUpQuestion(item, form.medFollowUps);
    const rows = answeredFollowUpRows(item, form.medFollowUps);
    const summary = rows.map((row) => row.display).join(" · ");
    const title = `${followUpBlockLabel(item)} — a few details`;

    let body = null;
    if (question) {
      const options = question.id === "allergy_reaction" && !(question.options || []).length
        ? recommendAllergyReactionOptions(form.allergies)
        : (question.options || []);
      const isDate = question.type === "date" || followUpDate === question.id;
      const needsOther = question.id === "allergy_reaction" && followUpOtherText !== null;

      if (needsOther) {
        body = (
          <>
            {question.prompt ? (
              <p className="intake-current-q">{question.prompt}</p>
            ) : null}
            <form
              className="intake-field-row"
              onSubmit={(e) => {
                e.preventDefault();
                saveFollowUpMulti(item, question);
              }}
            >
              <input
                type="text"
                placeholder="Describe your reaction…"
                aria-label="Describe your reaction"
                value={followUpOtherText}
                disabled={busy}
                onChange={(e) => setFollowUpOtherText(e.target.value)}
              />
              <button
                type="submit"
                className="primary-button intake-continue"
                disabled={busy || !String(followUpOtherText || "").trim()}
              >
                Continue
              </button>
            </form>
          </>
        );
      } else if (isDate) {
        body = (
          <>
            {question.prompt ? (
              <p className="intake-current-q">{question.prompt}</p>
            ) : null}
            <div className="intake-field-row">
              <input
                type="date"
                aria-label={question.prompt}
                max={new Date().toISOString().slice(0, 10)}
                value={followUpFreeText}
                disabled={busy}
                onChange={(e) => setFollowUpFreeText(e.target.value)}
              />
              <button
                type="button"
                className="primary-button intake-continue"
                disabled={busy || !followUpFreeText.trim()}
                onClick={() => answerFollowUpQuestion(item, question, followUpFreeText.trim())}
              >
                Continue
              </button>
            </div>
          </>
        );
      } else if (options.length && question.multi) {
        body = (
          <>
            <OptionButtons
              prompt={question.prompt}
              options={options}
              disabled={busy}
              selected={followUpMulti}
              onPick={(option) => toggleFollowUpMulti(question, option)}
            />
            <div className="intake-card-actions">
              <button
                type="button"
                className="primary-button intake-continue"
                disabled={busy || !followUpMulti.length}
                onClick={() => saveFollowUpMulti(item, question)}
              >
                Continue
              </button>
            </div>
          </>
        );
      } else if (options.length) {
        body = (
          <OptionButtons
            prompt={question.prompt}
            options={options}
            disabled={busy}
            onPick={(option) => {
              if (
                option === PICK_EXACT_DATE
                && (question.id === "start_date" || question.id === "last_dose")
              ) {
                setFollowUpDate(question.id);
                setFollowUpFreeText("");
                return;
              }
              answerFollowUpQuestion(item, question, option);
            }}
          />
        );
      } else {
        body = (
          <>
            {question.prompt ? (
              <p className="intake-current-q">{question.prompt}</p>
            ) : null}
            <form
              className="intake-field-row"
              onSubmit={(e) => {
                e.preventDefault();
                const text = followUpFreeText.trim();
                if (text) answerFollowUpQuestion(item, question, text);
              }}
            >
              <input
                type="text"
                placeholder="Type your answer…"
                aria-label={question.prompt}
                value={followUpFreeText}
                disabled={busy}
                onChange={(e) => setFollowUpFreeText(e.target.value)}
              />
              <button
                type="submit"
                className="primary-button intake-continue"
                disabled={busy || !followUpFreeText.trim()}
              >
                Continue
              </button>
            </form>
          </>
        );
      }
    }

    return (
      <CardFrame
        key={card.id}
        step={step}
        title={title}
        hint={null}
        status={isEditing ? "active" : card.status}
        summary={summary}
        onEdit={() => {
          resetFollowUpDrafts();
          setForm((prev) => clearFollowUpBlockAnswers(prev, item));
          activateEdit(card.id);
        }}
        disabled={busy}
      >
        {rows.length > 0 && (
          <ul className="intake-answered-list">
            {rows.map((row) => (
              <li key={row.question.id}>
                <span className="intake-answered-q">{row.question.prompt}</span>
                <span className="intake-answered-a">{row.display}</span>
              </li>
            ))}
          </ul>
        )}
        {body}
      </CardFrame>
    );
  }

  function renderLabsCard(card, step) {
    const fields = flattenLabFields(labPanels || []);
    const entered = Object.entries(form.labs || {})
      .filter(([key]) => fields.some((field) => field.key === key));
    const summary = form.labsDone
      ? (entered.length
        ? entered.map(([key, value]) => {
          const field = fields.find((item) => item.key === key);
          return `${field?.label || key}: ${value}`;
        }).join(", ")
        : "Skipped")
      : "";
    return (
      <CardFrame
        key={card.id}
        step={step}
        title={CARD_COPY.labs.title}
        hint={CARD_COPY.labs.hint}
        status={editing === "labs" ? "active" : card.status}
        summary={summary}
        onEdit={() => activateEdit("labs")}
        disabled={busy}
      >
        <div className="intake-lab-grid">
          {fields.map((field) => (
            <label key={field.key} className="lab-enter-field">
              <span>
                {field.label}
                {field.unit ? ` (${field.unit})` : ""}
              </span>
              {field.why && <span className="lab-enter-why muted">{field.why}</span>}
              <input
                type="number"
                step="any"
                inputMode="decimal"
                value={labDraft[field.key] ?? ""}
                disabled={busy}
                placeholder={field.label}
                onChange={(e) => setLabDraft((prev) => ({ ...prev, [field.key]: e.target.value }))}
              />
            </label>
          ))}
        </div>
        <div className="intake-card-actions">
          <button
            type="button"
            className="primary-button intake-continue"
            disabled={busy}
            onClick={() => {
              setLabDraft({});
              completeCard((prev) => ({ ...prev, labsDone: true }));
            }}
          >
            Continue without labs
          </button>
          <button
            type="button"
            className="primary-button intake-continue"
            disabled={busy}
            onClick={() => completeCard((prev) => {
              const labs = { ...(prev.labs || {}) };
              for (const field of flattenLabFields(labPanels || [])) {
                const raw = labDraft[field.key];
                const value = parseFloat(raw);
                if (raw != null && raw !== "" && !Number.isNaN(value)) labs[field.key] = value;
                else delete labs[field.key];
              }
              return { ...prev, labs, labsDone: true };
            })}
          >
            Save lab results
          </button>
        </div>
      </CardFrame>
    );
  }

  function renderLoadingCard(card, step, label) {
    return (
      <CardFrame key={card.id} step={step} title={label} status="active" disabled>
        <p className="intake-loading" role="status">
          <span className="intake-loading-dot" aria-hidden="true" />
          Checking medication labeling…
        </p>
      </CardFrame>
    );
  }

  function renderSubmitCard(card, step) {
    return (
      <CardFrame
        key={card.id}
        step={step}
        title={reviewed ? "Update your review" : CARD_COPY.submit.title}
        hint={
          reviewed
            ? "Edit any section above, then run the review again with your updated answers."
            : CARD_COPY.submit.hint
        }
        status="active"
        disabled={busy}
      >
        <div className="intake-card-actions">
          <button
            type="button"
            className="primary-button intake-continue intake-submit"
            disabled={busy || editing != null}
            onClick={() => onSubmit?.(reviewProfileFromForm(form))}
          >
            {reviewed ? "Update my medication review" : "Run my medication review"}
          </button>
        </div>
      </CardFrame>
    );
  }

  const completedCount = cards.filter((card) => card.complete).length;
  const knownTotal = cards.length;

  return (
    <div
      className={[
        "intake-form-stack",
        reviewed ? "intake-form-stack--reviewed" : "",
        // Screen-only hide while the engine runs. Print CSS overrides this so
        // filled summaries still appear on the provider handout.
        hidden ? "intake-form-stack--screen-hide" : "",
      ].filter(Boolean).join(" ")}
      aria-label="Medication review form"
    >
      {reviewed ? (
        <p className="intake-form-progress muted">
          Your answers are still here — tap a section to edit, then update the review.
        </p>
      ) : (
        <p className="intake-form-progress muted">
          {completedCount} of {knownTotal}{cards.at(-1)?.id === "submit" ? "" : "+"} steps done
        </p>
      )}
      {cards.map((card, index) => {
        const step = index + 1;
        if (card.id === "medications") return renderMedicationsCard(card, step);
        if (card.id === "age") return renderAgeCard(card, step);
        if (card.id === "sex") return renderSexCard(card, step);
        if (card.id === "reproductive") return renderReproductiveCard(card, step);
        if (card.id === "ob_care") return renderObCareCard(card, step);
        if (card.id === "allergies") return renderAllergiesCard(card, step);
        if (card.id === "followups_loading") {
          return renderLoadingCard(card, step, "Reviewing your answers");
        }
        if (card.id.startsWith("followup:")) return renderFollowUpCard(card, step);
        if (card.id === "labs_loading") return renderLoadingCard(card, step, "Checking labs");
        if (card.id === "labs") return renderLabsCard(card, step);
        if (card.id === "submit") return renderSubmitCard(card, step);
        return null;
      })}
      {cardError && <p className="intake-card-error" role="alert">{cardError}</p>}
      {parsing && (
        <p className="intake-loading" role="status">
          <span className="intake-loading-dot" aria-hidden="true" />
          Reading your message…
        </p>
      )}
    </div>
  );
});

export default ReviewIntakeFlow;
