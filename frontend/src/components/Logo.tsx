// Blue tile with a magnifying glass + check mark, then the wordmark (DESIGN_SPEC §2 "Logo").
export default function Logo() {
  return (
    <div className="logo">
      <div className="logo__tile">
        <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
          <circle cx="10" cy="10" r="6.5" />
          <path d="M15 15l5.5 5.5" />
          <path d="M6.8 9.6l2.6 2.6 7.8-7.8" />
        </svg>
      </div>
      <span className="logo__word">Doc Intelligence</span>
    </div>
  );
}
