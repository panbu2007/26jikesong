// The Web Audio graph downmixes the microphone to one channel before this processor.
class VoicePcmProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / 16000;
    this.remaining = this.ratio;
    this.sum = 0;
    this.frame = new Int16Array(320); // 20 ms at 16 kHz
    this.offset = 0;
    this.active = true;
    this.port.onmessage = () => { this.active = false; };
  }

  process(inputs) {
    if (!this.active) return false;
    const mono = inputs[0][0];
    if (!mono) return true;
    // Integrate each output sample across fractional input intervals, including block boundaries.
    for (const sample of mono) {
      let available = 1;
      while (available > 1e-8) {
        const weight = Math.min(available, this.remaining);
        this.sum += sample * weight;
        this.remaining -= weight;
        available -= weight;
        if (this.remaining < 1e-8) {
          const value = Math.max(-1, Math.min(1, this.sum / this.ratio));
          this.frame[this.offset++] = Math.round(value * (value < 0 ? 32768 : 32767));
          this.sum = 0;
          this.remaining = this.ratio;
          if (this.offset === this.frame.length) {
            this.port.postMessage(this.frame, [this.frame.buffer]);
            this.frame = new Int16Array(320);
            this.offset = 0;
          }
        }
      }
    }
    // Leave the output silent. The microphone is never played back through the speakers.
    return true;
  }
}

registerProcessor("voice-pcm", VoicePcmProcessor);
