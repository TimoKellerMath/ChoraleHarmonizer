"""Kalibriert die Gewichte der Partikel-Suche an Bach.

Die Suche gewichtet jeden Kandidaten mit exp(−Σ Gewicht × Anzahl) über die
Satzregeln (RULE_WEIGHTS) und die Textur-Merkmale (TEXTURE_WEIGHTS) aus
rules.py. Die Gewichte sollen nicht "Fehler verbieten", sondern die
Häufigkeiten der fertigen Sätze auf Bachs Häufigkeiten bringen: Was Bach
sich erlaubt, bleibt so häufig wie bei Bach.

Vorgehen:
  1. Bachs Raten je Merkmal (bach_targets), gezählt allein in seinen Sätzen
     der Trainingschoräle des Modells (Originaltonart). Von Bachs Sätzen der
     Choräle, auf denen gemessen wird, geht nichts ein, auch nicht in die
     Ziele: Sonst stellte sich die Suche auf Sätze ein, die sie nicht kennen
     darf.
     Fünf Merkmale folgen der Melodie (BY_MELODY). Vier von ihnen sind die
     Einsätze auf dem Schlag, der Quintfall in die Fermate, die Häufigkeit
     von Tonika und Dominante (sie folgen ihrem Rhythmus, ihren
     Zeilenschlüssen, ihren Tönen). Gemessen
     an 228 Paaren verschiedener Bach-Sätze derselben Melodie (python
     bach_likeness.py bach-vs-bach): Die Rate der Einsätze auf dem Schlag
     korreliert mit +0,57, der Anteil der Quintfall-Kadenzen mit +0,37, alle
     anderen Textur-Merkmale kaum (Einsätze auf der zweiten Achtel +0,04, auf
     den übrigen Sechzehnteln 0,00, dissonante Klänge auf dem Schlag +0,07,
     auf der Achtel +0,23). Wie bewegt und wie dissonant ein Satz ist,
     entscheidet also Bach und nicht die Melodie; dafür ist seine Rate im
     ganzen Training der Maßstab. Für die vier ist das Ziel, was Bach an
     Stellen dieser Art tut, bezogen auf die Melodien der Messmenge
     (melody_targets): je Schlag nach Lesart, Sopranstufe und danach, ob der
     Sopran dort einsetzt, liegt oder eine Fermate hält; je Fermate nach
     Lesart und Sopranstufe. Für die Trainingschoräle selbst, je
     Melodiefamilie aus den anderen vorhergesagt, liegt das näher an Bachs
     Satz als seine mittlere Rate (Fehler je Familie in Ereignissen pro 100
     Sechzehntel: Einsätze auf dem Schlag 1,8 statt 4,8, Quintfall 0,39 statt
     0,54, Tonika 1,0 statt 1,2, Dominante 0,9 statt 1,1). Von Bachs Sätzen
     der Messmenge selbst weicht die Vorhersage auf 37 Kalibrier-Chorälen um
     höchstens 5 % ab. Das fünfte sind die Einsätze auf der zweiten Achtel in der ersten
     Zeile: Wie viele es je 100 Sechzehntel sind, hängt daran, wie lang die
     erste Zeile gegen den ganzen Choral ist. Ziel ist Bachs Zahl je Schlag
     einer ersten Zeile.
     Die Merkmale der Zeilenschlüsse (rules.ENDING_FEATURES) folgen der
     Melodie noch enger. Ihr Ziel ist, was Bachs Tabelle aus den
     Trainingschorälen für die Melodien der Messmenge erwarten lässt
     (phrase_endings.expected_features). Ihr Gewicht wird nicht negativ
     (NEVER_REWARDED).
  2. Raten des Modells in Rohproben (ohne Suche). Startwert jeder Regel ist
     das Log-Ratio  log(Rate_Modell / Rate_Bach), nach unten bei 0 gekappt:
     Was das Modell von sich aus seltener tut als Bach, kostet nichts.
  3. Die Suche selbst verschiebt die Raten weiter (sie bevorzugt Kandidaten
     mit wenigen Einsätzen, die Auswahl des besten Partikels schärft nach).
     Deshalb wird nachgestellt: Suche laufen lassen, Raten der fertigen
     Sätze messen, jedes Gewicht um  Schritt × log(Rate_Ausgabe / Rate_Bach)
     verschieben, wiederholen. Regelgewichte bleiben >= 0; Textur-Gewichte
     dürfen negativ werden (dann wird das Merkmal belohnt, etwa Einsätze auf
     der zweiten Achtel, die die Suche sonst ausdünnt).
     Zwei Vorkehrungen gegen das Zählrauschen (36 Sätze je Durchgang, viele
     Ereignisse kommen darin nur ein paarmal vor): Wechselt die Abweichung
     eines Merkmals das Vorzeichen, halbiert sich sein Schritt; und eine
     Abweichung, die kleiner ist als die Streuung der Zählung, wird nur
     anteilig nachgestellt.
     Für den Schlussklang (AT_MOST) gilt der Startwert als Untergrenze: Er
     soll höchstens so oft mit Mollterz oder unvollständig enden wie bei
     Bach, und die Suche entscheidet ihn je Choral ganz oder gar nicht.
  4. Ergebnis: Mittel der Gewichte der letzten Durchgänge (glättet das
     Rauschen seltener Ereignisse).

Gemessen wird auf Chorälen, die das Modell nicht gesehen hat. Beim
Melodie-Split sind das die Choräle der Menge 'calib', also die
zurückgehaltenen ohne die 15 festen Messchoräle. Unabhängig von den 15 sind
sie nicht: Es sind genau die Choräle, deren Melodie mit einem der 15
verwandt ist (jeder der 15 hat ein bis sieben Verwandte darunter, einer steht
als Dublette des Datensatzes selbst darunter). Von ihnen gehen nur die
Melodien ein: Die Suche läuft auf ihnen, und ihre Raten werden mit den
Zielen aus den Trainingschorälen verglichen.

Aufruf:
    python measure_rule_weights.py --model-dir models/NAME [--chorales calib]
        [--iterations 8] [--runs 1] [--raw-only] [--warm] [--only MERKMAL,...]
        [--write] [--out DATEI] [--set KEY=VALUE ...]

--warm stellt von den gespeicherten Gewichten des Modells aus nach (nach
kleinen Änderungen an der Suche, oder wenn ein Merkmal dazugekommen ist).

--only stellt nur die genannten Merkmale nach, alle anderen Gewichte bleiben,
wie sie gespeichert sind (nur mit --warm). So lässt sich ein neues Merkmal
einzeln einführen und sein Effekt getrennt messen.

--write legt das Ergebnis als <model-dir>/search_weights.json ab; die Suche
lädt die Datei automatisch (rules.load_search_weights). Ohne --write
wird nur die Tabelle ausgegeben. In der Datei steht auch, mit welchen
Schaltern der Suche kalibriert wurde (rules.SEARCH_OPTIONS): Die Suche
übernimmt sie mit den Gewichten. Ein Lauf ohne Startdatei (ohne --warm, oder
mit --warm an einem Modell ohne gespeicherte Gewichte) kalibriert mit den
Schaltern aus rules.CALIBRATION_OPTIONS, ein Lauf mit
Startdatei mit deren Schaltern; --set ENDING_LOOKAHEAD=True usw. erzwingt
einen Schalter in beiden Fällen.
"""

import argparse
import collections
import json
import math
import os
import random
import time

import config as C
from bach_likeness import CHORALE_SETS, load_harmonizer, select_chorales
from harmony import parse_key
from phrase_endings import ending_context, expected_features, training_chorales
from rules import (ENDING_FEATURES, RULE_NAMES, RULE_WEIGHTS, SEARCH_OPTIONS, SEARCH_WEIGHTS_FILE, TEXTURE_NAMES,
                   TEXTURE_WEIGHTS, calibration_switches, feature_counts, load_search_weights, rule_key,
                   search_option, texture_events)
from token_format import analyze_source, source_steps, token_to_midi

EPS = 0.02          # Glättung, in Ereignissen pro 100 Sechzehntel
EPS_CHORALE = 1.0   # Glättung für Merkmale je Choral, in Prozent der Choräle
W_MAX = 8.0         # Obergrenze der Regelgewichte (Bach-Rate 0 ergäbe sonst unendlich)
T_MAX = 3.0         # Grenze der Textur-Gewichte nach beiden Seiten
# einmal je Choral: Rate in Prozent der Choräle
PER_CHORALE = ('schluss_mollterz', 'schluss_unvollstaendig', 'schluss_nicht_grundton')
FIXED = ('stagnation',)               # Wächter-Regel: Bach-Rate exakt 0, bleibt hart
# folgt der Melodie: Ziel ist, was Bach in den Trainingschorälen an Stellen dieser Art tut (melody_targets)
BY_MELODY = ('einsatz_schlag', 'kadenz_quintfall', 'klang_tonika', 'klang_dominante', 'einsatz_achtel_zeile1')
# Art der Stelle (melody_places) -> was dort zählt
FEATURES_AT = {'schlag': ('einsatz_schlag', 'klang_tonika', 'klang_dominante'), 'fermate': ('kadenz_quintfall',),
               'zeile1': ('einsatz_achtel_zeile1',)}
PLACE_PRIOR = 8.0   # so viele eigene Beobachtungen wiegt Bachs Rate in der Lesart gegenüber der an Stellen dieser Art
# höchstens so häufig wie bei Bach: das Gewicht fällt nicht unter das Log-Ratio der Rohproben
AT_MOST = PER_CHORALE
# Die Merkmale der Zeilenschlüsse halten zurück, was die Suche an den Fermaten übertreibt; ihr Gewicht wird
# nicht negativ. Belohnt würde sonst jeder seltene Schluss, am meisten der, den Bach nie setzt, oder ein weiterer
# Schluss auf der III. Stufe im selben Satz. Für diesen ist es gemessen: Auf den 37 Kalibrier-Chorälen des
# Modells der Voreinstellung liegt seine Rate mit dem Gewicht +0,21 wie mit −0,19 und mit −0,16 am Ziel (0,129, 0,122
# und 0,127 je 100 Sechzehntel, Ziel 0,125). Die Zählung bestimmt das Vorzeichen also nicht: Drei
# Kalibrierungen fanden diese drei Werte, und ein negatives Gewicht belohnt, was das Merkmal bremsen soll.
NEVER_REWARDED = ENDING_FEATURES
STEP_START, STEP_MIN = 0.8, 0.1       # Schrittweite des Nachstellens je Merkmal
SAMPLING_KEYS = ('SAMPLING_FLOOR', 'PITCH_TEMPERATURE', 'PITCH_TOP_P', 'HOLD_BIAS', 'GEN_CANDIDATES',
                 'RULE_PENALTY_WEIGHT', 'CONSENSUS_WEIGHT', 'RESAMPLE_ESS', 'REPEAT_NOTE_PENALTY',
                 'PARALLEL_PENALTY')


def feature_totals(pairs):
    """(Quelle, Zielsequenz)-Paare -> (dict Merkmal -> Anzahl, Sechzehntel,
    Sätze). Die Zeilenschlüsse werden an Bachs Tabelle aus den
    Trainingschorälen des geltenden Splits gemessen (phrase_endings)."""
    totals = {name: 0 for name in RULE_NAMES + TEXTURE_NAMES}
    steps = 0
    endings = {}
    for src, target in pairs:
        if src not in endings:
            endings[src] = ending_context(src)
        tokens = target.split()
        steps += tokens.count(';')
        for name, count in feature_counts(tokens, *rule_key(src), endings[src]).items():
            totals[name] += count
    return totals, steps, len(pairs)


def ending_targets(sources):
    """Zielraten der Zeilenschluss-Merkmale für diese Melodien, pro 100
    Sechzehntel: was Bachs Tabelle aus den Trainingschorälen des geltenden
    Splits für sie erwarten lässt (phrase_endings.expected_features). Bachs
    eigene Sätze dieser Melodien gehen nicht ein."""
    totals = dict.fromkeys(ENDING_FEATURES, 0.0)
    steps = 0
    for src in sources:
        steps += len(source_steps(src))
        for name, value in expected_features(src).items():
            totals[name] += value
    return {name: 100.0 * value / max(1, steps) for name, value in totals.items()}


def feature_rates(pairs):
    """(Quelle, Zielsequenz)-Paare -> dict Merkmal -> Rate pro 100 Sechzehntel
    (PER_CHORALE: Prozent der Choräle)."""
    totals, steps, n = feature_totals(pairs)
    return {name: 100.0 * count / max(1, n if name in PER_CHORALE else steps)
            for name, count in totals.items()}


# ====== ZIELRATEN, BEZOGEN AUF DIE MELODIE ======

def melody_places(source):
    """Die Stellen, an denen eine Melodie den Merkmalen aus BY_MELODY
    Gelegenheit gibt: {(Art, Sechzehntel-Schritt): Kontext}.

      'schlag':   jeder Schlag. Kontext: (Lesart, Sopranstufe, die dort
                  klingt, in Halbtönen über der Tonika (None: Pause), und ob
                  der Sopran dort einsetzt ('einsatz'), liegt ('liegt') oder
                  einen Fermatenton hält ('fermate'))
      'fermate':  jeder Fermatenton. Kontext: (Lesart, Sopranstufe)
      'zeile1':   jeder Schlag der ersten Zeile. Kontext: (Lesart,)

    Leer ohne Tonart-Token."""
    tonic, reading = parse_key(source)
    if tonic is None:
        return {}
    measure_pos = analyze_source(source)['measure_pos']
    places = {}
    degree, under_fermata, first_line = None, False, True
    for step, token in enumerate(source_steps(source)):
        onset = token != '_'
        if onset:
            pitch = token_to_midi(token)
            degree = (pitch - tonic) % 12 if isinstance(pitch, int) else None
            first_line = first_line and not under_fermata    # der Ton nach der ersten Fermate beginnt die zweite Zeile
            under_fermata = token.endswith('^')
            if under_fermata:
                places['fermate', step] = (reading, degree)
        if measure_pos[step] % 4 == 0:
            places['schlag', step] = (reading, degree, 'einsatz' if onset else 'fermate' if under_fermata else 'liegt')
            if first_line:
                places['zeile1', step] = (reading,)
    return places


def melody_events(source, target):
    """Wo die Merkmale aus BY_MELODY in einem Satz fallen: {(Art, Schritt):
    Counter Merkmal -> Anzahl}, Art und Schritt wie in melody_places."""
    fermatas = [step for step, token in enumerate(source_steps(source)) if token.endswith('^')]
    found = collections.defaultdict(collections.Counter)
    for step, name in texture_events(target.split(), *rule_key(source)):
        if name in FEATURES_AT['schlag']:
            found['schlag', step][name] += 1
        elif name in FEATURES_AT['zeile1']:
            found['zeile1', step - 2][name] += 1    # die zweite Achtel gehört zum Schlag davor
        elif name == 'kadenz_quintfall':
            # der Quintfall zählt mit dem ersten Terzklang unter dem Fermatenton: zur Fermate davor
            found['fermate', max(fermata for fermata in fermatas if fermata <= step)][name] += 1
    return found


def count_places(pairs):
    """Zählt in Bachs Sätzen ((Quelle, Satz)-Paare), wie oft die Merkmale aus
    BY_MELODY an Stellen jeder Art fallen. Returns (cells, readings): je dict
    Schlüssel -> Counter mit 'n' (Zahl der Stellen) und der Summe je Merkmal;
    cells nach (Art, Kontext), readings gröber nach (Art, Lesart)."""
    cells = collections.defaultdict(collections.Counter)
    readings = collections.defaultdict(collections.Counter)
    for source, target in pairs:
        found = melody_events(source, target)
        for (kind, step), context in melody_places(source).items():
            for counter in (cells[kind, context], readings[kind, context[0]]):
                counter['n'] += 1
                counter.update(found.get((kind, step), ()))
    return cells, readings


def melody_targets(pairs, sources):
    """Zielraten der Merkmale aus BY_MELODY für eine Messmenge mit diesen
    Melodien (sources), pro 100 Sechzehntel: an jeder Stelle der Melodien die
    Rate, die Bach in seinen Sätzen (pairs) an Stellen mit demselben Kontext
    zeigt. Seltene Kontexte erben von der Rate ihrer Lesart, die dabei so
    viel zählt wie PLACE_PRIOR eigene Beobachtungen."""
    cells, readings = count_places(pairs)
    totals = dict.fromkeys(BY_MELODY, 0.0)
    steps = 0
    for source in sources:
        steps += len(source_steps(source))
        for (kind, _), context in melody_places(source).items():
            cell, reading = cells.get((kind, context), {}), readings.get((kind, context[0]), {})
            for name in FEATURES_AT[kind]:
                prior = reading.get(name, 0) / max(1, reading.get('n', 0))
                totals[name] += (cell.get(name, 0) + PLACE_PRIOR * prior) / (cell.get('n', 0) + PLACE_PRIOR)
    return {name: 100.0 * value / max(1, steps) for name, value in totals.items()}


def bach_targets(sources, train=None):
    """Bachs Raten je Merkmal als Ziel für eine Messmenge mit diesen Melodien
    (sources: nur die Quellen; Bachs Sätze der Messmenge gehen nicht ein).

    Gezählt wird allein in Bachs Sätzen der Trainingschoräle (train: wie von
    phrase_endings.training_chorales; None: die des geltenden Splits): seine
    Rate dort, für die Merkmale aus BY_MELODY und die der Zeilenschlüsse
    bezogen auf die Melodien der Messmenge (melody_targets, ending_targets)."""
    train = training_chorales() if train is None else train
    pairs = [(source, target) for _, source, target, _ in train]
    targets = feature_rates(pairs)
    targets.update(melody_targets(pairs, sources))
    targets.update(ending_targets(sources))
    return targets


def adjust(weights, steps, deviation, previous, counts, only=None):
    """Ein Nachstell-Schritt (verändert weights und steps).

    deviation: log(Rate_Ausgabe / Rate_Bach) je Merkmal; previous: dasselbe
    aus dem vorigen Durchgang (oder None); counts: gezählte Ereignisse in den
    Ausgaben. Die Streuung des Log-Ratios aus der Zählung ist etwa
    1 / sqrt(Anzahl + 1); Abweichungen in dieser Größe sind Rauschen.
    only: nur diese Merkmale nachstellen (None: alle)."""
    for name, d in deviation.items():
        if only is not None and name not in only:
            continue
        if previous is not None and d * previous[name] < 0:
            steps[name] = max(STEP_MIN, steps[name] / 2)
        noise = 1.0 / math.sqrt(counts[name] + 1)
        trust = d * d / (d * d + noise * noise)
        weights[name] = clip(name, weights[name] + steps[name] * trust * d)


def log_ratio(observed, bach, name):
    eps = EPS_CHORALE if name in PER_CHORALE else EPS
    return math.log((observed[name] + eps) / (bach[name] + eps))


def clip(name, value):
    if name in TEXTURE_WEIGHTS:
        return min(max(value, 0.0 if name in NEVER_REWARDED else -T_MAX), T_MAX)
    return min(max(value, 0.0), W_MAX)


def current_weights():
    return {**RULE_WEIGHTS, **TEXTURE_WEIGHTS}


def within_bounds(weights, only=None):
    """Bringt die Gewichte, die nachgestellt werden, in ihre Grenzen (verändert
    weights): Eine Startdatei kann ein Gewicht mitbringen, das die Grenzen
    nicht zulassen, etwa ein negatives für ein Merkmal, das nicht
    belohnt wird. only: wie bei adjust."""
    for name, value in weights.items():
        if name not in FIXED and (only is None or name in only):
            weights[name] = clip(name, value)


def start_unknown(weights, path, raw, bach, only=None):
    """Regeln und Merkmale der Zeilenschlüsse, die die Startdatei (path) noch
    nicht kennt, weil sie nach ihr eingeführt sind, beginnen wie eine Regel
    beim Kaltstart beim Log-Ratio der Rohproben (verändert weights). only: wie
    bei adjust. Returns: ihre Namen."""
    if not path:
        return []
    with open(path, encoding='utf-8') as f:
        stored = json.load(f)
    names = [name for name in RULE_NAMES + ENDING_FEATURES
             if name not in stored.get('rules', {}) and name not in stored.get('texture', {})
             and name not in FIXED and (only is None or name in only)]
    weights.update({name: round(clip(name, log_ratio(raw, bach, name)), 2) for name in names})
    return names


def set_weights(weights):
    for name, value in weights.items():
        (TEXTURE_WEIGHTS if name in TEXTURE_WEIGHTS else RULE_WEIGHTS)[name] = value


def print_table(bach, raw, output, weights):
    """Suche: Raten der fertigen Sätze, gemittelt über die letzten Durchgänge."""
    print(f"\n{'Merkmal':30s} {'Bach':>8s} {'Rohprobe':>9s} {'Suche':>8s} {'Gewicht':>8s}")
    for name in sorted(weights, key=lambda n: -abs(weights[n])):
        out = f"{output[name]:8.2f}" if output else f"{'–':>8s}"
        unit = ' % der Choräle' if name in PER_CHORALE else ''
        print(f"{name:30s} {bach[name]:8.2f} {raw[name]:9.2f} {out} {weights[name]:8.2f}{unit}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--model-dir', default=C.MODEL_DIR)
    parser.add_argument('--chorales', default=None, choices=CHORALE_SETS,
                        help="Messmenge (bach_likeness.select_chorales); Standard: calib beim Melodie-Split, sonst old15")
    parser.add_argument('--iterations', type=int, default=8)
    parser.add_argument('--runs', type=int, default=1, help="Suchläufe je Choral und Durchgang")
    parser.add_argument('--raw-samples', type=int, default=4, help="Rohproben je Choral")
    parser.add_argument('--raw-only', action='store_true', help="nur Schritt 1 und 2 (Log-Ratios aus Rohproben)")
    parser.add_argument('--warm', action='store_true', help="von den aktuellen Gewichten aus nachstellen")
    parser.add_argument('--only', default=None, metavar='MERKMAL,...',
                        help="nur diese Merkmale nachstellen, alle anderen Gewichte bleiben (mit --warm)")
    parser.add_argument('--average', type=int, default=3, help="Mittel über so viele letzte Durchgänge")
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--write', action='store_true', help=f"Ergebnis nach <model-dir>/{SEARCH_WEIGHTS_FILE}")
    parser.add_argument('--out', default=None, help="Ergebnis in diese Datei (statt ins Modellverzeichnis)")
    parser.add_argument('--set', action='append', default=[], metavar='KEY=VALUE')
    args = parser.parse_args(argv)
    only = set(args.only.split(',')) if args.only else None
    if only is not None:
        unknown = sorted(only - set(RULE_NAMES + TEXTURE_NAMES))
        if unknown or not args.warm:
            parser.error(f"--only: unbekannte Merkmale {', '.join(unknown)}" if unknown else "--only braucht --warm")

    import torch

    harmonizer, raw_data = load_harmonizer(args.model_dir)
    for key, value in C.parse_overrides(args.set).items():
        setattr(C, key, value)
    which = args.chorales or ('calib' if C.SPLIT == 'melody' else 'old15')
    chorales = select_chorales(raw_data, which, harmonizer.tokenizer)
    torch.manual_seed(args.seed)
    random.seed(args.seed)
    print(f"Modell {args.model_dir}, Messmenge '{which}': {len(chorales)} Choräle")

    # ---- 1. Bachs Raten: aus den Trainingschorälen, von der Messmenge nur die Melodien ----
    bach = bach_targets([src for _, src, _ in chorales], training_chorales(raw_data))

    # ---- 2. Rohproben: Startwerte ----
    start = time.time()
    samples = []
    for _, src, _ in chorales:
        samples += [(src, out) for out in harmonizer.sample(src, args.raw_samples, search=False)[0]]
    raw = feature_rates(samples)
    print(f"Rohproben: {len(samples)} Sätze in {time.time() - start:.0f} s")

    path = load_search_weights(args.model_dir) if args.warm else None
    calibration_switches(path)
    if args.warm:
        weights = current_weights()
        for name in start_unknown(weights, path, raw, bach, only):
            print(f"neu: {name} beginnt bei {weights[name]:.2f}")
        within_bounds(weights, only)
    else:
        weights = {name: 0.0 for name in TEXTURE_NAMES}
        for name in RULE_NAMES:
            weights[name] = RULE_WEIGHTS[name] if name in FIXED else round(clip(name, log_ratio(raw, bach, name)), 2)
    # Den Schlussklang entscheidet die Suche je Choral ganz oder gar nicht (die
    # Mehrheit der Partikel setzt sich durch); der Mittelwert über die Messmenge
    # ist dafür ein schlechter Regler. Untergrenze ist deshalb das Log-Ratio
    # der Rohproben: so viel seltener als das Modell schließt Bach so.
    floor = {name: round(clip(name, log_ratio(raw, bach, name)), 2)
             for name in AT_MOST if only is None or name in only}
    weights.update({name: max(weights[name], floor[name]) for name in floor})
    set_weights(weights)

    # ---- 3. Nachstellen an den fertigen Sätzen ----
    history, output, previous = [], None, None
    steps = {name: STEP_START for name in weights}
    for iteration in range(0 if args.raw_only else args.iterations):
        start = time.time()
        outputs = []
        for _, src, _ in chorales:
            for _ in range(args.runs):
                outputs.append((src, harmonizer.sample(src, max(2, C.GEN_CANDIDATES), search=True)[0][0]))
        counts, sixteenths, n = feature_totals(outputs)
        output = {name: 100.0 * count / max(1, n if name in PER_CHORALE else sixteenths)
                  for name, count in counts.items()}
        history.append((dict(weights), output))
        deviation = {name: log_ratio(output, bach, name) for name in weights if name not in FIXED}
        # stellbar ist ein Merkmal, wenn sein Gewicht noch in die nötige Richtung kann
        open_ = [name for name, d in deviation.items()
                 if name in TEXTURE_WEIGHTS or d > 0 or weights[name] > 0]
        clear = [name for name in open_ if abs(deviation[name]) > 2.0 / math.sqrt(counts[name] + 1)]
        worst = sorted(clear, key=lambda name: -abs(deviation[name]))[:5]
        print(f"Durchgang {iteration + 1}/{args.iterations} ({time.time() - start:.0f} s): mittlere Abweichung "
              f"{sum(abs(deviation[name]) for name in open_) / max(1, len(open_)):.3f} über {len(open_)} stellbare "
              f"Merkmale; deutlich daneben ({len(clear)}): "
              + (', '.join(f"{name} {deviation[name]:+.2f}" for name in worst) or '–'), flush=True)
        adjust(weights, steps, deviation, previous, counts, only)
        weights.update({name: max(weights[name], floor[name]) for name in floor})
        previous = deviation
        set_weights(weights)

    # ---- 4. Mittel der letzten Durchgänge ----
    if history:
        tail = [w for w, _ in history[-args.average:]] + [weights]
        tail = tail[-args.average:]
        weights = {name: round(sum(w[name] for w in tail) / len(tail), 2) for name in weights}
        set_weights(weights)
        recent = [rates for _, rates in history[-args.average:]]
        output = {name: sum(rates[name] for rates in recent) / len(recent) for name in recent[0]}
    print_table(bach, raw, output, weights)

    result = {
        'rules': {name: weights[name] for name in RULE_NAMES},
        'texture': {name: weights[name] for name in TEXTURE_NAMES},
        'search': {name: search_option(name) for name in SEARCH_OPTIONS},
        'meta': {
            'model_dir': args.model_dir, 'date': time.strftime('%Y-%m-%d %H:%M'), 'chorales': which,
            'iterations': 0 if args.raw_only else args.iterations, 'runs': args.runs,
            'warm': args.warm, 'only': sorted(only) if only else None,
            'sampling': {key: getattr(C, key) for key in SAMPLING_KEYS},
            'unit': 'Ereignisse pro 100 Sechzehntel; ' + ', '.join(PER_CHORALE) + ': Prozent der Choräle',
            'targets': 'Bachs Sätze der Trainingschoräle; ' + ', '.join(BY_MELODY + ENDING_FEATURES)
                       + ': bezogen auf die Melodien der Messmenge',
            'bach_rates': {name: round(value, 3) for name, value in bach.items()},
            'raw_rates': {name: round(value, 3) for name, value in raw.items()},
            'output_rates': {name: round(value, 3) for name, value in output.items()} if output else None,
        },
    }
    path = args.out or (os.path.join(args.model_dir, SEARCH_WEIGHTS_FILE) if args.write else None)
    if path:
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
        print(f"\nGewichte gespeichert in {path}")
    else:
        print("\nNichts gespeichert (--write oder --out DATEI).")


if __name__ == "__main__":
    main()
