import { FolderKanban, Library, Scissors, Search } from "lucide-react";
import { useApp } from "../context";
import JobsPanel from "./JobsPanel";
import ProjectSelect from "./ProjectSelect";

const NAV = [
  { id: "search", label: "Recherche", Icon: Search, href: "#/search" },
  { id: "library", label: "Bibliothèque", Icon: Library, href: "#/library" },
  { id: "projects", label: "Projets", Icon: FolderKanban, href: "#/projects" },
];

export default function Sidebar({ section }: { section: string }) {
  const { activeProjectId, setActiveProjectId } = useApp();
  const active = section === "video" ? "search" : section;

  return (
    <aside className="sidebar">
      <div className="brand">
        <span className="brand-mark">
          <Scissors size={14} strokeWidth={2.5} />
        </span>
        Clipdeck
      </div>

      <nav className="nav">
        {NAV.map(({ id, label, Icon, href }) => (
          <a key={id} href={href} className={active === id ? "active" : ""}>
            <Icon size={16} />
            {label}
          </a>
        ))}
      </nav>

      <div className="sidebar-section">
        <div className="label">Projet actif</div>
        <ProjectSelect value={activeProjectId} onChange={setActiveProjectId} emptyLabel="Aucun" />
        <div className="hint">Les nouveaux extraits y sont rangés par défaut.</div>
      </div>

      <JobsPanel />
    </aside>
  );
}
