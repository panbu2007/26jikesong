import type { AudioCommand, Library, Profile, Snapshot, Spectrum, Track } from "../contracts";

type Voice = { gain: GainNode; stop: () => void; media?: HTMLAudioElement };
type Playing = { key: string; voice: Voice; began: number };

function ramp(param: AudioParam, target: number, now: number, duration: number) {
  param.cancelAndHoldAtTime(now);
  param.linearRampToValueAtTime(target, now + Math.max(0.015, duration));
}

/** Local audio is unlocked by a user gesture. Music decks, ambient and audition share one analyser. */
export class WebAudioEngine {
  private ctx?: AudioContext;
  private master?: GainNode;
  private music?: GainNode;
  private analyser?: AnalyserNode;
  private active?: Playing;
  private rest?: { key: string; seconds: number };
  private ambient?: Voice;
  private ambientKey?: string;
  private audition?: Voice;
  private auditionTimeout = 0;
  private duck = 1;
  onFinished: (seconds: number) => void = () => {};
  onNotice: (text: string) => void = () => {};

  get enabled() {
    return this.ctx?.state === "running";
  }
  get sounding() {
    return !!(this.active || this.audition || this.ambient);
  }

  async unlock() {
    if (!this.ctx) {
      this.ctx = new AudioContext();
      this.master = this.ctx.createGain();
      this.music = this.ctx.createGain();
      this.analyser = this.ctx.createAnalyser();
      this.analyser.fftSize = 1024;
      this.analyser.smoothingTimeConstant = 0.75;
      this.master.gain.value = 0.38;
      this.music.connect(this.master);
      this.master.connect(this.analyser).connect(this.ctx.destination);
    }
    await this.ctx.resume();
  }

  private channel(bus: AudioNode): Voice {
    const gain = this.ctx!.createGain();
    gain.gain.value = 0;
    gain.connect(bus);
    return { gain, stop: () => gain.disconnect() };
  }

  private retire(voice: Voice | undefined, duration = 0.05) {
    if (!voice) return;
    ramp(voice.gain.gain, 0, this.ctx!.currentTime, duration);
    window.setTimeout(() => voice.stop(), duration * 1000 + 40);
  }

  private synth(profile: Profile, bus: AudioNode): Voice {
    const ctx = this.ctx!;
    const voice = this.channel(bus);
    const filter = ctx.createBiquadFilter();
    filter.type = "lowpass";
    filter.frequency.value = profile.synth.cutoff_hz;
    filter.connect(voice.gain);
    const step = 30 / profile.synth.bpm;
    let beat = 0,
      next = ctx.currentTime + 0.015;
    const schedule = () => {
      if (ctx.state !== "running") return;
      next = Math.max(next, ctx.currentTime);
      while (next < ctx.currentTime + 0.18) {
        const osc = ctx.createOscillator(),
          env = ctx.createGain();
        const semitone = profile.synth.notes[beat % profile.synth.notes.length];
        osc.type = profile.synth.waveform;
        osc.frequency.value = profile.synth.root_hz * 2 ** (semitone / 12);
        env.gain.setValueAtTime(0.001, next);
        env.gain.exponentialRampToValueAtTime(0.12 + profile.energy * 0.1, next + 0.016);
        env.gain.exponentialRampToValueAtTime(0.001, next + step * 1.45);
        osc.connect(env).connect(filter);
        osc.onended = () => {
          osc.disconnect();
          env.disconnect();
        };
        osc.start(next);
        osc.stop(next + step * 1.5);
        next += step;
        beat++;
      }
    };
    schedule();
    const timer = window.setInterval(schedule, 90);
    voice.stop = () => {
      clearInterval(timer);
      filter.disconnect();
      voice.gain.disconnect();
    };
    return voice;
  }

  private file(
    track: Track,
    bus: AudioNode,
    loop: boolean,
    ended: () => void,
    failed: () => void,
    start = 0,
  ): Voice {
    const ctx = this.ctx!,
      voice = this.channel(bus);
    const media = new Audio();
    media.crossOrigin = "anonymous";
    media.loop = loop;
    const source = ctx.createMediaElementSource(media);
    source.connect(voice.gain);
    let disposed = false,
      reported = false;
    const fail = () => {
      if (!disposed && !reported) {
        reported = true;
        failed();
      }
    };
    media.onended = ended;
    media.onerror = fail;
    if (start > 0)
      media.onloadedmetadata = () => {
        media.currentTime = Math.min(start, media.duration || start);
      };
    media.src = track.url;
    void media.play().catch(fail);
    voice.media = media;
    voice.stop = () => {
      disposed = true;
      media.onended = media.onerror = media.onloadedmetadata = null;
      media.pause();
      media.removeAttribute("src");
      media.load();
      source.disconnect();
      voice.gain.disconnect();
    };
    return voice;
  }

  private deck(profile: Profile, track: Track | null, duration: number, force = false) {
    const key = profile.id + "/" + (track?.url ?? "synth");
    if (!force && this.active?.key === key) return;
    const start = !force && this.rest?.key === key ? this.rest.seconds : 0;
    this.rest = undefined;
    const previous = this.active;
    this.retire(previous?.voice, duration);
    const ended = () => {
      if (this.active?.voice === voice) this.onFinished(this.elapsed());
    };
    const failed = () => {
      if (this.active?.voice !== voice) return;
      voice.stop();
      const fallback = this.synth(profile, this.music!);
      this.active.voice = fallback;
      ramp(fallback.gain.gain, 1, this.ctx!.currentTime, 0.15);
      this.onNotice("文件暂不可播放，已切换合成音色");
    };
    const voice = track
      ? this.file(track, this.music!, false, ended, failed, start)
      : this.synth(profile, this.music!);
    this.active = { key, voice, began: performance.now() - start * 1000 };
    ramp(voice.gain.gain, 1, this.ctx!.currentTime, duration);
  }

  elapsed() {
    return (
      this.active?.voice.media?.currentTime ??
      (this.active ? (performance.now() - this.active.began) / 1000 : 0)
    );
  }

  private noise(): Voice {
    const ctx = this.ctx!,
      voice = this.channel(this.master!);
    const buffer = ctx.createBuffer(1, ctx.sampleRate * 3, ctx.sampleRate);
    const samples = buffer.getChannelData(0);
    let last = 0;
    for (let i = 0; i < samples.length; i++) {
      last = (last + 0.16 * (Math.random() * 2 - 1)) / 1.02;
      samples[i] = last * 0.8;
    }
    const source = ctx.createBufferSource();
    source.buffer = buffer;
    source.loop = true;
    source.connect(voice.gain);
    source.start();
    voice.stop = () => {
      source.stop();
      source.disconnect();
      voice.gain.disconnect();
    };
    return voice;
  }

  private rain(enabled: boolean, library: Library) {
    const layer = library.ambient.find((item) => item.id === "rain");
    const track = layer?.tracks[0];
    const key = enabled ? (track?.url ?? "noise") : undefined;
    if (key === this.ambientKey) return;
    this.retire(this.ambient, 0.35);
    this.ambientKey = key;
    this.ambient = undefined;
    if (!enabled) return;
    const fallback = () => {
      if (this.ambient !== voice) return;
      voice.stop();
      this.ambient = this.noise();
      ramp(this.ambient.gain.gain, layer?.gain ?? 0.2, this.ctx!.currentTime, 0.25);
    };
    const voice = track ? this.file(track, this.master!, true, () => {}, fallback) : this.noise();
    this.ambient = voice;
    ramp(voice.gain.gain, layer?.gain ?? 0.2, this.ctx!.currentTime, 0.35);
  }

  sync(state: Snapshot, library: Library) {
    if (!this.enabled) return;
    const profile = library.profiles.find((p) => p.id === state.current_profile);
    const now = this.ctx!.currentTime,
      volume = state.esp32.vol * 0.006;
    if (Math.abs(this.master!.gain.value - volume) > 0.002)
      this.master!.gain.setTargetAtTime(volume, now, 0.04);
    const duck = state.gaze_active ? 0.2 : 1;
    if (this.duck !== duck) {
      this.duck = duck;
      ramp(this.music!.gain, this.audition ? 0.12 : duck, now, 0.25);
    }
    if (state.playing && profile) this.deck(profile, state.current_track, 1.5);
    else if (this.active) {
      this.rest = { key: this.active.key, seconds: this.elapsed() };
      this.retire(this.active.voice);
      this.active = undefined;
    }
    this.rain(state.rain_enabled && !state.oled_state.privacy_lock, library);
  }

  command(cmd: AudioCommand, library: Library) {
    if (!this.enabled) return;
    if (cmd.command === "CROSSFADE_TO" && this.active) {
      const profile = library.profiles.find((p) => p.id === cmd.profile);
      if (profile) this.deck(profile, cmd.track, cmd.duration_s, true);
    } else if (cmd.command === "PLAY_TTS_OR_CHIME") {
      const ctx = this.ctx!,
        osc = ctx.createOscillator(),
        gain = ctx.createGain();
      osc.frequency.setValueAtTime(523.25, ctx.currentTime);
      osc.frequency.setValueAtTime(659.25, ctx.currentTime + 0.18);
      gain.gain.setValueAtTime(0.18, ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.6);
      osc.connect(gain).connect(this.master!);
      osc.onended = () => {
        osc.disconnect();
        gain.disconnect();
      };
      osc.start();
      osc.stop(ctx.currentTime + 0.6);
    }
    // Pause, resume, ducking, ambient and queue are reconciled by the accompanying snapshot.
  }

  preview(profile: Profile, done: () => void) {
    this.stopPreview();
    this.audition = this.synth(profile, this.master!);
    ramp(this.music!.gain, 0.12, this.ctx!.currentTime, 0.12);
    ramp(this.audition.gain.gain, 1, this.ctx!.currentTime, 0.08);
    this.auditionTimeout = window.setTimeout(() => {
      this.stopPreview();
      done();
    }, 6000);
  }

  stopPreview() {
    clearTimeout(this.auditionTimeout);
    if (!this.audition) return;
    this.retire(this.audition);
    this.audition = undefined;
    ramp(this.music!.gain, this.duck, this.ctx!.currentTime, 0.15);
  }

  spectrum(): Spectrum {
    const levels: Spectrum = [0, 0, 0, 0, 0, 0];
    if (!this.analyser || !this.ctx) return levels;
    const bins = new Uint8Array(this.analyser.frequencyBinCount);
    this.analyser.getByteFrequencyData(bins);
    const edges = [35, 120, 300, 700, 1600, 4000, 16000];
    const hz = this.ctx.sampleRate / this.analyser.fftSize;
    for (let i = 0; i < 6; i++) {
      let peak = 0;
      for (
        let k = Math.floor(edges[i] / hz);
        k < Math.min(bins.length, Math.ceil(edges[i + 1] / hz));
        k++
      ) {
        peak = Math.max(peak, bins[k]);
      }
      levels[i] = Math.round((peak * 100) / 255);
    }
    return levels;
  }

  dispose() {
    clearTimeout(this.auditionTimeout);
    this.active?.voice.stop();
    this.ambient?.stop();
    this.audition?.stop();
    void this.ctx?.close();
  }
}
