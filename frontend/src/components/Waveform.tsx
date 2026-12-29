import { useEffect, useRef } from "react";

export function Waveform({ analyser, active }: { analyser: AnalyserNode | null; active: boolean }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    let frame = 0;
    const data = analyser ? new Uint8Array(analyser.frequencyBinCount) : null;

    const draw = () => {
      const width = canvas.width;
      const height = canvas.height;
      ctx.clearRect(0, 0, width, height);
      ctx.fillStyle = "#f7f8fc";
      ctx.fillRect(0, 0, width, height);
      ctx.strokeStyle = active ? "#3157d5" : "#c5cedb";
      ctx.lineWidth = 2;
      ctx.beginPath();
      if (analyser && data && active) {
        analyser.getByteTimeDomainData(data);
        for (let i = 0; i < data.length; i += 1) {
          const x = (i / (data.length - 1)) * width;
          const y = (data[i] / 255) * height;
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
      } else {
        ctx.moveTo(0, height / 2);
        ctx.lineTo(width, height / 2);
      }
      ctx.stroke();
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, [analyser, active]);

  return (
    <canvas
      ref={canvasRef}
      width={960}
      height={120}
      className="h-28 w-full rounded-xl border border-line bg-[#f7f8fc]"
      aria-label="Live audio level"
    />
  );
}
