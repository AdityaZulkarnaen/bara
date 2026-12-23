import { useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";

export function usePages<T>(rows: T[], size: number) {
  const [index, go] = useState(0);
  const total = rows.length;
  const count = Math.ceil(total / size);
  const page = Math.max(0, Math.min(index, count - 1));
  const start = page * size;
  return {
    items: rows.slice(start, start + size),
    total,
    count,
    page,
    start,
    size,
    go,
  };
}
export function Pager({
  label,
  pages,
}: {
  label: string;
  pages: ReturnType<typeof usePages>;
}) {
  const { total, count, page, start, size, go } = pages;
  if (!total) return null;
  return (
    <div className="pager" role="group" aria-label={"Halaman " + label}>
      <span aria-live="polite">
        {start + 1}–{Math.min(start + size, total)} dari {total}
      </span>
      <button
        aria-label={"Halaman " + label + " sebelumnya"}
        disabled={!page}
        onClick={() => go(page - 1)}
      >
        <ChevronLeft size={16} />
      </button>
      <select
        aria-label={"Pilih halaman " + label}
        value={page}
        onChange={(e) => go(Number(e.target.value))}
      >
        {Array.from({ length: count }, (_, i) => (
          <option value={i} key={i}>
            {i + 1} / {count}
          </option>
        ))}
      </select>
      <button
        aria-label={"Halaman " + label + " berikutnya"}
        disabled={page + 1 >= count}
        onClick={() => go(page + 1)}
      >
        <ChevronRight size={16} />
      </button>
    </div>
  );
}
