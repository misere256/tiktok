import { AlertCircle, CheckCircle2, Info, X } from "lucide-react";

export interface Toast {
  id: number;
  text: string;
  kind: "info" | "success" | "error";
}

const ICONS = { info: Info, success: CheckCircle2, error: AlertCircle };

export default function Toasts({ toasts, onDismiss }: { toasts: Toast[]; onDismiss: (id: number) => void }) {
  return (
    <div className="toasts">
      {toasts.map((t) => {
        const Icon = ICONS[t.kind];
        return (
          <div key={t.id} className={`toast toast-${t.kind}`}>
            <Icon size={16} />
            <span className="grow">{t.text}</span>
            <button className="icon-btn" onClick={() => onDismiss(t.id)} aria-label="Fermer">
              <X size={14} />
            </button>
          </div>
        );
      })}
    </div>
  );
}
