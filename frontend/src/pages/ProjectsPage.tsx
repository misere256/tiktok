import { FolderKanban, Pin, Plus, Smartphone, Trash2 } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { api } from "../api";
import Select from "../components/Select";
import ShareDialog, { type ShareTarget } from "../components/ShareDialog";
import { useApp } from "../context";
import type { Project } from "../types";
import { fmtDate, PROJECT_STATUSES } from "../utils";

export default function ProjectsPage() {
  const { projects, createProject, reloadProjects, activeProjectId, setActiveProjectId, notify, confirm } = useApp();
  const [title, setTitle] = useState("");
  const [shareTarget, setShareTarget] = useState<ShareTarget | null>(null);

  useEffect(() => {
    reloadProjects().catch(console.error);
  }, [reloadProjects]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const p = await createProject(title);
    if (p) {
      setTitle("");
      notify(`Projet « ${p.title} » créé`, "success");
    }
  };

  const update = async (p: Project, patch: Partial<Pick<Project, "title" | "status">>) => {
    try {
      await api.projects.update(p.id, patch);
      await reloadProjects();
    } catch (e) {
      notify((e as Error).message, "error");
    }
  };

  const remove = async (p: Project) => {
    if (!(await confirm(`Supprimer « ${p.title} » ?`, "Ses extraits restent dans la bibliothèque, sans projet.", true))) return;
    await api.projects.remove(p.id);
    if (activeProjectId === p.id) setActiveProjectId(null);
    await reloadProjects();
  };

  return (
    <div className="page" style={{ maxWidth: 1000 }}>
      <div className="page-head">
        <h1>Projets</h1>
        <div className="spacer" />
        <form className="row" onSubmit={submit}>
          <input style={{ width: 280 }} placeholder="Nom du nouveau projet" value={title} onChange={(e) => setTitle(e.target.value)} />
          <button className="btn primary" disabled={!title.trim()}>
            <Plus size={14} /> Créer
          </button>
        </form>
      </div>

      {!projects.length ? (
        <div className="empty">
          <FolderKanban size={28} />
          <strong>Aucun projet</strong>
          <span>Un projet regroupe les extraits d'une vidéo à monter.</span>
        </div>
      ) : (
        <table className="table">
          <thead>
            <tr>
              <th>Nom</th>
              <th style={{ width: 160 }}>Statut</th>
              <th style={{ width: 110 }}>Extraits</th>
              <th style={{ width: 120 }}>Créé le</th>
              <th style={{ width: 80 }} />
            </tr>
          </thead>
          <tbody>
            {projects.map((p) => (
              <tr key={p.id}>
                <td>
                  <div className="row">
                    <input
                      className="inline-input"
                      defaultValue={p.title}
                      onBlur={(e) => {
                        const v = e.target.value.trim();
                        if (v && v !== p.title) update(p, { title: v });
                      }}
                      onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
                    />
                    {activeProjectId === p.id && <span className="badge accent">Actif</span>}
                  </div>
                </td>
                <td>
                  <Select<string>
                    size="sm"
                    className="status-select"
                    value={p.status}
                    onChange={(v) => update(p, { status: v })}
                    options={PROJECT_STATUSES.map((s) => ({
                      value: s.value,
                      label: s.label,
                      icon: <span className={`status-dot s-${s.value}`} />,
                    }))}
                  />
                </td>
                <td>
                  <a className="btn ghost sm" href={`#/library?project=${p.id}`}>
                    {p.clip_count} extrait{p.clip_count > 1 ? "s" : ""}
                  </a>
                </td>
                <td className="dim">{fmtDate(p.created_at)}</td>
                <td>
                  <div className="row" style={{ gap: 2, justifyContent: "flex-end" }}>
                    <button
                      className="icon-btn"
                      title="Envoyer les extraits du projet sur mobile"
                      disabled={!p.clip_count}
                      onClick={() => setShareTarget({ projectId: p.id })}
                    >
                      <Smartphone size={15} />
                    </button>
                    <button
                      className="icon-btn"
                      title={activeProjectId === p.id ? "Projet actif" : "Définir comme projet actif"}
                      onClick={() => setActiveProjectId(activeProjectId === p.id ? null : p.id)}
                      style={activeProjectId === p.id ? { color: "var(--accent)" } : undefined}
                    >
                      <Pin size={15} />
                    </button>
                    <button className="icon-btn danger" title="Supprimer" onClick={() => remove(p)}>
                      <Trash2 size={15} />
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {shareTarget && <ShareDialog target={shareTarget} onClose={() => setShareTarget(null)} />}
    </div>
  );
}
