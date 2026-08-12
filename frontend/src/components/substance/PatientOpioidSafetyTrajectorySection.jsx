import { useState } from "react";
import PreventiveCollapsibleSection from "../preventive/PreventiveCollapsibleSection.jsx";

/**
 * Patient-facing Opioid Safety Trajectory presentation.
 * Never shows OUD likelihood percentages or stigmatizing labels.
 */
export default function PatientOpioidSafetyTrajectorySection({ trajectory }) {
  const presentation =
    trajectory?.assessment?.patient_presentation || trajectory?.patient_presentation;
  const [expanded, setExpanded] = useState(false);

  if (!presentation?.show) return null;

  const forbidden = /drug seeker|becoming addicted|oud probability|opioid abuser|you are addicted/i;
  const summary = presentation.summary || "";
  if (forbidden.test(summary)) return null;

  return (
    <PreventiveCollapsibleSection
      className="patient-section patient-opioid-safety-trajectory"
      headingClassName="patient-ost-heading"
      toggleClassName="patient-ost-toggle uspstf-collapsible-toggle"
      panelClassName="patient-ost-panel uspstf-collapsible-panel"
      title={presentation.title || "Medication Safety"}
      preview={!expanded ? summary : null}
      expanded={expanded}
      onToggle={() => setExpanded((current) => !current)}
      HeadingTag="h3"
    >
      <p>{summary}</p>
      {presentation.bullets?.length ? (
        <>
          <p>Your healthcare team may want to review:</p>
          <ul className="patient-list">
            {presentation.bullets.map((bullet) => (
              <li key={bullet}>{bullet}</li>
            ))}
          </ul>
        </>
      ) : null}
      {presentation.actions?.length ? (
        <ul className="patient-ost-actions">
          {presentation.actions.map((action) => (
            <li key={action.id || action.label}>{action.label}</li>
          ))}
        </ul>
      ) : null}
      <p className="muted">
        This information supports a conversation with your healthcare professional. It is not a
        diagnosis.
      </p>
    </PreventiveCollapsibleSection>
  );
}
