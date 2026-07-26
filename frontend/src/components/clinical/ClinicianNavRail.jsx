import { CLINICIAN_NAV_ITEMS } from "../../lib/clinicianNav";

export default function ClinicianNavRail({
  activeId = "patients",
  title = "Clinical workspace",
  onNavigate,
  footerAction = null,
}) {
  return (
    <aside className="cmc-nav-rail no-print" aria-label="Clinical navigation">
      <div className="cmc-nav-brand">
        <p className="cmc-nav-kicker">OpenRx</p>
        <p className="cmc-nav-title">{title}</p>
      </div>

      <nav className="cmc-nav-list" aria-label="Primary">
        {CLINICIAN_NAV_ITEMS.map((item) => (
          <button
            key={item.id}
            type="button"
            className={`cmc-nav-item${item.id === activeId ? " cmc-nav-item--active" : ""}`}
            aria-current={item.id === activeId ? "page" : undefined}
            disabled={Boolean(item.disabled)}
            title={item.disabled ? "Coming soon" : undefined}
            onClick={() => onNavigate?.(item)}
          >
            {item.label}
          </button>
        ))}
      </nav>

      {footerAction}
    </aside>
  );
}
