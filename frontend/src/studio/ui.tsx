import { AlertTriangle, Check, Loader2, Upload } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useApp } from "../context";
import { useSystem } from "../system";
import { clamp } from "../utils";
import type { SaveState } from "./hooks";

export const STUDIO = [
  { id: "styles", label: "Styles" },
  { id: "texts", label: "Textes" },
  { id: "scenes", label: "Scènes 3D" },
  { id: "montages", label: "Montages" },
  { id: "claude", label: "Claude" },
];

/** Onglets du studio : visibles sur petit écran, où le menu n'a qu'une entrée « Studio » */
/** Sur petit écran, l'onglet ouvert peut être hors de la bande : on l'amène, sans faire bouger la page */
function showTab(a: HTMLAnchorElement | null) {
  const bar = a?.parentElement;
  if (a && bar) bar.scrollLeft = a.offsetLeft - bar.offsetLeft - (bar.clientWidth - a.offsetWidth) / 2;
}

export function StudioTabs({ active }: { active: string }) {
  const { remote } = useSystem();
  return (
    <nav className="studio-tabs" aria-label="Studio">
      {STUDIO.filter((s) => !remote || s.id !== "claude").map((s) => (
        <a key={s.id} href={`#/${s.id}`} className={s.id === active ? "active" : ""}
          ref={s.id === active ? showTab : undefined}>{s.label}</a>
      ))}
    </nav>
  );
}

export function SaveNote({ state, error }: { state: SaveState; error: string | null }) {
  if (state === "error") return <span className="save-note err" title={error ?? ""}><AlertTriangle size={13} /> Pas enregistré</span>;
  if (state === "idle") return <span className="save-note dim"><Check size={13} /> Enregistré</span>;
  return <span className="save-note dim"><Loader2 size={13} className="spin" /> Enregistrement…</span>;
}

export function Notice({ kind = "warn", children }: { kind?: "warn" | "err"; children: ReactNode }) {
  return <div className={`notice ${kind}`}><AlertTriangle size={14} /><div className="grow">{children}</div></div>;
}

export function Loading({ error }: { error: string | null }) {
  return <div className="empty">{error ? <strong>{error}</strong> : <Loader2 size={20} className="spin" />}</div>;
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return <label className="field"><span>{label}</span>{children}{hint && <small className="hint">{hint}</small>}</label>;
}

/** Nombre saisi librement, pris en compte quand il est valide */
export function Num({ value, onChange, min = 0, max = 1e6, step = 0.1, placeholder }: { value: number | null; onChange: (v: number | null) => void; min?: number; max?: number; step?: number; placeholder?: string }) {
  const [text, setText] = useState(value == null ? "" : String(value));
  const focused = useRef(false);
  useEffect(() => { if (!focused.current) setText(value == null ? "" : String(value)); }, [value]);
  return (
    <input
      type="number" inputMode="decimal" value={text} min={min} max={max} step={step} placeholder={placeholder}
      onFocus={() => (focused.current = true)}
      onChange={(e) => {
        setText(e.target.value);
        const v = Number(e.target.value);
        if (e.target.value === "") { if (placeholder != null) onChange(null); }
        else if (!isNaN(v) && v >= min && v <= max) onChange(v);
      }}
      onBlur={() => {
        focused.current = false;
        if (text !== "" && !isNaN(Number(text))) {
          const v = clamp(Number(text), min, max);
          if (v !== value) onChange(v);
          setText(String(v));
        } else setText(value == null ? "" : String(value));
      }}
    />
  );
}

export function Slider({ label, value, onChange, min, max, step = 0.05, format }: { label: string; value: number; onChange: (v: number) => void; min: number; max: number; step?: number; format?: (v: number) => string }) {
  return (
    <label className="field">
      <span className="slider-head">{label}<b className="mono">{format ? format(value) : value}</b></span>
      <input type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(Number(e.target.value))} />
    </label>
  );
}

export function ColorInput({ value, onChange, label }: { value: string; onChange: (v: string) => void; label?: string }) {
  return <input type="color" aria-label={label ?? "Couleur"} value={value} onChange={(e) => onChange(e.target.value)} />;
}

export function Segmented<V extends string>({ value, options, onChange }: { value: V; options: { value: V; label: string }[]; onChange: (v: V) => void }) {
  return (
    <div className="segmented">
      {options.map((o) => <button key={o.value} type="button" className={o.value === value ? "active" : ""} aria-pressed={o.value === value} onClick={() => onChange(o.value)}>{o.label}</button>)}
    </div>
  );
}

export function Toggle({ checked, onChange, children }: { checked: boolean; onChange: (v: boolean) => void; children: ReactNode }) {
  return <label className="toggle"><input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />{children}</label>;
}

/** Un élément par ligne, validé en quittant le champ */
export function Lines({ value, onChange, rows = 3, placeholder }: { value: string[]; onChange: (v: string[]) => void; rows?: number; placeholder?: string }) {
  const [text, setText] = useState(value.join("\n"));
  const focused = useRef(false);
  const joined = value.join("\n");
  useEffect(() => { if (!focused.current) setText(joined); }, [joined]);
  return (
    <textarea
      rows={rows} value={text} placeholder={placeholder} onFocus={() => (focused.current = true)}
      onChange={(e) => { setText(e.target.value); onChange(e.target.value.split("\n").map((x) => x.trim()).filter(Boolean)); }}
      onBlur={() => { focused.current = false; setText(joined); }}
    />
  );
}

export function UploadButton<R>({ accept, upload, onDone, children, className = "btn", multiple = false }: { accept: string; upload: (f: File) => Promise<R>; onDone: (r: R) => void; children: ReactNode; className?: string; multiple?: boolean }) {
  const { notify } = useApp();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const pick = async (files: File[]) => {
    setBusy(true);
    for (const f of files) {
      try {
        onDone(await upload(f));
      } catch (e) {
        notify(`${f.name} : ${(e as Error).message}`, "error");
      }
    }
    setBusy(false);
  };
  return (
    <>
      <input ref={input} type="file" accept={accept} multiple={multiple} hidden onChange={(e) => { const files = [...(e.target.files ?? [])]; e.target.value = ""; if (files.length) void pick(files); }} />
      <button type="button" className={className} disabled={busy} onClick={() => input.current?.click()}>
        {busy ? <Loader2 size={14} className="spin" /> : <Upload size={14} />} {busy ? "Envoi…" : children}
      </button>
    </>
  );
}

export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const t = document.createElement("textarea");
    t.value = text;
    t.style.cssText = "position:fixed;opacity:0";
    document.body.appendChild(t);
    t.select();
    const ok = document.execCommand("copy");
    t.remove();
    return ok;
  }
}
