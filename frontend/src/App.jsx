import { useState } from "react";
import "./App.css";
import Landing from "./screens/Landing";
import StartReview from "./screens/StartReview";
import Intake from "./screens/Intake";
import ClinicianReport from "./screens/ClinicianReport";
import PatientReport from "./screens/PatientReport";
import NoteBuilder from "./screens/NoteBuilder";

const RECENTS_KEY = "openrx.recent_reviews";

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
    // Quota exceeded (full reports are large) — drop stored reports, keep metadata.
    try {
      const slim = [{ ...entry, report: null }, ...loadRecents().map((r) => ({ ...r, report: null }))].slice(0, 5);
      localStorage.setItem(RECENTS_KEY, JSON.stringify(slim));
      return slim;
    } catch {
      return loadRecents();
    }
  }
}

function App() {
  const [role, setRole] = useState(null); // 'clinician' | 'patient'
  const [screen, setScreen] = useState("landing");
  const [report, setReport] = useState(null);
  const [recents, setRecents] = useState(loadRecents);

  function chooseRole(nextRole) {
    setRole(nextRole);
    setScreen("start");
  }

  function goHome() {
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
    setScreen(role === "patient" ? "patient-report" : "report");
  }

  function openRecent(entry) {
    if (!entry.report) return;
    setReport(entry.report);
    setScreen(role === "patient" ? "patient-report" : "report");
  }

  return (
    <div className="shell">
      <header className="topbar">
        <button className="brand" onClick={goHome}>
          OpenRx
        </button>
        <span className="tagline-mini">The complete patient picture — medications, labs, and safety signals in one review.</span>
        {role && (
          <span className={`role-chip role-chip--${role}`}>
            {role === "clinician" ? "Healthcare professional" : "Patient"}
          </span>
        )}
      </header>

      <main className="content">
        {screen === "landing" && <Landing onChooseRole={chooseRole} />}

        {screen === "start" && (
          <StartReview
            role={role}
            recents={recents.filter((r) => r.role === role)}
            onManualEntry={() => setScreen("intake")}
            onAnalyzed={handleAnalyzed}
            onOpenRecent={openRecent}
          />
        )}

        {screen === "intake" && (
          <Intake role={role} onAnalyzed={handleAnalyzed} onBack={() => setScreen("start")} />
        )}

        {screen === "report" && report && (
          <ClinicianReport
            report={report}
            onNewReview={() => setScreen("start")}
            onDraftNote={() => setScreen("note")}
          />
        )}

        {screen === "patient-report" && report && (
          <PatientReport report={report} onNewReview={() => setScreen("start")} />
        )}

        {screen === "note" && report && (
          <NoteBuilder report={report} onBack={() => setScreen("report")} />
        )}
      </main>
    </div>
  );
}

export default App;
