/** Name of the app, with its three rising steps. */
export function Logo() {
  return (
    <div className="brand">
      <svg viewBox="0 0 28 28" width="28" height="28" aria-hidden="true">
        <rect className="logo-low" x="2" y="17" width="8" height="9" rx="1.5" />
        <rect className="logo-mid" x="10" y="10" width="8" height="16" rx="1.5" />
        <rect className="logo-top" x="18" y="2" width="8" height="24" rx="1.5" />
      </svg>
      DowsonBost
    </div>
  );
}
