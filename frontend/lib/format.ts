export function formatCountdown(totalSeconds: number): string {
  if (totalSeconds <= 0) return "encerrado";
  const d = Math.floor(totalSeconds / 86400);
  const h = Math.floor((totalSeconds % 86400) / 3600);
  const m = Math.floor((totalSeconds % 3600) / 60);
  const s = Math.floor(totalSeconds % 60);
  if (d > 0) return `${d}d ${h}h ${m}min`;
  if (h > 0) return `${h}h ${m}min`;
  return `${m}min ${String(s).padStart(2, "0")}s`;
}

export const APP_NAME = process.env.NEXT_PUBLIC_APP_NAME || "Bolão do Saber — Quiz do Brasileirão";
