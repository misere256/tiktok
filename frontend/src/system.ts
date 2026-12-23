import { useEffect, useState } from "react";
import { api } from "./api";
import type { SystemInfo } from "./types";

const FALLBACK: SystemInfo = { desktop: false, platform: "web", airdrop: false, media_dir: null, remote: false };
let cached: Promise<SystemInfo> | null = null;

/** Écran tactile sans souris */
export const isTouch = () => window.matchMedia("(pointer: coarse)").matches;

/** Même condition que la section « Petit écran » de styles.css */
const COMPACT = "(max-width: 760px), (max-height: 500px) and (pointer: coarse)";

/** Interface téléphone (portrait ou paysage) */
export function useCompact(): boolean {
  const [on, setOn] = useState(() => window.matchMedia(COMPACT).matches);
  useEffect(() => {
    const mq = window.matchMedia(COMPACT);
    const update = () => setOn(mq.matches);
    update();
    // addListener : seule forme connue de Safari avant la version 14
    if (mq.addEventListener) mq.addEventListener("change", update);
    else mq.addListener(update);
    return () => (mq.removeEventListener ? mq.removeEventListener("change", update) : mq.removeListener(update));
  }, []);
  return on;
}

/** Infos sur l'environnement : app installée (fonctions natives) ou version Docker/navigateur */
export function useSystem(): SystemInfo {
  const [info, setInfo] = useState<SystemInfo>(FALLBACK);
  useEffect(() => {
    cached ??= api.system.info().catch(() => FALLBACK);
    cached.then(setInfo);
  }, []);
  return info;
}
