import { AlarmSoundType } from '../types/clockenstein';

let sharedAudioCtx: AudioContext | null = null;

function getAudioContext(): AudioContext | null {
  if (typeof window === 'undefined') return null;
  const Ctx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!Ctx) return null;
  if (!sharedAudioCtx) {
    sharedAudioCtx = new Ctx();
  }
  if (sharedAudioCtx.state === 'suspended') {
    sharedAudioCtx.resume().catch(() => {});
  }
  return sharedAudioCtx;
}

export function playNotificationSound(sound: AlarmSoundType = 'chime'): void {
  const ctx = getAudioContext();
  if (!ctx) return;

  const now = ctx.currentTime;

  const playNote = (freq: number, startOffset: number, duration: number, type: OscillatorType, volume = 0.12) => {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, now + startOffset);
    gain.gain.setValueAtTime(0.0001, now + startOffset);
    gain.gain.exponentialRampToValueAtTime(volume, now + startOffset + 0.02);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + startOffset + duration);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now + startOffset);
    osc.stop(now + startOffset + duration + 0.02);
  };

  if (sound === 'chime') {
    playNote(523.25, 0, 0.35, 'sine', 0.14); // C5
    playNote(659.25, 0.16, 0.4, 'sine', 0.14); // E5
    playNote(783.99, 0.32, 0.55, 'sine', 0.12); // G5
  } else if (sound === 'bell') {
    playNote(880, 0, 0.45, 'triangle', 0.15);
    playNote(1318.5, 0.08, 0.5, 'sine', 0.1);
    playNote(880, 0.42, 0.55, 'triangle', 0.14);
  } else {
    playNote(620, 0, 0.18, 'square', 0.07);
    playNote(620, 0.24, 0.18, 'square', 0.07);
    playNote(780, 0.48, 0.28, 'square', 0.08);
  }
}
