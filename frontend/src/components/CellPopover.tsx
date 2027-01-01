// F5: why a transaction cell needs a look, in a small box next to the cell.
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";

const GAP = 6;
const WIDTH = 300;

interface Props {
  id: string;
  anchorId: string; // the input or select the box belongs to
  preferAbove?: boolean; // the native list of a select opens below it
  children: ReactNode;
}

/**
 * Rendered inside the table cell, so Tab goes from the input to the buttons in the box, but
 * positioned on the screen (fixed), so the scrolling table does not cut it off.
 */
export default function CellPopover({ id, anchorId, preferAbove = false, children }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const [style, setStyle] = useState<CSSProperties>({ visibility: "hidden" });

  const place = () => {
    const anchor = document.getElementById(anchorId)?.closest("td");
    const panel = anchor?.closest(".extraction-panel__body")?.getBoundingClientRect();
    if (!anchor || !panel || !ref.current) return;
    const cell = anchor.getBoundingClientRect();
    const height = ref.current.offsetHeight;
    // Inside the scrolling part, so that it does not cover the Approve button below.
    const bottom = Math.min(panel.bottom, window.innerHeight);
    const roomAbove = cell.top - GAP - height >= Math.max(panel.top, 0);
    const roomBelow = cell.bottom + GAP + height <= bottom;
    const above = preferAbove ? roomAbove : !roomBelow && roomAbove;
    const width = Math.min(WIDTH, window.innerWidth - 2 * GAP);
    const scrolledAway = cell.bottom <= panel.top || cell.top >= bottom;
    const next: CSSProperties = {
      width,
      top: above ? cell.top - GAP - height : cell.bottom + GAP,
      left: Math.max(GAP, Math.min(cell.left, window.innerWidth - width - GAP)),
      visibility: scrolledAway ? "hidden" : "visible",
    };
    setStyle((old) => (JSON.stringify(old) === JSON.stringify(next) ? old : next));
  };

  useLayoutEffect(place); // the text, and so the height, changes while the value is edited
  useEffect(() => {
    window.addEventListener("scroll", place, true);
    window.addEventListener("resize", place);
    return () => {
      window.removeEventListener("scroll", place, true);
      window.removeEventListener("resize", place);
    };
  });

  return (
    // Pressing the mouse in the box must not take the focus from the input, which would close it.
    <div ref={ref} id={id} role="status" className="cell-popover" style={style} onMouseDown={(e) => e.preventDefault()}>
      {children}
    </div>
  );
}
