import { CLINICIAN_NAV_ITEMS } from "../../lib/clinicianNav";
import { useClinicianReviewNav } from "./ClinicianReviewNavContext";

export default function ClinicianNavRail({
  activeId = "patients",
  title = "Clinical workspace",
  onNavigate,
  footerAction = null,
  showCurrentReview = true,
}) {
  const reviewNav = useClinicianReviewNav();
  const showReviewNav = showCurrentReview && reviewNav.hasActiveReview && reviewNav.onNavigate;

  return (
    <aside className="cmc-nav-rail no-print" aria-label="Clinical navigation">
      <div className="cmc-nav-brand">
        <p className="cmc-nav-kicker">OpenRx</p>
        <p className="cmc-nav-title">{title}</p>
      </div>

      {showReviewNav && (
        <>
          <p className="cmc-nav-section-label">Current review</p>
          <nav className="cmc-nav-list cmc-nav-list--review" aria-label="Current review">
            {reviewNav.items.map((item) => {
              const disabled = Boolean(item.requiresReport && !reviewNav.hasCompletedReview);
              return (
              <button
                key={item.id}
                type="button"
                className={`cmc-nav-item${
                  item.id === reviewNav.activeReviewScreen ? " cmc-nav-item--active" : ""
                }`}
                aria-current={item.id === reviewNav.activeReviewScreen ? "page" : undefined}
                disabled={disabled}
                title={disabled ? "Complete intake and run analysis first" : undefined}
                onClick={() => reviewNav.onNavigate(item)}
              >
                {item.label}
              </button>
              );
            })}
          </nav>
          <div className="cmc-nav-divider" role="presentation" />
        </>
      )}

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
