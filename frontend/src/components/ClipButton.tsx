import { useState } from "react";
import { Play, Square } from "lucide-react";
import { ApiError, getClip } from "../api";

let playing: { audio: HTMLAudioElement; stop: () => void } | null = null;

/** Play a short part of the class. Only one part plays at a time. */
export function ClipButton({ sessionId, start, end, label }: { sessionId: string; start: number; end: number; label: string }) {
  const [active, setActive] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const play = async () => {
    playing?.stop();
    setError(null);
    setActive(true);
    try {
      const from = Math.max(0, start);
      const url = URL.createObjectURL(new Blob([await getClip(sessionId, from, Math.min(Math.max(end, from + 0.5), from + 60))], { type: "audio/wav" }));
      const audio = new Audio(url);
      const stop = () => {
        audio.pause();
        URL.revokeObjectURL(url);
        setActive(false);
        if (playing?.audio === audio) playing = null;
      };
      playing = { audio, stop };
      audio.onended = stop;
      await audio.play();
    } catch (err) {
      setActive(false);
      setError(err instanceof ApiError ? err.message : "This part could not be played.");
    }
  };

  return (
    <span className="no-print inline-flex items-center gap-2">
      <button
        type="button"
        aria-label={active ? `Stop ${label}` : `Play ${label}`}
        className="grid h-7 w-7 place-items-center rounded-full border border-line bg-white text-accent"
        onClick={() => (active ? playing?.stop() : void play())}
      >
        {active ? <Square size={12} aria-hidden /> : <Play size={12} aria-hidden />}
      </button>
      {error ? <span className="text-xs text-danger">{error}</span> : null}
    </span>
  );
}
