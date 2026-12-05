import type { AmbientId, AudioCommand, Chime, Library, Profile, Snapshot, Spectrum, Track } from "../contracts";

type Voice = { gain: GainNode; stop: () => void; media?: HTMLAudioElement };
type Playing = { key: string; voice: Voice; began: number };

function ramp(param: AudioParam, target: number, now: number, duration: number) {
  if (typeof param.cancelAndHoldAtTime === "function") param.cancelAndHoldAtTime(now);
  else {
    const current = param.value;
    param.cancelScheduledValues(now);
    param.setValueAtTime(current, now);
  }
  param.linearRampToValueAtTime(target, now + Math.max(0.015, duration));
}

/** Local audio is unlocked by a user gesture. Music decks, ambient and audition share one analyser. */
export class WebAudioEngine {
  private ctx?: AudioContext;
  private master?: GainNode;
  private music?: GainNode;
  private analyser?: AnalyserNode;
  private active?: Playing;
  private pending?: Playing;
  private playbackRevision?: number;
  private rest?: { key: string; seconds: number };
  private ambient?: Voice;
  private ambientKey?: string;
  private audition?: Voice;
  private auditionTimeout = 0;
  private duck = 1;
  private listening = false;
  private feedback?: AbortController;
  private feedbackSounding = false;
  private quietMonitor?: AbortController;
  private conversation = false;
  private keepAliveOsc?: OscillatorNode;
  private keepAliveGain?: GainNode;
  private keepAliveTimer = 0;
  onFinished: (seconds: number) => void = () => {};
  onNotice: (text: string) => void = () => {};

  get enabled() {
    return this.ctx?.state === "running";
  }
  get sounding() {
    return !!(this.active || this.audition || this.ambient || this.feedbackSounding);
  }
  get buffering() {
    return !!this.pending;
  }
  synthFallback(track: Track) {
    return !this.pending && !!this.active?.key.endsWith("/" + track.url) && !this.active.voice.media;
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
      this.startBluetoothKeepAlive();
    }
    await this.ctx.resume();
  }

  /** Sub-audible 22Hz carrier bypassing analyser: keeps Bluetooth A2DP awake across 30-min idle windows without affecting spectrum. */
  private startBluetoothKeepAlive() {
    if (!this.ctx || this.keepAliveOsc) return;
    const osc = this.ctx.createOscillator();
    const gain = this.ctx.createGain();
    osc.type = "sine";
    osc.frequency.value = 22;
    gain.gain.value = 0.0006;
    osc.connect(gain).connect(this.ctx.destination);
    osc.start();
    this.keepAliveOsc = osc;
    this.keepAliveGain = gain;
    this.keepAliveTimer = window.setInterval(() => {
      if (!this.ctx || this.ctx.state !== "running" || this.sounding || !this.keepAliveGain) return;
      const now = this.ctx.currentTime;
      this.keepAliveGain.gain.cancelScheduledValues(now);
      this.keepAliveGain.gain.setValueAtTime(0.0006, now);
      this.keepAliveGain.gain.linearRampToValueAtTime(0.0025, now + 0.2);
      this.keepAliveGain.gain.linearRampToValueAtTime(0.0006, now + 0.45);
    }, 600_000);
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

  private synth(profile: Profile, bus: AudioNode, ended?: () => void, elapsed = 0): Voice {
    const ctx = this.ctx!;
    const voice = this.channel(bus);
    const filter = ctx.createBiquadFilter();
    filter.type = "lowpass";
    filter.frequency.value = profile.synth.cutoff_hz;
    filter.connect(voice.gain);
    const step = 30 / profile.synth.bpm;
    // Eight bars form a finite track, including when the entire catalog is synthesized.
    const end = ctx.currentTime + Math.max(0, 64 * step - elapsed);
    let completed = false;
    let beat = 0,
      next = ctx.currentTime + 0.015;
    const schedule = () => {
      if (ctx.state !== "running" || completed) return;
      if (ended && ctx.currentTime >= end) {
        completed = true;
        ended();
        return;
      }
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
    ready?: () => void,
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
        clearTimeout(timer);
        failed();
      }
    };
    const timer = window.setTimeout(fail, 12000);
    media.onplaying = () => {
      clearTimeout(timer);
      media.onplaying = null;
      ready?.();
    };
    media.onended = ended;
    media.onerror = fail;
    if (start > 0)
      media.onloadedmetadata = () => {
        media.currentTime = Math.min(start, media.duration || start);
      };
    if (track.url.startsWith("/audio/") || /^\/api\/netease\/stream\/[1-9]\d*$/.test(track.url)) {
      media.src = track.url;
      void media.play().catch(fail);
    } else {
      queueMicrotask(fail);
    }
    voice.media = media;
    voice.stop = () => {
      disposed = true;
      clearTimeout(timer);
      media.onended = media.onerror = media.onloadedmetadata = media.onplaying = null;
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
    if (!force && this.pending?.key === key) return;
    this.pending?.voice.stop();
    this.pending = undefined;
    if (!force && this.active?.key === key) return;
    const start = !force && this.rest?.key === key ? this.rest.seconds : 0;
    this.rest = undefined;
    let playing: Playing;
    const ended = () => {
      if (this.active === playing && !this.pending) this.onFinished(this.elapsed());
    };
    // Keep the outgoing deck audible during CDN resolution and initial buffering.
    const ready = () => {
      if (this.pending !== playing) return;
      this.retire(this.active?.voice, duration);
      this.active = playing;
      this.pending = undefined;
      playing.began = performance.now() - start * 1000;
      ramp(playing.voice.gain.gain, 1, this.ctx!.currentTime, duration);
    };
    const failed = () => {
      if (this.pending !== playing && this.active !== playing) return;
      const elapsed = voice.media?.currentTime || start;
      voice.stop();
      playing.voice = this.synth(profile, this.music!, ended, elapsed);
      if (this.pending === playing) ready();
      else {
        playing.began = performance.now() - elapsed * 1000;
        ramp(playing.voice.gain.gain, 1, this.ctx!.currentTime, 0.15);
      }
      this.onNotice("音源暂不可播放，已切换合成音色");
    };
    const voice = track
      ? this.file(track, this.music!, false, ended, failed, start, ready)
      : this.synth(profile, this.music!, ended, start);
    this.pending = playing = { key, voice, began: performance.now() };
    if (!track) ready();
  }

  elapsed() {
    if (this.pending) return this.pending.voice.media?.currentTime ?? 0;
    return (
      this.active?.voice.media?.currentTime ??
      (this.active ? (performance.now() - this.active.began) / 1000 : 0)
    );
  }

  private noise(layer: AmbientId): Voice {
    const ctx = this.ctx!,
      voice = this.channel(this.master!);
    const buffer = ctx.createBuffer(1, ctx.sampleRate * 3, ctx.sampleRate);
    const samples = buffer.getChannelData(0);
    let last = 0;
    let crackle = 0;
    for (let i = 0; i < samples.length; i++) {
      const white = Math.random() * 2 - 1;
      last = (last + 0.16 * white) / 1.02;
      if (layer === "campfire") {
        if (Math.random() < 7 / ctx.sampleRate) crackle = 0.35 + Math.random() * 0.5;
        samples[i] = last * 0.3 + white * crackle;
        crackle *= 0.995;
      } else samples[i] = last * 0.8;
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

  private setAmbient(id: AmbientId | null, library: Library) {
    const layer = library.ambient.find((item) => item.id === id);
    const track = layer?.tracks[0];
    const key = id ? (track?.url ?? id) : undefined;
    if (key === this.ambientKey) return;
    this.retire(this.ambient, 0.35);
    this.ambientKey = key;
    this.ambient = undefined;
    if (!id) return;
    const fallback = () => {
      if (this.ambient !== voice) return;
      voice.stop();
      this.ambient = this.noise(id);
      ramp(this.ambient.gain.gain, layer?.gain ?? 0.2, this.ctx!.currentTime, 0.25);
    };
    const voice = track ? this.file(track, this.master!, true, () => {}, fallback) : this.noise(id);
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
      this.mixMusic(1, 0.25);
    }
    if (this.playbackRevision !== state.playback_revision) {
      this.rest = undefined;
      this.playbackRevision = state.playback_revision;
    }
    if (state.playing && profile) this.deck(profile, state.current_track, 1.5);
    else if (this.active || this.pending) {
      if (profile) this.rest = { key: (this.pending ?? this.active)!.key, seconds: this.elapsed() };
      this.pending?.voice.stop();
      this.pending = undefined;
      this.retire(this.active?.voice, 0.25);
      this.active = undefined;
    }
    const muted = state.oled_state.privacy_lock || state.current_profile === "SILENCE";
    this.setAmbient(muted ? null : state.ambient_layer ?? (state.rain_enabled ? "rain" : null), library);
    this.monitorConversation(state.study_quiet_ducking && state.playing && !muted);
  }

  private mixMusic(ceiling = 1, duration = 0.2) {
    if (!this.ctx || !this.music) return;
    const gain = Math.min(ceiling, this.duck, this.audition ? 0.12 : 1,
      this.feedbackSounding || this.conversation || this.listening ? 0.2 : 1);
    ramp(this.music.gain, gain, this.ctx.currentTime, duration);
  }

  setListening(listening: boolean) {
    this.listening = listening;
    this.mixMusic(1, 0.25);
  }

  monitorSpeech(stream: MediaStream, sample: (rms: number) => void) {
    const ctx = this.ctx!;
    const input = ctx.createMediaStreamSource(stream);
    const meter = ctx.createAnalyser();
    meter.fftSize = 1024;
    input.connect(meter);
    const data = new Float32Array(meter.fftSize);
    const timer = window.setInterval(() => {
      meter.getFloatTimeDomainData(data);
      sample(Math.sqrt(data.reduce((sum, v) => sum + v * v, 0) / data.length));
    }, 50);
    return () => {
      clearInterval(timer);
      input.disconnect();
      meter.disconnect();
    };
  }

  private monitorConversation(enabled: boolean) {
    if (enabled === !!this.quietMonitor) return;
    this.quietMonitor?.abort();
    this.quietMonitor = undefined;
    this.conversation = false;
    this.mixMusic();
    if (!enabled) return;
    const monitor = new AbortController();
    this.quietMonitor = monitor;
    const listen = async () => {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true } });
      const stop = () => stream.getTracks().forEach((track) => track.stop());
      if (monitor.signal.aborted) return stop();
      let holdUntil = 0;
      const unmeter = this.monitorSpeech(stream, rms => {
        const now = performance.now();
        if (rms > 0.045) holdUntil = now + 550;
        if (this.conversation !== (now < holdUntil)) {
          this.conversation = now < holdUntil;
          this.mixMusic();
        }
      });
      monitor.signal.addEventListener("abort", () => {
        unmeter();
        stop();
      }, { once: true });
    };
    void listen().catch(() => {
      if (!monitor.signal.aborted) this.onNotice("交谈闪避需要麦克风权限");
    });
  }

  private chime(kind: Chime): AudioBuffer {
    const ctx = this.ctx!;
    const notes = kind === "focus_done" ? [523.25, 587.33, 659.25, 783.99, 880]
      : kind === "confirm" ? [523.25, 659.25] : [310, 245];
    const step = kind === "focus_done" ? 0.18 : 0.1;
    const tail = kind === "reject" ? 0.16 : kind === "confirm" ? 0.34 : 0.8;
    const buffer = ctx.createBuffer(1, Math.ceil(((notes.length - 1) * step + tail) * ctx.sampleRate), ctx.sampleRate);
    const samples = buffer.getChannelData(0);
    notes.forEach((frequency, index) => {
      const offset = Math.round(index * step * ctx.sampleRate);
      for (let i = 0; i < tail * ctx.sampleRate && offset + i < samples.length; i++) {
        const t = i / ctx.sampleRate;
        const phase = 2 * Math.PI * frequency * t;
        const env = Math.min(1, t / 0.008) * Math.exp(-6 * t / tail);
        samples[offset + i] += 0.23 * env * (Math.sin(phase) + 0.18 * Math.sin(2.01 * phase));
      }
    });
    return buffer;
  }

  private async speech(url: string, signal: AbortSignal) {
    const request = new AbortController();
    const abort = () => request.abort();
    signal.addEventListener("abort", abort, { once: true });
    const timeout = window.setTimeout(abort, 5000);
    try {
      const response = await fetch(url, { signal: request.signal });
      if (!response.ok || response.status === 204) return null;
      return await this.ctx!.decodeAudioData(await response.arrayBuffer());
    } catch {
      return null;
    } finally {
      clearTimeout(timeout);
      signal.removeEventListener("abort", abort);
    }
  }

  private async feedbackAudio(cmd: AudioCommand) {
    this.feedback?.abort();
    const controller = new AbortController();
    const { signal } = controller;
    this.feedback = controller;
    this.feedbackSounding = false;
    this.mixMusic();
    const play = (buffer: AudioBuffer) => new Promise<void>((resolve) => {
      if (signal.aborted) return resolve();
      this.feedbackSounding = true;
      this.mixMusic();
      const source = this.ctx!.createBufferSource();
      source.buffer = buffer;
      source.connect(this.master!);
      const stop = () => source.stop();
      signal.addEventListener("abort", stop, { once: true });
      source.onended = () => {
        signal.removeEventListener("abort", stop);
        source.disconnect();
        resolve();
      };
      source.start();
    });
    const kind = cmd.chime ?? "confirm";
    try {
      const speech = cmd.tts_url && kind !== "reject" ? this.speech(cmd.tts_url, signal) : null;
      if (kind === "focus_done") await play(this.chime(kind));
      const clip = await speech;
      if (!signal.aborted && (clip || kind !== "focus_done")) await play(clip ?? this.chime(kind));
    } finally {
      if (this.feedback === controller) {
        this.feedback = undefined;
        this.feedbackSounding = false;
        this.mixMusic();
      }
    }
  }

  command(cmd: AudioCommand, library: Library) {
    if (!this.enabled) return;
    if (cmd.command === "CROSSFADE_TO" && (this.active || this.pending)) {
      const profile = library.profiles.find((p) => p.id === cmd.profile);
      if (profile) this.deck(profile, cmd.track, cmd.duration_s, true);
    } else if (cmd.command === "PLAY_TTS_OR_CHIME") {
      void this.feedbackAudio(cmd);
    } else if (cmd.command === "SET_DUCKING" && cmd.gain != null) {
      this.mixMusic(cmd.gain, cmd.duration_s);
    }
    // Playback and persistent mixer settings are reconciled by the accompanying snapshot.
  }

  preview(profile: Profile, done: () => void) {
    this.stopPreview();
    this.audition = this.synth(profile, this.master!);
    this.mixMusic();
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
    this.mixMusic();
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
    clearInterval(this.keepAliveTimer);
    this.feedback?.abort();
    this.quietMonitor?.abort();
    this.active?.voice.stop();
    this.pending?.voice.stop();
    this.ambient?.stop();
    this.audition?.stop();
    this.keepAliveOsc?.stop();
    this.keepAliveOsc?.disconnect();
    this.keepAliveGain?.disconnect();
    void this.ctx?.close();
  }
}
