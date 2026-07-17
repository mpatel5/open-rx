function Landing({ onChooseRole }) {
  return (
    <div className="landing">
      <h1 className="landing-brand">
        OpenRx
      </h1>
      <p className="landing-tagline">
        Medications, labs, and safety signals — in one conversation.
      </p>

      <div className="role-grid">
        <button className="role-card" onClick={() => onChooseRole("patient")}>
          <h3>I&apos;m a patient</h3>
          <p>Understand my medicines</p>
        </button>

        <button className="role-card" onClick={() => onChooseRole("clinician")}>
          <h3>I&apos;m a clinician</h3>
          <p>Review a patient</p>
        </button>
      </div>
    </div>
  );
}

export default Landing;
