import { Check, ChevronDown } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";

export type SelectValue = string | number | null;

export interface SelectOption<T extends SelectValue> {
  value: T;
  label: string;
  icon?: ReactNode;
  /** Option « action » (ex. « Nouveau projet… ») : affichée séparée, jamais marquée comme sélectionnée */
  action?: boolean;
}

interface Props<T extends SelectValue> {
  value: T;
  options: SelectOption<T>[];
  onChange: (value: T) => void;
  placeholder?: string;
  size?: "sm" | "md";
  className?: string;
  title?: string;
  /** Largeur minimale du menu (par défaut : largeur du déclencheur) */
  menuWidth?: number;
}

const MENU_MAX_H = 280;

/** Liste déroulante stylée (remplace le <select> natif). Menu en portail : jamais rogné par un parent. */
export default function Select<T extends SelectValue>({
  value,
  options,
  onChange,
  placeholder = "Choisir…",
  size = "md",
  className = "",
  title,
  menuWidth,
}: Props<T>) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [pos, setPos] = useState<{ left: number; top?: number; bottom?: number; width: number } | null>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);

  const current = options.find((o) => !o.action && o.value === value);
  const regular = options.filter((o) => !o.action);
  const actions = options.filter((o) => o.action);
  const ordered = [...regular, ...actions];

  const place = useCallback(() => {
    const r = triggerRef.current?.getBoundingClientRect();
    if (!r) return;
    const width = Math.max(r.width, menuWidth ?? 0);
    const left = Math.min(r.left, window.innerWidth - width - 8);
    const below = window.innerHeight - r.bottom;
    // Ouvre vers le haut s'il n'y a pas la place en dessous (ex. barre d'actions en bas d'écran)
    if (below < Math.min(MENU_MAX_H, ordered.length * 32 + 16) && r.top > below) {
      setPos({ left, bottom: window.innerHeight - r.top + 4, width });
    } else {
      setPos({ left, top: r.bottom + 4, width });
    }
  }, [menuWidth, ordered.length]);

  const openMenu = () => {
    setActive(Math.max(0, ordered.findIndex((o) => !o.action && o.value === value)));
    setOpen(true);
  };

  useLayoutEffect(() => {
    if (open) place();
  }, [open, place]);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      const t = e.target as Node;
      if (!triggerRef.current?.contains(t) && !menuRef.current?.contains(t)) setOpen(false);
    };
    const onScroll = (e: Event) => {
      if (!menuRef.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    window.addEventListener("scroll", onScroll, true);
    window.addEventListener("resize", place);
    return () => {
      document.removeEventListener("mousedown", onDown);
      window.removeEventListener("scroll", onScroll, true);
      window.removeEventListener("resize", place);
    };
  }, [open, place]);

  // Garde l'option active visible pendant la navigation au clavier
  useEffect(() => {
    if (open) menuRef.current?.querySelector<HTMLElement>(`[data-index="${active}"]`)?.scrollIntoView({ block: "nearest" });
  }, [active, open]);

  const choose = (o: SelectOption<T>) => {
    setOpen(false);
    triggerRef.current?.focus();
    if (o.action || o.value !== value) onChange(o.value);
  };

  const onKeyDown = (e: KeyboardEvent) => {
    if (!open) {
      if (["ArrowDown", "ArrowUp", "Enter", " "].includes(e.key)) {
        e.preventDefault();
        openMenu();
      }
      return;
    }
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      setOpen(false);
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((i) => Math.min(ordered.length - 1, i + 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((i) => Math.max(0, i - 1));
    } else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      const o = ordered[active];
      if (o) choose(o);
    } else if (e.key === "Tab") {
      setOpen(false);
    }
  };

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        title={title}
        className={`select-trigger ${size} ${open ? "open" : ""} ${className}`}
        onClick={() => (open ? setOpen(false) : openMenu())}
        onKeyDown={onKeyDown}
        aria-haspopup="listbox"
        aria-expanded={open}
      >
        {current?.icon}
        <span className={`grow ellipsis ${current ? "" : "dim"}`}>{current?.label ?? placeholder}</span>
        <ChevronDown size={14} className="select-chevron" />
      </button>
      {open &&
        pos &&
        createPortal(
          <div
            ref={menuRef}
            className="select-menu"
            role="listbox"
            style={{ left: pos.left, top: pos.top, bottom: pos.bottom, minWidth: pos.width, maxHeight: MENU_MAX_H }}
          >
            {ordered.map((o, i) => {
              const selected = !o.action && o.value === value;
              return (
                <div key={`${o.value}-${i}`}>
                  {o.action && i === regular.length && regular.length > 0 && <div className="select-sep" />}
                  <div
                    data-index={i}
                    role="option"
                    aria-selected={selected}
                    className={`select-option ${i === active ? "active" : ""} ${o.action ? "action" : ""}`}
                    onMouseEnter={() => setActive(i)}
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => choose(o)}
                  >
                    {o.icon}
                    <span className="grow ellipsis">{o.label}</span>
                    {selected && <Check size={14} className="select-check" />}
                  </div>
                </div>
              );
            })}
          </div>,
          document.body,
        )}
    </>
  );
}
