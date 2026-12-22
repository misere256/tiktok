import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api } from "./api";
import Dialog, { type DialogRequest } from "./components/Dialog";
import { JOBS_CHANGED } from "./components/JobsPanel";
import Toasts, { type Toast } from "./components/Toasts";
import type { Project } from "./types";

interface AppState {
  projects: Project[];
  activeProjectId: number | null;
  setActiveProjectId: (id: number | null) => void;
  reloadProjects: () => Promise<void>;
  createProject: (title: string) => Promise<Project | null>;
  /** Ouvre une boîte de dialogue « nouveau projet » et renvoie le projet créé */
  newProjectDialog: () => Promise<Project | null>;
  notify: (text: string, kind?: Toast["kind"]) => void;
  confirm: (title: string, message?: string, danger?: boolean) => Promise<boolean>;
}

const Ctx = createContext<AppState | null>(null);
const ACTIVE_KEY = "clipdeck.activeProject";

export function AppProvider({ children }: { children: ReactNode }) {
  const [projects, setProjects] = useState<Project[]>([]);
  const [activeProjectId, setActive] = useState<number | null>(() => Number(localStorage.getItem(ACTIVE_KEY)) || null);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [dialog, setDialog] = useState<DialogRequest | null>(null);
  const toastId = useRef(0);

  const reloadProjects = useCallback(async () => {
    setProjects(await api.projects.list());
  }, []);

  // Recharge les projets au démarrage et à chaque fin de tâche (compteurs d'extraits)
  useEffect(() => {
    const reload = () => reloadProjects().catch(console.error);
    reload();
    window.addEventListener(JOBS_CHANGED, reload);
    return () => window.removeEventListener(JOBS_CHANGED, reload);
  }, [reloadProjects]);

  // Si le projet actif a été supprimé, on le désélectionne
  useEffect(() => {
    if (activeProjectId && projects.length && !projects.some((p) => p.id === activeProjectId)) setActive(null);
  }, [projects, activeProjectId]);

  const setActiveProjectId = useCallback((id: number | null) => {
    if (id) localStorage.setItem(ACTIVE_KEY, String(id));
    else localStorage.removeItem(ACTIVE_KEY);
    setActive(id);
  }, []);

  const notify = useCallback((text: string, kind: Toast["kind"] = "info") => {
    const id = ++toastId.current;
    setToasts((t) => [...t, { id, text, kind }]);
    window.setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 4500);
  }, []);

  const createProject = useCallback(
    async (title: string) => {
      if (!title.trim()) return null;
      const p = await api.projects.create(title.trim());
      await reloadProjects();
      return p;
    },
    [reloadProjects],
  );

  const newProjectDialog = useCallback(
    () =>
      new Promise<Project | null>((resolve) => {
        setDialog({
          kind: "prompt",
          title: "Nouveau projet",
          placeholder: "Nom du projet",
          confirmLabel: "Créer",
          onClose: async (value) => {
            setDialog(null);
            if (typeof value !== "string" || !value.trim()) return resolve(null);
            try {
              resolve(await createProject(value));
            } catch (e) {
              notify((e as Error).message, "error");
              resolve(null);
            }
          },
        });
      }),
    [createProject, notify],
  );

  const confirm = useCallback(
    (title: string, message?: string, danger = false) =>
      new Promise<boolean>((resolve) => {
        setDialog({
          kind: "confirm",
          title,
          message,
          danger,
          confirmLabel: danger ? "Supprimer" : "Confirmer",
          onClose: (value) => {
            setDialog(null);
            resolve(value === true);
          },
        });
      }),
    [],
  );

  const value = useMemo(
    () => ({ projects, activeProjectId, setActiveProjectId, reloadProjects, createProject, newProjectDialog, notify, confirm }),
    [projects, activeProjectId, setActiveProjectId, reloadProjects, createProject, newProjectDialog, notify, confirm],
  );

  return (
    <Ctx.Provider value={value}>
      {children}
      <Toasts toasts={toasts} onDismiss={(id) => setToasts((t) => t.filter((x) => x.id !== id))} />
      {dialog && <Dialog request={dialog} />}
    </Ctx.Provider>
  );
}

export function useApp(): AppState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useApp hors AppProvider");
  return v;
}
