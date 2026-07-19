import { useEffect, useRef, useState } from "react";
import { analyzeDemo, analyzeFile, fetchDemoCases } from "../api";

const COPY = {
  clinician: {
    title: "Start a medication review",
    sub: "Bring in a patient record however you have it.",
    upload: {
      heading: "Upload a document",
      body: "Medication list, discharge summary, or EHR export — PDF, image, or text.",
    },
    manual: {
      heading: "Enter manually",
      body: "Type the regimen, diagnoses, allergies, and labs directly.",
    },
    demo: {
      heading: "Demo patient",
      body: "Explore the workflow with a pre-built case.",
    },
    recents: "Recent reviews",
  },
  patient: {
    title: "Check my medications",
    sub: "Use whatever you have — a photo of your med list works.",
    upload: {
      heading: "Upload my medication list",
      body: "A photo, PDF, or file from your pharmacy or doctor.",
    },
    manual: {
      heading: "Type them in myself",
      body: "Enter your medicines and a few details about you.",
    },
    demo: {
      heading: "Try an example",
      body: "See what a finished check looks like first.",
    },
    recents: "My past checks",
  },
};

function StartReview({ role, recents, onManualEntry, onAnalyzed, onOpenRecent }) {
  const copy = COPY[role] || COPY.clinician;
  const [demoCases, setDemoCases] = useState([]);
  const [loading, setLoading] = useState(null); // 'upload' | demo case id
  const [error, setError] = useState(null);
  const fileInput = useRef(null);

  useEffect(() => {
    fetchDemoCases()
      .then((data) => setDemoCases(data.cases || []))
      .catch(() => setDemoCases([]));
  }, []);

  async function handleFile(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    setError(null);
    setLoading("upload");
    try {
      onAnalyzed(await analyzeFile(file));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(null);
      event.target.value = "";
    }
  }

  async function handleDemo(caseId) {
    setError(null);
    setLoading(caseId);
    try {
      onAnalyzed(await analyzeDemo(caseId));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(null);
    }
  }

  return (
    <div className="start-review">
      <h2>{copy.title}</h2>
      <p className="muted">{copy.sub}</p>

      {error && <div className="error-banner">{error}</div>}
      {loading && (
        <div className="working-banner">
          Analyzing… running safety, dosing, and cost engines. This takes a few
          seconds.
        </div>
      )}

      <div className="start-grid">
        <button
          className="start-card"
          disabled={Boolean(loading)}
          onClick={() => fileInput.current?.click()}
        >
          <span className="start-emoji" aria-hidden>📄</span>
          <h3>{copy.upload.heading}</h3>
          <p>{copy.upload.body}</p>
          {loading === "upload" && <p className="working">Analyzing…</p>}
        </button>
        <input
          ref={fileInput}
          type="file"
          accept=".pdf,.png,.jpg,.jpeg,.txt"
          hidden
          onChange={handleFile}
        />

        <button className="start-card" disabled={Boolean(loading)} onClick={onManualEntry}>
          <span className="start-emoji" aria-hidden>⌨️</span>
          <h3>{copy.manual.heading}</h3>
          <p>{copy.manual.body}</p>
        </button>

        <div className="start-card start-card--demo">
          <span className="start-emoji" aria-hidden>🧪</span>
          <h3>{copy.demo.heading}</h3>
          <p>{copy.demo.body}</p>
          <div className="demo-list">
            {demoCases.map((demo) => (
              <button
                key={demo.id}
                className="demo-button"
                disabled={Boolean(loading)}
                onClick={() => handleDemo(demo.id)}
              >
                {loading === demo.id ? "Analyzing…" : demo.label}
                <span className="demo-desc">{demo.description}</span>
              </button>
            ))}
            {demoCases.length === 0 && <p className="muted">No demo cases available.</p>}
          </div>
        </div>
      </div>

      {recents.length > 0 && (
        <div className="recents">
          <h3>{copy.recents}</h3>
          {recents.map((entry) => (
            <button
              key={entry.id}
              className="recent-row"
              disabled={!entry.report}
              onClick={() => onOpenRecent(entry)}
            >
              <span className="recent-name">{entry.name}</span>
              <span className="muted">
                {entry.medCount} meds · {entry.risk || "—"}
              </span>
              <span className="muted">{new Date(entry.when).toLocaleString()}</span>
              {!entry.report && <span className="muted">(summary only)</span>}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export default StartReview;
