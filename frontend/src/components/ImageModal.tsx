// Shows a document image in a modal over the current page. Closes on Esc, the close
// button, or a click on the backdrop. The parent unmounts it to close it.
//
// The dialog is never closed with dialog.close() from an effect cleanup: under React
// StrictMode the effect runs twice in development, and the late "close" event from the
// first cleanup would close the modal right after it opened.
import { useEffect, useRef } from "react";

interface Props {
  src: string;
  title: string;
  onClose: () => void;
}

export default function ImageModal({ src, title, onClose }: Props) {
  const ref = useRef<HTMLDialogElement>(null);
  // Captured on the first render, before the dialog takes focus.
  const opener = useRef(document.activeElement as HTMLElement | null);

  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) dialog.showModal();
    const back = opener.current;
    return () => back?.focus(); // back to the "Open" button
  }, []);

  return (
    <dialog
      ref={ref}
      className="image-modal"
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault(); // Esc: let the parent unmount the dialog
        onClose();
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose(); // backdrop click
      }}
    >
      <div className="image-modal__header">
        <span className="image-modal__title">{title}</span>
        <button type="button" className="btn btn--ghost btn--sm" onClick={onClose} aria-label="Close preview">
          ✕
        </button>
      </div>
      <div className="image-modal__body">
        <img src={src} alt={title} />
      </div>
    </dialog>
  );
}
