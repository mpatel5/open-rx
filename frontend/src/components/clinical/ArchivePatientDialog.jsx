import { useState } from "react";

export default function ArchivePatientDialog({
  patientName,
  onCancel,
  onConfirm,
}) {
  const [reason, setReason] = useState("Transferred care");

  return (
    <div className="cmc-dialog-backdrop" role="presentation">
      <div className="cmc-dialog" role="dialog" aria-labelledby="archive-patient-title">
        <h2 id="archive-patient-title">Archive {patientName}?</h2>
        <p className="muted">
          The patient will no longer appear in Active Patients. Clinical reports and audit
          history will be preserved.
        </p>
        <label className="field">
          <span>Reason</span>
          <select value={reason} onChange={(event) => setReason(event.target.value)}>
            <option value="Transferred care">Transferred care</option>
            <option value="Duplicate patient">Duplicate patient</option>
            <option value="Deceased">Deceased</option>
            <option value="Imported accidentally">Imported accidentally</option>
            <option value="Test patient">Test patient</option>
          </select>
        </label>
        <div className="cmc-dialog-actions">
          <button type="button" className="secondary-button" onClick={onCancel}>Cancel</button>
          <button type="button" className="primary-button" onClick={() => onConfirm(reason)}>
            Archive
          </button>
        </div>
      </div>
    </div>
  );
}
