import { useEffect, useMemo, useState } from "react";
import { listPatientClinicians } from "../api";

function clinicianLabel(clinician) {
  const name = clinician?.name || "OpenRx clinician";
  return clinician?.credential ? `${name}, ${clinician.credential}` : name;
}

function submissionStatusLabel(status) {
  return ({
    submitted: "Awaiting clinician review",
    viewed: "Viewed by clinician",
    accepted: "Clinician is reviewing",
    declined: "Clinician declined",
    completed: "Review completed",
  })[status] || "Sent to clinician";
}

export default function PatientClinicianShare({
  onSubmit,
  triggerLabel = "Send to a clinician",
  triggerClassName = "primary-button",
  compact = false,
  patientToken = null,
  onSignIn = null,
  existingSubmission = null,
  onViewInbox = null,
}) {
  const [open, setOpen] = useState(false);
  const [clinicians, setClinicians] = useState([]);
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState(null);
  const [consent, setConsent] = useState(false);
  const [loading, setLoading] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState(null);
  const [sent, setSent] = useState(null);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    const timer = window.setTimeout(() => {
      listPatientClinicians(query, patientToken)
        .then((result) => {
          if (cancelled) return;
          const rows = Array.isArray(result?.clinicians) ? result.clinicians : [];
          setClinicians(rows);
          setSelectedId((current) => {
            if (rows.some((clinician) => Number(clinician.id) === Number(current))) return current;
            return rows.length === 1 ? rows[0].id : null;
          });
        })
        .catch((err) => {
          if (!cancelled) {
            setClinicians([]);
            setSelectedId(null);
            const message = err?.message || "Could not load the clinician directory.";
            setError(/not signed in|session expired/i.test(message)
              ? "Your sign-in expired. Sign in again to send this review."
              : message);
          }
        })
        .finally(() => {
          if (!cancelled) setLoading(false);
        });
    }, 200);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [open, patientToken, query]);

  const filtered = useMemo(() => {
    const token = query.trim().toLowerCase();
    if (!token) return clinicians;
    return clinicians.filter((clinician) => (
      [clinician.name, clinician.credential, clinician.taxonomy]
        .filter(Boolean)
        .join(" ")
        .toLowerCase()
        .includes(token)
    ));
  }, [clinicians, query]);

  const selectedIsVisible = filtered.some(
    (clinician) => Number(clinician.id) === Number(selectedId),
  );

  async function submit() {
    if (!selectedIsVisible || !consent || sending) return;
    setSending(true);
    setError(null);
    try {
      const result = await onSubmit?.({ clinicianId: selectedId, consent });
      if (!result?.submission) throw new Error("The review could not be sent.");
      setSent(result.submission);
    } catch (err) {
      setError(err?.message || "The review could not be sent. Please try again.");
    } finally {
      setSending(false);
    }
  }

  const activeSubmission = sent || existingSubmission;
  if (activeSubmission && activeSubmission.status !== "declined") {
    return (
      <div className={`patient-share-success${compact ? " patient-share-success--compact" : ""}`} role="status">
        <span aria-hidden="true">✓</span>
        <div>
          <strong>{submissionStatusLabel(activeSubmission.status)}</strong>
          <p>Assigned to {activeSubmission.clinicianName || "your clinician"}.</p>
          {typeof onViewInbox === "function" && (
            <button type="button" className="link-button" onClick={onViewInbox}>
              View status in Inbox
            </button>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className={`patient-share${compact ? " patient-share--compact" : ""}${open ? " patient-share--open" : ""}`}>
      <button
        type="button"
        className={triggerClassName}
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
      >
        {triggerLabel}
      </button>

      {open && (
        <section className="patient-share-panel" aria-label="Send review to a clinician">
          <div className="patient-share-heading">
            <div>
              <h4>{existingSubmission?.status === "declined" ? "Choose another clinician" : "Choose a clinician"}</h4>
              <p>Your report will only appear in the selected clinician's Inbox.</p>
            </div>
            <button type="button" className="link-button" onClick={() => setOpen(false)}>
              Close
            </button>
          </div>

          <label className="patient-share-search">
            <span>Search</span>
            <input
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Name or specialty"
            />
          </label>

          {loading && <p className="muted" role="status">Loading clinicians…</p>}
          {!loading && !error && filtered.length === 0 && (
            <p className="muted">No matching clinicians found.</p>
          )}
          <div className="patient-clinician-list" role="radiogroup" aria-label="Clinicians">
            {filtered.map((clinician) => (
              <label
                key={clinician.id}
                className={`patient-clinician-option${
                  Number(selectedId) === Number(clinician.id) ? " patient-clinician-option--selected" : ""
                }`}
              >
                <input
                  type="radio"
                  name="patient-clinician"
                  value={clinician.id}
                  checked={Number(selectedId) === Number(clinician.id)}
                  onChange={() => setSelectedId(clinician.id)}
                />
                <span>
                  <strong>{clinicianLabel(clinician)}</strong>
                  <small>{clinician.taxonomy || "Verified clinician"}</small>
                </span>
              </label>
            ))}
          </div>

          <label className="patient-share-consent">
            <input
              type="checkbox"
              checked={consent}
              onChange={(event) => setConsent(event.target.checked)}
            />
            <span>
              I consent to share this medication list, review summary, and findings with the
              selected clinician.
            </span>
          </label>

          {error && <p className="error-banner" role="alert">{error}</p>}
          {error && /sign in again/i.test(error) && typeof onSignIn === "function" && (
            <button type="button" className="secondary-button" onClick={onSignIn}>
              Sign in again
            </button>
          )}
          <button
            type="button"
            className="primary-button"
            disabled={!selectedIsVisible || !consent || sending}
            onClick={submit}
          >
            {sending ? "Sending…" : "Confirm and send"}
          </button>
        </section>
      )}
    </div>
  );
}
