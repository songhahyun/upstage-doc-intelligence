// Clickable column header: ascending → descending → original order.
import type { ReactNode } from "react";

export type SortDir = "asc" | "desc";
export interface SortState<K extends string> {
  key: K;
  dir: SortDir;
}

export function nextSort<K extends string>(current: SortState<K> | null, key: K): SortState<K> | null {
  if (current?.key !== key) return { key, dir: "asc" };
  return current.dir === "asc" ? { key, dir: "desc" } : null;
}

interface Props<K extends string> {
  sortKey: K;
  sort: SortState<K> | null;
  onSort: (key: K) => void;
  width?: string;
  children: ReactNode;
}

export default function SortHeader<K extends string>({ sortKey, sort, onSort, width, children }: Props<K>) {
  const dir = sort?.key === sortKey ? sort.dir : null;
  return (
    <th
      scope="col"
      style={width ? { width } : undefined}
      aria-sort={dir === "asc" ? "ascending" : dir === "desc" ? "descending" : "none"}
    >
      <button type="button" className="sort-button" onClick={() => onSort(sortKey)}>
        {children}
        <span className="sort-button__icon" aria-hidden="true">
          {dir === "asc" ? "▲" : dir === "desc" ? "▼" : "↕"}
        </span>
      </button>
    </th>
  );
}

/** Sort a copy by `value`; nulls always go last, ties keep the original order. */
export function sortRows<T, K extends string>(
  rows: T[],
  sort: SortState<K> | null,
  value: (row: T, key: K) => string | number | null,
): T[] {
  if (!sort) return rows;
  const sign = sort.dir === "asc" ? 1 : -1;
  return rows
    .map((row, index) => ({ row, index, v: value(row, sort.key) }))
    .sort((a, b) => {
      if (a.v === null || b.v === null) {
        return a.v === b.v ? a.index - b.index : a.v === null ? 1 : -1;
      }
      const cmp = typeof a.v === "number" && typeof b.v === "number" ? a.v - b.v : String(a.v).localeCompare(String(b.v), "en");
      return cmp !== 0 ? sign * cmp : a.index - b.index;
    })
    .map((x) => x.row);
}
