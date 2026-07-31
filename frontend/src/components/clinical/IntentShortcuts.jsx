import { INTENT_SHORTCUTS } from "../../lib/clinicalMissionControl";

export default function IntentShortcuts({ onSelectIntent }) {
  return (
    <section className="cmc-intent-shortcuts" aria-label="How can OpenRx help?">
      <h2 className="cmc-section-title">How can OpenRx help?</h2>
      <div className="cmc-intent-row">
        {INTENT_SHORTCUTS.map((intent) => (
          <button
            key={intent.id}
            type="button"
            className="cmc-intent-button"
            onClick={() => onSelectIntent(intent)}
          >
            {intent.label}
          </button>
        ))}
      </div>
    </section>
  );
}
