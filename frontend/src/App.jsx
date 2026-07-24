import { useEffect, useState } from "react";
import "./App.css";
import Landing from "./screens/Landing";
import StartReview from "./screens/StartReview";
import Intake from "./screens/Intake";
import ClinicianReport from "./screens/ClinicianReport";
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
  const [noteReturn, setNoteReturn] = useState("provider-home");
  const [authToken, setAuthToken] = useState(null);
  const [authDeepLink, setAuthDeepLink] = useState(() => readAuthDeepLink());
  const [authReturnScreen, setAuthReturnScreen] = useState("patient-home");
  const [patientHomeReturnScreen, setPatientHomeReturnScreen] = useState("patient-auth");
  const [rerunningAnalysis, setRerunningAnalysis] = useState(false);
  const [intakeProfile, setIntakeProfile] = useState(null);
  const [providerInitialCase, setProviderInitialCase] = useState(null);
  const [clinicianCases, setClinicianCases] = useState(loadClinicianCases);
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

  function startNewClinicianReview() {
    setReport(null);
    setIntakeProfile(null);
    setProviderInitialCase(null);
    setProviderHomeKey((key) => key + 1);
    setScreen("provider-home");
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
    setProviderInitialCase(entry);
    setIntakeProfile(entry.intakeProfile || entry.report?.intakeProfile || null);
    setReport(entry.report);
    setProviderHomeKey((key) => key + 1);
    setScreen("provider-home");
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
    setScreen(provider?.verified && authToken ? "provider-home" : "clinician-login");
  }

  function handleProviderSignedIn({ session_token: sessionToken, provider: nextProvider }) {
    setAuthToken(sessionToken);
    setClinicianAuthToken(sessionToken);
    setProvider(nextProvider);
    persistProvider(nextProvider);
    setRole("clinician");
    setScreen("provider-home");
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
      setIntakeProfile(nextProfile);
      setReport(next);
      return;
    }
    if (!patientSession) {
      return;
    }
    setIntakeProfile(nextProfile);
    setReport(next);
  }

  function openRecent(entry) {
    if (!entry.report) return;
    setReport(entry.report);
    setScreen(role === "patient" ? "patient-report" : "report");
  }

  function openFullAnalysis(analysis) {
    setReport(analysis);
    setIntakeProfile(analysis?.intakeProfile || null);
    setScreen("report");
  }

  async function rerunClinicianAnalysis(profile) {
    setRerunningAnalysis(true);
    try {
      const analysis = await analyzeManual(intakePayloadFromProfile(profile));
      handleAnalyzed(analysis, profile);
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
          <span className="role-chip role-chip--clinician">Clinician</span>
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

      <main className={`content ${screen === "provider-home" || screen === "patient-home" ? "content--wide" : ""}`}>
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

        {screen === "provider-home" && role === "clinician" && provider?.verified && authToken && (
          <ProviderHome
            key={providerHomeKey}
            provider={provider}
            initialCase={providerInitialCase}
            savedCases={clinicianCases}
            onOpenSavedCase={openClinicianCase}
            onDeleteSavedCase={handleDeleteClinicianCase}
            onOpenFullAnalysis={openFullAnalysis}
            onNewReview={startNewClinicianReview}
            onSaveCase={handleSaveClinicianCase}
            onAnalyzed={handleAnalyzed}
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
              handleAnalyzed(analysis);
              setScreen(role === "patient" ? "patient-report" : "report");
            }}
            onOpenRecent={openRecent}
          />
        )}

        {screen === "intake" && (
          <Intake
            role={role || "clinician"}
            onAnalyzed={(analysis) => {
              handleAnalyzed(analysis);
              setReport(analysis);
              setScreen(role === "patient" ? "patient-report" : "report");
            }}
            onBack={() => setScreen(role === "clinician" ? "provider-home" : "patient-home")}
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
            onBack={() => setScreen(noteReturn || "provider-home")}
            onNewReview={startNewClinicianReview}
          />
        )}
      </main>
    </div>
  );
}

export default App;
