export function Alert({ kind = "info", children }: { kind?: "info" | "error" | "success" | "warn"; children: React.ReactNode }) {
  const styles = {
    info: "border-sky-300 bg-sky-50 text-sky-900 dark:bg-sky-950 dark:text-sky-100 dark:border-sky-800",
    error: "border-red-300 bg-red-50 text-red-900 dark:bg-red-950 dark:text-red-100 dark:border-red-800",
    success: "border-campo-500 bg-campo-50 text-campo-700 dark:bg-campo-700/30 dark:text-campo-100",
    warn: "border-amber-300 bg-amber-50 text-amber-900 dark:bg-amber-950 dark:text-amber-100 dark:border-amber-800",
  }[kind];
  return (
    <div role={kind === "error" ? "alert" : "status"} aria-live="polite" className={`rounded-lg border px-4 py-3 text-sm ${styles}`}>
      {children}
    </div>
  );
}
