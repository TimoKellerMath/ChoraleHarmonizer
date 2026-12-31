"""Hörproben: dieselben Zeilen eines Chorals in mehreren Fassungen nebeneinander.

Ein ganzer Choral in drei Fassungen ist zum Vergleichen einer Stelle zu lang:
Bis die zweite Fassung dort ist, hat man die erste vergessen. Dieses Werkzeug
schneidet aus gespeicherten Sätzen (saetze.json, geschrieben von
chorale_harmonizer.py) dieselben Zeilen aus und stellt sie zusammen:

  AUSGABE.pdf             ein Notenbild mit allen Fassungen untereinander,
                          Bachs Satz zuerst: Jeder Schlag steht in allen
                          Fassungen an derselben Stelle der Zeile; die Takte
                          zählen wie im ganzen Satz
  AUSGABE.mid             dieselben Fassungen nacheinander, dazwischen ein
                          Takt Pause
  AUSGABE.mp3             dasselbe zum Anhören, von MuseScore aus dem MIDI
                          gerendert (config.EXPORT_MP3; fehlt MuseScore,
                          bleiben nur die MP3-Dateien aus)
  AUSGABE.ly              LilyPond-Quelltext des PDFs
  einzeln/NAME-n-X.mid    jede Fassung als eigenes MIDI, dazu als MP3
  aufloesung/NAME.txt     welche Fassung welche ist, mit der Übereinstimmung
                          mit Bachs Satz im Ausschnitt

Eine Zeile reicht vom ersten Ton nach einer Fermate bis zum Ende des nächsten
Fermatentons. Der Zusammenhang vor einer Stelle ist die Zeile davor: Für den
Schluss der zweiten Zeile nimmt man die Zeilen 1 bis 2.

Aufruf:
    python excerpts.py AUSGABE --chorale N --phrases A-B [--blind SEED]
        [--tempo 80] [--bach-file DATENDATEI] [--overwrite] NAME=DATEI[:FASSUNG] ...

    python excerpts.py output/ausschnitte/1-choral-1-zeile-1-2 --chorale 1 --phrases 1-2 \\
        "ausgewogen=output/saetze.json:ausgewogen" \\
        "konservativ=output/saetze.json:konservativ"

  --chorale N   Nummer des Beispiels in den Dateien (1 bis 5)
  --phrases     Zeilen, von-bis oder eine einzelne
  FASSUNG       Name des Presets oder seine Position in der Datei (ab 0)
  DATEI         Die Dateien müssen unter der Nummer dieselbe Melodie führen.
                Nennen sie verschiedene Tonarten (ein Modell mit geschätzter,
                eines mit gemessener Tonart), gilt die der ersten Datei.
  --blind SEED  die Fassungen heißen A, B, ... in ausgeloster Reihenfolge; was
                was ist, steht nur in der Auflösung. Für Fragen des Geschmacks
                ("welche klingt besser?"), bei denen der Name das Urteil färbt.
  --tempo       Viertel je Minute in MIDI und MP3 (die ganzen Sätze laufen
                mit 120; für das Hören auf Schlüsse ist 80 ruhiger)
  --bach-file   Bachs Satz aus dieser Datendatei nehmen, wenn er dort gleich
                klingt: mit bach-chorales/chorales-366-ties hält Bachs
                Fassung die Töne, die er überbindet (vorbereitete Vorhalte);
                in der Hauptdatendatei werden sie neu angeschlagen
"""

import argparse
import json
import random
import sys
from pathlib import Path

import config as C
from audio import musescore_binary, render_checked
from notation import bar_meters, lilypond_comparison, nominal_bar, read_chorale, render_pdf, write_midi
from token_format import analyze_source, lower_voices, target_groups


# ====== SCHNEIDEN ======

def _source_layout(src):
    """Quelle -> (Kopf-Tokens, Sopran-Token je Schritt, 'Taktstrich davor?' je Schritt)."""
    head, steps, bar_before, pending = [], [], [], False
    for tok in src.split():
        if '/' in tok or ':' in tok:
            head.append(tok)
        elif tok == '|':
            pending = True
        else:
            steps.append(tok)
            bar_before.append(pending)
            pending = False
    return head, steps, bar_before


def _bar_lengths(bar_before, start=0, end=None):
    """Taktlängen der Schritte start bis end-1 ('Taktstrich davor?' je Schritt, aus _source_layout)."""
    end = len(bar_before) if end is None else end
    bounds = [start] + [step for step in range(start + 1, end) if bar_before[step]] + [end]
    return [b - a for a, b in zip(bounds, bounds[1:])]


def _head_meter(head):
    return next((tuple(int(x) for x in tok.split('/')) for tok in head if '/' in tok), (4, 4))


def _silent(src, target, step):
    """Pausieren am Schritt alle Stimmen (Sopran aus der Quelle, die übrigen aus dem Satz)?"""
    _, steps, _ = _source_layout(src)
    groups = target_groups(target)
    voices = max(len(g) for g in groups)
    columns = [steps] + [[g[v] if v < len(g) else '_' for g in groups] for v in range(1, voices)]
    for column in columns:
        back = step
        while back > 0 and column[back] == '_':
            back -= 1
        if column[back] not in ('R', '_'):
            return False
    return True


def phrases(src):
    """Zeilen der Melodie: Liste von (erster Schritt, Schritt hinter dem
    letzten). Eine Zeile beginnt mit dem ersten Ton nach einer Fermate."""
    layout = analyze_source(src)
    starts = layout['phrase_start_steps']
    return list(zip(starts, starts[1:] + [len(layout['step_tokens'])]))


def bar_numbers(src):
    """Taktnummer je Schritt, gezählt wie im Notenbild: Ein Auftakt ist Takt 0,
    der erste volle Takt ist Takt 1."""
    head, steps, bar_before = _source_layout(src)
    index, numbers = 0, []
    for step, before in enumerate(bar_before):
        if before and step:
            index += 1
        numbers.append(index)
    meter = bar_meters(_bar_lengths(bar_before), _head_meter(head))[0][1]
    pickup = index > 0 and numbers.count(0) < nominal_bar(meter)
    return [n if pickup else n + 1 for n in numbers]


def cut(src, target, start, end):
    """Die Schritte start bis end-1 eines Satzes als eigener kleiner Satz im
    Format des Projekts (Quelle mit Taktart, Tonart und Taktstrichen; Satz als
    "S A T B ;" je Sechzehntel). Ein Ton, der über den Schnitt herüberklingt,
    setzt am Anfang des Ausschnitts neu ein. Als Taktart nennt die Quelle die,
    die am Anfang des Ausschnitts gilt.

    Returns (Quelle, Satz, Nummer des ersten vollen Takts im Ausschnitt)."""
    head, steps, bar_before = _source_layout(src)
    groups = target_groups(target)
    if not 0 <= start < end <= len(steps) or len(groups) < end:
        raise ValueError(f"Ausschnitt {start} bis {end} liegt nicht im Satz ({len(steps)} Schritte)")

    def sounding(column, step):
        """Token am Schritt; ein liegender Ton wird mit seiner Tonhöhe neu angeschlagen."""
        if step > start or column[step] != '_':
            return column[step]
        for back in range(step - 1, -1, -1):
            if column[back] != '_':
                return column[back].rstrip('^')
        return 'R'

    # Takt des Stücks, in dem der Ausschnitt beginnt, und seine Taktart
    first_bar = sum(1 for step in range(1, start + 1) if bar_before[step])
    meter = [m for number, m in bar_meters(_bar_lengths(bar_before), _head_meter(head)) if number <= first_bar][-1]
    head = ['{}/{}'.format(*meter) if '/' in tok else tok for tok in head]

    voices = max(len(g) for g in groups[:end])
    columns = [steps] + [[g[v] if v < len(g) else '_' for g in groups] for v in range(1, voices)]
    src_out, target_out = list(head), []
    for step in range(start, end):
        if bar_before[step] and step > start:
            src_out.append('|')
            target_out.append('|')
        tokens = [sounding(column, step) for column in columns]
        src_out.append(tokens[0])
        target_out += tokens + [';']

    # Beginnt der Ausschnitt mit einem unvollständigen Takt (mitten im Takt
    # oder mit dem Auftakt des Stücks), setzt ihn das Notenbild als Auftakt:
    # Der erste volle Takt ist dann der nächste.
    numbers = bar_numbers(src)
    lengths = _bar_lengths(bar_before, start, end)
    partial = len(lengths) > 1 and lengths[0] < nominal_bar(bar_meters(lengths, meter)[0][1])
    return ' '.join(src_out), ' '.join(target_out), numbers[start] + (1 if partial else 0)


# ====== ZUSAMMENSTELLEN ======

def join_for_playback(src, targets):
    """Mehrere Fassungen desselben Ausschnitts hintereinander, dazwischen ein
    voller Takt Pause: ein einziger Satz im Format des Projekts, zum Abspielen.
    Returns (Quelle, Satz)."""
    head, steps, bar_before = _source_layout(src)
    full = nominal_bar(_head_meter(head))
    voices = max(len(g) for target in targets for g in target_groups(target))
    src_out, target_out = list(head), []
    for number, target in enumerate(targets):
        if number:
            for position in range(full):                      # Pausentakt
                if position == 0:
                    src_out.append('|')
                    target_out.append('|')
                rest = 'R' if position == 0 else '_'
                src_out.append(rest)
                target_out += [rest] * voices + [';']
        for step, group in enumerate(target_groups(target)):
            if bar_before[step] or (step == 0 and number):
                src_out.append('|')
                target_out.append('|')
            src_out.append(steps[step])
            target_out += [group[v] if v < len(group) else '_' for v in range(voices)] + [';']
    return ' '.join(src_out), ' '.join(target_out)


def root_agreement(src, target, bach, start, end):
    """(Treffer, Schläge): Schläge des Ausschnitts, auf denen der Satz
    denselben Akkordgrundton hat wie Bachs Satz (nur Schläge, auf denen beide
    einen Terzklang haben)."""
    from bach_likeness import analyze
    ours, reference = analyze(src, target).beats, analyze(src, bach).beats
    pairs = [(ours[s][2], reference[s][2]) for s in reference
             if start <= s < end and s in ours and ours[s][2] is not None and reference[s][2] is not None]
    return sum(a == b for a, b in pairs), len(pairs)


def load_version(spec, chorale):
    """'NAME=DATEI[:FASSUNG]' -> (Name, Quelle, Bachs Satz, Satz der Fassung,
    Beschreibung, Titel des Chorals). Der Titel steht in neueren Dateien
    dabei; sonst wird der Choral im Verzeichnis der Datendatei gesucht ('',
    wenn er dort nicht steht)."""
    name, sep, rest = spec.partition('=')
    if not sep or not name.strip():
        raise ValueError(f"'{spec}': erwartet wird NAME=DATEI[:FASSUNG]")
    path, _, which = rest.partition(':')
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    entry = next((c for c in data['chorales'] if c.get('index') == chorale), None)
    if entry is None:
        raise ValueError(f"{path}: kein Beispiel {chorale}")
    presets = [p for p in data.get('meta', {}).get('presets', []) if p]
    if which in presets:
        position = presets.index(which)
    elif which.isdigit() and int(which) < len(entry['outs']):
        position = int(which)
    elif not which and len(entry['outs']) == 1:
        position = 0
    else:
        raise ValueError(f"{path}: Fassung '{which}' gibt es nicht (vorhanden: {presets or len(entry['outs'])})")
    label = presets[position] if position < len(presets) else str(position)
    if 'title' in entry:
        title = f"{entry['title']} (BWV {entry['bwv']})"
    else:
        from data_prep import chorale_label, find_chorale
        title = chorale_label(find_chorale(entry['src'], entry['bach']))
    return name.strip(), entry['src'], entry['bach'], entry['outs'][position], f"{path}, Fassung {label}", title


def _melody(src):
    """Quelle ohne Tonart-Token: Taktart, Sopran und Taktstriche."""
    return [tok for tok in src.split() if ':' not in tok]


def _sounding(target):
    """Was je Sechzehntel in jeder Stimme klingt: Haltungen durch den
    gehaltenen Ton ersetzt, ohne Fermatenzeichen."""
    current, steps = [None] * 4, []
    for group in target_groups(target):
        if len(group) != 4:
            continue
        current = [held if tok == '_' else tok.rstrip('^') for held, tok in zip(current, group)]
        steps.append(tuple(current))
    return steps


def bach_from_file(path, src, bach):
    """Bachs Satz dieser Melodie aus einer anderen Datendatei (Liste von
    [Quelle, Ziel]), etwa der mit Überbindungen. Genommen wird nur ein Satz,
    der Sechzehntel für Sechzehntel so klingt wie bach: Die Dateien dürfen
    sich darin unterscheiden, ob ein Ton gehalten oder neu angeschlagen wird,
    nicht in den Tönen (Bach hat manche Melodie mehrfach gesetzt)."""
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    wanted, melody = _sounding(bach), _melody(src)
    for source, target in data:
        if _melody(source) == melody and _sounding(target) == wanted:
            return target
    raise ValueError(f"{path}: Bachs Satz dieses Beispiels steht nicht in dieser Datei")


def build(out_prefix, chorale, first_phrase, last_phrase, specs, blind=None, tempo=80, overwrite=False,
          pdf=True, mp3=None, bach_file=None):
    """Schreibt die Hörprobe (siehe Modul-Docstring). Returns: Liste der
    geschriebenen Dateien.

    mp3: zu jedem MIDI eine MP3-Datei rendern (None: wie config.EXPORT_MP3);
    ohne MuseScore bleiben sie aus.
    bach_file: Bachs Satz aus dieser Datendatei statt aus der zuerst genannten
    Datei (bach_from_file); verglichen wird weiter nach dem Klang.

    Die Fassungen müssen dieselbe Melodie haben; das Tonart-Token darf sich
    unterscheiden (Modelle mit geschätzter und mit gemessener Tonart nennen
    denselben Choral verschieden, etwa 'B:minor' und 'F#:phrygian'). Es gilt
    das Token der zuerst genannten Datei."""
    versions = [load_version(spec, chorale) for spec in specs]
    src, bach = versions[0][1], versions[0][2]
    if bach_file:
        bach = bach_from_file(bach_file, src, bach)
    if any(_melody(v[1]) != _melody(src) for v in versions):
        raise ValueError("Die Dateien enthalten unter dieser Nummer verschiedene Melodien")
    lines = phrases(src)
    if not 1 <= first_phrase <= last_phrase <= len(lines):
        raise ValueError(f"Zeilen {first_phrase} bis {last_phrase}: der Choral hat {len(lines)} Zeilen")
    start, end = lines[first_phrase - 1][0], lines[last_phrase - 1][1]
    # Eine Pause aller Stimmen nach der vorigen Fermate gehört nicht zum Ausschnitt
    everything = [bach] + [v[3] for v in versions]
    while start < end - 1 and all(_silent(src, target, start) for target in everything):
        start += 1

    order = list(range(len(versions)))
    if blind is not None:
        random.Random(blind).shuffle(order)
        labels = [chr(65 + k) for k in range(len(order))]
    else:
        labels = [versions[i][0] for i in order]
    entries = [('Bach', bach, None)] + [(label, versions[i][3], versions[i]) for label, i in zip(labels, order)]

    out_prefix = Path(out_prefix)
    name = out_prefix.name
    singles, key_dir = out_prefix.parent / 'einzeln', out_prefix.parent / 'aufloesung'
    mp3 = bool(C.EXPORT_MP3 if mp3 is None else mp3)
    if mp3 and musescore_binary() is None:
        print("Keine MP3-Dateien: MuseScore ist nicht installiert (die MIDI-Dateien liegen vor).")
        mp3 = False
    midis = [out_prefix.with_name(name + '.mid')]
    midis += [singles / f"{name}-{n}-{label.replace(' ', '-')}.mid" for n, (label, _, _) in enumerate(entries, 1)]
    planned = [out_prefix.with_name(name + ext) for ext in ('.ly',) + (('.pdf',) if pdf else ())] + midis
    planned += [path.with_suffix('.mp3') for path in midis] if mp3 else []
    planned.append(key_dir / f"{name}.txt")
    existing = [str(p) for p in planned if p.exists()]
    if existing and not overwrite:
        raise FileExistsError("Es gibt schon: " + ', '.join(existing) + " (--overwrite überschreibt)")
    for folder in (out_prefix.parent, singles, key_dir):
        folder.mkdir(parents=True, exist_ok=True)

    numbers = bar_numbers(src)
    sections, cuts = [], []
    for label, target, _ in entries:
        cut_src, cut_target, first_bar = cut(src, target, start, end)
        cuts.append((cut_src, cut_target))
        sections.append((label, read_chorale(cut_src, lower_voices(cut_target))))
    span = f"Zeile {first_phrase}" + (f" bis {last_phrase}" if last_phrase > first_phrase else '')
    bars = f"Takt {first_bar} bis {numbers[end - 1]}" + (" mit Auftakt" if first_bar > numbers[start] else '')
    name_of = next((v[5] for v in versions if v[5]), '')
    place = f"{span} ({bars})"
    title = f"Choral {chorale}{': ' + name_of if name_of else ''}, {place}"
    # Mit dem Namen des Chorals passt die Überschrift nicht mehr in eine Zeile
    # des Notenbilds: Die Stelle steht dann darunter.
    heading, below = (f"Choral {chorale}: {name_of}", place) if name_of else (title, None)

    ly_path = out_prefix.with_name(name + '.ly')
    ly_path.write_text(lilypond_comparison(sections, heading, first_bar=first_bar, subtitle=below), encoding='utf-8')
    written = [ly_path]
    if pdf:
        rendered = render_pdf(ly_path)
        if rendered is None:
            print("Kein PDF: LilyPond fehlt oder ist gescheitert (die .ly-Datei liegt vor).")
        else:
            written.append(rendered)
    joined_src, joined_target = join_for_playback(cuts[0][0], [c[1] for c in cuts])
    playbacks = [(joined_src, joined_target)] + cuts
    for path, (cut_src, cut_target) in zip(midis, playbacks):
        write_midi(read_chorale(cut_src, lower_voices(cut_target)), path, tempo=tempo)
        written.append(path)
        rendered = render_checked(path) if mp3 else None
        if rendered is not None:
            written.append(rendered)

    key = [title, "Reihenfolge in PDF und MIDI: " + ', '.join(label for label, _, _ in entries), ""]
    if bach_file:
        key[-1:] = [f"Bachs Satz aus {bach_file}", ""]
    for label, target, version in entries[1:]:
        hits, beats = root_agreement(src, target, bach, start, end)
        described = label if blind is None else f"{label} = {version[0]}"
        key.append(f"{described} ({version[4]}): auf {hits} von {beats} Schlägen derselbe Akkordgrundton wie bei Bach")
    key_path = key_dir / f"{name}.txt"
    key_path.write_text('\n'.join(key) + '\n', encoding='utf-8')
    written.append(key_path)
    return written


def main(argv=None):
    parser = argparse.ArgumentParser(description="Hörproben: dieselben Zeilen in mehreren Fassungen")
    parser.add_argument('out', help="Ausgabe ohne Endung, z. B. output/ausschnitte/1-choral-1-zeile-1-2")
    parser.add_argument('--chorale', type=int, required=True, help="Nummer des Beispiels in den Dateien")
    parser.add_argument('--phrases', required=True, metavar='A-B', help="Zeilen, von-bis oder eine einzelne")
    parser.add_argument('--blind', type=int, metavar='SEED', help="Fassungen als A, B, ... in ausgeloster Reihenfolge")
    parser.add_argument('--tempo', type=int, default=80, help="Viertel je Minute im MIDI (Standard 80)")
    parser.add_argument('--bach-file', metavar='DATENDATEI',
                        help="Bachs Satz aus dieser Datendatei, z. B. der mit Überbindungen (er muss gleich klingen)")
    parser.add_argument('--overwrite', action='store_true', help="vorhandene Dateien überschreiben")
    parser.add_argument('versions', nargs='+', metavar='NAME=DATEI[:FASSUNG]')
    args = parser.parse_args(argv)
    first, _, last = args.phrases.partition('-')
    try:
        written = build(args.out, args.chorale, int(first), int(last or first), args.versions,
                        blind=args.blind, tempo=args.tempo, overwrite=args.overwrite, bach_file=args.bach_file)
    except (ValueError, FileExistsError, FileNotFoundError) as error:
        sys.exit(str(error))
    for path in written:
        print(path)


if __name__ == '__main__':
    main()
