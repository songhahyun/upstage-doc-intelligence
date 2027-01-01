// F5: the original image with a box around every word a value was read from. Boxes of values
// that need a look are colored by reason; the selected value is scrolled into view.
import { useEffect, useRef, useState } from "react";

import { REASON_TONES, type ReasonTone } from "../api/labels";
import type { ValueId } from "../review/draft";

export interface Highlight {
  id: ValueId;
  label: string;
  tone: ReasonTone | null; // null: nothing to review
  boxes: [number, number, number, number][];
}

interface Props {
  src: string | null;
  alt: string;
  highlights: Highlight[];
  selected: ValueId | null;
  onSelect: (id: ValueId) => void;
}

const MAX_ZOOM = 6;
const READABLE_PX = 18; // zoom in until the selected words are at least this tall

export default function DocumentViewer({ src, alt, highlights, selected, onSelect }: Props) {
  const [zoom, setZoom] = useState(1);
  const [showAll, setShowAll] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);
  const page = useRef<HTMLDivElement>(null);

  const current = highlights.find((h) => h.id === selected);
  const boxes = current?.boxes ?? [];
  const target = boxes.length
    ? [
        Math.min(...boxes.map((b) => b[0])),
        Math.min(...boxes.map((b) => b[1])),
        Math.max(...boxes.map((b) => b[2])),
        Math.max(...boxes.map((b) => b[3])),
      ].join(",")
    : null;
  const wordHeight = boxes.length ? Math.max(...boxes.map((b) => b[3] - b[1])) : 0;

  // Selecting a value zooms in when its words are too small to read, and never zooms out.
  useEffect(() => {
    if (!loaded || !page.current || !wordHeight) return;
    const heightAtOne = page.current.offsetHeight / zoom;
    const needed = Math.min(MAX_ZOOM, READABLE_PX / (wordHeight * heightAtOne));
    if (needed > zoom) setZoom(needed);
    // Only when another value is selected, so the reviewer can still zoom out.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected, loaded]);

  useEffect(() => {
    const view = scroller.current;
    if (!loaded || !view || !page.current || !target) return;
    const [x0, y0, x1, y1] = target.split(",").map(Number);
    const { offsetLeft, offsetTop, offsetWidth, offsetHeight } = page.current;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    view.scrollTo({
      left: offsetLeft + ((x0 + x1) / 2) * offsetWidth - view.clientWidth / 2,
      top: offsetTop + ((y0 + y1) / 2) * offsetHeight - view.clientHeight / 2,
      behavior: still ? "auto" : "smooth",
    });
  }, [target, zoom, loaded]);

  if (!src || failed) {
    return (
      <div className="doc-viewer">
        <p className="empty-state">The image is no longer available.</p>
      </div>
    );
  }

  const shown = highlights.filter((h) => showAll || h.tone || h.id === selected);
  const changeZoom = (factor: number) => setZoom((z) => Math.min(MAX_ZOOM, Math.max(1, z * factor)));

  return (
    <div className="doc-pane">
      <div className="doc-pane__tools">
        <div className="zoom" role="group" aria-label="Zoom">
          <button type="button" className="icon-button" aria-label="Zoom out" disabled={zoom <= 1} onClick={() => changeZoom(1 / 1.25)}>
            −
          </button>
          <button type="button" className="zoom__value" title="Fit to width" onClick={() => setZoom(1)}>
            {Math.round(zoom * 100)}%
          </button>
          <button type="button" className="icon-button" aria-label="Zoom in" disabled={zoom >= MAX_ZOOM} onClick={() => changeZoom(1.25)}>
            +
          </button>
        </div>
        <button type="button" className="chip chip--button" aria-pressed={showAll} onClick={() => setShowAll((v) => !v)}>
          Show all boxes
        </button>
        <span className="legend" aria-label="Box colors">
          {REASON_TONES.map((t) => (
            <span key={t.tone} className={`legend__item legend__item--${t.tone}`}>
              {t.name}
            </span>
          ))}
        </span>
      </div>
      <div ref={scroller} className="doc-pane__scroll" tabIndex={0} role="region" aria-label="Original document">
        <div ref={page} className="doc-page" style={{ width: `${zoom * 100}%` }}>
          <img src={src} alt={alt} onLoad={() => setLoaded(true)} onError={() => setFailed(true)} />
          {shown.map((h) =>
            h.boxes.map(([x0, y0, x1, y1], i) => (
              // Mouse shortcut only: the same value is reachable by keyboard in the form.
              <button
                key={`${h.id}-${i}`}
                type="button"
                tabIndex={-1}
                aria-hidden="true"
                title={h.label}
                className={`word-box${h.tone ? ` word-box--${h.tone}` : ""}`}
                data-value={h.id}
                data-selected={h.id === selected}
                style={{
                  left: `${x0 * 100}%`,
                  top: `${y0 * 100}%`,
                  width: `${(x1 - x0) * 100}%`,
                  height: `${(y1 - y0) * 100}%`,
                }}
                onClick={() => onSelect(h.id)}
              />
            )),
          )}
        </div>
      </div>
    </div>
  );
}
