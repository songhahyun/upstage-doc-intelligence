// Shows a document image in a modal over the current page. Closes on Esc, the close
// button, or a click on the backdrop; focus returns to the button that opened it.
import { useEffect, useRef } from "react";

interface Props {
  src: string;
  title: string;
  onClose: () => void;
}

export default function ImageModal({ src, title, onClose }: Props) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);

  return (
    <dialog
      ref={ref}
      className="image-modal"
      aria-label={title}
      onClose={onClose}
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
