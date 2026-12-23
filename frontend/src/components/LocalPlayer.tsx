import { Loader2 } from "lucide-react";
import { forwardRef, useImperativeHandle, useRef, useState } from "react";
import type { PlayerHandle } from "./YouTubePlayer";

interface Props {
  src: string;
  /** Instant de départ, en secondes */
  startAt?: number;
  autoPlay?: boolean;
  onTime?: (t: number) => void;
  onPlayingChange?: (playing: boolean) => void;
  onError?: () => void;
}

/** Lecteur de l'app, utilisé quand YouTube interdit la lecture intégrée. Même interface que YouTubePlayer. */
const LocalPlayer = forwardRef<PlayerHandle, Props>(function LocalPlayer(
  { src, startAt = 0, autoPlay = false, onTime, onPlayingChange, onError },
  ref,
) {
  const el = useRef<HTMLVideoElement>(null);
  const first = useRef(startAt);
  const [loading, setLoading] = useState(true);
  const play = () => void el.current?.play().catch(() => onPlayingChange?.(false));

  useImperativeHandle(ref, () => ({
    seek: (t, start = false) => {
      const v = el.current;
      if (!v) return;
      if (v.readyState >= 1) v.currentTime = t;
      else first.current = t; // pas encore prêt : appliqué au chargement
      if (start) play();
      onTime?.(t);
    },
    play,
    pause: () => el.current?.pause(),
    toggle: () => (el.current?.paused ? play() : el.current?.pause()),
    getTime: () => (el.current && el.current.readyState >= 1 ? el.current.currentTime : first.current),
  }));

  // timeupdate n'arrive que 4 fois par seconde : pendant la lecture, on suit chaque image affichée
  const follow = () => {
    const v = el.current;
    if (!v || v.paused) return;
    onTime?.(v.currentTime);
    requestAnimationFrame(follow);
  };

  return (
    <div className="player">
      <video
        ref={el}
        src={src}
        playsInline
        preload="auto"
        onLoadedMetadata={(e) => {
          if (first.current > 0) e.currentTarget.currentTime = first.current;
          if (autoPlay) play();
        }}
        onCanPlay={() => setLoading(false)}
        onWaiting={() => setLoading(true)}
        onPlaying={() => {
          setLoading(false);
          follow();
        }}
        onPlay={() => onPlayingChange?.(true)}
        onPause={() => onPlayingChange?.(false)}
        onError={onError}
      />
      {loading && <Loader2 size={26} className="spin player-loading" />}
    </div>
  );
});

export default LocalPlayer;
