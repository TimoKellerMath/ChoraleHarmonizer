"""Klang: aus einer MIDI-Datei eine MP3-Datei rendern und beide nachmessen.

Gerendert wird mit MuseScore (auf dem PATH als mscore3, musescore3, mscore
oder musescore; ohne Bildschirm über QT_QPA_PLATFORM=offscreen). Fehlt
MuseScore, gibt es keine MP3-Datei, und der Export läuft weiter
(config.EXPORT_MP3, notation.export_chorale, excerpts.py).

Zum Gegenprüfen liest das Modul die Dauer beider Dateien selbst, ohne
weitere Pakete: die der MIDI-Datei aus ihren Ereignissen und Tempowechseln,
die der MP3-Datei aus ihren Frames. Eine MP3-Datei, die kürzer ist als ihr
MIDI, wäre abgeschnitten (check_mp3).

Aufruf (rendert die genannten MIDI-Dateien und prüft die Längen):
    python audio.py DATEI.mid [DATEI.mid ...]
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

MUSESCORE_BINARIES = ('mscore3', 'musescore3', 'mscore', 'musescore')
# So viel länger als ihr MIDI darf eine MP3-Datei sein: MuseScore lässt den Schlussklang ausklingen
# und hängt Stille an (gemessen: rund zwei bis drei Sekunden).
TAIL_SECONDS = 6.0
# So viel kürzer darf sie sein: Die letzte Note endet im MIDI mit dem Takt, der Encoder rundet auf Frames.
SLACK_SECONDS = 0.25


# ====== RENDERN ======

def musescore_binary():
    """Pfad des MuseScore-Programms oder None, wenn keines installiert ist."""
    for name in MUSESCORE_BINARIES:
        path = shutil.which(name)
        if path:
            return path
    return None


def render_mp3(midi_path, mp3_path=None):
    """Rendert eine MIDI-Datei mit MuseScore zu MP3 (Standard: gleicher Name
    mit der Endung .mp3). Returns: Pfad der MP3-Datei oder None, wenn
    MuseScore fehlt oder scheitert."""
    binary = musescore_binary()
    if binary is None:
        return None
    midi_path = Path(midi_path)
    mp3_path = Path(mp3_path) if mp3_path else midi_path.with_suffix('.mp3')
    try:
        result = subprocess.run([binary, '-o', str(mp3_path), str(midi_path)], capture_output=True, text=True,
                                timeout=300, env={**os.environ, 'QT_QPA_PLATFORM': 'offscreen'})
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"MuseScore: {error}")
        return None
    if result.returncode != 0 or not mp3_path.exists() or mp3_path.stat().st_size == 0:
        print(f"MuseScore konnte {midi_path} nicht rendern: {result.stderr.strip()[-500:]}")
        return None
    return mp3_path


# ====== NACHMESSEN ======

def _variable_length(data, at):
    """Liest eine Zahl variabler Länge (MIDI): (Wert, Stelle danach)."""
    value = 0
    while True:
        byte = data[at]
        at += 1
        value = value << 7 | byte & 0x7F
        if byte < 0x80:
            return value, at


def midi_seconds(path):
    """Dauer einer MIDI-Datei in Sekunden: bis zum letzten Ereignis mit einem
    Ton (Notenanfang oder -ende), mit allen Tempowechseln gerechnet."""
    data = Path(path).read_bytes()
    if data[:4] != b'MThd':
        raise ValueError(f"{path} ist keine MIDI-Datei")
    header = int.from_bytes(data[4:8], 'big')
    division = int.from_bytes(data[12:14], 'big')
    if division & 0x8000:
        raise ValueError(f"{path}: Zeitangaben in SMPTE-Frames werden nicht gelesen")
    tempos, last_note = [(0, 500000)], 0        # (Tick, Mikrosekunden je Viertel); MIDI beginnt mit 120 Vierteln je Minute
    at = 8 + header
    while at + 8 <= len(data) and data[at:at + 4] == b'MTrk':
        end = at + 8 + int.from_bytes(data[at + 4:at + 8], 'big')
        at += 8
        tick, status = 0, 0
        while at < end:
            delta, at = _variable_length(data, at)
            tick += delta
            if data[at] & 0x80:
                status = data[at]
                at += 1
            if status == 0xFF:                  # Meta-Ereignis: Typ, Länge, Daten
                kind = data[at]
                length, at = _variable_length(data, at + 1)
                if kind == 0x51:
                    tempos.append((tick, int.from_bytes(data[at:at + length], 'big')))
                at += length
            elif status in (0xF0, 0xF7):        # System-Exclusive
                length, at = _variable_length(data, at)
                at += length
            else:
                if status & 0xF0 in (0x80, 0x90):
                    last_note = max(last_note, tick)
                at += 1 if status & 0xF0 in (0xC0, 0xD0) else 2
        at = end
    seconds, tempos = 0.0, sorted(tempos)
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
    wird gemeldet. Returns: Pfad der MP3-Datei oder None (kein MuseScore,
    Rendern gescheitert)."""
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
        sys.exit("MuseScore ist nicht installiert (gesucht: " + ', '.join(MUSESCORE_BINARIES) + ").")
    for midi_path in args.files:
        mp3_path = render_mp3(midi_path)
        if mp3_path is None:
            continue
        print(f"{mp3_path}: {mp3_seconds(mp3_path):.1f} s (MIDI {midi_seconds(midi_path):.1f} s)"
              + (f"  ACHTUNG: {check_mp3(mp3_path, midi_path)}" if check_mp3(mp3_path, midi_path) else ''))


if __name__ == "__main__":
    main()
