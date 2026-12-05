import catalog from "../../../firmware_esp32/taffy_catalog.py?raw";
import framesUrl from "../../../firmware_esp32/taffy_frames.bin?url";
import type { TaffyExpression } from "../contracts";

const WIDTH = 128, HEIGHT = 64, FRAME_BYTES = WIDTH * HEIGHT / 8;
const INK = [215, 249, 213, 255], BLACK = [10, 17, 14, 255];

interface Clip {
  label: string;
  first: number;
  holds: number[];
  period: number;
}

// Read the board's (name, label, (dwell_ms, ...)) rows in their packed file order.
export const taffyClips = new Map<Exclude<TaffyExpression, "none">, Clip>();
let frameCount = 0;
for (const row of catalog.matchAll(/\(\s*"([a-z_]+)",\s*"([^"]+)",\s*\(([\d,\s]+)\)\s*\)/g)) {
  const holds = row[3].split(",").map(Number);
  if (holds.length !== 16 || holds.some(ms => ms <= 0)) throw Error("塔菲帧时长无效");
  taffyClips.set(row[1] as Exclude<TaffyExpression, "none">, {
    label: row[2], first: frameCount, holds, period: holds.reduce((sum, ms) => sum + ms, 0),
  });
  frameCount += holds.length;
}
if (taffyClips.size !== 13) throw Error("塔菲表情目录不完整");

let source: Promise<Uint8Array> | undefined;
export function loadTaffyFrames() {
  source ??= fetch(framesUrl).then(async response => {
    if (!response.ok) throw Error("塔菲帧包加载失败");
    const bytes = new Uint8Array(await response.arrayBuffer());
    if (bytes.length !== frameCount * FRAME_BYTES) throw Error("塔菲帧包长度错误");
    return bytes;
  }).catch(error => {
    source = undefined;
    throw error;
  });
  return source;
}

export function frameAt(clip: Clip, elapsedMs: number) {
  let phase = Math.max(0, elapsedMs) % clip.period;
  for (let i = 0; i < clip.holds.length; i++) {
    if (phase < clip.holds[i]) return clip.first + i;
    phase -= clip.holds[i];
  }
  return clip.first;
}

export function decodeTaffy(bytes: Uint8Array, frame: number, image: ImageData) {
  const base = frame * FRAME_BYTES;
  for (let y = 0; y < HEIGHT; y++) {
    const page = base + (y >> 3) * WIDTH, bit = 1 << (y & 7);
    for (let x = 0; x < WIDTH; x++) {
      image.data.set(bytes[page + x] & bit ? INK : BLACK, (y * WIDTH + x) * 4);
    }
  }
}
