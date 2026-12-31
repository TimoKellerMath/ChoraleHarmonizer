/* Was alle Teile der Seite brauchen: Anfragen an gui.py, Zeitangaben, die Wiedergabe. */

import { Player } from './player.js';

export const $ = id => document.getElementById(id);
export const VOICES = ['Sopran', 'Alt', 'Tenor', 'Bass'];
export const player = new Player();

export async function api(path, body) {
  const response = await fetch(path, body === undefined ? {} : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const value = await response.json();
  if (!response.ok) throw Object.assign(new Error(value.error || response.statusText), { part: value.part });
  return value;
}

/* 4.23 -> '4,2 s', 52.3 -> '52 s', 72 -> '1 min 12 s' */
export function duration(seconds) {
  if (seconds < 9.95 && !Number.isInteger(seconds)) return `${seconds.toFixed(1).replace('.', ',')} s`;
  const whole = Math.round(seconds);
  return whole < 60 ? `${whole} s` : `${Math.floor(whole / 60)} min` + (whole % 60 ? ` ${whole % 60} s` : '');
}

/* Eine geschätzte Dauer, nicht genauer, als sie ist */
export const roughly = seconds => duration(seconds < 10 ? Math.ceil(seconds) : 5 * Math.ceil(seconds / 5));

/* Zählt in einem Element die Sekunden mit, bis jemand die zurückgegebene Funktion aufruft: Sie nennt sie. */
export function clock(element) {
  const begun = performance.now(), seconds = () => (performance.now() - begun) / 1000;
  const show = () => { element.textContent = duration(Math.floor(seconds())); };
  clearInterval(element.timer);
  const timer = element.timer = setInterval(show, 250);
  show();
  return () => {
    clearInterval(timer);
    if (element.timer === timer) element.textContent = '';
    return seconds();
  };
}

export function option(value, text) {
  const element = document.createElement('option');
  element.value = value;
  element.textContent = text;
  return element;
}

/* 'Takt 3, Schlag 2': wie eine Rasterstelle heißt. Der Auftakt ist Takt 0, seine Schläge zählen vom Taktende her. */
export function placeName(layout, step) {
  let start = 0, number = 0;
  while (number < layout.bars.length - 1 && start + layout.bars[number] <= step) start += layout.bars[number++];
  const barOf = ([count, unit]) => Math.round(16 * count / unit), pickup = layout.bars[0] < barOf(layout.meter);
  const [from, meter] = layout.meters.findLast(([bar]) => bar <= number);
  const shift = number === from ? Math.max(0, barOf(meter) - layout.bars[number]) : 0;
  return (pickup && number === 0 ? 'Auftakt' : `Takt ${number + (pickup ? 0 : 1)}`) + `, Schlag ${Math.floor((step - start + shift) / 4) + 1}`;
}
