import { useEffect, useRef, useState } from "react";
import {
  analyzeDemo,
  analyzeManual,
  fetchDemoCases,
  streamAssistant,
} from "../api";
import ClinicianReport from "../screens/ClinicianReport";
import ReviewIntakeFlow from "../components/ReviewIntakeFlow";
import { insertMessageAfterIntake, looksLikeCaseUpdate } from "../lib/conversation";
import { intakePayloadFromProfile, profileToExtracted } from "../lib/clinicianIntake";
import { enrichAnalysisWithIntake } from "../lib/patientReviewPresentation";
import { missingLabsFromReport } from "../lib/missingLabs";
import { clinicianCaseLabel } from "../lib/clinicianCases";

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

const ANALYSIS_LEAD = (
  "Clinical engine complete. Findings below are engine-verified. "
  + "Edit the intake above to re-run, or ask follow-up questions below."
);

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
        analysis,
      },
    ],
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
  savedCases = [],
  onOpenSavedCase,
  onDeleteSavedCase,
  onOpenFullAnalysis,
  onNewReview,
  onSaveCase,
  onAnalyzed,
}) {
  const hydrated = initialCase ? hydrateProviderCase(initialCase) : null;
  const [messages, setMessages] = useState(hydrated?.messages || []);
  const [input, setInput] = useState("");
  const [running, setRunning] = useState(false);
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

  useEffect(() => {
    fetchDemoCases().catch(() => {});
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, showIntake, error, running, asking]);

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

  function handleDeleteSavedCase(entry, event) {
    event?.stopPropagation?.();
    event?.preventDefault?.();
    onDeleteSavedCase?.(entry);
    if (entry.id === caseId) {
      onNewReview?.();
    }
  }

  function confirmSaveCase() {
    if (!latestAnalysis || !onSaveCase) return;
    const name = saveNameDraft.trim();
    if (!name) return;
    const profile = latestAnalysis.intakeProfile || null;
    const id = caseId || `case-${Date.now()}`;
    if (!caseId) setCaseId(id);
    const entry = onSaveCase({
      id,
      analysis: latestAnalysis,
      intakeProfile: profile,
      name,
    });
    setSavedCaseName(entry?.name || name);
    setCaseSaved(true);
    setSaveNaming(false);
    setSaveNotice(`Saved “${entry?.name || name}”.`);
  }

  function pushAnalysis(analysis, lead) {
    markCaseDirty();
    setLatestAnalysis(analysis);
    setCaseId((prev) => prev || `case-${Date.now()}`);
    setMessages((prev) => {
      const analysisMessage = {
        id: `${Date.now()}-analysis`,
        role: "system",
        text: lead,
        analysis,
      };
      const withoutReports = prev.filter((message) => !message.analysis);
      return insertMessageAfterIntake(withoutReports, analysisMessage, {
        anchor: (item) => item.kind === "review_form",
      });
    });
  }

  async function runAnalysisFromProfile(profile) {
    const extracted = profileToExtracted(profile);
    if (!extracted.medications?.length || running) return;
    setError(null);
    setRunning(true);
    try {
      const analysis = await analyzeManual(intakePayloadFromProfile(profile));
      const enriched = {
        ...enrichAnalysisWithIntake(analysis, profile),
        intakeProfile: profile,
      };
      pushAnalysis(
        enriched,
        ANALYSIS_LEAD,
      );
      setInitialProfile(profile);
      onAnalyzed?.(enriched, profile);
    } catch (err) {
      setError(err.message);
    } finally {
      setRunning(false);
    }
  }

  async function rerunFromProfile(profile) {
    if (running) return;
    setError(null);
    setRunning(true);
    try {
      const analysis = await analyzeManual(intakePayloadFromProfile(profile));
      const enriched = {
        ...enrichAnalysisWithIntake(analysis, profile),
        intakeProfile: profile,
      };
      pushAnalysis(
        enriched,
        "Analysis updated with new lab results. Findings below are engine-verified."
      );
      onAnalyzed?.(enriched, profile);
    } catch (err) {
      setError(err.message);
    } finally {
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
      onAnalyzed?.(analysis);
      onOpenFullAnalysis?.(analysis);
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
    <div className="provider-shell">
      <aside className="provider-sidebar no-print">
        <div className="provider-identity">
          <p className="provider-identity-label">Provider</p>
          <p className="provider-identity-name">
            {provider?.name || "Verified clinician"}
          </p>
          {provider?.npi && <p className="muted">NPI {provider.npi}</p>}
        </div>

        {latestAnalysis && onNewReview && (
          <button
            type="button"
            className="primary-button provider-new-review"
            onClick={onNewReview}
          >
            Review another patient
          </button>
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
                onClick={(event) => handleDeleteSavedCase(entry, event)}
                aria-label={`Delete ${entry.name}`}
              >
                Delete
              </button>
            </div>
          ))}
        </div>
      </aside>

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
                    onSubmit={(profile) => {
                      setLatestAnalysis(null);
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
                  <p className={message.analysis ? "analysis-lead" : undefined}>
                    {message.text}{message.streaming ? "▍" : ""}
                  </p>
                )}
                {message.analysis && (
                  <div className="provider-print-report">
                    <h2 className="patient-print-section-title print-only">Findings</h2>
                    <ClinicianReport
                    embedded
                    report={message.analysis}
                    intakeProfile={message.analysis?.intakeProfile}
                    onRerunAnalysis={rerunFromProfile}
                    rerunning={running}
                    onRequestSaveCase={onSaveCase ? openSaveNaming : undefined}
                    saveNaming={saveNaming}
                    saveNameDraft={saveNameDraft}
                    onSaveNameDraftChange={setSaveNameDraft}
                    onConfirmSaveCase={confirmSaveCase}
                    onCancelSaveCase={cancelSaveNaming}
                    savedCaseName={savedCaseName}
                    caseSaved={caseSaved}
                  />
                  </div>
                )}
              </div>
            );
          })}

          {error && <div className="error-banner">{error}</div>}
          {saveNotice && <p className="provider-save-notice muted" role="status">{saveNotice}</p>}
          <div ref={bottomRef} />
        </div>

        {(messages.length > 0 || showIntake) && (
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
    </div>
  );
}

export default ProviderHome;
