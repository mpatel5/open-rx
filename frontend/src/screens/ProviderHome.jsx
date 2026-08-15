import { useCallback, useEffect, useRef, useState } from "react";
import {
  analyzeDemo,
  analyzeManual,
  fetchDemoCases,
  streamAssistant,
} from "../api";
import ReviewIntakeFlow from "../components/ReviewIntakeFlow";
import ReviewProgress, { REVIEW_STEPS } from "../components/ReviewProgress";
import { insertMessageAfterIntake, looksLikeCaseUpdate } from "../lib/conversation";
import { intakePayloadFromProfile, profileToExtracted } from "../lib/clinicianIntake";
import { enrichAnalysisWithIntake } from "../lib/patientReviewPresentation";
import {
  ANALYSIS_COMPLETE_LEAD,
  buildProviderWorkspaceSnapshot,
} from "../lib/clinicianReview";
import {
  buildDraftIntakeRecord,
  deriveDraftIntakeStep,
} from "../lib/clinicianDraftIntakes";
import { missingLabsFromReport } from "../lib/missingLabs";
import { clinicianCaseLabel } from "../lib/clinicianCases";
import { blockReviewDrafting } from "../lib/clinicianRegistryStore";
import ArchivePatientDialog from "../components/clinical/ArchivePatientDialog";

const QUICK_PROMPTS = [
  { id: "polypharmacy", label: "Demo: polypharmacy", kind: "demo", demoId: "polypharmacy" },
  { id: "data_quality", label: "Demo: data quality", kind: "demo", demoId: "data_quality" },
  { id: "manual", label: "Structured intake", kind: "manual" },
  { id: "upload", label: "Upload chart", kind: "upload" },
];

function appendReviewFormAnchor(messages) {
  if ((messages || []).some((message) => message?.kind === "review_form")) {
    return messages;
  }
  return [
    ...(messages || []),
    {
      id: `${Date.now()}-review-form`,
      role: "system",
      kind: "review_form",
    },
  ];
}

function formatPrintDate() {
  return new Date().toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

const ANALYSIS_LEAD = ANALYSIS_COMPLETE_LEAD;

function hydrateProviderCase(savedCase) {
  const analysis = savedCase.report;
  const profile = savedCase.intakeProfile || analysis?.intakeProfile || null;
  return {
    caseId: savedCase.id,
    latestAnalysis: analysis,
    showIntake: true,
    caseSaved: true,
    savedCaseName: savedCase.name,
    initialProfile: profile,
    messages: [
      { id: `${savedCase.id}-review-form`, role: "system", kind: "review_form" },
      {
        id: `${savedCase.id}-analysis`,
        role: "system",
        text: ANALYSIS_LEAD,
        analysisLead: true,
      },
    ],
  };
}

function hydrateWorkspace(workspace) {
  if (!workspace) return null;
  return {
    caseId: workspace.caseId || null,
    latestAnalysis: null,
    showIntake: workspace.showIntake ?? true,
    caseSaved: Boolean(workspace.caseSaved),
    savedCaseName: workspace.savedCaseName || "",
    initialProfile: workspace.initialProfile || null,
    messages: workspace.messages || [],
  };
}

function formatSavedCaseWhen(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
  } catch {
    return "";
  }
}

function ProviderHome({
  provider,
  initialCase = null,
  workspace = null,
  activeAnalysis = null,
  draftId = null,
  savedCases = [],
  onOpenSavedCase,
  onArchiveSavedCase,
  onAnalysisComplete,
  onDraftUpdate,
  onLeaveToPanel,
  onNewReview,
  onSaveCase,
}) {
  const [archiveTarget, setArchiveTarget] = useState(null);
  // A newly started draft can legitimately have an empty message list while
  // already containing patient demographics or intake progress. Hydrate any
  // supplied workspace; requiring messages made Resume draft reopen blank.
  const hydrated = (workspace
    ? hydrateWorkspace(workspace)
    : null) || (initialCase ? hydrateProviderCase(initialCase) : null);
  const [messages, setMessages] = useState(hydrated?.messages || []);
  const [input, setInput] = useState("");
  const [running, setRunning] = useState(false);
  const [reviewTick, setReviewTick] = useState(0);
  const [asking, setAsking] = useState(false);
  const [showIntake, setShowIntake] = useState(Boolean(hydrated?.showIntake));
  const [latestAnalysis, setLatestAnalysis] = useState(hydrated?.latestAnalysis || null);
  const [initialProfile, setInitialProfile] = useState(hydrated?.initialProfile || null);
  const [caseId, setCaseId] = useState(hydrated?.caseId || null);
  const [caseSaved, setCaseSaved] = useState(Boolean(hydrated?.caseSaved));
  const [savedCaseName, setSavedCaseName] = useState(hydrated?.savedCaseName || "");
  const [saveNaming, setSaveNaming] = useState(false);
  const [saveNameDraft, setSaveNameDraft] = useState("");
  const [saveNotice, setSaveNotice] = useState(null);
  const [error, setError] = useState(null);
  const [pendingIngest, setPendingIngest] = useState(null);
  const bottomRef = useRef(null);
  const fileRef = useRef(null);
  const reviewFlowRef = useRef(null);
  const lastDraftSnapshotRef = useRef("");

  const handleIntakeProfileChange = useCallback((profile) => {
    setInitialProfile(profile);
    setCaseSaved(false);
    setSaveNotice(null);
    setSaveNaming(false);
  }, []);

  useEffect(() => {
    fetchDemoCases().catch(() => {});
  }, []);

  useEffect(() => {
    if (activeAnalysis?.summary) {
      setLatestAnalysis(activeAnalysis);
    }
  }, [activeAnalysis]);

  useEffect(() => {
    if (!draftId || !onDraftUpdate || latestAnalysis) return;
    const step = deriveDraftIntakeStep({
      showIntake,
      pendingIngest,
      initialProfile,
      hasAnalysis: Boolean(latestAnalysis),
    });
    if (!step) return;
    const draftRecord = buildDraftIntakeRecord({
      id: draftId,
      label: savedCaseName || clinicianCaseLabel(null, initialProfile),
      intakeStep: step.intakeStep,
      intakeStepLabel: step.intakeStepLabel,
      initialProfile,
      workspace: buildWorkspaceSnapshot(),
    });
    const fingerprint = JSON.stringify({
      id: draftRecord.id,
      label: draftRecord.label,
      intakeStep: draftRecord.intakeStep,
      initialProfile: draftRecord.initialProfile,
      workspace: draftRecord.workspace,
    });
    if (fingerprint === lastDraftSnapshotRef.current) return;

    const timer = window.setTimeout(() => {
      lastDraftSnapshotRef.current = fingerprint;
      onDraftUpdate({ ...draftRecord, updatedAt: new Date().toISOString() });
    }, 400);
    return () => window.clearTimeout(timer);
  }, [
    draftId,
    onDraftUpdate,
    showIntake,
    pendingIngest,
    initialProfile,
    messages,
    caseId,
    savedCaseName,
    latestAnalysis,
    caseSaved,
  ]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, showIntake, error, running, asking, reviewTick]);

  useEffect(() => {
    if (!showIntake || !pendingIngest || !reviewFlowRef.current) return;
    let cancelled = false;
    async function run() {
      try {
        if (pendingIngest.type === "text") {
          await reviewFlowRef.current.ingestFreeText(pendingIngest.payload);
        } else if (pendingIngest.type === "file") {
          await reviewFlowRef.current.ingestChartFile(pendingIngest.payload);
        }
      } finally {
        if (!cancelled) setPendingIngest(null);
      }
    }
    run();
    return () => {
      cancelled = true;
    };
  }, [showIntake, pendingIngest]);

  function markCaseDirty() {
    setCaseSaved(false);
    setSaveNotice(null);
    setSaveNaming(false);
  }

  function openSaveNaming() {
    if (!latestAnalysis) return;
    const profile = latestAnalysis.intakeProfile || null;
    setSaveNameDraft(savedCaseName || clinicianCaseLabel(latestAnalysis, profile));
    setSaveNaming(true);
  }

  function cancelSaveNaming() {
    setSaveNaming(false);
    setSaveNameDraft(savedCaseName || "");
  }

  function handleArchiveSavedCase(entry, event) {
    event?.stopPropagation?.();
    event?.preventDefault?.();
    setArchiveTarget(entry);
  }

  function confirmArchiveSavedCase(reason) {
    if (!archiveTarget) return;
    onArchiveSavedCase?.(archiveTarget);
    if (archiveTarget.id === caseId) {
      onNewReview?.();
    }
    setArchiveTarget(null);
  }

  async function confirmSaveCase() {
    if (!latestAnalysis || !onSaveCase) return;
    const name = saveNameDraft.trim();
    if (!name) return;
    const profile = latestAnalysis.intakeProfile || null;
    const id = caseId || draftId || `case-${Date.now()}`;
    if (!caseId) setCaseId(id);
    try {
      const entry = await onSaveCase({
        id,
        analysis: latestAnalysis,
        intakeProfile: profile,
        name,
      });
      setSavedCaseName(entry?.name || name);
      setCaseSaved(true);
      setSaveNaming(false);
      setSaveNotice(`Saved “${entry?.name || name}”.`);
    } catch (err) {
      setSaveNotice(err?.message || "Could not save this review.");
    }
  }

  function buildWorkspaceSnapshot(overrides = {}) {
    return buildProviderWorkspaceSnapshot({
      messages,
      caseId,
      initialProfile,
      showIntake,
      savedCaseName,
      caseSaved,
      ...overrides,
    });
  }

  function completeAnalysis(analysis, profile, lead = ANALYSIS_LEAD) {
    markCaseDirty();
    const nextCaseId = caseId || draftId || `case-${Date.now()}`;
    if (!caseId) setCaseId(nextCaseId);

    const nextMessages = appendAnalysisLead(messages, lead);
    setMessages(nextMessages);
    setLatestAnalysis(analysis);
    if (profile) setInitialProfile(profile);
    // Hide intake immediately so the clinician is not bounced back to the form
    // while Mission Control registration finishes.
    setShowIntake(false);

    if (draftId) blockReviewDrafting(draftId);
    onAnalysisComplete?.(analysis, profile, buildWorkspaceSnapshot({
      messages: nextMessages,
      caseId: nextCaseId,
      initialProfile: profile || initialProfile,
      showIntake: false,
    }), draftId);
  }

  function appendAnalysisLead(prevMessages, lead) {
    const analysisMessage = {
      id: `${Date.now()}-analysis`,
      role: "system",
      text: lead,
      analysisLead: true,
    };
    const withoutLeads = (prevMessages || []).filter((message) => !message.analysisLead);
    return insertMessageAfterIntake(withoutLeads, analysisMessage, {
      anchor: (item) => item.kind === "review_form",
    });
  }

  function pushAnalysis(analysis, lead) {
    completeAnalysis(analysis, analysis?.intakeProfile || initialProfile, lead);
  }

  async function runAnalysisFromProfile(profile) {
    const extracted = profileToExtracted(profile);
    if (!extracted.medications?.length || running) return;
    setError(null);
    setRunning(true);
    setReviewTick(0);
    const started = Date.now();
    const tickTimer = window.setInterval(() => {
      const elapsed = Date.now() - started;
      const nextTick = Math.min(REVIEW_STEPS.length - 1, Math.floor(elapsed / 600) + 1);
      setReviewTick(nextTick);
    }, 600);
    try {
      const analysis = await analyzeManual(intakePayloadFromProfile(profile));
      const enriched = {
        ...enrichAnalysisWithIntake(analysis, profile),
        intakeProfile: profile,
      };
      setReviewTick(REVIEW_STEPS.length);
      pushAnalysis(enriched, ANALYSIS_LEAD);
      setInitialProfile(profile);
    } catch (err) {
      setError(err.message);
      setShowIntake(true);
    } finally {
      window.clearInterval(tickTimer);
      setRunning(false);
    }
  }

  async function rerunFromProfile(profile) {
    if (running) return;
    setError(null);
    setRunning(true);
    setReviewTick(0);
    const started = Date.now();
    const tickTimer = window.setInterval(() => {
      const elapsed = Date.now() - started;
      const nextTick = Math.min(REVIEW_STEPS.length - 1, Math.floor(elapsed / 600) + 1);
      setReviewTick(nextTick);
    }, 600);
    try {
      const analysis = await analyzeManual(intakePayloadFromProfile(profile));
      const enriched = {
        ...enrichAnalysisWithIntake(analysis, profile),
        intakeProfile: profile,
      };
      setReviewTick(REVIEW_STEPS.length);
      pushAnalysis(
        enriched,
        "Analysis updated with new lab results. Opening Mission Control."
      );
    } catch (err) {
      setError(err.message);
      setShowIntake(true);
    } finally {
      window.clearInterval(tickTimer);
      setRunning(false);
    }
  }

  async function askAboutReview(question) {
    if (!latestAnalysis?.summary) return;
    setAsking(true);
    const answerId = `${Date.now()}-answer`;
    setMessages((prev) => [
      ...prev,
      { id: answerId, role: "system", text: "", streaming: true },
    ]);
    try {
      const full = await streamAssistant(
        {
          question,
          context: latestAnalysis.summary,
          audience: "clinician",
        },
        {
          onDelta: (_delta, soFar) => {
            setMessages((prev) =>
              prev.map((m) => (m.id === answerId ? { ...m, text: soFar } : m))
            );
          },
        }
      );
      setMessages((prev) =>
        prev.map((m) =>
          m.id === answerId
            ? {
                ...m,
                text: full || "No answer available from this review's findings.",
                streaming: false,
              }
            : m
        )
      );
    } catch (err) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === answerId
            ? { ...m, text: err.message, streaming: false }
            : m
        )
      );
    } finally {
      setAsking(false);
    }
  }

  function openIntake({ pending = null, intro = null } = {}) {
    setShowIntake(true);
    setMessages((prev) => {
      let next = prev;
      if (intro) {
        next = [
          ...next,
          { id: `${Date.now()}-notice`, role: "system", text: intro },
        ];
      }
      return appendReviewFormAnchor(next);
    });
    if (pending) setPendingIngest(pending);
  }

  async function handleComposerSubmit(event) {
    event.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || running || asking) return;
    setError(null);
    setMessages((prev) => [...prev, { id: `${Date.now()}-user`, role: "user", text: trimmed }]);
    setInput("");

    if (!latestAnalysis || looksLikeCaseUpdate(trimmed)) {
      if (!showIntake) {
        openIntake({ pending: { type: "text", payload: trimmed } });
        return;
      }
      await reviewFlowRef.current?.ingestFreeText(trimmed);
      return;
    }

    await askAboutReview(trimmed);
  }

  async function handleQuick(pill) {
    if (pill.kind === "manual") {
      openIntake({
        intro: messages.length === 0
          ? "Use the structured intake below to confirm medications, allergies, labs, and follow-ups before analysis."
          : null,
      });
      return;
    }
    if (pill.kind === "upload") {
      fileRef.current?.click();
      return;
    }
    if (pill.kind !== "demo") return;
    setError(null);
    setRunning(true);
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: `Run demo case: ${pill.label}` },
    ]);
    try {
      const analysis = await analyzeDemo(pill.demoId);
      setShowIntake(false);
      completeAnalysis(analysis, analysis?.intakeProfile || null, ANALYSIS_LEAD);
    } catch (err) {
      setError(err.message);
    } finally {
      setRunning(false);
    }
  }

  async function handleUpload(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setError(null);
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", text: `Uploaded chart: ${file.name}` },
    ]);
    openIntake({ pending: { type: "file", payload: file } });
  }

  const formIntakeActive = showIntake && !latestAnalysis;
  const busy = running || asking;
  const showComposer = !formIntakeActive;

  return (
    <div className={`provider-shell${draftId ? " provider-shell--draft" : ""}`}>
      {!draftId && <aside className="provider-sidebar no-print">
        <div className="provider-identity">
          <p className="provider-identity-label">Provider</p>
          <p className="provider-identity-name">
            {provider?.name || "Verified clinician"}
          </p>
          {provider?.npi && <p className="muted">NPI {provider.npi}</p>}
        </div>

        {onLeaveToPanel && (
          <button type="button" className="secondary-button cmc-nav-back" onClick={onLeaveToPanel}>
            All patients
          </button>
        )}

        {latestAnalysis && onSaveCase && (
          <button
            type="button"
            className="secondary-button provider-save-case"
            onClick={openSaveNaming}
            disabled={saveNaming}
          >
            {caseSaved ? "Saved" : "Save case"}
          </button>
        )}

        {latestAnalysis && onNewReview && (
          <button
            type="button"
            className="primary-button provider-new-review"
            onClick={onNewReview}
          >
            Back to panel
          </button>
        )}

        {latestAnalysis && onSaveCase && saveNaming && (
          <form
            className="provider-save-form"
            onSubmit={(event) => {
              event.preventDefault();
              confirmSaveCase();
            }}
          >
            <label className="muted" htmlFor="provider-save-name">Case name</label>
            <input
              id="provider-save-name"
              value={saveNameDraft}
              onChange={(event) => setSaveNameDraft(event.target.value)}
              placeholder="Name this case"
            />
            <div className="provider-save-form-actions">
              <button type="submit" className="primary-button" disabled={!saveNameDraft.trim()}>
                Save
              </button>
              <button type="button" className="secondary-button" onClick={cancelSaveNaming}>
                Cancel
              </button>
            </div>
          </form>
        )}

        <h3 className="sidebar-heading">Saved cases</h3>
        <div className="sidebar-history">
          {savedCases.length === 0 && <p className="muted">No saved cases yet.</p>}
          {savedCases.map((entry) => (
            <div
              key={entry.id}
              className={`sidebar-history-row${
                entry.id === caseId ? " sidebar-history-row--active" : ""
              }`}
            >
              <button
                type="button"
                className="sidebar-history-item"
                onClick={() => onOpenSavedCase?.(entry)}
                disabled={!entry.report}
              >
                <span>{entry.name}</span>
                <span className="muted">
                  {entry.medCount ?? "—"} meds · {entry.risk || "—"}
                  {entry.savedAt ? ` · ${formatSavedCaseWhen(entry.savedAt)}` : ""}
                </span>
              </button>
              <button
                type="button"
                className="sidebar-history-delete"
                onClick={(event) => handleArchiveSavedCase(entry, event)}
                aria-label={`Archive ${entry.name}`}
              >
                Archive
              </button>
            </div>
          ))}
        </div>
      </aside>}

      <section className="provider-main">
        <header className="provider-print-header print-only" aria-hidden="true">
          <p className="patient-print-brand">OpenRx</p>
          <h1 className="patient-print-title">Clinical review</h1>
          <p className="patient-print-date">{formatPrintDate()}</p>
        </header>

        {messages.length === 0 && !showIntake && (
          <div className="provider-hero">
            <h2>What case are you reviewing?</h2>
            <p className="muted">
              Paste a chart snippet, upload a document, or open structured intake. Confirm medications and context before the clinical engine runs.
            </p>
            <div className="quick-pills quick-pills--hero">
              {QUICK_PROMPTS.map((pill) => (
                <button
                  key={pill.id}
                  type="button"
                  className="quick-pill"
                  disabled={busy}
                  onClick={() => handleQuick(pill)}
                >
                  {pill.label}
                </button>
              ))}
            </div>
          </div>
        )}
        <input
          ref={fileRef}
          type="file"
          accept=".pdf,.txt,.png,.jpg,.jpeg,.webp"
          hidden
          onChange={handleUpload}
        />

        <div className="conversation-thread">
          {messages.length === 0 && !showIntake && (
            <div className="conversation-empty">
              <p>
                Example: 78F with AF and T2DM on warfarin 5 mg daily, aspirin 81 mg,
                ibuprofen PRN, metformin 1000 mg BID. eGFR unknown.
              </p>
            </div>
          )}

          {messages.map((message) => {
            if (message.kind === "review_form") {
              if (!showIntake) return null;
              return (
                <div key="review-intake-anchor" className="provider-intake-anchor intake-form-print-anchor">
                  <h2 className="patient-print-section-title print-only">Intake</h2>
                  <ReviewIntakeFlow
                    key={caseId || "draft"}
                    ref={reviewFlowRef}
                    audience="clinician"
                    disabled={busy}
                    hidden={running}
                    reviewed={Boolean(latestAnalysis)}
                    initialProfile={initialProfile}
                    missingLabs={latestAnalysis ? missingLabsFromReport(latestAnalysis) : []}
                    initialLabs={latestAnalysis?.intakeProfile?.labs}
                    onProfileChange={draftId ? handleIntakeProfileChange : undefined}
                    onSubmit={(profile) => {
                      setInitialProfile(profile);
                      markCaseDirty();
                      void runAnalysisFromProfile(profile);
                    }}
                  />
                </div>
              );
            }
            return (
              <div
                key={message.id}
                className={`thread-message thread-message--${message.role}`}
              >
                {message.text && (
                  <p className={message.analysisLead ? "analysis-lead" : undefined}>
                    {message.text}{message.streaming ? "▍" : ""}
                  </p>
                )}
              </div>
            );
          })}

          {running && <ReviewProgress completedCount={reviewTick} />}
          {error && <div className="error-banner">{error}</div>}
          {saveNotice && <p className="provider-save-notice muted" role="status">{saveNotice}</p>}
          <div ref={bottomRef} />
        </div>

        {!draftId && (messages.length > 0 || showIntake) && (
          <div className="quick-pills no-print">
            {QUICK_PROMPTS.map((pill) => (
              <button
                key={pill.id}
                type="button"
                className="quick-pill"
                disabled={busy}
                onClick={() => handleQuick(pill)}
              >
                {pill.label}
              </button>
            ))}
          </div>
        )}

        {showComposer && (
          <form className="composer no-print" onSubmit={handleComposerSubmit}>
            <textarea
              rows={1}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  handleComposerSubmit(e);
                }
              }}
              placeholder={
                latestAnalysis
                  ? "Ask about findings, or paste an updated case…"
                  : showIntake
                    ? "Paste chart text to prefill the intake form…"
                    : "Describe the patient, meds, labs…"
              }
              disabled={busy}
            />
            <button className="primary-button" type="submit" disabled={busy || !input.trim()}>
              {running || asking ? "…" : "Send"}
            </button>
          </form>
        )}
      </section>

      {archiveTarget && (
        <ArchivePatientDialog
          patientName={archiveTarget.name}
          onCancel={() => setArchiveTarget(null)}
          onConfirm={confirmArchiveSavedCase}
        />
      )}
    </div>
  );
}

export default ProviderHome;
