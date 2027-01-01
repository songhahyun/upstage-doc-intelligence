// F5: the original image with a box around every word a value was read from. Boxes of values
// that need a look are colored by reason; the selected value is scrolled into view. The mouse
// wheel zooms at the pointer, and dragging moves the page.
import { useEffect, useLayoutEffect, useRef, useState, type PointerEvent } from "react";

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

const MIN_ZOOM = 0.5; // 1 fits the width; less shows a tall page as a whole
const MAX_ZOOM = 6;
const DRAG_PX = 4; // less is a click

const clampZoom = (zoom: number) => Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, zoom));
const READABLE_PX = 18; // zoom in until the selected words are at least this tall

export default function DocumentViewer({ src, alt, highlights, selected, onSelect }: Props) {
  const [zoom, setZoom] = useState(1);
  const [showAll, setShowAll] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);
  const page = useRef<HTMLDivElement>(null);
  const latestZoom = useRef(zoom); // several wheel events can come before the next render
  // The point of the page (0-1) to keep at a place on the screen when the zoom changes.
  const anchor = useRef<{ x: number; y: number; clientX: number; clientY: number } | null>(null);
  const drag = useRef<{ x: number; y: number; left: number; top: number; moved: boolean } | null>(null);

  const zoomTo = (next: number, at?: { clientX: number; clientY: number }) => {
    const clamped = clampZoom(next);
    if (at && page.current && clamped !== latestZoom.current) {
      const box = page.current.getBoundingClientRect();
      const { clientX, clientY } = at; // spreading an event would not copy them
      anchor.current = { clientX, clientY, x: (clientX - box.left) / box.width, y: (clientY - box.top) / box.height };
    }
    latestZoom.current = clamped;
    setZoom(clamped);
  };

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
    if (needed > zoom) zoomTo(needed);
    // Only when another value is selected, so the reviewer can still zoom out.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected, loaded]);

  useLayoutEffect(() => {
    const view = scroller.current;
    if (!loaded || !view || !page.current) return;
    if (anchor.current) {
      const { x, y, clientX, clientY } = anchor.current;
      anchor.current = null;
      const box = page.current.getBoundingClientRect();
      view.scrollTo({
        left: view.scrollLeft + box.left + x * box.width - clientX,
        top: view.scrollTop + box.top + y * box.height - clientY,
        behavior: "instant",
      });
      return;
    }
    if (!target) return;
    const [x0, y0, x1, y1] = target.split(",").map(Number);
    const { offsetLeft, offsetTop, offsetWidth, offsetHeight } = page.current;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    view.scrollTo({
      left: offsetLeft + ((x0 + x1) / 2) * offsetWidth - view.clientWidth / 2,
      top: offsetTop + ((y0 + y1) / 2) * offsetHeight - view.clientHeight / 2,
      behavior: still ? "auto" : "smooth",
    });
  }, [target, zoom, loaded]);

  // React listens to the wheel passively, which would also scroll the page.
  useEffect(() => {
    const view = scroller.current;
    if (!view) return;
    const onWheel = (e: WheelEvent) => {
      if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) return; // sideways: scroll
      e.preventDefault();
      const px = e.deltaY * (e.deltaMode === WheelEvent.DOM_DELTA_LINE ? 33 : 1);
      // One notch is about 15%. A trackpad pinch arrives as small steps with ctrlKey.
      const step = Math.max(-100, Math.min(100, px)) * (e.ctrlKey && Math.abs(px) < 50 ? 0.01 : 0.0014);
      zoomTo(latestZoom.current * Math.exp(-step), e);
    };
    view.addEventListener("wheel", onWheel, { passive: false });
    return () => view.removeEventListener("wheel", onWheel);
  }, [src, failed]);

  if (!src || failed) {
    return (
      <div className="doc-viewer">
        <p className="empty-state">The image is no longer available.</p>
      </div>
    );
  }

  const shown = highlights.filter((h) => showAll || h.tone || h.id === selected);
  const changeZoom = (factor: number) => {
    const view = scroller.current?.getBoundingClientRect();
    // Around the selected value if there is one, else around the middle.
    const middle = view && { clientX: view.left + view.width / 2, clientY: view.top + view.height / 2 };
    zoomTo(latestZoom.current * factor, target ? undefined : middle);
  };

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    const view = e.currentTarget;
    const { left, top } = view.getBoundingClientRect();
    const onScrollbar = e.clientX - left >= view.clientWidth || e.clientY - top >= view.clientHeight;
    drag.current = null;
    if (e.button !== 0 || e.pointerType === "touch" || onScrollbar) return; // touch scrolls by itself
    drag.current = { x: e.clientX, y: e.clientY, left: view.scrollLeft, top: view.scrollTop, moved: false };
  };
  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    const start = drag.current;
    if (!start || !(e.buttons & 1)) return;
    const [dx, dy] = [e.clientX - start.x, e.clientY - start.y];
    if (!start.moved) {
      if (Math.hypot(dx, dy) < DRAG_PX) return;
      start.moved = true;
      e.currentTarget.setPointerCapture(e.pointerId); // goes on outside the pane
    }
    e.currentTarget.scrollTo({ left: start.left - dx, top: start.top - dy, behavior: "instant" });
  };

  return (
    <div className="doc-pane">
      <div className="doc-pane__tools">
        <div className="zoom" role="group" aria-label="Zoom">
          <button type="button" className="icon-button" aria-label="Zoom out" disabled={zoom <= MIN_ZOOM} onClick={() => changeZoom(1 / 1.25)}>
            −
          </button>
          <button type="button" className="zoom__value" title="Fit to width" onClick={() => zoomTo(1)}>
            {Math.round(zoom * 100)}%
          </button>
          <button type="button" className="icon-button" aria-label="Zoom in" disabled={zoom >= MAX_ZOOM} onClick={() => changeZoom(1.25)}>
            +
          </button>
        </div>
        <button type="button" className="chip chip--button" aria-pressed={showAll} onClick={() => setShowAll((v) => !v)}>
          Show all boxes
        </button>
        <span className="meta">Scroll to zoom, drag to move</span>
        <span className="legend" aria-label="Box colors">
          {REASON_TONES.map((t) => (
            <span key={t.tone} className={`legend__item legend__item--${t.tone}`}>
              {t.name}
            </span>
          ))}
        </span>
      </div>
      <div
        ref={scroller}
        className="doc-pane__scroll"
        tabIndex={0}
        role="region"
        aria-label="Original document"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onClickCapture={(e) => {
          if (drag.current?.moved) e.stopPropagation(); // the end of a drag is not a click on a box
          drag.current = null;
        }}
      >
        <div ref={page} className="doc-page" style={{ width: `${zoom * 100}%` }}>
          <img src={src} alt={alt} draggable={false} onLoad={() => setLoaded(true)} onError={() => setFailed(true)} />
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
