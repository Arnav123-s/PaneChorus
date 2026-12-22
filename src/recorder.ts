/** Records until you stop talking, and gives back 16-bit sound at 16 kHz, which is what speech models want. */

const RATE = 16_000;
const LONGEST = 55_000;
const PAUSE = 900;
const NOBODY = 7_000;

/** Decides from the loudness when somebody began and stopped to speak, whatever the noise in the room. */
export class Ear {
  private floor = 0.004;
  private last = 0;
  spoke = false;

  /** Returns true once it is over. */
  hears(level: number, at: number): boolean {
    if (level > Math.max(0.012, this.floor * 3)) {
      this.spoke = true;
      this.last = at;
    } else {
      this.floor += (level - this.floor) * (level < this.floor ? 0.3 : 0.02);
    }
    return this.spoke ? at - this.last > PAUSE : at > NOBODY;
  }
}

export interface Recording {
  stop: () => void;
  /** Null if nobody said anything. */
  sound: Promise<Int16Array | null>;
}

export async function record(onLevel: (level: number) => void = () => {}): Promise<Recording> {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
  const context = new AudioContext({ sampleRate: RATE });
  const recorder = new MediaRecorder(stream);
  const parts: Blob[] = [];
  recorder.ondataavailable = (event) => parts.push(event.data);
  const analyser = context.createAnalyser();
  analyser.fftSize = 1024;
  context.createMediaStreamSource(stream).connect(analyser);
  const wave = new Float32Array(analyser.fftSize);
  const ear = new Ear();
  const begin = performance.now();
  const stop = () => recorder.state !== 'inactive' && recorder.stop();
  const timer = window.setInterval(() => {
    analyser.getFloatTimeDomainData(wave);
    const level = Math.sqrt(wave.reduce((sum, x) => sum + x * x, 0) / wave.length);
    onLevel(level);
    if (ear.hears(level, performance.now() - begin) || performance.now() - begin > LONGEST) stop();
  }, 50);

  const sound = new Promise<void>((done) => {
    recorder.onstop = () => done();
  }).then(async () => {
    window.clearInterval(timer);
    stream.getTracks().forEach((track) => track.stop()); // the light of the microphone goes out
    try {
      if (!ear.spoke) return null;
      const heard = (await context.decodeAudioData(await new Blob(parts, { type: recorder.mimeType }).arrayBuffer())).getChannelData(0);
      return Int16Array.from(heard, (x) => Math.max(-1, Math.min(1, x)) * 32767);
    } finally {
      void context.close();
    }
  });
  recorder.start();
  return { stop, sound };
}

export function base64(sound: Int16Array): string {
  const bytes = new Uint8Array(sound.buffer, sound.byteOffset, sound.byteLength);
  let text = '';
  for (let i = 0; i < bytes.length; i += 8192) text += String.fromCharCode(...bytes.subarray(i, i + 8192));
  return btoa(text);
}
