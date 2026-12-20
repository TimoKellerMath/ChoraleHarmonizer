"""Tonart einer Melodie ohne Satz vorschlagen: Grundton und Modus aus dem Sopran allein.

Das Tonart-Token der Quelle nennt den Grundton, auf dem der Satz schließt,
und den Modus (harmony.MODES). Bei Bachs Chorälen ist es an seinem Satz
gemessen (bach_chorales.measured_key); eine eigene Melodie hat keinen Satz.
Der Vorschlag hier zählt an Bachs Chorälen, wie eine Melodie zu ihrer
Tonart steht, und wählt für eine neue Melodie die Tonart, zu der sie danach
am besten passt:

  - Grundton: der Schlusston der Melodie oder der Ton eine Terz oder Quinte
    darunter (bei 356 der 366 Choräle endet der Sopran auf dem Grundton des
    Schlussklangs, bei sechs auf seiner Terz, bei vier auf seiner Quinte);
  - je Modus, wie oft er vorkommt, auf welcher Stufe der Sopran endet und
    welchen Anteil der klingenden Dauer jede der zwölf Stufen über dem
    Grundton hat.

Gezählt wird aus den Chorälen, die man übergibt: für die Erzeugung aus den
Trainingschorälen des Modells (phrase_endings.training_chorales), wie alles,
was die Suche über Bachs Sätze weiß.

Wie oft der Vorschlag trifft, sagt eine Kreuzprobe über die Melodiefamilien
der 366 Choräle (cross_validate; je Familie gezählt aus den übrigen, damit
kein Satz derselben Melodie hilft), an chorales-366-modes:
349 von 366 (95,4 %); Dur 181 von 184, Moll 141 von 142, phrygisch 25 von 29,
dorisch 1 von 6, mixolydisch 1 von 5 (HIT_RATE; ein Test rechnet nach).
Dorisch und mixolydisch erkennt der Vorschlag also fast nie: Ihr Tonvorrat
unterscheidet sich von Moll und Dur in einem einzigen Ton, und den setzt
erst Bachs Satz. Zum Vergleich: Der Schlusston als Grundton mit dem Modus,
dessen Leiter die Melodie am besten deckt, trifft 320 von 366 (87 %); er
nennt 32 Moll-Choräle dorisch.

Aufruf (rechnet die Kreuzprobe an der Datendatei nach):
    python key_suggestion.py [--data-file DATEI]
"""

import argparse
import collections
import math
import random

import config as C
from harmony import MODES, key_token, parse_mode
from token_format import source_steps, token_to_midi

FINAL_BELOW = (0, 3, 4, 7)   # so viele Halbtöne unter dem Schlusston der Melodie kann der Grundton liegen:
                             # der Schlusston selbst, die kleine oder große Terz oder die Quinte des Schlussklangs
PROFILE_WEIGHT = 16.0        # so viele Beobachtungen zählt das Tonprofil einer Melodie gegenüber Häufigkeit des
                             # Modus und Schlussstufe; in der Kreuzprobe gleich gut von 8 bis 24 (348 bis 349
                             # Treffer), bei 48 schlechter (335: Die Melodie allein entscheidet dann zu viel)
PRIOR_ALPHA, END_ALPHA, PROFILE_ALPHA = 0.5, 0.05, 0.01   # Glättung der drei Zählungen

# Trefferquote der Kreuzprobe an chorales-366-modes (cross_validate): (Treffer, Choräle) je Modus
HIT_RATE = {'major': (181, 184), 'minor': (141, 142), 'dorian': (1, 6), 'phrygian': (25, 29), 'mixolydian': (1, 5)}


# ====== ZÄHLEN ======

def melody_profile(source):
    """Melodie einer Quelle -> (Dauer je Tonklasse in Sechzehnteln, Tonklasse
    des letzten Tons); (None, None) für eine Quelle ohne Töne."""
    durations, last = [0.0] * 12, None
    for token in source_steps(source):
        if token == 'R':
            last = None
        elif token != '_':
            last = token_to_midi(token) % 12
        if last is not None:
            durations[last] += 1
    final = next((token_to_midi(token) % 12 for token in reversed(source_steps(source)) if token not in ('_', 'R')),
                 None)
    return (durations, final) if final is not None else (None, None)


def count_tables(sources):
    """Zählt an Quellen mit Tonart-Token, wie Melodien zu ihrer Tonart stehen.

    Returns: {'modes': Counter Modus -> Choräle,
              'ends': {Modus: Counter Halbtöne des Schlusstons über dem Grundton},
              'tones': {Modus: [Anteil der Dauer je Halbton über dem Grundton, summiert über die Choräle]}}"""
    tables = {'modes': collections.Counter(), 'ends': collections.defaultdict(collections.Counter),
              'tones': collections.defaultdict(lambda: [0.0] * 12)}
    for source in sources:
        final, mode = parse_mode(source)
        durations, last = melody_profile(source)
        if final is None or mode not in MODES or durations is None:
            continue
        total = sum(durations)
        tables['modes'][mode] += 1
        tables['ends'][mode][(last - final) % 12] += 1
        for pc, duration in enumerate(durations):
            tables['tones'][mode][(pc - final) % 12] += duration / total
    return tables


# ====== VORSCHLAGEN ======

def key_score(tables, durations, last, final, mode):
    """Wie gut die Tonart (final, mode) zur Melodie passt: Logarithmus der
    Häufigkeit des Modus, der Schlussstufe in diesem Modus und des Tonprofils
    der Melodie über diesem Grundton (mit PROFILE_WEIGHT Beobachtungen)."""
    chorales = tables['modes'][mode]
    if not chorales:
        return -math.inf
    total = sum(tables['modes'].values())
    score = math.log((chorales + PRIOR_ALPHA) / (total + PRIOR_ALPHA * len(MODES)))
    score += math.log((tables['ends'][mode][(last - final) % 12] + END_ALPHA) / (chorales + END_ALPHA * 12))
    length = sum(durations)
    for pc, duration in enumerate(durations):
        share = (tables['tones'][mode][(pc - final) % 12] + PROFILE_ALPHA * chorales / 12) \
            / (chorales * (1 + PROFILE_ALPHA))
        score += PROFILE_WEIGHT * duration / length * math.log(share)
    return score


def suggest_key(source, tables):
    """Schlägt die Tonart einer Melodie vor (ein Tonart-Token in der Quelle
    wird nicht beachtet). Returns: (Tonklasse des Grundtons, Modus); (None,
    None), wenn die Quelle keinen Ton hat oder nichts gezählt ist."""
    durations, last = melody_profile(source)
    if durations is None or not tables['modes']:
        return None, None
    candidates = [((last - below) % 12, mode) for below in FINAL_BELOW for mode in MODES]
    return max(candidates, key=lambda key: key_score(tables, durations, last, *key))


def hit_rate_text():
    """Ein Satz für die Ausgabe: wie oft ein solcher Vorschlag an Bachs
    Chorälen die gemessene Tonart trifft (HIT_RATE)."""
    hits, total = (sum(values[k] for values in HIT_RATE.values()) for k in (0, 1))
    rare = [HIT_RATE[mode] for mode in ('dorian', 'mixolydian')]
    return (f"Ein solcher Vorschlag trifft bei {hits} von Bachs {total} Chorälen die gemessene Tonart "
            f"({100 * hits / total:.0f} %): bei Dur und Moll fast immer, phrygisch bei "
            f"{HIT_RATE['phrygian'][0]} von {HIT_RATE['phrygian'][1]}, dorisch und mixolydisch nur bei "
            f"{sum(r[0] for r in rare)} von {sum(r[1] for r in rare)}")


# ====== NACHMESSEN ======

def cross_validate(raw_dataset, folds=10, seed=0):
    """Kreuzprobe über Melodiefamilien: Jeder Choral der Datendatei bekommt
    seinen Vorschlag aus den Chorälen der anderen Teile; die Sätze einer
    Melodie stehen immer im selben Teil.
    Returns: [(gemessene Tonart, Vorschlag)] je Choral, als (Tonklasse, Modus)."""
    from data_prep import ORIGINAL_KEY, melody_families
    sources = [raw_dataset[12 * i + ORIGINAL_KEY][0] for i in range(len(raw_dataset) // 12)]
    families = [sorted(family) for family in melody_families(raw_dataset)]
    random.Random(seed).shuffle(families)
    out = [None] * len(sources)
    for fold in range(folds):
        held_out = {index for family in families[fold::folds] for index in family}
        tables = count_tables(source for index, source in enumerate(sources) if index not in held_out)
        for index in held_out:
            out[index] = (parse_mode(sources[index]), suggest_key(sources[index], tables))
    return out


def hits_by_mode(results):
    """{Modus: (Treffer, Choräle)} aus cross_validate."""
    out = {mode: [0, 0] for mode in MODES}
    for truth, guess in results:
        out[truth[1]][0] += truth == guess
        out[truth[1]][1] += 1
    return {mode: tuple(counts) for mode, counts in out.items()}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Wie oft trifft der Tonart-Vorschlag aus der Melodie die gemessene Tonart?")
    parser.add_argument('--data-file', default=None, help="Datendatei (Standard: config.RAW_DATA_FILE)")
    args = parser.parse_args(argv)
    if args.data_file:
        C.RAW_DATA_FILE = args.data_file
    from data_prep import load_raw_dataset
    results = cross_validate(load_raw_dataset())
    by_mode = hits_by_mode(results)
    hits, total = sum(h for h, _ in by_mode.values()), len(results)
    print(f"{C.RAW_DATA_FILE}: Vorschlag trifft die gemessene Tonart bei {hits} von {total} Chorälen "
          f"({100 * hits / total:.1f} %); der Grundton stimmt bei "
          f"{sum(truth[0] == guess[0] for truth, guess in results)}")
    for mode, (hit, count) in by_mode.items():
        print(f"  {mode:<11} {hit} von {count}")
    misses = collections.Counter((key_token(*truth), key_token(*guess)) for truth, guess in results if truth != guess)
    print("Daneben (gemessen -> Vorschlag): " + ', '.join(f"{a} -> {b}" + (f" ({n}-mal)" if n > 1 else '')
                                                           for (a, b), n in misses.most_common()))


if __name__ == "__main__":
    main()
