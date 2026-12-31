"""Klang: aus einer MIDI-Datei eine MP3-Datei rendern und beide nachmessen.

Es spielt MuseScore mit seinem eingebauten Klang (auf dem PATH unter einem der Namen in
MUSESCORE_BINARIES; ohne Bildschirm über QT_QPA_PLATFORM=offscreen). Fehlt es, gibt es keine
MP3-Datei, und der Export läuft weiter (config.EXPORT_MP3, notation.export_chorale, excerpts.py).

Zum Gegenprüfen misst das Modul die Dauer beider Dateien selbst, ohne weitere Pakete: die der
MIDI-Datei aus ihren Ereignissen und Tempowechseln, die der MP3-Datei aus ihren Frames. Eine
MP3-Datei, die kürzer ist als ihr MIDI, wäre abgeschnitten (check_mp3).

Aufruf (rendert die genannten MIDI-Dateien und prüft die Längen):
    python audio.py DATEI.mid [DATEI.mid ...]
"""

import argparse
import bisect
import os
import shutil
import subprocess
import sys
from pathlib import Path

MUSESCORE_BINARIES = ('mscore3', 'musescore3', 'mscore', 'musescore')
# So viel länger als ihr MIDI darf eine MP3-Datei sein: Der Schlussklang klingt aus, und MuseScore hängt
# Stille an (gemessen: rund zwei bis drei Sekunden).
TAIL_SECONDS = 6.0
# So viel kürzer darf sie sein: Die letzte Note endet im MIDI mit dem Takt, der Encoder rundet auf Frames.
SLACK_SECONDS = 0.25


# ====== MIDI-DATEIEN ======

def _variable_length(data, at):
    """Liest eine Zahl variabler Länge (MIDI): (Wert, Stelle danach)."""
    value = 0
    while True:
        byte = data[at]
        at += 1
        value = value << 7 | byte & 0x7F
        if byte < 0x80:
            return value, at


def _as_variable_length(value):
    out = [value & 0x7F]
    while value > 0x7F:
        value >>= 7
        out.insert(0, value & 0x7F | 0x80)
    return bytes(out)


def read_midi(path):
    """(Ticks je Viertel, Spuren); eine Spur ist eine Liste von (Tick, Ereignis), das Ereignis als Bytes ab
    seinem Status, auch wo die Datei ihn weglässt. ValueError, wenn es keine lesbare MIDI-Datei ist."""
    data = Path(path).read_bytes()
    if data[:4] != b'MThd':
        raise ValueError(f"{path} ist keine MIDI-Datei")
    division = int.from_bytes(data[12:14], 'big')
    if division & 0x8000:
        raise ValueError(f"{path}: Zeitangaben in SMPTE-Frames werden nicht gelesen")
    tracks, at = [], 8 + int.from_bytes(data[4:8], 'big')
    while at + 8 <= len(data) and data[at:at + 4] == b'MTrk':
        end = at + 8 + int.from_bytes(data[at + 4:at + 8], 'big')
        at += 8
        events, tick, status = [], 0, 0
        while at < end:
            delta, at = _variable_length(data, at)
            tick += delta
            if data[at] & 0x80:
                status = data[at]
                at += 1
            first = at
            if status == 0xFF:                  # Meta-Ereignis: Typ, Länge, Daten
                length, at = _variable_length(data, at + 1)
                at += length
            elif status in (0xF0, 0xF7):        # System-Exclusive: Länge, Daten
                length, at = _variable_length(data, at)
                at += length
            else:
                at += 1 if status & 0xF0 in (0xC0, 0xD0) else 2
            events.append((tick, bytes([status]) + data[first:at]))
        tracks.append(events)
        at = end
    return division, tracks


def write_midi(path, division, tracks):
    """Das Gegenstück zu read_midi (Format 1). Ereignisse zum selben Tick behalten ihre Reihenfolge."""
    out = b'MThd' + (6).to_bytes(4, 'big') + b''.join(value.to_bytes(2, 'big') for value in (1, len(tracks), division))
    for events in tracks:
        body, now = b'', 0
        for tick, event in events:
            body += _as_variable_length(tick - now) + event
            now = tick
        out += b'MTrk' + len(body).to_bytes(4, 'big') + body
    Path(path).write_bytes(out)


def is_note(event, on=None):
    """Beginnt oder beendet das Ereignis einen Ton? on: nur Anfänge (True) oder nur Enden (False). Ein Anfang mit
    Anschlag 0 ist ein Ende."""
    kind = event[0] & 0xF0
    return kind in (0x80, 0x90) and (on is None or on == (kind == 0x90 and event[2] > 0))


def with_fermatas(division, tracks, ends, factor):
    """Dieselben Spuren, an den Fermaten angehalten. ends: wo die Töne unter einer Fermate enden, in Vierteln;
    factor: config.FERMATA_HOLD. Was an so einer Stelle endet, klingt um den halben Zuschlag weiter, alles danach
    beginnt um den ganzen später; die letzten Töne des Stücks klingen um den ganzen weiter."""
    ends, added = sorted({round(end * division) for end in ends}), round((factor - 1) * division)
    last = max((tick for events in tracks for tick, event in events if is_note(event)), default=0)

    def moved(tick, event):
        here = tick in ends and tick < last and is_note(event, on=False)
        return tick + added * bisect.bisect_right(ends, tick) - (added - added // 2 if here else 0)
    return [sorted(((moved(tick, event), event) for tick, event in events), key=lambda entry: entry[0])
            for events in tracks]


# ====== RENDERN ======

def musescore_binary():
    """Pfad des MuseScore-Programms oder None, wenn keines installiert ist."""
    for name in MUSESCORE_BINARIES:
        path = shutil.which(name)
        if path:
            return path
    return None


def render_mp3(midi_path, mp3_path=None):
    """Rendert eine MIDI-Datei mit MuseScore zu MP3 (Standard: gleicher Name mit der Endung .mp3).
    Returns: Pfad der MP3-Datei oder None, wenn MuseScore fehlt oder scheitert."""
    program, midi_path = musescore_binary(), Path(midi_path)
    mp3_path = Path(mp3_path) if mp3_path else midi_path.with_suffix('.mp3')
    if program is None:
        return None
    try:
        result = subprocess.run([program, '-o', str(mp3_path), str(midi_path)], capture_output=True, text=True,
                                errors='replace', timeout=300, env={**os.environ, 'QT_QPA_PLATFORM': 'offscreen'})
        problem = result.stderr.strip()[-500:] or f"Rückgabewert {result.returncode}"
        if result.returncode == 0 and mp3_path.exists() and mp3_path.stat().st_size:
            return mp3_path
    except (OSError, subprocess.TimeoutExpired) as error:
        problem = str(error)
    print(f"MuseScore: {midi_path} ist nicht gerendert. {problem}")
    return None


# ====== NACHMESSEN ======

def midi_seconds(path):
    """Dauer einer MIDI-Datei in Sekunden: bis zum letzten Ereignis mit einem
    Ton (Notenanfang oder -ende), mit allen Tempowechseln gerechnet."""
    division, tracks = read_midi(path)
    events = [entry for events in tracks for entry in events]
    last_note = max((tick for tick, event in events if is_note(event)), default=0)
    # (Tick, Mikrosekunden je Viertel); MIDI beginnt mit 120 Vierteln je Minute
    tempos = sorted([(0, 500000)] + [(tick, int.from_bytes(event[3:], 'big')) for tick, event in events
                                     if event[:2] == b'\xff\x51'], key=lambda entry: entry[0])
    seconds = 0.0
    for (start, tempo), (stop, _) in zip(tempos, tempos[1:] + [(last_note, 0)]):
        if stop > start and start < last_note:
            seconds += (min(stop, last_note) - start) * tempo / division / 1e6
    return seconds


# Bitraten (kbit/s) und Abtastraten (Hz) aus dem Kopf eines MP3-Frames (Layer III)
_BITRATES = {1: (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
             2: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)}
_SAMPLE_RATES = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}


def mp3_seconds(path):
    """Dauer einer MP3-Datei in Sekunden, aus ihren Frames gezählt (Layer III,
    feste oder wechselnde Bitrate)."""
    data = Path(path).read_bytes()
    at = 0
    if data[:3] == b'ID3':                      # ID3v2-Kopf: Die Länge steht in vier 7-Bit-Bytes
        at = 10 + (data[6] << 21 | data[7] << 14 | data[8] << 7 | data[9])
    seconds = 0.0
    while at + 4 <= len(data):
        head = int.from_bytes(data[at:at + 4], 'big')
        version, layer = head >> 19 & 3, head >> 17 & 3
        bitrate_index, rate_index, padding = head >> 12 & 15, head >> 10 & 3, head >> 9 & 1
        if head >> 21 != 0x7FF or version == 1 or layer != 1 or bitrate_index in (0, 15) or rate_index == 3:
            at += 1                             # kein Frame-Kopf: weitersuchen
            continue
        rate = _SAMPLE_RATES[version][rate_index]
        bitrate = 1000 * _BITRATES[1 if version == 3 else 2][bitrate_index]
        samples = 1152 if version == 3 else 576
        seconds += samples / rate
        at += samples // 8 * bitrate // rate + padding
    return seconds


def check_mp3(mp3_path, midi_path):
    """Prüft, dass eine MP3-Datei ihr MIDI ganz enthält: None, wenn die Längen
    zusammenpassen, sonst ein Satz, der sagt, was nicht stimmt."""
    audio, score = mp3_seconds(mp3_path), midi_seconds(midi_path)
    if audio < score - SLACK_SECONDS:
        return f"{mp3_path} ist mit {audio:.1f} s kürzer als ihr MIDI ({score:.1f} s): abgeschnitten?"
    if audio > score + TAIL_SECONDS:
        return f"{mp3_path} ist mit {audio:.1f} s viel länger als ihr MIDI ({score:.1f} s)"
    return None


def render_checked(midi_path):
    """Rendert eine MIDI-Datei zu MP3 und prüft die Länge; was nicht stimmt,
    wird gemeldet. Returns: Pfad der MP3-Datei oder None (render_mp3)."""
    mp3_path = render_mp3(midi_path)
    if mp3_path is not None:
        problem = check_mp3(mp3_path, midi_path)
        if problem:
            print(f"Achtung: {problem}")
    return mp3_path


def main(argv=None):
    parser = argparse.ArgumentParser(description="MIDI-Dateien mit MuseScore zu MP3 rendern und die Längen prüfen")
    parser.add_argument('files', nargs='+', metavar='DATEI.mid')
    args = parser.parse_args(argv)
    if musescore_binary() is None:
        sys.exit(f"MuseScore ist nicht installiert (gesucht: {', '.join(MUSESCORE_BINARIES)}).")
    for midi_path in args.files:
        mp3_path = render_mp3(midi_path)
        if mp3_path is None:
            continue
        print(f"{mp3_path}: {mp3_seconds(mp3_path):.1f} s (MIDI {midi_seconds(midi_path):.1f} s)"
              + (f"  ACHTUNG: {check_mp3(mp3_path, midi_path)}" if check_mp3(mp3_path, midi_path) else ''))


if __name__ == "__main__":
    main()
