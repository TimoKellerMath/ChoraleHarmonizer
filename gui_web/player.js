/* Wiedergabe im Browser: eine schlichte Orgelstimme je Singstimme, ohne Klangdateien. */

const LEVELS = [0.20, 0.16, 0.17, 0.24];
const BREATH = 2;           // Pause zwischen zwei Durchgängen eines Ausschnitts, in Sechzehnteln
const PARTIALS = [0, 1, 0.45, 0.28, 0.14, 0.08, 0.05];

/* Stücke [[von, bis vor], ...], die nacheinander klingen, mit ihrem Beginn at in gespielten Stellen */
const inTurn = parts => parts.map(([from, to], i) => ({ from, to, at: parts.slice(0, i).reduce((sum, [a, b]) => sum + b - a, 0) }));

/* Nach außen gilt die Rasterstelle im Notenbild (now, seek), gerechnet wird in gespielten Stellen: Was zweimal klingt,
   hat zwei davon (position). */
export class Player {
  constructor() {
    this.notes = []; this.order = []; this.sounding = []; this.position = 0; this.playing = false; this.tempo = 80;
    this.muted = [false, false, false, false];
    this.onTick = () => {}; this.onState = () => {};
    this.voices = new Set();
    this.loop = null;           // { parts, turn }: ein Ausschnitt, der sich wiederholt (repeat)
  }

  setup() {
    if (this.context) return;
    this.context = new AudioContext();
    this.wave = this.context.createPeriodicWave(new Float32Array(PARTIALS.length), new Float32Array(PARTIALS));
    const out = this.context.createDynamicsCompressor();
    out.connect(this.context.destination);
    this.gains = LEVELS.map((level, voice) => {
      const gain = this.context.createGain();
      gain.gain.value = this.muted[voice] ? 0 : level;
      gain.connect(out);
      return gain;
    });
  }

  get stepSeconds() { return 15 / this.tempo; }
  get parts() { return this.loop ? this.loop.parts : this.order; }
  get length() { return this.parts.reduce((sum, { from, to }) => sum + to - from, 0); }

  /* So viele Stellen sind gespielt. */
  played() {
    if (!this.playing) return this.position;
    return Math.max(this.position, this.position + (this.context.currentTime - this.origin) / this.stepSeconds);
  }

  partAt(time) { return this.parts.findLast(({ at }) => at <= time) || { from: 0, to: 0, at: 0 }; }

  /* Die Rasterstelle, die klingt */
  now() {
    const { from, to, at } = this.partAt(this.played());
    return Math.min(from + this.played() - at, to);
  }

  /* Klingt sie schon zum zweiten Mal? */
  again() {
    const step = this.now(), part = this.partAt(this.played());
    return this.parts.some(({ from, to, at }) => at < part.at && from <= step && step < to);
  }

  /* Wann eine Rasterstelle zum ersten Mal klingt, in gespielten Stellen */
  timeOf(step) {
    const part = this.parts.find(({ from, to }) => from <= step && step < to);
    return part ? part.at + step - part.from : this.length;
  }

  /* Andere Fassung oder geänderte Melodie; die Wiedergabe läuft an derselben Stelle weiter. order: die Stücke in der
     Reihenfolge, in der sie klingen, wenn es nicht einfach durchgeht. */
  load(notes, total, order = [[0, total]]) {
    const step = this.now(), time = this.played(), before = [this.notes, this.order].map(part => JSON.stringify(part));
    this.notes = [...notes].sort((a, b) => a.step - b.step);
    this.order = inTurn(order);
    const [sameNotes, sameOrder] = [this.notes, this.order].map((part, i) => JSON.stringify(part) === before[i]);
    if (sameNotes && sameOrder) return;         // sonst schlüge der klingende Ton noch einmal an
    this.lay();
    this.go(this.loop || sameOrder ? time : this.timeOf(step));
  }

  /* Legt die Töne in der Reihenfolge zurecht, in der sie klingen. Über das Ende eines Stücks klingt keiner weiter. */
  lay() {
    this.sounding = this.parts.flatMap(({ from, to, at }) => this.notes.filter(({ step, len }) => step < to && step + len > from)
      .map(note => {
        const begin = Math.max(note.step, from);
        return { ...note, at: at + begin - from, len: Math.min(note.step + note.len, to) - begin };
      }));
  }

  go(time) { if (this.playing) this.restart(time); else this.position = Math.min(time, this.length); }

  restart(time) {
    this.silence();
    this.position = time;
    this.origin = this.context.currentTime + 0.05;
    this.next = this.sounding.findIndex(note => note.at + note.len > time);
    if (this.next < 0) this.next = this.sounding.length;
  }

  async play() {
    this.setup();
    if (!this.length) return;
    await this.context.resume();
    if (this.playing) return;
    if (this.position >= this.length - 0.01) this.position = 0;
    this.playing = true;
    this.restart(this.position);
    this.timer = setInterval(() => this.schedule(), 40);
    this.schedule();
    this.onState(true);
    const frame = () => {
      if (!this.playing) return;
      this.passEnd();
      if (!this.playing) return;
      this.onTick(this.now());
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  }

  /* Spielt die Rasterstellen from bis vor to immer wieder, bis jemand anhält oder an eine andere Stelle geht. Vor jedem
     neuen Durchgang ruft es turn() auf, das mit load eine andere Fassung einlegen kann. */
  repeat(from, to, turn) {
    this.pause();
    this.loop = { parts: inTurn([[from, to]]), turn };
    this.lay();
    this.position = 0;
    return this.play();
  }

  /* Hört auf, einen Ausschnitt zu wiederholen; von seiner Stelle geht es weiter. */
  leave() {
    if (!this.loop) return;
    const step = this.now();
    this.loop = null;
    this.lay();
    this.go(this.timeOf(step));
  }

  /* Am Ende hört die Wiedergabe auf, am Ende eines Ausschnitts beginnt er von vorn. */
  passEnd() {
    const over = this.played() - this.length;
    if (!this.loop) { if (over >= 0) this.stop(); return; }
    if (over < BREATH) return;
    this.loop.turn();
    this.restart(0);
  }

  pause() {
    this.leave();
    if (!this.playing) return;
    this.position = this.played();
    this.playing = false;
    clearInterval(this.timer);
    this.silence();
    this.onState(false);
  }

  stop() { this.pause(); this.position = 0; this.onTick(null); }

  /* Geht an eine Rasterstelle, in einem wiederholten Teil an ihren ersten Durchgang. */
  seek(step) {
    this.leave();
    this.go(this.timeOf(step));
    this.onTick(step);
  }

  setTempo(tempo) { const at = this.played(); this.tempo = tempo; if (this.playing) this.restart(at); }

  mute(voice, muted) {
    this.muted[voice] = muted;
    if (this.gains) this.gains[voice].gain.setTargetAtTime(muted ? 0 : LEVELS[voice], this.context.currentTime, 0.02);
  }

  schedule() {
    // Im Hintergrund ruft der Browser den Zeitgeber nur einmal in der Sekunde auf.
    const ahead = this.context.currentTime + (document.hidden ? 1.6 : 0.2);
    while (this.next < this.sounding.length) {
      const note = this.sounding[this.next], start = this.origin + (note.at - this.position) * this.stepSeconds;
      if (start > ahead) break;
      const end = start + note.len * this.stepSeconds;
      this.next++;
      if (end > this.context.currentTime + 0.05) this.tone(note.midi, note.voice, Math.max(start, this.origin), end, note.level);
    }
    if (document.hidden) this.passEnd();
  }

  tone(midi, voice, start, end, level = 1) {
    const oscillator = this.context.createOscillator(), envelope = this.context.createGain();
    oscillator.setPeriodicWave(this.wave);
    oscillator.frequency.value = 440 * 2 ** ((midi - 69) / 12);
    envelope.gain.setValueAtTime(0, start);
    envelope.gain.linearRampToValueAtTime(level, start + 0.025);
    envelope.gain.setTargetAtTime(0.75 * level, start + 0.03, 0.25);
    envelope.gain.setTargetAtTime(0, Math.max(start + 0.04, end - 0.05), 0.025);
    oscillator.connect(envelope).connect(this.gains[voice]);
    oscillator.start(start);
    oscillator.stop(end + 0.15);
    const entry = { oscillator, envelope };
    this.voices.add(entry);
    oscillator.onended = () => { this.voices.delete(entry); envelope.disconnect(); };
  }

  silence() {
    const now = this.context.currentTime;
    for (const { oscillator, envelope } of this.voices) {
      envelope.gain.cancelScheduledValues(now);
      envelope.gain.setTargetAtTime(0, now, 0.015);
      oscillator.stop(now + 0.1);
    }
    this.voices.clear();
  }

  /* Ein einzelner Ton beim Eingeben. */
  async preview(midi) {
    this.setup();
    await this.context.resume();
    if (!this.playing) this.tone(midi, 0, this.context.currentTime + 0.01, this.context.currentTime + 0.35);
  }
}
