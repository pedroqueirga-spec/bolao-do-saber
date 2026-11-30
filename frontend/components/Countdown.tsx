"use client";
import { useEffect, useState } from "react";
import { formatCountdown } from "@/lib/format";

/** Contagem regressiva a partir dos segundos informados pelo SERVIDOR (não confia no relógio do navegador). */
export function Countdown({ seconds, label, onZero, labelClassName = "muted" }: { seconds: number | null | undefined; label?: string; onZero?: () => void; labelClassName?: string }) {
  const [left, setLeft] = useState(seconds ?? 0);
  useEffect(() => {
    setLeft(seconds ?? 0);
    if (seconds == null) return;
    const start = performance.now();
    const id = setInterval(() => {
      const v = Math.max(0, Math.round(seconds - (performance.now() - start) / 1000));
      setLeft(v);
      if (v === 0) { clearInterval(id); onZero?.(); }
    }, 1000);
    return () => clearInterval(id);
  }, [seconds, onZero]);
  if (seconds == null) return null;
  return (
    <span className="tabular-nums" aria-label={`${label ?? "Tempo restante"}: ${formatCountdown(left)}`}>
      {label ? <span className={labelClassName}>{label} </span> : null}
      <strong>{formatCountdown(left)}</strong>
    </span>
  );
}
