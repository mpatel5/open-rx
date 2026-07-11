function LogoMark() {
  return <img className="logo-mark" src="/favicon.svg" alt="" aria-hidden="true" />;
}

function CardMark() {
  return (
    <svg className="card-mark" viewBox="0 0 24 24" aria-hidden="true">
      <rect x="3" y="3" width="18" height="18" fill="none" stroke="#4b5563" strokeWidth="2.5" />
    </svg>
  );
}

function Landing({ onChooseRole }) {
  return (
    <div className="landing">
      <h1 className="landing-brand">
        <LogoMark />
        OpenRx
      </h1>
      <p className="landing-tagline">
        The complete patient picture — medications, labs, and safety signals in one review.
      </p>

      <div className="role-grid">
        <button className="role-card" onClick={() => onChooseRole("patient")}>
          <CardMark />
          <h3>I am a patient</h3>
          <p>Understand my medicines</p>
        </button>

        <button className="role-card" onClick={() => onChooseRole("clinician")}>
          <CardMark />
          <h3>I am a healthcare professional</h3>
          <p>Review a patient</p>
        </button>
      </div>
    </div>
  );
}

export default Landing;
