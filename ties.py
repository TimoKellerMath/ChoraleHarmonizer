"""
Überbindungen: welcher wiederholte Ton über den Taktstrich liegen bleibt
========================================================================
In der Datendatei, aus der die Modelle gelernt haben, setzt am Taktstrich jede Stimme
neu ein, auch wo Bach den Ton überbindet (bach_chorales.py). Ein Modell kann dort
deshalb keinen Ton halten, und ein Vorhalt auf der Eins erklingt zweimal. Innerhalb des
Taktes hält es selbst.

Welche Töne Bach gebunden hat, steht in der Datendatei mit Überbindungen
(config.TIES_DATA_FILE). Er hat dabei zwei Gewohnheiten: In den Kantaten und Passionen
bindet er 17 % der Vorhalte über den Taktstrich, in der Choralsammlung (BWV 253 bis 438)
53 %. Dort steht in den Unterstimmen kein Text, der dem wiederholten Ton eine Silbe gäbe,
und in den Sätzen des Programms auch nicht. Gezählt wird deshalb an der Sammlung
(config.TIES_LIKE_BWV), und nur an Trainingschorälen.

Eine logistische Regression sagt, wie oft Bach einen Ton mit diesen Merkmalen (TRAITS)
bindet. tie_over bindet in einem fertigen Satz so viele Töne, wie danach zu erwarten
sind, die wahrscheinlichsten zuerst. Alle zu binden, bei denen Bach es meistens tut, wäre
zu viel: Die Sätze der Modelle bestehen öfter als seine aus gerade diesen Fällen. Am
Anfang einer Zeile und an einem Wiederholungszeichen setzt jede Stimme neu ein.

Über Melodiefamilien kreuzgeprüft sind 59 % der Töne, die sie in der Sammlung bindet,
auch bei Bach gebunden; der Zufall träfe 26 % (docs/results.md).

Kein Ton ändert dabei seine Höhe. strike_again macht den Schritt rückgängig: So kennen
die Modelle einen Satz, und so zählen ihn Regeln und Maßstab.
"""

import collections
import functools
import json
import os
import re

import numpy as np

import config as C
from data_prep import ORIGINAL_KEY, chorale_infos, split_chorales
from notation import voice_events
from token_format import analyze_source, sounding_tokens, target_groups

SEVENTHS_AND_SECONDS, FOURTH = {1, 2, 10, 11}, 5        # in Halbtönen, ohne Oktaven
SHORT, LONG = 3, 6                                      # höchstens eine punktierte Achtel, mindestens eine punktierte Viertel
TRAITS = ('dissonant auf der Eins', 'danach abwärts', 'Bass', 'danach kurz', 'danach lang', 'davor lang',
          'stufenweise erreicht')

# Ein Ton von Alt (1), Tenor (2) oder Bass (3), der am Taktstrich dieselbe Höhe hat wie davor. traits: je Merkmal aus
# TRAITS, ob es zutrifft; tied: Ist er gebunden?
Repeated = collections.namedtuple('Repeated', 'step voice traits tied')


def _bar_steps(layout):
    return [step for step, bar in enumerate(layout['bar_before']) if bar]


def _pieces(tokens, bars):
    """Die Töne einer Stimme, am Taktstrich geteilt: [(Beginn, Länge, Tonhöhe oder None, gebunden?)]"""
    pieces = []
    for start, length, midi, _ in voice_events(tokens):
        cuts = [start, *(bar for bar in bars if start < bar < start + length), start + length]
        pieces += [(begin, end - begin, midi, begin != start) for begin, end in zip(cuts, cuts[1:])]
    return pieces


def repeated_notes(source, setting, repeats=None):
    """Was sich in einem Satz über den Taktstrich binden ließe oder gebunden ist -> [Repeated].

    repeats: Wiederholungen der Melodie als Paare (erster Ton, letzter Ton), gezählt über die Töne des Soprans ab 0."""
    layout, groups = analyze_source(source), target_groups(setting)
    bars = [bar for bar in _bar_steps(layout) if bar < len(groups)]
    voices = [_pieces([group[voice] for group in groups], bars) for voice in range(4)]
    sounding = [[midi for _, length, midi, _ in pieces for _ in range(length)] for pieces in voices]
    onsets = [start for start, _, midi, _ in map(tuple, voice_events([group[0] for group in groups])) if midi is not None]
    onsets.append(len(groups))
    breaks = set(layout['phrase_start_steps'])
    for first, last in repeats or ():
        breaks |= {onsets[note] for note in (first, last + 1) if 0 <= note < len(onsets)}

    found = []
    for voice in (1, 2, 3):
        pieces = [None, *voices[voice], None]
        for earlier, before, (step, length, midi, tied), after in zip(pieces, pieces[1:], pieces[2:-1], pieces[3:]):
            if step not in bars or step in breaks or midi is None or midi != before[2]:
                continue
            others = [sounding[other][step] for other in range(4) if other != voice]
            bass = sounding[3][step]
            dissonant = any((midi - other) % 12 in SEVENTHS_AND_SECONDS for other in others if other is not None) \
                or (voice != 3 and bass is not None and (midi - bass) % 12 == FOURTH)
            falls = after is not None and after[2] is not None and after[2] - midi in (-1, -2)
            stepped = earlier is not None and earlier[2] is not None and abs(midi - earlier[2]) in (1, 2)
            found.append(Repeated(step, voice, (dissonant, falls, voice == 3, length <= SHORT, length >= LONG,
                                                before[1] >= LONG, stepped), tied))
    return found


def _logistic(rows, outcomes, ridge=1.0):
    """Logistische Regression mit dem Newton-Verfahren -> (fester Teil, Gewichte...). ridge zieht alle Gewichte außer dem
    festen Teil ein wenig zur Null."""
    rows = np.column_stack([np.ones(len(rows)), np.asarray(rows, float)])
    pull = ridge * np.diag([0.0] + [1.0] * (rows.shape[1] - 1))
    weights, step = np.zeros(rows.shape[1]), np.ones(1)
    while abs(step).max() > 1e-9:
        chances = 1 / (1 + np.exp(-rows @ weights))
        step = np.linalg.solve((rows * (chances * (1 - chances))[:, None]).T @ rows + pull,
                               rows.T @ (np.asarray(outcomes, float) - chances) - pull @ weights)
        weights = weights + step
    return weights


@functools.lru_cache(maxsize=2)
def _bach(ties_file):
    """[(Quelle, Bachs Satz mit seinen Bindungen)] in der Originaltonart."""
    if not os.path.exists(ties_file):
        return []
    with open(ties_file, encoding='utf-8') as handle:
        return json.load(handle)[ORIGINAL_KEY::12]


@functools.lru_cache(maxsize=4)
def _habit(ties_file, works, *split):
    """Bachs Gewohnheit in den Chorälen mit diesen BWV-Nummern (erste, letzte): (fester Teil, Gewichte...) der
    Regression. Die Trainingschoräle bestimmt data_prep.split_chorales; split nennt, was sie in config.py festlegt."""
    with C.changed(RAW_DATA_FILE=ties_file):
        chorales = _bach(ties_file)
        trained = split_chorales([pair for pair in chorales for _ in range(12)])['train']
        numbers = [int(re.match(r'\d+', info['bwv'])[0]) for info in chorale_infos(trained)]
    notes = [note for number, bwv in zip(trained, numbers) if works[0] <= bwv <= works[1]
             for note in repeated_notes(*chorales[number])]
    return _logistic([note.traits for note in notes], [note.tied for note in notes])


def _replaced(setting, tokens):
    """Der Satz mit anderen Tokens an diesen Stellen: {(Schritt, Stimme): Token}"""
    out, step, voice = [], 0, 0
    for token in setting.split():
        if token == ';':
            step, voice = step + 1, 0
        elif token != '|':
            token, voice = tokens.get((step, voice), token), voice + 1
        out.append(token)
    return ' '.join(out)


def tie_over(source, setting, repeats=None):
    """Der Satz, in dem über den Taktstrich gebunden ist, was Bach wohl gebunden hätte. Ohne config.TIES_LIKE_BWV oder
    die Datendatei mit Überbindungen bleibt er, wie er ist."""
    if not C.TIES_LIKE_BWV or not _bach(C.TIES_DATA_FILE):
        return setting
    weights = _habit(C.TIES_DATA_FILE, tuple(C.TIES_LIKE_BWV), C.SPLIT, tuple(C.VAL_RIEMENSCHNEIDER),
                     tuple(C.TEST_RIEMENSCHNEIDER))
    notes = repeated_notes(source, setting, repeats)
    chances = [1 / (1 + np.exp(-weights[0] - np.dot(weights[1:], note.traits))) for note in notes]
    ranked = sorted(zip(chances, notes), key=lambda pair: -pair[0])
    return _replaced(setting, {(note.step, note.voice): '_' for _, note in ranked[:round(sum(chances))]})


def strike_again(source, setting):
    """Der Satz, in dem Alt, Tenor und Bass am Taktstrich neu einsetzen, wie in den Datendateien der Modelle."""
    groups, tokens = target_groups(setting), {}
    bars = set(_bar_steps(analyze_source(source)))
    for voice in range(1, max(map(len, groups), default=0)):
        now = '_'
        for step, group in enumerate(groups):
            if group[voice] != '_':
                now = group[voice]
            elif step in bars:
                tokens[step, voice] = now
    return _replaced(setting, tokens)


@functools.lru_cache(maxsize=2)
def _by_sound(ties_file):
    return {tuple(sounding_tokens(setting)): setting for _, setting in _bach(ties_file)}


def bach_with_ties(setting):
    """Einer von Bachs Sätzen, wie er ihn notiert hat: mit seinen Überbindungen, soweit config.TIES_DATA_FILE ihn kennt."""
    return _by_sound(C.TIES_DATA_FILE).get(tuple(sounding_tokens(setting)), setting)
