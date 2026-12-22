import { useEffect, useRef, useState, type FormEvent } from "react";

export interface DialogRequest {
  kind: "prompt" | "confirm";
  title: string;
  message?: string;
  placeholder?: string;
  confirmLabel?: string;
  danger?: boolean;
  onClose: (value: string | boolean | null) => void;
}

export default function Dialog({ request }: { request: DialogRequest }) {
  const [value, setValue] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
  const confirmRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    (request.kind === "prompt" ? inputRef.current : confirmRef.current)?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && request.onClose(null);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [request]);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    request.onClose(request.kind === "prompt" ? value : true);
  };

  return (
    <div className="dialog-backdrop" onMouseDown={(e) => e.target === e.currentTarget && request.onClose(null)}>
      <form className="dialog" onSubmit={submit}>
        <div className="dialog-title">{request.title}</div>
        {request.message && <p className="dialog-message">{request.message}</p>}
        {request.kind === "prompt" && (
          <input ref={inputRef} value={value} placeholder={request.placeholder} onChange={(e) => setValue(e.target.value)} />
        )}
        <div className="dialog-actions">
          <button type="button" className="btn ghost" onClick={() => request.onClose(null)}>
            Annuler
          </button>
          <button
            ref={confirmRef}
            className={`btn ${request.danger ? "danger-solid" : "primary"}`}
            disabled={request.kind === "prompt" && !value.trim()}
          >
            {request.confirmLabel ?? "OK"}
          </button>
        </div>
      </form>
    </div>
  );
}
