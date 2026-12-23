import { Copy, Loader2, Sparkles, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import Select from "../components/Select";
import { useApp } from "../context";
import { useSystem } from "../system";
import { studio } from "./api";
import { copyText, Notice } from "./ui";
import type { AiRequest, AiRun, AiStatus, AiTask, Style } from "./types";

interface Props {
  task: AiTask;
  title: string;
  placeholder: string;
  /** Précisions ajoutées à la demande (scène, montage, type de texte…) */
  extra?: Partial<AiRequest>;
  /** false : pas de choix du style (déjà fixé par la page) */
  pickStyle?: boolean;
  /** Avant l'envoi : enregistre ce qui est en cours dans la page */
  before?: () => Promise<unknown>;
  onDone: (run: AiRun) => void;
  children?: React.ReactNode;
}

/** Demande à Claude : exécutée ici avec une clé API, sinon copiée pour l'app Claude. Absent sur téléphone. */
export default function AskClaude(props: Props) {
  const { remote } = useSystem();
  return remote ? null : <Panel {...props} />;
}

function Panel({ task, title, placeholder, extra, pickStyle = true, before, onDone, children }: Props) {
  const { notify, activeProjectId } = useApp();
  const [status, setStatus] = useState<AiStatus | null>(null);
  const [styles, setStyles] = useState<Style[]>([]);
  const [styleId, setStyleId] = useState<number | null>(extra?.style_id ?? null);
  const [brief, setBrief] = useState("");
  const [run, setRun] = useState<AiRun | null>(null);
  const [starting, setStarting] = useState(false);
  const done = useRef(onDone);
  done.current = onDone;
  const busy = run?.status === "pending" || run?.status === "running";

  useEffect(() => {
    const load = () => studio.ai.status().then(setStatus).catch(() => {});
    void load();
    if (pickStyle) studio.styles.list().then(setStyles).catch(() => {});
    window.addEventListener("focus", load);
    return () => window.removeEventListener("focus", load);
  }, [pickStyle]);

  const runId = run?.id;
  useEffect(() => {
    if (!runId || !busy) return;
    let alive = true;
    const id = window.setInterval(async () => {
      const r = await studio.ai.run(runId).catch(() => null);
      if (!alive || !r) return;
      setRun(r);
      if (r.status !== "pending" && r.status !== "running") {
        alive = false;
        done.current(r); // même après un arrêt : ce qui est déjà créé est conservé
      }
    }, 1500);
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  }, [runId, busy]);

  const request = (): AiRequest => ({ project_id: activeProjectId, ...extra, task, brief, ...(pickStyle ? { style_id: styleId } : {}) });

  const go = async () => {
    setStarting(true);
    try {
      await before?.();
      if (status?.has_key) setRun(await studio.ai.start(request()));
      else {
        const { text } = await studio.ai.prompt(request());
        notify((await copyText(text)) ? "Demande copiée : colle-la dans l'app Claude" : "Copie impossible", "success");
      }
    } catch (e) {
      notify((e as Error).message, "error");
    }
    setStarting(false);
  };

  return (
    <section className="panel ask">
      <div className="panel-head"><span className="row"><Sparkles size={14} className="accent-ink" /> {title}</span></div>
      <div className="panel-body">
        {children}
        {pickStyle && styles.length > 0 && (
          <Select value={styleId} onChange={setStyleId} options={[{ value: null, label: "Sans style particulier" }, ...styles.map((s) => ({ value: s.id, label: s.name }))]} />
        )}
        <textarea rows={3} value={brief} maxLength={5000} placeholder={placeholder} onChange={(e) => setBrief(e.target.value)} />
        {busy ? (
          <button className="btn" onClick={() => run!.job_id && studio.cancelJob(run!.job_id).catch(() => {})}><Loader2 size={14} className="spin" /> Claude travaille… <Square size={11} /> Arrêter</button>
        ) : (
          <button className="btn primary" disabled={!status || starting} onClick={go}>
            {status?.has_key ? <><Sparkles size={14} /> Générer</> : <><Copy size={14} /> Copier la demande</>}
          </button>
        )}
        {status && !status.has_key && (
          <div className="hint">
            {status.claude_seen ? "À coller dans l'app Claude : le résultat arrive ici tout seul." : <>Claude n'est pas encore relié à Clipdeck. <a className="link" href="#/claude">Le relier</a></>}
          </div>
        )}
        {run?.status === "error" && <Notice kind="err">{run.error}</Notice>}
        {run?.status === "done" && <div className="ask-answer">{run.answer}<div className="hint">{run.cost.toFixed(3).replace(".", ",")} $</div></div>}
      </div>
    </section>
  );
}
