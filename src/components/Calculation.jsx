import { useId, useRef, useState } from "react";

export default function Calculation({ label, compact = false, children }) {
  const titleId = useId();
  const dialog = useRef(null);
  const trigger = useRef(null);
  const [open, setOpen] = useState(false);

  function showCalculation() {
    dialog.current.showModal();
    setOpen(true);
  }

  function closeCalculation() {
    dialog.current.close();
  }

  return <div className="calculation">
    <button ref={trigger} type="button" className={`calculation-trigger${compact ? " calculation-trigger-compact" : ""}`}
      aria-haspopup="dialog" aria-label={label} title={compact ? label : undefined} onClick={showCalculation}>
      <span className="calculation-icon" aria-hidden="true">+</span>
      {!compact && <span>{label}</span>}
    </button>
    <dialog ref={dialog} className="calculation-dialog" aria-labelledby={titleId}
      onClose={() => {
        setOpen(false);
        trigger.current?.focus();
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) closeCalculation();
      }}>
      <header className="calculation-dialog-header">
        <h2 id={titleId}>{label}</h2>
        <button type="button" className="secondary-button" onClick={closeCalculation}>Close</button>
      </header>
      {open && <div className="calculation-body">{children}</div>}
    </dialog>
  </div>;
}
