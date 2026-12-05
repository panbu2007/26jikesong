import { useEffect, useRef } from "react";
import type { Oled } from "../contracts";
import { bitmapTitle, loadDisplayFont } from "./BitmapTitle";
import { decodeTaffy, frameAt, loadTaffyFrames, taffyClips } from "./TaffyFrames";

const INK = "#d7f9d5",
  BLACK = "#0a110e";

function draw(
  ctx: CanvasRenderingContext2D,
  state: Oled,
  t: number,
  age: number,
  strip: HTMLCanvasElement | undefined,
  labelAge: number,
) {
  ctx.fillStyle = BLACK;
  ctx.fillRect(0, 0, 128, 64);
  const rect = (x: number, y: number, w: number, h: number, color = INK) => {
    ctx.fillStyle = color;
    ctx.fillRect(Math.round(x), Math.round(y), Math.round(w), Math.round(h));
  };
  const blink = t % 4200 > 4040;
  const confused = state.one_shot_anim === "confused" && age < 750;
  const laugh = state.one_shot_anim === "laugh" && age < 650;
  const drift = confused ? 3 * Math.sin(age / 35) : 1.5 * Math.sin(t / 1400);
  for (let i = 0; i < 2; i++) {
    const wink = i === 0 && state.one_shot_anim === "wink" && age < 620;
    const curious = state.mood === "CURIOUS";
    const tired = state.mood === "TIRED";
    const frozen = state.mood === "FROZEN";
    const h = blink || wink ? 3 : frozen ? 9 : tired ? 12 : curious && i === 1 ? 24 : 20;
    const x = 25 + i * 46 + drift + (curious ? 5 : 0);
    const y =
      23 -
      h / 2 +
      (laugh ? 2 * Math.sin(age / 38) : Math.sin(t / 890)) +
      (tired ? 3 : 0) -
      (curious && i === 1 ? 2 : 0);
    rect(x + 3, y, 23, h);
    rect(x, y + Math.min(3, h / 2), 29, Math.max(1, h - 5));
    if (state.mood === "HAPPY" && !blink && !wink) {
      rect(x + 4, y + h - 3, 21, 4, BLACK);
      rect(x + 7, y + h - 6, 15, 5, BLACK);
    }
    if (tired) rect(x + (i ? 1 : 14), y, 14, 2, BLACK);
  }
  if (state.rain_overlay) {
    for (let i = 0; i < 11; i++) rect((5 + i * 29) % 128, (t / 25 + i * 13) % 42, 1, 3);
  }
  if (state.privacy_lock) {
    rect(55, 12, 18, 19, BLACK);
    rect(59, 14, 10, 9);
    rect(61, 16, 6, 6, BLACK);
    rect(56, 20, 16, 10);
    rect(63, 23, 2, 4, BLACK);
  }
  rect(1, 45, 87 * (state.focus_progress ?? state.vol / 100), 1);
  if (state.focus_progress != null) rect(0, 0, 128 * state.focus_progress, 1);
  if (state.oled_cue === "FOCUS_TIMER") {
    rect(2, 3, 8, 1);
    rect(2, 10, 8, 1);
    rect(3, 4, 1, 6);
    rect(8, 4, 1, 6);
    rect(5, 6, 2, 2);
  }
  const text = state.toast || state.title || "灵犀声场";
  ctx.font = '12px "Microsoft YaHei", sans-serif';
  const width = strip?.width ?? Math.ceil(ctx.measureText(text).width),
    travel = Math.max(0, width - 88);
  const offset = travel
    ? Math.min(travel, Math.max(0, (Math.floor(labelAge / 78) % (travel + 22)) - 11))
    : 0;
  ctx.save();
  ctx.beginPath();
  ctx.rect(0, 48, 88, 16);
  ctx.clip();
  if (strip) ctx.drawImage(strip, -offset, 48);
  else {
    ctx.fillStyle = INK;
    ctx.fillText(text, 1 - offset, 61);
  }
  ctx.restore();
  state.spectrum.forEach((value, i) => {
    const h = 1 + value * 0.19;
    rect(93 + i * 6, 64 - h, 4, h);
  });
  if (strip) return;
  // Keep the fallback system font monochrome while the local bitmap font loads.
  const buffer = ctx.getImageData(0, 48, 88, 16);
  for (let i = 0; i < buffer.data.length; i += 4) {
    const on = buffer.data[i + 1] >= 100;
    buffer.data[i] = on ? 215 : 10;
    buffer.data[i + 1] = on ? 249 : 17;
    buffer.data[i + 2] = on ? 213 : 14;
  }
  ctx.putImageData(buffer, 0, 48);
}

export default function OledPreview({ state, revision }: { state: Oled; revision: number }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const current = useRef(state);
  const started = useRef(0);
  const faceStarted = useRef(0);
  useEffect(() => {
    if (state.taffy_elapsed_ms != null || current.current.taffy !== state.taffy) {
      faceStarted.current = performance.now() - (state.taffy_elapsed_ms ?? 0);
    }
    current.current = state;
  }, [state]);
  useEffect(() => {
    started.current = performance.now();
  }, [revision]);
  useEffect(() => {
    const ctx = canvas.current?.getContext("2d", { alpha: false, willReadFrequently: true });
    if (!ctx) return;
    ctx.imageSmoothingEnabled = false;
    let last = -100,
      handle = 0,
      labelAge = 0,
      label = "";
    let font: DataView | undefined, strip: HTMLCanvasElement | undefined;
    const image = ctx.createImageData(128, 64);
    let frames: Uint8Array | undefined, lastFrame = -1, retry = 0, mounted = true;
    const load = () => void loadTaffyFrames().then(bytes => { frames = bytes; }).catch(() => {
      if (mounted) retry = window.setTimeout(load, 2000);
    });
    load();
    void loadDisplayFont()
      .then((data) => {
        font = data;
      })
      .catch(() => {});
    const render = (time: number) => {
      const face = current.current.taffy;
      const clip = face && face !== "none" ? taffyClips.get(face) : undefined;
      if (clip && frames) {
        const index = frameAt(clip, time - faceStarted.current);
        if (index !== lastFrame) {
          decodeTaffy(frames, index, image);
          ctx.putImageData(image, 0, 0);
          lastFrame = index;
        }
      } else if (lastFrame !== -1 || time - last >= 40) {
        lastFrame = -1;
        const text = current.current.toast || current.current.title || "灵犀声场";
        if (label !== text || (font && !strip)) {
          labelAge = time;
          label = text;
          strip = font ? bitmapTitle(font, text) : undefined;
        }
        draw(ctx, current.current, time, time - started.current, strip, time - labelAge);
        last = time;
      }
      handle = requestAnimationFrame(render);
    };
    handle = requestAnimationFrame(render);
    return () => {
      mounted = false;
      clearTimeout(retry);
      cancelAnimationFrame(handle);
    };
  }, []);
  return (
    <div className="oled-housing">
      <i className="screw tl" />
      <i className="screw tr" />
      <i className="screw bl" />
      <i className="screw br" />
      <canvas
        ref={canvas}
        width="128"
        height="64"
        aria-label={"OLED 镜像 · " + (state.taffy && state.taffy !== "none" ? taffyClips.get(state.taffy)?.label : state.mood) + " · " + state.title}
      />
    </div>
  );
}
