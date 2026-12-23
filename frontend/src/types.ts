export interface Project {
  id: number;
  title: string;
  status: string;
  notes: string;
  data: Record<string, unknown>;
  created_at: string;
  clip_count: number;
}

export interface VideoSummary {
  provider: string;
  id: string;
  url: string;
  title: string;
  channel: string;
  duration: number | null;
  thumbnail: string;
  view_count: number | null;
  upload_date: string | null;
}

export interface HeatPoint {
  start_time: number;
  end_time: number;
  value: number;
}

export interface Chapter {
  start_time: number;
  end_time: number;
  title: string;
}

export interface Moment {
  start: number;
  end: number;
  peak: number;
  score: number;
}

export interface SearchPage {
  items: VideoSummary[];
  next_cursor: string | null;
}

export interface VideoDetails extends VideoSummary {
  description: string;
  embeddable: boolean;
  chapters: Chapter[];
  heatmap: HeatPoint[];
  moments: Moment[];
}

export type Aspect = "original" | "9:16";
export type ClipStatus = "pending" | "processing" | "ready" | "error";

export interface Clip {
  id: number;
  project_id: number | null;
  provider: string;
  source_id: string;
  source_url: string;
  source_title: string;
  source_channel: string;
  start: number;
  end: number;
  aspect: Aspect;
  crop_x: number;
  label: string;
  tags: string[];
  origin: string;
  status: ClipStatus;
  error: string | null;
  file_url: string | null;
  thumb_url: string | null;
  job_id: number | null;
  created_at: string;
}

/** Ce qu'il faut pour enregistrer une vidéo sur le téléphone (extrait ou montage) */
export type Saveable = Pick<Clip, "id" | "status" | "file_url" | "label" | "source_title" | "start">;

export interface Job {
  id: number;
  kind: string;
  status: "queued" | "running" | "done" | "error" | "cancelled";
  progress: number;
  message: string;
  payload: Record<string, unknown>;
  result: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface ClipRequest {
  project_id: number | null;
  provider: string;
  source_id: string;
  source_url: string;
  source_title: string;
  source_channel: string;
  start: number;
  end: number;
  aspect: Aspect;
  crop_x: number;
  label: string;
  tags: string[];
  origin: string;
}

export interface Range {
  start: number;
  end: number;
}

export interface ShareConfig {
  lan_ip: string | null;
  port: number;
  ttl: number;
}

export interface ShareInfo {
  token: string;
  url: string;
  expires_at: number;
  ttl: number;
  title: string;
  files: { id: number; name: string; size: number; local_url: string | null }[];
  qr_svg: string;
}

export interface SystemInfo {
  desktop: boolean;
  platform: "windows" | "mac" | "linux" | "web";
  airdrop: boolean;
  media_dir: string | null;
  /** Page ouverte depuis un téléphone (accès à distance), pas sur le PC */
  remote: boolean;
}

export type RemoteMode = "off" | "lan" | "remote";

export interface RemoteStatus {
  mode: RemoteMode;
  state: "off" | "starting" | "online" | "reconnecting" | "error";
  stage: string;
  url: string | null;
  error: string | null;
  remote_available: boolean;
  lan_ip: string | null;
  devices: { id: string; name: string; created_at: number; last_seen: number }[];
}

export interface RemotePairing {
  url: string;
  base: string;
  code: string;
  expires_at: number;
  qr_svg: string;
}
