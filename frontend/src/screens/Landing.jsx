import OpenRxMark from "../components/OpenRxMark";

function Landing({ onChooseRole }) {
  return (
    <section className="landing" aria-labelledby="landing-title">
      <div className="landing-hero">
        <OpenRxMark className="landing-rx-mark" />
        <p className="landing-eyebrow">Medication clarity, one step at a time</p>
        <h1 id="landing-title" className="landing-brand">OpenRx</h1>
        <p className="landing-tagline">
          A guided medication review that helps you understand what matters and what to do next.
        </p>
      </div>

      <div className="role-grid" aria-label="Choose your OpenRx experience">
        <button type="button" className="role-card role-card--patient" onClick={() => onChooseRole("patient")}>
          <span className="role-card-badge" aria-hidden="true">P</span>
          <span className="role-card-copy">
            <span className="role-card-kicker">For patients</span>
            <strong>I want to understand my medicines</strong>
            <span>Review safety, side effects, questions, and costs with clear guidance.</span>
          </span>
          <span className="role-card-arrow" aria-hidden="true">→</span>
        </button>

        <button type="button" className="role-card role-card--clinician" onClick={() => onChooseRole("clinician")}>
          <span className="role-card-badge" aria-hidden="true">C</span>
          <span className="role-card-copy">
            <span className="role-card-kicker">For clinicians</span>
            <strong>I want to review a patient</strong>
            <span>Bring together medication, laboratory, and safety information.</span>
          </span>
          <span className="role-card-arrow" aria-hidden="true">→</span>
        </button>
      </div>
      <p className="landing-trust">Your information stays in your control throughout the review.</p>
    </section>
  );
}

export default Landing;
