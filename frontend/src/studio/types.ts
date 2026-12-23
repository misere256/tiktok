import type { StoredScene } from "../scene/spec";

export interface Beat { name: string; seconds: number; role: string }
export interface Sheet {
  summary: string; audience: string; hook: string; voice: string; vocabulary: string[]; structure: Beat[]; rhythm: string; average_shot: number | null;
  palette: string[]; visual: string; captions: string; sound: string; strengths: string[]; avoid: string[];
}
export interface Style { id: number; name: string; sheet: Partial<Sheet>; example_count: number; updated_at: string }
export interface Example {
  id: number; style_id: number; url: string; title: string; author: string; duration: number | null; transcript: string;
  analysis: { shots?: number; average_shot?: number; palette?: string[]; [k: string]: unknown };
  sheet_url: string | null; status: "pending" | "processing" | "ready" | "error"; error: string | null; job_id: number | null;
}
export type StyleDetails = Style & { examples: Example[] };
export type TextKind = "script" | "lyrics" | "hook" | "caption";
export interface TextItem { id: number; project_id: number | null; style_id: number | null; kind: TextKind; title: string; body: string; status: "draft" | "approved"; origin: string; updated_at: string }
export interface OriginalityReport { ok: boolean; score: number; matches: { source: string; kind: string; excerpt: string }[] }
export interface Asset { id: number; kind: "audio" | "image" | "video" | "model"; name: string; file_url: string; duration: number | null }

export interface Template { id: string; name: string; description: string; spec: StoredScene }
export interface SceneItem { id: number; name: string; project_id: number | null; style_id: number | null; spec: StoredScene; origin: string; updated_at: string; thumb_url?: string | null; warnings?: string[] }
export type Engine = "eevee" | "cycles" | "web";
export type Quality = "draft" | "final";
export interface RenderItem {
  id: number; scene_id: number | null; name: string; engine: Engine; quality: Quality;
  status: "pending" | "recording" | "processing" | "ready" | "error" | "cancelled"; error: string | null;
  file_url: string | null; thumb_url: string | null; duration: number | null; seconds: number | null; job_id: number | null;
  output: { width: number; height: number; fps: number; frames: number }; created_at: string;
}
export type SceneDetails = SceneItem & { renders: RenderItem[]; warnings: string[] };

export interface Segment {
  source: "clip" | "render" | "asset"; id: number; start: number; end: number | null; duration: number | null; speed: number;
  fit: "cover" | "contain" | "blur"; crop_x: number; volume: number; effect: "none" | "fade" | "flash";
}
export interface Cue { start: number; end: number; text: string }
export interface CaptionStyle { font: "Anton" | "BebasNeue" | "Montserrat-ExtraBold"; size: number; color: string; highlight: string; outline: number; position: number; uppercase: boolean; pop: boolean }
export interface MontageSpec {
  fps: number; segments: Segment[];
  music: { asset_id: number; volume: number; start: number; duck: boolean } | null;
  voice: { asset_id: number; volume: number; at: number } | null;
  captions: { style: CaptionStyle; cues: Cue[] };
}
export interface MontageItem {
  id: number; project_id: number | null; style_id: number | null; title: string; spec: MontageSpec; origin: string;
  status: "draft" | "pending" | "processing" | "ready" | "error" | "cancelled"; quality: Quality | null; error: string | null;
  file_url: string | null; thumb_url: string | null; up_to_date: boolean; job_id: number | null;
  review: "todo" | "approved" | "published"; caption: string; published_url: string; stats: Record<string, number | null>; updated_at: string;
}
export type MontageDetails = MontageItem & { duration: number; problems: string[]; timeline: ({ at: number; duration: number; loops: boolean } | null)[] };

export type AiTask = "style" | "texts" | "scene" | "montage";
export interface AiRequest { task: AiTask; brief: string; style_id?: number | null; project_id?: number | null; scene_id?: number; montage_id?: number; kind?: TextKind; count?: number }
export interface AiRun {
  id: number; task: AiTask; model: string; status: "pending" | "running" | "done" | "error" | "cancelled"; answer: string; error: string | null;
  created_items: { kind: string; id: number; name?: string }[]; cost: number; input_tokens: number; output_tokens: number; job_id: number | null; created_at: string;
}
export interface AiStatus {
  has_key: boolean; key_hint: string | null; model: string; models: { id: string; label: string; hint: string }[]; cap: number; spent: number;
  claude_seen: number | null; skills: { topic: string; name: string; label: string; description: string }[]; tools: number;
}
export interface BlenderStatus { path: string | null; version: string | null; ok: boolean; custom: boolean; error: string | null }
