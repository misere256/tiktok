import { forwardRef, useEffect, useImperativeHandle, useRef } from "react";

/* eslint-disable @typescript-eslint/no-explicit-any */
declare global {
  interface Window {
    YT?: any;
    onYouTubeIframeAPIReady?: () => void;
  }
}

let apiPromise: Promise<any> | null = null;

function loadYouTubeApi(): Promise<any> {
  if (window.YT?.Player) return Promise.resolve(window.YT);
  if (!apiPromise) {
    apiPromise = new Promise((resolve) => {
      const prev = window.onYouTubeIframeAPIReady;
      window.onYouTubeIframeAPIReady = () => {
        prev?.();
        resolve(window.YT);
      };
      const s = document.createElement("script");
      s.src = "https://www.youtube.com/iframe_api";
      document.head.appendChild(s);
    });
  }
  return apiPromise;
}

export interface PlayerHandle {
  seek: (t: number, play?: boolean) => void;
  play: () => void;
  pause: () => void;
  toggle: () => void;
  getTime: () => number;
}

interface Props {
  videoId: string;
  /** Instant de la première lecture, en secondes */
  startAt?: number;
  onTime?: (t: number) => void;
  onPlayingChange?: (playing: boolean) => void;
  onError?: (code: number) => void;
}

/** Lecteur YouTube sans contrôles natifs : l'app fournit son propre transport. */
const YouTubePlayer = forwardRef<PlayerHandle, Props>(function YouTubePlayer(
  { videoId, startAt = 0, onTime, onPlayingChange, onError },
  ref,
) {
  const hostRef = useRef<HTMLDivElement>(null);
  const playerRef = useRef<any>(null);
  const playingRef = useRef(false);
  const startRef = useRef(startAt);
  startRef.current = startAt;
  const cb = useRef({ onTime, onPlayingChange, onError });
  cb.current = { onTime, onPlayingChange, onError };

  useImperativeHandle(ref, () => ({
    seek: (t, play = false) => {
      const p = playerRef.current;
      if (!p?.seekTo) return;
      p.seekTo(t, true);
      if (play) p.playVideo();
      cb.current.onTime?.(t);
    },
    play: () => playerRef.current?.playVideo?.(),
    pause: () => playerRef.current?.pauseVideo?.(),
    toggle: () => (playingRef.current ? playerRef.current?.pauseVideo?.() : playerRef.current?.playVideo?.()),
    getTime: () => playerRef.current?.getCurrentTime?.() ?? 0,
  }));

  useEffect(() => {
    let cancelled = false;
    let interval = 0;
    const host = hostRef.current;
    if (!host) return;
    const el = document.createElement("div");
    host.appendChild(el);

    loadYouTubeApi().then((YT) => {
      if (cancelled) return;
      playerRef.current = new YT.Player(el, {
        videoId,
        width: "100%",
        height: "100%",
        playerVars: { controls: 0, disablekb: 1, fs: 0, rel: 0, iv_load_policy: 3, playsinline: 1, modestbranding: 1, start: Math.floor(startRef.current) },
        events: {
          onStateChange: (e: { data: number; target: any }) => {
            // Masque les sous-titres automatiques (ils gênent le cadrage)
            try {
              e.target.unloadModule?.("captions");
            } catch {
              /* module absent */
            }
            const playing = e.data === 1 || e.data === 3;
            if (playing !== playingRef.current) {
              playingRef.current = playing;
              cb.current.onPlayingChange?.(playing);
            }
          },
          onError: (e: { data: number }) => cb.current.onError?.(e.data),
        },
      });
      interval = window.setInterval(() => {
        if (!playingRef.current) return;
        const t = playerRef.current?.getCurrentTime?.();
        if (typeof t === "number") cb.current.onTime?.(t);
      }, 100);
    });

    return () => {
      cancelled = true;
      window.clearInterval(interval);
      try {
        playerRef.current?.destroy?.();
      } catch {
        /* ignore */
      }
      playerRef.current = null;
      host.innerHTML = "";
    };
  }, [videoId]);

  return <div className="player" ref={hostRef} />;
});

export default YouTubePlayer;
