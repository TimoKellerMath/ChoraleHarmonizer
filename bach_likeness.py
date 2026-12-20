"""Bach-Ähnlichkeit messen: Wo liegen erzeugte Sätze im Vergleich zu Bachs eigenen?

Maßstab ist nicht "möglichst wenige Regelverstöße", sondern "von Bach nicht zu
unterscheiden": Jede Kennzahl wird neben Bachs Wert auf denselben Chorälen und
neben Bachs Streubereich gezeigt (5-95 % über zufällige gleich große Gruppen
aus allen Chorälen der Datendatei). Liegt ein Wert außerhalb, ist er markiert.

Die Befehle:

  python bach_likeness.py generate --mode raw|pipeline [--model-dir DIR]
         [--samples 4] [--seed 0] [--seed-each] [--chorales old15|heldout|calib|extra]
         [--set KEY=VALUE] [--out benchmarks/NAME.json]
      Harmonisiert die zurückgehaltenen Choräle (Originaltonart), legt die
      Sätze als JSON ab und gibt die Kennzahlen aus.
        raw:      Einzelproben ohne Suche (misst das Modell samt Sampling)
        pipeline: ChoraleHarmonizer.transform mit allen Stufen (misst das System)
      --seed-each setzt den Zufall vor jedem Satz neu (aus Seed, Choral und
      Lauf). Ohne die Option läuft ein Zufallsstrom durch die ganze Messung:
      Entscheidet eine geänderte Suche bei einem Choral einmal anders, sind
      alle Sätze danach neu gewürfelt, und ein Vergleich mit diff misst dieses
      Würfeln mit. Für den Vergleich zweier Einstellungen desselben Modells
      deshalb beide Messungen mit --seed-each erzeugen.
      Messmengen: old15 (die 15 festgelegten Choräle), heldout (alles, was der
      Split des Modells zurückhält), calib (heldout ohne old15), extra (Bachs
      Sätze, die nicht in der Datendatei des Modells stehen).

  python bach_likeness.py report DATEI.json [DATEI.json ...] [--keys DATENDATEI]
      Wertet gespeicherte Sätze (erneut) aus; mehrere Dateien nebeneinander.
      --keys nimmt die Tonart-Tokens einer anderen Datendatei (die Sätze
      bleiben dieselben): Stufen und Zeilenschlüsse hängen am Token, und die
      Messungen eines Modells mit geschätzter Tonart stehen erst mit
      --keys bach-chorales/chorales-366-modes am selben Maßstab wie die eines
      Modells mit gemessener.

  python bach_likeness.py endings DATEI.json [DATEI.json ...] [--keys DATENDATEI] [--chorale R367[,R286]]
      Die Zeilenschlüsse im Einzelnen, für Bach (alle Choräle der Datendatei
      und die Choräle der Messung) und je Messung: auf welcher Stufe eine
      Zeile endet, je nach Modus und Melodieton am Zeilenende; wie viele
      Zeilen eines Satzes auf der III. Stufe enden; der Schlussklang; die
      Schlüsse nach der Stelle im Choral (letzte Zeile, vor einem
      Wiederholungszeichen, sonst) mit dem Anteil, der Bachs Klang trifft;
      der Weg in den Schluss der phrygischen Sätze. --chorale zeigt
      stattdessen einzelne Choräle Zeile für Zeile.

  python bach_likeness.py diff A.json B.json
      Kontrollgrößen von B minus A auf den gemeinsamen Chorälen, mit dem
      5-95-%-Bereich eines gepaarten Bootstraps über die Choräle. Schließt der
      Bereich die Null ein, liegt der Unterschied im Rauschen. Mehrere
      Messungen derselben Einstellung (andere Seeds) werden zusammengelegt:
      diff A1.json,A2.json B1.json,B2.json

  python bach_likeness.py spread DATEI.json [DATEI.json ...]
      Kontrollgrößen je einzelnem Lauf und ihre Standardabweichung: das
      Rauschen der Erzeugung bei festen Chorälen. Daran lässt sich ablesen,
      wie groß ein Unterschied zwischen zwei Messungen sein muss, damit er
      kein Zufall ist.

  python bach_likeness.py where DATEI.json [DATEI.json ...] [--onsets]
      Wo weicht der Satz von Bachs Satz ab? Gleicher Akkordgrundton je Schlag,
      aufgeschlüsselt nach Abstand zur nächsten Fermate, Schlag im Takt und
      der Stufe von Bachs Klang, dazu die häufigsten Verwechslungen.
      --onsets zählt nur Schläge mit neuem Melodieton, wie 'bach-vs-bach'.

  python bach_likeness.py tf [--model-dir DIR] [--chorales ...]
      Teacher-Forced-Kennzahlen: Note-Accuracy und NLL pro Sechzehntel-Schritt
      (Summe über Alt, Tenor, Bass; über Formatvarianten vergleichbar).

  python bach_likeness.py show DATEI.json CHORAL [--out K] [--bach] [--bars A-B]
      Zeigt einen gespeicherten Satz im Sechzehntel-Raster: je Takt die vier
      Stimmen, darunter die Stufe des Klangs je Achtel (x = kein Terzklang)
      und die Regelverstöße mit Ort. Zum Gegenlesen wie im Tonsatzunterricht.

  python bach_likeness.py bach-vs-bach
      Wie oft stimmen zwei Bach-Sätze derselben Melodie je Schlag überein?
      Das ist der Maßstab für die Kontrollgrößen. Dazu dieselbe
      Aufschlüsselung wie 'where': Wo geht Bach selbst auseinander?

Ziel- und Kontrollgrößen: Regel-Score und Stil-Terme gehen in die Suche ein
und sind deshalb kein Erfolgsnachweis. Als Kontrolle dient die Übereinstimmung
mit Bachs eigenem Satz derselben Melodie: je Schlag derselbe Akkordgrundton,
dieselbe Tonklassenmenge und derselbe Basston, je Zeile derselbe Klang am
Zeilenende (Grundton und Terz). Sie soll durch keine Änderung sinken; wie
weit zwei Sätze von Bach selbst übereinstimmen, zeigt 'bach-vs-bach'.

Zeilenschlüsse und Choralanfang:
Gezählt wird der Klang, mit dem eine Zeile endet (analysis.line_endings), als
Stufe der tonalen Lesart des Tonart-Tokens, getrennt nach dem Modus des
Tokens; dazu die Bewegung der Unterstimmen in der ersten Zeile gegen die
übrigen (count_endings, count_opening).

Jede Messdatei nennt die Datendatei ihres Modells (meta.data_file; fehlt die
Angabe, ist es config.LEGACY_DATA_FILE). 'report' und 'diff' zählen Bachs
Streubereich und die Melodiefamilien aus dieser Datei, damit eine alte
Messung auch nach einer neuen Datendatei dieselben Zahlen ergibt.
"""

import argparse
import collections
import contextlib
import io
import json
import random
import statistics
import sys
import time
from pathlib import Path

import config as C
from harmony import (CHURCH_MODES, DEGREES, DISSONANT, DISSONANT_CLASSES, SEVENTH_CHORDS, classify, parse_key,
                     parse_mode, roman_numeral, third_quality)
from rules import rule_key, rule_violation_events, rule_violation_score
from token_format import (analyze_source, beat_weight, melody_of, meter_of, metric_positions, num_steps, parse_grid,
                          token_to_midi)

VOICES = 'SATB'


# ====== RASTER ======

def sounding(steps):
    """Je Schritt: (klingende MIDI-Höhe je Stimme oder None, Einsatz je Stimme)."""
    cur = [None] * 4
    out = []
    for toks, _, _ in steps:
        onset = [False] * 4
        for v, tok in enumerate(toks):
            m = token_to_midi(tok)
            if m == '_' or m is None:
                continue
            onset[v] = True
            cur[v] = None if m == 'R' else m
        out.append((list(cur), onset))
    return out


# ====== MELODIK ======

def interval_bucket(d):
    d = abs(d)
    if d == 0:
        return 'Tonwdh'
    if d <= 2:
        return 'Schritt'
    if d <= 4:
        return 'Terz'
    if d == 5:
        return 'Quarte'
    if d == 6:
        return 'Tritonus'
    if d == 7:
        return 'Quinte'
    if d <= 9:
        return 'Sexte'
    if d <= 11:
        return 'Septime'
    if d == 12:
        return 'Oktave'
    return '>Oktave'


# ====== DISSONANZBEHANDLUNG ======

def notes_per_voice(steps):
    """Je Stimme die Noten als (Beginn, Ende, Tonhöhe); Pausen unterbrechen."""
    voices = [[] for _ in range(4)]
    cur = [None] * 4
    for i, (toks, _, _) in enumerate(steps):
        for v, tok in enumerate(toks):
            m = token_to_midi(tok)
            if m == '_' or m is None:
                continue
            if cur[v] is not None:
                cur[v][1] = i
                voices[v].append(tuple(cur[v]))
            cur[v] = None if m == 'R' else [i, None, m]
    for v in range(4):
        if cur[v] is not None:
            cur[v][1] = len(steps)
            voices[v].append(tuple(cur[v]))
    return voices


def dissonance_counts(steps):
    """Zählt, wie Dissonanzen zwischen zwei Stimmen erreicht und verlassen
    werden — getrennt nach schwerer Zeit (Schlag) und leichter Zeit.

      paare:   dissonante Stimmpaare (jedes Notenpaar einmal)
      D1:      keine der beiden Noten wird schrittweise verlassen
      D2:      eine Stimme springt in die Dissonanz gegen eine liegende Stimme
      D3:      wie D2, und die Note wird auch nicht schrittweise verlassen
      D4:      beide Stimmen springen gleichzeitig in die Dissonanz

    Durchgänge und Wechselnoten lösen weder D1 noch D2 aus, ein schrittweise
    aufgelöster Vorhalt kein D1. D2 zählt aber auch den Fall, dass eine
    Gegenstimme in einen liegenden Vorhalt hineinspringt (Bass springt zum
    neuen Grundton) — deshalb ist Bachs eigene Rate der Maßstab, nicht null."""
    c = collections.Counter()
    n = len(steps)
    voices = notes_per_voice(steps)
    at = [[None] * n for _ in range(4)]
    for v in range(4):
        for k, (start, end, _) in enumerate(voices[v]):
            for i in range(start, end):
                at[v][i] = k

    def step_in(v, k):
        if k == 0 or voices[v][k - 1][1] != voices[v][k][0]:
            return None
        return voices[v][k][2] - voices[v][k - 1][2]

    def step_out(v, k):
        if k + 1 >= len(voices[v]) or voices[v][k + 1][0] != voices[v][k][1]:
            return None
        return voices[v][k + 1][2] - voices[v][k][2]

    seen = set()
    for i in range(n):
        level = 'schwer' if steps[i][1] % 4 == 0 else 'leicht'
        for a in range(4):
            for b in range(a + 1, 4):
                ka, kb = at[a][i], at[b][i]
                if ka is None or kb is None or (a, ka, b, kb) in seen:
                    continue
                seen.add((a, ka, b, kb))
                ic = (voices[a][ka][2] - voices[b][kb][2]) % 12
                if not (ic in DISSONANT_CLASSES or (b == 3 and ic == 5)):
                    continue
                c['paare_' + level] += 1
                out_a, out_b = step_out(a, ka), step_out(b, kb)
                in_a, in_b = step_in(a, ka), step_in(b, kb)
                new_a, new_b = voices[a][ka][0] == i, voices[b][kb][0] == i
                resolved = ((out_a is not None and 1 <= abs(out_a) <= 2)
                            or (out_b is not None and 1 <= abs(out_b) <= 2))
                at_end = ((out_a is None and voices[a][ka][1] >= n)
                          or (out_b is None and voices[b][kb][1] >= n))
                if not resolved and not at_end:
                    c['D1_' + level] += 1
                for new, other_new, iv, ov in ((new_a, new_b, in_a, out_a), (new_b, new_a, in_b, out_b)):
                    if new and not other_new and iv is not None and abs(iv) >= 3:
                        c['D2_' + level] += 1
                        if ov is None or abs(ov) >= 3 or ov == 0:
                            c['D3_' + level] += 1
                if new_a and new_b and in_a is not None and in_b is not None \
                        and abs(in_a) >= 3 and abs(in_b) >= 3:
                    c['D4_' + level] += 1
    return c


# ====== ZEILENSCHLÜSSE UND CHORALANFANG ======

# Halbtöne über der Tonika -> Name der Sopranstufe
SOPRANO_DEGREES = ('1', 'b2', '2', 'b3', '3', '4', '#4', '5', 'b6', '6', 'b7', '7')
MODE_NAMES = {'major': 'Dur', 'minor': 'Moll', 'dorian': 'dorisch', 'phrygian': 'phrygisch',
              'mixolydian': 'mixolydisch'}
# Stufen der tonalen Lesart, aus denen Bach in den Schlussklang eines phrygischen Chorals geht:
# in 24 seiner 29 phrygischen Sätze (13-mal i, sechsmal ii, fünfmal die Doppeldominante II)
PHRYGIAN_ROUTES = ('i', 'ii', 'II')
BASS_CHAIN = 4     # ab so vielen Schlägen in Folge mit Bass-Einsatz auf der zweiten Achtel zählt eine Kette


def line_endings_of(src, target, repeats=None):
    """Der Schluss jeder Zeile eines Satzes, in der Reihenfolge der Zeilen:

      'sopran':        Stufe des Melodietons, auf dem die Zeile endet ('5', 'b3')
      'stufe':         Stufe des Klangs, mit dem die Zeile endet, nach seinem
                       Grundton ('III'); 'x' ohne Terzklang
      'klang':         dieselbe Stufe mit der Terz des Klangs ('V', 'v'): Daran
                       wird der Schluss mit Bachs Schluss verglichen. None ohne Terzklang
      'davor':         der Klang davor, ebenso, oder None
      'grundton':      Grundton-Tonklasse des Schlussklangs oder None
      'grundstellung': der Schlussklang steht in Grundstellung
      'stelle':        'letzte', 'wiederholung' (die Zeile endet vor einem
                       Wiederholungszeichen) oder 'sonst'
      'schritt':       Sechzehntel-Schritt, auf dem der Schlusston einsetzt
      'ton':           Nummer des Schlusstons unter den Tönen der Melodie
      'fermate':       der Schlusston trägt eine Fermate (was nach der letzten
                       Fermate noch klingt, ist eine Zeile ohne)

    Stufen und Sopranstufen zählen in der tonalen Lesart des Tonart-Tokens
    (harmony.parse_key). Der Klang, mit dem die Zeile endet, ist der letzte
    Terzklang unter ihrem Schlusston (analysis.line_endings): Bach bewegt die
    Unterstimmen manchmal unter der Fermate weiter.
    repeats: Wiederholungen der Melodie wie im Verzeichnis der Choräle (Paare
    erster/letzter Ton); ohne sie gibt es die Stelle 'wiederholung' nicht.
    Leer ohne Tonart-Token."""
    from analysis import line_endings, line_spans, numeral
    from notation import read_chorale
    from token_format import lower_voices, source_steps
    tonic, mode = parse_key(src)
    if tonic is None:
        return []
    layout = read_chorale(src, lower_voices(target), repeats=repeats)
    tokens = source_steps(src)
    onsets = layout['onsets']
    spans = line_spans(layout)
    out = []
    for number, ((begin, end), ending) in enumerate(zip(spans, line_endings(layout))):
        note = max((k for k, step in enumerate(onsets) if begin <= step < end), default=None)
        pitch = token_to_midi(tokens[onsets[note]]) if note is not None else None
        final, before = ending['final'], ending['before']
        out.append({
            'sopran': SOPRANO_DEGREES[(pitch - tonic) % 12] if isinstance(pitch, int) else '?',
            'stufe': DEGREES[mode][(final[0] - tonic) % 12] if final else 'x',
            'klang': numeral(final, layout)[0] if final else None,
            'davor': numeral(before, layout)[0] if before else None,
            'grundton': final[0] if final else None,
            'grundstellung': bool(final) and final[2] == final[0],
            'stelle': ('letzte' if number == len(spans) - 1
                       else 'wiederholung' if end in layout['repeats']['end'] else 'sonst'),
            'schritt': onsets[note] if note is not None else begin,
            'ton': note,
            'fermate': number < len(layout['fermatas']),
        })
    return out


def chain_lengths(flags):
    """Längen der Folgen aufeinanderfolgender wahrer Werte."""
    lengths, run = [], 0
    for flag in flags:
        if flag:
            run += 1
        elif run:
            lengths.append(run)
            run = 0
    return lengths + [run] if run else lengths


def count_opening(counts, src, groups):
    """Zählt die Bewegung der Unterstimmen auf den zweiten Achteln der Schläge,
    getrennt nach erster Zeile und übrigen Zeilen, in die Zählungen eines Satzes:

      'achtel_zeile1', 'achtel_rest':  'bewegt' (eine Unterstimme setzt ein) | 'ruhig'
      'bass_anfang':                   'einsatz' | 'kein': der Bass in den ersten
                                       zwei Schlägen des Chorals
      'basskette_zeile1':              'kette' | 'frei': Schläge der ersten Zeile
                                       in einer Bass-Kette (BASS_CHAIN)
      'basskette_zeile1_satz':         'ja' | 'nein': der Satz hat eine solche Kette

    Die erste Zeile und die ersten zwei Schläge zählen außerdem getrennt nach
    Chorälen mit und ohne Auftakt ('achtel_zeile1_auftakt', '..._volltakt',
    'bass_anfang_auftakt', '..._volltakt'), und der Auftakt selbst
    ('auftakt_achtel': 'bewegt' | 'ruhig' auf seiner zweiten Achtel).

    Ein Choral mit einer einzigen Zeile (bei zwei geretteten Chorälen steht
    nur die Schlussfermate) hat keine Zeilengliederung: Er zählt nur bei den
    ersten zwei Schlägen mit. groups: die Gruppen des Satzes je Sechzehntel."""
    layout = analyze_source(src)
    starts = layout['phrase_start_steps']
    ends = starts[1:] + [len(layout['step_tokens'])]
    several = len(starts) > 1
    upbeat = metric_positions(src)[2]
    start = '_auftakt' if upbeat else '_volltakt'
    for line, (begin, end) in enumerate(zip(starts, ends)):
        bass_flags = []
        for step in range(begin, min(end, len(groups))):
            group = groups[step]
            if len(group) != 4 or layout['measure_pos'][step] % 4 != 2:
                continue
            bass = group[3] not in ('_', 'R')
            bass_flags.append(bass)
            moving = any(group[voice] not in ('_', 'R') for voice in (1, 2, 3))
            if several:
                counts['achtel_zeile1' if line == 0 else 'achtel_rest']['bewegt' if moving else 'ruhig'] += 1
                if line == 0:
                    counts['achtel_zeile1' + start]['bewegt' if moving else 'ruhig'] += 1
            if line == 0 and (step - begin) // 4 < 2:
                counts['bass_anfang']['einsatz' if bass else 'kein'] += 1
                counts['bass_anfang' + start]['einsatz' if bass else 'kein'] += 1
            if step < upbeat:
                counts['auftakt_achtel']['bewegt' if moving else 'ruhig'] += 1
        if line == 0 and several:
            chained = sum(n for n in chain_lengths(bass_flags) if n >= BASS_CHAIN)
            counts['basskette_zeile1']['kette'] += chained
            counts['basskette_zeile1']['frei'] += len(bass_flags) - chained
            counts['basskette_zeile1_satz']['ja' if chained else 'nein'] += 1


def count_endings(counts, src, endings, beats, on_final):
    """Zählt die Zeilenschlüsse eines Satzes (line_endings_of) in seine Zählungen.
    Die Gruppe ist der Modus des Tonart-Tokens (harmony.MODES):

      'zeilenschluss_<Modus>':  Stufe des Klangs, mit dem die Zeile endet
      'mehrfach_III_<Modus>':   'ja' | 'nein': zwei oder mehr Zeilen des Satzes
                                enden auf der III. Stufe
      'schluss_moll_quinte':    Stufe des Schlussklangs, wenn die Lesart Moll
                                ist und die Melodie auf ihrer Quinte endet
      'schluss_phrygisch':      'formel' (Schluss in Grundstellung auf dem
                                Grundton, erreicht aus PHRYGIAN_ROUTES),
                                'grundton' (dort, aber auf anderem Weg), 'anders'
      'fermatenschlag':         'gleich' | 'anders': Steht auf dem Schlag, auf
                                dem der Schlusston einsetzt, schon die Stufe,
                                mit der die Zeile endet?

    beats: Klänge je Schlag (Analysis.beats); on_final: Der Satz schließt in
    Grundstellung auf dem Grundton des Tonart-Tokens."""
    if not endings:
        return
    tonic, mode = parse_key(src)
    group = parse_mode(src)[1]
    for ending in endings:
        counts['zeilenschluss_' + group][ending['stufe']] += 1
        beat = beats.get(ending['schritt'])
        if beat is not None and ending['fermate']:
            on_beat = DEGREES[mode][(beat[2] - tonic) % 12] if beat[2] is not None else 'x'
            counts['fermatenschlag']['gleich' if on_beat == ending['stufe'] else 'anders'] += 1
    several = sum(ending['stufe'] == 'III' for ending in endings) >= 2
    counts['mehrfach_III_' + group]['ja' if several else 'nein'] += 1
    last = endings[-1]
    if mode == 'minor' and last['sopran'] == '5':
        counts['schluss_moll_quinte'][last['stufe']] += 1
    if group == 'phrygian':
        counts['schluss_phrygisch']['anders' if not on_final
                                    else 'formel' if last['davor'] in PHRYGIAN_ROUTES else 'grundton'] += 1


# ====== ANALYSE EINES SATZES ======

class Analysis:
    """Zählungen eines einzelnen Satzes; summierbar über mehrere Sätze."""

    def __init__(self):
        self.counts = collections.defaultdict(collections.Counter)
        self.steps = 0
        self.rule_scores = []   # Regel-Score je Satz (pro 100 Sechzehntel)
        self.beats = {}         # Schrittindex -> (Tonklassenmenge, Bass, Grundton); nur Einzelsatz
        self.endings = []       # der Schluss jeder Zeile (line_endings_of); nur Einzelsatz

    def merge(self, other):
        for key, counter in other.counts.items():
            self.counts[key].update(counter)
        self.steps += other.steps
        self.rule_scores.extend(other.rule_scores)
        return self

    def share(self, key, name):
        total = sum(self.counts[key].values())
        return self.counts[key][name] / total if total else float('nan')


def analyze(src, target):
    """Alle Zählungen für einen Satz (Quelle + Zielsequenz in 'S A T B ;')."""
    a = Analysis()
    c = a.counts
    tonic, mode = parse_key(src)
    steps = parse_grid(target.split())
    snd = sounding(steps)
    a.steps = len(steps)
    a.rule_scores.append(100 * rule_violation_score(target.split(), *rule_key(src)) / num_steps(src))
    c['dissonanz'].update(dissonance_counts(steps))

    # Einsätze und Melodik der Unterstimmen
    prev = [None] * 4
    for cur, onset in snd:
        for v in (1, 2, 3):
            if not onset[v]:
                continue
            c['einsaetze'][VOICES[v]] += 1
            if cur[v] is not None and prev[v] is not None:
                c['melodik_' + VOICES[v]][interval_bucket(cur[v] - prev[v])] += 1
            prev[v] = cur[v]

    # Rhythmus-Muster je vollständigem Schlag (vier Sechzehntel)
    i = 0
    while i < len(steps):
        pos = steps[i][1]
        if pos % 4 == 0 and i + 3 < len(steps) and steps[i + 3][1] == pos + 3:
            for v in (1, 2, 3):
                c['rhythmus_' + VOICES[v]][''.join('x' if snd[i + k][1][v] else '.' for k in range(4))] += 1
            c['rhythmus_komposit'][''.join('x' if any(snd[i + k][1]) else '.' for k in range(4))] += 1
            i += 4
        else:
            i += 1

    # Häufung: Klänge ohne Terzschichtung im Achtel-Raster (Schlag, zweite
    # Achtel) in Folge. 'kette': Schlag, Achtel und nächster Schlag; an der
    # Fermate: der Schlag davor und seine zweite Achtel.
    run = 0
    for i, (cur, onset) in enumerate(snd):
        pos = steps[i][1]
        if pos % 2:
            continue
        before = run
        run = run + 1 if None not in cur and classify(cur)[0] == DISSONANT else 0
        if pos % 4 == 0:
            if run >= 3:
                c['haeufung']['kette'] += 1
            if steps[i][2] and onset[0]:
                c['kadenz_vorklang']['unklar' if before >= 2 else 'klar'] += 1

    # Schwere und leichte Schläge (token_format.beat_weight): Einsätze der Unterstimmen auf dem
    # Schlag und auf der zweiten Achtel danach
    positions, _, _ = metric_positions(src)
    meter = meter_of(src)
    weights = [beat_weight(position, meter) for position in positions[:len(snd)]]
    for i, weight in enumerate(weights):
        if weight is None:
            continue
        c['schlaege'][weight] += 1
        c['einsaetze_schlag'][weight] += sum(snd[i][1][1:])
        if i + 2 < len(snd):
            c['achtel_nach_' + weight]['bewegt' if any(snd[i + 2][1][1:]) else 'ruhig'] += 1

    # Klänge je metrischer Ebene; Akkordfolge auf den Schlägen
    prev_beat, prev_root = None, False     # False: noch kein Schlag davor
    for i, (cur, onset) in enumerate(snd):
        pos = steps[i][1]
        level = 'schlag' if pos % 4 == 0 else 'achtel' if pos % 2 == 0 else 'sechzehntel'
        if level != 'schlag' and not any(onset):
            continue  # abseits der Schläge nur Zeitpunkte, an denen etwas einsetzt
        if None in cur:
            continue
        klass, root = classify(cur)
        c['klang_' + level][klass] += 1
        if level != 'schlag':
            continue
        pcs = frozenset(p % 12 for p in cur)
        bass_pc = cur[3] % 12
        weight = weights[i] if i < len(weights) else None
        if weight is not None:
            c['klang_schlag_' + weight]['dissonant' if klass == DISSONANT else 'terzklang'] += 1
            if prev_beat is not None:
                c['wechsel_' + weight]['Wechsel' if pcs != prev_beat else 'gleich'] += 1
        if root is not None:
            if klass in ('Dur', 'Moll'):
                doubled = [k for k, n in collections.Counter((p - root) % 12 for p in cur).items() if n >= 2]
                if len(doubled) == 1:
                    c['verdopplung_' + klass][{0: 'Grundton', 3: 'Terz', 4: 'Terz', 7: 'Quinte'}[doubled[0]]] += 1
                c['umkehrung'][{0: 'Grundstellung', 3: 'Sextakkord', 4: 'Sextakkord',
                                7: 'Quartsextakkord'}.get((bass_pc - root) % 12, '?')] += 1
            if tonic is not None:
                c['stufe_' + mode][f"{(root - tonic) % 12}:{klass}"] += 1
        if prev_beat is not None:
            c['harmonischer_rhythmus']['Wechsel' if pcs != prev_beat else 'gleich'] += 1
        # Kadenz: Klang an der Fermate und der Grundtonschritt dorthin
        if steps[i][2]:
            if klass in ('Dur', 'Moll'):
                c['fermate_umkehrung']['Grundstellung' if bass_pc == root else 'Umkehrung'] += 1
            if prev_root is not False:
                move = (root - prev_root) % 12 if root is not None and prev_root is not None else None
                c['kadenz'][{5: 'Quintfall', 7: 'Quartfall', 2: 'Sekunde auf', 1: 'Sekunde auf',
                             10: 'Sekunde ab', 11: 'Sekunde ab', 0: 'gleich'}.get(move, 'sonst')] += 1
        prev_beat, prev_root = pcs, root
        a.beats[i] = (pcs, bass_pc, root)

    # Schlussklang: der Klang beim letzten Einsatz
    last = max((i for i, (_, onset) in enumerate(snd) if any(onset)), default=-1)
    on_tonic = False
    if last >= 0 and None not in snd[last][0]:
        cur = snd[last][0]
        klass, root = classify(cur)
        home = parse_mode(src)[0]     # Grundton der Tonart: in einer Kirchentonart nicht die Tonika der Lesart
        on_tonic = root is not None and root == home and cur[3] % 12 == home
        c['schluss'][f"Tonika-{klass}" if on_tonic else f"anderes: {klass}"] += 1
        c['schluss_terz'][third_quality(cur)] += 1

    a.endings = line_endings_of(src, target)
    count_endings(c, src, a.endings, a.beats, on_tonic)
    count_opening(c, src, [toks for toks, _, _ in steps])
    return a


def tvd(a, b):
    """Totalvariationsabstand zweier Zählungen (0 = gleich verteilt, 1 = disjunkt)."""
    ta, tb = sum(a.values()) or 1, sum(b.values()) or 1
    return 0.5 * sum(abs(a.get(k, 0) / ta - b.get(k, 0) / tb) for k in set(a) | set(b))


# ====== KENNZAHLEN ======

# (Schlüssel, Beschreibung, Einheit, Rolle); Rolle 'ziel' = soll in Bachs Streubereich liegen,
# 'max' = soll Bachs oberen Rand nicht überschreiten, 'info' = nur zur Einordnung
METRICS = [
    ('achtelbewegung', 'Achtelbewegung: Schläge mit Einsatz auf der zweiten Achtel (alle Stimmen)', '%', 'ziel'),
    ('einsaetze', 'Einsätze in A+T+B pro 16 Sechzehntel', '', 'ziel'),
    ('schlag_dissonant', 'Dissonanter Klang auf dem Schlag', '%', 'ziel'),
    ('achtel_dissonant', 'Dissonanter Klang auf unbetonter Achtel (bei Einsatz)', '%', 'ziel'),
    ('dissonanz_kette', 'Schlag, zweite Achtel und nächster Schlag ohne Terzklang, pro 100 Sechzehntel', '', 'max'),
    ('kadenz_unklar', 'Schlag vor der Fermate samt zweiter Achtel ohne Terzklang', '%', 'max'),
    ('d1_leicht', 'Dissonanz ohne Schrittauflösung, leichte Zeit, pro 100 Sechzehntel', '', 'max'),
    ('d2_leicht', 'Sprung in Dissonanz gegen liegende Stimme, leichte Zeit, pro 100', '', 'max'),
    ('d1_schwer', 'Dissonanz ohne Schrittauflösung, schwere Zeit, pro 100', '', 'max'),
    ('d2_schwer', 'Sprung in Dissonanz gegen liegende Stimme, schwere Zeit, pro 100', '', 'max'),
    ('schluss_tonika_dur', 'Schlussklang ist Tonika in Dur', '%', 'ziel'),
    ('schluss_mollterz', 'Schlussklang mit Mollterz', '%', 'max'),
    ('regel_score', 'Regel-Score pro 100 Sechzehntel (Median; geht in die Suche ein)', '', 'ziel'),
    ('bass_schritt', 'Bass schreitet stufenweise fort', '%', 'ziel'),
    ('bass_tonwdh', 'Tonwiederholungen im Bass', '%', 'ziel'),
    ('grundton_verdoppelt', 'Grundton verdoppelt (Dur-Dreiklänge auf dem Schlag)', '%', 'ziel'),
    ('stufe_I_dur', 'Tonika-Dreiklang in Dur-Chorälen (Anteil der Schlagklänge)', '%', 'ziel'),
    ('stufe_V_dur', 'Dominant-Dreiklang in Dur-Chorälen', '%', 'ziel'),
    ('dur_dreiklang_dur', 'Dur-Dreiklänge in Dur-Chorälen (alle Stufen)', '%', 'ziel'),
    ('septakkorde', 'Septakkorde auf dem Schlag (Anteil der Schlagklänge)', '%', 'ziel'),
    ('harm_wechsel', 'Klangwechsel von Schlag zu Schlag', '%', 'ziel'),
    ('fermate_grundstellung', 'Fermatenklang in Grundstellung (Dreiklänge)', '%', 'ziel'),
    ('kadenz_quintfall', 'Quintfall des Grundtons in die Fermate (V–I)', '%', 'ziel'),
    # Zeilenschlüsse (count_endings): der Klang, mit dem die Zeile endet
    ('zeile_III_dur', 'Zeilenschluss auf der III. Stufe, Dur-Choräle', '%', 'ziel'),
    ('zeile_III_moll', 'Zeilenschluss auf der III. Stufe, Moll-Choräle', '%', 'ziel'),
    ('mehrfach_III_dur', 'Sätze mit zwei oder mehr Zeilenschlüssen auf der III. Stufe, Dur', '%', 'ziel'),
    ('mehrfach_III_moll', 'Sätze mit zwei oder mehr Zeilenschlüssen auf der III. Stufe, Moll', '%', 'ziel'),
    ('schluss_quinte_V', 'Moll-Lesart, Melodie endet auf der Quinte: Schlussklang auf der V. Stufe', '%', 'ziel'),
    ('schluss_phrygisch', 'Phrygische Choräle: Schluss in Grundstellung auf dem Grundton', '%', 'ziel'),
    ('schluss_phrygisch_formel', 'Phrygische Choräle: dieser Schluss, erreicht von der i., ii. oder II. Stufe', '%',
     'ziel'),
    # Choralanfang (count_opening): Einsätze der Unterstimmen auf der zweiten Achtel der Schläge
    ('achtel_zeile1', 'Achtelbewegung der Unterstimmen in der ersten Zeile', '%', 'ziel'),
    ('achtel_rest', 'Achtelbewegung der Unterstimmen in den übrigen Zeilen', '%', 'ziel'),
    ('bass_anfang', 'Bass-Einsatz auf der zweiten Achtel, erste zwei Schläge des Chorals', '%', 'ziel'),
    ('basskette_zeile1', 'Schläge der ersten Zeile in Bass-Ketten (ab vier Achteln in Folge)', '%', 'ziel'),
    ('basskette_zeile1_saetze', 'Sätze mit einer solchen Bass-Kette in der ersten Zeile', '%', 'ziel'),
    # derselbe Anfang, getrennt nach Chorälen mit und ohne Auftakt
    ('achtel_zeile1_auftakt', 'Achtelbewegung in der ersten Zeile, Choräle mit Auftakt', '%', 'ziel'),
    ('achtel_zeile1_volltakt', 'Achtelbewegung in der ersten Zeile, Choräle ohne Auftakt', '%', 'ziel'),
    ('bass_anfang_auftakt', 'Bass-Einsatz auf der zweiten Achtel, erste zwei Schläge, mit Auftakt', '%', 'ziel'),
    ('bass_anfang_volltakt', 'Bass-Einsatz auf der zweiten Achtel, erste zwei Schläge, ohne Auftakt', '%', 'ziel'),
    ('auftakt_achtel', 'Auftakt: eine Unterstimme setzt auf seiner zweiten Achtel ein', '%', 'ziel'),
    # der Schlag im Takt (token_format.beat_weight): schwer ist die Eins, in 4/4 auch die Drei
    ('einsatz_schwer', 'Einsätze der Unterstimmen je schwerem Schlag', '', 'ziel'),
    ('einsatz_leicht', 'Einsätze der Unterstimmen je leichtem Schlag', '', 'ziel'),
    ('achtel_nach_schwer', 'Achtelbewegung der Unterstimmen nach schwerem Schlag', '%', 'ziel'),
    ('achtel_nach_leicht', 'Achtelbewegung der Unterstimmen nach leichtem Schlag', '%', 'ziel'),
    ('wechsel_schwer', 'Klangwechsel zum schweren Schlag', '%', 'ziel'),
    ('wechsel_leicht', 'Klangwechsel zum leichten Schlag', '%', 'ziel'),
    ('dissonant_schwer', 'Dissonanter Klang auf schwerem Schlag', '%', 'ziel'),
    ('dissonant_leicht', 'Dissonanter Klang auf leichtem Schlag', '%', 'ziel'),
]

# Kontrollgrößen: (Schlüssel in evaluate, Zähler und Nenner in agreement, Beschreibung)
CONTROLS = [
    ('gleicher_grundton', 'grundton', 'n_grundton', 'gleicher Akkordgrundton wie Bachs Satz, je Schlag'),
    ('gleiche_tonklassen', 'tonklassen', 'n', 'gleiche Tonklassenmenge wie Bachs Satz'),
    ('gleicher_bass', 'bass', 'n', 'gleiche Bass-Tonklasse wie Bachs Satz'),
    ('zeilenschluss', 'zeilen', 'n_zeilen', 'Zeilenschluss auf Bachs Stufe (Grundton und Terz)'),
]

# Abstände der Verteilungen zu Bachs Satz derselben Choräle (TVD): (Schlüssel, Beschreibung)
DISTANCES = [
    ('rhythmus_komposit', 'Rhythmus-Muster je Schlag'),
    ('klang_schlag', 'Klangklassen auf dem Schlag'),
    ('stufe_major', 'Stufen in Dur'),
    ('stufe_minor', 'Stufen in Moll'),
    ('zeilenschluss_major', 'Stufen der Zeilenschlüsse, Dur-Choräle'),
    ('zeilenschluss_minor', 'Stufen der Zeilenschlüsse, Moll-Choräle'),
    ('zeilenschluss_kirchenton', 'Stufen der Zeilenschlüsse, Kirchentonarten'),
]


def headline(a):
    """Kennzahlen aus (summierten) Zählungen."""
    c = a.counts
    steps = max(1, a.steps)
    diss = c['dissonanz']
    major_total = sum(c['stufe_major'].values())
    major_triads = sum(n for name, n in c['stufe_major'].items() if name.endswith(':Dur'))
    beat_total = sum(c['klang_schlag'].values())
    nan = float('nan')
    return {
        'achtelbewegung': 100 * a.share('rhythmus_komposit', 'x.x.'),
        'einsaetze': 16 * sum(c['einsaetze'].values()) / steps,
        'schlag_dissonant': 100 * a.share('klang_schlag', DISSONANT),
        'achtel_dissonant': 100 * a.share('klang_achtel', DISSONANT),
        'dissonanz_kette': 100 * c['haeufung']['kette'] / steps,
        'kadenz_unklar': 100 * a.share('kadenz_vorklang', 'unklar'),
        'd1_leicht': 100 * diss['D1_leicht'] / steps,
        'd2_leicht': 100 * diss['D2_leicht'] / steps,
        'd1_schwer': 100 * diss['D1_schwer'] / steps,
        'd2_schwer': 100 * diss['D2_schwer'] / steps,
        'schluss_tonika_dur': 100 * a.share('schluss', 'Tonika-Dur'),
        'schluss_mollterz': 100 * a.share('schluss_terz', 'Mollterz'),
        'regel_score': statistics.median(a.rule_scores) if a.rule_scores else float('nan'),
        'bass_schritt': 100 * a.share('melodik_B', 'Schritt'),
        'bass_tonwdh': 100 * a.share('melodik_B', 'Tonwdh'),
        'grundton_verdoppelt': 100 * a.share('verdopplung_Dur', 'Grundton'),
        'stufe_I_dur': 100 * a.share('stufe_major', '0:Dur'),
        'stufe_V_dur': 100 * a.share('stufe_major', '7:Dur'),
        'dur_dreiklang_dur': 100 * major_triads / major_total if major_total else float('nan'),
        'septakkorde': (100 * sum(c['klang_schlag'][name] for name in SEVENTH_CHORDS) / beat_total
                        if beat_total else float('nan')),
        'harm_wechsel': 100 * a.share('harmonischer_rhythmus', 'Wechsel'),
        'fermate_grundstellung': 100 * a.share('fermate_umkehrung', 'Grundstellung'),
        'kadenz_quintfall': 100 * a.share('kadenz', 'Quintfall'),
        'zeile_III_dur': 100 * a.share('zeilenschluss_major', 'III'),
        'zeile_III_moll': 100 * a.share('zeilenschluss_minor', 'III'),
        'mehrfach_III_dur': 100 * a.share('mehrfach_III_major', 'ja'),
        'mehrfach_III_moll': 100 * a.share('mehrfach_III_minor', 'ja'),
        'schluss_quinte_V': 100 * a.share('schluss_moll_quinte', 'V'),
        'schluss_phrygisch': 100 - 100 * a.share('schluss_phrygisch', 'anders'),
        'schluss_phrygisch_formel': 100 * a.share('schluss_phrygisch', 'formel'),
        'achtel_zeile1': 100 * a.share('achtel_zeile1', 'bewegt'),
        'achtel_rest': 100 * a.share('achtel_rest', 'bewegt'),
        'bass_anfang': 100 * a.share('bass_anfang', 'einsatz'),
        'basskette_zeile1': 100 * a.share('basskette_zeile1', 'kette'),
        'basskette_zeile1_saetze': 100 * a.share('basskette_zeile1_satz', 'ja'),
        'achtel_zeile1_auftakt': 100 * a.share('achtel_zeile1_auftakt', 'bewegt'),
        'achtel_zeile1_volltakt': 100 * a.share('achtel_zeile1_volltakt', 'bewegt'),
        'bass_anfang_auftakt': 100 * a.share('bass_anfang_auftakt', 'einsatz'),
        'bass_anfang_volltakt': 100 * a.share('bass_anfang_volltakt', 'einsatz'),
        'auftakt_achtel': 100 * a.share('auftakt_achtel', 'bewegt'),
        'einsatz_schwer': c['einsaetze_schlag']['schwer'] / c['schlaege']['schwer'] if c['schlaege']['schwer'] else nan,
        'einsatz_leicht': c['einsaetze_schlag']['leicht'] / c['schlaege']['leicht'] if c['schlaege']['leicht'] else nan,
        'achtel_nach_schwer': 100 * a.share('achtel_nach_schwer', 'bewegt'),
        'achtel_nach_leicht': 100 * a.share('achtel_nach_leicht', 'bewegt'),
        'wechsel_schwer': 100 * a.share('wechsel_schwer', 'Wechsel'),
        'wechsel_leicht': 100 * a.share('wechsel_leicht', 'Wechsel'),
        'dissonant_schwer': 100 * a.share('klang_schlag_schwer', 'dissonant'),
        'dissonant_leicht': 100 * a.share('klang_schlag_leicht', 'dissonant'),
    }


def church_mode_endings(a):
    """Stufen der Zeilenschlüsse aller Choräle in einer Kirchentonart, je
    Modus getrennt benannt ('phrygian:V')."""
    total = collections.Counter()
    for mode in CHURCH_MODES:
        for degree, n in a.counts['zeilenschluss_' + mode].items():
            total[f'{mode}:{degree}'] += n
    return total


def agreement(model_analyses, bach_analysis):
    """Übereinstimmung mit Bachs eigenem Satz derselben Melodie als Zählungen.
    Je Schlag: gleicher Akkordgrundton ('grundton' von 'n_grundton' Schlägen,
    auf denen beide Sätze einen Terzklang haben), gleiche Tonklassenmenge und
    gleiche Bass-Tonklasse ('tonklassen', 'bass' von 'n').
    Je Zeile: Der Klang, mit dem sie endet, hat Grundton und Terz wie bei Bach
    ('zeilen' von 'n_zeilen' Zeilen, die bei Bach auf einem Terzklang enden)."""
    root = n_root = same = bass = n = lines = n_lines = 0
    for m in model_analyses:
        for i, (pcs, bass_pc, r) in m.beats.items():
            ref = bach_analysis.beats.get(i)
            if ref is None:
                continue
            n += 1
            same += pcs == ref[0]
            bass += bass_pc == ref[1]
            if r is not None and ref[2] is not None:
                n_root += 1
                root += r == ref[2]
        for ending, wanted in zip(m.endings, bach_analysis.endings):
            if wanted['klang'] is not None:
                n_lines += 1
                lines += ending['klang'] == wanted['klang']
    return collections.Counter(grundton=root, n_grundton=n_root, tonklassen=same, bass=bass, n=n,
                               zeilen=lines, n_zeilen=n_lines)


def control_rates(counts):
    """Die Kontrollgrößen in Prozent, in der Reihenfolge von CONTROLS, aus den
    Zählungen von agreement."""
    return tuple(100 * counts[hits] / max(1, counts[total]) for _, hits, total, _ in CONTROLS)


def with_bach(chorales):
    """Die Einträge, zu denen Bachs Satz vorliegt. Eine Melodie ohne Satz von
    Bach (chorale_harmonizer.py --extra) lässt sich harmonisieren, aber mit
    nichts vergleichen."""
    return [entry for entry in chorales if entry.get('bach')]


def evaluate(chorales):
    """chorales: Liste von {'src', 'bach', 'outs': [...]}.
    Returns dict mit Kennzahlen des Modells und Bachs auf denselben Chorälen,
    Übereinstimmung und Verteilungsabständen."""
    model_total, bach_total = Analysis(), Analysis()
    agree = collections.Counter()
    chorales = with_bach(chorales)
    for entry in chorales:
        bach = analyze(entry['src'], entry['bach'])
        outs = [analyze(entry['src'], out) for out in entry['outs']]
        bach_total.merge(bach)
        for o in outs:
            model_total.merge(o)
        agree.update(agreement(outs, bach))
    distances = {key: tvd(model_total.counts[key], bach_total.counts[key])
                 for key in ('rhythmus_komposit', 'rhythmus_A', 'rhythmus_T', 'rhythmus_B',
                             'klang_schlag', 'klang_achtel', 'stufe_major', 'stufe_minor',
                             'melodik_A', 'melodik_T', 'melodik_B')}
    # Zeilenschlüsse: nur für die Gruppen, die es unter den Chorälen gibt (sonst NaN)
    for key, model, bach in (('zeilenschluss_major', model_total.counts['zeilenschluss_major'],
                              bach_total.counts['zeilenschluss_major']),
                             ('zeilenschluss_minor', model_total.counts['zeilenschluss_minor'],
                              bach_total.counts['zeilenschluss_minor']),
                             ('zeilenschluss_kirchenton', church_mode_endings(model_total),
                              church_mode_endings(bach_total))):
        distances[key] = tvd(model, bach) if model and bach else float('nan')
    result = {
        'modell': headline(model_total),
        'bach': headline(bach_total),
        'kontrolle': dict(zip((key for key, _, _, _ in CONTROLS), control_rates(agree))),
        'abstand': distances,
        'n_chorales': len(chorales),
        'n_outputs': sum(len(e['outs']) for e in chorales),
    }
    return result


# ====== BACHS STREUBEREICH ======

_bach_analyses = {}


def bach_analyses():
    """Analysen aller Bach-Choräle der Datendatei in Originaltonart (einmal
    je Prozess und Datei)."""
    if C.RAW_DATA_FILE not in _bach_analyses:
        raw = json.loads(Path(C.RAW_DATA_FILE).read_text(encoding='utf-8'))
        _bach_analyses[C.RAW_DATA_FILE] = [analyze(*raw[i]) for i in range(6, len(raw), 12)]
    return _bach_analyses[C.RAW_DATA_FILE]


def spread_note(n):
    """Satz zur Tabelle: woraus Bachs Streubereich gezogen ist."""
    return f"Bachs Streuung: 5–95 % über 300 zufällige Gruppen von {n} der {len(bach_analyses())} Bach-Choräle"


def bach_spread(group_size, samples=300, seed=0, low=0.05, high=0.95):
    """5-95-%-Bereich jeder Kennzahl über zufällige Gruppen von group_size
    Bach-Chorälen — so stark schwankt Bach selbst bei dieser Stichprobengröße."""
    analyses = bach_analyses()
    rng = random.Random(seed)
    values = collections.defaultdict(list)
    for _ in range(samples):
        total = Analysis()
        for a in rng.sample(analyses, min(group_size, len(analyses))):
            total.merge(a)
        for key, value in headline(total).items():
            values[key].append(value)
    spread = {}
    for key, vals in values.items():
        vals = sorted(v for v in vals if v == v)
        # eine Kennzahl, die in keiner Gruppe zählbar ist (etwa phrygische Choräle
        # in sehr kleinen Gruppen), hat keinen Bereich
        spread[key] = ((vals[int(low * (len(vals) - 1))], vals[int(high * (len(vals) - 1))]) if vals
                       else (float('nan'), float('nan')))
    return spread


# ====== AUSGABE ======

def fmt(value, unit=''):
    if value != value:
        return '–'
    return f"{value:.1f} %" if unit == '%' else f"{value:.2f}"


def verdict(value, lo, hi, role):
    if role == 'info' or value != value or lo != lo:
        return ''
    if role == 'max':
        return '' if value <= hi else ' ↑'
    return '' if lo <= value <= hi else (' ↑' if value > hi else ' ↓')


def print_report(results, labels, spread, markdown=False):
    """Tabelle: Kennzahl | Bach | Bachs Streuung | je Ergebnis eine Spalte.
    ↑/↓ markiert Werte außerhalb von Bachs Streubereich."""
    bach = results[0]['bach']
    header = ['Kennzahl', 'Bach', 'Bachs Streuung'] + labels
    rows = []
    for key, text, unit, role in METRICS:
        lo, hi = spread[key]
        digits = 1 if unit == '%' else 2
        row = [text, fmt(bach[key], unit), f"{lo:.{digits}f}–{fmt(hi, unit)}" if lo == lo else '–']
        for r in results:
            value = r['modell'][key]
            row.append(fmt(value, unit) + verdict(value, lo, hi, role))
        rows.append(row)
    for key, _, _, text in CONTROLS:
        rows.append([f'Kontrolle: {text}', '–', '–'] + [fmt(r['kontrolle'][key], '%') for r in results])
    for key, text in DISTANCES:
        values = [r['abstand'][key] for r in results]
        if any(value == value for value in values):
            rows.append([f'Abstand zu Bach: {text} (TVD)', '–', '–']
                        + [f"{value:.3f}" if value == value else '–' for value in values])
    if markdown:
        print('| ' + ' | '.join(header) + ' |')
        print('|' + '---|' * len(header))
        for row in rows:
            print('| ' + ' | '.join(row) + ' |')
    else:
        widths = [max(len(header[k]), *(len(row[k]) for row in rows)) for k in range(len(header))]
        print('  '.join(h.ljust(w) for h, w in zip(header, widths)))
        for row in rows:
            print('  '.join(cell.ljust(w) for cell, w in zip(row, widths)))


def load_result(path):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    if isinstance(data, list):  # nur die Choralliste, ohne 'meta'
        data = {'meta': {}, 'chorales': data}
    return data


def data_file_of(paths):
    """Datendatei, zu der eine Messung gehört (paths: eine Messdatei oder
    mehrere durch Komma getrennt; es gilt die erste). Eine Messung, die sie
    nicht nennt, gehört zu config.LEGACY_DATA_FILE."""
    first = paths.split(',')[0] if isinstance(paths, str) else paths[0]
    return load_result(first).get('meta', {}).get('data_file') or C.LEGACY_DATA_FILE


def load_pooled(paths):
    """Eine Messdatei, oder mehrere Messungen derselben Einstellung (Liste
    oder durch Komma getrennt), etwa mit verschiedenen Seeds: Dann stehen je
    Choral die Sätze aller Dateien beisammen. Die Dateien müssen dieselben
    Choräle in derselben Reihenfolge enthalten."""
    parts = [load_result(p) for p in (paths.split(',') if isinstance(paths, str) else paths)]
    chorales = [dict(entry, outs=list(entry['outs'])) for entry in parts[0]['chorales']]
    for other in parts[1:]:
        if [(e['src'], e['bach']) for e in other['chorales']] != [(e['src'], e['bach']) for e in chorales]:
            raise ValueError("Zusammenlegen geht nur für Messungen derselben Choräle in derselben Reihenfolge.")
        for entry, more in zip(chorales, other['chorales']):
            entry['outs'].extend(more['outs'])
    return {'meta': parts[0].get('meta', {}), 'chorales': chorales}


def pooled_label(paths):
    """Spaltenkopf: Name der ersten Datei, bei mehreren die Anzahl dahinter."""
    names = paths.split(',')
    return Path(names[0]).stem + (f" (+{len(names) - 1})" if len(names) > 1 else '')


def report(paths, markdown=False, keys=None):
    """Je Eintrag von paths eine Spalte; ein Eintrag ist eine Messdatei oder
    mehrere derselben Einstellung, durch Komma getrennt (load_pooled).
    keys: Datendatei, deren Tonart-Tokens gelten sollen (with_keys); auch
    Bachs Streubereich wird dann aus ihr gezählt."""
    loaded = [load_pooled(p) for p in paths]
    if keys:
        for data in loaded:
            data['chorales'], changed, missing = with_keys(data['chorales'], keys)
            data['meta'] = dict(data['meta'], data_file=keys)
            print(f"Tonart-Tokens aus {keys}: bei {changed} von {len(data['chorales'])} Chorälen geändert"
                  + (f", {missing} stehen nicht in der Datei" if missing else ''))
    results = [evaluate(d['chorales']) for d in loaded]
    sources = [tuple(e['src'] for e in d['chorales']) for d in loaded]
    if len(set(sources)) > 1:
        print("Hinweis: Die Dateien enthalten unterschiedliche Choräle; die Bach-Spalte "
              "gehört zur ersten Datei.")
    n = results[0]['n_chorales']
    C.RAW_DATA_FILE = keys or data_file_of(paths[0])
    print(f"{n} Choräle; {spread_note(n)}\n")
    print_report(results, [pooled_label(p) for p in paths], bach_spread(n), markdown)
    return results


def sounding_pitches(target):
    """Ein Satz als klingende Tonhöhen je Sechzehntel (None ohne Satz): gleich
    für zwei Schreibweisen, die sich nur darin unterscheiden, ob ein Ton
    gehalten oder neu angeschlagen wird."""
    if not target:
        return None
    return tuple(tuple(pitches) for pitches, _ in sounding(parse_grid(target.split())))


def chorale_key(src, bach):
    """Woran die Vergleiche einen Choral erkennen: Melodie (die Quelle ohne
    ihr Tonart-Token) und Bach-Satz, wie er klingt. Das Token bleibt außen
    vor: Dateien mit geschätzter und mit gemessener Tonart nennen denselben
    Choral verschieden ('B:minor', 'F#:phrygian'), und die Kontrollgrößen
    hängen nicht an ihm. Ebenso die Schreibweise eines gehaltenen Tons: Die
    Datei mit Überbindungen (config.TIES_DATA_FILE) hält, was die Hauptdatei
    neu anschlägt, und die Kontrollgrößen zählen Klänge. In den Datendateien
    unterscheidet der Klang dieselben Choräle wie die Schreibweise."""
    return melody_of(src), sounding_pitches(bach)


def chorale_families(keys):
    """Melodiefamilie je Choral: {(Quelle, Bach-Satz): Kennung}. Bach hat viele
    Melodien mehrfach gesetzt, und der Melodie-Split hält ganze Familien
    zurück: Die 51 zurückgehaltenen Choräle sind 13 Melodien. Ein Choral, der
    nicht im Datensatz steht, bildet eine eigene Familie. Gesucht wird nach
    Melodie und Bach-Satz (chorale_key); keys: Paare (Quelle, Bach-Satz)."""
    from data_prep import ORIGINAL_KEY, melody_families
    raw = json.loads(Path(C.RAW_DATA_FILE).read_text(encoding='utf-8'))
    index = {chorale_key(*raw[12 * i + ORIGINAL_KEY]): i for i in range(len(raw) // 12)}
    family = {i: n for n, members in enumerate(melody_families(raw)) for i in members}
    return {key: family.get(index.get(chorale_key(*key)), ('einzeln', key)) for key in keys}


def paired_difference(path_a, path_b, samples=4000, seed=0, low=0.05, high=0.95, family_of=None):
    """Kontrollgrößen von B minus A in Prozentpunkten, mit Unsicherheit.

    path_a und path_b sind je eine Messdatei oder mehrere (Liste oder durch
    Komma getrennt): Mehrere Messungen derselben Einstellung, etwa mit
    verschiedenen Seeds, werden je Choral zusammengelegt.

    Verglichen wird auf den Chorälen, die in beiden Dateien stehen; erkannt
    werden sie an Melodie und Bach-Satz (chorale_key: nicht jede Messdatei
    trägt einen Index, und das Tonart-Token darf sich unterscheiden), zwei
    Choräle mit gleicher Melodie und gleichem Bach-Satz zählen als einer. Gepaarter Bootstrap: Die Choräle werden mit Zurücklegen
    gezogen und beide Dateien immer auf derselben Ziehung ausgewertet; so
    fällt heraus, dass manche Choräle für jedes Verfahren leicht und andere
    schwer sind. Der Bereich low-high der Differenzen zeigt, ob ein
    Unterschied außerhalb des Rauschens liegt (Choräle sind wenige, und jede
    Datei ist eine Stichprobe).

    Mehrere Sätze derselben Melodie sind nicht unabhängig: Was ein Verfahren
    an einer Melodie anders macht, macht es in allen ihren Sätzen. Deshalb
    gibt es einen zweiten Bereich, bei dem ganze Melodiefamilien gezogen
    werden (low_familien, high_familien); er ist der ehrlichere und meist
    etwas breiter. family_of: {(Quelle, Bach-Satz): Kennung}, sonst nach
    chorale_families aus dem Datensatz.

    Returns: {'n_chorales': n, 'n_familien': m, 'grundton' | 'tonklassen' | 'bass' | 'zeilen':
              {'a', 'b', 'differenz', 'low', 'high', 'low_familien', 'high_familien'}}."""
    names = sorted({name for _, hits, total, _ in CONTROLS for name in (hits, total)})

    def per_chorale(paths):
        """({Choral: Zählungen}, {Choral: (Quelle, Bach-Satz), wie die Datei ihn nennt})."""
        rows, named = {}, {}
        for path in (paths.split(',') if isinstance(paths, str) else paths):
            for entry in with_bach(load_result(path)['chorales']):
                bach = analyze(entry['src'], entry['bach'])
                c = agreement([analyze(entry['src'], out) for out in entry['outs']], bach)
                key = chorale_key(entry['src'], entry['bach'])
                named.setdefault(key, (entry['src'], entry['bach']))
                rows[key] = tuple(x + c[name] for x, name in zip(rows.get(key, (0,) * len(names)), names))
        return rows, named

    def rates(rows, picks):
        return control_rates(dict(zip(names, (sum(rows[k][i] for k in picks) for i in range(len(names))))))

    (a, named), (b, _) = per_chorale(path_a), per_chorale(path_b)
    # Reihenfolge nach der Quelle, wie A sie nennt: So zieht der Bootstrap dieselben Choräle,
    # gleich mit welchen Tonart-Tokens B gemessen ist.
    keys = sorted(set(a) & set(b), key=named.get)
    if not keys:
        raise ValueError("Die beiden Dateien haben keinen Choral gemeinsam.")
    if family_of is None:
        family_of = chorale_families(named[key] for key in keys)
    family_of = {chorale_key(*key): family for key, family in family_of.items()}
    members = {}
    for key in keys:
        members.setdefault(family_of[key], []).append(key)

    def bootstrap(units, rng):
        """Bereich low-high je Kontrollgröße, wenn die Einheiten (Listen von Chorälen) gezogen werden."""
        diffs = []
        for _ in range(samples):
            picks = [key for unit in (rng.choice(units) for _ in units) for key in unit]
            diffs.append([y - x for x, y in zip(rates(a, picks), rates(b, picks))])
        columns = [sorted(d[i] for d in diffs) for i in range(len(CONTROLS))]
        return [(column[round(low * (samples - 1))], column[round(high * (samples - 1))]) for column in columns]

    by_chorale = bootstrap([[key] for key in keys], random.Random(seed))
    by_family = bootstrap(list(members.values()), random.Random(seed + 1))
    base_a, base_b = rates(a, keys), rates(b, keys)
    result = {'n_chorales': len(keys), 'n_familien': len(members)}
    for i, (_, name, _, _) in enumerate(CONTROLS):
        result[name] = {'a': base_a[i], 'b': base_b[i], 'differenz': base_b[i] - base_a[i],
                        'low': by_chorale[i][0], 'high': by_chorale[i][1],
                        'low_familien': by_family[i][0], 'high_familien': by_family[i][1]}
    return result


def run_spread(paths):
    """Wie stark streuen die Kontrollgrößen zwischen einzelnen Läufen?

    Jede Messdatei enthält je Choral mehrere Fassungen; die k-ten Fassungen
    aller Choräle bilden zusammen einen Lauf. Die Standardabweichung über die
    Läufe (aller übergebenen Dateien derselben Einstellung) ist das Rauschen
    der Erzeugung bei festen Chorälen: Der Mittelwert aus n Läufen streut um
    sd / Wurzel(n), der Unterschied zweier Messungen mit n und m Läufen um
    sd * Wurzel(1/n + 1/m). Ein Unterschied unter dem Doppelten davon ist
    nicht von Zufall zu unterscheiden.

    Returns: {'laeufe': [(Datei, Kontrollgrößen in Prozent, in der Reihenfolge von CONTROLS), ...],
              'mittel': ebenso, 'sd': ebenso oder None bei nur einem Lauf}."""
    runs = []
    for path in (paths.split(',') if isinstance(paths, str) else paths):
        rows, seen = [], set()
        for entry in with_bach(load_result(path)['chorales']):
            key = chorale_key(entry['src'], entry['bach'])
            if key in seen:               # doppelter Choral zählt einmal, wie in paired_difference
                continue
            seen.add(key)
            bach = analyze(entry['src'], entry['bach'])
            rows.append([agreement([analyze(entry['src'], out)], bach) for out in entry['outs']])
        for k in range(min(len(row) for row in rows)):
            total = collections.Counter()
            for row in rows:
                total.update(row[k])
            runs.append((path, control_rates(total)))
    values = [r[1] for r in runs]
    columns = range(len(CONTROLS))
    return {'laeufe': runs,
            'mittel': tuple(statistics.mean(v[i] for v in values) for i in columns),
            'sd': tuple(statistics.stdev(v[i] for v in values) for i in columns) if len(values) > 1 else None}


BREAKDOWN_TABLES = ('vor_fermate', 'schlag', 'stufe', 'sopran')


def _count_beat(tables, confusion, mode, tonic, reference_root, root, keys):
    """Zählt einen Schlag in die Tabellen der Aufschlüsselung (agreement_breakdown,
    bach_vs_bach). keys: Tabellenname -> Schlüssel; die Stufe des Bezugsklangs kommt dazu."""
    hit = root == reference_root
    degree = DEGREES[mode][(reference_root - tonic) % 12]
    for name, key in (*keys.items(), ('stufe', (mode, degree))):
        tables[name][key][0] += hit
        tables[name][key][1] += 1
    if not hit:
        confusion[(mode, degree, DEGREES[mode][(root - tonic) % 12])] += 1


def agreement_breakdown(paths, onsets_only=False):
    """Wo weicht ein Satz von Bachs Satz ab? Gleicher Akkordgrundton je Schlag
    (nur Schläge, auf denen beide Sätze einen Terzklang haben), aufgeschlüsselt:

      'vor_fermate':  Schläge bis zur nächsten Fermate (0 = der Fermatenschlag,
                      5 = fünf und mehr, None = hinter der letzten Fermate)
      'schlag':       Schlag im Takt (0 = der erste)
      'stufe':        Stufe von Bachs Klang, (Modus, Stufe)
      'sopran':       setzt der Sopran auf dem Schlag neu ein?
      'verwechslung': Zähler (Modus, Bachs Stufe, Stufe des Satzes) der Abweichungen

    paths: eine oder mehrere Messdateien (Liste oder durch Komma getrennt).
    onsets_only: nur Schläge, auf denen der Sopran neu einsetzt; so zählt auch
    bach_vs_bach, die beiden Aufschlüsselungen sind dann vergleichbar.
    Returns dict Name -> {Schlüssel: [Treffer, Schläge]} bzw. Counter."""
    from token_format import analyze_source
    tables = {name: collections.defaultdict(lambda: [0, 0]) for name in BREAKDOWN_TABLES}
    confusion = collections.Counter()
    for path in (paths.split(',') if isinstance(paths, str) else paths):
        for entry in with_bach(load_result(path)['chorales']):
            src = entry['src']
            layout = analyze_source(src)
            tonic, mode = parse_key(src)
            if tonic is None:
                continue
            mode = 'minor' if mode == 'minor' else 'major'
            fermatas = sorted(layout['fermata_steps'])
            bach = analyze(src, entry['bach'])
            for out in entry['outs']:
                for i, (_, _, root) in analyze(src, out).beats.items():
                    ref = bach.beats.get(i)
                    if ref is None or root is None or ref[2] is None:
                        continue
                    if onsets_only and layout['step_tokens'][i] == '_':
                        continue
                    ahead = next((f for f in fermatas if f >= i), None)
                    _count_beat(tables, confusion, mode, tonic, ref[2], root, {
                        'vor_fermate': None if ahead is None else min(5, (ahead - i) // 4),
                        'schlag': layout['measure_pos'][i] // 4, 'sopran': layout['step_tokens'][i] != '_'})
    result = {name: dict(table) for name, table in tables.items()}
    result['verwechslung'] = confusion
    return result


def print_breakdown(result, reference="Bachs Satz", degree_of="von Bachs Klang", arrow="Bach → Satz"):
    def line(label, cell):
        return f"  {label:28s} {100 * cell[0] / max(1, cell[1]):5.1f} %   ({cell[1]} Schläge)"

    print(f"Gleicher Akkordgrundton wie {reference}, nach Abstand zur nächsten Fermate:")
    for key, label in ((0, 'Fermatenschlag'), (1, 'ein Schlag davor'), (2, 'zwei Schläge davor'),
                       (3, 'drei Schläge davor'), (4, 'vier Schläge davor'), (5, 'fünf und mehr'),
                       (None, 'hinter der letzten Fermate')):
        if key in result['vor_fermate']:
            print(line(label, result['vor_fermate'][key]))
    print("nach Schlag im Takt:")
    for key in sorted(result['schlag']):
        if result['schlag'][key][1] >= 50:
            print(line(f"{key + 1}. Schlag", result['schlag'][key]))
    if len(result['sopran']) > 1:
        print("je nachdem, ob der Sopran auf dem Schlag neu einsetzt:")
        for key, label in ((True, 'neuer Melodieton'), (False, 'Melodieton liegt')):
            print(line(label, result['sopran'][key]))
    for mode, label in (('major', 'Dur'), ('minor', 'Moll')):
        rows = sorted(((key[1], cell) for key, cell in result['stufe'].items() if key[0] == mode),
                      key=lambda row: -row[1][1])
        total = sum(cell[1] for _, cell in rows)
        if not total:
            continue
        print(f"nach der Stufe {degree_of}, {label}-Choräle (ab 2 % der Schläge):")
        for degree, cell in rows:
            if cell[1] >= 0.02 * total:
                print(line(degree, cell))
        wrong = [(key, n) for key, n in result['verwechslung'].most_common() if key[0] == mode]
        misses = sum(n for _, n in wrong)
        print(f"  häufigste Abweichungen ({arrow}): "
              + ', '.join(f"{key[1]} → {key[2]} {100 * n / max(1, misses):.0f} %" for key, n in wrong[:6]))


# ====== ZEILENSCHLÜSSE IM EINZELNEN ======

READINGS = {'major': 'Dur-Lesart', 'minor': 'Moll-Lesart'}
PLACES = (('letzte', 'letzte Zeile'), ('wiederholung', 'vor Wiederholung'), ('sonst', 'übrige Zeilen'))


def with_keys(chorales, data_file):
    """Dieselben Choräle mit den Tonart-Tokens einer anderen Datendatei. Die
    Sätze bleiben, nur das Token der Quelle wird ersetzt: So stehen die
    Messungen eines Modells mit geschätzter Tonart am selben Maßstab wie die
    eines Modells mit gemessener (Stufen und Zeilenschlüsse hängen am Token).

    Erkannt wird ein Choral an Melodie und Bach-Satz, sonst an der Melodie
    allein; einer, der nicht in der Datei steht, behält sein Token.
    Returns (Einträge, Zahl der geänderten Tokens, Zahl der nicht gefundenen)."""
    from data_prep import ORIGINAL_KEY
    raw = json.loads(Path(data_file).read_text(encoding='utf-8'))
    by_setting, by_melody = {}, {}
    for src, bach in raw[ORIGINAL_KEY::12]:
        by_setting.setdefault(chorale_key(src, bach), src)
        by_melody.setdefault(melody_of(src), src)
    out, changed, missing = [], 0, 0
    for entry in chorales:
        src = by_setting.get(chorale_key(entry['src'], entry.get('bach'))) or by_melody.get(melody_of(entry['src']))
        missing += src is None
        changed += src is not None and src != entry['src']
        out.append(dict(entry, src=src or entry['src']))
    return out, changed, missing


def ending_tables(entries):
    """Zählungen über die Zeilenschlüsse vieler Sätze (line_endings_of).

    entries: [(Quelle, [Sätze], Bezugssatz oder None)]; der Bezugssatz ist
    Bachs Satz der Melodie, wenn die Sätze mit ihm verglichen werden sollen.
    Returns dict:
      'sopran':    {(Modus, Sopranstufe): Counter(Stufe)}: der Klang, mit dem
                   die Zeile endet, je nach Melodieton am Zeilenende
      'je_satz':   {Modus: Counter(Zahl der Schlüsse auf III; 3 = drei und mehr)}
      'schluss':   {Modus: Counter(Stufe des Schlussklangs)}
      'stelle':    {(Lesart, Stelle): Counter(Klang mit Terz, 'x' ohne Terzklang)}
      'wie_bach':  {(Lesart, Stelle): [Treffer, Zeilen]}: Klang wie im Bezugssatz
      'phrygisch': Counter((Klang davor, Schlussklang, in Grundstellung auf dem
                   Grundton)) der phrygischen Sätze
      'schlag':    Counter('gleich' | 'anders'), wie 'fermatenschlag' in count_endings
    Modus: der des Tonart-Tokens; Lesart: 'major' | 'minor' (harmony.parse_key).
    Die Wiederholungen der Melodie stammen aus dem Verzeichnis der Choräle
    (data_prep.melody_repeats, Datendatei C.RAW_DATA_FILE)."""
    from data_prep import melody_repeats
    tables = {name: collections.defaultdict(collections.Counter) for name in ('sopran', 'je_satz', 'schluss', 'stelle')}
    tables['wie_bach'] = collections.defaultdict(lambda: [0, 0])
    tables['phrygisch'] = collections.Counter()
    tables['schlag'] = collections.Counter()
    for src, settings, reference in entries:
        repeats = melody_repeats(src)
        mode, reading = parse_mode(src)[1], parse_key(src)[1]
        wanted = line_endings_of(src, reference, repeats) if reference else None
        for setting in settings:
            analysis = analyze(src, setting)
            endings = line_endings_of(src, setting, repeats)
            if not endings:
                continue
            tables['schlag'].update(analysis.counts['fermatenschlag'])
            for number, ending in enumerate(endings):
                tables['sopran'][mode, ending['sopran']][ending['stufe']] += 1
                tables['stelle'][reading, ending['stelle']][ending['klang'] or 'x'] += 1
                if wanted and number < len(wanted) and wanted[number]['klang'] is not None:
                    cell = tables['wie_bach'][reading, ending['stelle']]
                    cell[0] += ending['klang'] == wanted[number]['klang']
                    cell[1] += 1
            tables['je_satz'][mode][min(3, sum(ending['stufe'] == 'III' for ending in endings))] += 1
            tables['schluss'][mode][endings[-1]['stufe']] += 1
            if mode == 'phrygian':
                on_final = not analysis.counts['schluss_phrygisch']['anders']
                tables['phrygisch'][endings[-1]['davor'] or 'x', endings[-1]['klang'] or 'x', on_final] += 1
    return tables


def _shares(counter, top=6):
    total = sum(counter.values())
    return ', '.join(f'{name} {100 * n / total:.0f} %' for name, n in counter.most_common(top))


def print_endings(label, tables, out=None):
    """Druckt die Tabellen von ending_tables für eine Spalte (Bach oder eine Messung)."""
    out = out or sys.stdout
    print(f'\n== {label}', file=out)
    print('Klang, mit dem die Zeile endet (Stufe nach dem Grundton, x: kein Terzklang), nach Modus und Melodieton '
          'am Zeilenende:', file=out)
    for mode, name in MODE_NAMES.items():
        for soprano in SOPRANO_DEGREES:
            counter = tables['sopran'].get((mode, soprano))
            if counter:
                print(f'  {name:11s} Sopran {soprano:>2}: n={sum(counter.values()):4d}  {_shares(counter, 5)}', file=out)
    print('Zeilenschlüsse auf der III. Stufe je Satz:', file=out)
    for mode, name in MODE_NAMES.items():
        per_setting = tables['je_satz'].get(mode)
        if not per_setting:
            continue
        settings = sum(per_setting.values())
        lines = sum(n for (m, _), counter in tables['sopran'].items() if m == mode for n in counter.values())
        on_third = sum(counter['III'] for (m, _), counter in tables['sopran'].items() if m == mode)
        cells = '  '.join(f'{text}: {100 * per_setting[k] / settings:3.0f} %'
                          for k, text in enumerate(('keiner', 'einer', 'zwei', 'drei und mehr')))
        print(f'  {name:11s} {settings:4d} Sätze  {cells}  | {100 * on_third / max(1, lines):.1f} % der '
              f'Zeilenschlüsse', file=out)
    print('Schlussklang des Satzes:', file=out)
    for mode, name in MODE_NAMES.items():
        if tables['schluss'].get(mode):
            print(f"  {name:11s} n={sum(tables['schluss'][mode].values()):4d}  {_shares(tables['schluss'][mode], 5)}",
                  file=out)
    print('Nach der Stelle im Choral (Klang mit Terz: Kleinbuchstaben heißen Mollterz):', file=out)
    for reading, name in READINGS.items():
        for place, text in PLACES:
            counter = tables['stelle'].get((reading, place))
            if not counter:
                continue
            same = tables['wie_bach'].get((reading, place))
            like = f'wie Bach {100 * same[0] / max(1, same[1]):5.1f} %  ' if same else ''
            print(f'  {name:11s} {text:16s} n={sum(counter.values()):4d}  {like}{_shares(counter, 7)}', file=out)
    if tables['phrygisch']:
        runs = sum(tables['phrygisch'].values())
        closed = sum(n for (_, _, on_final), n in tables['phrygisch'].items() if on_final)
        formula = sum(n for (before, _, on_final), n in tables['phrygisch'].items()
                      if on_final and before in PHRYGIAN_ROUTES)
        print(f"Phrygische Sätze: {runs}; davon schließen {closed} in Grundstellung auf dem Grundton, {formula} "
              f"erreichen ihn von {', '.join(PHRYGIAN_ROUTES)}. Klang davor – Schlussklang "
              f"(* nicht auf dem Grundton):", file=out)
        print('  ' + ', '.join(f"{before}–{final}{'' if on_final else '*'} {n}"
                               for (before, final, on_final), n in tables['phrygisch'].most_common(12)), file=out)
    beats = tables['schlag']
    if beats:
        print(f"Auf dem Schlag, auf dem der Schlusston einsetzt, steht schon die Stufe, mit der die Zeile endet: "
              f"{100 * beats['gleich'] / sum(beats.values()):.1f} % von {sum(beats.values())} Fermaten", file=out)


def endings_report(paths, keys=None, out=None):
    """Der Befehl 'endings': die Zeilenschlüsse im Einzelnen, je Spalte eine
    Tabelle. Spalten: Bach in allen Chorälen der Datendatei, Bach auf den
    Chorälen der ersten Messung, dann jede Messung (eine Datei oder mehrere
    derselben Einstellung, durch Komma getrennt).
    keys: Datendatei, deren Tonart-Tokens gelten sollen (with_keys)."""
    from data_prep import ORIGINAL_KEY
    out = out or sys.stdout
    loaded = [load_pooled(p) for p in paths]
    C.RAW_DATA_FILE = keys or data_file_of(paths[0])
    if keys:
        for data in loaded:
            data['chorales'], changed, missing = with_keys(data['chorales'], keys)
            print(f"Tonart-Tokens aus {keys}: bei {changed} von {len(data['chorales'])} Chorälen geändert"
                  + (f", {missing} stehen nicht in der Datei" if missing else ''), file=out)
    raw = json.loads(Path(C.RAW_DATA_FILE).read_text(encoding='utf-8'))
    corpus = [(src, [bach], None) for src, bach in raw[ORIGINAL_KEY::12]]
    first = with_bach(loaded[0]['chorales'])
    print_endings(f'Bach, alle {len(corpus)} Choräle von {C.RAW_DATA_FILE}', ending_tables(corpus), out)
    print_endings(f'Bach, die {len(first)} Choräle der ersten Messung',
                  ending_tables([(e['src'], [e['bach']], None) for e in first]), out)
    for path, data in zip(paths, loaded):
        print_endings(pooled_label(path), ending_tables([(e['src'], e['outs'], e.get('bach'))
                                                         for e in data['chorales']]), out)


def chorale_endings(paths, numbers, keys=None, out=None):
    """Zeile für Zeile eines Chorals: Bachs Schlussklang und wie oft die Sätze
    der Messung welchen Klang setzen. numbers: Riemenschneider-Nummern."""
    out = out or sys.stdout
    C.RAW_DATA_FILE = keys or data_file_of(paths[0])
    for path in paths:
        chorales = load_pooled(path)['chorales']
        if keys:
            chorales = with_keys(chorales, keys)[0]
        for entry in chorales:
            if entry.get('riemenschneider') not in numbers:
                continue
            bach = line_endings_of(entry['src'], entry['bach']) if entry.get('bach') else []
            per_line = collections.defaultdict(collections.Counter)
            for setting in entry['outs']:
                for number, ending in enumerate(line_endings_of(entry['src'], setting)):
                    per_line[number][ending['klang'] or 'x'] += 1
            print(f"\n{pooled_label(path)}: R{entry['riemenschneider']} {entry.get('title', '')}, "
                  f"{entry['src'].split()[1]}, {len(entry['outs'])} Sätze", file=out)
            for number in sorted(per_line):
                wanted = (bach[number]['klang'] or 'x') if number < len(bach) else '–'
                print(f"  Zeile {number + 1}: Bach {wanted:5s} | {_shares(per_line[number], 5)}", file=out)


# ====== ERZEUGEN ======

CHORALE_SETS = ('old15', 'heldout', 'calib', 'extra')


def select_chorales(raw, which, music_tokenizer=None):
    """(Choral-Index, Quelle, Bach-Satz) der Messmenge in Originaltonart.
    old15: die 15 Choräle, die bei jedem Split zurückgehalten sind;
    heldout: alles, was beim Split des Modells zurückgehalten ist;
    calib: die Choräle, die nur der Melodie-Split zurückhält (verwandte
      Melodien) — zum Einstellen der Suche, damit old15 Messmenge bleibt;
    extra: Bachs Sätze, die nicht in der Datendatei stehen (data_prep.
      extra_chorales; Kennung 1000 + Riemenschneider-Nummer). Den Satz hat
      das Modell nie gesehen, die Melodie kann es aus einem anderen kennen.
      Mit music_tokenizer nur die Melodien, die das Modell lesen kann."""
    from data_prep import EXTRA_INDEX, ORIGINAL_KEY, extra_chorales, split_chorales
    if which == 'extra':
        return [(EXTRA_INDEX + entry['riemenschneider'], entry['source'], entry['bach'])
                for entry in extra_chorales(music_tokenizer) if 'bach' in entry]
    if which == 'calib':
        old = split_chorales(raw, 'tail')
        measured = set(old['val'] + old['test'])
        melody = split_chorales(raw, 'melody')
        indices = [i for i in melody['val'] + melody['test'] if i not in measured]
    else:
        split = split_chorales(raw, 'tail' if which == 'old15' else None)
        indices = split['val'] + split['test']
    return [(i, *raw[12 * i + ORIGINAL_KEY]) for i in indices]


def load_harmonizer(model_dir):
    import torch
    from aligned_model import load_model
    from data_prep import build_voice_token_sets, load_model_format, load_raw_dataset
    from generation import ChoraleHarmonizer
    from music_tokenizer import MusicTokenizer

    load_model_format(model_dir)
    raw = load_raw_dataset()
    tokenizer = MusicTokenizer()
    tokenizer.build_vocab(raw)
    model = load_model(model_dir)
    model.to('cuda' if torch.cuda.is_available() else 'cpu').eval()
    harmonizer = ChoraleHarmonizer(model, tokenizer, build_voice_token_sets(raw, tokenizer))
    return harmonizer, raw


def generate(model_dir, mode, which, samples, seed, overrides, out_path, quiet=True, runs=1, seed_each=False):
    harmonizer, raw = load_harmonizer(model_dir)
    for key, value in overrides.items():  # nach load_model_format: Overrides haben Vorrang
        setattr(C, key, value)
    from data_prep import EXTRA_INDEX, chorale_infos, extra_chorales
    from generation import reseed, setting_seed
    from rules import load_search_weights
    load_search_weights(model_dir)
    chorales = select_chorales(raw, which, harmonizer.tokenizer)
    outside = {EXTRA_INDEX + entry['riemenschneider']: entry for entry in extra_chorales()}
    infos = [outside.get(index) or chorale_infos([index])[0] for index, _, _ in chorales]
    reseed(seed)
    result = {
        'meta': {'model_dir': model_dir, 'data_file': C.RAW_DATA_FILE, 'mode': mode, 'chorales': which,
                 'seed': seed, 'seed_each': seed_each, 'samples': samples if mode == 'raw' else runs,
                 'overrides': overrides, 'date': time.strftime('%Y-%m-%d %H:%M')},
        'chorales': [],
    }
    start = time.time()
    for k, (index, src, bach) in enumerate(chorales, 1):
        # die Riemenschneider-Nummer bleibt dieselbe, wenn die Datendatei wächst
        number = (infos[k - 1] or {}).get('riemenschneider', index)
        with contextlib.redirect_stdout(io.StringIO() if quiet else sys.stdout):
            if mode == 'raw':
                if seed_each:
                    reseed(setting_seed(seed, number, 0))
                outs, _ = harmonizer.sample(src, samples, search=False)  # unabhängige Proben, ein Batch
            else:
                outs = []
                for run in range(runs):
                    if seed_each:
                        reseed(setting_seed(seed, number, run))
                    outs.append(harmonizer.transform(src, (infos[k - 1] or {}).get('repeats')))
        entry = {'index': index, 'src': src, 'bach': bach, 'outs': outs}
        if infos[k - 1]:
            entry.update({key: infos[k - 1][key] for key in ('title', 'bwv', 'riemenschneider')})
        result['chorales'].append(entry)
        print(f"  {k}/{len(chorales)} Choräle ({time.time() - start:.0f} s)", end='\r', flush=True)
    print()
    result['meta']['seconds'] = round(time.time() - start, 1)
    if out_path:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_text(json.dumps(result), encoding='utf-8')
        print(f"Sätze gespeichert in {out_path}")
    return result


# ====== BACH GEGEN BACH ======

def bach_vs_bach(raw):
    """Wie stark stimmen zwei verschiedene Bach-Sätze derselben Melodie überein?
    Der Maßstab für die Kontrollgrößen: Mehr Übereinstimmung, als Bach mit
    sich selbst hat, ist kein Ziel.

    Verglichen werden alle Choralpaare einer Melodie-Familie
    (data_prep.melody_families). Der zweite Satz wird in die Tonart
    transponiert gelesen, in der die Melodien am besten übereinanderliegen;
    die Melodietöne werden einander zugeordnet (difflib, auch bei
    abweichendem Rhythmus), gezählt werden Töne, die in beiden Sätzen auf
    einem Schlag stehen. Fast identische Sätze (über 90 % gleiche
    Tonklassenmengen) bleiben außen vor.

    Dazu die Frage, was an der Melodie hängt und was an Bach: die Korrelation
    der Textur-Merkmale (rules.TEXTURE_NAMES, Rate je 100 Sechzehntel)
    zwischen den beiden Sätzen eines Paars. Nahe null heißt: Wie bewegt und
    wie dissonant ein Satz ist, entscheidet nicht die Melodie.

    Und wo zwei Bach-Sätze auseinandergehen: dieselbe Aufschlüsselung wie
    agreement_breakdown (Abstand zur Fermate, Schlag im Takt, Stufe), gezählt
    am ersten Satz des Paars. Sie zeigt, was an einer Abweichung des Modells
    Bachs eigene Freiheit ist und was Rückstand.

    Dazu die vierte Kontrollgröße: Wie oft enden zwei Bach-Sätze derselben
    Melodie eine Zeile auf demselben Klang (Grundton und Terz)? Gezählt
    werden die Zeilen des ersten Satzes, deren Schlusston einem Schlusston
    des zweiten zugeordnet ist.

    Returns dict: paare, identisch, grundton, tonklassen, bass, zeilen
    (Anteile), n, n_zeilen, textur_korrelation (dict Merkmal -> Korrelation),
    wo (Tabellen wie agreement_breakdown; 'sopran' kennt nur neue Melodietöne)."""
    import difflib

    from data_prep import ORIGINAL_KEY, melody_families
    from rules import TEXTURE_NAMES, feature_counts

    def texture_rates(index):
        src, target = raw[12 * index + ORIGINAL_KEY]
        tokens = target.split()
        counts = feature_counts(tokens, *rule_key(src))
        return [100 * counts[name] / max(1, tokens.count(';')) for name in TEXTURE_NAMES]

    def correlation(xs, ys):
        mx, my = statistics.mean(xs), statistics.mean(ys)
        sx, sy = statistics.pstdev(xs), statistics.pstdev(ys)
        return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (len(xs) * sx * sy) if sx and sy else 0.0

    def at_melody_notes(src, target):
        """(Sopran-Tonklasse, auf dem Schlag, Tonklassenmenge, Bass, Grundton,
        Schläge bis zur nächsten Fermate, Schlag im Takt) je Sopran-Einsatz."""
        steps = parse_grid(target.split())
        fermatas = [i for i, step in enumerate(steps) if step[2]]
        out = []
        for i, (cur, onset) in enumerate(sounding(steps)):
            if not onset[0] or cur[0] is None:
                continue
            if None in cur:
                out.append((cur[0] % 12, False, None, None, None, None, None))
            else:
                ahead = next((f for f in fermatas if f >= i), None)
                out.append((cur[0] % 12, steps[i][1] % 4 == 0, frozenset(p % 12 for p in cur),
                            cur[3] % 12, classify(cur)[1],
                            None if ahead is None else min(5, (ahead - i) // 4), steps[i][1] // 4))
        return out

    total = collections.Counter()
    counted = []
    tables = {name: collections.defaultdict(lambda: [0, 0]) for name in BREAKDOWN_TABLES}
    confusion = collections.Counter()
    for family in melody_families(raw):
        for k, a in enumerate(family):
            first = at_melody_notes(*raw[12 * a + ORIGINAL_KEY])
            tonic, mode = parse_key(raw[12 * a + ORIGINAL_KEY][0])
            mode = 'minor' if mode == 'minor' else 'major'
            for b in family[k + 1:]:
                best = None
                for transposition in range(12):
                    second = at_melody_notes(*raw[12 * b + transposition])
                    matcher = difflib.SequenceMatcher(None, [x[0] for x in first], [x[0] for x in second],
                                                      autojunk=False)
                    blocks = matcher.get_matching_blocks()
                    size = sum(block.size for block in blocks)
                    if best is None or size > best[0]:
                        best = (size, second, blocks, transposition)
                _, second, blocks, transposition = best
                c = collections.Counter()
                rooted = []
                for block in blocks:
                    for j in range(block.size):
                        x, y = first[block.a + j], second[block.b + j]
                        if not (x[1] and y[1]) or x[2] is None or y[2] is None:
                            continue
                        c['n'] += 1
                        c['tonklassen'] += x[2] == y[2]
                        c['bass'] += x[3] == y[3]
                        if x[4] is not None and y[4] is not None:
                            c['n_grundton'] += 1
                            c['grundton'] += x[4] == y[4]
                            rooted.append((x, y))
                if c['n'] < 12:
                    continue
                if c['tonklassen'] / c['n'] > 0.9:
                    total['identisch'] += 1
                    continue
                total['paare'] += 1
                total.update(c)
                counted.append((a, b))
                # Zeilenschlüsse: Grundton (in der Tonart, in der die Melodien übereinanderliegen) und Terz
                closes = [{ending['ton']: (ending['grundton'], ending['klang'].islower())
                           for ending in line_endings_of(*raw[12 * index + shift]) if ending['klang'] is not None}
                          for index, shift in ((a, ORIGINAL_KEY), (b, transposition))]
                for block in blocks:
                    for j in range(block.size):
                        x, y = closes[0].get(block.a + j), closes[1].get(block.b + j)
                        if x is not None and y is not None:
                            total['n_zeilen'] += 1
                            total['zeilen'] += x == y
                if tonic is not None:
                    for x, y in rooted:
                        _count_beat(tables, confusion, mode, tonic, x[4], y[4],
                                    {'vor_fermate': x[5], 'schlag': x[6], 'sopran': True})
    rates = {i: texture_rates(i) for pair in counted for i in pair}
    texture = {}
    for k, name in enumerate(TEXTURE_NAMES):   # symmetrisch: jedes Paar in beiden Richtungen
        xs = [rates[a][k] for a, b in counted] + [rates[b][k] for a, b in counted]
        ys = [rates[b][k] for a, b in counted] + [rates[a][k] for a, b in counted]
        texture[name] = correlation(xs, ys) if counted else 0.0
    return {'paare': total['paare'], 'identisch': total['identisch'], 'n': total['n'],
            'grundton': total['grundton'] / max(1, total['n_grundton']),
            'tonklassen': total['tonklassen'] / max(1, total['n']),
            'bass': total['bass'] / max(1, total['n']),
            'zeilen': total['zeilen'] / max(1, total['n_zeilen']), 'n_zeilen': total['n_zeilen'],
            'textur_korrelation': texture,
            'wo': {**{name: dict(table) for name, table in tables.items()}, 'verwechslung': confusion}}


# ====== TEACHER-FORCED ======

def teacher_forced(model_dir, which):
    """Note-Accuracy und NLL je Sechzehntel-Schritt (Summe über A, T, B) auf
    der Messmenge in Originaltonart, ohne Label-Smoothing gerechnet."""
    import torch

    from data_prep import repeat_marks, to_model_view
    harmonizer, raw = load_harmonizer(model_dir)
    model, tok = harmonizer.model, harmonizer.tokenizer
    informed = getattr(model, 'align_repeat', False)    # das Modell erfährt die Wiederholungszeichen
    separators = set(tok.separator_ids())  # ';' bzw. die Vorschau-Tokens des Modells
    structural = separators | {tok.convert_tokens_to_ids('|')}
    underscore = tok.convert_tokens_to_ids('_')
    nll = steps = correct = notes = 0
    with torch.no_grad():
        for _, src, bach in select_chorales(raw, which, tok):
            labels = tok.encode(to_model_view(src, bach))[1:]
            enc = torch.tensor([tok.encode_source(src)], device=model.device)
            dec = torch.tensor([[tok.cls_token_id] + labels[:-1]], device=model.device)
            extra = {'melody_info': torch.tensor([repeat_marks(src)], device=model.device)} if informed else {}
            logp = torch.log_softmax(model(input_ids=enc, decoder_input_ids=dec, **extra).logits[0].float(), -1)
            pred = logp.argmax(-1).tolist()
            slot = 0
            for i, label in enumerate(labels[:-1]):  # ohne [SEP]
                if label in structural:
                    slot = 0 if label in separators else slot
                    continue
                if slot >= 1:  # A/T/B-Slot (Slot 0 = Sopran-Kopie)
                    nll -= float(logp[i, label])
                    if label != underscore:
                        notes += 1
                        correct += pred[i] == label
                slot += 1
            steps += num_steps(src)
    return {'nll_pro_sechzehntel': nll / steps, 'note_accuracy': correct / max(1, notes), 'schritte': steps}


# ====== LESEANSICHT ======

def degree_label(pitches, tonic, mode):
    """Klingende Tonhöhen -> Stufe mit Generalbass-Ziffern, bezogen auf die
    Tonart: 'I', 'ii6', 'V65', 'viio6', 'IV64' (harmony.roman_numeral).
    Kleinbuchstaben: Mollterz. 'x': kein Terzklang (Vorhalt, Durchgang);
    '.': weniger als drei Stimmen."""
    notes = [p for p in pitches if p is not None]
    if len(notes) < 3:
        return '.'
    name, root = classify(notes)
    if root is None:
        return 'x'
    minor_third = (root + 3) % 12 in {p % 12 for p in notes}
    return ''.join(roman_numeral(name, root, min(notes) % 12, tonic, mode, minor_third))


def show(src, target, bars=None, width=5, out=None):
    """Druckt den Satz taktweise im Sechzehntel-Raster (siehe Modul-Docstring).
    bars: (erster, letzter) Takt, gezählt ab 1 (ein Auftakt ist Takt 1)."""
    out = out or sys.stdout
    tonic, mode = parse_key(src)
    tonic = 0 if tonic is None else tonic
    tokens = target.split()
    events = {}
    for gi, name in rule_violation_events(tokens, *rule_key(src)):
        events.setdefault(gi, []).append(name)
    bar_of, bar, started = [], 1, False
    for tok in tokens:
        if tok == '|':
            bar += started
        elif tok == ';':
            bar_of.append(bar)
            started = True
    steps = parse_grid(target.split())
    current, rows, beat = None, None, 0

    def flush():
        if not rows:
            return
        print(f"T{current:<3d}" + ''.join(f"{c:<{width}s}" for c in rows['pos']), file=out)
        for v, name in enumerate(VOICES):
            print(f"  {name} " + ''.join(f"{c:<{width}s}" for c in rows[v]), file=out)
        print("    " + ''.join(f"{c:<{width}s}" for c in rows['deg']), file=out)
        for text in rows['events']:
            print("      ! " + text, file=out)
        print(file=out)

    for gi, ((toks, idx, fermata), (cur, _)) in enumerate(zip(steps, sounding(steps))):
        b = bar_of[gi] if gi < len(bar_of) else bar
        if b != current:
            flush()
            current, beat = b, 0
            rows = {'pos': [], 0: [], 1: [], 2: [], 3: [], 'deg': [], 'events': []}
        if bars and not bars[0] <= b <= bars[1]:
            rows = None
            continue
        pos = idx % 4
        beat = idx // 4 + 1
        rows['pos'].append((str(beat) + ('^' if fermata else '')) if pos == 0 else '.')
        for v in range(4):
            rows[v].append(toks[v])
        rows['deg'].append(degree_label(cur, tonic, mode) if pos in (0, 2) else '')
        if gi in events:
            rows['events'].append(f"{beat}.{pos + 1}: " + ', '.join(events[gi]))
    flush()


# ====== CLI ======

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    g = sub.add_parser('generate')
    g.add_argument('--mode', choices=('raw', 'pipeline'), required=True)
    g.add_argument('--model-dir', default=C.MODEL_DIR)
    g.add_argument('--samples', type=int, default=4, help="Proben je Choral im Modus raw")
    g.add_argument('--runs', type=int, default=1, help="Durchläufe je Choral im Modus pipeline")
    g.add_argument('--seed', type=int, default=0)
    g.add_argument('--seed-each', action='store_true',
                   help="den Zufall vor jedem Satz neu setzen: für gepaarte Vergleiche zweier Einstellungen")
    g.add_argument('--chorales', choices=CHORALE_SETS, default='heldout')
    g.add_argument('--set', action='append', default=[], metavar='KEY=VALUE')
    g.add_argument('--out', default=None)
    g.add_argument('--markdown', action='store_true')
    r = sub.add_parser('report')
    r.add_argument('files', nargs='+', help="je Spalte eine Messdatei; mehrere Messungen derselben Einstellung durch Komma getrennt")
    r.add_argument('--markdown', action='store_true')
    r.add_argument('--keys', default=None, metavar='DATENDATEI',
                   help="die Tonart-Tokens dieser Datendatei verwenden (für Messungen eines Modells mit geschätzter "
                        "Tonart: bach-chorales/chorales-366-modes)")
    e = sub.add_parser('endings', help="die Zeilenschlüsse im Einzelnen: nach Melodieton, Stelle im Choral und Modus")
    e.add_argument('files', nargs='+', help="je Spalte eine Messdatei; mehrere Messungen derselben Einstellung "
                                            "durch Komma getrennt")
    e.add_argument('--keys', default=None, metavar='DATENDATEI', help="wie bei report")
    e.add_argument('--chorale', default=None, metavar='R367[,R286]',
                   help="statt der Tabellen: diese Choräle Zeile für Zeile, Bachs Schlussklang gegen die Sätze")
    d = sub.add_parser('diff', help="Kontrollgrößen zweier Messdateien vergleichen (B minus A, gepaarter Bootstrap)")
    d.add_argument('a', help="Messdatei; mehrere Messungen derselben Einstellung durch Komma getrennt")
    d.add_argument('b')
    d.add_argument('--samples', type=int, default=4000, help="Ziehungen des Bootstraps")
    wh = sub.add_parser('where', help="wo weicht der Satz von Bachs Satz ab (Fermate, Schlag, Stufe)")
    wh.add_argument('files', nargs='+', help="Messdateien derselben Einstellung")
    wh.add_argument('--onsets', action='store_true',
                    help="nur Schläge mit neuem Melodieton (vergleichbar mit bach-vs-bach)")
    sp = sub.add_parser('spread', help="Streuung der Kontrollgrößen zwischen den Läufen (Rauschen der Erzeugung)")
    sp.add_argument('files', nargs='+', help="Messdateien derselben Einstellung")
    t = sub.add_parser('tf')
    t.add_argument('--model-dir', default=C.MODEL_DIR)
    t.add_argument('--chorales', choices=CHORALE_SETS, default='heldout')
    sub.add_parser('bach-vs-bach', help="Übereinstimmung zweier Bach-Sätze derselben Melodie (Maßstab der Kontrollgrößen)")
    w = sub.add_parser('show', help="einen gespeicherten Satz im Sechzehntel-Raster lesen")
    w.add_argument('file')
    w.add_argument('chorale', type=int, help="Kennung des Chorals ('index' in der JSON-Datei): Choral-Index im "
                   "Datensatz, in saetze.json die Nummer des Beispiels")
    w.add_argument('--out', type=int, default=0, help="welche der gespeicherten Fassungen")
    w.add_argument('--bach', action='store_true', help="Bachs eigenen Satz zeigen")
    w.add_argument('--bars', default=None, metavar='A-B')
    args = parser.parse_args(argv)

    if args.command == 'report':
        report(args.files, args.markdown, args.keys)
    elif args.command == 'endings':
        if args.chorale:
            chorale_endings(args.files, {int(name.lstrip('Rr')) for name in args.chorale.split(',')}, args.keys)
        else:
            endings_report(args.files, args.keys)
    elif args.command == 'diff':
        C.RAW_DATA_FILE = data_file_of(args.b)  # die Melodiefamilien zählen in der Datei der neueren Messung
        result = paired_difference(args.a, args.b, args.samples)
        print(f"{result['n_chorales']} gemeinsame Choräle in {result['n_familien']} Melodiefamilien; B minus A in "
              f"Prozentpunkten.\nIn Klammern 5–95 % eines gepaarten Bootstraps: gezogen werden die Choräle, "
              f"dahinter ganze Melodiefamilien\n(Sätze derselben Melodie sind nicht unabhängig; dieser Bereich "
              f"entscheidet)")
        for name, label in (('grundton', 'gleicher Akkordgrundton'), ('tonklassen', 'gleiche Tonklassenmenge'),
                            ('bass', 'gleiche Bass-Tonklasse'), ('zeilen', 'Zeilenschluss auf Bachs Stufe')):
            r = result[name]
            print(f"  {label:29s} A {r['a']:.1f} %  B {r['b']:.1f} %  Differenz {r['differenz']:+.1f} "
                  f"({r['low']:+.1f} bis {r['high']:+.1f}; Familien {r['low_familien']:+.1f} bis "
                  f"{r['high_familien']:+.1f})")
    elif args.command == 'where':
        if args.onsets:
            print("Nur Schläge mit neuem Melodieton (so zählt auch 'bach-vs-bach'):")
        print_breakdown(agreement_breakdown(args.files, onsets_only=args.onsets))
    elif args.command == 'spread':
        result = run_spread(args.files)
        print("Kontrollgrößen je Lauf: gleicher Akkordgrundton / gleiche Tonklassenmenge / gleiche Bass-Tonklasse / "
              "Zeilenschluss auf Bachs Stufe")
        for path, values in result['laeufe']:
            print(f"  {Path(path).stem:32s} " + ' / '.join(f"{v:.1f}" for v in values))
        n = len(result['laeufe'])
        print(f"{n} Läufe, Mittel " + ' / '.join(f"{v:.1f}" for v in result['mittel']))
        if result['sd']:
            print("Standardabweichung eines Laufs: " + ' / '.join(f"{v:.2f}" for v in result['sd']))
            for runs in (4, 12):
                print(f"  Unterschied zweier Messungen mit je {runs} Läufen streut um "
                      + ' / '.join(f"±{v * (2 / runs) ** 0.5:.2f}" for v in result['sd'])
                      + " (unter dem Doppelten davon: Zufall)")
    elif args.command == 'show':
        entries = {c['index']: c for c in load_result(args.file)['chorales']}
        if args.chorale not in entries:
            parser.error(f"Choral {args.chorale} fehlt in {args.file}; vorhanden: {sorted(entries)}")
        entry = entries[args.chorale]
        if args.bach and not entry.get('bach'):
            parser.error(f"Zu Choral {args.chorale} steht kein Satz von Bach in {args.file}.")
        bars = tuple(int(x) for x in args.bars.split('-')) if args.bars else None
        title = f"{entry['title']} (BWV {entry['bwv']}), " if 'title' in entry else ''
        print(f"Choral {args.chorale}, {title}{' '.join(entry['src'].split()[:2])}, "
              f"{'Bachs Satz' if args.bach else f'Fassung {args.out}'}\n")
        show(entry['src'], entry['bach'] if args.bach else entry['outs'][args.out], bars)
    elif args.command == 'bach-vs-bach':
        from data_prep import load_raw_dataset
        result = bach_vs_bach(load_raw_dataset())
        print(f"Bach gegen Bach, {result['paare']} Paare verschiedener Sätze derselben Melodie "
              f"({result['identisch']} fast identische ausgeschlossen), {result['n']} Schläge:")
        print(f"  gleicher Akkordgrundton {100 * result['grundton']:.1f} %, gleiche Tonklassenmenge "
              f"{100 * result['tonklassen']:.1f} %, gleiche Bass-Tonklasse {100 * result['bass']:.1f} %")
        print(f"  Zeilenschluss auf derselben Stufe (Grundton und Terz) {100 * result['zeilen']:.1f} % von "
              f"{result['n_zeilen']} Zeilen")
        print("Hängt die Textur an der Melodie? Korrelation der Raten zwischen den beiden Sätzen eines Paars:")
        for name, value in result['textur_korrelation'].items():
            print(f"  {name:24s} {value:+.2f}")
        print("\nWo zwei Bach-Sätze auseinandergehen (zum Vergleich mit 'where'; nur Schläge mit neuem Melodieton):")
        print_breakdown(result['wo'], reference="der andere Bach-Satz", degree_of="des Klangs im ersten Satz",
                        arrow="erster → zweiter Satz")
    elif args.command == 'tf':
        for key, value in teacher_forced(args.model_dir, args.chorales).items():
            print(f"{key}: {value:.4f}" if isinstance(value, float) else f"{key}: {value}")
    else:
        result = generate(args.model_dir, args.mode, args.chorales, args.samples, args.seed,
                          C.parse_overrides(args.set), args.out, runs=args.runs, seed_each=args.seed_each)
        n = len(result['chorales'])
        print(f"\n{n} Choräle, Modus {args.mode}, {result['meta']['seconds']:.0f} s; {spread_note(n)}\n")
        label = Path(args.out).stem if args.out else args.mode
        print_report([evaluate(result['chorales'])], [label], bach_spread(n), args.markdown)


if __name__ == "__main__":
    main()
