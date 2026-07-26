import { useEffect, useMemo, useState } from "react";
import "./App.css";
import Landing from "./screens/Landing";
import StartReview from "./screens/StartReview";
import Intake from "./screens/Intake";
import ClinicianReport from "./screens/ClinicianReport";
import ClinicalMissionControl from "./screens/ClinicalMissionControl";
import ClinicianHome from "./screens/ClinicianHome";
import ClinicianPatients from "./screens/ClinicianPatients";
import ClinicianInbox from "./screens/ClinicianInbox";
import ClinicianReports from "./screens/ClinicianReports";
import ClinicianAnalytics from "./screens/ClinicianAnalytics";
import ClinicianSettings from "./screens/ClinicianSettings";
import { formatClinicianDisplayName } from "./lib/clinicianDisplay";
import ClinicianTasks from "./screens/ClinicianTasks";
import ClinicianGuidelines from "./screens/ClinicianGuidelines";
import PatientReport from "./screens/PatientReport";
import NoteBuilder from "./screens/NoteBuilder";
import ProviderHome from "./screens/ProviderHome";
import PatientHome from "./screens/PatientHome";
import {
  ClinicianForgotPassword,
  ClinicianLogin,
  ClinicianRegister,
  ClinicianResetPassword,
  ClinicianVerifyEmail,
} from "./screens/ClinicianAuth";
import {
  PatientAuthHub,
  PatientForgotPassword,
  PatientLogin,
  PatientRegister,
} from "./screens/PatientAuth";
import {
  clinicianLogout,
  clinicianMe,
  analyzeManual,
  patientLogout,
  setClinicianAuthToken,
  setPatientAuthToken,
} from "./api";
import { intakePayloadFromProfile } from "./lib/clinicianIntake";
import {
  buildClinicianCase,
  deleteClinicianCase,
  loadClinicianCases,
  upsertClinicianCase,
} from "./lib/clinicianCases";
import {
  normalizeClinicianAnalysis,
  prepareClinicianReviewRegistration,
} from "./lib/clinicianReview";
import {
  removeDraftIntake,
  upsertDraftIntake,
} from "./lib/clinicianDraftIntakes";
import { loadCompletedReviewRows } from "./lib/clinicianPatientPanel";
import { sortAttentionRows } from "./lib/clinicalCommandCenter";
import {
  loadClinicianWorkspace,
  markInboxRead,
  recordFindingDisposition,
  saveClinicianWorkspace,
  updateSettings,
  updateTaskStatus,
} from "./lib/clinicianWorkspace";
import { buildSparcDemoCase, ensureSparcDemoCase, SPARC_DEMO_CASE_ID } from "./lib/sparcDemoCase";
import {
  buildPatientCase,
  deletePatientCase,
  isPatientCaseOpenable,
  loadPatientCases,
  upsertPatientCase,
} from "./lib/patientCases";
import {
  clearPatientSession,
  savePatientSession,
} from "./lib/patientSession";

const RECENTS_KEY = "openrx.recent_reviews";
const PROVIDER_KEY = "openrx.provider_session";

function loadRecents() {
  try {
    return JSON.parse(localStorage.getItem(RECENTS_KEY)) || [];
  } catch {
    return [];
  }
}

function saveRecent(entry) {
  try {
    const recents = [entry, ...loadRecents().filter((r) => r.id !== entry.id)].slice(0, 5);
    localStorage.setItem(RECENTS_KEY, JSON.stringify(recents));
    return recents;
  } catch {
    try {
      const slim = [{ ...entry, report: null }, ...loadRecents().map((r) => ({ ...r, report: null }))].slice(0, 5);
      localStorage.setItem(RECENTS_KEY, JSON.stringify(slim));
    } catch {
      return loadRecents();
    }
  }
}

function readAuthDeepLink() {
  const params = new URLSearchParams(window.location.search);
  const token = params.get("token");
  const auth = params.get("auth");
  if (!token || !auth) return null;
  return { token, auth };
}

function clearAuthDeepLink() {
  const url = new URL(window.location.href);
  url.searchParams.delete("token");
  url.searchParams.delete("auth");
  window.history.replaceState({}, "", url.pathname + url.search + url.hash);
}

function persistProvider(session) {
  try {
    localStorage.setItem(PROVIDER_KEY, JSON.stringify(session));
  } catch {
    // ignore quota
  }
}

function clearProviderSession() {
  setClinicianAuthToken(null);
  try {
    localStorage.removeItem(PROVIDER_KEY);
  } catch {
    // ignore
  }
}

function App() {
  const [role, setRole] = useState(null);
  const [screen, setScreen] = useState("landing");
  const [patientHomeKey, setPatientHomeKey] = useState(0);
  const [providerHomeKey, setProviderHomeKey] = useState(0);
  const [report, setReport] = useState(null);
  const [recents, setRecents] = useState(loadRecents);
  const [provider, setProvider] = useState(null);
  const [patientSession, setPatientSession] = useState(null);
  const [noteReturn, setNoteReturn] = useState("clinical-mission-control");
  const [authToken, setAuthToken] = useState(null);
  const [authDeepLink, setAuthDeepLink] = useState(() => readAuthDeepLink());
  const [authReturnScreen, setAuthReturnScreen] = useState("patient-home");
  const [patientHomeReturnScreen, setPatientHomeReturnScreen] = useState("patient-auth");
  const [rerunningAnalysis, setRerunningAnalysis] = useState(false);
  const [intakeProfile, setIntakeProfile] = useState(null);
  const [providerInitialCase, setProviderInitialCase] = useState(null);
  const [providerWorkspace, setProviderWorkspace] = useState(null);
  const [clinicianDraftIntakes, setClinicianDraftIntakes] = useState([]);
  const [activeDraftId, setActiveDraftId] = useState(null);
  const [clinicianCases, setClinicianCases] = useState(loadClinicianCases);
  const [clinicianWorkspace, setClinicianWorkspace] = useState(() => loadClinicianWorkspace(null));
  const [patientInitialCase, setPatientInitialCase] = useState(null);
  const [patientCases, setPatientCases] = useState(loadPatientCases);

  function clearGuestPatientWorkflow({ remountPatientHome = false } = {}) {
    setReport(null);
    setIntakeProfile(null);
    setPatientInitialCase(null);
    if (remountPatientHome) {
      setPatientHomeKey((key) => key + 1);
    }
  }

  function clearAllAuthState() {
    setPatientAuthToken(null);
    clearPatientSession();
    setPatientSession(null);
    clearProviderSession();
    setProvider(null);
    setAuthToken(null);
  }

  useEffect(() => {
    if (!authDeepLink) return;
    setRole("clinician");
    if (authDeepLink.auth === "verify") {
      setScreen("clinician-verify-email");
    } else if (authDeepLink.auth === "reset") {
      setScreen("clinician-reset-password");
    }
    clearAuthDeepLink();
  }, [authDeepLink]);

  useEffect(() => {
    if (screen !== "landing") return;
    clearAllAuthState();
  }, [screen]);

  useEffect(() => {
    if (role !== "clinician" || !authToken || !provider?.verified) return;
    let cancelled = false;
    clinicianMe()
      .then((result) => {
        if (cancelled) return;
        setProvider(result.provider);
        persistProvider(result.provider);
      })
      .catch(() => {
        if (cancelled) return;
        setProvider(null);
        setAuthToken(null);
        clearProviderSession();
        if (role === "clinician") setScreen("clinician-login");
      });
    return () => {
      cancelled = true;
    };
  }, [authToken, provider?.verified, role]);

  useEffect(() => {
    if (!provider?.verified || !provider?.email) return;
    const workspace = loadClinicianWorkspace(provider.email);
    setClinicianWorkspace(workspace);
    setClinicianCases((current) => {
      const seeded = ensureSparcDemoCase(current, workspace.settings);
      if (seeded.length === current.length) return current;
      try {
        localStorage.setItem("openrx.clinician_cases", JSON.stringify(seeded));
      } catch {
        return current;
      }
      return seeded;
    });
  }, [provider?.email, provider?.verified]);

  const clinicianAttentionRows = useMemo(
    () => sortAttentionRows(loadCompletedReviewRows(clinicianCases)),
    [clinicianCases]
  );

  function persistClinicianWorkspace(nextWorkspace) {
    const saved = saveClinicianWorkspace(provider?.email, nextWorkspace);
    setClinicianWorkspace(saved);
    return saved;
  }

  function handleClinicianSettingsChange(patch) {
    const next = updateSettings(clinicianWorkspace, patch);
    persistClinicianWorkspace(next);
    if (patch.showDemoPatient === true) {
      setClinicianCases((current) => {
        const seeded = ensureSparcDemoCase(current, next.settings);
        if (seeded.length === current.length) return current;
        try {
          localStorage.setItem("openrx.clinician_cases", JSON.stringify(seeded));
        } catch {
          return current;
        }
        return seeded;
      });
    }
    if (patch.showDemoPatient === false) {
      setClinicianCases((current) => current.filter((item) => item.id !== SPARC_DEMO_CASE_ID));
    }
  }

  function reloadSparcDemoCase() {
    const withoutDemo = clinicianCases.filter((item) => item.id !== SPARC_DEMO_CASE_ID);
    const next = [buildSparcDemoCase(), ...withoutDemo];
    try {
      localStorage.setItem("openrx.clinician_cases", JSON.stringify(next));
    } catch {
      return;
    }
    setClinicianCases(next);
  }

  function openClinicianCaseById(caseId) {
    const entry = clinicianCases.find((item) => item.id === caseId);
    if (entry) openClinicianCase(entry);
  }

  function handleFindingDisposition(finding, status) {
    const caseId = report?.caseId || providerInitialCase?.id;
    if (!caseId || !finding?.id) return;
    const patientName = report?.summary?.patient?.name || "Patient";
    persistClinicianWorkspace(recordFindingDisposition({
      workspace: clinicianWorkspace,
      caseId,
      patientName,
      finding,
      status,
    }));
  }

  function handleCompleteTask(taskId) {
    persistClinicianWorkspace(updateTaskStatus(clinicianWorkspace, taskId, "completed"));
  }

  function handleInboxMarkRead(inboxId) {
    persistClinicianWorkspace(markInboxRead(clinicianWorkspace, inboxId));
  }

  function chooseRole(nextRole) {
    clearAllAuthState();
    setRole(nextRole);
    if (nextRole === "clinician") {
      setScreen("clinician-login");
      return;
    }
    setAuthReturnScreen("landing");
    setScreen("patient-auth");
  }

  function continuePatientAsGuest() {
    setRole("patient");
    setPatientHomeReturnScreen("patient-auth");
    clearGuestPatientWorkflow({ remountPatientHome: true });
    setScreen("patient-home");
  }

  function backFromPatientHome() {
    const target = patientHomeReturnScreen || "patient-auth";
    if (!patientSession) {
      clearGuestPatientWorkflow({ remountPatientHome: true });
    }
    if (target === "landing") {
      resetToLanding();
      return;
    }
    setScreen(target);
  }

  function backFromPatientAuth() {
    if (authReturnScreen === "landing") {
      resetToLanding();
      return;
    }
    if (!patientSession && authReturnScreen === "patient-home") {
      clearGuestPatientWorkflow({ remountPatientHome: true });
    }
    setScreen(authReturnScreen || "patient-home");
  }

  function handleClinicianNav(item) {
    if (!item?.screen) return;
    setScreen(item.screen);
  }

  function startNewClinicianIntake() {
    const draftId = `draft-${Date.now()}`;
    setActiveDraftId(draftId);
    setReport(null);
    setIntakeProfile(null);
    setProviderInitialCase(null);
    setProviderWorkspace(null);
    setProviderHomeKey((key) => key + 1);
    setScreen("provider-home");
  }

  function startNewClinicianReview() {
    setReport(null);
    setIntakeProfile(null);
    setProviderInitialCase(null);
    setProviderWorkspace(null);
    setActiveDraftId(null);
    setProviderHomeKey((key) => key + 1);
    setScreen("clinician-home");
  }

  function resumeClinicianDraft(draft) {
    if (!draft?.id) return;
    setActiveDraftId(draft.id);
    setProviderWorkspace(draft.workspace || null);
    setProviderInitialCase(null);
    setIntakeProfile(draft.initialProfile || null);
    setReport(null);
    setProviderHomeKey((key) => key + 1);
    setScreen("provider-home");
  }

  function handleDraftUpdate(draft) {
    if (!draft?.id) return;
    setClinicianDraftIntakes((current) => upsertDraftIntake(current, draft));
  }

  function leaveProviderHomeToPanel() {
    setScreen("clinician-home");
  }

  function startNewPatientReview() {
    setReport(null);
    setPatientInitialCase(null);
    if (!patientSession) {
      setIntakeProfile(null);
    }
    setPatientHomeKey((key) => key + 1);
    setScreen("patient-home");
  }

  function handleSaveClinicianCase({ id, analysis, intakeProfile: profile, name }) {
    const entry = buildClinicianCase({ id, analysis, intakeProfile: profile, name });
    setClinicianCases(upsertClinicianCase(entry));
    setIntakeProfile(entry.intakeProfile);
    setReport(entry.report);
    return entry;
  }

  function openClinicianCase(entry) {
    if (!entry?.report) return;
    openCompletedReviewFromPanel({ caseEntry: entry, id: entry.id });
  }

  function openCompletedReviewFromPanel(row) {
    const entry = row?.caseEntry || row;
    if (!entry?.report) return;
    const registration = prepareClinicianReviewRegistration(entry.report, {
      caseId: entry.id,
      caseName: entry.name,
      intakeProfile: entry.intakeProfile || entry.report?.intakeProfile || null,
    });
    setProviderInitialCase(registration.caseEntry);
    setIntakeProfile(registration.normalized.intakeProfile || null);
    setReport(registration.normalized);
    setScreen("clinical-mission-control");
  }

  function handleDeleteClinicianCase(entry) {
    if (!entry?.id) return;
    setClinicianCases(deleteClinicianCase(entry.id));
    if (providerInitialCase?.id === entry.id) {
      setProviderInitialCase(null);
    }
  }

  function handleSavePatientReview({
    id,
    analysis,
    intakeProfile: profile,
    name,
    helpIntent,
    findingsVariant,
    sessionType = "analysis",
    messages = null,
    qaMeta = null,
  }) {
    if (!patientSession) return null;
    const entry = buildPatientCase({
      id,
      analysis,
      intakeProfile: profile,
      name,
      helpIntent,
      findingsVariant,
      sessionType,
      messages,
      qaMeta,
    });
    setPatientCases(upsertPatientCase(entry));
    if (entry.report) setReport(entry.report);
    return entry;
  }

  function openPatientCase(entry) {
    if (!isPatientCaseOpenable(entry)) return;
    setPatientInitialCase(entry);
    setReport(entry.report || null);
    setPatientHomeKey((key) => key + 1);
    setScreen("patient-home");
  }

  function handleDeletePatientCase(entry) {
    if (!entry?.id) return;
    setPatientCases(deletePatientCase(entry.id));
    if (patientInitialCase?.id === entry.id) {
      setPatientInitialCase(null);
    }
  }

  function resetToLanding() {
    clearAllAuthState();
    setRole(null);
    setReport(null);
    setScreen("landing");
    setPatientHomeKey((key) => key + 1);
  }

  function goHome() {
    resetToLanding();
  }

  function openPatientAuth(returnScreen = "patient-home") {
    setAuthReturnScreen(returnScreen);
    setScreen("patient-auth");
  }

  function handlePatientSignedIn(session) {
    setPatientAuthToken(session?.sessionToken || null);
    setPatientSession(session);
    savePatientSession(session);
    setRole("patient");
    setPatientHomeReturnScreen(screen);
    setScreen("patient-home");
  }

  async function handlePatientSignOut() {
    const token = patientSession?.sessionToken;
    resetToLanding();
    if (token) {
      try {
        await patientLogout();
      } catch {
        // ignore network errors on sign-out
      }
    }
  }

  function openClinicianSignIn() {
    setRole("clinician");
    setScreen(provider?.verified && authToken ? "clinician-home" : "clinician-login");
  }

  function handleProviderSignedIn({ session_token: sessionToken, provider: nextProvider }) {
    setAuthToken(sessionToken);
    setClinicianAuthToken(sessionToken);
    setProvider(nextProvider);
    persistProvider(nextProvider);
    setRole("clinician");
    setScreen("clinician-home");
  }

  async function handleClinicianSignOut() {
    const token = authToken;
    resetToLanding();
    if (token) {
      try {
        await clinicianLogout();
      } catch {
        // ignore network errors on sign-out
      }
    }
  }

  function handleAnalyzed(analysis, profile = null) {
    const nextProfile = profile ?? analysis?.intakeProfile ?? null;
    const next = nextProfile ? { ...analysis, intakeProfile: nextProfile } : analysis;
    if (role === "clinician") {
      const normalized = normalizeClinicianAnalysis(next, { intakeProfile: nextProfile });
      setIntakeProfile(normalized.intakeProfile || null);
      setReport(normalized);
      return normalized;
    }
    if (!patientSession) {
      return null;
    }
    setIntakeProfile(nextProfile);
    setReport(next);
    return next;
  }

  function completeClinicianReview(analysis, options = {}) {
    const registration = prepareClinicianReviewRegistration(analysis, options);
    setIntakeProfile(registration.normalized.intakeProfile || null);
    setReport(registration.normalized);
    setProviderInitialCase(registration.caseEntry);
    setClinicianCases(upsertClinicianCase(registration.caseEntry));
    if (options.workspace) {
      setProviderWorkspace(options.workspace);
    }
    const draftToRemove = options.draftId || activeDraftId;
    if (draftToRemove) {
      setClinicianDraftIntakes((current) => removeDraftIntake(current, draftToRemove));
      setActiveDraftId(null);
    }
    setScreen(registration.screen);
    return registration.normalized;
  }

  function handleProviderAnalysisComplete(analysis, profile, workspace, draftId) {
    completeClinicianReview(analysis, {
      intakeProfile: profile,
      caseId: workspace?.caseId,
      workspace,
      draftId,
    });
  }

  function openRecent(entry) {
    if (!entry.report) return;
    if (role === "patient") {
      setReport(entry.report);
      setScreen("patient-report");
      return;
    }
    completeClinicianReview(entry.report, {
      intakeProfile: entry.report?.intakeProfile || null,
    });
  }

  function openFullAnalysis(analysis, options = {}) {
    completeClinicianReview(analysis, options);
  }

  function openClinicianReportDashboard() {
    setScreen("report");
  }

  async function rerunClinicianAnalysis(profile) {
    setRerunningAnalysis(true);
    try {
      const analysis = await analyzeManual(intakePayloadFromProfile(profile));
      completeClinicianReview(analysis, { intakeProfile: profile });
    } finally {
      setRerunningAnalysis(false);
    }
  }

  const isPatientFlow = role === "patient" && (
    screen === "patient-home"
    || screen === "patient-auth"
    || screen === "patient-login"
    || screen === "patient-register"
    || screen === "patient-forgot-password"
    || screen === "patient-report"
    || screen === "start"
    || screen === "intake"
  );

  const isClinicianShell = role === "clinician" && (
    screen === "clinician-home"
    || screen === "clinician-patients"
    || screen === "provider-home"
    || screen === "clinical-mission-control"
    || screen === "clinician-tasks"
    || screen === "clinician-inbox"
    || screen === "clinician-reports"
    || screen === "clinician-analytics"
    || screen === "clinician-settings"
    || screen === "clinician-guidelines"
    || screen === "report"
    || screen === "note"
  );

  const clinicianDisplayName = formatClinicianDisplayName(provider);
  const activeCaseId = report?.caseId || providerInitialCase?.id || null;
  const activeCaseDispositions = activeCaseId
    ? (clinicianWorkspace.dispositions?.[activeCaseId] || {})
    : {};

  return (
    <div className="shell">
      <header className="topbar">
        <button className="brand" type="button" onClick={goHome}>
          OpenRx
        </button>
        {isPatientFlow && (
          <span className="role-chip role-chip--patient">Patient</span>
        )}
        {role === "clinician" && provider?.verified && (
          <>
            <span className="role-chip role-chip--clinician">Clinician</span>
            {clinicianDisplayName && (
              <span className="topbar-clinician-name">
                {clinicianDisplayName}
              </span>
            )}
          </>
        )}
        <div className="topbar-actions">
          {role === "clinician" && provider?.verified && authToken ? (
            <button className="topbar-signin" type="button" onClick={handleClinicianSignOut}>
              Sign out
            </button>
          ) : patientSession ? (
            <>
              <span className="topbar-user">{patientSession.email}</span>
              <button className="topbar-signin" type="button" onClick={handlePatientSignOut}>
                Sign out
              </button>
            </>
          ) : isPatientFlow ? (
            <button className="topbar-signin" type="button" onClick={() => openPatientAuth(screen)}>
              Sign in
            </button>
          ) : null}
        </div>
      </header>

      <main className={`content ${isClinicianShell || screen === "patient-home" ? "content--wide" : ""}`}>
        {screen === "landing" && <Landing onChooseRole={chooseRole} />}

        {screen === "patient-auth" && (
          <PatientAuthHub
            onEmailSignIn={() => setScreen("patient-login")}
            onClinicianSignIn={openClinicianSignIn}
            onSignedIn={handlePatientSignedIn}
            onContinueAsGuest={continuePatientAsGuest}
            onBack={backFromPatientAuth}
          />
        )}

        {screen === "patient-login" && (
          <PatientLogin
            onSignedIn={handlePatientSignedIn}
            onRegister={() => setScreen("patient-register")}
            onForgotPassword={() => setScreen("patient-forgot-password")}
            onBack={() => setScreen("patient-auth")}
          />
        )}

        {screen === "patient-register" && (
          <PatientRegister
            onSignedIn={handlePatientSignedIn}
            onLogin={() => setScreen("patient-login")}
            onBack={() => setScreen("patient-auth")}
          />
        )}

        {screen === "patient-forgot-password" && (
          <PatientForgotPassword
            onLogin={() => setScreen("patient-login")}
            onBack={() => setScreen("patient-login")}
          />
        )}

        {screen === "clinician-login" && (
          <ClinicianLogin
            onSignedIn={handleProviderSignedIn}
            onRegister={() => setScreen("clinician-register")}
            onForgotPassword={() => setScreen("clinician-forgot-password")}
            onBack={goHome}
          />
        )}

        {screen === "clinician-register" && (
          <ClinicianRegister
            onLogin={() => setScreen("clinician-login")}
            onBack={() => setScreen("clinician-login")}
          />
        )}

        {screen === "clinician-verify-email" && (
          <ClinicianVerifyEmail
            token={authDeepLink?.token}
            onLogin={() => setScreen("clinician-login")}
          />
        )}

        {screen === "clinician-forgot-password" && (
          <ClinicianForgotPassword
            onLogin={() => setScreen("clinician-login")}
            onBack={() => setScreen("clinician-login")}
          />
        )}

        {screen === "clinician-reset-password" && (
          <ClinicianResetPassword
            token={authDeepLink?.token}
            onLogin={() => setScreen("clinician-login")}
          />
        )}

        {screen === "clinician-home" && role === "clinician" && provider?.verified && authToken && (
          <ClinicianHome
            completedReviews={clinicianAttentionRows}
            draftIntakes={clinicianDraftIntakes}
            clinicianName={clinicianDisplayName}
            onNavigate={handleClinicianNav}
            onOpenCompletedReview={openCompletedReviewFromPanel}
            onStartNewReview={startNewClinicianIntake}
          />
        )}

        {screen === "clinician-patients" && role === "clinician" && provider?.verified && authToken && (
          <ClinicianPatients
            completedReviews={clinicianAttentionRows}
            draftIntakes={clinicianDraftIntakes}
            onNavigate={handleClinicianNav}
            onOpenCompletedReview={openCompletedReviewFromPanel}
            onResumeDraft={resumeClinicianDraft}
            onStartNewReview={startNewClinicianIntake}
          />
        )}

        {screen === "clinician-tasks" && role === "clinician" && provider?.verified && authToken && (
          <ClinicianTasks
            workspace={clinicianWorkspace}
            onNavigate={handleClinicianNav}
            onOpenCase={openClinicianCaseById}
            onCompleteTask={handleCompleteTask}
          />
        )}

        {screen === "clinician-inbox" && role === "clinician" && provider?.verified && authToken && (
          <ClinicianInbox
            workspace={clinicianWorkspace}
            onNavigate={handleClinicianNav}
            onOpenCase={openClinicianCaseById}
            onMarkRead={handleInboxMarkRead}
          />
        )}

        {screen === "clinician-reports" && role === "clinician" && provider?.verified && authToken && (
          <ClinicianReports
            completedReviews={clinicianAttentionRows}
            onNavigate={handleClinicianNav}
            onOpenCompletedReview={openCompletedReviewFromPanel}
          />
        )}

        {screen === "clinician-analytics" && role === "clinician" && provider?.verified && authToken && (
          <ClinicianAnalytics
            attentionRows={clinicianAttentionRows}
            workspace={clinicianWorkspace}
            onNavigate={handleClinicianNav}
          />
        )}

        {screen === "clinician-settings" && role === "clinician" && provider?.verified && authToken && (
          <ClinicianSettings
            settings={clinicianWorkspace.settings}
            onNavigate={handleClinicianNav}
            onChangeSettings={handleClinicianSettingsChange}
            onResetDemoPatient={reloadSparcDemoCase}
          />
        )}

        {screen === "clinician-guidelines" && role === "clinician" && provider?.verified && authToken && (
          <ClinicianGuidelines onNavigate={handleClinicianNav} />
        )}

        {screen === "provider-home" && role === "clinician" && provider?.verified && authToken && (
          <ProviderHome
            key={providerHomeKey}
            provider={provider}
            initialCase={providerWorkspace?.messages?.length ? null : providerInitialCase}
            workspace={providerWorkspace}
            activeAnalysis={report}
            draftId={activeDraftId}
            savedCases={clinicianCases}
            onOpenSavedCase={openClinicianCase}
            onDeleteSavedCase={handleDeleteClinicianCase}
            onAnalysisComplete={handleProviderAnalysisComplete}
            onDraftUpdate={handleDraftUpdate}
            onLeaveToPanel={leaveProviderHomeToPanel}
            onNewReview={startNewClinicianReview}
            onSaveCase={handleSaveClinicianCase}
          />
        )}

        {screen === "patient-home" && role === "patient" && (
          <PatientHome
            key={patientHomeKey}
            patientSession={patientSession}
            initialCase={patientInitialCase}
            savedReviews={patientSession ? patientCases : []}
            onOpenSavedReview={patientSession ? openPatientCase : undefined}
            onDeleteSavedReview={patientSession ? handleDeletePatientCase : undefined}
            onSaveReview={patientSession ? handleSavePatientReview : undefined}
            onNewReview={startNewPatientReview}
            showBack
            onBack={backFromPatientHome}
            onAnalyzed={handleAnalyzed}
          />
        )}

        {screen === "start" && (
          <StartReview
            role={role}
            recents={recents.filter((r) => r.role === role)}
            onManualEntry={() => setScreen("intake")}
            onAnalyzed={(analysis) => {
              if (role === "patient") {
                handleAnalyzed(analysis);
                setScreen("patient-report");
                return;
              }
              completeClinicianReview(analysis);
            }}
            onOpenRecent={openRecent}
          />
        )}

        {screen === "intake" && (
          <Intake
            role={role || "clinician"}
            onAnalyzed={(analysis) => {
              if (role === "patient") {
                handleAnalyzed(analysis);
                setScreen("patient-report");
                return;
              }
              completeClinicianReview(analysis);
            }}
            onBack={() => setScreen(role === "clinician" ? "clinician-home" : "patient-home")}
          />
        )}

        {screen === "clinical-mission-control" && report && role === "clinician" && (
          <ClinicalMissionControl
            report={report}
            intakeProfile={intakeProfile || report.intakeProfile}
            clinicianName={clinicianDisplayName}
            caseId={activeCaseId}
            savedDispositions={activeCaseDispositions}
            onDispositionChange={handleFindingDisposition}
            onNavigate={handleClinicianNav}
            onOpenFullReport={openClinicianReportDashboard}
            onDraftNote={() => {
              setNoteReturn("clinical-mission-control");
              setScreen("note");
            }}
            onNewReview={startNewClinicianReview}
          />
        )}

        {screen === "report" && report && (
          <ClinicianReport
            report={report}
            intakeProfile={intakeProfile || report.intakeProfile}
            onNewReview={startNewClinicianReview}
            onRerunAnalysis={rerunClinicianAnalysis}
            rerunning={rerunningAnalysis}
            onDraftNote={() => {
              setNoteReturn("report");
              setScreen("note");
            }}
          />
        )}

        {screen === "patient-report" && report && (
          <PatientReport report={report} onNewReview={goHome} />
        )}

        {screen === "note" && report && role === "clinician" && provider?.verified && authToken && (
          <NoteBuilder
            report={report}
            onBack={() => setScreen(noteReturn || "clinical-mission-control")}
            onNewReview={startNewClinicianReview}
          />
        )}
      </main>
    </div>
  );
}

export default App;
