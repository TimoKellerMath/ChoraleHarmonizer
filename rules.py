"""Satzregeln: was an einem vierstimmigen Satz geprüft wird und was es kostet.

RuleState führt einen Satz Sechzehntel für Sechzehntel durch die Regeln und
meldet, welche an jeder Stelle verletzt sind; daneben zählt er
Textur-Merkmale (Einsätze, Bassbewegung, Klänge). RULE_WEIGHTS und
TEXTURE_WEIGHTS sagen, was ein Ereignis einen Kandidaten in der
Partikel-Suche kostet (generation.py).

Die Gewichte sind an Bach gemessen und nicht aus dem Lehrbuch übernommen:
measure_rule_weights.py stellt sie so ein, dass die fertigen Sätze jedes
Ereignis etwa so oft zeigen wie Bachs eigene Sätze. Was Bach sich erlaubt,
ist deshalb nicht verboten. Ein Modell bringt seine Gewichte als
search_weights.json im Modellverzeichnis mit (load_search_weights).

Reines Python ohne torch: Die Werkzeuge, die gespeicherte Sätze lesen und
auswerten, brauchen dafür kein Modell.
"""

import json
import math
import os

import config as C
from harmony import (DISSONANT, SEVENTH_CHORDS, classify_pcs, is_augmented_second, is_dissonant, key_signature,
                     parse_key, parse_mode, third_quality, triad)
from token_format import parse_grid, token_to_midi


LETTER_ORDER = 'CDEFGAB'


# Gewichte der Satzregeln in der Partikel-Suche. Jeder Verstoß kostet einen
# Kandidaten den Faktor exp(-Gewicht). Die Gewichte sind keine Strafen für
# Fehler, sondern so eingestellt, dass die fertigen Sätze jede Regel etwa so
# oft verletzen wie Bach (measure_rule_weights.py: Suche laufen lassen, Raten
# messen, nachstellen, wiederholen). Was das Modell von sich aus seltener tut
# als Bach, kostet nichts (Gewicht 0).
# Kalibriert für ein Modell mit geschätzten Tonarten (343 Choräle) mit den
# Sampling-Einstellungen aus config.py, auf 36 Chorälen, die das Modell nicht
# gesehen hat. Kommentar je Regel: Bachs Rate / Rohproben des Modells / fertige
# Sätze der Suche, in Ereignissen je 100 Sechzehntel (Schlussklang: Prozent
# der Choräle). Ein anderes Modell bringt seine Gewichte als
# search_weights.json im Modellverzeichnis mit (load_search_weights); nach
# jedem Training neu kalibrieren:
#   python measure_rule_weights.py --model-dir <Modellverzeichnis> --write
# 'stagnation' ist eine Wächter-Regel (Bach-Rate exakt 0) und bleibt hart.
RULE_WEIGHTS = {
    'stagnation':                    100.0,  # Bach 0.00 / Modell 0.00 — Wächter, nicht kalibriert
    'uebermaessige_sekunde':          2.59,  # Bach 0.01 / roh 0.08 / Suche 0.00
    'kadenz_unklar':                  1.84,  # Bach 0.02 / roh 0.12 / Suche 0.02
    'dissonanz_kette':                1.38,  # Bach 0.01 / roh 0.07 / Suche 0.02
    'schluss_unvollstaendig':         1.37,  # Bach 1.75 % / roh 0.00 % / Suche 3.24 %
    'vorhalt_unaufgeloest':           1.15,  # Bach 0.06 / roh 0.21 / Suche 0.07
    'bass_wiederholung':              0.88,  # Bach 0.98 / roh 1.28 / Suche 1.05
    'verdeckte':                      0.82,  # Bach 0.19 / roh 0.31 / Suche 0.19
    'akzent_parallelen':              0.77,  # Bach 0.48 / roh 0.86 / Suche 0.52
    'alle_gleiche_richtung':          0.71,  # Bach 1.23 / roh 1.75 / Suche 1.12
    'leerer_klang':                   0.62,  # Bach 0.32 / roh 0.57 / Suche 0.27
    'tritonus_unaufgeloest':          0.61,  # Bach 0.10 / roh 0.21 / Suche 0.11
    'dissonanz_unaufgeloest':         0.57,  # Bach 0.51 / roh 0.82 / Suche 0.51
    'sprung_ohne_ausgleich':          0.29,  # Bach 0.97 / roh 1.02 / Suche 0.97
    'sprung_ueber_oktave':            0.26,  # Bach 0.05 / roh 0.04 / Suche 0.05
    'tritonus_aufgeloest':            0.25,  # Bach 0.27 / roh 0.28 / Suche 0.29
    'dissonanz_angesprungen_schlag':  0.24,  # Bach 0.55 / roh 0.74 / Suche 0.58
    'unisono_tb':                     0.22,  # Bach 1.17 / roh 1.49 / Suche 1.11
    'dissonanz_unaufgeloest_schlag':  0.20,  # Bach 0.31 / roh 0.39 / Suche 0.33
    'ueberschneidung_klein':          0.17,  # Bach 1.06 / roh 1.30 / Suche 1.04
    'terzverdopplung_dur':            0.14,  # Bach 1.70 / roh 1.51 / Suche 1.54
    'schluss_mollterz':               0.14,  # Bach 3.50 % / roh 4.17 % / Suche 0.00 %
    'parallelen':                     0.13,  # Bach 0.18 / roh 0.21 / Suche 0.17
    # Ohne Gewicht: Diese drei sagen, wo sich ein fertiger Satz nachbessern lässt (revision.py,
    # config.REVISION_RULES). Bach 0.01, 0.01 und 0.00 / roh 0.06, 0.05 und 0.05 (Modell der
    # Voreinstellung). Ein Gewicht gegen Parallelen der Außenstimmen (1.86) ist gemessen und verworfen: Die Suche weicht ihnen aus, indem sie eine andere Kadenz wählt, und der Grundton
    # stimmt um 0.6 Punkte seltener mit Bachs Satz überein.
    'parallelen_aussenstimmen':       0.00,
    'parallelen_tenor_bass':          0.00,
    'umfang':                         0.00,
    'dissonanz_angesprungen':         0.07,  # Bach 1.06 / roh 1.10 / Suche 1.07
    'kreuzung':                       0.00,  # Bach 0.80 / roh 0.54 / Suche 0.45
    'ueberschneidung_gross':          0.00,  # Bach 0.91 / roh 0.83 / Suche 0.66
    'abstand':                        0.00,  # Bach 0.54 / roh 0.18 / Suche 0.17
    'unisono_hoch':                   0.00,  # Bach 1.20 / roh 1.25 / Suche 1.12
    'septsprung':                     0.00,  # Bach 0.10 / roh 0.12 / Suche 0.08
    'ton_wiederholung':               0.00,  # Bach 2.94 / roh 2.08 / Suche 2.45
    # für dieses Modell ohne Gewicht: Seine Tonart-Tokens sind geschätzt, und Bachs
    # Sätze schließen in 15 % der Choräle nicht auf der Tonika, die sie nennen.
    # Mit gemessenen Tonarten (config.RAW_DATA_FILE) kalibriert sie auf etwa 7.85.
    'schluss_nicht_grundton':         0.00,
}

# Textur-Merkmale: keine Satzfehler, sondern Größen, deren Häufigkeit zu Bach
# passen soll. Die Suche zählt sie wie Regeln mit, aber die Gewichte dürfen
# negativ sein (dann wird das Merkmal belohnt). Zweck:
#   einsatz_*:        hebt auf, dass die Auswahl nach Regeln und Konsens karge
#                     Kandidaten bevorzugt (jeder Einsatz ist eine Gelegenheit
#                     für einen Verstoß) — getrennt nach Schlag, zweiter Achtel
#                     und übrigen Sechzehnteln; je Einsatz in Alt, Tenor, Bass
#   klang_dissonant_*: nicht terzgeschichteter Klang auf dem Schlag bzw. auf
#                     der zweiten Achtel (dort nur, wenn eine Stimme einsetzt)
#   kadenz_quintfall: der Grundton fällt in den Fermatenklang um eine Quinte
#                     (V-I, in Halbschlüssen II-V). Bach schließt so zwei von
#                     drei Zeilen, ein Modell ohne Vorschau vier von zehn, mit
#                     Vorschau gut die Hälfte.
#   bass_schritt, bass_sprung: der Bass geht einen Sekundschritt bzw. springt
#                     (ab der kleinen Terz). Zusammen mit bass_wiederholung
#                     legen die Raten fest, welcher Anteil der Bassbewegung
#                     stufenweise ist (Bach: 64 %).
#   klang_tonika, klang_dominante: auf dem Schlag setzt ein Terzklang über der
#                     ersten bzw. fünften Stufe ein. Der Konsens der Partikel
#                     bevorzugt die häufigsten Akkorde; ohne Gegengewicht stehen
#                     in Dur 34 % Tonika und 24 % Dominante statt 27 und 20 %.
#   einsatz_achtel_zeile1: die Einsätze auf der zweiten Achtel in der ersten
#                     Zeile des Chorals, noch einmal für sich. Bach beginnt
#                     ruhiger, als er weitergeht: Bewegt sind bei ihm 47 % der
#                     Schläge der ersten Zeile und 53 bis 56 % ab der dritten.
#                     Das Gewicht von einsatz_achtel gilt für den ganzen
#                     Choral; wo es Bewegung belohnt, wird der Anfang zu
#                     unruhig (Voreinstellung: Rohproben 48, Suche 55 %,
#                     mit diesem Merkmal 49 %).
# Nicht dabei, weil gemessen und verworfen:
#   Septakkorde auf dem Schlag. Ein Gewicht hebt ihre Rate auf Bachs Wert (14
#                     statt 11 % der Schlagklänge), aber der Bass stimmt dann
#                     seltener mit Bachs Satz überein: Die Suche weiß nicht,
#                     wo Bach sie setzt.
#   leiterfremde Töne auf dem Schlag, an denen man Zwischendominanten erkennt.
#                     Auch hier trifft ein Gewicht Bachs Rate (13 statt 10 %
#                     der Schläge), aber in Dur enden dann mehr Zeilen auf der
#                     dritten Stufe (in C-Dur mit E-Dur), selbst wenn das
#                     Merkmal unter Fermaten nicht zählt.
# Kalibriert werden sie wie die Regelgewichte von measure_rule_weights.py:
# so lange nachgestellt, bis die fertigen Sätze Bachs Raten treffen.
#
# Zeilenschlüsse. Was diese Merkmale über Bach
# wissen, ist aus den Trainingschorälen des Modells gezählt und nie aus den
# Chorälen, auf denen gemessen wird (phrase_endings.py); auch ihre Zielraten
# stammen von dort, bezogen auf die Melodie (phrase_endings.expected_features).
#   zeilenschluss_stufe: wie unwahrscheinlich der Klang, mit dem die Zeile
#                     schließt, nach Bachs Tabelle ist (Stufe und Terz, je nach
#                     Lesart, Sopranstufe am Zeilenende, Stelle im Choral und
#                     Schritt der Melodie), in Nats
#   zeilenschluss_weg: wie unwahrscheinlich der Weg in diesen Klang ist (der
#                     Schritt des Grundtons vom Schlagklang davor und dessen
#                     Terz), in Nats
#   zeilenschluss_III_dur, zeilenschluss_III_moll: die Zeile endet auf der
#                     III. Stufe (Dur: Mediante, Moll: Durparallele)
#   zeilenschluss_III_wiederholt: die zweite und jede weitere Zeile desselben
#                     Satzes, die auf der III. Stufe endet
#   zeilenschluss_weg_selten: eine Zeile im Inneren des Chorals schließt über
#                     einen Weg, den Bach in weniger als 2 % der Schlüsse dieser
#                     Art auf diesen Klang geht (RARE_ROUTE). Anders als die
#                     Nats zählt das nur das Ende der Verteilung: Im Mittel
#                     gehen die Sätze der Suche gewöhnlichere Wege als Bach, die
#                     fast nie begangenen aber öfter als er.
#   teilschluss_weg_selten: dasselbe für die Zeilen, die einen Teil des Chorals
#                     beschließen, die letzte und die vor einem
#                     Wiederholungszeichen (CLOSING_PLACES). Ein eigenes
#                     Merkmal, weil Bach dort anders verfährt: In den 314
#                     Trainingschorälen geht er im Inneren in 123 von
#                     1467 Zeilenschlüssen einen seltenen Weg, am Schluss des
#                     Chorals in 10 von 313 und vor dem Wiederholungszeichen in
#                     keinem von 152 (phrase_endings.rare_route_factor). Ein
#                     gemeinsames Ziel wäre an diesen Stellen zu nachsichtig
#                     und im Inneren zu streng.
#   zeilenschluss_septakkord: eine Zeile vor der letzten endet auf
#                     einem Septakkord, auch einem unvollständigen. Die anderen
#                     Merkmale kennen einen Klang nur als Stufe und Terz und
#                     halten V7 für V. Den Schlussklang des Chorals prüft
#                     schluss_unvollstaendig.
# Ein Modell, das sie nicht kalibriert hat, trägt sie mit Gewicht 0: Die
# Suche kennt die Zeilenschlüsse dann nicht.
# Keines dieser Gewichte wird negativ (measure_rule_weights.NEVER_REWARDED).
# Auf beiden Messsätzen bleiben deshalb zeilenschluss_stufe,
# zeilenschluss_weg und zeilenschluss_III_dur bei 0: Im Mittel schließen die
# Sätze der Suche schon auf gewöhnlicheren Klängen und über gewöhnlichere
# Wege als Bach, und in Dur seltener auf der III. Stufe, als seine Tabelle
# erwarten lässt. Was die Tabelle bremst, sind die Enden der Verteilung: die
# seltenen Wege.
TEXTURE_WEIGHTS = {
    'einsatz_schlag':         -0.42,  # Bach 66.13 / roh 63.71 / Suche 65.17
    'einsatz_achtel':         -0.24,  # Bach 18.63 / roh 16.74 / Suche 18.91
    'einsatz_sechzehntel':     0.01,  # Bach 1.20 / roh 1.13 / Suche 1.19
    'klang_dissonant_schlag': -0.25,  # Bach 2.21 / roh 2.29 / Suche 2.25
    'klang_dissonant_achtel':  0.30,  # Bach 3.15 / roh 3.60 / Suche 3.06
    'kadenz_quintfall':       -0.01,  # Bach 1.87 / roh 1.78 / Suche 1.94
    'bass_schritt':            0.18,  # Bach 17.87 / roh 17.25 / Suche 17.99
    'bass_sprung':             0.18,  # Bach 9.33 / roh 8.82 / Suche 9.63
    'klang_tonika':            0.31,  # Bach 5.73 / roh 6.22 / Suche 5.75
    'klang_dominante':         0.07,  # Bach 4.02 / roh 4.07 / Suche 4.09
    'einsatz_achtel_zeile1':   0.00,  # für dieses Modell nicht kalibriert
    'zeilenschluss_stufe':     0.00,
    'zeilenschluss_weg':       0.00,
    'zeilenschluss_III_dur':   0.00,
    'zeilenschluss_III_moll':  0.00,
    'zeilenschluss_III_wiederholt': 0.00,
    'zeilenschluss_weg_selten': 0.00,
    'teilschluss_weg_selten':  0.00,
    'zeilenschluss_septakkord': 0.00,
}
TEXTURE_NAMES = tuple(TEXTURE_WEIGHTS)
# Merkmale der Zeilenschlüsse: Sie zählen den Klang, mit dem die Zeile am Ende schließt.
# Solange der Fermatenton liegt, kann ein neuer Klang den vorigen ablösen; RuleState
# meldet sie deshalb als Beträge mit Vorzeichen (RuleState.amounts), nicht als Ereignisse.
# Die ersten beiden summieren Nats, die übrigen zählen Zeilenschlüsse.
ENDING_FEATURES = ('zeilenschluss_stufe', 'zeilenschluss_weg', 'zeilenschluss_III_dur',
                   'zeilenschluss_III_moll', 'zeilenschluss_III_wiederholt', 'zeilenschluss_weg_selten',
                   'teilschluss_weg_selten', 'zeilenschluss_septakkord')
# Stellen, an denen ein Teil des Chorals schließt (die Stelle im Kontext eines Zeilenschlusses,
# phrase_endings.PLACES): Ein seltener Weg zählt dort als teilschluss_weg_selten.
CLOSING_PLACES = ('letzte', 'wiederholung')
# die Merkmale eines Zeilenschlusses in der Reihenfolge, in der RuleState ihre Werte führt, je nach
# (Lesart in Moll, die Zeile beschließt einen Teil)
_ENDING_NAMES = {(minor, closing): ('zeilenschluss_stufe', 'zeilenschluss_weg',
                                    'zeilenschluss_III_moll' if minor else 'zeilenschluss_III_dur',
                                    'zeilenschluss_III_wiederholt',
                                    'teilschluss_weg_selten' if closing else 'zeilenschluss_weg_selten',
                                    'zeilenschluss_septakkord')
                 for minor in (False, True) for closing in (False, True)}
# Ist der Schlussklang einer Zeile vorgegeben (Ending.wish), zählt statt der Nats seiner Stufe dieses Merkmal: nichts für
# den gewählten Klang, MISSED_WISH für jeden anderen. Das ist eine Vorgabe und keine Gewohnheit Bachs, deshalb steht es
# nicht unter den kalibrierten Merkmalen und wiegt immer 1.
WISHED = 'zeilenschluss_gewaehlt'
MISSED_WISH = 40.0
WISHED_ROUTE = 1.0          # so viel wiegt dort der Weg in den Klang, wenn die Suche den Schlag davor vorschlägt
# Ein Weg in den Schlussklang heißt selten, wenn Bachs Tabelle ihm unter den Schlüssen dieser Art
# auf diesen Klang weniger als diesen Anteil gibt (zeilenschluss_weg_selten, teilschluss_weg_selten).
RARE_ROUTE = 0.02
_RARE_ROUTE_NATS = -math.log(RARE_ROUTE)
_DEFAULT_WEIGHTS = (dict(RULE_WEIGHTS), dict(TEXTURE_WEIGHTS))
SEARCH_WEIGHTS_FILE = 'search_weights.json'
# Schalter der Suche, mit denen die Gewichte kalibriert sind (config.ENDING_LOOKAHEAD, ENDING_PROPOSAL).
# Sie stehen bei den Gewichten, weil ein Gewicht nur mit der Suche stimmt, mit der es eingestellt wurde.
SEARCH_OPTIONS = {'ENDING_LOOKAHEAD': False, 'ENDING_PROPOSAL': False}
# Die Schalter, mit denen measure_rule_weights.py ein Modell ohne gespeicherte Gewichte kalibriert: der
# Stand, der sich in der Messung gehalten hat. Ohne Gewichtsdatei setzt die Suche selbst weiter ohne sie,
# damit ältere Modelle unverändert bleiben.
CALIBRATION_OPTIONS = ('ENDING_LOOKAHEAD', 'ENDING_PROPOSAL')


def load_search_weights(model_dir=None):
    """Setzt Regel- und Textur-Gewichte auf die eingebauten Werte und
    überschreibt sie mit <model_dir>/search_weights.json, falls vorhanden
    (geschrieben von measure_rule_weights.py). Die Gewichte gehören zum
    Modell: Sie gleichen aus, was dieses Modell mit diesem Sampling anders
    macht als Bach. Mit ihnen kommen die Schalter der Suche, mit denen sie
    kalibriert sind (SEARCH_OPTIONS; eine Datei ohne den Abschnitt 'search'
    stammt aus der Zeit davor: alle aus). Returns: Pfad der geladenen Datei
    oder None."""
    RULE_WEIGHTS.clear()
    RULE_WEIGHTS.update(_DEFAULT_WEIGHTS[0])
    TEXTURE_WEIGHTS.clear()
    TEXTURE_WEIGHTS.update(_DEFAULT_WEIGHTS[1])
    SEARCH_OPTIONS.update(dict.fromkeys(SEARCH_OPTIONS, False))
    path = C.SEARCH_WEIGHTS_FILE or os.path.join(model_dir or C.MODEL_DIR, SEARCH_WEIGHTS_FILE)
    if not os.path.exists(path):
        return None
    with open(path, encoding='utf-8') as f:
        stored = json.load(f)
    RULE_WEIGHTS.update({k: v for k, v in stored.get('rules', {}).items() if k in RULE_WEIGHTS})
    TEXTURE_WEIGHTS.update({k: v for k, v in stored.get('texture', {}).items() if k in TEXTURE_WEIGHTS})
    SEARCH_OPTIONS.update({k: bool(v) for k, v in stored.get('search', {}).items() if k in SEARCH_OPTIONS})
    return path


def calibration_switches(path):
    """Stellt die Schalter der Suche für eine Kalibrierung ein. path: die
    Datei der Startgewichte oder None. Mit einer Datei gelten ihre Schalter;
    eine Datei ohne den Abschnitt 'search' ist ohne sie kalibriert und bleibt
    es, damit --only an einem solchen Modell nicht nebenbei die Suche
    wechselt. Ohne Datei beginnt die Kalibrierung mit CALIBRATION_OPTIONS. Ein Wert in config geht in beiden Fällen vor
    (search_option)."""
    if path is None:
        SEARCH_OPTIONS.update({name: name in CALIBRATION_OPTIONS for name in SEARCH_OPTIONS})


def search_option(name):
    """Ein Schalter der Suche (SEARCH_OPTIONS): der Wert aus config, wenn dort
    einer erzwungen ist, sonst der, mit dem die geladenen Gewichte kalibriert
    sind."""
    forced = getattr(C, name)
    return SEARCH_OPTIONS[name] if forced is None else bool(forced)


# Bach-Idiome aus Regel-Kombinationen: Paare, die in Bachs Sätzen in derselben
# 16tel-Gruppe ÜBERZUFÄLLIG oft gemeinsam auftreten (Lift = beobachtet /
# unabhängig-erwartet, gemessen über alle 343 Choräle; aufgenommen ab
# Lift >= 5 und n >= 20). Interpretation: die zweite "Verletzung" ist Teil
# DESSELBEN Vorfalls (verdeckte Quinte setzt Gleichbewegung voraus, der leere
# Klang entsteht durch das Unisono, ...) — sie bekommt im Score keinen
# eigenen Malus (statt der generischen 0.5-Dämpfung). Zahl = gemessener Lift.
PAIR_IDIOMS = {
    frozenset(p) for p, _lift in [
        (('kreuzung', 'ueberschneidung_gross'), 75.6),
        (('alle_gleiche_richtung', 'verdeckte'), 39.7),
        (('kreuzung', 'ueberschneidung_klein'), 31.3),
        (('alle_gleiche_richtung', 'septsprung'), 28.5),
        (('septsprung', 'ueberschneidung_klein'), 26.0),
        (('abstand', 'kreuzung'), 17.2),
        (('ueberschneidung_gross', 'verdeckte'), 17.2),
        (('abstand', 'ueberschneidung_gross'), 15.3),
        (('leerer_klang', 'unisono_hoch'), 14.3),
        (('ueberschneidung_klein', 'unisono_tb'), 13.3),
        (('leerer_klang', 'unisono_tb'), 10.3),
        (('alle_gleiche_richtung', 'ueberschneidung_gross'), 9.3),
        (('terzverdopplung_dur', 'unisono_hoch'), 7.7),
        (('akzent_parallelen', 'alle_gleiche_richtung'), 7.4),
        (('abstand', 'ueberschneidung_klein'), 6.6),
        (('ueberschneidung_klein', 'unisono_hoch'), 6.6),
        (('ton_wiederholung', 'unisono_tb'), 5.9),
        (('akzent_parallelen', 'unisono_tb'), 5.3),
        (('sprung_ohne_ausgleich', 'ton_wiederholung'), 5.3),
        (('ueberschneidung_gross', 'unisono_tb'), 5.2),
    ]
}


# Alle geprüften Regeln (Beschreibung siehe rule_violation_events)
RULE_NAMES = (
    # Onset-zu-Onset
    'parallelen',             # Quint-/Oktavparallelen (inkl. Antiparallelen)
    'parallelen_aussenstimmen',  # davon die zwischen Sopran und Bass innerhalb
                              # einer Zeile, noch einmal für sich
                              # (LINE_PARALLELS)
    'parallelen_tenor_bass',  # dasselbe für Tenor und Bass
    'verdeckte',              # verdeckte Quinten/Oktaven der Außenstimmen
    'kreuzung',               # Stimmkreuzung bei Onset
    'ueberschneidung_klein',  # Overlap <= Ganzton über/unter dem Nachbarton
    'ueberschneidung_gross',  # Overlap > Ganzton
    'abstand',                # S-A bzw. A-T weiter als eine Oktave
    'unisono_tb',             # Tenor und Bass im Einklang (bei Bach üblich)
    'unisono_hoch',           # S-A oder A-T im Einklang
    'alle_gleiche_richtung',  # alle vier Stimmen gleichgerichtet
    'umfang',                 # eine Unterstimme setzt außerhalb von Bachs Umfang ein
                              # (VOICE_RANGES)
    # Melodik der Unterstimmen
    'uebermaessige_sekunde',  # z.B. F-G# in Moll
    'tritonus_aufgeloest',    # Tritonus-Sprung mit Schritt-Auflösung danach
    'tritonus_unaufgeloest',  # Tritonus-Sprung ohne Auflösung
    'septsprung',             # Sprung um eine Septime (10/11 HT)
    'sprung_ueber_oktave',    # Sprung > 12 HT
    'sprung_ohne_ausgleich',  # Sprung >= kl. Sexte ohne Schritt zurück
    # Mehrschrittig / mehrstimmig
    'akzent_parallelen',      # Quinten/Oktaven auf aufeinanderfolgenden
                              # Schlägen trotz Zwischenbewegung
    'leerer_klang',           # Schlag-Akkord mit nur 1-2 Tonklassen
                              # (Ausnahme: Fermate, Schlussakkord)
    'terzverdopplung_dur',    # verdoppelte Terz im vollständigen Durakkord
    'ton_wiederholung',       # >= 3 gleiche Onsets in Folge in Alt/Tenor
    'stagnation',             # A/T/B > 1 Takt ohne jeden Onset
                              # (Ausnahme: Fermate im Fenster)
    # Dissonanzbehandlung (alle vier Stimmen, paarweise)
    'dissonanz_angesprungen',         # Sprung (>= kl. Terz) in eine Dissonanz gegen eine
                                      # liegende Stimme, auf leichter Zeit
    'dissonanz_angesprungen_schlag',  # dasselbe auf dem Schlag (bei Bach oft: Bass springt
                                      # unter einen liegenden Vorhalt)
    'dissonanz_unaufgeloest',         # Dissonanz, die keine der beiden Stimmen schrittweise
                                      # verlässt; Dissonanz beginnt auf leichter Zeit
    'dissonanz_unaufgeloest_schlag',  # dasselbe, Dissonanz beginnt auf dem Schlag
    'vorhalt_unaufgeloest',           # Vorhalt (liegender Ton, gegen den auf dem Schlag eine
                                      # Dissonanz einsetzt) wird per Sprung oder aufwärts
                                      # verlassen, während sein Dissonanzpartner noch liegt
    # Häufung: Die Raten oben stimmen auch dann, wenn alle Dissonanzen an einer
    # Stelle stehen. Diese beiden Regeln messen, ob die Harmonie über mehr als
    # einen Schlag verschwimmt (Klang = alle vier Stimmen, Achtel-Raster).
    'dissonanz_kette',        # Schlag, zweite Achtel und nächster Schlag ohne Terzklang
    'kadenz_unklar',          # der Schlag vor einer Fermate und seine zweite Achtel ohne Terzklang
    # Schluss: der Klang, der am Ende wirklich liegt (auch wenn sich nach dem
    # letzten Sopranton noch eine Unterstimme bewegt)
    'schluss_mollterz',       # Schlussklang mit Mollterz (Bach schließt fast immer in Dur)
    'schluss_unvollstaendig', # Schlussklang ist kein vollständiger Dur- oder Molldreiklang
                              # (Zweiklang, leere Quinte, Septakkord, Dissonanz)
    'schluss_nicht_grundton', # Schlussklang steht nicht in Grundstellung auf dem Grundton, den das
                              # Tonart-Token nennt (in einer Kirchentonart: der Finalis): anderer
                              # Grundton oder ein anderer Ton im Bass
    # Bass
    'bass_wiederholung',      # der Bass schlägt denselben Ton noch einmal an
)


# Stimmpaare, deren Parallelen innerhalb einer Zeile noch einmal für sich zählen. Über alle Paare treffen die
# Sätze Bachs Rate, diese beiden setzen sie aber viel öfter parallel als er: Sopran und Bass in 15 % der Sätze des
# Modells der Voreinstellung gegen 1,6 % seiner Choräle, Tenor und Bass in 9 gegen 2,2 % (die übrigen vier Paare seltener
# oder so oft wie er). Der Schritt vom Fermatenton in die nächste Zeile zählt nicht: Dort stehen 25 von Bachs 43.
LINE_PARALLELS = {(0, 3): 'parallelen_aussenstimmen', (2, 3): 'parallelen_tenor_bass'}

# Umfang der Unterstimmen als MIDI-Töne: Alt f bis d'', Tenor c bis a', Bass C bis e'. So weit gehen sie in den 366
# Chorälen, und ebenso weit schon in den Trainingschorälen allein, auf beiden Messmengen (docs/results.md). Ein Modell
# lernt jeden Choral in zwölf Tonarten und kennt diese Grenzen deshalb nicht: Ohne Nachbessern geht in 6,5 und 8,1 % der
# Sätze eine Unterstimme darüber hinaus, meist Tenor oder Alt um einen Halb- oder Ganzton.
VOICE_RANGES = {1: (53, 74), 2: (48, 69), 3: (36, 64)}


class Ending:
    """Ein Zeilenschluss, wie die Melodie ihn vorgibt, und was Bachs Tabelle
    (phrase_endings.EndingTable) dazu sagt. RuleState bekommt ihn mit der
    Gruppe, in der der Sopran die Fermate trägt, und meldet, mit welchem
    Klang die Zeile schließt und was er kostet.

    context: (Modus des Tonart-Tokens, Tongeschlecht der Lesart, Sopranstufe
             in Halbtönen über der Tonika, Stelle im Choral, Schritt der
             Melodie in den Schlusston): phrase_endings.ending_steps
    tonic:   Tonklasse der Tonika der Lesart
    table:   None: Der Schluss kostet nichts und wird nur gemeldet (so zählt
             die Tabelle selbst Bachs Sätze).

    Ein Klang ist (Stufe in Halbtönen über der Tonika, Terz 'M' | 'm' | '-')
    oder None (unter dem Fermatenton stand kein Terzklang). Schlussklang der
    Zeile ist der letzte Schlagklang unter dem Fermatenton: Bach bewegt die
    Unterstimmen manchmal unter der Fermate weiter, am Schluss phrygischer
    Choräle oft (die Kadenz i-V folgt erst unter dem liegenden Schlusston).
    Schlagklang heißt wie in der harmonischen Analyse (notation.beat_harmony)
    der Terzklang auf dem Schlag, sonst der auf der zweiten Achtel; Durchgänge
    zwischen den Schlägen zählen nicht.

    Ein Weg ist (Schritt, Terz): der Schritt des Grundtons in den
    Schlussklang, in Halbtönen abwärts gezählt (7: Quintfall, 5: Quartfall),
    vom letzten anderen Schlagklang davor aus, und dessen Terz. (5, 'm') vor
    einer Durdominante ist i-V, (5, 'M') wäre I-V; (7, 'M') in eine Tonika
    ist die Dominante mit Leitton, (7, 'm') die ohne. None, wenn es keinen
    Klang davor gab. Anders heißt: anderer Grundton oder andere Terz. Der
    Schritt 0 ist deshalb der Wechsel des Tongeschlechts auf demselben
    Grundton (v-V: die Molldominante vor der Durdominante), den Bach am
    Zeilenschluss kaum setzt. Die Suche kennt die Schlagklänge eines
    Kandidaten als (Grundton, Terz) (RuleState.heard).

    Eine Stellung ist der Abstand des Basstons über dem Grundton in Halbtönen
    (0: Grundstellung, 3 oder 4: Sextakkord, 7: Quartsextakkord).

    wish: der Klang, auf dem die Zeile schließen soll, oder None. Dann gilt
    nicht mehr, wie oft Bach hier welchen Klang setzt: Der gewählte kostet
    nichts, jeder andere MISSED_WISH, auch derselbe mit einer Septime oder
    einem anderen Ton als dem Grundton im Bass (Bach schließt 98 % seiner
    Zeilen in Grundstellung), und das vom ersten Schlag unter der Fermate an."""

    __slots__ = ('context', 'tonic', 'table', 'chords', 'move', 'closing', 'inner', 'wish', '_routes', '_ahead')

    def __init__(self, context=None, tonic=None, table=None, wish=None):
        self.context = context
        self.closing = context is not None and context[3] in CLOSING_PLACES   # die Zeile beschließt einen Teil
        self.inner = context is not None and context[3] != 'letzte'           # es folgt noch eine
        self.tonic = tonic
        self.table = table
        self.wish = wish
        self.chords = table.chord_costs(context) if table is not None else None
        # Anteil der Zeilen dieser Art, in denen Bach den Klang unter dem Fermatenton noch wechselt
        self.move = table.move_share(context) if table is not None else 0.0
        if wish is not None:
            self.chords = {chord: 0.0 if chord == wish else MISSED_WISH for chord in self.chords}
            self.move = 0.0
        self._routes = {}
        self._ahead = {}

    def names(self, minor):
        """Unter welchen Merkmalen zählt, was dieser Schluss kostet, in der Folge von RuleState.ending_values."""
        names = _ENDING_NAMES[minor, self.closing]
        return names if self.wish is None else (WISHED, *names[1:])

    def final(self, usual):
        """Der Grundton, auf dem der Satz schließen soll, wenn das hier seine letzte Zeile ist: der des gewählten Klangs,
        sonst der übliche."""
        return usual if self.wish is None else (self.tonic + self.wish[0]) % 12

    def missed(self, chord, position, seventh):
        """Verfehlt ein Schlussklang in dieser Stellung den gewählten?"""
        return self.wish is not None and (chord != self.wish or bool(position) or bool(seventh))

    def route_costs(self, chord):
        """Kosten jedes Wegs in diesen Schlussklang: dict Weg -> Nats."""
        costs = self._routes.get(chord)
        if costs is None:
            costs = self._routes[chord] = self.table.route_costs(self.context, chord)
        return costs

    def costs(self, chord, route):
        """(Nats des Schlussklangs, Nats des Wegs) nach der Tabelle; ohne Tabelle (0, 0)."""
        if self.chords is None:
            return 0.0, 0.0
        return self.chords[chord], (self.route_costs(chord)[route] if chord is not None else 0.0)

    def cost(self, chord, origin, before, weights, position=0):
        """Gewichtete Kosten eines Schlussklangs in dieser Stellung für einen
        Kandidaten, dessen letzter Schlagklang origin ist und der davor before
        (je (Grundton, Terz) oder None). weights: (Gewicht der Stufe, Gewicht
        des Wegs, Grundton, auf dem der Satz schließen soll, oder None,
        Gewicht dieser Schlussregel, Gewicht eines seltenen Wegs an einer
        Stelle wie dieser). Die Schlussregel verlangt den Klang auf dem
        Grundton in Grundstellung."""
        w_chord, w_route, home, w_home, w_rare = weights
        root = (self.tonic + chord[0]) % 12
        source = origin if origin != (root, chord[1]) else before
        route = None if source is None else ((source[0] - root) % 12, source[1])
        way = self.route_costs(chord)[route]
        total = w_chord * self.chords[chord] + w_route * way + (w_rare if way > _RARE_ROUTE_NATS else 0.0)
        return total + w_home if home is not None and (root != home or position) else total

    def ahead(self, origin, before, weights):
        """Was der Schluss voraussichtlich kostet, wenn der Schlagklang vor
        der Fermate origin ist (und der davor before). Die Suche rechnet es
        einem Kandidaten schon vor der Fermate an und ersetzt es durch die
        Kosten des Klangs, den er dann setzt.

        Der Schlussklang steht da noch aus. Gerechnet wird, als zöge ihn Bachs
        Tabelle: -log des Erwartungswerts von exp(-Kosten) über ihre
        Schlussklänge. Mit Gewicht 1 für den Weg ist das, wie unwahrscheinlich
        dieser Klang vor einem Zeilenschluss dieser Art bei Bach ist."""
        key = (None, origin, before, weights)
        value = self._ahead.get(key)
        if value is None:
            total = sum(math.exp(-self.chords[chord] - self.cost(chord, origin, before, weights))
                        for chord in self.chords if chord is not None)
            value = self._ahead[key] = -math.log(max(total, 1e-300))
        return value

    def under(self, stay, sound, before, weights):
        """Was der Schluss voraussichtlich kostet, solange unter dem
        Fermatenton noch ein Schlag beginnt. Bleibt der Klang, der gerade
        liegt (sound = (Grundton, Terz)), kostet der Schluss stay. In manchen
        Zeilen wechselt Bach den Klang unter der Fermate noch (Anteil
        self.move; am Schluss phrygischer Choräle folgt die Kadenz i-V oft
        erst dort); dann zählt, was von diesem Klang aus zu erwarten ist
        (ahead; before: der Schlagklang davor). Ohne das träfe den Kandidaten
        schon für den Zwischenklang die volle Strafe, und die Suche siebte
        ihn aus, bevor er weitergehen kann."""
        if self.move <= 0.0:
            return stay
        return -math.log(max((1.0 - self.move) * math.exp(-stay)
                             + self.move * math.exp(-self.ahead(sound, before, weights)), 1e-300))

    def tone_price(self, pc, others, left, bass=False):
        """Was eine Tonklasse einer Stimme unter der Fermate kostet, wenn der
        Klang dort gewählt ist: nichts in einem Satz, der aus Tönen des
        Dreiklangs besteht, Grundton und Terz enthält und den Grundton im Bass
        hat; sonst MISSED_WISH, auch für eine zweite Terz im Durklang (Bach
        hat sie dort in 27 von 1.570 Schlüssen). others: die Tonklassen der
        Stimmen, die schon stehen, left: so viele kommen noch."""
        tones = root, third, _ = triad(self.tonic + self.wish[0], self.wish[1])
        fits = (pc in tones and len({root, third} - {pc, *others}) <= left and (pc == root or not bass)
                and not (self.wish[1] == 'M' and pc == third and third in others))
        return 0.0 if fits else MISSED_WISH

    # Der Bass wird vor Alt und Tenor gezogen. Was ein Basston am Zeilenschluss kostet, schätzen
    # die folgenden drei über die Stellungen, in denen Bach solche Klänge setzt (-log des
    # Erwartungswerts von exp(-Kosten)); mit einer Terz im Bass steht das Tongeschlecht fest.

    def bass_final(self, pc, origin, before, weights):
        """Was der Schluss kostet, wenn der Bass des Schlussklangs diese
        Tonklasse hat."""
        key = ('schluss', pc, origin, before, weights)
        value = self._ahead.get(key)
        if value is None:
            total = 0.0
            for position, share in self.table.position_shares(True):
                degree = (pc - position - self.tonic) % 12
                total += share * math.exp(-min(self.cost((degree, third), origin, before, weights, position)
                                               for third in _THIRDS.get(position, 'Mm-')))
            value = self._ahead[key] = -math.log(max(total, 1e-300))
        return value

    def bass_ahead(self, pc, origin, before, weights):
        """Was der Schluss voraussichtlich kostet, wenn der Bass des Klangs
        vor dem Schlussklang diese Tonklasse hat (origin, before: die beiden
        Schlagklänge davor)."""
        key = ('davor', pc, origin, before, weights)
        value = self._ahead.get(key)
        if value is None:
            total = 0.0
            for position, share in self.table.position_shares(False):
                root = (pc - position) % 12
                total += share * math.exp(-min(
                    self.ahead((root, third), origin if origin != (root, third) else before, weights)
                    for third in _THIRDS.get(position, 'Mm')))
            value = self._ahead[key] = -math.log(max(total, 1e-300))
        return value

    def bass_under(self, pc, origin, before, weights):
        """Dasselbe für einen Basston unter dem Fermatenton, solange dort
        noch ein Schlag folgt: Der Klang ist der Schlussklang oder, mit dem
        Anteil self.move, der Klang davor."""
        if self.move <= 0.0:
            return self.bass_final(pc, origin, before, weights)
        return -math.log(max((1.0 - self.move) * math.exp(-self.bass_final(pc, origin, before, weights))
                             + self.move * math.exp(-self.bass_ahead(pc, origin, before, weights)), 1e-300))


def ending_weight(name, weights=TEXTURE_WEIGHTS):
    """Das Gewicht eines Merkmals der Zeilenschlüsse."""
    return 1.0 if name == WISHED else weights[name]


def ending_cost(amounts, weights=TEXTURE_WEIGHTS):
    """Beträge an den Merkmalen der Zeilenschlüsse ((Merkmal, Betrag), ...), gewichtet."""
    return sum(ending_weight(name, weights) * amount for name, amount in amounts)


# Terz eines Klangs, wenn der Bass eine kleine oder große Terz über dem Grundton liegt
_THIRDS = {3: 'm', 4: 'M'}

_ROOTS = {}


def beat_sound(mask, bass):
    """Der Klang zu einer Menge von Tonklassen (Bitmaske: Bit k für die
    Tonklasse k) über diesem Basston, wie die Zeilenschlüsse ihn lesen:
    ((Grundton, Terz 'M' | 'm' | '-'), Stellung); None ohne Terzklang."""
    root = _ROOTS.get(mask, False)
    if root is False:
        root = _ROOTS[mask] = classify_pcs({pc for pc in range(12) if mask >> pc & 1})[1]
    if root is None:
        return None
    third = 'M' if mask >> (root + 4) % 12 & 1 else 'm' if mask >> (root + 3) % 12 & 1 else '-'
    return (root, third), (bass - root) % 12


# Zeilenschluss ohne Angaben zur Melodie: für Aufrufer, die nur zählen wollen, wo eine Zeile schließt
_BARE_ENDING = Ending()


class RuleState:
    """Satzregeln inkrementell prüfen: eine Sechzehntel-Gruppe nach der anderen.

    advance() nimmt die nächste Gruppe (S, A, T, B) und liefert die Namen der
    Regeln, die an dieser Stelle verletzt werden. Der Zustand lässt sich
    kopieren, damit die Partikel-Suche Kandidaten vervielfältigen kann, ohne
    die Vergangenheit neu zu prüfen.

    Neben Onset-zu-Onset-Regeln werden mehrschrittige Regeln geprüft
    (Akzentparallelen zwischen aufeinanderfolgenden Schlägen, Sprung- und
    Tritonus-Auflösung, Tonwiederholungsketten, harmonische Stagnation,
    Dissonanzbehandlung) und Akkordregeln (leerer Klang, Terzverdopplung im
    Durakkord, Schlussklang). Einige Regeln sind in Varianten aufgespalten,
    weil Bach die eine Ausprägung meidet und die andere zulässt (aufgelöster
    vs. unaufgelöster Tritonus-Sprung, Dissonanz auf schwerer vs. leichter
    Zeit) — die Gewichte dazu stehen in RULE_WEIGHTS.

    Ereignisse, die von der Fortsetzung abhängen, werden gemeldet, sobald
    sie feststehen (der unaufgelöste Tritonus beim nächsten Ton der Stimme,
    die unaufgelöste Dissonanz, wenn beide Töne verlassen sind).

    Haltungen ('_') lösen keine Prüfung aus; Pausen unterbrechen die
    Verfolgung. Der Sopran ist vorgegeben und wird melodisch nicht geprüft.

    key: (Tonika-Tonklasse, 'major'|'minor') — bestimmt, welche Schritte von
    drei Halbtönen übermäßige Sekunden sind. Ohne Tonart entscheiden die
    Notennamen (nur für Daten ohne Tonart-Token; im Datensatz stehen nur
    zwölf feste Namen, das ist dort unzuverlässig).
    final: Tonklasse des Grundtons, den das Tonart-Token nennt
    (harmony.parse_mode); auf ihm soll der Satz schließen. In Dur und Moll ist
    das die Tonika, in einer Kirchentonart die Finalis und nicht die Tonika
    der tonalen Lesart. None: Der Schluss wird daran nicht gemessen."""

    __slots__ = ('signature', 'cur', 'cur_letter', 'pending_leap', 'pending_tritone',
                 'prev_beat_chord', 'intermediate_onset', 'repeat_pitch', 'repeat_run',
                 'static_run', 'fermata_in_static', 'open_pairs', 'tex',
                 'last_root', 'cadence_open', 'cadence_from', 'tonic', 'final', 'suspended',
                 'sound_dissonant', 'diss_run', 'minor', 'heard', 'heard_before', 'heard_position',
                 'heard_before_position', 'beat_open', 'ending', 'ending_values', 'closed', 'amounts',
                 'third_endings', 'line_over', 'first_line')

    def __init__(self, key=None, final=None):
        tonic, mode = key if key else (None, None)
        self.tonic = tonic                          # Tonklasse der Tonika (None: Tonart unbekannt)
        self.minor = mode == 'minor'                # die Lesart ist eine Molltonart
        self.final = final                          # Tonklasse des Grundtons, auf dem der Satz schließen soll
        self.signature = key_signature(tonic, mode) if tonic is not None else None
        self.cur = [None, None, None, None]         # aktuell klingende MIDI-Tonhöhe je Stimme
        self.cur_letter = [None, None, None, None]  # Stammton (0..6), nur ohne Tonart gebraucht
        self.pending_leap = [0, 0, 0, 0]            # Richtung eines auszugleichenden Sprungs
        self.pending_tritone = [0, 0, 0, 0]         # Richtung eines aufzulösenden Tritonus
        self.prev_beat_chord = None                 # klingender Akkord am vorigen Schlag
        self.intermediate_onset = [False] * 4       # Onset seit dem letzten Schlag?
        self.repeat_pitch = [None, None, None, None]  # Tonwiederholungs-Ketten (Alt/Tenor)
        self.repeat_run = [0, 0, 0, 0]
        self.static_run = 0                         # 16tel ohne Onset in A/T/B
        self.fermata_in_static = False
        # Dissonante Stimmpaare, deren Auflösung noch aussteht:
        # [obere Stimme, untere Stimme, auf dem Schlag begonnen,
        #  oberer Ton ohne Schritt verlassen, unterer Ton ohne Schritt verlassen]
        self.open_pairs = []
        # Vorhalte: je Stimme die Bitmaske der Stimmen, die auf dem Schlag eine
        # Dissonanz gegen ihren liegenden Ton angeschlagen haben und noch liegen
        self.suspended = [0, 0, 0, 0]
        self.tex = ()                               # Textur-Merkmale der letzten Gruppe (TEXTURE_NAMES)
        self.last_root = None                       # Grundton des letzten terzgeschichteten Klangs
        self.heard = None                           # der letzte Schlagklang: (Grundton, Terz) wie in Ending
        self.heard_before = None                    # der Schlagklang davor (ein anderer)
        self.heard_position = None                  # Stellung, in der der letzte Schlagklang zuletzt stand
        self.heard_before_position = None           # und die des Schlagklangs davor
        self.beat_open = False                      # der laufende Schlag hat noch keinen Terzklang
        self.cadence_open = False                   # Fermate erreicht, ihr Klang steht noch aus
        self.cadence_from = None                    # Grundton vor der Fermate
        self.ending = None                          # Zeilenschluss, dessen Fermatenton noch liegt (Ending)
        self.ending_values = None                   # was für ihn gerade gezählt ist: (Nats des Klangs, Nats
                                                    # des Wegs, auf III?, weiterer Schluss auf III?, über
                                                    # einen seltenen Weg?, Septakkord vor der letzten
                                                    # Zeile?) oder None
        self.closed = ()                            # Zeilenschlüsse, deren Schlussklang die letzte Gruppe
                                                    # gesetzt oder abgelöst hat: ((Ending, Klang, Weg,
                                                    # Stellung, Stellung des Klangs davor, Septakkord?), ...)
        self.amounts = ()                           # was die letzte Gruppe an den Merkmalen der
                                                    # Zeilenschlüsse ändert: ((Merkmal, Betrag), ...)
        self.third_endings = 0                      # abgeschlossene Zeilen, die auf der III. Stufe enden
        self.line_over = False                      # der letzte Sopranton trägt eine Fermate: Der nächste
                                                    # beginnt eine neue Zeile
        self.first_line = True                      # noch in der ersten Zeile des Chorals
        self.sound_dissonant = False                # der gerade liegende Klang ist nicht terzgeschichtet
        self.diss_run = 0                           # so viele Achtel-Positionen in Folge ohne Terzklang

    def copy(self):
        new = RuleState.__new__(RuleState)
        new.tonic = self.tonic
        new.final = self.final
        new.signature = self.signature
        new.cur = self.cur[:]
        new.cur_letter = self.cur_letter[:]
        new.pending_leap = self.pending_leap[:]
        new.pending_tritone = self.pending_tritone[:]
        new.prev_beat_chord = None if self.prev_beat_chord is None else self.prev_beat_chord[:]
        new.intermediate_onset = self.intermediate_onset[:]
        new.repeat_pitch = self.repeat_pitch[:]
        new.repeat_run = self.repeat_run[:]
        new.static_run = self.static_run
        new.fermata_in_static = self.fermata_in_static
        new.open_pairs = [pair[:] for pair in self.open_pairs]
        new.suspended = self.suspended[:]
        new.tex = self.tex
        new.minor = self.minor
        new.last_root = self.last_root
        new.heard = self.heard
        new.heard_before = self.heard_before
        new.heard_position = self.heard_position
        new.heard_before_position = self.heard_before_position
        new.beat_open = self.beat_open
        new.cadence_open = self.cadence_open
        new.cadence_from = self.cadence_from
        new.ending = self.ending
        new.ending_values = self.ending_values
        new.closed = self.closed
        new.amounts = self.amounts
        new.third_endings = self.third_endings
        new.line_over = self.line_over
        new.first_line = self.first_line
        new.sound_dissonant = self.sound_dissonant
        new.diss_run = self.diss_run
        return new

    def advance(self, g, is_beat, has_fermata, is_last_onset=False, eighth=False, ending=None):
        """Nächste Gruppe g = (S, A, T, B)-Tokens. is_beat: Gruppe steht auf
        einem Schlag; eighth: auf der zweiten Achtel eines Schlags;
        has_fermata: der Sopran trägt hier eine Fermate; is_last_onset:
        letzter Einsatz des Stücks (dort gilt 'leerer_klang' nicht; den
        Schlussklang selbst prüft closing_events); ending: der Zeilenschluss
        dieser Fermate (Ending) oder None.
        Returns: Liste der verletzten Regeln (leer, wenn nichts auffällt).
        Die Textur-Merkmale der Gruppe stehen danach in self.tex; was sie an
        den Merkmalen der Zeilenschlüsse ändert, in self.amounts und
        self.closed."""
        cur = self.cur
        if g[0] == '_' and g[1] == '_' and g[2] == '_' and g[3] == '_' and not is_beat:
            self.static_run += 1  # nichts setzt ein: keine Regel kann greifen
            self.tex = ()
            self.closed = self.amounts = ()
            if eighth:            # der liegende Klang zählt für die Kette weiter
                self.diss_run = self.diss_run + 1 if self.sound_dissonant else 0
            return []

        events = []
        cur_letter = self.cur_letter
        pending_leap = self.pending_leap
        pending_tritone = self.pending_tritone
        new = cur[:]
        new_letter = cur_letter[:]
        moved = [False] * 4
        onset = [False] * 4
        for v in range(4):
            tok = g[v]
            if tok == '_':
                continue
            m = token_to_midi(tok)
            if m is None or m == '_':
                continue
            onset[v] = True
            if m == 'R':
                new[v] = None
                new_letter[v] = None
                pending_leap[v] = 0
                pending_tritone[v] = 0
                self.repeat_run[v] = 0
                self.repeat_pitch[v] = None
                continue
            moved[v] = (cur[v] != m)
            new[v] = m
            new_letter[v] = LETTER_ORDER.index(tok[0])
        any_onset = onset[0] or onset[1] or onset[2] or onset[3]

        # Textur-Merkmale: Einsätze der Unterstimmen, dissonante Klänge
        tex = []
        if onset[0] and self.line_over:
            self.first_line = False
        notes = sum(1 for v in (1, 2, 3) if onset[v] and new[v] is not None)
        if notes:
            tex += ['einsatz_schlag' if is_beat else 'einsatz_achtel' if eighth
                    else 'einsatz_sechzehntel'] * notes
            if eighth and self.first_line:
                tex += ['einsatz_achtel_zeile1'] * notes
        sound = classify_pcs({p % 12 for p in new}) if None not in new else (None, None)
        if (is_beat or (eighth and any_onset)) and sound[0] == DISSONANT:
            tex.append('klang_dissonant_schlag' if is_beat else 'klang_dissonant_achtel')
        if onset[3] and new[3] is not None and cur[3] is not None and new[3] != cur[3]:
            tex.append('bass_schritt' if abs(new[3] - cur[3]) <= 2 else 'bass_sprung')
        if is_beat and any_onset and sound[1] is not None and self.tonic is not None:
            degree = (sound[1] - self.tonic) % 12
            if degree == 0:
                tex.append('klang_tonika')
            elif degree == 7:
                tex.append('klang_dominante')
        # Kadenz: Verglichen wird der Fermatenklang mit dem letzten
        # terzgeschichteten Klang davor. Steht auf der Fermate zunächst ein
        # Vorhalt, zählt seine Auflösung (solange der Sopran liegt).
        self.closed = self.amounts = ()
        if any_onset:
            if onset[0]:
                if self.ending is not None:     # der Fermatenton ist vorbei: Die Zeile ist geschlossen
                    self._finish_ending()
                self.cadence_open = has_fermata
                if has_fermata:
                    self.cadence_from = self.last_root
                    if self.tonic is not None:
                        self.ending = ending if ending is not None else _BARE_ENDING
            root = sound[1]
            if root is not None:
                if self.cadence_open:
                    if self.cadence_from is not None and (self.cadence_from - root) % 12 == 7:
                        tex.append('kadenz_quintfall')
                    self.cadence_open = False
                self.last_root = root
        # Schlagklang: der Terzklang auf dem Schlag, sonst der auf der zweiten Achtel. Ein
        # Fermatenton abseits des Schlags beginnt wie ein Schlag. Unter einem Fermatenton ist
        # der Schlagklang der (vorläufige) Schlussklang der Zeile.
        start = is_beat or (has_fermata and onset[0])
        if start:
            self.beat_open = sound[1] is None
        if sound[1] is not None and (start or (eighth and self.beat_open)):
            self.beat_open = False
            mask = 0
            for p in new:
                mask |= 1 << p % 12
            chord, position = beat_sound(mask, min(new))
            if self.ending is not None:
                # vor dem Eintragen: heard ist noch der Klang davor
                self._set_ending(chord, position, sound[0] in SEVENTH_CHORDS)
            if chord != self.heard:
                self.heard_before, self.heard_before_position = self.heard, self.heard_position
                self.heard = chord
            self.heard_position = position
        self.tex = tex

        # Ketten nicht terzgeschichteter Klänge im Achtel-Raster. Einzelne
        # dissonante Schlagklänge (Vorhalte, Durchgänge) sind bei Bach häufig;
        # dass Schlag, zweite Achtel und nächster Schlag alle ohne Terzklang
        # sind, kommt bei ihm kaum vor.
        dissonant = sound[0] == DISSONANT
        if is_beat or eighth:
            before_run = self.diss_run
            self.diss_run = before_run + 1 if dissonant else 0
            if is_beat:
                if self.diss_run >= 3:
                    events.append('dissonanz_kette')
                if has_fermata and onset[0] and before_run >= 2:
                    events.append('kadenz_unklar')
        self.sound_dissonant = dissonant

        if onset[3] and new[3] is not None and new[3] == cur[3]:
            events.append('bass_wiederholung')

        if any_onset:
            # Quint-/Oktavparallelen (inkl. Antiparallelen)
            for i in range(4):
                for j in range(i + 1, 4):
                    if not (moved[i] and moved[j]):
                        continue
                    if None in (cur[i], cur[j], new[i], new[j]):
                        continue
                    if ((cur[i] - cur[j]) % 12 == (new[i] - new[j]) % 12
                            and (new[i] - new[j]) % 12 in (0, 7)):
                        events.append('parallelen')
                        if (i, j) in LINE_PARALLELS and not (self.line_over and onset[0]):
                            events.append(LINE_PARALLELS[i, j])

            # Verdeckte Quinten/Oktaven in den Außenstimmen: gleiche Richtung in
            # eine reine Quinte/Oktave hinein, Sopran springt (>1 Ganzton).
            # Echte Parallelen (gleiche Intervallklasse vorher) zählt schon oben.
            if moved[0] and moved[3] and None not in (cur[0], cur[3], new[0], new[3]):
                ds, db = new[0] - cur[0], new[3] - cur[3]
                if ds * db > 0 and (new[0] - new[3]) % 12 in (0, 7) \
                        and (cur[0] - cur[3]) % 12 != (new[0] - new[3]) % 12 \
                        and abs(ds) > 2:
                    events.append('verdeckte')

            for v in range(3):
                # Stimmkreuzung bei Onset
                if new[v] is not None and new[v + 1] is not None \
                        and new[v] < new[v + 1] and (moved[v] or moved[v + 1]):
                    events.append('kreuzung')

                # Stimmüberschneidung (Overlap), nach Ausmaß getrennt:
                # kleine Überschneidungen (<= Ganzton) erlaubt sich Bach häufig
                over = 0
                if moved[v + 1] and cur[v] is not None and new[v + 1] is not None \
                        and new[v + 1] > cur[v]:
                    over = max(over, new[v + 1] - cur[v])
                if moved[v] and cur[v + 1] is not None and new[v] is not None \
                        and new[v] < cur[v + 1]:
                    over = max(over, cur[v + 1] - new[v])
                if over > 2:
                    events.append('ueberschneidung_gross')
                elif over > 0:
                    events.append('ueberschneidung_klein')

                # Benachbarte Stimmen im Einklang (T-B separat: bei Bach üblich)
                if new[v] is not None and new[v + 1] is not None \
                        and (moved[v] or moved[v + 1]) and new[v] == new[v + 1]:
                    events.append('unisono_tb' if v == 2 else 'unisono_hoch')

            # Stimmabstand: S–A und A–T höchstens eine Oktave
            for hi, lo in ((0, 1), (1, 2)):
                if new[hi] is not None and new[lo] is not None \
                        and (moved[hi] or moved[lo]) and new[hi] - new[lo] > 12:
                    events.append('abstand')

            # Umfang der Unterstimmen
            for v, (lowest, highest) in VOICE_RANGES.items():
                if onset[v] and new[v] is not None and not lowest <= new[v] <= highest:
                    events.append('umfang')

            # Alle vier Stimmen in derselben Richtung
            if all(moved) and None not in cur and None not in new:
                dirs = [new[v] - cur[v] for v in range(4)]
                if all(d > 0 for d in dirs) or all(d < 0 for d in dirs):
                    events.append('alle_gleiche_richtung')

            # Melodik der Unterstimmen (der Sopran ist vorgegeben)
            for v in (1, 2, 3):
                if moved[v] and cur[v] is not None and new[v] is not None:
                    diff = abs(new[v] - cur[v])
                    direction = 1 if new[v] > cur[v] else -1

                    if diff in (10, 11):
                        events.append('septsprung')
                    if diff > 12:
                        events.append('sprung_ueber_oktave')
                    if diff == 3:
                        if self.signature is not None:
                            if is_augmented_second(min(cur[v], new[v]) % 12, self.signature):
                                events.append('uebermaessige_sekunde')
                        elif cur_letter[v] is not None and new_letter[v] is not None \
                                and (new_letter[v] - cur_letter[v]) % 7 in (1, 6):
                            events.append('uebermaessige_sekunde')

                    # Tritonus-Sprung: Bewertung hängt von der Fortsetzung ab —
                    # Schritt in Gegenrichtung = aufgelöst (bei Bach akzeptiert)
                    if pending_tritone[v] != 0:
                        if direction * pending_tritone[v] < 0 and diff <= 2:
                            events.append('tritonus_aufgeloest')
                        else:
                            events.append('tritonus_unaufgeloest')
                        pending_tritone[v] = 0
                    if diff == 6:
                        pending_tritone[v] = direction

                    # Sprungausgleich: nach einem Sprung >= kleine Sexte soll die
                    # Stimme schrittweise (<= Ganzton) in Gegenrichtung weitergehen
                    if pending_leap[v] != 0:
                        if not (direction * pending_leap[v] < 0 and diff <= 2):
                            events.append('sprung_ohne_ausgleich')
                        pending_leap[v] = 0
                    if diff >= 8:
                        pending_leap[v] = direction

            # Tonwiederholungsketten in den Mittelstimmen (>= 3 gleiche Onsets)
            for v in (1, 2):
                if onset[v] and new[v] is not None:
                    if new[v] == self.repeat_pitch[v]:
                        self.repeat_run[v] += 1
                        if self.repeat_run[v] >= 3:
                            events.append('ton_wiederholung')
                    else:
                        self.repeat_pitch[v] = new[v]
                        self.repeat_run[v] = 1

            # ==== Dissonanzbehandlung ====
            # 0. Vorhalte: Der liegende Ton geht schrittweise abwärts weiter,
            # solange ein Dissonanzpartner noch liegt. Bewegt sich der Partner
            # zuerst, war dessen Ton der Durchgang, und die Stimme ist frei.
            suspended = self.suspended
            if suspended[1] or suspended[2] or suspended[3]:
                leaving = sum(1 << x for x in range(4) if onset[x])
                for v in (1, 2, 3):
                    if not suspended[v]:
                        continue
                    suspended[v] &= ~leaving
                    if onset[v]:
                        if suspended[v] and new[v] is not None and cur[v] is not None \
                                and new[v] != cur[v] and not -2 <= new[v] - cur[v] < 0:
                            events.append('vorhalt_unaufgeloest')
                        suspended[v] = 0
            # 1. Töne, die hier enden: wird die Dissonanz schrittweise verlassen?
            if self.open_pairs:
                still_open = []
                for hi, lo, strong, left_hi, left_lo in self.open_pairs:
                    resolved = False
                    if onset[hi] and not left_hi:
                        if new[hi] is not None and cur[hi] is not None and 1 <= abs(new[hi] - cur[hi]) <= 2:
                            resolved = True
                        left_hi = True
                    if onset[lo] and not left_lo:
                        if new[lo] is not None and cur[lo] is not None and 1 <= abs(new[lo] - cur[lo]) <= 2:
                            resolved = True
                        left_lo = True
                    if resolved:
                        continue
                    if left_hi and left_lo:
                        events.append('dissonanz_unaufgeloest_schlag' if strong else 'dissonanz_unaufgeloest')
                        continue
                    still_open.append([hi, lo, strong, left_hi, left_lo])
                self.open_pairs = still_open
            # 2. Töne, die hier beginnen: neue Dissonanzen gegen klingende Stimmen
            for x in range(4):
                if not onset[x] or new[x] is None:
                    continue
                leap = cur[x] is not None and abs(new[x] - cur[x]) >= 3
                for y in range(4):
                    if y == x or new[y] is None:
                        continue
                    if onset[y] and y < x:
                        continue  # beide Töne neu: das Paar wurde bei x < y schon behandelt
                    hi, lo = (x, y) if x < y else (y, x)
                    if not is_dissonant(new[hi], new[lo], lo == 3):
                        continue
                    self.open_pairs.append([hi, lo, is_beat, False, False])
                    if is_beat and y != 0 and not onset[y]:
                        suspended[y] |= 1 << x
                    if leap and not onset[y]:
                        events.append('dissonanz_angesprungen_schlag' if is_beat
                                      else 'dissonanz_angesprungen')

        # Harmonische Stagnation: kein einziger Onset in A/T/B über mehr als
        # einen 4/4-Takt (16 Sechzehntel) — außer eine Fermate liegt im Fenster
        if onset[1] or onset[2] or onset[3]:
            if self.static_run > 16 and not self.fermata_in_static:
                events.append('stagnation')
            self.static_run = 0
            self.fermata_in_static = False
        else:
            self.static_run += 1
        if has_fermata:
            self.fermata_in_static = True

        # ==== Schlag-Ebene (Akkordregeln, Akzentparallelen) ====
        if is_beat:
            # Akzentparallelen: Quinte/Oktave zwischen denselben Stimmen auf
            # zwei aufeinanderfolgenden Schlägen, obwohl sich (mindestens)
            # eine der Stimmen dazwischen wegbewegt hatte. Direkte Parallelen
            # am Schlag selbst zählt schon die Onset-Regel.
            prev = self.prev_beat_chord
            if prev is not None:
                inter = self.intermediate_onset
                for i in range(4):
                    for j in range(i + 1, 4):
                        if None in (prev[i], prev[j], new[i], new[j]):
                            continue
                        if new[i] == prev[i] or new[j] == prev[j]:
                            continue
                        if moved[i] and moved[j] and cur[i] is not None and cur[j] is not None \
                                and (cur[i] - cur[j]) % 12 == (new[i] - new[j]) % 12:
                            continue  # als direkte Parallele bereits gezählt
                        if not (inter[i] or inter[j]):
                            continue
                        if ((prev[i] - prev[j]) % 12 == (new[i] - new[j]) % 12
                                and (new[i] - new[j]) % 12 in (0, 7)):
                            events.append('akzent_parallelen')

            if any_onset and None not in new:
                pcs = [p % 12 for p in new]
                distinct = set(pcs)
                # Leerer Klang (nur Grundton/Quinte bzw. Oktaven) auf dem
                # Schlag — Ausnahmen: Fermate und Schlussakkord
                if len(distinct) <= 2 and not has_fermata and not is_last_onset:
                    events.append('leerer_klang')
                # Terzverdopplung im vollständigen Durakkord
                if len(distinct) == 3:
                    for root in distinct:
                        if {(root) % 12, (root + 4) % 12, (root + 7) % 12} == distinct:
                            if pcs.count((root + 4) % 12) >= 2:
                                events.append('terzverdopplung_dur')
                            break

            self.prev_beat_chord = new[:]
            self.intermediate_onset = [False] * 4
        else:
            for v in range(4):
                if onset[v]:
                    self.intermediate_onset[v] = True

        if onset[0]:
            self.line_over = has_fermata
        self.cur = new
        self.cur_letter = new_letter
        return events

    def _set_ending(self, sound, position, seventh=False):
        """Unter dem Fermatenton steht dieser Schlagklang ((Grundton, Terz);
        None: keiner) in dieser Stellung, seventh: ein Septakkord. Er gilt als
        Schlussklang der Zeile, bis ein anderer ihn ablöst. Trägt in
        self.amounts ein, was sich dadurch an den Merkmalen der
        Zeilenschlüsse ändert, und meldet den Klang in self.closed."""
        ending = self.ending
        chord = route = origin_position = None
        if sound is not None:
            chord = ((sound[0] - self.tonic) % 12, sound[1])
            if self.heard != sound:
                origin, origin_position = self.heard, self.heard_position
            else:
                origin, origin_position = self.heard_before, self.heard_before_position
            route = None if origin is None else ((origin[0] - sound[0]) % 12, origin[1])
        third = int(chord is not None and chord[0] == (3 if self.minor else 4))
        nats = ending.costs(chord, route)
        if ending.missed(chord, position, seventh):
            nats = MISSED_WISH, nats[1]
        values = (*nats, third, int(third and self.third_endings > 0), int(nats[1] > _RARE_ROUTE_NATS),
                  int(seventh and ending.inner))
        old = self.ending_values or (0.0, 0.0, 0, 0, 0, 0)
        names = ending.names(self.minor)
        self.amounts += tuple((name, value - was) for name, value, was in zip(names, values, old) if value != was)
        self.ending_values = values
        self.closed += ((ending, chord, route, position, origin_position, seventh),)

    def ending_charge(self, weights):
        """Was für den Zeilenschluss, dessen Fermatenton noch liegt, gerade
        gezählt ist, gewichtet (weights: dict Merkmal -> Gewicht); 0, solange
        unter dem Ton kein Schlagklang stand."""
        if self.ending_values is None:
            return 0.0
        return ending_cost(zip(self.ending.names(self.minor), self.ending_values), weights)

    def ending_price(self, ending, weights, feature_weights, named, phase):
        """Was ein Zeilenschluss diesen Kandidaten voraussichtlich kostet,
        wenn auf dem Schlag, der gerade gesetzt wird, dieser Klang steht.
        Damit lenkt die Suche ihren Vorschlag (generation.py, _steer_costs).

        named: der Klang wie von beat_sound; None ohne Terzklang (dann bleibt
               es bei dem, was vorher galt)
        phase: 'davor' (der Schlag vor der Fermate), 'offen' (ein Schlag
               unter dem Fermatenton, dem dort noch einer folgt) oder
               'schluss' (der letzte Schlag unter dem Fermatenton)
        weights: wie Ending.cost; feature_weights: dict Merkmal -> Gewicht
        für die Schlüsse auf der III. Stufe."""
        if named is None:
            if self.ending_values is None:      # der Schlussklang steht weiter aus
                return ending.ahead(self.heard, self.heard_before, weights)
            named = (self.heard, self.heard_position)
        sound, position = named
        origin = self.heard if self.heard != sound else self.heard_before
        if phase == 'davor':
            return ending.ahead(sound, origin, weights)
        chord = ((sound[0] - self.tonic) % 12, sound[1])
        price = ending.cost(chord, self.heard, self.heard_before, weights, position)
        if chord[0] == (3 if self.minor else 4):
            names = _ENDING_NAMES[self.minor, ending.closing]
            price += feature_weights[names[2]] + (feature_weights[names[3]] if self.third_endings > 0 else 0.0)
        return ending.under(price, sound, origin, weights) if phase == 'offen' else price

    def _finish_ending(self):
        """Der Fermatenton ist vorbei: Was zuletzt gezählt war, bleibt."""
        if self.ending_values is None:      # unter dem ganzen Ton stand kein Schlagklang
            self._set_ending(None, None)
        self.third_endings += self.ending_values[2]
        self.ending = self.ending_values = None

    def closing_events(self):
        """Regeln für den Schlussklang, angewandt auf den Klang, der gerade
        liegt. Die Suche fragt das ab dem letzten Sopranton laufend ab, damit
        sie schon vor dem letzten Sechzehntel nach dem Schluss auswählen kann."""
        pcs = {p % 12 for p in self.cur if p is not None}
        if not pcs:
            return []
        events = []
        if third_quality(self.cur) == 'Mollterz':
            events.append('schluss_mollterz')
        sound, root = classify_pcs(pcs)
        if sound not in ('Dur', 'Moll'):
            events.append('schluss_unvollstaendig')
        if self.final is not None and (root != self.final
                                       or min(p for p in self.cur if p is not None) % 12 != self.final):
            events.append('schluss_nicht_grundton')
        return events

    def finish(self):
        """Am Stückende: offene Tritonus-Sprünge gelten als unaufgelöst.
        (Dissonanzen, die bis zum Schluss liegen bleiben, zählen nicht; den
        Schlussklang prüft closing_events.) Die letzte Zeile ist damit
        geschlossen: Stand unter ihrem Fermatenton kein Schlagklang, steht das
        danach in self.amounts und self.closed."""
        self.closed = self.amounts = ()
        if self.ending is not None:
            self._finish_ending()
        return ['tritonus_unaufgeloest' for p in self.pending_tritone if p != 0]


# ====== EINEN GANZEN SATZ PRÜFEN ======

def rule_key(source):
    """Was die Regeln von der Tonart einer Quellsequenz brauchen: (key, final).
    key ist die tonale Lesart (Tonika-Tonklasse, 'major'|'minor'), final die
    Tonklasse des Grundtons, den das Token nennt; beides None ohne Token.
    "F#:phrygian" -> ((11, 'minor'), 6)."""
    final, _ = parse_mode(source)
    return (None, None) if final is None else (parse_key(source), final)


def _walk(tokens, key, final=None, endings=None):
    """Führt eine Zielsequenz durch die Regelmaschine; liefert je Gruppe
    (Gruppenindex, Regelnamen, Textur-Merkmale, Beträge der Zeilenschluss-
    Merkmale, gesetzte Schlussklänge): die letzten beiden wie RuleState.amounts
    und RuleState.closed. endings: die Zeilenschlüsse der Melodie je
    Sechzehntel-Schritt (phrase_endings.ending_context) oder None."""
    groups = parse_grid(tokens)
    last_onset_gi = -1  # letzter Onset im Stück (Schlussakkord)
    for gi, (g, _, _) in enumerate(groups):
        if any(t != '_' for t in g):
            last_onset_gi = gi
    state = RuleState(key, final)
    for gi, (g, pos, has_fermata) in enumerate(groups):
        names = state.advance(g, pos % 4 == 0, has_fermata, gi == last_onset_gi, pos % 4 == 2,
                              endings.get(gi) if endings else None)
        yield gi, names, state.tex, state.amounts, state.closed
    yield len(groups) - 1, state.finish(), (), state.amounts, state.closed
    yield len(groups) - 1, state.closing_events(), (), (), ()


def rule_violation_events(tokens, key=None, final=None):
    """Prüft eine Zielsequenz gegen die Satzregeln des Bach-Chorsatzes und
    liefert jede Verletzung als (Gruppenindex, Regelname). Die Regeln selbst
    stehen in RuleState; key ist die Tonart als (Tonika-Tonklasse, Modus) und
    final der Grundton, auf dem der Satz schließen soll: beides zusammen aus
    rule_key(Quelle)."""
    return [(gi, name) for gi, names, *_ in _walk(tokens, key, final) for name in names]


def texture_events(tokens, key=None, final=None):
    """Wie rule_violation_events, für die Textur-Merkmale (TEXTURE_NAMES):
    [(Gruppenindex, Merkmal), ...]. Zählt ein Merkmal in einer Gruppe mehrfach
    (Einsätze je Stimme), steht es mehrfach da. Die Merkmale der Zeilenschlüsse
    (ENDING_FEATURES) sind nicht dabei: Sie melden Beträge (closed_endings)."""
    return [(gi, name) for gi, _, tex, *_ in _walk(tokens, key, final) for name in tex]


def feature_counts(tokens, key=None, final=None, endings=None):
    """Zählt Regelverstöße (RULE_NAMES) und Textur-Merkmale (TEXTURE_NAMES)
    einer Zielsequenz in einem Durchgang: dict Name -> Anzahl; bei
    zeilenschluss_stufe und zeilenschluss_weg die Summe der Nats. Die beiden
    zählen nur mit endings: den Zeilenschlüssen der Melodie samt Bachs
    Tabelle (phrase_endings.ending_context). Ist darunter ein gewählter
    Klang, steht WISHED dabei."""
    counts = {name: 0 for name in RULE_NAMES + TEXTURE_NAMES}
    for _, names, tex, amounts, _ in _walk(tokens, key, final, endings):
        for name in names:
            counts[name] += 1
        for name in tex:
            counts[name] += 1
        for name, amount in amounts:
            counts[name] = counts.get(name, 0) + amount
    for name in ENDING_FEATURES[2:]:     # Zählungen: Ablösen und Neusetzen heben sich zu ganzen Zahlen auf
        counts[name] = round(counts[name])
    return counts


def closed_endings(tokens, key, final, endings):
    """Die Zeilenschlüsse eines Satzes, wie die Regelmaschine sie sieht:
    [(Ending, Klang, Weg, Stellung, Stellung des Klangs davor, gewechselt,
    Septakkord?)] in der Reihenfolge der Fermaten (alles wie in Ending
    beschrieben; gewechselt: Unter dem Fermatenton standen nacheinander
    verschiedene Schlagklänge).
    endings: {Sechzehntel-Schritt des Fermatentons: Ending}; ohne Eintrag gilt
    eine Fermate nicht als Zeilenschluss."""
    last, sounds = {}, {}
    for *_, closed in _walk(tokens, key, final, endings):
        for item in closed:
            last[id(item[0])] = item        # ein späterer Klang löst den früheren ab
            sounds.setdefault(id(item[0]), set()).add(item[1])
    return [(*item[:5], len(sounds[number]) > 1, item[5]) for number, item in last.items()
            if item[0] is not _BARE_ENDING]


def missed_wishes(tokens, key, final, endings):
    """In wie vielen Zeilen der Satz nicht auf dem gewählten Klang schließt (Ending.missed)."""
    if not any(ending.wish is not None for ending in endings.values()):
        return 0
    return sum(ending.missed(chord, position, seventh) for ending, chord, _, position, _, _, seventh
               in closed_endings(tokens, key, final, endings))


def count_rule_violations_by_rule(tokens, key=None, final=None):
    """Aggregiert rule_violation_events zu dict Regelname -> Anzahl."""
    counts = {name: 0 for name in RULE_NAMES}
    for _, name in rule_violation_events(tokens, key, final):
        counts[name] += 1
    return counts


def count_rule_violations(tokens, key=None, final=None):
    """Ungewichtete Gesamtzahl aller Satzregel-Verstöße."""
    return len(rule_violation_events(tokens, key, final))


def group_score(names):
    """Gewichtete Verstoß-Summe EINER Sechzehntel-Gruppe mit Kaskaden-Dämpfung
    und Idiom-Erlass:
      - der teuerste Verstoß zählt voll;
      - jeder weitere zählt 0 (!), wenn er mit einem bereits gezählten
        Verstoß der Gruppe ein gemessenes Bach-Idiom bildet (PAIR_IDIOMS —
        z.B. verdeckte Quinte + Gleichbewegung: EIN Vorfall, keine zwei);
      - sonst zählt er zur Hälfte (generische Kaskaden-Dämpfung: 44% der
        Bach-Ereignisse liegen in Gruppen mit mehreren gleichzeitigen
        Ereignissen, mechanische Kopplungen würden sonst doppelt bestraft)."""
    if len(names) == 1:
        return RULE_WEIGHTS.get(names[0], 1.0)
    total = 0.0
    counted = []
    for idx, name in enumerate(sorted(names, key=lambda n: -RULE_WEIGHTS.get(n, 1.0))):
        w = RULE_WEIGHTS.get(name, 1.0)
        if idx == 0:
            total += w
        elif any(frozenset((name, c)) in PAIR_IDIOMS for c in counted):
            pass  # Teil eines bereits gezählten Idioms
        else:
            total += 0.5 * w
        counted.append(name)
    return total


def rule_violation_score(tokens, key=None, final=None):
    """Gewichtete Verstoß-Summe eines Satzes: Summe von group_score über alle
    Gruppen (Gewichte: RULE_WEIGHTS, Log-Ratios Modell vs. Bach)."""
    return sum(group_score(names) for _, names, *_ in _walk(tokens, key, final) if names)


def search_cost(tokens, key=None, final=None, endings=None):
    """Was die Suche einem fertigen Satz anrechnet, ohne den Konsens der
    Partikel: die gewichteten Regelverstöße (group_score) und Textur-Merkmale
    samt den Zeilenschlüssen (endings: phrase_endings.ending_context).
    Returns (Kosten, Regelverstöße wie von rule_violation_events)."""
    cost, events = 0.0, []
    for gi, names, tex, amounts, _ in _walk(tokens, key, final, endings):
        if names:
            cost += group_score(names)
            events += [(gi, name) for name in names]
        cost += sum(TEXTURE_WEIGHTS[name] for name in tex)
        cost += ending_cost(amounts)
    return cost, events
