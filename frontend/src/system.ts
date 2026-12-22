import { useEffect, useState } from "react";
import { api } from "./api";
import type { SystemInfo } from "./types";

const FALLBACK: SystemInfo = { desktop: false, platform: "web", airdrop: false, media_dir: null };
let cached: Promise<SystemInfo> | null = null;

/** Infos sur l'environnement : app installée (fonctions natives) ou version Docker/navigateur */
export function useSystem(): SystemInfo {
  const [info, setInfo] = useState<SystemInfo>(FALLBACK);
  useEffect(() => {
    cached ??= api.system.info().catch(() => FALLBACK);
    cached.then(setInfo);
  }, []);
  return info;
}
