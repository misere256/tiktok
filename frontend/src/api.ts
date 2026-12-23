import type { Aspect, Clip, ClipRequest, Job, Project, RemoteMode, RemotePairing, RemoteStatus, SearchPage, ShareConfig, ShareInfo, SystemInfo, VideoDetails } from "./types";

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (res.status === 401) {
    // Téléphone déconnecté depuis le PC : la page rechargée demande un nouveau code
    window.location.reload();
    return new Promise<T>(() => {});
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : (body.detail?.[0]?.msg ?? JSON.stringify(body.detail));
    } catch {
      /* corps non JSON */
    }
    throw new Error(detail || `Erreur ${res.status}`);
  }
  return res.json() as Promise<T>;
}

const json = (body: unknown) => JSON.stringify(body);

export type ClipFilter = { projectId?: number | null; unassigned?: boolean };

export const api = {
  projects: {
    list: () => request<Project[]>("/projects"),
    create: (title: string) => request<Project>("/projects", { method: "POST", body: json({ title }) }),
    update: (id: number, patch: Partial<Pick<Project, "title" | "status" | "notes">>) =>
      request<Project>(`/projects/${id}`, { method: "PATCH", body: json(patch) }),
    remove: (id: number) => request<{ ok: boolean }>(`/projects/${id}`, { method: "DELETE" }),
  },
  videos: {
    /** Une page de résultats ; `cursor` = `next_cursor` de la page précédente pour la suite */
    search: (q: string, cursor?: string | null, provider = "youtube") =>
      request<SearchPage>(
        `/videos/search?provider=${provider}&limit=24&q=${encodeURIComponent(q)}` +
          (cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""),
      ),
    previewUrl: (provider: string, id: string) => `/api/videos/${provider}/${encodeURIComponent(id)}/preview`,
    details: (provider: string, id: string) =>
      request<VideoDetails>(`/videos/${provider}/${encodeURIComponent(id)}`),
  },
  clips: {
    list: (f: ClipFilter = {}) => {
      const qs = f.unassigned ? "?unassigned=true" : f.projectId ? `?project_id=${f.projectId}` : "";
      return request<Clip[]>(`/clips${qs}`);
    },
    create: (body: ClipRequest) => request<Clip>("/clips", { method: "POST", body: json(body) }),
    createMany: (items: ClipRequest[]) => request<Clip[]>("/clips/batch", { method: "POST", body: json({ items }) }),
    update: (id: number, patch: { label?: string; project_id?: number; detach_project?: boolean }) =>
      request<Clip>(`/clips/${id}`, { method: "PATCH", body: json(patch) }),
    retry: (id: number) => request<Clip>(`/clips/${id}/retry`, { method: "POST" }),
    remove: (id: number) => request<{ ok: boolean }>(`/clips/${id}`, { method: "DELETE" }),
  },
  batch: {
    moments: (body: {
      videos: { provider: string; id: string; title: string }[];
      project_id: number | null;
      aspect: Aspect;
      max_moments: number;
    }) => request<Job>("/batch/moments", { method: "POST", body: json(body) }),
  },
  share: {
    config: () => request<ShareConfig>("/share/config"),
    create: (body: { clip_ids?: number[]; project_id?: number; montage_id?: number; host?: string }) =>
      request<ShareInfo>("/share", { method: "POST", body: json(body) }),
    status: (token: string) => request<{ expires_at: number; downloads: number }>(`/share/${token}`),
    revoke: (token: string) => request<{ ok: boolean }>(`/share/${token}`, { method: "DELETE" }),
  },
  remote: {
    status: () => request<RemoteStatus>("/remote"),
    setMode: (mode: RemoteMode) => request<RemoteStatus>("/remote", { method: "PUT", body: json({ mode }) }),
    pair: (host?: string) => request<RemotePairing>("/remote/pair", { method: "POST", body: json({ host: host ?? null }) }),
    revoke: (id: string) => request<RemoteStatus>(`/remote/devices/${id}`, { method: "DELETE" }),
    reset: () => request<RemoteStatus>("/remote/reset", { method: "POST" }),
  },
  system: {
    info: () => request<SystemInfo>("/system"),
    reveal: (clipId?: number) => request<{ ok: boolean }>("/system/reveal", { method: "POST", body: json({ clip_id: clipId ?? null }) }),
    revealMontage: (id: number) => request<{ ok: boolean }>("/system/reveal", { method: "POST", body: json({ montage_id: id }) }),
    airdrop: (body: { clip_ids?: number[]; project_id?: number }) =>
      request<{ ok: boolean; count: number }>("/system/airdrop", { method: "POST", body: json(body) }),
  },
  jobs: {
    active: () => request<Job[]>("/jobs?active=true"),
  },
};
