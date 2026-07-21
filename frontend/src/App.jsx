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
  clinicianLogout,
  clinicianMe,
  getClinicianAuthToken,
  setClinicianAuthToken,
} from "./api";

const RECENTS_KEY = "openrx.recent_reviews";
const PROVIDER_KEY = "openrx.provider_session";

function loadRecents() {
  try {
    return JSON.parse(localStorage.getItem(RECENTS_KEY)) || [];
  } catch {
    return [];
  }
}

function loadProvider() {
  try {
    return JSON.parse(localStorage.getItem(PROVIDER_KEY)) || null;
  } catch {
    return null;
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
  const [role, setRole] = useState(null); // 'clinician' | 'patient'
  const [screen, setScreen] = useState("landing");
  const [report, setReport] = useState(null);
  const [recents, setRecents] = useState(loadRecents);
  const [provider, setProvider] = useState(loadProvider);
  const [noteReturn, setNoteReturn] = useState("provider-home");
  const [authToken, setAuthToken] = useState(getClinicianAuthToken);
  const [authDeepLink, setAuthDeepLink] = useState(() => readAuthDeepLink());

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
    setRole(nextRole);
    if (nextRole === "clinician") {
      setScreen(provider?.verified && authToken ? "provider-home" : "clinician-login");
      return;
    }
    setScreen("patient-home");
  }

  function handleProviderSignedIn({ session_token: sessionToken, provider: nextProvider }) {
    setAuthToken(sessionToken);
    setClinicianAuthToken(sessionToken);
    setProvider(nextProvider);
    persistProvider(nextProvider);
    setScreen("provider-home");
  }

  async function goHome() {
    if (role === "clinician" && authToken) {
      try {
        await clinicianLogout();
      } catch {
        // ignore network errors on sign-out
      }
    }
    if (role === "clinician") {
      clearProviderSession();
      setProvider(null);
      setAuthToken(null);
    }
    setRole(null);
    setReport(null);
    setScreen("landing");
  }

  function handleAnalyzed(analysis) {
    setReport(analysis);
    const name = analysis?.summary?.patient?.name || "Unknown patient";
    const entry = {
      id: `${Date.now()}`,
      when: new Date().toISOString(),
      role,
      name,
      medCount: analysis?.summary?.medication_count,
      risk: analysis?.summary?.risk?.display,
      report: analysis,
    };
    setRecents(saveRecent(entry));
  }

  function openRecent(entry) {
    if (!entry.report) return;
    setReport(entry.report);
    setScreen(role === "patient" ? "patient-report" : "report");
  }

  function openFullAnalysis(analysis) {
    setReport(analysis);
    setScreen("report");
  }

  return (
    <div className="shell">
      <header className="topbar">
        <button className="brand" onClick={goHome}>
          OpenRx
        </button>
        {role && (
          <span className={`role-chip role-chip--${role}`}>
            {role === "clinician" ? "Clinician" : "Patient"}
          </span>
        )}
      </header>

      <main className={`content ${screen === "provider-home" ? "content--wide" : ""}`}>
        {screen === "landing" && <Landing onChooseRole={chooseRole} />}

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
            provider={provider}
            recents={recents.filter((r) => r.role === "clinician")}
            onOpenRecent={openRecent}
            onOpenFullAnalysis={openFullAnalysis}
            onDraftNote={(analysis) => {
              setReport(analysis);
              setNoteReturn("provider-home");
              setScreen("note");
            }}
            onManualEntry={() => setScreen("intake")}
            onAnalyzed={handleAnalyzed}
            onBack={goHome}
          />
        )}

        {screen === "patient-home" && role === "patient" && (
          <PatientHome
            onBack={goHome}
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
            onNewReview={() => setScreen("provider-home")}
            onDraftNote={() => {
              setNoteReturn("report");
              setScreen("note");
            }}
          />
        )}

        {screen === "patient-report" && report && (
          <PatientReport report={report} onNewReview={() => setScreen("start")} />
        )}

        {screen === "note" && report && role === "clinician" && provider?.verified && authToken && (
          <NoteBuilder
            report={report}
            onBack={() => setScreen(noteReturn || "provider-home")}
          />
        )}
      </main>
    </div>
  );
}

export default App;
