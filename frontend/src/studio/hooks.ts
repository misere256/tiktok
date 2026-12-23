import { useCallback, useEffect, useRef, useState } from "react";
import { JOBS_CHANGED } from "../components/JobsPanel";

/** Données rechargées à la fin de chaque tâche, au retour sur la fenêtre, et régulièrement tant que `busy` est vrai */
export function useData<T>(load: () => Promise<T>, busy: (data: T) => boolean = () => false) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const loader = useRef(load);
  loader.current = load;
  const last = useRef(0);
  const reload = useCallback(async () => {
    const n = ++last.current;
    try {
      const d = await loader.current();
      if (n === last.current) {
        setData(d);
        setError(null);
      }
    } catch (e) {
      if (n === last.current) setError((e as Error).message);
    }
  }, []);
  /** Remplace les données sans attendre ; une lecture partie avant, donc périmée, est ignorée */
  const replace = useCallback((next: T | ((old: T | null) => T | null)) => {
    last.current++;
    setData(next as T | null | ((old: T | null) => T | null));
  }, []);
  useEffect(() => {
    void reload();
    const refresh = () => void reload();
    window.addEventListener(JOBS_CHANGED, refresh);
    window.addEventListener("focus", refresh); // Claude a pu créer quelque chose entre-temps
    return () => {
      last.current++;
      window.removeEventListener(JOBS_CHANGED, refresh);
      window.removeEventListener("focus", refresh);
    };
  }, [reload]);
  const active = data != null && busy(data);
  useEffect(() => {
    if (!active) return;
    const id = window.setInterval(reload, 1500);
    return () => window.clearInterval(id);
  }, [active, reload]);
  return { data, error, reload, setData: replace };
}

export type SaveState = "idle" | "waiting" | "saving" | "error";

/** Enregistrement automatique : un seul envoi à la fois, toujours la dernière version, rien de perdu en quittant la page */
export function useAutosave<T extends object>(save: (patch: T) => Promise<unknown>, delay = 600) {
  const [state, setState] = useState<SaveState>("idle");
  const [error, setError] = useState<string | null>(null);
  const saver = useRef(save);
  saver.current = save;
  const pending = useRef<T | null>(null);
  const timer = useRef(0);
  const running = useRef<Promise<boolean> | null>(null);

  const flush = useCallback(async (): Promise<boolean> => {
    window.clearTimeout(timer.current);
    if (running.current) await running.current;
    const patch = pending.current;
    if (!patch) return true;
    pending.current = null;
    setState("saving");
    const p = saver.current(patch).then(
      () => {
        setError(null);
        setState(pending.current ? "waiting" : "idle");
        return true;
      },
      (e: Error) => {
        pending.current = { ...patch, ...(pending.current ?? {}) } as T; // refusé : réessayé avec la prochaine modification
        setError(e.message);
        setState("error");
        return false;
      },
    );
    running.current = p;
    const ok = await p;
    if (running.current === p) running.current = null;
    return ok;
  }, []);

  const push = useCallback(
    (patch: Partial<T>) => {
      pending.current = { ...(pending.current ?? {}), ...patch } as T;
      setState("waiting");
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => void flush(), delay);
    },
    [flush, delay],
  );
  /** Oublie ce qui n'est pas enregistré (élément supprimé, ou version extérieure reprise) */
  const drop = useCallback(() => {
    window.clearTimeout(timer.current);
    pending.current = null;
    setError(null);
    setState("idle");
  }, []);
  /** Vrai tant que la page a quelque chose que le serveur n'a pas. Fonction stable, utilisable dans un effet. */
  const dirty = useCallback(() => pending.current != null || running.current != null, []);

  useEffect(() => () => void flush(), [flush]);
  return { push, flush, drop, dirty, state, error };
}
