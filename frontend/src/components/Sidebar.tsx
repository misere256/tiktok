import { Box, Clapperboard, FileText, FolderKanban, Library, ListTodo, Scissors, Palette, Search, Smartphone, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import { useApp } from "../context";
import { useSystem } from "../system";
import type { RemoteMode } from "../types";
import JobsPanel from "./JobsPanel";
import ProjectSelect from "./ProjectSelect";
import RemoteDialog from "./RemoteDialog";

const NAV = [
  { id: "search", label: "Recherche", Icon: Search, href: "#/search" },
  { id: "library", label: "Bibliothèque", Icon: Library, href: "#/library" },
  { id: "projects", label: "Projets", Icon: FolderKanban, href: "#/projects" },
];

const STUDIO_NAV = [
  { id: "styles", label: "Styles", Icon: Palette },
  { id: "texts", label: "Textes", Icon: FileText },
  { id: "scenes", label: "Scènes 3D", Icon: Box },
  { id: "montages", label: "Montages", Icon: Clapperboard },
  { id: "claude", label: "Claude", Icon: Sparkles },
];

/** Colonne de gauche ; sur petit écran, devient une barre en bas avec un volet « Tâches » */
export default function Sidebar({ section }: { section: string }) {
  const { activeProjectId, setActiveProjectId } = useApp();
  const sys = useSystem();
  const active = section === "video" ? "search" : section;
  const [sheet, setSheet] = useState(false);
  const [running, setRunning] = useState(0);
  const [phone, setPhone] = useState(false);
  const [mode, setMode] = useState<RemoteMode>("off");

  useEffect(() => setSheet(false), [section]);
  useEffect(() => {
    if (!sys.remote && !phone) api.remote.status().then((s) => setMode(s.mode)).catch(() => {});
  }, [sys.remote, phone]);

  return (
    <>
      {sheet && <div className="sheet-backdrop" onClick={() => setSheet(false)} />}
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark">
            <Scissors size={14} strokeWidth={2.5} />
          </span>
          Clipdeck
        </div>

        <nav className="nav">
          {NAV.map(({ id, label, Icon, href }) => (
            <a key={id} href={href} className={active === id && !sheet ? "active" : ""} onClick={() => setSheet(false)}>
              <Icon size={16} />
              {label}
            </a>
          ))}
          <div className="nav-label">Studio</div>
          {STUDIO_NAV.map(({ id, label, Icon }) => (
            <a key={id} href={`#/${id}`} className={`nav-studio ${active === id && !sheet ? "active" : ""}`}>
              <Icon size={16} />
              {label}
            </a>
          ))}
          {/* Petit écran : une seule entrée, les pages du studio ont leurs onglets */}
          <a href="#/montages" className={`nav-studio-one ${STUDIO_NAV.some((s) => s.id === active) && !sheet ? "active" : ""}`} onClick={() => setSheet(false)}>
            <Sparkles size={16} />
            Studio
          </a>
          <button className={`nav-more ${sheet ? "active" : ""}`} aria-expanded={sheet} onClick={() => setSheet((s) => !s)}>
            <ListTodo size={16} />
            Tâches
            {running > 0 && <span className="count">{running}</span>}
          </button>
        </nav>

        <div className={`sidebar-extra ${sheet ? "open" : ""}`}>
          <div className="sidebar-section">
            <div className="label">Projet actif</div>
            <ProjectSelect value={activeProjectId} onChange={setActiveProjectId} emptyLabel="Aucun" />
            <div className="hint">Les nouveaux extraits y sont rangés par défaut.</div>
          </div>
          <JobsPanel onRunning={setRunning} />
          {!sys.remote && (
            <button className="phone-btn" onClick={() => setPhone(true)}>
              <Smartphone size={16} />
              <span className="grow">Téléphone</span>
              {mode !== "off" && <span className="phone-on">{mode === "lan" ? "Wi-Fi" : "Partout"}</span>}
            </button>
          )}
        </div>
      </aside>
      {phone && <RemoteDialog onClose={() => setPhone(false)} />}
    </>
  );
}
