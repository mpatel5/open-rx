import { useState } from "react";
import { verifyNpi } from "../api";

function NpiGate({ onVerified, onBack }) {
  const [npi, setNpi] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [match, setMatch] = useState(null);

  async function lookup(event) {
    event.preventDefault();
    setError(null);
    setMatch(null);
    setLoading(true);
    try {
      const result = await verifyNpi(npi.trim());
      setMatch(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="npi-gate">
      <button className="link-button" onClick={onBack}>← Roles</button>
      <h2>Verify your NPI</h2>
      <p className="muted">
        Provider tools (clinical findings, SOAP documentation) require a match
        against the public CMS NPPES registry. This is a lightweight attestation
        gate — not full account login.
      </p>

      <form className="npi-form" onSubmit={lookup}>
        <label className="field">
          <span>National Provider Identifier</span>
          <input
            inputMode="numeric"
            autoComplete="off"
            placeholder="10-digit NPI"
            value={npi}
            onChange={(e) => setNpi(e.target.value)}
            maxLength={20}
          />
        </label>
        <button className="primary-button" type="submit" disabled={loading || npi.replace(/\D/g, "").length < 10}>
          {loading ? "Looking up…" : "Look up in NPPES"}
        </button>
      </form>

      {error && <div className="error-banner">{error}</div>}

      {match && (
        <div className="npi-match-card">
          <p className="inline-findings-kicker">Registry match</p>
          <h3>{match.name}{match.credential ? `, ${match.credential}` : ""}</h3>
          <p className="muted">
            NPI {match.npi}
            {match.taxonomy ? ` · ${match.taxonomy}` : ""}
            {match.city && match.state ? ` · ${match.city}, ${match.state}` : ""}
          </p>
          <p className="muted">Status: {match.status || "A"}</p>
          <button
            className="primary-button"
            onClick={() => onVerified({
              npi: match.npi,
              name: match.name,
              credential: match.credential,
              taxonomy: match.taxonomy,
              verified: true,
            })}
          >
            Continue as this provider →
          </button>
        </div>
      )}
    </div>
  );
}

export default NpiGate;
