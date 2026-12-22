import { useEffect, useRef, useState } from "react";
import { fmtTime, parseTime } from "../utils";

interface Props {
  value: number;
  onChange: (t: number) => void;
  title?: string;
}

/** Timecode éditable (m:ss.s). Entrée ou perte de focus pour valider, Échap pour annuler. */
export default function TimeInput({ value, onChange, title }: Props) {
  const [text, setText] = useState(fmtTime(value, true));
  const [editing, setEditing] = useState(false);
  const cancelled = useRef(false);

  useEffect(() => {
    if (!editing) setText(fmtTime(value, true));
  }, [value, editing]);

  const commit = () => {
    setEditing(false);
    const t = cancelled.current ? null : parseTime(text);
    cancelled.current = false;
    if (t == null) setText(fmtTime(value, true));
    else onChange(t);
  };

  return (
    <input
      className="time-input"
      title={title}
      value={text}
      onFocus={(e) => {
        setEditing(true);
        e.target.select();
      }}
      onChange={(e) => setText(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => {
        if (e.key === "Enter") (e.target as HTMLInputElement).blur();
        if (e.key === "Escape") {
          cancelled.current = true;
          (e.target as HTMLInputElement).blur();
        }
      }}
    />
  );
}
