import { FolderOpen, Plus } from "lucide-react";
import { useApp } from "../context";
import Select, { type SelectOption } from "./Select";

interface Props {
  value: number | null;
  onChange: (id: number | null) => void;
  emptyLabel?: string;
  size?: "sm" | "md";
  className?: string;
}

const NEW = -1;

/** Sélecteur de projet avec création à la volée */
export default function ProjectSelect({ value, onChange, emptyLabel = "Aucun projet", size, className }: Props) {
  const { projects, newProjectDialog } = useApp();

  const options: SelectOption<number | null>[] = [
    { value: null, label: emptyLabel },
    ...projects.map((p) => ({ value: p.id, label: p.title, icon: <FolderOpen size={14} className="dim" /> })),
    { value: NEW, label: "Nouveau projet…", icon: <Plus size={14} />, action: true },
  ];

  const handle = async (v: number | null) => {
    if (v === NEW) {
      const p = await newProjectDialog();
      if (p) onChange(p.id);
      return;
    }
    onChange(v);
  };

  return <Select value={value} options={options} onChange={handle} size={size} className={className} menuWidth={220} />;
}
