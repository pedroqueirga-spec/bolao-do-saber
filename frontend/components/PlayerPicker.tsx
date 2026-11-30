"use client";
import { useEffect, useId, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { PlayerT } from "@/lib/types";

type Resolve = { status: "ok" | "suggestions" | "not_found" | "too_short"; message: string;
  player: PlayerT | null; suggestions: PlayerT[] };

function PlayerLine({ p }: { p: PlayerT }) {
  return (
    <span className="flex items-center gap-3">
      {p.photo_url ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={p.photo_url} alt="" width={32} height={32} className="h-8 w-8 rounded-full object-cover" />
      ) : (
        <span aria-hidden className="flex h-8 w-8 items-center justify-center rounded-full bg-campo-100 text-sm font-bold text-campo-700">
          {p.name.slice(0, 1)}
        </span>
      )}
      <span>
        <span className="block font-semibold">{p.name}</span>
        <span className="block text-sm muted">{[p.team, p.position].filter(Boolean).join(" · ")}</span>
      </span>
    </span>
  );
}

/** Escolha de jogador: autocomplete (3+ letras) e "Você quis dizer…?". Sempre devolve o ID do jogador. */
export function PlayerPicker({ value, valueLabel, onChange, disabled, labelId }: {
  value: number | null; valueLabel?: string; onChange: (p: PlayerT | null) => void; disabled?: boolean; labelId?: string;
}) {
  const [text, setText] = useState("");
  const [options, setOptions] = useState<PlayerT[]>([]);
  const [active, setActive] = useState(-1);
  const [suggestions, setSuggestions] = useState<PlayerT[] | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [chosen, setChosen] = useState<string | null>(valueLabel ?? null);
  const listId = useId();
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => { setChosen(valueLabel ?? null); }, [valueLabel]);

  useEffect(() => {
    if (text.trim().length < 3) { setOptions([]); return; }
    const id = setTimeout(async () => {
      try {
        const r = await api<{ results: PlayerT[] }>(`/api/players/autocomplete?q=${encodeURIComponent(text.trim())}`);
        setOptions(r.results);
        setActive(-1);
      } catch { setOptions([]); }
    }, 250);
    return () => clearTimeout(id);
  }, [text]);

  const pick = (p: PlayerT) => {
    onChange(p);
    setChosen(`${p.name}${p.team ? ` (${p.team})` : ""}`);
    setText(""); setOptions([]); setSuggestions(null); setMessage(null);
  };

  const resolve = async () => {
    if (!text.trim()) return;
    setOptions([]);
    try {
      const r = await api<Resolve>("/api/players/resolve", { method: "POST", json: { text } });
      if (r.status === "ok" && r.player) return pick(r.player);
      setSuggestions(r.status === "suggestions" ? r.suggestions : null);
      setMessage(r.message);
    } catch (e) { setMessage((e as Error).message); }
  };

  const retype = () => {
    setSuggestions(null); setMessage(null); setText("");
    inputRef.current?.focus();
  };

  if (value && chosen && suggestions === null) {
    return (
      <div className="flex flex-wrap items-center gap-3">
        <span className="rounded-lg bg-campo-50 px-3 py-2 font-semibold text-campo-700 dark:bg-campo-700/30 dark:text-campo-100">{chosen}</span>
        {!disabled && <button type="button" className="btn-secondary" onClick={() => { onChange(null); setChosen(null); }}>Trocar jogador</button>}
      </div>
    );
  }

  return (
    <div className="relative">
      <div className="flex gap-2">
        <input ref={inputRef} className="input" type="text" value={text} disabled={disabled}
          role="combobox" aria-expanded={options.length > 0} aria-controls={listId} aria-autocomplete="list"
          aria-labelledby={labelId} aria-activedescendant={active >= 0 ? `${listId}-${active}` : undefined}
          placeholder="Digite o nome do jogador" autoComplete="off"
          onChange={(e) => { setText(e.target.value); setSuggestions(null); setMessage(null); }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, options.length - 1)); }
            else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, -1)); }
            else if (e.key === "Escape") setOptions([]);
            else if (e.key === "Enter") { e.preventDefault(); if (active >= 0 && options[active]) pick(options[active]); else resolve(); }
          }} />
        <button type="button" className="btn-secondary shrink-0" disabled={disabled || !text.trim()} onClick={resolve}>Confirmar</button>
      </div>
      {options.length > 0 && (
        <ul id={listId} role="listbox" className="card absolute z-10 mt-1 max-h-72 w-full overflow-auto p-1 shadow-lg">
          {options.map((p, i) => (
            <li key={p.id} id={`${listId}-${i}`} role="option" aria-selected={i === active}
              className={`cursor-pointer rounded-md px-2 py-1.5 ${i === active ? "bg-campo-50 dark:bg-white/10" : "hover:bg-campo-50 dark:hover:bg-white/10"}`}
              onMouseDown={(e) => { e.preventDefault(); pick(p); }}>
              <PlayerLine p={p} />
            </li>
          ))}
        </ul>
      )}
      {message && <p className="mt-2 text-sm font-semibold" role="status">{message}</p>}
      {suggestions && (
        <div className="mt-2 space-y-2" role="group" aria-label="Você quis dizer">
          {suggestions.map((p) => (
            <button key={p.id} type="button" className="btn-secondary w-full justify-start text-left" onClick={() => pick(p)}>
              <PlayerLine p={p} />
            </button>
          ))}
          <button type="button" className="btn w-full text-sm underline" onClick={retype}>Nenhum desses — digitar de novo</button>
        </div>
      )}
    </div>
  );
}
