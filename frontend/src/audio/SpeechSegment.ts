export type CaptureSource = "always" | "gaze" | "encoder" | "manual";

const SAMPLE_RATE = 16000;
const FRAME_MS = 20;
const ATTACK_FRAMES = 140 / FRAME_MS;
// At detection time keep both the lead-in before onset and the frames that confirmed speech.
const HISTORY_FRAMES = Math.ceil(350 / FRAME_MS) + ATTACK_FRAMES;

function encodeWav(frames: Int16Array[], samples: number) {
  const buffer = new ArrayBuffer(44 + samples * 2);
  const view = new DataView(buffer);
  const tag = (offset: number, value: string) => {
    for (let i = 0; i < value.length; i++) view.setUint8(offset + i, value.charCodeAt(i));
  };
  tag(0, "RIFF");
  view.setUint32(4, buffer.byteLength - 8, true);
  tag(8, "WAVE");
  tag(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true);
  view.setUint32(24, SAMPLE_RATE, true);
  view.setUint32(28, SAMPLE_RATE * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  tag(36, "data");
  view.setUint32(40, samples * 2, true);
  let offset = 44;
  for (const frame of frames) {
    for (const sample of frame) {
      view.setInt16(offset, sample, true);
      offset += 2;
    }
  }
  return new Blob([buffer], { type: "audio/wav" });
}

export class SpeechSegment {
  private history: Int16Array[] = [];
  private cursor = 0;
  private frames: Int16Array[] = [];
  private samples = 0;
  private attack = 0;
  private quiet = 0;
  private heard = false;
  private noise = 0.006;

  constructor(private source: CaptureSource) {}

  clear() {
    this.history.length = this.frames.length = 0;
    this.cursor = this.samples = this.attack = this.quiet = 0;
    this.heard = false;
  }

  push(frame: Int16Array, rms: number): "speech" | "end" | undefined {
    const voiced = rms >= (this.heard ? Math.max(0.012, this.noise * 1.8) : Math.max(0.019, this.noise * 2.8));
    if (!voiced && !this.heard) this.noise += 0.04 * (rms - this.noise);

    if (this.source === "always" && !this.heard) {
      this.history[this.cursor] = frame;
      this.cursor = (this.cursor + 1) % HISTORY_FRAMES;
      this.attack = voiced ? this.attack + 1 : 0;
      if (this.attack < ATTACK_FRAMES) return;
      this.heard = true;
      this.frames = this.history.slice(this.cursor).concat(this.history.slice(0, this.cursor));
      this.samples = this.frames.reduce((count, block) => count + block.length, 0);
      return "speech";
    }

    this.frames.push(frame);
    this.samples += frame.length;
    this.heard ||= voiced;
    this.quiet = voiced ? 0 : this.quiet + frame.length;
    if (this.samples >= SAMPLE_RATE * 15) return "end";
    if (this.source !== "manual" && this.quiet >= SAMPLE_RATE * (this.heard ? 0.9 : 4)) return "end";
  }

  takeWav() {
    const wav = this.samples > 0 && (this.heard || this.source === "manual")
      ? encodeWav(this.frames, this.samples) : undefined;
    this.clear();
    return wav;
  }
}
