"""Tests für ChoraleHarmonizer.

Aufruf:  python tests.py                 alle Tests, auf mehrere Prozesse verteilt
         python tests.py gui melody      nur Tests, deren Name einen der Texte enthält
         python tests.py -j 1 --slowest 10
         (oder: pytest tests.py, falls pytest installiert)

Getestet werden die reinen Logik-Bausteine (Satzregeln, Tokenverarbeitung,
Export), kein Training, kein Modell nötig. Ein Test, dem ein Paket, ein
Programm oder die Datendatei fehlt, meldet sich als übersprungen (SkipTest).
"""

import collections
import contextlib
import io
import math
import os
import re
import sys
import tempfile
from pathlib import Path
from unittest import SkipTest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

C_STYLE_CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'style_config.json')

import config as C
from notation import export_chorale
from rules import (RULE_WEIGHTS, TEXTURE_WEIGHTS, RuleState, count_rule_violations, count_rule_violations_by_rule,
                   rule_key, rule_violation_events, rule_violation_score)
from token_format import (analyze_source, lower_voices, num_steps, parse_grid, sounding_tokens, source_steps,
                          target_groups, token_to_midi)


C.EXPORT_PDF = False  # die Export-Tests sollen LilyPond nicht brauchen; der PDF-Test schaltet es selbst ein
C.EXPORT_MP3 = False  # und MuseScore auch nicht; die MP3-Tests schalten es selbst ein
C.FERMATA_HOLD = 1.0  # die Tests messen Dauern in Notenwerten


# ====== token_to_midi ======

def test_token_to_midi():
    assert token_to_midi('C4') == 60
    assert token_to_midi('C#4') == 61
    assert token_to_midi('B-3') == 58
    assert token_to_midi('E-4^') == 63   # Fermate wird ignoriert
    assert token_to_midi('R') == 'R'
    assert token_to_midi('_') == '_'
    assert token_to_midi('4/4') is None  # Taktart-Token ist keine Note


# ====== Satzregeln (count_rule_violations_by_rule) ======

def test_parallels():
    # Oktavparallele S-B + Quintparallele T-B; alle Stimmen gleichgerichtet
    r = count_rule_violations_by_rule("C5 E4 G3 C3 ; D5 F4 A3 D3 ;".split())
    assert r['parallelen'] == 2
    assert r['alle_gleiche_richtung'] == 1
    # Gegenbewegung, sauber
    assert count_rule_violations("C5 E4 G3 C3 ; D5 D4 G3 B2 ;".split()) == 0
    # Liegenbleibende Quinte (nur eine Stimme bewegt sich): keine Parallele
    assert count_rule_violations("C5 E4 G3 C3 ; E5 _ _ _ ;".split()) == 0


def test_parallels_inside_a_line():
    """Parallelen zwischen Sopran und Bass und zwischen Tenor und Bass zählen
    innerhalb einer Zeile noch einmal für sich; der Schritt vom Fermatenton in
    die nächste Zeile nicht."""
    def counts(setting):
        found = count_rule_violations_by_rule(setting.split())
        return found['parallelen_aussenstimmen'], found['parallelen_tenor_bass'], found['parallelen']

    # Oktaven Sopran–Bass und Quinten Tenor–Bass, beides, jedes allein; Quinten Alt–Tenor zählen nur im Ganzen
    assert counts("C5 E4 G3 C3 ; D5 F4 A3 D3 ;") == (1, 1, 2)
    assert counts("E5 E4 G3 C3 ; D5 F4 A3 D3 ;") == (0, 1, 1)
    assert counts("C5 E4 A3 C3 ; D5 F4 B3 D3 ;") == (1, 0, 1)
    assert counts("C5 G4 C4 E3 ; B4 A4 D4 D3 ;") == (0, 0, 1)
    # Quinten, auch abwärts, und Oktaven in Gegenbewegung (Sopran c''–g', Bass c–g)
    assert counts("G4 E4 C4 C3 ; F4 D4 D4 B2 ;") == (0, 0, 0) and counts("G4 E4 C4 C3 ; F4 D4 D4 A#2 ;") == (1, 0, 1)
    assert counts("C5 G4 E4 C3 ; G4 _ D4 G3 ;") == (1, 0, 1)
    # der Bass bleibt liegen oder schlägt denselben Ton noch einmal an: keine Parallele
    assert counts("C5 E4 G3 C3 ; C4 _ _ _ ;") == (0, 0, 0) and counts("C5 E4 G3 C3 ; C4 _ _ C3 ;") == (0, 0, 0)

    # vom Fermatenton in die nächste Zeile: keine, auch wenn sich darunter noch etwas bewegt
    assert counts("C5^ E4 G3 C3 ; D5 F4 A3 D3 ;") == (0, 0, 2)
    assert counts("C5^ E4 G3 A2 ; _ _ _ C3 ; D5 F4 _ D3 ;") == (0, 0, 1)
    # unter dem liegenden Fermatenton gehört der Schritt noch zur Zeile
    assert counts("C5^ E4 G3 C3 ; _ F4 A3 D3 ;") == (0, 1, 1)
    # in die Fermate hinein und ab dem ersten Ton der neuen Zeile zählen sie wieder
    assert counts("C5 E4 G3 C3 ; D5^ F4 A3 D3 ;") == (1, 1, 2)
    assert counts("A4^ E4 C4 E3 ; C5 E4 G3 C3 ; D5 F4 A3 D3 ;") == (1, 1, 2)

    # Die Kopie eines Zustands weiß, dass die Zeile zu Ende ist.
    state = RuleState((0, 'major'))
    state.advance(("C5^", "E4", "G3", "C3"), True, True)
    assert not {'parallelen_aussenstimmen', 'parallelen_tenor_bass'} & set(
        state.copy().advance(("D5", "F4", "A3", "D3"), True, False))


def test_voice_ranges():
    """Eine Unterstimme außerhalb von Bachs Umfang zählt je Einsatz; der
    Sopran ist vorgegeben."""
    def outside(setting):
        return count_rule_violations_by_rule(setting.split())['umfang']

    assert outside("A5 D5 A4 E4 ;") == 0 and outside("C4 F3 C3 C2 ;") == 0      # die äußersten Töne gehören dazu
    assert outside("A5 D#5 A#4 F4 ;") == 3 and outside("C4 E3 B2 B1 ;") == 3
    # gehalten zählt ein Ton einmal, neu angeschlagen noch einmal, eine Pause nicht
    assert outside("F5 D5 A#4 D3 ; _ _ _ _ ; _ _ _ _ ;") == 1 and outside("F5 D5 A#4 D3 ; _ _ A#4 _ ;") == 2
    assert outside("F5 D5 R D3 ; _ _ _ _ ;") == 0


def test_voice_ranges_are_bachs():
    """rules.VOICE_RANGES nennt den tiefsten und den höchsten Ton jeder
    Unterstimme in den Bach-Sätzen der Datendatei."""
    import json

    from rules import VOICE_RANGES
    if not os.path.exists(C.RAW_DATA_FILE):
        raise SkipTest("Datensatz fehlt")
    with open(C.RAW_DATA_FILE, encoding='utf-8') as handle:
        data = json.load(handle)
    pitches = {voice: set() for voice in VOICE_RANGES}
    for _, target in data[6::12]:    # Originaltonarten
        for group in target_groups(target):
            for voice, found in pitches.items():
                if group[voice] not in ('_', 'R'):
                    found.add(token_to_midi(group[voice]))
    assert {voice: (min(found), max(found)) for voice, found in pitches.items()} == VOICE_RANGES


def test_uncalibrated_line_parallels_cost_nothing():
    """Ohne kalibrierte Gewichte kostet ein Satz so viel wie vor den beiden
    Regeln; mit einem kostet nur die Parallele dieses Stimmpaars mehr, und voll."""
    outer, inner = "C5 E4 G3 C3 ; D5 F4 A3 D3 ;".split(), "E5 E4 G3 C3 ; D5 F4 A3 D3 ;".split()
    weights = dict(RULE_WEIGHTS)
    assert weights['parallelen_aussenstimmen'] == weights['parallelen_tenor_bass'] == 0.0
    try:
        RULE_WEIGHTS.update({name: 0.0 for name in RULE_WEIGHTS})
        RULE_WEIGHTS['alle_gleiche_richtung'] = 0.6
        assert rule_violation_score(outer) == 0.6 and rule_violation_score(inner) == 0.0
        RULE_WEIGHTS['parallelen_aussenstimmen'] = 2.0
        # der teuerste Verstoß der Gruppe zählt ganz, die Gleichbewegung aller Stimmen nur noch halb
        assert abs(rule_violation_score(outer) - 2.3) < 1e-9 and rule_violation_score(inner) == 0.0
    finally:
        RULE_WEIGHTS.update(weights)


def test_holds_are_neutral():
    assert count_rule_violations("C5 E4 G3 C3 ; _ _ _ _ ; _ _ _ _ ;".split()) == 0


def test_voice_crossing():
    # Alt über Sopran
    r = count_rule_violations_by_rule("C4 E4 G3 C3 ;".split())
    assert r['kreuzung'] == 1 and count_rule_violations("C4 E4 G3 C3 ;".split()) == 1


def test_augmented_second():
    # Tenor G#3 -> F3: 3 Halbtöne auf Nachbar-Stammtönen => übermäßige Sekunde
    r = count_rule_violations_by_rule("C5 E4 G#3 C3 ; _ _ F3 _ ;".split())
    assert r['uebermaessige_sekunde'] == 1
    # Kleine Terz G3 -> E3: gleiche Halbtonzahl, aber keine Nachbar-Stammtöne
    assert count_rule_violations("G4 E4 G3 C3 ; _ _ E3 _ ;".split()) == 0


def test_tritone_leap():
    # Tenor F3 -> B3 ohne Fortsetzung: unaufgelöst (streng)
    r = count_rule_violations_by_rule("C5 E4 F3 C3 ; _ _ B3 _ ;".split())
    assert r['tritonus_unaufgeloest'] == 1 and r['tritonus_aufgeloest'] == 0
    # Mit Schritt-Auflösung in Gegenrichtung (B3 -> A3): milde Variante
    r = count_rule_violations_by_rule("C5 E4 F3 C3 ; _ _ B3 _ ; _ _ A3 _ ;".split())
    assert r['tritonus_aufgeloest'] == 1 and r['tritonus_unaufgeloest'] == 0


def test_large_leaps():
    # Bass-Sprung > Oktave (C3 -> A1)
    r = count_rule_violations_by_rule("C5 E4 G3 C3 ; _ _ _ A1 ;".split())
    assert r['sprung_ueber_oktave'] == 1 and r['septsprung'] == 0
    # Bass-Oktavsprung (genau 12 Halbtöne): erlaubt
    assert count_rule_violations("C5 E4 G3 C3 ; _ _ _ C2 ;".split()) == 0


def test_seventh_leap():
    # Tenor-Septsprung G3 -> F4 (10 Halbtöne)
    r = count_rule_violations_by_rule("C5 A4 G3 C3 ; _ _ F4 _ ;".split())
    assert r['septsprung'] == 1 and r['sprung_ueber_oktave'] == 0


def test_leap_recovery():
    # Bass springt eine kleine Sexte aufwärts (C3 -> A3) und geht danach
    # weiter aufwärts statt schrittweise zurück => Sprung ohne Ausgleich
    r = count_rule_violations_by_rule("C5 A4 E4 C3 ; _ _ _ A3 ; _ _ _ B3 ;".split())
    assert r['sprung_ohne_ausgleich'] == 1
    # Schrittweise Gegenbewegung nach dem Sprung: in Ordnung
    r = count_rule_violations_by_rule("C5 A4 E4 C3 ; _ _ _ A3 ; _ _ _ G3 ;".split())
    assert r['sprung_ohne_ausgleich'] == 0


def test_adjacent_unison():
    # Tenor und Bass im Einklang (bei Bach üblich => milde Variante)
    r = count_rule_violations_by_rule("C5 A4 E4 E4 ;".split())
    assert r['unisono_tb'] == 1 and r['unisono_hoch'] == 0 and r['kreuzung'] == 0
    # Sopran und Alt im Einklang
    r = count_rule_violations_by_rule("C5 C5 F4 F3 ;".split())
    assert r['unisono_hoch'] == 1 and r['unisono_tb'] == 0


def test_voice_spacing():
    # Abstand S-A > Oktave (C5 - A3 = 15 Halbtöne)
    r = count_rule_violations_by_rule("C5 A3 G3 C3 ;".split())
    assert r['abstand'] == 1


def test_overlap():
    # Tenor springt weit über den zuvor klingenden Altton (G3 -> G4 > E4):
    # große Überschneidung + Kreuzung mit dem gehaltenen Alt
    r = count_rule_violations_by_rule("C5 E4 G3 C3 ; _ _ G4 _ ;".split())
    assert r['ueberschneidung_gross'] == 1 and r['ueberschneidung_klein'] == 0
    assert r['kreuzung'] == 1
    # Überschneidung um nur einen Halbton (D4 -> F4 > E4): milde Variante
    r = count_rule_violations_by_rule("C5 E4 D4 G3 ; _ _ F4 _ ;".split())
    assert r['ueberschneidung_klein'] == 1 and r['ueberschneidung_gross'] == 0


def test_pair_idiom_discount():
    """Verdeckte Quinte in Gleichbewegung aller Stimmen = EIN Vorfall:
    nur der teuerste Verstoß zählt (Bach-Idiom, Lift 39.7)."""
    from rules import RULE_WEIGHTS
    # Alle vier Stimmen aufwärts, Außenstimmen in eine Quinte (Sopran springt)
    seq = "C5 A4 E4 G2 ; E5 B4 F4 A2 ;".split()
    r = count_rule_violations_by_rule(seq)
    assert r['verdeckte'] == 1 and r['alle_gleiche_richtung'] == 1
    # der Ausschnitt endet auf einem dissonanten Klang: der Schluss ist ein eigener Vorfall
    assert r['schluss_unvollstaendig'] == 1 and sum(r.values()) == 3
    expected = (max(RULE_WEIGHTS['verdeckte'], RULE_WEIGHTS['alle_gleiche_richtung'])
                + RULE_WEIGHTS['schluss_unvollstaendig'])
    assert abs(rule_violation_score(seq) - expected) < 1e-9


def test_hidden_fifths():
    # S springt C5 -> E5, Bass G2 -> A2 gleiche Richtung in die Quinte hinein
    r = count_rule_violations_by_rule("C5 A4 E4 G2 ; E5 _ _ A2 ;".split())
    assert r['verdeckte'] == 1
    # Gleiches Zielintervall in Gegenbewegung: keine verdeckte Quinte
    r = count_rule_violations_by_rule("C5 A4 E4 E3 ; E5 _ _ A2 ;".split())
    assert r['verdeckte'] == 0


def test_rule_weights_complete():
    """Jede gezählte Regel hat ein Gewicht (und umgekehrt)."""
    counted = set(count_rule_violations_by_rule([]).keys())
    assert counted == set(RULE_WEIGHTS.keys())


def test_cascade_damping():
    """Mechanisch gekoppelte Verstöße in derselben Gruppe (hier: Kreuzung +
    große Überschneidung desselben Vorfalls) werden gedämpft: der teuerste
    zählt voll, weitere zur Hälfte."""
    seq = "C5 E4 G3 C3 ; _ _ G4 _ ;".split()
    r = count_rule_violations_by_rule(seq)
    assert r['kreuzung'] == 1 and r['ueberschneidung_gross'] == 1
    w_k, w_u = RULE_WEIGHTS['kreuzung'], RULE_WEIGHTS['ueberschneidung_gross']
    expected = max(w_k, w_u) + 0.5 * min(w_k, w_u)
    assert abs(rule_violation_score(seq) - expected) < 1e-9


# ====== Mehrschrittige / mehrstimmige Regeln ======

def test_akzent_parallelen():
    # Quinte S-B auf zwei aufeinanderfolgenden Schlägen (D5/G3 -> C5/F3),
    # dazwischen Durchgangston im Bass (A3): direkte Regel greift nicht,
    # die Schlag-Ebene erkennt die Akzentparallele
    seq = ("D5 A4 F#4 G3 ; _ _ _ _ ; _ _ _ A3 ; _ _ _ _ ; "
           "C5 _ _ F3 ; _ _ _ _ ;")
    r = count_rule_violations_by_rule(seq.split())
    assert r['akzent_parallelen'] == 1 and r['parallelen'] == 0


def test_leerer_klang():
    # Leerer Klang (nur C und G) auf einem Schlag mitten im Stück
    seq = ("C5 E4 G3 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; "
           "C5 G4 G3 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; "
           "C5 E4 G3 C3 ; _ _ _ _ ;")
    r = count_rule_violations_by_rule(seq.split())
    assert r['leerer_klang'] == 1
    # Schlussakkord-Ausnahme: leerer Klang als letzter Akkord ist erlaubt
    seq = ("C5 E4 G3 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; "
           "C5 G4 G3 C3 ; _ _ _ _ ;")
    r = count_rule_violations_by_rule(seq.split())
    assert r['leerer_klang'] == 0


def test_terzverdopplung_dur():
    # C-Dur mit verdoppelter Terz (zwei E)
    r = count_rule_violations_by_rule("E5 E4 G3 C3 ;".split())
    assert r['terzverdopplung_dur'] == 1
    # c-Moll mit verdoppelter Terz: von der Regel nicht erfasst
    r = count_rule_violations_by_rule("E-5 E-4 G3 C3 ;".split())
    assert r['terzverdopplung_dur'] == 0


def test_ton_wiederholung():
    # Alt schlägt denselben Ton dreimal in Folge an
    r = count_rule_violations_by_rule("C5 E4 G3 C3 ; _ E4 _ _ ; _ E4 _ _ ;".split())
    assert r['ton_wiederholung'] == 1
    # Zwei Anschläge: noch keine Kette
    r = count_rule_violations_by_rule("C5 E4 G3 C3 ; _ E4 _ _ ;".split())
    assert r['ton_wiederholung'] == 0


def test_stagnation():
    # Über einen ganzen 4/4-Takt hinaus kein einziger Onset in A/T/B
    seq = "C5 E4 G3 C3 ; " + "_ _ _ _ ; " * 17 + "_ D4 A3 F3 ;"
    r = count_rule_violations_by_rule(seq.split())
    assert r['stagnation'] == 1, r
    # Fermaten-Ausnahme: liegt eine Fermate im Fenster, ist Stillstand erlaubt
    seq = "C5^ E4 G3 C3 ; " + "_ _ _ _ ; " * 17 + "_ D4 A3 F3 ;"
    r = count_rule_violations_by_rule(seq.split())
    assert r['stagnation'] == 0


# ====== analyze_source (Phrasen, Fermaten, Zielpositionen) ======

def test_split_into_phrases():
    from data_prep import split_into_phrases
    src = "4/4 G:major C5 _ _ _ E5^ _ _ _ | G5 _ _ _ C5 _ _ _"
    tgt = ("C5 G4 E4 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; "
           "E5^ G4 C4 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; | "
           "G5 G4 E4 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; "
           "C5 G4 E4 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;")
    phrases = split_into_phrases(src, tgt, min_steps=4)
    assert len(phrases) == 2
    # Präfix (Taktart + Tonart) steht vor jeder Phrase
    assert phrases[0][0].startswith("4/4 G:major") and phrases[1][0].startswith("4/4 G:major")
    assert '^' in phrases[0][0] and '^' not in phrases[1][0]
    # Ziel-Phrasen ergeben zusammengesetzt wieder das Original
    assert ' '.join(p[1] for p in phrases).split() == tgt.split()
    # Einphrasige Stücke liefern nichts (wären Duplikate)
    assert split_into_phrases("4/4 C5 _ _ _", "C5 G4 E4 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;") == []


def test_training_stops_on_plateau():
    """Vorzeitiges Ende des Trainings: sobald die Note-Accuracy der Validierung
    seit EARLY_STOP_PATIENCE Epochen nicht mehr wesentlich gestiegen ist."""
    from types import SimpleNamespace

    from training import PlateauStop, epochs_without_gain

    assert epochs_without_gain([], 0.001) == 0
    assert epochs_without_gain([0.5, 0.6, 0.7], 0.001) == 0
    assert epochs_without_gain([0.5, 0.6, 0.6, 0.6005, 0.59], 0.001) == 3
    assert epochs_without_gain([0.5, 0.6, 0.6, 0.6005, 0.602], 0.001) == 0
    # ein langsamer Anstieg ist kein Stillstand: Er zählt, sobald er sich auf die Schwelle summiert
    assert epochs_without_gain([0.5, 0.5006, 0.5012], 0.001) == 0
    assert epochs_without_gain([0.5, 0.5006, 0.5009], 0.001) == 2

    def run(curve, patience=3, history=()):
        """Epoche, nach der der Abbruch verlangt wird (None: gar nicht)."""
        callback = PlateauStop(patience, 0.001)
        state = SimpleNamespace(log_history=[{'eval_note_accuracy': value} for value in history])
        control = SimpleNamespace(should_training_stop=False)
        callback.on_train_begin(None, state, control)
        for epoch, value in enumerate(curve, len(history) + 1):
            callback.on_evaluate(None, state, control, metrics={'eval_note_accuracy': value, 'eval_loss': 1.0})
            if control.should_training_stop:
                return epoch
        callback.on_train_end(None, state, control)
        # die Schluss-Evaluation nach dem Training zählt nicht mehr
        callback.on_evaluate(None, state, control, metrics={'eval_note_accuracy': 0.0})
        assert not control.should_training_stop
        return None

    assert run([0.3, 0.5, 0.6, 0.65, 0.68, 0.70]) is None
    assert run([0.3, 0.5, 0.6, 0.6, 0.6, 0.6, 0.7]) == 6
    assert run([0.3, 0.5, 0.6, 0.6, 0.6, 0.7, 0.7, 0.7, 0.7]) == 9, "ein Gewinn setzt die Zählung zurück"
    # fortgesetztes Training: die Kurve aus dem Checkpoint zählt mit
    assert run([0.6, 0.6], history=[0.3, 0.5, 0.6, 0.6]) == 6
    assert run([0.6], history=[0.3, 0.5, 0.6, 0.6]) is None
    # Evaluationen ohne die Metrik ändern nichts
    callback = PlateauStop(1, 0.001)
    control = SimpleNamespace(should_training_stop=False)
    callback.on_train_begin(None, SimpleNamespace(log_history=[]), control)
    callback.on_evaluate(None, None, control, metrics={'eval_loss': 1.0})
    callback.on_evaluate(None, None, control, metrics=None)
    assert not control.should_training_stop and callback.curve == []

    # an Lernkurven nachgerechnet steht die Voreinstellung in config.py
    assert C.EARLY_STOP_PATIENCE == 8 and C.EARLY_STOP_MIN_DELTA == 0.001


def test_token_budget_batch_sampler():
    from training import TokenBudgetBatchSampler
    # 20 "Choräle" à 12 gleich lange Transpositionen + 60 "Phrasen" (Längen
    # gehen wie im echten Datensatz fließend ineinander über)
    lengths = [700 + 60 * c for c in range(20) for _ in range(12)] + [60 + 11 * k for k in range(60)]
    groups = [c for c in range(20) for _ in range(12)] + [1000 + k for k in range(60)]
    sampler = TokenBudgetBatchSampler(lengths, max_tokens=6000, max_batch_size=16,
                                      groups=groups, num_mega=12)
    # jedes Sample genau einmal pro Epoche
    assert sorted(i for b in sampler.batches for i in b) == list(range(len(lengths)))
    for b in sampler.batches:
        # Token-Budget inkl. Padding und Batch-Obergrenze eingehalten
        assert len(b) * max(lengths[i] for i in b) <= 6000 and len(b) <= 16
        # keine zwei Transpositionen desselben Chorals im selben Batch
        assert len({groups[i] for i in b}) == len(b)
    # wenig Padding: ähnlich lange Sequenzen stehen zusammen (Zufalls-Batches
    # kämen bei diesen Längen auf etwa 0.6; am echten Datensatz sind es 0.94)
    real = sum(lengths)
    padded = sum(len(b) * max(lengths[i] for i in b) for b in sampler.batches)
    assert real / padded > 0.85
    # Reihenfolge: je Epoche neu gemischt, aber aus (seed, Epoche) reproduzierbar
    first, second = list(sampler), list(sampler)
    assert first != second and len(first) == len(sampler)
    sampler.set_epoch(0)
    assert list(sampler) == first


def test_analyze_source():
    # Tonart-Token wird wie das Taktart-Token übersprungen
    info = analyze_source("4/4 G:major C5 _ _ _")
    assert len(info['step_tokens']) == 4 and info['group_starts'][0] == 0

    info = analyze_source("4/4 C5 _ _ _ E5^ _ _ _ | G5 _ R _")
    # 12 Schritte à 5 Zieltokens + 1 Taktstrich
    assert len(info['step_tokens']) == 12
    assert info['total_len'] == 12 * 5 + 1
    assert info['bar_positions'] == [40]
    assert info['group_starts'][8] == 41       # erste Gruppe nach dem Taktstrich
    assert info['fermata_steps'] == {4}
    # Phrasen: Stückanfang + erster Onset nach der Fermate (G5, Schritt 8)
    assert info['phrase_start_steps'] == [0, 8]


def test_rule_events_match_counts():
    seq = "C5 E4 G3 C3 ; D5 F4 A3 D3 ; _ _ G4 _ ;".split()
    agg = {}
    for gi, rule in rule_violation_events(seq):
        assert 0 <= gi < 3
        agg[rule] = agg.get(rule, 0) + 1
    counts = count_rule_violations_by_rule(seq)
    assert all(counts[k] == agg.get(k, 0) for k in counts)
    assert sum(counts.values()) == count_rule_violations(seq)


# ====== Token-Format (token_format.py) ======

def test_token_format_source():
    src = "3/4 G:major D5 _ _ _ | G5 _ _ _ F#5 _ _ _ G5^ _ _ _ | R _"
    assert source_steps(src) == ['D5', '_', '_', '_', 'G5', '_', '_', '_', 'F#5', '_', '_', '_',
                                 'G5^', '_', '_', '_', 'R', '_']
    assert num_steps(src) == 18
    assert num_steps("4/4 C:major") == 1, "als Nenner nie 0"


def test_token_format_target():
    target = "C5 A4 F4 F3 ; _ _ _ _ ; | D5^ B4 G4 G3 ; _ _ _ _ ;"
    assert target_groups(target) == [['C5', 'A4', 'F4', 'F3'], ['_'] * 4, ['D5^', 'B4', 'G4', 'G3'], ['_'] * 4]
    assert lower_voices(target) == [['A4', '_', 'B4', '_'], ['F4', '_', 'G4', '_'], ['F3', '_', 'G3', '_']]
    assert lower_voices("") == []
    # parse_grid: Stelle im Takt (der Taktstrich setzt sie zurück) und Fermate des Soprans
    assert [(index, fermata) for _, index, fermata in parse_grid(target.split())] == \
        [(0, False), (1, False), (0, True), (1, False)]
    # eine unvollständige Gruppe zählt nicht als Sechzehntel
    assert len(parse_grid("C5 A4 F4 F3 ; C5 A4 ; C5 A4 F4 F3 ;".split())) == 2


# ====== Export (MusicXML) ======

def _export(src, lower, path):
    """Exportiert einen Satz, dessen Unterstimmen als Gruppen 'A T B ;' gegeben sind."""
    groups = [g.split() for g in lower.replace('|', ' ').split(';') if g.strip()]
    return export_chorale(src, [list(voice) for voice in zip(*groups)], path)


def test_export_no_trailing_rests():
    """Stimmen enden unterschiedlich lang mit Schlusspausen -> Export hat
    keinerlei Pausen, korrekte Taktart, gemeinsames Ende an der Taktgrenze."""
    from music21 import converter

    src = "3/4 C5 _ _ _ E5 _ _ _ G5^ _ _ _ | R _ _ _"
    tgt = ("G4 E4 C3 ; _ _ _ ; E4 _ C3 ; _ _ _ ; E4 C4 C3 ; _ _ _ ; | "
           "R R R ; _ _ _ ; R R R ; _ _ _ ; R R R ; _ _ _ ; R R R ; _ _ _ ;")
    with tempfile.TemporaryDirectory() as d:
        _export(src, tgt, os.path.join(d, 't'))
        score = converter.parse(os.path.join(d, 't.mxl'))
        assert len(score.parts) == 4
        for part in score.parts:
            elems = list(part.flatten().notesAndRests)
            assert elems and not any(e.isRest for e in elems)
            assert part.flatten().getTimeSignatures()[0].ratioString == '3/4'
            assert abs(part.flatten().highestTime - 3.0) < 1e-6


def test_export_keeps_inner_rests():
    """Pausen mitten im Stück (Atempausen) bleiben erhalten."""
    from music21 import converter

    src = "4/4 C5 _ _ _ R _ _ _ E5 _ _ _ G5 _ _ _"
    tgt = ("G4 E4 C3 ; _ _ _ ; _ _ _ ; _ _ _ ; R R R ; _ _ _ ; _ _ _ ; _ _ _ ; "
           "G4 E4 C3 ; _ _ _ ; _ _ _ ; _ _ _ ; G4 E4 C3 ; _ _ _ ; _ _ _ ; _ _ _ ;")
    with tempfile.TemporaryDirectory() as d:
        _export(src, tgt, os.path.join(d, 't2'))
        score = converter.parse(os.path.join(d, 't2.mxl'))
        for part in score.parts:
            elems = list(part.flatten().notesAndRests)
            assert sum(1 for e in elems if e.isRest) == 1
            assert not elems[-1].isRest


def test_export_notation_musicxml():
    """Auftakt als impliziter Takt, Vorzeichnung, Stimmnamen, Schlüssel,
    tonartgerechte Schreibweise und Akkordbezeichnungen im MusicXML."""
    import zipfile

    src = "4/4 G:major D5 _ _ _ | G5 _ _ _ F#5 _ _ _ G5^ _ _ _"
    tgt = ("B4 G4 G3 ; _ _ _ ; _ _ _ ; _ _ _ ; | B4 D4 G3 ; _ _ _ ; _ _ _ ; _ _ _ ; "
           "A4 D4 D3 ; _ _ _ ; _ _ _ ; _ _ _ ; B4 D4 G3 ; _ _ _ ; _ _ _ ; _ _ _ ;")
    with tempfile.TemporaryDirectory() as d:
        files = _export(src, tgt, os.path.join(d, 't3'))
        assert [os.path.splitext(f)[1] for f in files] == ['.mid', '.mxl', '.ly']
        with zipfile.ZipFile(os.path.join(d, 't3.mxl')) as archive:
            name = next(n for n in archive.namelist() if 'META-INF' not in n)
            xml = archive.read(name).decode('utf-8')
    for part in ('Sopran', 'Alt', 'Tenor', 'Bass'):
        assert f'<part-name>{part}</part-name>' in xml
    assert '<measure implicit="yes" number="0">' in xml, "Auftakt muss ein impliziter Takt sein"
    assert '<fifths>1</fifths>' in xml and '<fifths>0</fifths>' not in xml
    assert '<clef-octave-change>-1</clef-octave-change>' in xml  # Tenor oktavierend
    assert xml.count('<fermata') == 4                            # Fermate in allen Stimmen
    assert xml.count('<harmony') == 3                            # G (Auftakt und Schlag 1), D, G
    assert '<kind>major</kind>' in xml
    assert xml.count('<alter>1</alter>') == 1                    # nur das fis des Soprans


def test_export_held_tone_over_barline_sounds_once():
    """Ein über den Taktstrich gehaltener Ton (Überbindung als Haltung) steht
    im Notenbild als zwei gebundene Noten und klingt im MIDI als ein Ton."""
    import zipfile

    from music21 import converter, midi
    src = "4/4 C:major E5 _ _ _ D5 _ _ _ C5 _ _ _ D5 _ _ _ | E5^ _ _ _ _ _ _ _"
    tgt = ("G4 C4 C3 ; _ _ _ ; _ _ _ ; _ _ _ ; G4 B3 G3 ; _ _ _ ; _ _ _ ; _ _ _ ; G4 C4 E3 ; _ _ _ ; _ _ _ ; _ _ _ ; "
           "A4 D4 F3 ; _ _ _ ; _ _ _ ; _ _ _ ; | G4 _ C3 ; _ _ _ ; _ _ _ ; _ _ _ ; _ C4 _ ; _ _ _ ; _ _ _ ; _ _ _ ;")
    with tempfile.TemporaryDirectory() as d:
        _export(src, tgt, os.path.join(d, 't6'))
        with zipfile.ZipFile(os.path.join(d, 't6.mxl')) as archive:
            xml = archive.read(next(n for n in archive.namelist() if 'META-INF' not in n)).decode('utf-8')
        with open(os.path.join(d, 't6.ly'), encoding='utf-8') as f:
            ly = f.read()
        events = midi.MidiFile()
        events.open(os.path.join(d, 't6.mid'))
        events.read()
        events.close()
        struck = [[event.pitch for event in track.events
                   if event.type == midi.ChannelVoiceMessages.NOTE_ON and event.velocity] for track in events.tracks]
        # music21 teilt den Ton beim Einlesen wieder am Taktstrich; ohne die Bögen ist es einer
        tenor = converter.parse(os.path.join(d, 't6.mid')).parts[2].stripTies().flatten().notes
        lengths = [(n.pitch.midi, float(n.quarterLength)) for n in tenor]
    assert xml.count('<tie type="start"') == 1 and xml.count('<tie type="stop"') == 1
    assert "d'4~ |" in ly, "der Tenor bindet sein d über den Taktstrich"
    assert [track for track in struck if track][2] == [60, 59, 60, 62, 60], "das d wird einmal angeschlagen"
    assert lengths == [(60, 1.0), (59, 1.0), (60, 1.0), (62, 2.0), (60, 1.0)], "und klingt zwei Viertel lang"


def test_export_pdf_with_lilypond():
    import shutil
    if shutil.which('lilypond') is None:
        raise SkipTest("LilyPond fehlt")
    src = "3/4 A:minor A4 _ _ _ B4 _ _ _ C5^ _ _ _"
    tgt = "E4 C4 A3 ; _ _ _ ; _ _ _ ; _ _ _ ; E4 B3 G#3 ; _ _ _ ; _ _ _ ; _ _ _ ; E4 C4 A3 ; _ _ _ ; _ _ _ ; _ _ _ ;"
    C.EXPORT_PDF = True
    try:
        with tempfile.TemporaryDirectory() as d:
            files = _export(src, tgt, os.path.join(d, 't4'))
            assert files[-1].endswith('.pdf') and os.path.getsize(files[-1]) > 1000
            from pathlib import Path
            from notation import lilypond_source, read_chorale, render_pdf
            timed = Path(d) / 'zeiten.ly'
            for voices in (_LINES_VOICES, []):
                timed.write_text(lilypond_source(read_chorale(_LINES_SOURCE, voices), 'T', tempo=80), encoding='utf-8')
                assert render_pdf(timed)
    finally:
        C.EXPORT_PDF = False


# ====== Klang: MP3 aus dem MIDI (audio.py) ======

def _midi_file(path, events, division=480):
    """Schreibt eine MIDI-Datei mit einer Spur aus (Ticks davor, Bytes des Ereignisses)."""
    def variable_length(value):
        out = [value & 0x7F]
        while value > 0x7F:
            value >>= 7
            out.insert(0, value & 0x7F | 0x80)
        return bytes(out)
    track = b''.join(variable_length(delta) + bytes(data) for delta, data in events)
    with open(path, 'wb') as f:
        f.write(b'MThd' + (6).to_bytes(4, 'big') + (0).to_bytes(2, 'big') + (1).to_bytes(2, 'big')
                + division.to_bytes(2, 'big') + b'MTrk' + len(track).to_bytes(4, 'big') + track)


def _mp3_file(path, frames, head=(0xFF, 0xFB, 0x90, 0x00), frame_bytes=417, tag_bytes=30):
    """Schreibt eine MP3-Datei aus leeren Frames (Standard: MPEG 1, 128 kbit/s,
    44,1 kHz, also 417 Bytes und 1152 Abtastwerte je Frame) hinter einem ID3-Kopf."""
    with open(path, 'wb') as f:
        f.write(b'ID3\x04\x00\x00' + bytes([0, 0, tag_bytes >> 7, tag_bytes & 0x7F]) + b'\xff' * tag_bytes)
        f.write((bytes(head) + bytes(frame_bytes - 4)) * frames)


def test_audio_midi_seconds():
    """Dauer eines MIDI bis zum letzten Ton: Tempowechsel zählen mit, das
    Spurende danach nicht; laufender Status und Ereignisse mit einem Datenbyte
    werden richtig überlesen."""
    from audio import midi_seconds
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'a.mid')
        _midi_file(path, [(0, [0xFF, 0x51, 0x03, 0x07, 0xA1, 0x20]),    # 120 Viertel je Minute
                          (0, [0xC0, 0x13]),                            # Programmwechsel: ein Datenbyte
                          (0, [0x90, 60, 90]), (0, [64, 90]),           # zweiter Ton mit laufendem Status
                          (960, [0xFF, 0x51, 0x03, 0x0F, 0x42, 0x40]),  # nach zwei Vierteln: 60 je Minute
                          (960, [0x80, 60, 0]), (0, [64, 0]),
                          (4800, [0xFF, 0x2F, 0x00])])
        assert abs(midi_seconds(path) - 3.0) < 1e-9                     # 2 Viertel zu 0,5 s + 2 Viertel zu 1 s
        # ohne Tempoangabe gilt das MIDI-Standardtempo von 120 Vierteln je Minute
        _midi_file(path, [(0, [0x90, 60, 90]), (480, [0x80, 60, 0]), (0, [0xFF, 0x2F, 0x00])])
        assert abs(midi_seconds(path) - 0.5) < 1e-9
        with open(path, 'wb') as f:
            f.write(b'RIFF....')
        try:
            midi_seconds(path)
            raise AssertionError("keine MIDI-Datei: erwartet ValueError")
        except ValueError:
            pass


def test_audio_reads_and_writes_midi():
    """Gelesen und wieder geschrieben ist es dieselbe Datei; als Anfang und Ende
    eines Tons zählen nur Noten."""
    from audio import is_note, read_midi, write_midi
    from notation import read_chorale, to_music21
    src, target = _excerpt_example()
    with tempfile.TemporaryDirectory() as tmp:
        path, copy = os.path.join(tmp, 'a.mid'), os.path.join(tmp, 'b.mid')
        to_music21(read_chorale(src, lower_voices(target))).write('midi', fp=path)
        division, tracks = read_midi(path)
        write_midi(copy, division, tracks)
        with open(path, 'rb') as a, open(copy, 'rb') as b:
            assert a.read() == b.read()

        # laufender Status und Töne, die mit Anschlag 0 enden: Das Ende bleibt eines
        _midi_file(path, [(0, [0x90, 60, 90]), (480, [60, 0]), (0, [64, 90]), (480, [0x80, 64, 0]),
                          (0, [0xFF, 0x2F, 0x00])])
        division, tracks = read_midi(path)
        assert tracks == [[(0, b'\x90\x3c\x5a'), (480, b'\x90\x3c\x00'), (480, b'\x90\x40\x5a'), (960, b'\x80\x40\x00'),
                           (960, b'\xff\x2f\x00')]]
        assert [is_note(event, on=True) for _, event in tracks[0]] == [True, False, True, False, False]
        assert [is_note(event, on=False) for _, event in tracks[0]] == [False, True, False, True, False]
        write_midi(copy, division, tracks)
        assert read_midi(copy) == (division, tracks)


def test_audio_mp3_seconds():
    """Dauer einer MP3-Datei aus ihren Frames, hinter dem ID3-Kopf gezählt."""
    from audio import mp3_seconds
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'a.mp3')
        _mp3_file(path, 100)
        assert abs(mp3_seconds(path) - 100 * 1152 / 44100) < 1e-9
        # MPEG 2, 64 kbit/s, 22,05 kHz: 576 Abtastwerte und 208 Bytes je Frame
        _mp3_file(path, 50, head=(0xFF, 0xF3, 0x80, 0x00), frame_bytes=208, tag_bytes=0)
        assert abs(mp3_seconds(path) - 50 * 576 / 22050) < 1e-9
        with open(path, 'wb') as f:
            f.write(bytes(1000))
        assert mp3_seconds(path) == 0.0


def test_audio_check_mp3():
    """Eine MP3-Datei, die kürzer ist als ihr MIDI oder viel länger, wird
    gemeldet; der Nachklang von MuseScore nicht."""
    from audio import check_mp3
    with tempfile.TemporaryDirectory() as tmp:
        midi_path, mp3_path = os.path.join(tmp, 'a.mid'), os.path.join(tmp, 'a.mp3')
        _midi_file(midi_path, [(0, [0x90, 60, 90]), (9600, [0x80, 60, 0]), (0, [0xFF, 0x2F, 0x00])])   # 10 s
        for seconds, expected in ((7.0, 'kürzer'), (9.9, None), (10.0, None), (12.8, None), (17.0, 'länger')):
            _mp3_file(mp3_path, round(seconds * 44100 / 1152))
            problem = check_mp3(mp3_path, midi_path)
            assert (problem is None) if expected is None else (expected in problem), (seconds, problem)


def test_export_mp3_with_musescore():
    """Der Export schreibt neben das MIDI eine MP3-Datei, die es ganz enthält."""
    from audio import check_mp3, midi_seconds, mp3_seconds, musescore_binary
    if musescore_binary() is None:
        raise SkipTest("MuseScore fehlt")
    src = "3/4 A:minor A4 _ _ _ B4 _ _ _ C5^ _ _ _"
    tgt = "E4 C4 A3 ; _ _ _ ; _ _ _ ; _ _ _ ; E4 B3 G#3 ; _ _ _ ; _ _ _ ; _ _ _ ; E4 C4 A3 ; _ _ _ ; _ _ _ ; _ _ _ ;"
    restore = _with_config(EXPORT_MP3=True)
    try:
        with tempfile.TemporaryDirectory() as d:
            files = _export(src, tgt, os.path.join(d, 't5'))
            mp3 = os.path.join(d, 't5.mp3')
            assert files[-1] == mp3 and os.path.getsize(mp3) > 1000
            assert abs(midi_seconds(os.path.join(d, 't5.mid')) - 1.5) < 1e-6       # drei Viertel bei 120 je Minute
            assert check_mp3(mp3, os.path.join(d, 't5.mid')) is None
            assert 1.5 <= mp3_seconds(mp3) < 7.5
    finally:
        restore()


def test_export_goes_on_without_musescore():
    """Fehlt MuseScore, schreibt der Export alles andere und sagt, was fehlt;
    das gilt auch für die Ausschnitte."""
    import contextlib
    import io
    import json

    import audio
    from excerpts import build
    src, target = _excerpt_example()
    binaries, audio.MUSESCORE_BINARIES = audio.MUSESCORE_BINARIES, ()
    restore = _with_config(EXPORT_MP3=True)
    try:
        assert audio.musescore_binary() is None and audio.render_mp3('gibt-es-nicht.mid') is None
        with tempfile.TemporaryDirectory() as tmp:
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                files = export_chorale(src, lower_voices(target), os.path.join(tmp, 't6'))
            assert [os.path.basename(path) for path in files] == ['t6.mid', 't6.mxl', 't6.ly']
            assert 'MuseScore ist nicht installiert' in said.getvalue()
            with open(os.path.join(tmp, 'eins.json'), 'w', encoding='utf-8') as f:
                json.dump({'meta': {'presets': ['ruhig']},
                           'chorales': [{'index': 1, 'src': src, 'bach': target, 'outs': [target]}]}, f)
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                written = build(os.path.join(tmp, 'p'), 1, 1, 2, [f"Modell X={tmp}/eins.json:ruhig"], pdf=False)
            assert not any(str(path).endswith('.mp3') for path in written)
            assert sum(str(path).endswith('.mid') for path in written) == 3
            assert 'MuseScore ist nicht installiert' in said.getvalue()
    finally:
        restore()
        audio.MUSESCORE_BINARIES = binaries


# ====== Notenbild (notation.py) ======

def test_notation_split_duration():
    from notation import split_duration
    assert split_duration(0, 16) == [16] and split_duration(0, 12) == [12]
    assert split_duration(0, 6) == [6] and split_duration(0, 5) == [4, 1]
    assert split_duration(4, 8) == [8]            # Halbe auf Schlag 2
    assert split_duration(2, 6) == [2, 4]         # erst bis zum Schlag auffüllen
    assert split_duration(2, 4) == [4]            # Viertel-Synkope Achtel-Viertel-Achtel
    assert split_duration(6, 4) == [2, 2]         # ... aber nicht über die Taktmitte
    assert split_duration(2, 4, rest=True) == [2, 2]
    assert split_duration(1, 3) == [1, 2] and split_duration(3, 1) == [1]
    for pos in range(16):
        for length in range(1, 33):
            assert sum(split_duration(pos, length)) == length


def test_notation_read_chorale():
    """Taktart-/Tonart-Token werden gefiltert, der Auftakt bleibt ein kurzer
    Takt, Töne über den Taktstrich werden geteilt und übergebunden, die Fermate
    gilt allen Stimmen, Schlusspausen entfallen."""
    from notation import has_pickup, read_chorale
    src = "4/4 G:major D5 _ _ _ | G5 _ _ _ _ _ _ _ F#5 _ _ _ G5^ _ _ _ | R _ _ _"
    alto = "B4 _ _ _ B4 _ _ _ _ _ _ _ A4 _ _ _ B4 _ R _ R _ _ _".split()
    tenor = "G4 _ _ _ _ _ _ _ D4 _ _ _ _ _ _ _ D4 _ _ _ R _ _ _".split()
    bass = "G3 _ _ _ G3 _ _ _ _ _ _ _ D3 _ _ _ G3 _ _ _ R _ _ _".split()
    chorale = read_chorale(src, [alto, tenor, bass])
    assert chorale['meter'] == (4, 4) and chorale['signature'] == 1 and chorale['mode'] == 'major'
    assert chorale['bars'] == [4, 16] and has_pickup(chorale)      # der Pausentakt am Ende entfällt
    soprano, alto_bars, tenor_bars, _ = chorale['voices']
    assert soprano[0] == [(74, 4, False, False)]
    assert soprano[1] == [(79, 8, False, False), (78, 4, False, False), (79, 4, False, True)]
    # Tenor: G4 über den Taktstrich (4 + 4, gebunden)
    assert tenor_bars[0] == [(67, 4, True, False)] and tenor_bars[1][0] == (67, 4, False, False)
    # Alt endet früher mit einer Pause: Schlusston bis zum gemeinsamen Ende verlängert, mit Fermate
    assert alto_bars[1][-1] == (71, 4, False, True)
    assert all(piece[0] is not None for voice in chorale['voices'] for bar in voice for piece in bar)


def test_notation_chords():
    from notation import read_chorale
    # G-Dur | G/h (Sextakkord), dann Quartvorhalt vor D (g-fis im Alt): zählt als D
    src = "4/4 G:major D5 _ _ _ | D5 _ _ _ D5 _ _ _ D5 _ _ _ D5 _ _ _"
    alto = "B4 _ _ _ G4 _ _ _ G4 _ F#4 _ B4 _ _ _ B4 _ _ _".split()
    tenor = "G4 _ _ _ D4 _ _ _ A3 _ _ _ D4 _ _ _ G4 _ _ _".split()
    bass = "G3 _ _ _ B3 _ _ _ D3 _ _ _ G3 _ _ _ G3 _ _ _".split()
    chords = read_chorale(src, [alto, tenor, bass])['chords']
    assert chords[0] == [(4, (7, 'Dur', 7))]
    assert chords[1] == [(4, (7, 'Dur', 11)), (4, (2, 'Dur', 2)), (4, (7, 'Dur', 7)), (4, None)]


def test_notation_lilypond_source():
    from notation import lilypond_source, ly_pitch, read_chorale
    assert ly_pitch(60, 0) == "c'" and ly_pitch(59, 0) == 'h' and ly_pitch(58, 0) == 'b'
    assert ly_pitch(66, 1) == "fis'" and ly_pitch(63, -3) == "es'" and ly_pitch(68, -4) == "as'"
    assert ly_pitch(65, 3) == "eis'" and ly_pitch(36, 0) == 'c,' and ly_pitch(84, 0) == "c" + "'" * 3
    src = "3/4 E:minor B4 _ _ _ | E5 _ _ _ _ _ _ _ D#5 _ _ _ | E5^ _ _ _ _ _ _ _"
    alto = "G4 _ _ _ G4 _ _ _ _ _ _ _ F#4 _ _ _ G4 _ _ _ _ _ _ _".split()
    tenor = "E4 _ _ _ B3 _ _ _ _ _ _ _ B3 _ _ _ B3 _ _ _ _ _ _ _".split()
    bass = "E3 _ _ _ E3 _ _ _ _ _ _ _ B2 _ _ _ _ _ _ _ E3 _ _ _".split()
    source = lilypond_source(read_chorale(src, [alto, tenor, bass]), 'Test')
    assert '\\key e \\minor \\time 3/4' in source
    assert "\\partial 16*4 h'4 |" in source                 # Auftakt
    assert "e''2 dis''4 |" in source                        # dis, nicht es
    assert "e''2^\\fermata \\bar" in source                 # unvollständiger Schlusstakt, Fermate
    assert 'h,4~ |\n  h,4 e4_\\fermata' in source           # Bass über den Taktstrich gebunden
    assert 'e4:m' in source and '\\germanChords' in source
    four = lilypond_source(read_chorale(src, [alto, tenor, bass]), 'Test', staves=4)
    assert 'instrumentName = "Tenor"' in four and '"treble_8"' in four
    # Kopf: ohne Angaben nur der Titel; BWV-Nummer und Verfasser des Satzes kommen dazu, wenn sie bekannt sind
    assert 'title = "Test"' in source and 'subtitle' not in source and 'composer' not in source
    headed = lilypond_source(read_chorale(src, [alto, tenor, bass]), 'Ach "Gott"', subtitle='BWV 26.6',
                             composer='Satz: Johann Sebastian Bach')
    assert 'title = "Ach Gott"' in headed and 'subtitle = "BWV 26.6"' in headed
    assert 'composer = "Satz: Johann Sebastian Bach"' in headed
    assert headed.split('}', 1)[1] == source.split('}', 1)[1], "nur der Kopf ändert sich"


# Zwei Zeilen mit Auftakt in C-Dur: Die erste schließt mit V–I vor dem Auftakt
# der zweiten (dort steht das Wiederholungszeichen mitten im Takt), die zweite
# mit ii6–V. Der Tenor hält sein g über das Wiederholungszeichen hinweg.
_LINES_SOURCE = "4/4 C:major G4 _ _ _ | C5 _ _ _ B4 _ _ _ C5^ _ _ _ D5 _ _ _ | E5 _ _ _ D5 _ _ _ D5^ _ _ _ _ _ _ _"
_LINES_VOICES = [
    "E4 _ _ _ F4 _ _ _ D4 _ _ _ E4 _ _ _ G4 _ _ _ G4 _ _ _ A4 _ _ _ B4 _ _ _ _ _ _ _".split(),
    "C4 _ _ _ A3 _ _ _ G3 _ _ _ _ _ _ _ _ _ _ _ C4 _ _ _ D4 _ _ _ D4 _ _ _ _ _ _ _".split(),
    "C3 _ _ _ F3 _ _ _ G2 _ _ _ C3 _ _ _ B2 _ _ _ C3 _ _ _ F3 _ _ _ G3 _ _ _ _ _ _ _".split(),
]
_LINES_TEXT = ["1._Nun dan- ket Gott, und _ sin- get.", "Er hat uns lieb"]


def test_notation_lyrics_and_repeats():
    """Liedtext und Wiederholungen aus dem Verzeichnis der Choräle: je Einsatz
    des Soprans eine Silbe, das Wiederholungszeichen hinter dem letzten Ton
    des wiederholten Teils, auch mitten im Takt."""
    from notation import lilypond_source, read_chorale
    plain = read_chorale(_LINES_SOURCE, _LINES_VOICES)
    assert plain['lyrics'] == [] and plain['repeats'] == {'start': set(), 'end': set()}
    assert plain['onsets'] == [0, 4, 8, 12, 16, 20, 24, 28] and plain['fermatas'] == [(12, 4), (28, 8)]
    assert plain['tonic'] == 0

    chorale = read_chorale(_LINES_SOURCE, _LINES_VOICES, _LINES_TEXT, [[0, 3]])
    assert chorale['lyrics'] == [['1._Nun', 'dan-', 'ket', 'Gott,', 'und', '_', 'sin-', 'get.'],
                                 ['Er', 'hat', 'uns', 'lieb']]
    assert chorale['repeats'] == {'start': set(), 'end': {16}}, "am Anfang des Stücks steht kein Zeichen"
    assert chorale['voices'] == plain['voices'] and chorale['chords'] == plain['chords']

    restore = _with_config(EXPORT_ANALYSIS=False)
    try:
        source = lilypond_source(chorale, 'Test')
        bare = lilypond_source(plain, 'Test')
    finally:
        restore()
    assert 'c\'\'4 h\'4 c\'\'4^\\fermata \\bar ":|." d\'\'4 |' in source      # mitten im Takt, vor dem Auftakt
    assert source.count('\\bar ":|."') == 1 and 'a4 g2. |' in source, "nur der Sopran trägt das Zeichen"
    # Leerzeichen in der Silbe, Trennstrich im Wort, Linie und Leerstelle unter dem Ton ohne Silbe
    assert 'textA = \\lyricmode {\n  "1. Nun" "dan" -- "ket" "Gott," "und" __ _ "sin" -- "get."\n}' in source
    assert 'textB = \\lyricmode {\n  "Er" "hat" "uns" "lieb"\n}' in source
    assert '\\new Voice = "sopran" { \\voiceOne \\sopran }' in source
    lyrics = source.index('\\new Lyrics \\lyricsto "sopran" \\textA')
    assert source.index('\\voiceTwo \\alt') < lyrics < source.index('\\lyricsto "sopran" \\textB') \
        < source.index('\\clef bass'), "der Text steht zwischen den Systemen"
    assert 'stufen' not in source and 'Stufen in' not in source, "ohne config.EXPORT_ANALYSIS keine Analyse"
    # ohne Text und Wiederholung: das Notenbild wie bisher
    assert 'Lyrics' not in bare and 'lyricmode' not in bare and ':|.' not in bare
    assert '\\new Voice { \\voiceOne \\sopran }' in bare

    # beide Zeichen an einer Stelle, das letzte am Ende des Stücks
    both = lilypond_source(read_chorale(_LINES_SOURCE, _LINES_VOICES, None, [[0, 3], [4, 7]]), 'Test')
    assert 'c\'\'4^\\fermata \\bar ":|.|:" d\'\'4 |' in both and 'd\'\'2^\\fermata \\bar ":|."' in both
    second = lilypond_source(read_chorale(_LINES_SOURCE, _LINES_VOICES, None, [[4, 7]]), 'Test', staves=4)
    assert '\\bar ".|:" d\'\'4 |' in second and '\\global \\sopran' in second
    four = lilypond_source(chorale, 'Test', staves=4)
    assert '\\clef treble \\global \\new Voice = "sopran" { \\sopran }' in four
    assert four.index('\\lyricsto "sopran" \\textB') < four.index('instrumentName = "Alt"')
    # eine Textzeile, die länger ist als die Melodie, wird gekürzt; eine leere entfällt; unsinnige Wiederholungen auch
    odd = read_chorale(_LINES_SOURCE, _LINES_VOICES, ["a b c d e f g h i j", "_ _ _", ""], [[5, 99], [3, 2]])
    assert odd['lyrics'] == [list('abcdefgh')] and odd['repeats'] == {'start': set(), 'end': set()}


def test_notation_times_and_bar_numbers():
    """Mit einem Tempo steht über jeder Zeile, wann sie in der Klangdatei beginnt, auch wenn Fermaten halten, und an
    jedem Takt seine Nummer. Ohne Tempo bleibt das Notenbild, wie es war."""
    from notation import lilypond_source, line_starts, read_chorale
    chorale = read_chorale(_LINES_SOURCE, _LINES_VOICES)
    assert line_starts(chorale) == [0, 16]
    plain = lilypond_source(chorale, 'Test')
    for hold, time in ((1, '0:04'), (2, '0:05')):       # vier Viertel bei 60, das vierte unter einer Fermate
        restore = _with_config(FERMATA_HOLD=hold)
        try:
            source = lilypond_source(chorale, 'Test', tempo=60)
        finally:
            restore()
        assert ('zeiten = \\lyricmode {\n  \\markup \\bold "0:00"4\n'
                f'  \\skip 4 \\skip 4 \\skip 4 \\markup \\bold "{time}"4\n  \\skip 4 \\skip 4 \\skip 2\n}}') in source
        assert source.index('\\zeiten\n') < source.index('\\new ChordNames') and 'BarNumber.stencil' in source
    assert 'zeiten' not in plain and 'BarNumber' not in plain
    # Eine Pause nach der Fermate: Die Zeile beginnt mit ihrem ersten Ton
    paused = read_chorale("4/4 C:major C5 _ _ _ B4 _ _ _ C5^ _ _ _ R _ _ _ | D5 _ _ _ C5^ _ _ _", [])
    assert line_starts(paused) == [0, 16]
    assert '\\new Lyrics' in lilypond_source(paused, 'Test', tempo=80)


def _repeated_quarters(notes):
    """Eine Melodie aus Vierteln, etwa 'C | [ D E ! r': | ist ein Taktstrich, r eine Pause; ein wiederholter Teil endet
    vor ! und beginnt hinter [, dem letzten ! oder am Anfang -> (Quelle, Wiederholungen)."""
    tokens, spans, onsets, first = ['4/4', 'C:major'], [], 0, 0
    for name in notes.split():
        if name == '|':
            tokens.append('|')
        elif name == '!':
            spans.append([first, onsets - 1])
            first = onsets
        elif name == '[':
            first = onsets
        else:
            tokens += ['R' if name == 'r' else f'{name}5', '_', '_', '_']
            onsets += name != 'r'
    return ' '.join(tokens), spans


def _written_tones(chorale):
    """Je Stimme [[Beginn, Länge, MIDI]], was im Notenbild steht; übergebundene Stücke zählen zusammen."""
    out = []
    for voice in chorale['voices']:
        step, tones, held = 0, [], False
        for midi, length, tied, _ in (piece for bar in voice for piece in bar):
            if held:
                tones[-1][1] += length
            elif midi is not None:
                tones.append([step, length, midi])
            step, held = step + length, tied
        out.append(tones)
    return out


def test_repeats_order_of_parts():
    """Nach jedem Zeichen am Ende geht es zum Anfang des wiederholten Teils zurück. Vor und nach dem Rücksprung stehen
    zusammen ganze Takte, und danach entscheidet sich, ob eine Pause am Rand zum Teil gehört."""
    from notation import played_parts, read_chorale
    cases = {
        'C D E F | G A B C': [(0, 32)],
        'C | D E F G | A B C ! D | E F G': [(0, 32), (0, 48)],
        # Die Pause hinter dem Zeichen gilt erst beim zweiten Mal, denn nach dreien folgt der Auftakt ...
        'C | D E F G | A B C ! r | D E F G': [(0, 32), (0, 52)],
        # ... oder schon beim ersten, weil sonst ein Schlag fehlte
        'C | D E F G | A B ! r C | D E F G': [(0, 32), (0, 52)],
        # Das Stück beginnt mit einer Pause: Sie gehört dazu, wo der Teil mit einem ganzen Takt endet, sonst nicht
        'r C D E | F G A B ! | C D E F': [(0, 32), (0, 48)],
        'r r r C | D E F G | A B C ! D | E F G': [(0, 44), (12, 60)],
        # Zwei Teile hintereinander, der zweite bis zum Schluss; einer in der Mitte, einmal hinter einer Pause
        'C D E F ! | G A B C !': [(0, 16), (0, 32), (16, 32)],
        'C D E F | [ G A B C ! | D E F G': [(0, 32), (16, 48)],
        'C D E F | r [ G A B | C D E F ! | G A B C': [(0, 48), (16, 64)],
        # Geht es nicht auf, gelten die Zeichen
        'C D E F | G A ! B C | D E F G': [(0, 24), (0, 48)],
    }
    for notes, expected in cases.items():
        source, spans = _repeated_quarters(notes)
        assert played_parts(read_chorale(source, [], None, spans)) == expected, notes
    # In einem anderen Takt zählt dessen Länge
    source, spans = _repeated_quarters('C | D E F G | A B C D | ' + '[ E F G | A B C | D E F | G A B ! | C D E')
    chorale = read_chorale(source, [], None, spans)
    assert [meter for _, meter in chorale['meters']] == [(4, 4), (3, 4)]
    assert played_parts(chorale) == [(0, 84), (36, 96)]


def test_repeats_written_out():
    """Das Notenbild für den Klang enthält jeden Ton jedes Durchgangs. Was über den Rücksprung klänge, endet dort und
    setzt beim zweiten Mal neu ein; Fermaten, Taktarten und Einsätze rücken mit."""
    from data_prep import _originals
    from notation import played_out, played_parts, read_chorale
    plain = read_chorale(_LINES_SOURCE, _LINES_VOICES)
    assert _written_tones(played_out(plain)) == _written_tones(plain) and played_out(plain)['bars'] == plain['bars']

    chorale = read_chorale(_LINES_SOURCE, _LINES_VOICES, None, [[0, 3]])
    out = played_out(chorale)
    assert played_parts(chorale) == [(0, 16), (0, 36)] and out['bars'] == [4, 12, 4, 16, 16]
    assert len(_written_tones(out)[0]) == 4 + 8
    tenor = _written_tones(out)[2]          # g, gehalten über das Zeichen: vor dem Rücksprung zwei Viertel, danach drei
    assert [tone[:2] for tone in tenor[:6]] == [[0, 4], [4, 4], [8, 8], [16, 4], [20, 4], [24, 12]]
    assert out['fermatas'] == [(12, 4), (28, 4), (44, 8)]
    assert out['onsets'] == [0, 4, 8, 12] + [16 + step for step in chorale['onsets']]
    assert not any('^' in str(voice) for voice in out['voices']) and 'lyrics' not in out

    # Ein Teil, in dem der Takt wechselt: Beim zweiten Mal beginnt er wieder mit dem ersten
    source, spans = _repeated_quarters('C D E F | G A B | C D E | F G A ! | B C D | E F G')
    both = played_out(read_chorale(source, [], None, spans))
    assert both['meters'] == [(0, (4, 4)), (1, (3, 4)), (4, (4, 4)), (5, (3, 4))] and sum(both['bars']) == 2 * 52 + 24

    # An den Chorälen: jeder Ton eines Durchgangs, am Rand abgeschnitten
    repeated = [(source, target, entry) for source, target, entry in _originals(C.RAW_DATA_FILE)
                if entry.get('repeats')]
    assert len(repeated) > 100
    for source, target, entry in repeated[::6]:
        chorale = read_chorale(source, lower_voices(target), None, entry['repeats'])
        expected, at = [[] for _ in chorale['voices']], 0
        for begin, stop in played_parts(chorale):
            for tones, voice in zip(expected, _written_tones(chorale)):
                tones += [[max(step, begin) - begin + at, min(step + length, stop) - max(step, begin), midi]
                          for step, length, midi in voice if step < stop and step + length > begin]
            at += stop - begin
        assert _written_tones(played_out(chorale)) == expected, entry['title']


def test_export_plays_repeats():
    """Auf Wunsch klingt der wiederholte Teil in der MIDI-Datei zweimal, mit den Fermaten beider Durchgänge. In den Noten
    ändert sich nichts, und ohne die Zeichen in den Noten (EXPORT_LYRICS) klingt er trotzdem."""
    from audio import midi_seconds
    from notation import export_chorale
    spans = [[0, 3]]                # vier von neun Vierteln, bei 120 je Minute: 4,5 und 6,5 Sekunden

    def written(name, repeats=spans, **options):
        path = os.path.join(tmp, name)
        export_chorale(_LINES_SOURCE, _LINES_VOICES, path, 'Test', repeats=repeats, **options)
        return midi_seconds(f'{path}.mid'), Path(f'{path}.ly').read_text(encoding='utf-8')
    with tempfile.TemporaryDirectory() as tmp:
        once, score = written('einmal')
        assert once == 4.5 and '\\bar ":|."' in score
        assert written('zweimal', play_repeats=True) == (6.5, score)
        assert written('ohne', repeats=None, play_repeats=True)[0] == 4.5
        for values, options, seconds in (({'PLAY_REPEATS': True}, {}, 6.5), ({'PLAY_REPEATS': True}, {'play_repeats': False}, 4.5),
                                         ({'FERMATA_HOLD': 2}, {'play_repeats': True}, 8.0)):
            restore = _with_config(**values)
            try:
                assert written('schalter', **options) == (seconds, score)
            finally:
                restore()
        restore = _with_config(EXPORT_LYRICS=False)
        try:
            seconds, bare = written('nur-noten', play_repeats=True)
        finally:
            restore()
        assert seconds == 6.5 and '\\bar ":|."' not in bare


def test_repeats_switched_on_by_the_command_lines():
    import chorale_harmonizer
    import compose
    from audio import midi_seconds
    from gui import melody_from_state, melody_text
    args = chorale_harmonizer.parse_args(['--play-repeats', '--set', 'HOLD_BIAS=0.5'])
    assert chorale_harmonizer.overrides_of(args) == {'HOLD_BIAS': 0.5, 'PLAY_REPEATS': True}
    assert chorale_harmonizer.overrides_of(chorale_harmonizer.parse_args([])) == {}
    with tempfile.TemporaryDirectory() as tmp:
        path, seconds = Path(tmp, 'kurz.txt'), []
        path.write_text(melody_text(melody_from_state(_gui_state())), encoding='utf-8')
        for played in (None, True):
            compose.write_scores(path, 'herausragend', played)
            seconds.append(midi_seconds(path.with_suffix('.mid')))
        assert seconds == [5.5, 8.0]            # der wiederholte Teil hat fünf Viertel
        try:
            compose.main(['--key', 'G:major', '--play-repeats', '--output-dir', tmp])
            raise AssertionError("--play-repeats ohne --scores wurde hingenommen")
        except SystemExit as error:
            assert str(error) == '--play-repeats gehört zu --scores.'


def test_notation_analysis_rows():
    """Stufen unter dem Bass und Schlussformeln an den Fermaten im Notenbild
    (config.EXPORT_ANALYSIS), mit der Tonart davor und einer Legende."""
    from notation import _ly_numeral, lilypond_source, read_chorale
    chorale = read_chorale(_LINES_SOURCE, _LINES_VOICES, _LINES_TEXT, [[0, 3]])
    source = lilypond_source(chorale, 'Test')
    assert ('stufen = \\lyricmode {\n  "I"4\n  "IV"4 "V"4 "I"4 \\markup \\concat { "V" \\super "6" }4\n'
            '  "I"4 \\markup \\concat { "ii" \\super "6" }4 "V"4 \\skip 4\n}') in source
    assert ('schluesse = \\lyricmode {\n  \\skip 4\n  \\skip 4 \\skip 4 \\markup \\italic "GS"4 \\skip 4\n'
            '  \\skip 4 \\skip 4 \\markup \\italic "HS"4 \\skip 4\n}') in source
    below = source[source.index('\\voiceTwo \\bass'):]
    assert 'instrumentName = "C-Dur:"' in below and below.index('\\stufen') < below.index('\\schluesse')
    assert below.rstrip().endswith('"Stufen in C-Dur: Kleinbuchstaben heißen Mollterz, die Ziffern sind die des '
                                   'Generalbasses. GS Ganzschluss, HS Halbschluss. Der Satz schließt auf V (G-Dur; '
                                   'mixolydisch gelesen ist g der Grundton), nicht auf dem Grundton der Tonart."')

    assert _ly_numeral(('V', '', '')) == '"V"'
    assert _ly_numeral(('vii', 'o', '6')) == '\\markup \\concat { "vii" \\super "°6" }'
    assert '\\column { "6" "5" }' in _ly_numeral(('ii', 'ø', '65')) and '\\super "ø"' in _ly_numeral(('ii', 'ø', '65'))
    assert _ly_numeral(('bII', '', '6')).startswith('\\markup \\concat { \\raise #0.6 \\fontsize #-3 \\flat "II"')
    assert '\\sharp "vii"' in _ly_numeral(('#vii', 'o', '7'))

    # ohne Tonart-Token keine Stufen, ohne Unterstimmen keine Klänge
    keyless = lilypond_source(read_chorale(_LINES_SOURCE.replace('C:major ', ''), _LINES_VOICES), 'Test')
    melody = lilypond_source(read_chorale(_LINES_SOURCE, []), 'Test')
    assert 'stufen' not in keyless and 'stufen' not in melody and 'Stufen in' not in melody


def test_notation_musicxml_annotations():
    """MusicXML trägt Text, Wiederholungszeichen, Stufen und Schlussformeln;
    das Wiederholungszeichen mitten im Takt teilt ihn. Das Notenbild für die
    MIDI-Datei bleibt, wie es war."""
    from music21 import bar, expressions
    from notation import read_chorale, to_music21
    chorale = read_chorale(_LINES_SOURCE, _LINES_VOICES, _LINES_TEXT, [[0, 3]])

    sounding = to_music21(chorale, 'Test')
    for part in sounding.parts:
        assert [m.number for m in part.getElementsByClass('Measure')] == [0, 1, 2]
        assert not any(n.lyrics for n in part.recurse().getElementsByClass('Note'))
        assert not part.recurse().getElementsByClass(expressions.TextExpression)
        assert not any(isinstance(m.rightBarline, bar.Repeat) for m in part.getElementsByClass('Measure'))

    score = to_music21(chorale, 'Test', chords=True, annotations=True)
    soprano, _, tenor, bass = score.parts
    for part in score.parts:
        measures = list(part.getElementsByClass('Measure'))
        assert [m.number for m in measures] == [0, 1, 1, 2], "der Takt mit dem Zeichen ist geteilt"
        assert [float(m.highestTime) for m in measures] == [1.0, 3.0, 1.0, 4.0]
        assert isinstance(measures[1].rightBarline, bar.Repeat) and measures[1].rightBarline.direction == 'end'
        assert not isinstance(measures[2].rightBarline, bar.Repeat)
        assert sum(float(n.quarterLength) for n in part.recurse().notesAndRests) == 9.0
    sung = [[(lyric.number, lyric.text, lyric.syllabic) for lyric in n.lyrics]
            for n in soprano.recurse().getElementsByClass('Note')]
    assert sung[0] == [(1, '1. Nun', 'single'), (2, 'Er', 'single')]
    assert sung[1] == [(1, 'dan', 'begin'), (2, 'hat', 'single')] and sung[2][0] == (1, 'ket', 'end')
    assert sung[4] == [(1, 'und', 'single')] and sung[5] == [] and sung[6] == [(1, 'sin', 'begin')]
    assert sung[7] == [(1, 'get.', 'end')]
    # das g des Tenors klingt über das Zeichen: geteilt und übergebunden
    held = [(n.nameWithOctave, float(n.quarterLength), n.tie.type if n.tie else None)
            for n in tenor.recurse().getElementsByClass('Note')]
    assert held[2:4] == [('G3', 2.0, 'start'), ('G3', 1.0, 'stop')]
    words = [(m.number, float(e.offset), e.content) for m in bass.getElementsByClass('Measure')
             for e in m.getElementsByClass(expressions.TextExpression)]
    assert words == [(0, 0.0, 'I'), (1, 0.0, 'IV'), (1, 1.0, 'V'), (1, 2.0, 'I  GS'), (1, 0.0, 'V6'),
                     (2, 0.0, 'I'), (2, 1.0, 'ii6'), (2, 2.0, 'V  HS')]
    assert not any(part.recurse().getElementsByClass(expressions.TextExpression) for part in (soprano, tenor))
    assert len(soprano.recurse().getElementsByClass('ChordSymbol')) == 8, "die Akkordbezeichnungen bleiben"

    restore = _with_config(EXPORT_ANALYSIS=False)
    try:
        quiet = to_music21(chorale, 'Test', annotations=True)
    finally:
        restore()
    assert not quiet.recurse().getElementsByClass(expressions.TextExpression)
    assert any(n.lyrics for n in quiet.parts[0].recurse().getElementsByClass('Note'))


def test_notation_musicxml_reads_back():
    """Auftakt, geteilter Takt und kurzer Schlusstakt stehen in der
    MusicXML-Datei ohne Füllpausen, die Fermaten über den Noten, und
    melody_input liest aus ihr die Melodie zurück, aus der sie entstand."""
    from melody_input import melody_source, read_melody
    from notation import read_chorale, to_music21
    # das Wiederholungszeichen steht nach dem dritten Viertel von Takt 1, der letzte Takt hat drei Viertel
    source = "4/4 C:major G4 _ _ _ | C5 _ _ _ D5 _ _ _ E5^ _ _ _ D5 _ _ _ | C5 _ _ _ B4 _ _ _ C5^ _ _ _"
    voices = [[pitch] + ['_'] * 31 for pitch in ('E4', 'G3', 'C3')]
    score = to_music21(read_chorale(source, voices, None, [[0, 3]]), 'Test', chords=True, annotations=True)
    for part in score.parts:
        assert [(m.paddingLeft, float(m.highestTime), m.paddingRight) for m in part.getElementsByClass('Measure')] == \
            [(3.0, 1.0, 0.0), (0.0, 3.0, 1.0), (3.0, 1.0, 0.0), (0.0, 3.0, 1.0)]
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'satz.musicxml')
        score.write('musicxml', fp=path)
        with open(path, encoding='utf-8') as f:
            text = f.read()
        assert '<rest' not in text and '<forward' not in text
        # zwei im Sopran, am Schluss auch in den anderen drei Stimmen
        assert re.findall('<fermata.*?>', text) == ['<fermata type="upright" />'] * 5
        melody = read_melody(path)
    assert melody_source(melody, (0, 'major')) == source and melody.repeats == [[0, 3]]
    assert not any('unsichtbar' in message for message in melody.notes)


def test_notation_meter_changes():
    """Die Quelle nennt nur eine Taktart; Wechsel folgen aus den Taktlängen und
    stehen in LilyPond, MusicXML und im Notenbild der Oberfläche. Einzelne
    unregelmäßige Takte bleiben, was sie sind."""
    from gui import score_view
    from melody_input import melody_source, read_melody
    from music21 import meter
    from notation import bar_meters, lilypond_source, read_chorale, to_music21
    common, triple = (4, 4), (3, 4)
    assert bar_meters([4, 16, 16, 12], common) == [(0, common)]
    assert bar_meters([4, 16, 12, 4, 16, 28, 4, 16], common) == [(0, common)]                   # wie Riemenschneider 184
    assert bar_meters([4, 16, 16, 12, 12, 12, 16, 16, 16, 12], common) == [(0, common), (3, triple), (6, common)]
    assert bar_meters([16, 16, 4, 12, 12, 12], common) == [(0, common), (2, triple)]            # kurzer Takt: Auftakt
    assert bar_meters([4, 12, 12, 12], common) == [(0, triple)]
    assert bar_meters([10, 10, 10], common) == [(0, (5, 8))] and bar_meters([], common) == [(0, common)]

    half, quarter = "{} _ _ _ _ _ _ _", "{} _ _ _"
    three = ' | '.join(f"{half.format(a)} {quarter.format(b)}" for a, b in (('E5', 'D5'), ('C5', 'B4'), ('D5', 'D5')))
    # der Wechsel wie bei Riemenschneider 280: der erste Takt der neuen Taktart ist ein Auftakt
    source = (f"4/4 C:major {half.format('C5')} {half.format('D5^')} | {quarter.format('G4')} | {three} | "
              f"{half.format('C5^')} _ _ _ _")
    chorale = read_chorale(source, [[pitch] + ['_'] * 67 for pitch in ('E4', 'G3', 'C3')])
    assert chorale['bars'] == [16, 4, 12, 12, 12, 12] and chorale['meters'] == [(0, common), (1, triple)]
    text = lilypond_source(chorale, 'Test')
    assert text.count('\\time 4/4') == 1 and text.count("\\time 3/4 \\partial 16*4 ") == 4, "je Stimme ein Wechsel"
    assert 'measureLength' not in text
    assert score_view(chorale)['meters'] == [(0, common), (1, triple)]

    score = to_music21(chorale, 'Test', annotations=True)
    for part in score.parts:
        measures = list(part.getElementsByClass('Measure'))
        assert [m.timeSignature.ratioString if m.timeSignature else None for m in measures] == \
            ['4/4', '3/4', None, None, None, None]
        assert [(m.paddingLeft, m.paddingRight) for m in measures] == [(0, 0), (2, 0)] + 4 * [(0, 0)]
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'wechsel.musicxml')
        score.write('musicxml', fp=path)
        assert melody_source(read_melody(path), (0, 'major')) == source


def test_notation_lilypond_comparison():
    """Mehrere Fassungen in einem Notenbild: eigene Variablennamen je Fassung,
    ihr Name vor der Gruppe, Taktnummern wie im ganzen Satz, Querformat. Der
    einfache Export bleibt, wie er war."""
    from notation import lilypond_comparison, lilypond_source, read_chorale
    src = "4/4 C:major G4 _ _ _ | C5 _ _ _ D5 _ _ _ E5^ _ _ _ _ _ _ _"
    alto = "E4 _ _ _ E4 _ _ _ G4 _ _ _ G4 _ _ _ _ _ _ _".split()
    tenor = "C4 _ _ _ G3 _ _ _ B3 _ _ _ C4 _ _ _ _ _ _ _".split()
    bass = "C3 _ _ _ C3 _ _ _ G2 _ _ _ C3 _ _ _ _ _ _ _".split()
    chorale = read_chorale(src, [alto, tenor, bass])
    book = lilypond_comparison([('Bach', chorale), ('Fassung "A"', chorale)], 'Vergleich', first_bar=5)
    # ein einziges Notenbild: Nur so stehen die Schläge der Fassungen untereinander
    assert book.count('\\score {') == 1 and book.count('\\version') == 1
    for name in ('sopranA = {', 'bassA = {', 'globalA = {', 'sopranB = {', 'akkordeB = \\chordmode {'):
        assert name in book, name
    assert '\\new Voice { \\voiceOne \\sopranB }' in book and '\\clef bass \\globalB' in book
    assert book.count('\\new ChoirStaff \\with {') == 2 and book.count('\\new ChordNames') == 2
    assert 'instrumentName = "Bach" shortInstrumentName = "Bach"' in book
    assert 'instrumentName = "Fassung A"' in book                          # Anführungszeichen entfallen
    assert '"Sopran"' not in book and 'Instrument_name_engraver' in book   # Name der Fassung statt der Stimmennamen
    assert book.count('\\set Score.currentBarNumber = #5 \\bar ""') == 2 and 'BarNumber.stencil' in book
    assert 'a4landscape' in book and 'subtitle' not in book
    assert 'a4landscape' not in lilypond_comparison([(str(n), chorale) for n in range(5)])   # fünf Fassungen: Hochformat
    assert 'subtitle = "Zeile 1 bis 2"' in lilypond_comparison([('Bach', chorale)], 'Vergleich', subtitle='Zeile 1 bis 2')
    assert 'currentBarNumber' not in lilypond_comparison([('Bach', chorale)])
    longer = read_chorale(src + " | C5 _ _ _", [voice + [note, '_', '_', '_']
                                                for voice, note in ((alto, 'E4'), (tenor, 'G3'), (bass, 'C3'))])
    try:
        lilypond_comparison([('Bach', chorale), ('B', longer)])
        assert False, "verschiedene Taktfolgen gehören nicht in ein Notenbild"
    except ValueError:
        pass
    single = lilypond_source(chorale, 'Test')
    assert 'global = {' in single and 'sopran = {' in single and '\\layout { indent = 18\\mm }' in single
    assert 'instrumentName = \\markup \\center-column { "Sopran" "Alt" }' in single
    assert 'currentBarNumber' not in single and 'landscape' not in single and 'shortInstrumentName' not in single


# ====== Hörproben: Ausschnitte in mehreren Fassungen (excerpts.py) ======

def _excerpt_example():
    """Kleiner Satz mit Auftakt und zwei Zeilen: Die zweite beginnt mitten im
    Takt, und der Bass hält seinen Ton über die Zeilengrenze."""
    src = "4/4 C:major G4 _ _ _ | C5 _ _ _ D5 _ _ _ E5^ _ _ _ F5 _ _ _ | G5 _ _ _ _ _ _ _ E5^ _ _ _ _ _ _ _"
    soprano = [t for t in src.split()[2:] if t != '|']
    alto = "E4 _ _ _ E4 _ _ _ G4 _ _ _ G4 _ _ _ A4 _ _ _ B4 _ _ _ _ _ _ _ G4 _ _ _ _ _ _ _".split()
    tenor = "C4 _ _ _ G3 _ _ _ B3 _ _ _ C4 _ _ _ C4 _ _ _ D4 _ _ _ _ _ _ _ C4 _ _ _ _ _ _ _".split()
    bass = "C3 _ _ _ C3 _ _ _ G2 _ _ _ C3 _ _ _ _ _ _ _ G2 _ _ _ _ _ _ _ C3 _ _ _ _ _ _ _".split()
    assert len(soprano) == len(alto) == len(tenor) == len(bass) == 36
    groups = []
    for step, column in enumerate(zip(soprano, alto, tenor, bass)):
        if step in (4, 20):
            groups.append('|')
        groups.append(' '.join(column) + ' ;')
    return src, ' '.join(groups)


def test_excerpts_cut():
    """Zeilen finden, ausschneiden, Takte zählen wie im ganzen Satz."""
    from excerpts import bar_numbers, cut, join_for_playback, lower_voices, phrases
    from notation import has_pickup, read_chorale
    src, target = _excerpt_example()
    assert phrases(src) == [(0, 16), (16, 36)]
    numbers = bar_numbers(src)
    assert (numbers[0], numbers[4], numbers[19], numbers[20]) == (0, 1, 1, 2)       # der Auftakt ist Takt 0
    assert bar_numbers("4/4 C:major C5 _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ | D5 _ _ _")[0] == 1   # ohne Auftakt

    first_src, first_target, first_bar = cut(src, target, 0, 16)
    assert first_src == "4/4 C:major G4 _ _ _ | C5 _ _ _ D5 _ _ _ E5^ _ _ _" and first_bar == 1
    assert first_target.split()[:11] == "G4 E4 C4 C3 ; _ _ _ _ ; _".split()
    assert first_target.split().count('|') == 1 and first_target.split().count(';') == 16

    # zweite Zeile: beginnt auf dem vierten Schlag von Takt 1, also Auftakt zu
    # Takt 2; der Bass klingt herüber und setzt am Schnitt neu ein
    second_src, second_target, second_bar = cut(src, target, 16, 36)
    assert second_src == "4/4 C:major F5 _ _ _ | G5 _ _ _ _ _ _ _ E5^ _ _ _ _ _ _ _" and second_bar == 2
    assert second_target.split()[:5] == ['F5', 'A4', 'C4', 'C3', ';']
    chorale = read_chorale(second_src, lower_voices(second_target))
    assert chorale['bars'] == [4, 16] and has_pickup(chorale)
    assert chorale['voices'][3][0] == [(48, 4, False, False)]
    # auf einem Taktstrich begonnen: kein Auftakt, die Nummer ist die des Takts
    assert cut(src, target, 20, 36)[2] == 2 and cut(src, target, 4, 36)[2] == 1
    for bad in ((16, 16), (-1, 4), (0, 99)):
        try:
            cut(src, target, *bad)
        except ValueError:
            continue
        assert False, f"Ausschnitt {bad} hätte scheitern müssen"

    # nach einem Taktwechsel: Der Ausschnitt nennt die Taktart, die dort gilt, und ein voller Takt ist kein Auftakt
    bar = "G4 _ _ _ _ _ _ _ _ _ _ _"
    changing = f"4/4 C:major {bar} _ _ _ _ | {bar} | {bar} | {bar} | {bar}"
    held = ' '.join(tok if tok == '|' else f"{tok} _ _ _ ;" for tok in changing.split()[2:])
    late_src, _, late_bar = cut(changing, held, 28, 52)
    assert late_src == f"3/4 C:major {bar} | {bar}" and late_bar == 3
    assert cut(changing, held, 0, 28)[0] == f"4/4 C:major {bar} _ _ _ _ | {bar}"

    # zum Abspielen: zwei Fassungen hintereinander, dazwischen ein Takt Pause
    joined_src, joined_target = join_for_playback(second_src, [second_target, second_target])
    steps = [t for t in joined_src.split()[2:] if t != '|']
    assert len(steps) == 20 + 16 + 20 and steps[20:36] == ['R'] + ['_'] * 15
    assert read_chorale(joined_src, lower_voices(joined_target))['bars'] == [4, 16, 16, 4, 16]


def test_excerpts_build_blind():
    """Hörprobe schreiben (ohne LilyPond): Dateien, ausgeloste Namen und ihre
    Auflösung, Tempo, kein Überschreiben ohne Auftrag."""
    import json

    from music21 import midi

    from excerpts import build
    src, target = _excerpt_example()
    other = target.replace('F5 A4 C4', 'F5 F4 C4')
    assert other != target

    def read_midi(path):
        mf = midi.MidiFile()
        mf.open(path)
        mf.read()
        mf.close()
        tempo = next(e for e in mf.tracks[0].events if e.type == midi.MetaEvents.SET_TEMPO)
        notes = sum(1 for e in mf.tracks[1].events
                    if e.type == midi.ChannelVoiceMessages.NOTE_ON and e.velocity)
        return round(60e6 / int.from_bytes(tempo.data, 'big')), notes

    with tempfile.TemporaryDirectory() as tmp:
        for name, outs in (('eins', [target, other]), ('zwei', [other])):
            with open(os.path.join(tmp, name + '.json'), 'w', encoding='utf-8') as f:
                json.dump({'meta': {'presets': ['ruhig', 'bewegt'][:len(outs)]},
                           'chorales': [{'index': 1, 'src': src, 'bach': target, 'outs': outs}]}, f)
        specs = [f"Modell X={tmp}/eins.json:bewegt", f"Modell Y={tmp}/zwei.json:0"]
        prefix = os.path.join(tmp, 'proben', 'p1')
        build(prefix, 1, 2, 2, specs, blind=3, tempo=90, pdf=False)
        for path in ('p1.ly', 'p1.mid', 'einzeln/p1-1-Bach.mid', 'einzeln/p1-2-A.mid',
                     'einzeln/p1-3-B.mid', 'aufloesung/p1.txt'):
            assert os.path.exists(os.path.join(tmp, 'proben', path)), path
        source = open(prefix + '.ly', encoding='utf-8').read()
        assert all(f'instrumentName = "{label}"' in source for label in ('Bach', 'A', 'B'))
        assert 'Modell' not in source and 'Zeile 2 (Takt 2 bis 2 mit Auftakt)' in source
        key = open(os.path.join(tmp, 'proben', 'aufloesung', 'p1.txt'), encoding='utf-8').read()
        assert 'Reihenfolge in PDF und MIDI: Bach, A, B' in key
        assert ('A = Modell X' in key and 'B = Modell Y' in key) or ('A = Modell Y' in key and 'B = Modell X' in key)
        assert 'Fassung bewegt' in key and 'Schlägen derselbe Akkordgrundton wie bei Bach' in key
        # Sopran: drei Töne je Fassung, drei Fassungen hintereinander
        assert read_midi(prefix + '.mid') == (90, 9)
        assert read_midi(os.path.join(tmp, 'proben', 'einzeln', 'p1-2-A.mid')) == (90, 3)

        try:
            build(prefix, 1, 2, 2, specs, blind=3, pdf=False)
            assert False, "vorhandene Dateien dürfen nicht stillschweigend überschrieben werden"
        except FileExistsError:
            pass
        build(prefix, 1, 2, 2, specs, blind=3, tempo=90, pdf=False, overwrite=True)   # dieselbe Auslosung
        assert open(os.path.join(tmp, 'proben', 'aufloesung', 'p1.txt'), encoding='utf-8').read() == key

        build(os.path.join(tmp, 'proben', 'p2'), 1, 1, 2, specs, pdf=False)           # offen, beide Zeilen
        source = open(os.path.join(tmp, 'proben', 'p2.ly'), encoding='utf-8').read()
        assert 'instrumentName = "Modell X"' in source and 'Zeile 1 bis 2 (Takt 1 bis 2 mit Auftakt)' in source
        assert 'title = "Choral 1, Zeile 1 bis 2' in source, "ohne Titel in der Messdatei bleibt die Überschrift, wie sie war"
        assert 'subtitle' not in source

        # nennt die Messdatei den Choral, steht sein Titel über den Noten
        with open(os.path.join(tmp, 'drei.json'), 'w', encoding='utf-8') as f:
            json.dump({'meta': {'presets': ['ruhig']},
                       'chorales': [{'index': 1, 'src': src, 'bach': target, 'outs': [other],
                                     'title': 'Nun danket alle Gott', 'bwv': '386', 'riemenschneider': 32}]}, f)
        build(os.path.join(tmp, 'proben', 'p4'), 1, 2, 2, [f"Modell Z={tmp}/drei.json:ruhig"], pdf=False)
        source = open(os.path.join(tmp, 'proben', 'p4.ly'), encoding='utf-8').read()
        assert 'title = "Choral 1: Nun danket alle Gott (BWV 386)"' in source
        assert 'subtitle = "Zeile 2 (Takt 2 bis 2 mit Auftakt)"' in source, "die Stelle steht unter dem Titel"
        key = open(os.path.join(tmp, 'proben', 'aufloesung', 'p4.txt'), encoding='utf-8').read()
        assert key.startswith('Choral 1: Nun danket alle Gott (BWV 386), Zeile 2 (Takt 2 bis 2 mit Auftakt)\n')
        for bad in (dict(first_phrase=3, last_phrase=3), dict(first_phrase=2, last_phrase=1)):
            try:
                build(os.path.join(tmp, 'proben', 'p3'), 1, specs=specs, pdf=False, **bad)
            except ValueError:
                continue
            assert False, f"Zeilen {bad} gibt es nicht"

        # Dieselbe Melodie mit anderem Tonart-Token (geschätzte gegen gemessene Tonart) lässt sich
        # vergleichen, und es gilt das Token der ersten Datei; eine andere Melodie nicht.
        for name, source in (('modal', src.replace('C:major', 'G:mixolydian')),
                             ('fremd', src.replace('G5 _ _ _ _ _ _ _', 'A5 _ _ _ _ _ _ _'))):
            assert source != src
            with open(os.path.join(tmp, name + '.json'), 'w', encoding='utf-8') as f:
                json.dump({'meta': {'presets': ['ruhig']},
                           'chorales': [{'index': 1, 'src': source, 'bach': target, 'outs': [other]}]}, f)
        mixed = [f"Modell X={tmp}/eins.json:bewegt", f"Modell M={tmp}/modal.json:ruhig"]
        build(os.path.join(tmp, 'proben', 'p5'), 1, 2, 2, mixed, pdf=False)
        assert read_midi(os.path.join(tmp, 'proben', 'p5.mid')) == (80, 9)
        first = open(os.path.join(tmp, 'proben', 'p5.ly'), encoding='utf-8').read()
        build(os.path.join(tmp, 'proben', 'p6'), 1, 2, 2, mixed[::-1], pdf=False)
        swapped = open(os.path.join(tmp, 'proben', 'p6.ly'), encoding='utf-8').read()
        assert '\\key c \\major' in first and '\\key c \\major' in swapped, "G-mixolydisch liest sich in C-Dur"
        try:
            build(os.path.join(tmp, 'proben', 'p7'), 1, 2, 2, [specs[0], f"Modell F={tmp}/fremd.json:ruhig"], pdf=False)
            assert False, "verschiedene Melodien lassen sich nicht nebeneinanderstellen"
        except ValueError:
            pass


def test_excerpts_bach_file():
    """Bachs Satz lässt sich aus einer anderen Datendatei nehmen, wenn er dort
    gleich klingt: So hält seine Fassung einen übergebundenen Ton, den die
    Hauptdatendatei neu anschlägt. Ein anderer Satz derselben Melodie wird
    nicht genommen."""
    import json

    from music21 import midi

    from excerpts import bach_from_file, build
    src, target = _excerpt_example()
    groups = target.split(' ; ')
    assert groups[20].split()[-4:] == ['G5', 'B4', 'D4', 'G2'], "erster Schlag des zweiten Takts"
    restruck = ' ; '.join(groups[:20] + [groups[20].replace('D4', 'C4')] + groups[21:])
    tied = ' ; '.join(groups[:20] + [groups[20].replace('D4', '_')] + groups[21:])
    assert restruck != tied and restruck.split().count(';') == tied.split().count(';') == 36

    def struck(path):
        mf = midi.MidiFile()
        mf.open(path)
        mf.read()
        mf.close()
        return sum(1 for track in mf.tracks for e in track.events
                   if e.type == midi.ChannelVoiceMessages.NOTE_ON and e.velocity)

    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, 'eins.json'), 'w', encoding='utf-8') as f:
            json.dump({'meta': {'presets': ['ruhig']},
                       'chorales': [{'index': 1, 'src': src, 'bach': restruck, 'outs': [target]}]}, f)
        # die Datendatei: zuerst ein anderer Satz derselben Melodie, dann derselbe mit der Überbindung,
        # unter einem anderen Tonart-Token (geschätzte gegen gemessene Tonart)
        data = os.path.join(tmp, 'daten')
        with open(data, 'w', encoding='utf-8') as f:
            json.dump([[src, target], [src.replace('C:major', 'G:mixolydian'), tied]], f)
        assert bach_from_file(data, src, restruck) == tied
        specs = [f"Modell X={tmp}/eins.json:ruhig"]
        build(os.path.join(tmp, 'a', 'p'), 1, 1, 2, specs, pdf=False, mp3=False)
        build(os.path.join(tmp, 'b', 'p'), 1, 1, 2, specs, pdf=False, mp3=False, bach_file=data)
        plain, held = (os.path.join(tmp, folder, 'einzeln', 'p-1-Bach.mid') for folder in 'ab')
        assert struck(held) == struck(plain) - 1, "der Tenor hält sein c über den Taktstrich"
        assert struck(os.path.join(tmp, 'a', 'einzeln', 'p-2-Modell-X.mid')) == \
            struck(os.path.join(tmp, 'b', 'einzeln', 'p-2-Modell-X.mid')), "die Fassung des Modells bleibt"
        ly_plain, ly_held = (open(os.path.join(tmp, folder, 'p.ly'), encoding='utf-8').read() for folder in 'ab')
        assert "c'4~ |" in ly_held and "c'4~ |" not in ly_plain
        key = open(os.path.join(tmp, 'b', 'aufloesung', 'p.txt'), encoding='utf-8').read()
        assert f"Bachs Satz aus {data}" in key
        assert 'Bachs Satz aus' not in open(os.path.join(tmp, 'a', 'aufloesung', 'p.txt'), encoding='utf-8').read()

        with open(data, 'w', encoding='utf-8') as f:
            json.dump([[src, target]], f)
        try:
            build(os.path.join(tmp, 'c', 'p'), 1, 1, 2, specs, pdf=False, mp3=False, bach_file=data)
            assert False, "ein anderer Satz derselben Melodie darf nicht als Bachs Satz gelten"
        except ValueError:
            pass


def test_excerpts_pdf_with_lilypond():
    """Das gemeinsame Notenbild der Fassungen lässt sich setzen."""
    import json
    import shutil
    if shutil.which('lilypond') is None:
        raise SkipTest("LilyPond fehlt")
    from excerpts import build
    src, target = _excerpt_example()
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, 'eins.json'), 'w', encoding='utf-8') as f:
            json.dump({'meta': {'presets': ['ruhig']},
                       'chorales': [{'index': 1, 'src': src, 'bach': target, 'outs': [target]}]}, f)
        written = [str(path) for path in build(os.path.join(tmp, 'p'), 1, 1, 2, [f"Modell X={tmp}/eins.json:ruhig"])]
        pdf = os.path.join(tmp, 'p.pdf')
        assert pdf in written and os.path.getsize(pdf) > 1000


def test_excerpts_mp3_with_musescore():
    """Zur Hörprobe und zu jeder einzelnen Fassung gibt es eine MP3-Datei, so
    lang wie ihr MIDI; ohne --overwrite wird auch sie nicht überschrieben."""
    import json

    from audio import check_mp3, midi_seconds, musescore_binary
    from excerpts import build
    if musescore_binary() is None:
        raise SkipTest("MuseScore fehlt")
    src, target = _excerpt_example()
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, 'eins.json'), 'w', encoding='utf-8') as f:
            json.dump({'meta': {'presets': ['ruhig']},
                       'chorales': [{'index': 1, 'src': src, 'bach': target, 'outs': [target]}]}, f)
        spec = [f"Modell X={tmp}/eins.json:ruhig"]
        written = [str(path) for path in build(os.path.join(tmp, 'p'), 1, 2, 2, spec, tempo=120, pdf=False, mp3=True)]
        midis = [path for path in written if path.endswith('.mid')]
        assert sorted(os.path.relpath(path, tmp) for path in midis) == [
            'einzeln/p-1-Bach.mid', 'einzeln/p-2-Modell-X.mid', 'p.mid']
        for path in midis:
            mp3 = path[:-4] + '.mp3'
            assert mp3 in written and check_mp3(mp3, path) is None, path
        # Zeile 2: fünf Viertel bei 120 je Minute; beide Fassungen nacheinander sind mehr als doppelt so lang
        assert abs(midi_seconds(os.path.join(tmp, 'einzeln', 'p-1-Bach.mid')) - 2.5) < 1e-6
        assert midi_seconds(os.path.join(tmp, 'p.mid')) > 5.0
        os.remove(os.path.join(tmp, 'p.mid'))
        os.remove(os.path.join(tmp, 'p.ly'))
        try:
            build(os.path.join(tmp, 'p'), 1, 2, 2, spec, tempo=120, pdf=False, mp3=True)
            raise AssertionError("vorhandene MP3-Datei: erwartet FileExistsError")
        except FileExistsError as error:
            assert 'p.mp3' in str(error)


# ====== Tonart und Schreibweise (harmony.py) ======

def test_harmony_key_signature_and_spelling():
    from harmony import key_signature, name_to_midi, spell_midi
    assert key_signature(7, 'major') == 1 and key_signature(9, 'minor') == 0
    assert key_signature(10, 'major') == -2 and key_signature(6, 'minor') == 3  # B-Dur, fis-Moll
    # C-Dur/a-Moll: Leittöne der Nebenstufen als Kreuztöne, aber b statt ais
    assert [spell_midi(m, 0) for m in (61, 63, 66, 68, 70)] == ['C#4', 'D#4', 'F#4', 'G#4', 'B-4']
    # Es-Dur/c-Moll: es, as, des; der Leitton von c-Moll heißt h, der von f-Moll e
    assert [spell_midi(m, -3) for m in (63, 68, 61, 71, 64)] == ['E-4', 'A-4', 'D-4', 'B4', 'E4']
    # A-Dur/fis-Moll: eis als Leitton; Oktave des Stammtons bei his und ces
    assert spell_midi(65, 3) == 'E#4'
    assert spell_midi(60, 7) == 'B#3' and spell_midi(59, -7) == 'C-4'
    for signature in range(-7, 8):
        for midi in range(36, 85):
            assert name_to_midi(spell_midi(midi, signature)) == midi


def test_harmony_church_modes():
    """Das Tonart-Token kennt fünf Modi. parse_mode liest, was dasteht;
    parse_key gibt die Dur- oder Molltonart, in der Regeln, Stufen und
    Statistiken den Satz lesen (die tonale Lesart)."""
    from harmony import (CHURCH_MODES, MODES, key_name, key_pitch_classes, key_signature, key_token, parse_key,
                         parse_mode, tonal_key)
    assert parse_mode("4/4 F#:phrygian C#5") == (6, 'phrygian') and parse_key("4/4 F#:phrygian C#5") == (11, 'minor')
    assert parse_mode("3/4 G:mixolydian D5") == (7, 'mixolydian') and parse_key("3/4 G:mixolydian D5") == (0, 'major')
    assert parse_mode("4/4 D:dorian A4") == (2, 'dorian') and parse_key("4/4 D:dorian A4") == (2, 'minor')
    for source in ("4/4 G:major D5", "4/4 B-:minor F5", "4/4 D#:minor F#4"):     # Dur und Moll: wie bisher
        assert parse_mode(source) == parse_key(source)
    assert parse_key("4/4 C5 _") == parse_mode("4/4 C5 _") == (None, None)
    assert set(CHURCH_MODES) == set(MODES) - {'major', 'minor'}
    # Vorzeichnung: die der Durtonart mit demselben Tonvorrat
    assert key_signature(4, 'phrygian') == key_signature(7, 'mixolydian') == key_signature(2, 'dorian') == 0
    assert (key_signature(6, 'phrygian'), key_signature(0, 'mixolydian'), key_signature(4, 'dorian')) == (2, -1, 2)
    for final in range(12):
        # phrygisch und mixolydisch teilen Tonvorrat und Vorzeichnung mit ihrer tonalen Lesart
        for mode in ('phrygian', 'mixolydian'):
            assert key_signature(final, mode) == key_signature(*tonal_key(final, mode))
        for mode in MODES:
            assert parse_mode('4/4 ' + key_token(final, mode)) == (final, mode)
    # der Grundton heißt wie in der Vorzeichnung der Tonart, in Dur und Moll wie in den Datendateien seit je
    assert [key_token(pc, 'minor') for pc in (10, 3, 8, 1)] == ['B-:minor', 'D#:minor', 'G#:minor', 'C#:minor']
    assert [key_token(pc, 'major') for pc in (1, 3, 6, 8, 10)] == ['D-:major', 'E-:major', 'F#:major', 'A-:major',
                                                                    'B-:major']
    assert key_token(6, 'phrygian') == 'F#:phrygian' and key_token(10, 'dorian') == 'B-:dorian'
    assert key_name(6, 'phrygian') == 'fis-phrygisch' and key_name(7, 'mixolydian') == 'G-mixolydisch'
    assert key_name(2, 'dorian') == 'd-dorisch' and key_name(10, 'dorian') == 'b-dorisch'
    # Tonvorrat: die Leiter, bei Mollterz mit dem Leitton der tonalen Lesart
    assert key_pitch_classes(0, 'major') == {0, 2, 4, 5, 7, 9, 11} == key_pitch_classes(7, 'mixolydian')
    assert key_pitch_classes(9, 'minor') == {9, 11, 0, 2, 4, 5, 7, 8} == key_pitch_classes(4, 'phrygian')
    assert key_pitch_classes(2, 'dorian') == {2, 4, 5, 7, 9, 11, 0, 1}          # h statt b, Leitton cis


def test_model_source_reads_church_modes_tonally():
    """Der Encoder sieht eine Kirchentonart als ihre tonale Lesart mit einer
    Marke dahinter; Dur und Moll bleiben Zeichen für Zeichen gleich. Die Marke
    gehört zum Kopf: Schritte, Takte und Fermaten zählen wie zuvor."""
    from token_format import model_source
    major = "4/4 G:major D5 _ _ _ | G5^ _ _ _"
    assert model_source(major) == major
    assert model_source(major.replace('G:major', 'E:minor')) == major.replace('G:major', 'E:minor')
    church = "4/4 F#:phrygian C#5 _ | D5^ _"
    assert model_source(church) == "4/4 B:minor :phrygian C#5 _ | D5^ _"
    assert model_source("3/4 G:mixolydian D5 _") == "3/4 C:major :mixolydian D5 _"
    assert model_source("4/4 D:dorian A4 _") == "4/4 D:minor :dorian A4 _"
    assert model_source("4/4 A#:phrygian F5 _") == "4/4 D#:minor :phrygian F5 _", "eines der 24 Dur-/Moll-Tokens"
    assert model_source("4/4 C5 _") == "4/4 C5 _"
    assert source_steps(model_source(church)) == source_steps(church) == ['C#5', '_', 'D5^', '_']
    assert analyze_source(model_source(church)) == analyze_source(church)


def test_vocabulary_of_church_modes():
    """Das Vokabular entsteht aus dem, was der Encoder sieht: Eine
    Kirchentonart bringt nur ihre Marke mit, kein Token je Grundton. Dateien,
    die nur Dur und Moll kennen, ergeben dasselbe Vokabular wie bisher. Die
    Marke belegt keinen Schritt der Melodie."""
    import torch
    from music_tokenizer import MusicTokenizer
    setting = "C#5 F#4 A#3 F#3 ; _ _ _ _ ; | D5^ F#4 B3 B2 ; _ _ _ _ ;"
    plain_data = [("4/4 B:minor C#5 _ | D5^ _", setting), ("4/4 D:major C#5 _ | D5^ _", setting)]
    church_data = plain_data + [("4/4 F#:phrygian C#5 _ | D5^ _", setting), ("4/4 A:mixolydian C#5 _ | D5^ _", setting)]
    plain, church = MusicTokenizer(), MusicTokenizer()
    plain.build_vocab(plain_data, lookahead=0)
    church.build_vocab(church_data, lookahead=0)
    assert set(church.dict) - set(plain.dict) == {':phrygian', ':mixolydian'}
    ids = church.encode_source("4/4 F#:phrygian C#5 _ | D5^ _")
    assert church.unk_token_id not in ids and church.decode(ids) == "4/4 B:minor :phrygian C#5 _ | D5^ _"
    assert church.encode_source("4/4 D:major C#5 _ | D5^ _") == church.encode("4/4 D:major C#5 _ | D5^ _")
    assert church.unk_token_id in church.encode("4/4 F#:phrygian C#5 _ | D5^ _"), "das gespeicherte Token ist keine Eingabe"
    # ein Modell zu einer Datei ohne Kirchentonarten liest die tonale Lesart allein
    assert plain.encode_source("4/4 F#:phrygian C#5 _ | D5^ _") == plain.encode("4/4 B:minor C#5 _ | D5^ _")

    model = _tiny_aligned_model(church)
    marked = model.source_alignment(torch.tensor([ids]))
    tonal = model.source_alignment(torch.tensor([church.encode("4/4 B:minor C#5 _ | D5^ _")]))
    # [CLS] 4/4 B:minor :phrygian C#5 _ | D5^ _ [SEP]: die Melodie steht eine Stelle weiter hinten, sonst alles gleich
    assert marked['step_positions'][0, :4].tolist() == [4, 5, 7, 8] and int(marked['num_steps']) == 4
    assert tonal['step_positions'][0, :4].tolist() == [3, 4, 6, 7]
    for name in ('key_since_bar', 'key_until_bar', 'key_since_fermata', 'key_until_fermata'):
        assert marked[name][0, 3] == marked[name][0, 2], "die Marke zählt wie das Tonart-Token"
        assert marked[name][0, 4:].tolist() == tonal[name][0, 3:].tolist()


def test_harmony_triads_of_a_tone():
    """Die Dreiklänge, die an einem Schlusston zur Wahl stehen, und wie sie heißen."""
    from harmony import triad, triad_name, triads_with
    assert triad(9, 'm') == (9, 0, 4) and triad(10, 'M') == (10, 2, 5)
    assert sorted(triad_name(*chord) for chord in triads_with(0)) == ['As-Dur', 'C-Dur', 'F-Dur', 'a-Moll', 'c-Moll',
                                                                      'f-Moll']
    for tone in range(12):
        chords = triads_with(tone)
        assert len(set(chords)) == 6 and all(tone in triad(*chord) for chord in chords)
    assert triad_name(1, 'M', -1) == 'Des-Dur', "auch in F-Dur, wo der einzelne Ton cis heißt"
    assert [triad_name(6, 'M', signature) for signature in (None, 2, -5)] == ['Fis-Dur', 'Fis-Dur', 'Ges-Dur']
    assert [triad_name(3, 'm', signature) for signature in (None, 4, -5)] == ['dis-Moll', 'dis-Moll', 'es-Moll']


def test_harmony_augmented_second():
    from harmony import is_augmented_second
    # a-Moll: f-gis, d-Moll: b-cis, e-Moll: c-dis sind übermäßige Sekunden
    assert is_augmented_second(5, 0) and is_augmented_second(10, 0) and is_augmented_second(0, 0)
    # kleine Terzen der Tonart sind keine: a-c, e-g, d-f, h-d
    assert not any(is_augmented_second(pc, 0) for pc in (9, 4, 2, 11))


# ====== neue Satzregeln: Dissonanzbehandlung, Schluss, übermäßige Sekunde ======

def _rules(target, key=(0, 'major'), closing=True):
    """Regelnamen eines Satzes; closing=False lässt die Regeln für den
    Schlussklang weg (für Ausschnitte, die nicht als Schluss gemeint sind)."""
    return [name for _, name in rule_violation_events(target.split(), key)
            if closing or not name.startswith('schluss_')]


def test_rule_dissonance_leap_and_resolution():
    start = "C5 G4 E4 C3 ; _ _ _ _ ; "

    def _rules_inner(target):   # Ausschnitte: der Schlussklang ist hier nicht gemeint
        return _rules(target, closing=False)

    rest = " ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;"
    # Durchgang e-d-c im Tenor gegen liegende Stimmen: regelgerecht, kostet nichts
    assert _rules_inner(start + "_ _ D4 _ ; _ _ _ _ ; _ _ C4 _" + rest) == []
    # Tenor springt auf leichter Zeit in die Dissonanz (h gegen c'' und C): je liegender Stimme ein Ereignis
    leap = _rules_inner(start + "_ _ B3 _ ; _ _ _ _ ; _ _ C4 _" + rest)
    assert leap == ['dissonanz_angesprungen', 'dissonanz_angesprungen']
    # Dissonanz schrittweise erreicht, aber beide Töne springen ab: nicht aufgelöst
    unresolved = _rules_inner(start + "_ _ D4 _ ; _ _ _ _ ; E5 _ A4 _" + rest)
    assert 'dissonanz_unaufgeloest' in unresolved and 'dissonanz_angesprungen' not in unresolved
    # dasselbe auf dem Schlag zählt getrennt (eigene Rate bei Bach)
    strong = _rules_inner("C5 G4 E4 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; _ _ B3 _ ; _ _ _ _ ; _ _ C4 _ ; _ _ _ _ ;")
    assert strong == ['dissonanz_angesprungen_schlag', 'dissonanz_angesprungen_schlag']


def test_rule_suspension():
    """Vorhalt: Ein liegender Ton, gegen den auf dem Schlag eine Dissonanz
    einsetzt, geht schrittweise abwärts weiter, solange der Partner liegt."""
    name = 'vorhalt_unaufgeloest'
    hold = " ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;"

    def events(target):
        return _rules(target, closing=False)

    # Quartvorhalt g' über dem Bass D (Tenor a dazu): Auflösung nach fis'
    suspension = "D5 G4 B3 G3" + hold + " _ _ A3 D3 ; _ _ _ _ ; "
    assert name not in events(suspension + "_ F#4 _ _ ; _ _ _ _ ;")
    assert name in events(suspension + "_ D4 _ _ ; _ _ _ _ ;")        # abgesprungen
    assert name in events(suspension + "_ A4 _ _ ; _ _ _ _ ;")        # aufwärts verlassen
    # neu angeschlagen und dann aufgelöst: der Vorhalt wird nur wiederholt
    assert name not in events(suspension + "_ G4 _ _ ; _ F#4 _ _ ;")

    # Nur der Bass ist Partner (Quartsextklang). Geht er zuerst weiter, war
    # sein Ton der Durchgang, und der Alt ist frei.
    passing = "D5 G4 B3 G3" + hold + " _ _ _ D3 ; _ _ _ _ ; "
    assert name in events(passing + "_ D4 _ _ ; _ _ _ _ ;")
    assert name not in events(passing + "_ _ _ E3 ; _ _ _ _ ; _ E4 _ _ ; _ _ _ _ ;")

    # Der Sopran ist vorgegeben und zählt nicht; liegen bleiben kostet nichts
    assert name not in events("C5 G4 E4 C3" + hold + " _ _ _ D3 ; _ _ _ _ ; G5 _ _ _ ; _ _ _ _ ;")
    # Dissonanz, die erst auf der zweiten Achtel einsetzt: kein Vorhalt
    assert name not in events("D5 G4 B3 G3 ; _ _ _ _ ; _ _ _ D3 ; _ _ _ _ ; _ D4 _ _ ; _ _ _ _ ;")

    # Der Zustand wird mitkopiert (die Suche vervielfältigt Partikel)
    state = RuleState((0, 'major'))
    for i, group in enumerate(g.split() for g in (suspension.split(' ; ')[:6])):
        state.advance(group, i % 4 == 0, False)
    twin = state.copy()
    assert name in twin.advance("_ D4 _ _".split(), False, False, eighth=True)
    assert name not in state.advance("_ F#4 _ _".split(), False, False, eighth=True)


def test_rule_dissonance_chain():
    """Häufung: Schlag, zweite Achtel und nächster Schlag ohne Terzklang
    ('dissonanz_kette'); der Schlag vor einer Fermate samt seiner zweiten
    Achtel ohne Terzklang ('kadenz_unklar'). Ein einzelner dissonanter
    Schlagklang, der sich bis zur Achtel oder zum nächsten Schlag klärt,
    kostet nichts."""
    def events(target):
        return _rules(target, closing=False)

    hold = " ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; "
    blurred = "C5 G4 D4 C3"                         # c-d-g: kein Terzklang
    # zwei Schläge und die Achtel dazwischen (liegender Klang) ohne Terzklang
    assert 'dissonanz_kette' in events(blurred + hold + "_ _ _ B2" + hold)
    # auf der zweiten Achtel löst sich der Tenor nach e': die Kette reißt ab
    assert 'dissonanz_kette' not in events(blurred + " ; _ _ _ _ ; _ _ E4 _ ; _ _ _ _ ; _ _ D4 B2" + hold)
    # der nächste Schlag ist ein Dreiklang: ein gewöhnlicher langer Vorhalt
    assert 'dissonanz_kette' not in events(blurred + hold + "_ _ E4 _" + hold)
    # die Kette läuft weiter: jeder weitere Schlag ohne Terzklang zählt
    chain = events(blurred + hold + "_ _ _ B2" + hold + "_ _ _ A2" + hold)
    assert chain.count('dissonanz_kette') == 2
    # eine pausierende Stimme: kein vierstimmiger Klang, keine Kette
    assert 'dissonanz_kette' not in events("C5 G4 R C3" + hold + "_ _ _ B2" + hold)

    # Kadenz: Quartvorhalt über der Dominante, der bis zur Fermate liegen bleibt
    fermata = "C5^ G4 E4 C3" + hold
    assert 'kadenz_unklar' in events("D5 G4 C4 G2" + hold + fermata)
    # derselbe Vorhalt, auf der zweiten Achtel in die Terz aufgelöst
    assert 'kadenz_unklar' not in events("D5 G4 C4 G2 ; _ _ _ _ ; _ _ B3 _ ; _ _ _ _ ; " + fermata)
    # ohne Fermate ist es keine Kadenz
    assert 'kadenz_unklar' not in events("D5 G4 C4 G2" + hold + "C5 G4 E4 C3" + hold)

    # Der Zustand wird mitkopiert (die Suche vervielfältigt Partikel)
    state = RuleState((0, 'major'))
    state.advance(blurred.split(), True, False)
    state.advance("_ _ _ _".split(), False, False)
    state.advance("_ _ _ _".split(), False, False, eighth=True)
    state.advance("_ _ _ _".split(), False, False)
    twin = state.copy()
    assert 'dissonanz_kette' in twin.advance("_ _ _ B2".split(), True, False)
    assert 'dissonanz_kette' not in state.advance("_ _ E4 _".split(), True, False)


def test_rule_final_minor_third():
    closing = "A4 E4 {} A2 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;"
    assert _rules(closing.format('C4'), (9, 'minor')) == ['schluss_mollterz']
    assert _rules(closing.format('C#4'), (9, 'minor')) == []          # pikardische Terz
    assert 'schluss_mollterz' not in _rules(closing.format('E4'), (9, 'minor'))  # leerer Schluss ohne Terz
    # nur der Schluss zählt, nicht ein Mollklang mitten im Stück
    assert 'schluss_mollterz' not in _rules(closing.format('C4') + " " + closing.format('C#4'), (9, 'minor'))


def test_rule_final_chord_is_the_last_sounding_one():
    """Der Schluss wird an dem Klang gemessen, der am Ende liegt: Bewegt sich
    nach dem letzten Sopranton noch eine Unterstimme, zählt ihr Ziel."""
    hold = " ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;"
    assert _rules("C5 G4 E4 C3" + hold) == []                                   # vollständiger Dreiklang
    assert 'schluss_unvollstaendig' in _rules("C5 E4 C4 C3" + hold)             # nur Grundton und Terz
    assert 'schluss_unvollstaendig' in _rules("C5 G4 C4 C3" + hold)             # leere Quinte
    # Quartvorhalt, der sich in die Terz auflöst: regelgerechter Schluss
    assert _rules("C5 F4 G3 C3 ; _ _ _ _ ; _ E4 _ _ ; _ _ _ _ ;") == []
    # der Alt geht zum Leitton und bleibt dort: Septakkord am Schluss
    late = _rules("C5 G4 E4 C3 ; _ _ _ _ ; _ B4 _ _ ; _ _ _ _ ;")
    assert 'schluss_unvollstaendig' in late
    # Mollschluss, der mit der pikardischen Terz endet
    assert _rules("A4 E4 C4 A2 ; _ _ _ _ ; _ _ C#4 _ ; _ _ _ _ ;", (9, 'minor')) == []
    # die Bewertung zählt den Schluss getrennt von der letzten Gruppe
    weights = dict(RULE_WEIGHTS)
    try:
        RULE_WEIGHTS.update({name: 0.0 for name in RULE_WEIGHTS})
        RULE_WEIGHTS['schluss_unvollstaendig'] = 1.5
        assert rule_violation_score(("C5 E4 C4 C3" + hold).split(), (0, 'major')) == 1.5
    finally:
        RULE_WEIGHTS.update(weights)


def test_rule_final_chord_on_the_final():
    """schluss_nicht_grundton: Der Schlussklang steht in Grundstellung auf dem
    Grundton, den das Tonart-Token nennt. In einer Kirchentonart ist das die
    Finalis und nicht die Tonika der tonalen Lesart, nach der die übrigen
    Regeln rechnen."""
    from rules import feature_counts, rule_key

    def closing(target, key, final):
        return [name for _, name in rule_violation_events(target.split(), key, final)
                if name.startswith('schluss_')]

    assert rule_key("4/4 F#:phrygian F#4 _ _ _") == ((11, 'minor'), 6)
    assert rule_key("4/4 G:mixolydian G4 _ _ _") == ((0, 'major'), 7)
    assert rule_key("4/4 A:minor A4 _ _ _") == ((9, 'minor'), 9)
    assert rule_key("4/4 A4 _ _ _") == (None, None)

    hold = " ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;"
    key, final = rule_key("4/4 F#:phrygian F#4 _ _ _")
    on_final = "F#4 C#4 A#3 F#2" + hold           # Fis-Dur: die Finalis
    on_third = "F#4 D4 A3 D3" + hold              # D-Dur: die III. Stufe von h-Moll
    assert closing(on_final, key, final) == []
    assert closing(on_third, key, final) == ['schluss_nicht_grundton']
    assert closing(on_third, key, None) == [], "ohne Grundton wird der Schluss daran nicht gemessen"
    # die tonale Lesart allein genügt nicht: Gemessen an h-Moll schlösse Bachs Satz daneben
    assert closing(on_final, key, key[0]) == ['schluss_nicht_grundton']
    # die Finalis gehört auch in den Bass: Fis-Dur als Sextakkord ist kein Schluss auf dem Grundton
    assert closing("F#4 C#4 F#3 A#2" + hold, key, final) == ['schluss_nicht_grundton']
    # leere Quinte über der Finalis: unvollständig, aber auf dem Grundton
    assert closing("F#4 C#4 F#3 F#2" + hold, key, final) == ['schluss_unvollstaendig']
    # ein Klang ohne benennbaren Grundton steht auch nicht auf der Finalis
    assert closing("F#4 C#4 G#3 F#2" + hold, key, final) == ['schluss_unvollstaendig', 'schluss_nicht_grundton']
    # es zählt der Klang, der am Ende liegt
    assert closing("F#4 D4 A3 D3 ; _ _ _ _ ; _ C#4 A#3 F#2 ; _ _ _ _ ;", key, final) == []
    assert feature_counts(on_third.split(), key, final)['schluss_nicht_grundton'] == 1
    assert feature_counts(on_third.split(), key)['schluss_nicht_grundton'] == 0

    # die Suche fragt den liegenden Klang ab; eine Kopie des Zustands kennt den Grundton
    state = RuleState(key, final)
    state.advance(on_third.split()[:4], True, False, True)
    assert state.copy().closing_events() == ['schluss_nicht_grundton']

    # ohne Gewicht kostet der Schluss nichts (Modelle mit geschätzten Tonarten)
    assert RULE_WEIGHTS['schluss_nicht_grundton'] == 0.0
    weights = dict(RULE_WEIGHTS)
    try:
        RULE_WEIGHTS.update({name: 0.0 for name in RULE_WEIGHTS})
        assert rule_violation_score(on_third.split(), key, final) == 0.0
        RULE_WEIGHTS['schluss_nicht_grundton'] = 2.5
        assert rule_violation_score(on_third.split(), key, final) == 2.5
        assert rule_violation_score(on_final.split(), key, final) == 0.0
    finally:
        RULE_WEIGHTS.update(weights)


def test_cadence_feature():
    """kadenz_quintfall: der Grundton fällt in den Fermatenklang um eine
    Quinte. Verglichen wird mit dem letzten terzgeschichteten Klang davor;
    ein Vorhalt auf der Fermate zählt mit seiner Auflösung."""
    from rules import feature_counts

    def falls(target):
        return feature_counts(target.split(), (0, 'major'))['kadenz_quintfall']

    hold = " ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; "
    dominant = "D5 G4 B3 G2" + hold
    assert falls(dominant + "C5^ G4 E4 C3" + hold) == 1                 # V-I
    assert falls(dominant + "C5 G4 E4 C3" + hold) == 0                  # keine Fermate
    assert falls("C5 A4 F4 F3" + hold + "C5^ G4 E4 C3" + hold) == 0     # IV-I
    assert falls("A4 F4 D4 D3" + hold + "G4^ G4 D4 B2" + hold) == 1     # II-V (Halbschluss)
    # Vorhalt auf der Fermate (c-f-g), Auflösung in die Terz auf der zweiten Achtel
    assert falls(dominant + "C5^ F4 G3 C3 ; _ _ _ _ ; _ E4 _ _ ; _ _ _ _ ;") == 1
    # geht der Sopran weiter, bevor ein Akkord steht, zählt die Fermate nicht mehr
    assert falls(dominant + "C5^ F4 G3 C3" + hold + "D5 G4 B3 G2" + hold + "C5 G4 E4 C3" + hold) == 0
    # Durchgang vor der Fermate: der Septakkord auf der Dominante bleibt der Bezug
    assert falls("D5 G4 B3 G2 ; _ _ _ _ ; _ F4 _ _ ; _ _ _ _ ; C5^ E4 C4 C3" + hold) == 1


def test_rule_augmented_second_uses_key():
    # Alt f-gis in a-Moll: übermäßige Sekunde
    assert 'uebermaessige_sekunde' in _rules(
        "A4 F4 D4 D3 ; _ _ _ _ ; B4 G#4 E4 E3 ; _ _ _ _ ;", (9, 'minor'))
    # es-fis ('E-4'-'F#4') ist in g-Moll eine übermäßige Sekunde ...
    assert 'uebermaessige_sekunde' in _rules(
        "G4 E-4 C4 C3 ; _ _ _ _ ; A4 F#4 D4 D3 ; _ _ _ _ ;", (7, 'minor'))
    # ... dieselben Tonklassen sind in H-Dur dis-fis, eine kleine Terz. Die festen
    # Namen des Datensatzes zeigen in beiden Fällen benachbarte Stammtöne.
    assert 'uebermaessige_sekunde' not in _rules(
        "B4 E-4 B3 B2 ; _ _ _ _ ; B4 F#4 B3 B2 ; _ _ _ _ ;", (11, 'major'))


# ====== Partikel-Suche: Sampler-Bausteine ======

def _toy_harmonizer():
    import torch
    from generation import ChoraleHarmonizer
    from music_tokenizer import MusicTokenizer

    class Model:
        def forward(self, cache=None):
            return None

    tok = MusicTokenizer()
    tok.build_vocab([("C5 D5 F4 G4 A4 B4 G3 C3 ; _ |", "R")])
    ids = [tok.convert_tokens_to_ids(t) for t in ('_', 'F4', 'G4', 'A4', 'B4')]
    harmonizer = ChoraleHarmonizer(Model(), tok, [ids, ids, ids])
    return harmonizer, tok, harmonizer._tables(torch.device('cpu'))


def _with_config(**values):
    """Setzt config-Werte und gibt eine Funktion zum Zurücksetzen zurück."""
    old = {key: getattr(C, key) for key in values}
    for key, value in values.items():
        setattr(C, key, value)
    return lambda: [setattr(C, key, value) for key, value in old.items()]


def test_sampler_keeps_rhythm_and_sharpens_pitch():
    """Temperatur und Nucleus wirken nur auf die Tonhöhe: Die Haltewahrscheinlichkeit
    des Modells bleibt erhalten, und der Boden des Label-Smoothings wird entfernt."""
    import torch
    harmonizer, tok, tb = _toy_harmonizer()
    n = 20000
    probs = {'_': 0.90, 'G4': 0.07, 'A4': 0.029, 'B4': 0.001}
    logits = torch.full((n, len(tok)), -1e9)
    for name, p in probs.items():
        logits[:, tok.convert_tokens_to_ids(name)] = torch.log(torch.tensor(p))
    silent = torch.full((n, 4), -1, dtype=torch.long)
    restore = _with_config(SAMPLING_FLOOR=0.002, PITCH_TEMPERATURE=0.5, PITCH_TOP_P=1.0, HOLD_BIAS=0.0)
    try:
        torch.manual_seed(0)
        token = harmonizer._draw(logits, 1, silent, silent.clone(), [0], False, tb)
    finally:
        restore()
    share = {name: float((token == tok.convert_tokens_to_ids(name)).float().mean()) for name in probs}
    # ohne Boden: Halten 0,898 von 0,993 Restmasse
    assert abs(share['_'] - 0.898 / 0.993) < 0.01, share  # Rhythmus unverändert trotz Temperatur 0,5
    assert share['B4'] == 0.0, share                      # unter dem Boden: nie
    onset = share['G4'] + share['A4']
    assert abs(share['G4'] / onset - 0.068 ** 2 / (0.068 ** 2 + 0.027 ** 2)) < 0.03, share


def test_sampler_penalises_parallel_fifths():
    import torch
    harmonizer, tok, tb = _toy_harmonizer()
    n = 5000
    logits = torch.full((n, len(tok)), -1e9)
    for name in ('G4', 'B4'):
        logits[:, tok.convert_tokens_to_ids(name)] = 0.0
    before = torch.tensor([[72, 65, -1, -1]]).repeat(n, 1)   # Sopran c'', Alt f' (Quinte)
    cur = torch.tensor([[74, 65, -1, -1]]).repeat(n, 1)      # Sopran ist nach d'' gegangen

    def share_of_g(penalty):
        restore = _with_config(SAMPLING_FLOOR=0.0, PITCH_TEMPERATURE=1.0, PITCH_TOP_P=1.0,
                               PARALLEL_PENALTY=penalty, REPEAT_NOTE_PENALTY=0.0)
        try:
            torch.manual_seed(0)
            token = harmonizer._draw(logits, 1, before, cur.clone(), [0], True, tb)
        finally:
            restore()
        return float((token == tok.convert_tokens_to_ids('G4')).float().mean())

    assert abs(share_of_g(0.0) - 0.5) < 0.03       # ohne Strafe: g' (Quintparallele) und h' gleich oft
    assert share_of_g(6.0) < 0.02                  # mit Strafe praktisch nie


def test_systematic_resample_and_chord_label():
    import torch
    from particle_search import chord_label, systematic_resample
    picks = systematic_resample(torch.tensor([0.5, 0.25, 0.25, 0.0])).tolist()
    assert sorted(picks) == [0, 0, 1, 2]
    assert chord_label([72, 67, 64, 48]) == (0, 'M')
    assert chord_label([72, 67, 64, 52]) == (0, 'M')              # Sextakkord: dieselbe Kurzform
    assert chord_label([72, 69, 64, 45]) == (9, 'm')
    assert chord_label([72, 65, 62, 55]) is None                  # Vorhaltsklang: keine Kurzform
    assert chord_label([-1, -1, -1, -1]) is None


# ====== Partikel-Suche: Ende-zu-Ende mit einem Attrappen-Modell ======

class _FakeModel:
    """Zustandsloses Modell für die Suche: sagt in jedem Slot dieselbe
    Verteilung voraus (Token-ID -> Wahrscheinlichkeit)."""

    class Cache:
        def reorder_cache(self, index):  # noqa: ARG002
            pass

    def __init__(self, probs, size):
        import math
        import torch
        self.device = torch.device('cpu')
        self.logits = torch.full((size,), -1e9)
        for token_id, p in probs.items():
            self.logits[token_id] = math.log(p)

    def get_encoder(self):
        import torch
        from types import SimpleNamespace
        return lambda input_ids: SimpleNamespace(last_hidden_state=torch.zeros(1, input_ids.size(1), 1))

    def forward(self, encoder_outputs=None, decoder_input_ids=None, use_cache=True, cache=None):  # noqa: ARG002
        from types import SimpleNamespace
        n, k = decoder_input_ids.shape
        return SimpleNamespace(logits=self.logits.expand(n, k, -1), cache=cache or self.Cache())

    __call__ = forward


_SEARCH_SOURCE = "4/4 C:major C5 _ _ _ D5 _ _ _ E5 _ _ _ D5 _ _ _ | C5^ _ _ _"
_SEARCH_VOICES = (('_', 'E4', 'G4'), ('_', 'C4', 'D4'), ('_', 'C3', 'E3', 'G3', 'A3'))


def _search_harmonizer(voices=_SEARCH_VOICES):
    from generation import ChoraleHarmonizer
    from music_tokenizer import MusicTokenizer
    tok = MusicTokenizer()
    tok.build_vocab([(_SEARCH_SOURCE, "E4 G4 C4 D4 C3 E3 G3 A3 ; _ | R")])
    ids = [[tok.convert_tokens_to_ids(t) for t in names] for names in voices]
    probs = {tok.convert_tokens_to_ids('_'): 0.5}
    probs.update({i: 0.1 for voice in ids for i in voice[1:]})
    return ChoraleHarmonizer(_FakeModel(probs, len(tok)), tok, ids)


def test_search_output_format():
    """Die Sampling-Schleife liefert 'S A T B ;' je Sechzehntel mit dem
    vorgegebenen Sopran und den Taktstrichen der Quelle; an der Fermate
    setzen alle Stimmen ein. Das gilt für jede Stimmreihenfolge des Modells."""
    import torch
    harmonizer = _search_harmonizer()
    soprano = [t for t in _SEARCH_SOURCE.split()[2:] if t != '|']
    for order in ('SATB', 'SBAT'):
        restore = _with_config(VOICE_ORDER=order, SAMPLING_FLOOR=0.0)
        try:
            torch.manual_seed(0)
            outs, _ = harmonizer.sample(_SEARCH_SOURCE, 6, search=False)
        finally:
            restore()
        assert len(outs) == 6
        for out in outs:
            groups = target_groups(out)
            assert [g[0] for g in groups] == soprano
            assert out.split().index('|') == 16 * 5, "Taktstrich vor der 17. Gruppe"
            for g in groups:
                assert len(g) == 4
                for v in (1, 2, 3):           # Spalten bleiben A, T, B
                    assert g[v] in _SEARCH_VOICES[v - 1], (order, g)
            assert '_' not in groups[16][1:], "an der Fermate setzen alle Stimmen ein"
        assert len(set(outs)) > 1, "Rohproben sind unabhängig"


def test_lookahead_preview():
    """Vorschau-Format: An die Stelle jedes ';' tritt der Sopranton, der
    LOOKAHEAD_STEPS Sechzehntel nach dem nächsten Schritt klingt, mit
    Fermate, Pause und Schlussmarke; Länge, Taktstriche und Noten des Ziels
    bleiben, und ohne Vorschau ändert sich nichts."""
    from data_prep import add_lookahead, soprano_preview
    src = "4/4 C:major C5 _ D5 _ | E5^ _ R _"
    def near(steps):
        return [group[0] for group in soprano_preview(src, steps)]

    assert near(4) == ['>E5^', '>E5^', '>R', '>R', '>E', '>E', '>E', '>E', '>E']
    assert near(2) == ['>D5', '>D5', '>E5^', '>E5^', '>R', '>R', '>E', '>E', '>E']
    tgt = "C5 E4 G3 C3 ; _ _ _ _ ; D5 F4 _ B2 ; _ _ _ _ ; | E5^ G4 C4 C3 ; _ _ _ _ ; R R R R ; _ _ _ _ ;"
    assert add_lookahead(src, tgt, 0) == tgt
    out = add_lookahead(src, tgt, 4).split()
    assert len(out) == len(tgt.split())
    # das Trennzeichen hinter Gruppe k kündigt Schritt k+1+4 an
    assert [t for t in out if t.startswith('>')] == ['>E5^', '>R', '>R', '>E', '>E', '>E', '>E', '>E']
    assert [t for t in out if not t.startswith('>')] == [t for t in tgt.split() if t != ';']
    restore = _with_config(LOOKAHEAD_STEPS=2)
    try:
        assert add_lookahead(src, tgt).split()[4] == '>D5', "Voreinstellung aus config"
    finally:
        restore()
    # mehrere Vorschau-Weiten: je Gruppe ein Token mehr, nah vor fern
    for steps in ((2, 4), [2, 4]):          # run_info.json liefert eine Liste
        both = add_lookahead(src, tgt, steps).split()
        assert len(both) == len(tgt.split()) + 8
        assert both[:6] == ['C5', 'E4', 'G3', 'C3', '>D5', '>E5^']
        assert both[-2:] == ['>E', '>E']


def test_lookahead_vocabulary():
    """Die Vorschau-Tokens stehen hinter dem übrigen Vokabular: Alle anderen
    Tokens behalten ihre ID, ältere Modelle sehen dasselbe Vokabular wie
    bisher, und nur ';' bzw. die Vorschau-Tokens gelten als Trennzeichen."""
    from music_tokenizer import MusicTokenizer, is_separator
    data = [("4/4 C:major C5 _ D5^ _ | R _", "C5 E4 G3 C3 ; _ _ _ _ ; D5^ F4 A3 D3 ; _ _ _ _ ; | R R R R ; _ _ _ _ ;")]
    plain, preview = MusicTokenizer(), MusicTokenizer()
    plain.build_vocab(data, lookahead=0)
    preview.build_vocab(data, lookahead=4)
    assert all(preview.dict[t] == i for t, i in plain.dict.items())
    extra = sorted(set(preview.dict) - set(plain.dict))
    assert extra == ['>C5', '>D5^', '>E', '>R'], extra
    assert min(preview.dict[t] for t in extra) == len(plain)
    assert plain.separator_ids() == [plain.dict[';']]
    assert sorted(preview.separator_ids()) == sorted([preview.dict[';']] + [preview.dict[t] for t in extra])
    assert is_separator(';') and is_separator('>D5^') and not is_separator('D5^') and not is_separator('|')
    restore = _with_config(LOOKAHEAD_STEPS=4)
    try:
        default = MusicTokenizer()
        default.build_vocab(data)
        assert default.dict == preview.dict, "ohne Angabe gilt config.LOOKAHEAD_STEPS"
    finally:
        restore()


def test_search_feeds_lookahead_tokens():
    """Im Vorschau-Format bekommt der Decoder beim Erzeugen genau die Folge,
    die er im Training sieht: das Ziel mit Vorschau-Tokens statt ';'. Die
    Ausgabe behält ';'."""
    import torch
    from data_prep import add_lookahead, reorder_voices
    from generation import ChoraleHarmonizer
    from music_tokenizer import MusicTokenizer

    class Recorder(_FakeModel):
        def __init__(self, probs, size):
            super().__init__(probs, size)
            self.fed = []

        def forward(self, encoder_outputs=None, decoder_input_ids=None, use_cache=True, cache=None):
            self.fed.extend(decoder_input_ids[0].tolist())
            return super().forward(encoder_outputs, decoder_input_ids, use_cache, cache)

        __call__ = forward

    for steps, order in ((0, 'SATB'), (4, 'SATB'), (4, 'SBAT'), (8, 'SBAT'), ((4, 8), 'SBAT')):
        restore = _with_config(LOOKAHEAD_STEPS=steps, VOICE_ORDER=order, SAMPLING_FLOOR=0.0)
        try:
            tok = MusicTokenizer()
            tok.build_vocab([(_SEARCH_SOURCE, "E4 G4 C4 D4 C3 E3 G3 A3 ; _ | R")])
            ids = [[tok.convert_tokens_to_ids(t) for t in names] for names in _SEARCH_VOICES]
            probs = {tok.convert_tokens_to_ids('_'): 0.5}
            probs.update({i: 0.1 for voice in ids for i in voice[1:]})
            model = Recorder(probs, len(tok))
            torch.manual_seed(0)
            outs, _ = ChoraleHarmonizer(model, tok, ids).sample(_SEARCH_SOURCE, 1, search=False)
            out = outs[0]
            assert out.count(';') == 20 and '>' not in out, "die Ausgabe behält ';'"
            expected = [tok.cls_token_id] + tok.encode(add_lookahead(_SEARCH_SOURCE, reorder_voices(out)))[1:]
            assert tok.unk_token_id not in expected
            assert model.fed == expected[:len(model.fed)], (steps, order)
            assert len(model.fed) >= len(expected) - 5, "bis auf den Schluss wird alles gefüttert"
            fed_tokens = [tok.convert_ids_to_tokens(i) for i in model.fed]
            if steps == 4:      # das Trennzeichen vor Schritt s nennt den Sopran von Schritt s + 4
                previews = [t for t in fed_tokens if t.startswith('>')]
                assert previews[:4] == ['>D5', '>D5', '>D5', '>E5'], previews[:4]
                assert previews[11] == '>C5^', "ein Schlag vor der Fermate ist sie angekündigt"
                assert previews[-1] == '>E', "hinter dem Schluss"
            if steps == 0:
                assert ';' in fed_tokens and not any(t.startswith('>') for t in fed_tokens)
        finally:
            restore()


def _tiny_aligned_model(tok, separators_per_step=1, seed=0):
    """Kleines, untrainiertes T5 mit der Stellung in Takt und Zeile (aligned_model.py)."""
    import torch
    from transformers import T5Config
    from aligned_model import AlignedT5, configure_alignment
    torch.manual_seed(seed)
    config = T5Config(vocab_size=len(tok), d_model=32, d_ff=64, d_kv=8, num_layers=2, num_decoder_layers=2,
                      num_heads=4, dropout_rate=0.0, decoder_start_token_id=tok.cls_token_id,
                      pad_token_id=tok.pad_token_id, eos_token_id=tok.sep_token_id, align_metric=True)
    model = configure_alignment(AlignedT5(config), tok, separators_per_step).eval()
    with torch.no_grad():   # die Tabellen beginnen bei null; kräftige Werte, damit
        for table in list(model.metric_encoder) + list(model.metric_decoder):   # ein Fehler in der Zuordnung sicher auffällt
            table.weight.normal_(0.0, 1.0)
    return model


def test_aligned_model_starts_as_plain_t5():
    """Ein neues Modell mit der Stellung in Takt und Zeile rechnet anfangs
    exakt wie das gewöhnliche T5 mit demselben Seed (die neuen Tabellen
    beginnen bei null). Im ersten Versuch blieben nachträglich eingehängte
    Module bei Streuung 1; das Modell lernte damit nichts."""
    import torch
    from transformers import T5Config
    from aligned_model import AlignedT5, configure_alignment
    from music_tokenizer import MusicTokenizer
    tok = MusicTokenizer()
    tok.build_vocab([(_SEARCH_SOURCE, "E4 G4 C4 D4 C3 E3 G3 A3 ; _ | R")], lookahead=0)
    settings = dict(vocab_size=len(tok), d_model=64, d_ff=128, d_kv=16, num_layers=2, num_decoder_layers=2,
                    num_heads=4, dropout_rate=0.0, decoder_start_token_id=tok.cls_token_id,
                    pad_token_id=tok.pad_token_id, eos_token_id=tok.sep_token_id)
    # Vergleichsmodell: dieselbe Klasse ohne die Zusätze. (Eine Unterklasse zieht
    # in transformers die Einbettung mit anderen Zufallszahlen als die Basisklasse.)
    torch.manual_seed(3)
    plain = AlignedT5(T5Config(**settings)).eval()
    torch.manual_seed(3)
    aligned = configure_alignment(AlignedT5(T5Config(**settings, align_metric=True)), tok).eval()
    assert aligned.align_metric and not plain.align_metric
    tables = list(aligned.metric_encoder) + list(aligned.metric_decoder)
    assert all(float(table.weight.detach().abs().max()) == 0.0 for table in tables)
    assert torch.equal(aligned.shared.weight, plain.shared.weight)
    source = torch.tensor([tok.encode(_SEARCH_SOURCE)])
    target = torch.tensor([[tok.cls_token_id] + tok.encode("C5 E4 C4 C3 ; _ _ _ _ ; _ G4 _ E3 ; _ _ _ _ ;")[1:-1]])
    with torch.no_grad():
        expected = plain(input_ids=source, decoder_input_ids=target).logits
        assert torch.allclose(aligned(input_ids=source, decoder_input_ids=target).logits, expected, atol=1e-5)
    # alle Tabellen bekommen vom ersten Schritt an einen Gradienten
    aligned.train()
    aligned(input_ids=source, labels=target[:, 1:]).loss.backward()
    assert all(float(table.weight.grad.abs().sum()) > 0.0 for table in tables)


def test_aligned_model_alignment():
    """Stellung in Takt und Zeile: Jeder Melodieton kennt seinen Abstand zum
    Taktstrich und zur Fermate nach beiden Seiten, jede Decoder-Position den
    Schritt, an dem sie schreibt."""
    import torch
    from aligned_model import AlignedT5, load_model
    from music_tokenizer import MusicTokenizer

    src = "4/4 C:major C5 _ | D5^ _"
    tgt = "C5 E4 G3 C3 >D5^ >D5^ _ _ _ _ >D5^ >E | D5^ F4 A3 D3 >E >E _ _ _ _ >E >E"   # zwei Vorschau-Weiten
    restore = _with_config(LOOKAHEAD_STEPS=(1, 2))
    try:
        tok = MusicTokenizer()
        tok.build_vocab([(src, "C5 E4 G3 C3 ; _ _ _ _ ; | D5^ F4 A3 D3 ; _ _ _ _ ;")])
    finally:
        restore()
    model = _tiny_aligned_model(tok, separators_per_step=2)
    source = model.source_alignment(torch.tensor([tok.encode(src)]))
    # Quelle: [CLS] 4/4 C:major C5 _ | D5^ _ [SEP]; die vier Melodietöne stehen an den Stellen 3, 4, 6, 7
    assert source['step_positions'][0, :4].tolist() == [3, 4, 6, 7] and int(source['num_steps']) == 4
    # Stellung im Takt je Melodieton: Sechzehntel seit dem Taktstrich / bis zum nächsten (32: kein Melodieton)
    assert source['key_since_bar'][0].tolist() == [32, 32, 32, 0, 1, 32, 0, 1, 32]
    assert source['key_until_bar'][0].tolist() == [32, 32, 32, 1, 0, 32, 1, 0, 32]
    longer = model.source_alignment(torch.tensor([tok.encode("4/4 C:major C5 | D5^ _ _ C5 _ | _ D5^")
                                                  + [tok.pad_token_id] * 3]))
    #                                               [CLS] 4/4 key C5  |  D5^ _  _  C5 _  |   _  D5^ [SEP] pad...
    assert longer['key_since_bar'][0].tolist() == [32, 32, 32, 0, 32, 0, 1, 2, 3, 4, 32, 0, 1, 32, 32, 32, 32]
    assert longer['key_until_bar'][0].tolist() == [32, 32, 32, 0, 32, 4, 3, 2, 1, 0, 32, 1, 0, 32, 32, 32, 32]
    # Stellung in der Zeile: Sechzehntel seit dem letzten Fermatenton (am Anfang: seit Beginn) und bis
    # zum nächsten (0: der Fermatenton selbst; 64: kein Melodieton, 63: keine Fermate mehr)
    assert longer['key_since_fermata'][0].tolist() == [64, 64, 64, 1, 64, 0, 1, 2, 3, 4, 64, 5, 0, 64, 64, 64, 64]
    assert longer['key_until_fermata'][0].tolist() == [64, 64, 64, 1, 64, 0, 5, 4, 3, 2, 64, 1, 0, 64, 64, 64, 64]
    open_end = tok.encode("4/4 C:major D5^ _ C5 _")
    assert tok.unk_token_id not in open_end
    assert model.source_alignment(torch.tensor([open_end]))[
        'key_until_fermata'][0].tolist() == [64, 64, 64, 0, 63, 63, 63, 64]
    # dieselbe Melodie gibt bei jeder Auffüllung dieselben Werte, auch wo keine Grenze mehr folgt
    # (keine Fermate mehr; ohne [SEP] abgeschnitten: kein Taktende mehr)
    for ids in (open_end, open_end[:-1]):
        alone = model.source_alignment(torch.tensor([ids]))
        padded = model.source_alignment(torch.tensor([ids + [tok.pad_token_id] * 9]))
        for key in ('key_since_bar', 'key_until_bar', 'key_since_fermata', 'key_until_fermata'):
            assert padded[key][0, :len(ids)].tolist() == alone[key][0].tolist(), key
    assert model.source_alignment(torch.tensor([open_end[:-1]]))['key_until_bar'][0].tolist() == [32, 32, 32, 31, 31, 31, 31]
    decoder_input = torch.tensor([[tok.cls_token_id] + tok.encode(tgt)[1:-1]])
    assert tok.unk_token_id not in decoder_input
    steps = model.decoder_alignment(decoder_input)[0].tolist()
    # Eingabe:  [CLS] C5 E4 G3 C3 >  >  _  _  _  _  >  >  |  D5^ F4 A3 D3 >  >  _  _  _  _  >  >
    assert steps == [0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 2, 2, 2, 2, 2, 2, 2, 3, 3, 3, 3, 3, 3, 4]

    # Speichern und Laden: Klasse und Tabellen kommen zurück
    import tempfile
    from transformers import T5Config, T5ForConditionalGeneration
    from transformers.utils import logging as hf_logging
    hf_logging.disable_progress_bar()
    ids = torch.tensor([tok.encode(src)])
    with tempfile.TemporaryDirectory() as tmp:
        model.save_pretrained(tmp)
        loaded = load_model(tmp).eval()
        assert isinstance(loaded, AlignedT5) and loaded.align_metric
        assert loaded.config.align_separators_per_step == 2
        assert bool(loaded.source_fermata.any()) and bool(loaded.target_separator.any())
        with torch.no_grad():
            a = model(input_ids=ids, decoder_input_ids=decoder_input).logits
            b = loaded(input_ids=ids, decoder_input_ids=decoder_input).logits
        assert torch.allclose(a, b, atol=1e-5)
        # Modelle mit einem der nicht enthaltenen Zusätze werden mit klarer Meldung abgewiesen
        import json
        saved = json.load(open(os.path.join(tmp, 'config.json'), encoding='utf-8'))
        for flag in ('align_cross_attention', 'align_context', 'align_state'):
            json.dump({**saved, flag: True}, open(os.path.join(tmp, 'config.json'), 'w', encoding='utf-8'))
            try:
                load_model(tmp)
                raise AssertionError(f"{flag}: entfernter Zusatz wurde geladen")
            except ValueError as error:
                assert flag in str(error) and 'aligned_model.py' in str(error)
    with tempfile.TemporaryDirectory() as tmp:
        T5ForConditionalGeneration(T5Config(vocab_size=len(tok), d_model=32, d_ff=64, d_kv=8, num_layers=1,
                                            num_heads=4, decoder_start_token_id=0)).save_pretrained(tmp)
        assert type(load_model(tmp)) is T5ForConditionalGeneration
    with tempfile.TemporaryDirectory() as tmp:      # Gewichtsdateien, die noch die Tabelle 'target_note'
        from safetensors.torch import load_file, save_file   # eines nicht enthaltenen Zusatzes tragen
        model.save_pretrained(tmp)
        weights = load_file(os.path.join(tmp, 'model.safetensors'))
        weights['target_note'] = torch.zeros(len(tok), dtype=torch.bool)
        save_file(weights, os.path.join(tmp, 'model.safetensors'), metadata={'format': 'pt'})
        loaded = load_model(tmp).eval()
        with torch.no_grad():
            assert torch.allclose(a, loaded(input_ids=ids, decoder_input_ids=decoder_input).logits, atol=1e-5)

    # Die Zuordnung wirkt: Dieselben Tokens, eine Gruppe später gelesen, ergeben andere Vorhersagen
    with torch.no_grad():
        shifted = dict(model.source_alignment(ids), query_steps=model.decoder_alignment(decoder_input) + 1)
        c = model(input_ids=ids, decoder_input_ids=decoder_input, alignment=shifted).logits
    assert not torch.allclose(a, c, atol=1e-3)


def test_aligned_model_search_matches_teacher_forcing():
    """Beim Erzeugen (Token für Token mit Cache, Zuordnung aus der
    Sampling-Schleife) sagt das Modell exakt dasselbe vorher wie im Training
    (ganze Folge, Zuordnung aus den Tokens berechnet). Für Formate mit keinem,
    einem, zwei und drei Vorschau-Tokens je Gruppe."""
    import torch
    from generation import ChoraleHarmonizer
    from music_tokenizer import MusicTokenizer

    class Recording(ChoraleHarmonizer):
        def _decode(self, encoder_outputs, tokens, cache, steps=None):
            logits, cache = super()._decode(encoder_outputs, tokens, cache, steps)
            self.calls.append((tokens[0].tolist(), logits[0].clone()))
            return logits, cache

    for lookahead in (0, 4, (4, 8), (4, 8, 16)):
        restore = _with_config(LOOKAHEAD_STEPS=lookahead, VOICE_ORDER='SBAT', SAMPLING_FLOOR=0.0)
        try:
            tok = MusicTokenizer()
            tok.build_vocab([(_SEARCH_SOURCE, "E4 G4 C4 D4 C3 E3 G3 A3 ; _ | R")])
            ids = [[tok.convert_tokens_to_ids(t) for t in names] for names in _SEARCH_VOICES]
            per_step = len(lookahead) if isinstance(lookahead, tuple) else 1
            model = _tiny_aligned_model(tok, per_step)
            harmonizer = Recording(model, tok, ids)
            harmonizer.calls = []
            torch.manual_seed(1)
            outs, _ = harmonizer.sample(_SEARCH_SOURCE, 3, search=False)
            fed = [t for tokens, _ in harmonizer.calls for t in tokens]
            with torch.no_grad():
                full = model(input_ids=torch.tensor([tok.encode(_SEARCH_SOURCE)]),
                             decoder_input_ids=torch.tensor([fed])).logits[0]
            position = -1
            for tokens, logits in harmonizer.calls:
                position += len(tokens)
                assert torch.allclose(full[position], logits, atol=1e-4), (lookahead, position)
            assert len(harmonizer.calls) == 3 * 20 and outs[0].count(';') == 20    # je Schritt drei Aufrufe
        finally:
            restore()


# ====== Das Wiederholungszeichen als Wissen über die Melodie (config.ALIGN_REPEAT) ======

def _tiny_repeat_model(tok, seed=0, informed=True):
    """Wie _tiny_aligned_model, dazu die Einbettung für das Wiederholungszeichen
    (informed=False: dasselbe Modell ohne sie, mit denselben übrigen Gewichten)."""
    import torch
    from transformers import T5Config
    from aligned_model import AlignedT5, configure_alignment
    torch.manual_seed(seed)
    config = T5Config(vocab_size=len(tok), d_model=32, d_ff=64, d_kv=8, num_layers=2, num_decoder_layers=2,
                      num_heads=4, dropout_rate=0.0, decoder_start_token_id=tok.cls_token_id,
                      pad_token_id=tok.pad_token_id, eos_token_id=tok.sep_token_id, align_metric=True,
                      align_repeat=informed)
    model = configure_alignment(AlignedT5(config), tok).eval()
    torch.manual_seed(seed + 1)
    with torch.no_grad():
        for table in list(model.metric_encoder) + list(model.metric_decoder):
            table.weight.normal_(0.0, 1.0)
    return model


def test_repeat_marks():
    """Je Sechzehntel, ob die laufende Zeile vor einem Wiederholungszeichen
    endet: die ganze Zeile samt ihrem Fermatenton, an derselben Stelle, die
    die Suche 'vor Wiederholung' nennt; ohne Angabe aus dem Verzeichnis."""
    from data_prep import load_raw_dataset, repeat_marks
    from phrase_endings import ending_steps
    from token_format import REPEAT_AHEAD as ahead, REPEAT_NONE as none, REPEAT_UNKNOWN
    assert (REPEAT_UNKNOWN, none, ahead) == (0, 1, 2), "unbekannt ist der Wert, mit dem Stapel aufgefüllt werden"
    assert repeat_marks(_LINES_SOURCE, [[0, 3]]) == [ahead] * 16 + [none] * 20
    assert repeat_marks(_LINES_SOURCE, []) == [none] * 36
    assert repeat_marks(_LINES_SOURCE, [[0, 3], [4, 7]]) == [ahead] * 36
    assert repeat_marks(_LINES_SOURCE, [[0, 2]]) == [none] * 36, "ein Zeichen mitten in der Zeile zählt nicht"
    assert {step: context[3] for step, context in ending_steps(_LINES_SOURCE, [[0, 3]]).items()} == \
        {12: 'wiederholung', 28: 'letzte'}
    with tempfile.TemporaryDirectory() as tmp:
        restore = _with_config(RAW_DATA_FILE=_toy_fermata_file(tmp, [1, 2], _unrelated_melodies(2),
                                                               repeats={2: [[0, 9]]}))
        try:
            raw = load_raw_dataset()
            assert repeat_marks(raw[6][0]) == [none] * 80
            assert repeat_marks(raw[18][0]) == [ahead] * 40 + [none] * 40
            assert repeat_marks(raw[18][0], []) == [none] * 80, "eine Angabe geht dem Verzeichnis vor"
        finally:
            restore()


def test_aligned_model_repeat_info():
    """Die Einbettung für das Wiederholungszeichen: beginnt bei null (das
    Modell rechnet anfangs wie ohne sie), wirkt danach auf Encoder und
    Decoder, übersteht das Auffüllen im Stapel und das Speichern, und ohne
    Angabe gilt 'unbekannt'."""
    import torch
    from aligned_model import load_model
    from music_tokenizer import MusicTokenizer
    from token_format import REPEAT_AHEAD, REPEAT_NONE, REPEAT_UNKNOWN
    tok = MusicTokenizer()
    target = "G4 E4 C4 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; | C5 F4 A3 F3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;"
    tok.build_vocab([(_LINES_SOURCE, target)], lookahead=0)
    plain, model = _tiny_repeat_model(tok, informed=False), _tiny_repeat_model(tok)
    assert model.align_repeat and not plain.align_repeat
    source = torch.tensor([tok.encode(_LINES_SOURCE)])
    decoder = torch.tensor([[tok.cls_token_id] + tok.encode(target)[1:-1]])
    ahead = torch.tensor([[REPEAT_AHEAD] * 16 + [REPEAT_NONE] * 20])
    none = torch.full((1, 36), REPEAT_NONE)

    def logits(net, info=None, source=source, decoder=decoder):
        with torch.no_grad():
            return net(input_ids=source, decoder_input_ids=decoder, melody_info=info).logits

    # am Anfang null: wie das Modell ohne den Zusatz, mit und ohne Angabe
    assert all(float(table.weight.detach().abs().max()) == 0.0 for table in (model.info_encoder, model.info_decoder))
    assert torch.allclose(logits(model, ahead), logits(plain), atol=1e-5)
    assert torch.allclose(logits(plain, ahead), logits(plain), atol=1e-6), "ein Modell ohne den Zusatz überliest sie"
    # beide Tabellen bekommen vom ersten Schritt an einen Gradienten
    model.train()
    model(input_ids=source, labels=decoder[:, 1:], melody_info=ahead).loss.backward()
    assert float(model.info_encoder.weight.grad.abs().sum()) > 0.0 < float(model.info_decoder.weight.grad.abs().sum())
    model.eval()

    torch.manual_seed(5)
    with torch.no_grad():
        model.info_encoder.weight.normal_(0.0, 1.0)
        model.info_decoder.weight.normal_(0.0, 1.0)
    marked, unmarked, unknown = logits(model, ahead), logits(model, none), logits(model)
    assert not torch.allclose(marked, unmarked, atol=1e-3) and not torch.allclose(unmarked, unknown, atol=1e-3)
    assert torch.allclose(unknown, logits(model, torch.full((1, 36), REPEAT_UNKNOWN)), atol=1e-6)
    # die Angabe liegt auf den Schritten der Melodie und nirgends sonst
    info = model.source_alignment(source, ahead)['key_info'][0].tolist()
    steps = [value for token, value in zip(tok.encode(_LINES_SOURCE), info)
             if tok.convert_ids_to_tokens(token) not in ('[CLS]', '[SEP]', '4/4', 'C:major', '|')]
    assert steps == ahead[0].tolist() and sum(info) == sum(steps)
    # im Stapel neben einer längeren Melodie: aufgefüllt, und für diese Melodie dasselbe Ergebnis
    longer = _LINES_SOURCE + " | C5 _ _ _"
    batch_source = torch.tensor([tok.encode(_LINES_SOURCE) + [tok.pad_token_id] * 5, tok.encode(longer)])
    batch_info = torch.tensor([ahead[0].tolist() + [REPEAT_UNKNOWN] * 4, [REPEAT_NONE] * 40])
    with torch.no_grad():
        both = model(input_ids=batch_source, attention_mask=(batch_source != tok.pad_token_id).long(),
                     decoder_input_ids=decoder.expand(2, -1), melody_info=batch_info).logits
    assert torch.allclose(both[0], marked[0], atol=1e-4)
    # eine kürzere Angabe als die Melodie: der Rest ist unbekannt
    assert model.source_alignment(source, ahead[:, :16])['key_info'][0].tolist() == \
        [value if value == REPEAT_AHEAD else REPEAT_UNKNOWN for value in info]
    # gespeichert und geladen
    with tempfile.TemporaryDirectory() as tmp:
        model.save_pretrained(tmp)
        loaded = load_model(tmp).eval()
        assert loaded.align_repeat and torch.allclose(logits(loaded, ahead), marked, atol=1e-5)


def test_search_tells_the_model_about_repeats():
    """Beim Erzeugen erfährt ein Modell mit ALIGN_REPEAT die Wiederholungen der
    Melodie: Token für Token sagt es dasselbe vorher wie über die ganze Folge
    mit dieser Angabe, und etwas anderes als ohne Wiederholungszeichen."""
    import torch
    from data_prep import repeat_marks
    from generation import ChoraleHarmonizer
    from music_tokenizer import MusicTokenizer

    class Recording(ChoraleHarmonizer):
        def _decode(self, encoder_outputs, tokens, cache, steps=None):
            logits, cache = super()._decode(encoder_outputs, tokens, cache, steps)
            self.calls.append((tokens[0].tolist(), logits[0].clone()))
            return logits, cache

    restore = _with_config(LOOKAHEAD_STEPS=0, VOICE_ORDER='SBAT', SAMPLING_FLOOR=0.0)
    try:
        tok = MusicTokenizer()
        tok.build_vocab([(_SEARCH_SOURCE, "E4 G4 C4 D4 C3 E3 G3 A3 ; _ | R")])
        ids = [[tok.convert_tokens_to_ids(t) for t in names] for names in _SEARCH_VOICES]
        model = _tiny_repeat_model(tok)
        torch.manual_seed(7)
        with torch.no_grad():
            model.info_encoder.weight.normal_(0.0, 1.0)
            model.info_decoder.weight.normal_(0.0, 1.0)
        harmonizer = Recording(model, tok, ids)
        harmonizer.calls = []
        torch.manual_seed(1)
        harmonizer.sample(_SEARCH_SOURCE, 3, search=False, repeats=[[0, 4]])
        fed = [t for tokens, _ in harmonizer.calls for t in tokens]

        def full(repeats):
            with torch.no_grad():
                return model(input_ids=torch.tensor([tok.encode(_SEARCH_SOURCE)]), decoder_input_ids=torch.tensor([fed]),
                             melody_info=torch.tensor([repeat_marks(_SEARCH_SOURCE, repeats)])).logits[0]

        with_sign, without = full([[0, 4]]), full([])
        position = -1
        for tokens, logits in harmonizer.calls:
            position += len(tokens)
            assert torch.allclose(with_sign[position], logits, atol=1e-4), position
        assert not torch.allclose(with_sign, without, atol=1e-3)
    finally:
        restore()


def test_training_data_carries_repeat_info():
    """Mit ALIGN_REPEAT bringt jedes Trainingsbeispiel das Wissen über seine
    Melodie mit: in allen zwölf Transpositionen dasselbe, jede herausgelöste
    Zeile ihren Ausschnitt. Der Stapel füllt mit 'unbekannt' auf, und im
    Training bleibt die Angabe bei einem Teil der Beispiele aus."""
    import torch
    from data_prep import load_or_compute_dataset
    from token_format import REPEAT_AHEAD, REPEAT_NONE, REPEAT_UNKNOWN
    from training import MelodyInfoCollator, build_model, make_trainer
    settings = dict(SPLIT='melody', VAL_RIEMENSCHNEIDER=(3,), TEST_RIEMENSCHNEIDER=(7,), VAL_CHORALES=1,
                    TEST_CHORALES=1, AUGMENT_PHRASES=True, ALIGN_METRIC=True, LOOKAHEAD_STEPS=0,
                    SCRATCH_D_MODEL=32, SCRATCH_D_FF=64, SCRATCH_LAYERS=1, SCRATCH_HEADS=4, TRAIN_FROM_SCRATCH=True,
                    DECODER_INPUT_DROPOUT=0.0)
    with tempfile.TemporaryDirectory() as tmp:
        path = _toy_fermata_file(tmp, list(range(1, 9)), _unrelated_melodies(8), repeats={1: [[0, 9]], 3: [[0, 9]]})
        restore = _with_config(RAW_DATA_FILE=path, MODEL_DIR=os.path.join(tmp, 'modell'), ALIGN_REPEAT=True, **settings)
        try:
            train, val, raw, _, tok = load_or_compute_dataset()
            steps = lambda ids: sum(tok.convert_ids_to_tokens(i) not in ('[CLS]', '[SEP]', '4/4', 'C:major', '|')
                                    for i in ids)
            assert all(len(row['melody_info']) == steps(row['input_ids']) for row in train)
            whole = [row['melody_info'] for row in train if len(row['melody_info']) == 80]
            lines = [row['melody_info'] for row in train if len(row['melody_info']) == 40]
            assert len(whole) == 6 * 12 and len(lines) == 6 * 2, "sechs Trainingschoräle, je zwei Zeilen"
            # Choral 1 trägt das Zeichen nach der ersten Zeile, die fünf anderen Trainingschoräle keines
            marked = [REPEAT_AHEAD] * 40 + [REPEAT_NONE] * 40
            assert whole.count(marked) == 12 and whole.count([REPEAT_NONE] * 80) == 5 * 12
            assert lines.count([REPEAT_AHEAD] * 40) == 1 and lines.count([REPEAT_NONE] * 40) == 11
            # Choral 3 ist zurückgehalten: Die Validierung kennt sein Zeichen
            assert all(row['melody_info'] == marked for row in val) and len(val) == len(C.VAL_TRANSPOSITIONS)

            model, _ = build_model(tok)
            assert model.align_repeat and model.config.align_repeat
            trainer = make_trainer(model, tok, train, val)
            assert isinstance(trainer.data_collator, MelodyInfoCollator)
            rows = [train[i] for i in range(len(train)) if len(train[i]['melody_info']) == 40][:1] + [train[0]]
            batch = trainer.data_collator(rows)
            assert batch['melody_info'].shape == (2, 80)
            assert batch['melody_info'][0, 40:].tolist() == [REPEAT_UNKNOWN] * 40
            assert set(batch) == {'input_ids', 'attention_mask', 'labels', 'decoder_input_ids', 'melody_info'}

            # das Ausblenden: nur im Training, je Beispiel ganz
            batch = {name: value.to(model.device) for name, value in batch.items()}   # der Trainer legt das Modell aufs Gerät
            seen = []
            forward = model.forward
            model.forward = lambda **inputs: seen.append(inputs['melody_info'].clone()) or forward(**inputs)
            with torch.no_grad():
                model.eval()
                restore_dropout = _with_config(REPEAT_INFO_DROPOUT=1.0)
                trainer.compute_loss(model, dict(batch))
                model.train()
                trainer.compute_loss(model, dict(batch))
                restore_dropout()
                restore_dropout = _with_config(REPEAT_INFO_DROPOUT=0.0)
                trainer.compute_loss(model, dict(batch))
                restore_dropout()
            assert torch.equal(seen[0], batch['melody_info']) and torch.equal(seen[2], batch['melody_info'])
            assert int(seen[1].abs().sum()) == 0, "alles unbekannt"
            assert 0.0 < C.REPEAT_INFO_DROPOUT < 0.5
        finally:
            restore()

        # ohne den Schalter: keine Spalte, der gewöhnliche Collator, ein Modell ohne die Tabellen
        restore = _with_config(RAW_DATA_FILE=path, MODEL_DIR=os.path.join(tmp, 'modell'), ALIGN_REPEAT=False, **settings)
        try:
            train, val, _, _, tok = load_or_compute_dataset()
            assert 'melody_info' not in train.column_names and 'melody_info' not in val.column_names
            model, _ = build_model(tok)
            assert not model.align_repeat and not hasattr(model, 'info_encoder')
            assert not isinstance(make_trainer(model, tok, train, val).data_collator, MelodyInfoCollator)
        finally:
            restore()


def test_split_into_phrases_with_bounds():
    """Die herausgelösten Zeilen nennen auf Wunsch, welche Schritte des
    ganzen Stücks sie umfassen."""
    from data_prep import split_into_phrases
    tgt = ("G4 E4 C4 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; | " + "C5 E4 G3 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; " * 4
           + "| " + "E5 G4 C4 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; " * 4).strip()
    plain = split_into_phrases(_LINES_SOURCE, tgt)
    bounded = split_into_phrases(_LINES_SOURCE, tgt, with_bounds=True)
    assert [(source, target) for source, target, _ in bounded] == plain and len(plain) == 2
    assert [bounds for _, _, bounds in bounded] == [(0, 16), (16, 36)]


def test_aligned_model_search_survives_resampling():
    """Partikel-Suche mit einem Modell, das die Stellung in Takt und Zeile
    kennt: Auch nach dem Neuziehen der Partikel (umsortierter Cache) stimmt
    die Vorhersage mit der Rechnung über die ganze gefütterte Folge überein.
    Geprüft an der letzten Vorhersage jedes Partikels."""
    import torch
    from generation import ChoraleHarmonizer
    from music_tokenizer import MusicTokenizer

    class Recording(ChoraleHarmonizer):
        def _decode(self, encoder_outputs, tokens, cache, steps=None):
            logits, cache = super()._decode(encoder_outputs, tokens, cache, steps)
            if not self.history:
                self.history = [[] for _ in range(tokens.size(0))]
            for row, fed in zip(self.history, tokens.tolist()):
                row.extend(fed)
            self.last = logits.clone()
            if not getattr(cache, 'recorded', False):   # das Neuziehen sortiert auch die Mitschrift um
                original = cache.reorder_cache

                def reorder(index):
                    self.history = [list(self.history[i]) for i in index.tolist()]
                    self.reorders += 1
                    return original(index)
                cache.reorder_cache, cache.recorded = reorder, True
            return logits, cache

    restore = _with_config(LOOKAHEAD_STEPS=(4, 8, 16), VOICE_ORDER='SBAT', SAMPLING_FLOOR=0.0,
                           RESAMPLE_ESS=1.01)            # nach jedem Schlag neu ziehen
    try:
        tok = MusicTokenizer()
        tok.build_vocab([(_SEARCH_SOURCE, "E4 G4 C4 D4 C3 E3 G3 A3 ; _ | R")])
        ids = [[tok.convert_tokens_to_ids(t) for t in names] for names in _SEARCH_VOICES]
        model = _tiny_aligned_model(tok, 3)
        harmonizer = Recording(model, tok, ids)
        harmonizer.history, harmonizer.reorders = [], 0
        torch.manual_seed(2)
        outs, info = harmonizer.sample(_SEARCH_SOURCE, 6, search=True)
        assert harmonizer.reorders >= 3 and info['resamplings'] == harmonizer.reorders
        assert len({tuple(row) for row in harmonizer.history}) > 1, "die Partikel unterscheiden sich"
        source = torch.tensor([tok.encode(_SEARCH_SOURCE)])
        with torch.no_grad():
            for row, logits in zip(harmonizer.history, harmonizer.last):
                full = model(input_ids=source, decoder_input_ids=torch.tensor([row])).logits[0, -1]
                assert torch.allclose(full, logits, atol=1e-4)
    finally:
        restore()


# ====== Nachbessern (revision.py) ======

def _setting(source, rows):
    """Satz zu einer Melodie; rows: je Schritt 'A T B' oder None (alle halten)."""
    from token_format import analyze_source
    layout, out = analyze_source(source), []
    for soprano, bar, row in zip(layout['step_tokens'], layout['bar_before'], rows):
        out += ['|'] * bool(bar) + [soprano, *(row or '_ _ _').split(), ';']
    return ' '.join(out)


# Sopran und Bass gehen auf dem zweiten Schlag in Oktaven von c nach d
_OCTAVES = _setting(_SEARCH_SOURCE, ['G4 C4 C3', *[None] * 3, 'G4 C4 D3', *[None] * 3, 'G4 C4 C3', *[None] * 3,
                                     'G4 D4 G3', *[None] * 3, 'E4 C4 C3', *[None] * 3])
_MENDING_VOICES = (('_', 'E4', 'G4'), ('_', 'C4', 'D4'), ('_', 'C3', 'D3', 'E3', 'G3', 'A3'))


def _mending_harmonizer(voices=_MENDING_VOICES):
    """Ein Modell, das in jedem Slot dieselbe Verteilung über die Töne der Stimmen vorhersagt."""
    from generation import ChoraleHarmonizer
    from music_tokenizer import MusicTokenizer
    tok = MusicTokenizer()
    tok.build_vocab([(_SEARCH_SOURCE, f"{' '.join(t for names in voices for t in names)} {_OCTAVES} | R")])
    ids = [[tok.convert_tokens_to_ids(t) for t in names] for names in voices]
    probs = {i: 0.1 for voice in ids for i in voice} | {tok.convert_tokens_to_ids('_'): 0.5}
    return ChoraleHarmonizer(_FakeModel(probs, len(tok)), tok, ids)


def _with_plain_search(**config):
    """Eine Suche ohne Gewichte, damit nur zählt, was der Test einstellt."""
    saved = dict(RULE_WEIGHTS), dict(TEXTURE_WEIGHTS)
    restore_config = _with_config(**{'SAMPLING_FLOOR': 0.0, 'CONSENSUS_WEIGHT': 0.0, **config})
    RULE_WEIGHTS.update({name: 0.0 for name in RULE_WEIGHTS})
    TEXTURE_WEIGHTS.update({name: 0.0 for name in TEXTURE_WEIGHTS})

    def restore():
        restore_config()
        RULE_WEIGHTS.update(saved[0])
        TEXTURE_WEIGHTS.update(saved[1])
    return restore


def test_revision_mends_only_the_place():
    """Nachbessern ändert nur ein Fenster um die Stelle: Danach ist der
    Verstoß weg, Sopran, Taktstriche und der Satz vor und hinter dem Fenster
    stehen wie zuvor. Ein Satz ohne solchen Verstoß bleibt, ohne dass das
    Modell gefragt wird, und ohne Regeln geschieht nichts."""
    import torch
    from revision import revise
    kind = 'parallelen_aussenstimmen'
    key = rule_key(_SEARCH_SOURCE)
    assert (4, kind) in rule_violation_events(_OCTAVES.split(), *key)
    harmonizer = _mending_harmonizer()
    restore = _with_plain_search()
    try:
        torch.manual_seed(0)
        out, report = revise(harmonizer, _SEARCH_SOURCE, _OCTAVES, (kind,))
        assert kind not in [name for _, name in rule_violation_events(out.split(), *key)]
        [(step, name, (_, start, stop))] = report
        assert (step, name) == (4, kind) and start <= 4 <= stop and stop - start == 4, "ein Schlag genügt"
        old, new = target_groups(_OCTAVES), target_groups(out)
        assert [g[0] for g in new] == [g[0] for g in old] and out.split().index('|') == _OCTAVES.split().index('|')
        assert new[:start] == old[:start] and new[stop:] == old[stop:] and new != old

        harmonizer.model = None         # jeder Aufruf des Modells fiele jetzt auf
        assert revise(harmonizer, _SEARCH_SOURCE, out, (kind,)) == (out, [])
        assert revise(harmonizer, _SEARCH_SOURCE, _OCTAVES, ()) == (_OCTAVES, [])
        for wrong in ('umfang', ('Umfang',)):       # ein Text statt eines Tupels, ein Name, den es nicht gibt
            try:
                revise(harmonizer, _SEARCH_SOURCE, _OCTAVES, wrong)
            except ValueError as error:
                assert 'REVISION_RULES' in str(error)
            else:
                raise AssertionError(f"{wrong!r} wurde hingenommen")
    finally:
        restore()


def test_revision_keeps_what_it_cannot_mend():
    """Bietet das Modell nichts an, was die Stelle besser macht, bleibt der
    Satz stehen; der Bericht nennt die Stelle ohne Ergebnis, und jede Stelle
    kommt nur einmal an die Reihe."""
    import torch
    from revision import revise
    low = _OCTAVES.replace('G3', 'B1')      # ein Ton unter dem Umfang des Basses, und das Modell kennt im Bass nur ihn
    harmonizer = _mending_harmonizer((('_', 'G4'), ('_', 'C4'), ('B1',)))
    restore = _with_plain_search()
    try:
        torch.manual_seed(0)
        assert revise(harmonizer, _SEARCH_SOURCE, low, ('umfang',)) == (low, [(12, 'umfang', None)])
    finally:
        restore()


def test_revision_does_not_trade_faults():
    """Eine Parallele wird nicht gegen eine andere getauscht: Verstößt ein
    Vorschlag öfter gegen eine der übrigen Regeln aus GUARDED, dann gilt er
    nicht, auch wenn sie nicht gewählt ist."""
    import torch
    import revision
    inner, outer = 'parallelen_tenor_bass', 'parallelen_aussenstimmen'
    # Tenor und Bass springen auf den dritten Schlag in Quinten; mit g im Bass davor liefe er dort in Quinten mit dem Sopran
    setting = _setting(_SEARCH_SOURCE, ['G4 C4 E3', *[None] * 3, 'G4 A3 D3', *[None] * 3, 'G4 E4 A3', *[None] * 3,
                                        'G4 D4 D3', *[None] * 3, 'E4 C4 A3', *[None] * 3])
    key = rule_key(_SEARCH_SOURCE)
    assert [event for event in rule_violation_events(setting.split(), *key) if event[1] in revision.GUARDED] == [(8, inner)]
    harmonizer = _mending_harmonizer()

    def traded():
        """In wie vielen von 60 Läufen kommt eine Parallele der Außenstimmen dazu?"""
        count = 0
        for seed in range(60):
            torch.manual_seed(seed)
            out, _ = revision.revise(harmonizer, _SEARCH_SOURCE, setting, (inner,))
            names = [name for _, name in rule_violation_events(out.split(), *key)]
            assert inner not in names
            count += outer in names
        return count

    guarded = revision.GUARDED
    restore = _with_plain_search()
    try:
        assert traded() == 0
        revision.GUARDED = ()
        assert traded() > 2, "ohne den Schutz kommt der Tausch vor"
    finally:
        revision.GUARDED = guarded
        restore()


def test_revision_weighs_like_the_search():
    """Unter den gültigen Vorschlägen gewinnt, was nach den Gewichten der
    Suche am wenigsten kostet; und solange kein Vorschlag mindestens so gut
    ist wie die alte Fassung, öffnet sich ein größeres Fenster."""
    import torch
    from revision import Reviser, revise
    kind = 'parallelen_aussenstimmen'
    harmonizer = _mending_harmonizer()
    restore = _with_plain_search()
    try:
        # Einsätze auf dem Schlag bringen viel ein: Der gewählte Vorschlag hat alle drei
        TEXTURE_WEIGHTS['einsatz_schlag'] = -3.0
        torch.manual_seed(1)
        out, [(*_, (gain, start, stop))] = revise(harmonizer, _SEARCH_SOURCE, _OCTAVES, (kind,))
        onsets = [sum(t != '_' for t in g[1:]) for g in target_groups(out)]
        assert gain >= 0 and all(onsets[s] == 3 for s in range(start, stop) if s % 4 == 0)

        reviser = Reviser(harmonizer, _SEARCH_SOURCE, _OCTAVES, (kind,))
        tried = []
        reviser.propose = lambda start, stop, judged: tried.append((start, stop)) or (-float(stop - start), [])
        reviser.mend(4)
        assert tried == [(0, 4), (4, 8), (0, 8), (0, 4), (4, 12), (0, 8), (0, 12), (0, 12), (0, 16)]
        tried.clear()
        reviser.propose = lambda start, stop, judged: tried.append((start, stop)) or (float(stop - 5), [[0, 0, 0]] * 4)
        reviser.mend(4)
        assert tried == [(0, 4), (4, 8)], "das kleinste Fenster mit einem mindestens gleich guten Vorschlag gilt"
        assert reviser.rows[4:8] == [[0, 0, 0]] * 4
    finally:
        restore()


def test_revision_keeps_the_harmony():
    """Nachgebessert wird die Stimmführung: Ein Schlag, der einen anderen
    Klang bekommt, kostet CONSENSUS_WEIGHT mal log der Zahl der Kandidaten.
    Ohne diesen Preis gewinnt der Vorschlag, der sonst am wenigsten kostet."""
    import torch
    from particle_search import chord_label
    from revision import revise
    setting = _OCTAVES.replace('C5 G4 C4 C3', 'C5 E4 C4 C3')       # auf dem ersten Schlag C-Dur
    harmonizer = _mending_harmonizer()

    def first_chord(consensus):
        restore = _with_plain_search(CONSENSUS_WEIGHT=consensus)
        try:
            TEXTURE_WEIGHTS['klang_tonika'] = 1.0       # die Tonika ist teuer: Jeder andere Klang wäre billiger
            torch.manual_seed(5)
            out, [(*_, (gain, start, stop))] = revise(harmonizer, _SEARCH_SOURCE, setting, ('parallelen_aussenstimmen',))
            assert out != setting
            return start, chord_label([midi for t in target_groups(out)[0] if isinstance(midi := token_to_midi(t), int)])
        finally:
            restore()

    start, chord = first_chord(0.0)
    assert start == 0 and chord != (0, 'M')
    for consensus in (0.5, 2.0):
        assert first_chord(consensus)[1] == (0, 'M')


def test_revision_keeps_the_chosen_close():
    """Beim Nachbessern geht ein gewählter Schlussklang nicht verloren, auch
    wenn das Modell dort lauter andere Klänge anbietet."""
    import torch
    from phrase_endings import ending_context
    from revision import revise
    from rules import closed_endings
    low = _setting(_SEARCH_SOURCE, ['G4 C4 C3', *[None] * 3, 'G4 D4 G3', *[None] * 3, 'G4 C4 C3', *[None] * 3,
                                    'G4 D4 G3', *[None] * 3, 'E4 C4 A1', *[None] * 3])      # a-Moll, der Bass zu tief
    harmonizer = _mending_harmonizer((('_', 'E4', 'G4'), ('_', 'C4', 'D4'), ('_', 'A1', 'C3', 'E3', 'G3', 'A3')))
    chosen, table = [(0, 9, 'm')], _toy_ending_table()
    restore, restore_table = _with_plain_search(), _with_ending_table(table)

    def kept(closes):
        """Steht nach dem Nachbessern noch a-Moll in Grundstellung da? Je Lauf, in dem es gelang."""
        found = []
        for seed in range(20):
            torch.manual_seed(seed)
            out, [(*_, result)] = revise(harmonizer, _SEARCH_SOURCE, low, ('umfang',), closes=closes)
            assert (result is None) == (out == low)
            [(ending, chord, _, position, _, _, seventh)] = closed_endings(
                out.split(), (0, 'major'), 9, ending_context(_SEARCH_SOURCE, [], table, chosen))
            if result:
                found.append(not ending.missed(chord, position, seventh))
        return found

    try:
        assert not all(kept(None))
        found = kept(chosen)
        assert all(found) and len(found) > 10
    finally:
        restore_table()
        restore()


def test_revision_matches_teacher_forcing():
    """Was das Fenster beim Schreiben und danach für den stehenden Rest
    rechnet, stimmt mit dem Modell am Stück überein: für ein Modell mit der
    Stellung in Takt und Zeile und drei Vorschau-Tokens je Gruppe."""
    import torch
    from generation import ChoraleHarmonizer
    from music_tokenizer import MusicTokenizer
    from revision import Reviser

    class Recording(ChoraleHarmonizer):
        def _draw(self, logits, *args):
            self.drawn.append(logits.clone())
            return super()._draw(logits, *args)

    restore = _with_config(LOOKAHEAD_STEPS=(4, 8, 16), VOICE_ORDER='SBAT', SAMPLING_FLOOR=0.0)
    try:
        tok = MusicTokenizer()
        tok.build_vocab([(_SEARCH_SOURCE, "E4 G4 C4 D4 C3 D3 E3 G3 A3 ; _ | R")])
        ids = [[tok.convert_tokens_to_ids(t) for t in names] for names in _MENDING_VOICES]
        model = _tiny_aligned_model(tok, 3)
        harmonizer = Recording(model, tok, ids)
        source = torch.tensor([tok.encode(_SEARCH_SOURCE)])
        for start, stop in ((0, 4), (4, 12), (16, 20)):
            harmonizer.drawn = []
            reviser = Reviser(harmonizer, _SEARCH_SOURCE, _OCTAVES, ('umfang',), n=5)
            assert ' '.join(reviser.render()) == _OCTAVES
            torch.manual_seed(3)
            rows, sounds, rest = reviser.rewrite(start, stop)
            assert rows[0].tolist() == reviser.rows[start:stop], "Fassung 0 ist der stehende Satz"
            assert len({str(row) for row in rows.tolist()}) > 1
            standing = list(reviser.rows)
            for i, new in enumerate(rows.tolist()):
                reviser.rows = standing[:start] + new + standing[stop:]
                full = reviser.frame.filled(reviser.rows, reviser.device)
                with torch.no_grad():
                    logits = model(input_ids=source, decoder_input_ids=full.unsqueeze(0)).logits[0]
                places = [reviser.frame.voices[s] + k for s in range(start, stop) for k in range(3)]
                for number, at in enumerate(places):
                    assert torch.allclose(harmonizer.drawn[number][i], logits[at - 1], atol=1e-4)
                after = [reviser.frame.voices[s] + k for s in range(stop, min(stop + 8, 20)) for k in range(3)]
                expected = sum(float(torch.log_softmax(logits[at - 1], 0)[full[at]]) for at in after)
                assert abs(float(rest[i]) - expected) < 1e-3
                assert sounds[i, -1].tolist() == reviser._sounding(stop)
            reviser.rows = standing
    finally:
        restore()


def test_transform_applies_the_revision():
    """transform bessert nach, was config.REVISION_RULES nennt, und nur das."""
    import torch
    harmonizer = _mending_harmonizer()
    key = rule_key(_SEARCH_SOURCE)
    kind = 'parallelen_aussenstimmen'

    def outputs(kinds):
        restore = _with_plain_search(REVISION_RULES=kinds, GEN_CANDIDATES=8, PARALLEL_PENALTY=0.0)
        found = []
        try:
            for seed in range(30):
                torch.manual_seed(seed)
                with contextlib.redirect_stdout(io.StringIO()) as printed:
                    found.append((harmonizer.transform(_SEARCH_SOURCE), printed.getvalue()))
        finally:
            restore()
        return found

    plain, mended = outputs(()), outputs((kind,))
    wrong = [kind in [name for _, name in rule_violation_events(out.split(), *key)] for out, _ in plain]
    assert 0 < sum(wrong) < 30, "die Suche allein lässt solche Stellen stehen"
    for bad, (before, _), (after, printed) in zip(wrong, plain, mended):
        assert kind not in [name for _, name in rule_violation_events(after.split(), *key)]
        assert (after != before) == bad and ('nachgebessert' in printed) == bad


# ====== Takte neu schreiben (rewriting.py) ======

def _rows(harmonizer, setting):
    return [harmonizer.tokenizer.convert_tokens_to_ids(group[1:]) for group in target_groups(setting)]


def test_window_search_keeps_the_rest():
    """Die Suche über ein Fenster schreibt nur seine Schritte, nennt jeden Satz einmal und rechnet ihm an, was der ganze
    Satz gegen die Regeln tut. Reicht das Fenster über alles, ist es die gewöhnliche Suche."""
    import torch
    harmonizer, key, standing = _mending_harmonizer(), rule_key(_SEARCH_SOURCE), target_groups(_OCTAVES)
    rows = _rows(harmonizer, _OCTAVES)
    restore = _with_config(SAMPLING_FLOOR=0.0)
    try:
        for start, stop in ((0, 8), (4, 12), (12, 16), (12, 20), (0, 20)):
            torch.manual_seed(1)
            outs, info = harmonizer.sample(_SEARCH_SOURCE, 24, repeats=[], keep=(rows, start, stop))
            assert 1 < len(outs) == len(set(outs)) == len(info['rule_scores'])
            for out, score in zip(outs, info['rule_scores']):
                groups = target_groups(out)
                assert groups[:start] == standing[:start] and groups[stop:] == standing[stop:]
                assert [group[0] for group in groups] == [group[0] for group in standing]
                assert abs(score - rule_violation_score(out.split(), *key)) < 1e-6
        torch.manual_seed(1)
        plain, _ = harmonizer.sample(_SEARCH_SOURCE, 24, repeats=[])
        assert outs == list(dict.fromkeys(plain))
        torch.manual_seed(1)
        raw, _ = harmonizer.sample(_SEARCH_SOURCE, 3, search=False, keep=(rows, 4, 8))
        assert len(raw) == 3 and all(target_groups(out)[8:] == standing[8:] for out in raw)
    finally:
        restore()


def test_window_search_matches_teacher_forcing():
    """Was das Modell im Fenster vorhersagt und wie wahrscheinlich ihm danach der stehende Rest ist, stimmt mit der
    Rechnung über die ganze Folge überein: für ein Modell mit der Stellung in Takt und Zeile."""
    import torch
    import particle_search
    from generation import ChoraleHarmonizer
    from music_tokenizer import MusicTokenizer

    class Recording(ChoraleHarmonizer):
        def _draw(self, logits, *args):
            self.drawn.append(logits.clone())
            return super()._draw(logits, *args)

    seen, follow = {}, particle_search.Search.follow

    def recorded(self, rows, stop):
        seen['chosen'] = self.chosen.clone()
        follow(self, rows, stop)
        seen['kept'], seen['rest'] = self.chosen, self.consensus

    restore = _with_config(LOOKAHEAD_STEPS=(4, 8, 16), VOICE_ORDER='SBAT', SAMPLING_FLOOR=0.0, CONSENSUS_WEIGHT=0.0,
                           RESAMPLE_ESS=0.0)        # nie neu ziehen: Die Mitschrift bleibt in der Reihenfolge
    particle_search.Search.follow = recorded
    try:
        tok = MusicTokenizer()
        tok.build_vocab([(_SEARCH_SOURCE, "E4 G4 C4 D4 C3 D3 E3 G3 A3 ; _ | R")])
        ids = [[tok.convert_tokens_to_ids(t) for t in names] for names in _MENDING_VOICES]
        model = _tiny_aligned_model(tok, 3)
        harmonizer = Recording(model, tok, ids)
        source, rows = torch.tensor([tok.encode(_SEARCH_SOURCE)]), _rows(harmonizer, _OCTAVES)
        for start, stop in ((0, 4), (4, 12), (16, 20)):
            harmonizer.drawn = []
            torch.manual_seed(3)
            harmonizer.sample(_SEARCH_SOURCE, 5, repeats=[], keep=(rows, start, stop))
            frame = particle_search.Frame(harmonizer, _SEARCH_SOURCE, analyze_source(_SEARCH_SOURCE))
            logits = []
            for chosen in seen['chosen'].tolist():
                full = frame.filled(chosen[:stop] + rows[stop:], 'cpu')
                with torch.no_grad():
                    logits.append(model(input_ids=source, decoder_input_ids=full.unsqueeze(0)).logits[0])
            places = [frame.voices[s] + k for s in range(start, stop) for k in range(3)]
            assert len(harmonizer.drawn) == len(places)
            for number, at in enumerate(places):
                for i, own in enumerate(logits):
                    assert torch.allclose(harmonizer.drawn[number][i], own[at - 1], atol=1e-4)
            after = [frame.voices[s] + k for s in range(stop, min(stop + 8, 20)) for k in range(3)]
            texts = [str(row) for row in seen['chosen'][:, :stop].tolist()]
            for row, rest in zip(seen['kept'][:, :stop].tolist(), seen['rest'].tolist()):
                own = logits[texts.index(str(row))]
                expected = sum(float(torch.log_softmax(own[at - 1], 0)[full[at]]) for at in after)
                assert abs(rest - expected) < 1e-3
    finally:
        particle_search.Search.follow = follow
        restore()


# Alt und Tenor halten von der dritten Zählzeit bis zum Taktstrich, der Tenor ist darüber hinaus gebunden
_HELD = _setting(_SEARCH_SOURCE, ['G4 C4 C3', *[None] * 3, 'E4 C4 E3', *[None] * 3, 'G4 C4 C3', *[None] * 3,
                                  '_ _ G3', *[None] * 3, 'E4 _ C3', *[None] * 3])


def test_rewritten_place_fits_in():
    """Ein Ton, der über das Ende der Stelle hinaus liegt, setzt dort neu ein, wenn davor jetzt ein anderer steht. In der
    Stelle gelten die Bindungen, die ties.py dem neuen Satz gäbe, außerhalb bleiben die alten."""
    import rewriting
    harmonizer = _mending_harmonizer()
    plain = target_groups(_HELD)

    def fitted(start, stop, changes, ties=None):
        """Der Satz nach neuen Tönen an diesen Stellen {(Schritt, Stimme): Token}, so wie die Suche ihn liefert."""
        place = rewriting.Place(harmonizer, _SEARCH_SOURCE, _HELD, start, stop, [])
        found = [[group[0], *(harmonizer.tokenizer.convert_ids_to_tokens(i) for i in row)]
                 for group, row in zip(plain, place.rows)]
        for (step, voice), token in changes.items():
            found[step][voice] = token
        text = _setting(_SEARCH_SOURCE, [' '.join(group[1:]) for group in found])
        saved, rewriting.tie_over = rewriting.tie_over, lambda source, setting, repeats: ties or setting
        try:
            out = place.fitted(text)
        finally:
            rewriting.tie_over = saved
        assert sounding_tokens(out)[stop:] == sounding_tokens(_HELD)[stop:]
        assert out.split().index('|') == _HELD.split().index('|')
        return target_groups(out)

    # unverändert: Die Haltetöne sind wieder Haltetöne, die Bindung über den Taktstrich auch
    assert fitted(8, 12, {}) == plain and fitted(12, 16, {}) == plain
    # ein anderer Alt vor Schritt 12: Er setzt dort neu ein, der Tenor liegt weiter
    assert fitted(8, 12, {(8, 1): 'E4'})[12] == ['D5', 'G4', '_', 'G3']
    # ein anderer Tenor vor dem Taktstrich: Die Bindung fällt weg
    assert fitted(12, 16, {(12, 2): 'D4'})[16] == ['C5^', 'E4', 'C4', 'C3']
    # Bindungen, die ties.py vorschlägt, gelten nur in der Stelle
    tied = _HELD.replace('E4 C4 E3', '_ _ _').replace('E4 _ C3', '_ _ _')
    out = fitted(4, 8, {}, ties=tied)
    assert out[4] == ['D5', '_', '_', '_'] and out[16] == plain[16]


def test_rewritten_versions():
    """Zu einer Stelle kommen so viele Fassungen wie verlangt: Außerhalb klingen sie wie der Satz, untereinander und zu ihm
    unterscheiden sie sich deutlich, und keine hat mehr Parallelen. Derselbe Seed gibt dieselben; die nächsten beginnen
    bei der nächsten Suche und meiden, was es schon gibt."""
    from rewriting import DIFFERENT, Place, share_changed
    from revision import GUARDED
    harmonizer, key = _mending_harmonizer(), rule_key(_SEARCH_SOURCE)

    def faults(setting):
        return sum(name in GUARDED for _, name in rule_violation_events(setting.split(), *key))

    assert faults(_OCTAVES) == 1
    assert share_changed(_OCTAVES, _OCTAVES, 0, 20) == 0 and share_changed(_HELD, _OCTAVES, 4, 8) == 2 / 3
    restore = _with_config(SAMPLING_FLOOR=0.0, TIES_LIKE_BWV=None)
    try:
        place = Place(harmonizer, _SEARCH_SOURCE, _OCTAVES, 8, 16, [])
        found = list(place.versions(4, seed=2))
        assert len(found) == 4 and [number for number, _ in found] == sorted({number for number, _ in found})
        old = sounding_tokens(_OCTAVES)
        for i, (_, setting) in enumerate(found):
            new = sounding_tokens(setting)
            assert new[:8] == old[:8] and new[16:] == old[16:] and faults(setting) <= 1
            assert all(share_changed(other, setting, 8, 16) >= DIFFERENT
                       for other in [_OCTAVES, *(text for _, text in found[:i])])
        assert list(place.versions(4, seed=2)) == found != list(place.versions(4, seed=3))
        more = list(place.versions(2, seed=2, first=found[-1][0] + 1, known=[text for _, text in found]))
        assert more and all(number > found[-1][0] for number, _ in more)
        assert all(share_changed(old, new, 8, 16) >= DIFFERENT for _, new in more for _, old in found)
        # Kann das Modell nur den Klang davor halten, gibt es eine Fassung, und die Suche hört von selbst auf.
        only = _mending_harmonizer((('_',), ('_',), ('_',)))
        [(number, setting)] = Place(only, _SEARCH_SOURCE, _OCTAVES, 8, 12, []).versions(4)
        assert number == 1 and target_groups(setting)[8] == ['E5', '_', '_', '_']
        for start, stop, text in ((2, 8, 'Schläge'), (8, 8, 'Schläge'), (0, 24, 'Schläge')):
            try:
                Place(harmonizer, _SEARCH_SOURCE, _OCTAVES, start, stop, [])
            except ValueError as error:
                assert text in str(error)
            else:
                raise AssertionError(f"{start} bis {stop} wurde hingenommen")
        try:
            Place(harmonizer, _SEARCH_SOURCE, _OCTAVES.replace('G3', 'F#2'), 0, 4, [])
        except ValueError as error:
            assert 'F#2' in str(error)
        else:
            raise AssertionError("ein Ton, den das Modell nicht kennt, wurde hingenommen")
    finally:
        restore()


def test_rewriting_is_a_job_for_the_loaded_model():
    """Der Prozess mit dem Modell nimmt auch Aufträge an, eine Stelle neu zu schreiben: mit Preset und Schaltern des Laufs.
    Zu jeder Fassung sagt er eine Zeile, und ein Ton, den das Modell nicht kennt, ist eine Meldung und kein Absturz."""
    import json
    from model_service import carry_out
    from rules import load_search_weights
    from style_model import set_preset
    harmonizer = _mending_harmonizer()
    restore = _with_config(TIES_LIKE_BWV=None, MODEL_DIR='/nicht/vorhanden')
    order = {'do': 'rewrite', 'source': _SEARCH_SOURCE, 'setting': _OCTAVES, 'start': 8, 'stop': 16, 'repeats': [],
             'closes': None, 'count': 2, 'seed': 0, 'first': 1, 'known': [], 'preset': 'kuehn',
             'overrides': {'GEN_CANDIDATES': 6, 'SAMPLING_FLOOR': 0.0}}

    def ask(**changes):
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            return carry_out((harmonizer, None), json.dumps({**order, **changes})), printed.getvalue()

    seen, search = [], type(harmonizer).sample

    def sample(self, source, n, **options):
        seen.append((n, C.GEN_CANDIDATES))
        return search(self, source, n, **options)
    type(harmonizer).sample = sample
    try:
        answer, text = ask()
        assert answer['code'] == 0 and len(answer['result']) == 2 and text == '[Fassung 1]\n[Fassung 2]\n'
        assert seen and set(seen) == {(6, 6)} and C.GEN_CANDIDATES != 6, "die Schalter gelten nur für den Auftrag"
        json.dumps(answer)
        old = sounding_tokens(_OCTAVES)
        for number, setting in answer['result']:
            new = sounding_tokens(setting)
            assert number >= 1 and new[:8] == old[:8] and new[16:] == old[16:] and new != old
        assert ask() == (answer, text)
        answer, text = ask(setting=_OCTAVES.replace('G3', 'F#2'))
        assert answer == {'code': 1} and text == 'Diese Töne kennt das Modell nicht: F#2\n'
    finally:
        type(harmonizer).sample = search
        restore()
        load_search_weights('/nicht/vorhanden')
        set_preset('ausgewogen')


# ====== Sätze vergleichen, ändern und sichern (workbench.py) ======

_CHORDS = _setting(_SEARCH_SOURCE, ['G4 E4 C3', *[None] * 3, 'G4 B3 G3', *[None] * 3, 'G4 C4 C3', *[None] * 3,
                                    'G4 B3 G2', *[None] * 3, 'G4 E4 C3', *[None] * 3])


def test_places_have_names():
    """Stellen heißen, wie die Oberfläche zählt: Ein Auftakt ist kein Takt, und seine Schläge zählen vom Taktende her."""
    from notation import read_chorale
    from workbench import pitch_name, place_name
    whole, upbeat = (read_chorale(source, []) for source in (_SEARCH_SOURCE, _SHORT_SOURCE))
    for span, name in {(0, 4): 'Takt 1, Schlag 1', (4, 12): 'Takt 1, Schlag 2 bis 3', (0, 16): 'Takt 1',
                       (0, 20): 'Takt 1 bis 2', (12, 20): 'Takt 1, Schlag 4 bis Takt 2, Schlag 1', (16, 20): 'Takt 2',
                       (16, 18): 'Takt 2, Schlag 1'}.items():
        assert place_name(whole, *span) == name, (span, place_name(whole, *span))
    for span, name in {(0, 4): 'Auftakt, Schlag 3', (0, 8): 'Auftakt', (4, 12): 'Auftakt, Schlag 4 bis Takt 1, Schlag 1',
                       (0, 12): 'Auftakt bis Takt 1'}.items():
        assert place_name(upbeat, *span) == name, (span, place_name(upbeat, *span))
    assert [pitch_name(midi, 0) for midi in (31, 43, 48, 54, 60, 72, 84)] == ['G₁', 'G', 'c', 'fis', 'c′', 'c″', 'c‴']
    assert [pitch_name(midi, -3) for midi in (46, 51, 70)] == ['B', 'es', 'b′'] and pitch_name(59, -6) == 'ces′'


def test_compared_settings_say_what_to_listen_for():
    """Zwei Fassungen: wo sie auseinandergehen, welcher Klang und welche Stimmen dort anders sind. Auf Wunsch zählt nur ein
    anderer Klang; eine andere Umkehrung ist keiner."""
    from workbench import compared
    other = _CHORDS.replace('D5 G4 B3 G3', 'D5 F4 A3 D3').replace('E5 G4 C4 C3', 'E5 G4 C4 E3')
    found = compared(_SEARCH_SOURCE, _CHORDS, other)
    assert found['places'] == [{'start': 4, 'stop': 12, 'where': 'Takt 1, Schlag 2 bis 3', 'text':
                                'G C statt Dm C/e; Bass g c statt d e; Tenor h c′ statt a c′; Alt g′ statt f′ g′'}]
    assert found['notes'] == [[[1, 4], [2, 4], [3, 4], [3, 8]]] * 2
    found = compared(_SEARCH_SOURCE, other, _CHORDS, harmony_only=True)
    assert [(place['start'], place['stop'], place['text']) for place in found['places']] == \
        [(4, 8, 'Dm statt G; Bass d statt g')]
    # bleibt der Bass, steht das dabei; mit einer Zeile endet auch eine Stelle
    source = _SEARCH_SOURCE.replace('E5', 'E5^')
    own, other = (text.replace('E5', 'E5^') for text in (_CHORDS, _CHORDS.replace('C5 G4 E4 C3 ;', 'C5 A4 E4 C3 ;', 1)))
    assert [place['text'] for place in compared(source, own, other, True)['places']] == ['C statt Am/c; Alt anders, der Bass bleibt']
    other = own.replace('G4 C4 C3', 'G4 C4 E3').replace('G4 B3 G2', 'G4 B3 B2')
    assert [(place['start'], place['stop']) for place in compared(source, own, other)['places']] == [(8, 12), (12, 16)]
    # eine lange Stelle nennt nur den Bass, die übrigen Stimmen zählt sie auf
    long = _SEARCH_SOURCE.replace(' | C5^', ' | C5 _ _ _ D5 _ _ _ C5^')
    first = _setting(long, ['G4 E4 C3', *[None] * 3] * 7)
    for low, text in (('C3', 'Alt und Tenor anders, der Bass bleibt'), ('E3', 'Bass c statt e; Alt und Tenor anders')):
        [place] = compared(long, first, first.replace('G4 E4 C3', f'E4 G3 {low}'))['places']
        assert place['where'] == 'Takt 1 bis 2' and place['text'].endswith(text), place
    assert compared(_SEARCH_SOURCE, _CHORDS, _CHORDS) == {'places': [], 'notes': [[], []]}


def test_moved_note():
    """Ein Ton wandert um eine Stufe der Vorzeichnung oder um einen Halbton, ganz gleich, wo man ihn anfasst; alles andere
    bleibt stehen."""
    from workbench import SettingError, checked, moved
    setting, step = moved(_SEARCH_SOURCE, _CHORDS, 3, 6, 1)
    assert step == 4 and setting == _CHORDS.replace('D5 G4 B3 G3', 'D5 G4 B3 A3')
    assert moved(_SEARCH_SOURCE, _CHORDS, 3, 4, -1, chromatic=True)[0] == _CHORDS.replace('B3 G3', 'B3 F#3')
    assert moved(_SEARCH_SOURCE, _CHORDS, 2, 4, 1)[0] == _CHORDS.replace('B3 G3', 'C4 G3')
    assert moved(_SEARCH_SOURCE, _CHORDS, 1, 0, -2)[0] == _CHORDS.replace('C5 G4', 'C5 E4', 1)
    sharp = _SEARCH_SOURCE.replace('C:major', 'G:major')
    assert moved(sharp, _CHORDS, 2, 0, 1)[0] == _CHORDS.replace('C5 G4 E4', 'C5 G4 F#4', 1)
    # der Tenor liegt ab Schritt 8 über den Taktstrich: Er bewegt sich als Ganzes
    assert moved(_SEARCH_SOURCE, _HELD, 2, 18, 1) == (_HELD.replace('E5 G4 C4', 'E5 G4 D4'), 8)
    silent = _setting(_SEARCH_SOURCE, ['G4 R C3', *[None] * 19])
    for setting, voice, step, by, text in ((_CHORDS, 0, 0, 1, 'Alt, Tenor und Bass'), (_CHORDS, 3, 20, 1, 'Alt, Tenor und Bass'),
                                           (silent, 2, 5, 1, 'kein Ton'), (_CHORDS, 3, 12, -10, 'D₁')):
        try:
            moved(_SEARCH_SOURCE, setting, voice, step, by)
        except SettingError as error:
            assert text in str(error), error
        else:
            raise AssertionError(f"erwartet SettingError: {voice}, {step}, {by}")
    assert checked(_SEARCH_SOURCE, _CHORDS) == _CHORDS
    for wrong in (_CHORDS.replace('E5', 'F5'), _CHORDS.replace('G4 B3 G3', 'G4 B3'), _CHORDS + ' C5 G4 E4 C3 ;', '',
                  _CHORDS.replace('B3', '<x>')):
        try:
            checked(_SEARCH_SOURCE, wrong)
        except SettingError:
            pass
        else:
            raise AssertionError(f"hingenommen: {wrong}")


def test_change_of_rule_events():
    """Eine Änderung nennt die Regelereignisse, die dazukommen und die wegfallen, jedes so oft, wie es zählt."""
    from workbench import rule_change, rule_events
    assert rule_change([(4, 'a'), (4, 'a'), (8, 'b')], [[4, 'a'], [8, 'b'], [8, 'b'], [2, 'c']]) == ([(2, 'c'), (8, 'b')], [(4, 'a')])
    before, after = rule_events(_SEARCH_SOURCE, _CHORDS), rule_events(_SEARCH_SOURCE, _OCTAVES)
    new, gone = rule_change(before, after)
    assert (4, 'parallelen_aussenstimmen') in new or (4, 'parallelen') in new, new
    # der gewählte Schlussklang der letzten Zeile ist der Schlusston, an dem der Satz gemessen wird
    assert rule_events(_SEARCH_SOURCE, _CHORDS, [[0, 9, 'm']]) == \
        rule_violation_events(_CHORDS.split(), rule_key(_SEARCH_SOURCE)[0], 9) != before


def test_harmonizer_rejects_wrong_vocabulary():
    """Passt das Vokabular nicht zum Modell (Vorschau-Format an oder aus),
    meldet der Harmonisierer das sofort, statt Unsinn zu erzeugen."""
    from types import SimpleNamespace
    from generation import ChoraleHarmonizer
    harmonizer = _search_harmonizer()
    model = harmonizer.model
    model.config = SimpleNamespace(vocab_size=len(harmonizer.tokenizer) + 5)
    try:
        ChoraleHarmonizer(model, harmonizer.tokenizer, harmonizer.voice_allowed_ids)
    except ValueError as error:
        assert 'load_model_format' in str(error)
    else:
        raise AssertionError("falsches Vokabular wurde nicht bemerkt")
    model.config = SimpleNamespace(vocab_size=len(harmonizer.tokenizer))
    ChoraleHarmonizer(model, harmonizer.tokenizer, harmonizer.voice_allowed_ids)


def test_model_format_from_run_info():
    """Split, Stimmreihenfolge, Vorschau und Datendatei eines Modells kommen
    aus seiner run_info.json (ohne Datei: 'tail', 'SATB', keine Vorschau,
    und wer seine Datendatei nicht nennt, gehört zu config.LEGACY_DATA_FILE).
    Ein Modell im nicht enthaltenen Harmonie-Format wird mit klarer Meldung
    abgelehnt, statt mit falschem Format zu laufen."""
    import json
    import tempfile
    from data_prep import load_model_format
    restore = _with_config(SPLIT='melody', VOICE_ORDER='SBAT', LOOKAHEAD_STEPS=(4, 8, 16),
                           RAW_DATA_FILE=C.RAW_DATA_FILE, VAL_RIEMENSCHNEIDER=C.VAL_RIEMENSCHNEIDER,
                           TEST_RIEMENSCHNEIDER=C.TEST_RIEMENSCHNEIDER, MELODY_ALIGNMENT=C.MELODY_ALIGNMENT)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            assert load_model_format(tmp) == {'SPLIT': 'tail', 'VOICE_ORDER': 'SATB', 'LOOKAHEAD_STEPS': 0,
                                              'RAW_DATA_FILE': C.LEGACY_DATA_FILE, 'MELODY_ALIGNMENT': None,
                                              'VAL_RIEMENSCHNEIDER': (355, 356, 357, 358, 359, 360, 361, 363, 364, 365),
                                              'TEST_RIEMENSCHNEIDER': (366, 367, 369, 370, 371)}
            assert C.VOICE_ORDER == 'SATB' and C.LOOKAHEAD_STEPS == 0 and C.RAW_DATA_FILE == C.LEGACY_DATA_FILE
            saved = {'SPLIT': 'melody', 'VOICE_ORDER': 'SBAT', 'LOOKAHEAD_STEPS': [4, 8, 16], 'NUM_EPOCHS': 1}
            json.dump({'config': saved}, open(os.path.join(tmp, 'run_info.json'), 'w'))
            fmt = load_model_format(tmp)
            assert fmt['SPLIT'] == 'melody' and fmt['VOICE_ORDER'] == 'SBAT' and fmt['LOOKAHEAD_STEPS'] == [4, 8, 16]
            assert C.LOOKAHEAD_STEPS == [4, 8, 16] and 'NUM_EPOCHS' not in fmt
            # ein Modell, das das zweite Maß der Melodiefamilien nicht nennt, ist ohne es geteilt
            assert fmt['MELODY_ALIGNMENT'] is None and C.MELODY_ALIGNMENT is None
            json.dump({'config': dict(saved, MELODY_ALIGNMENT=0.76)}, open(os.path.join(tmp, 'run_info.json'), 'w'))
            assert load_model_format(tmp)['MELODY_ALIGNMENT'] == 0.76 and C.MELODY_ALIGNMENT == 0.76
            json.dump({'config': saved}, open(os.path.join(tmp, 'run_info.json'), 'w'))
            assert load_model_format(tmp)['MELODY_ALIGNMENT'] is None and C.MELODY_ALIGNMENT is None
            assert fmt['RAW_DATA_FILE'] == C.LEGACY_DATA_FILE
            json.dump({'config': dict(saved, RAW_DATA_FILE='daten/andere')},
                      open(os.path.join(tmp, 'run_info.json'), 'w'))
            assert load_model_format(tmp)['RAW_DATA_FILE'] == 'daten/andere' and C.RAW_DATA_FILE == 'daten/andere'
            json.dump({'config': dict(saved, HARMONY_TOKENS=True)}, open(os.path.join(tmp, 'run_info.json'), 'w'))
            try:
                load_model_format(tmp)
            except ValueError as error:
                assert 'HARMONY_TOKENS' in str(error) and 'nicht kennt' in str(error)
            else:
                raise AssertionError("ein Modell im Harmonie-Format wurde nicht abgelehnt")
            json.dump({'config': dict(saved, HARMONY_TOKENS=False)}, open(os.path.join(tmp, 'run_info.json'), 'w'))
            assert load_model_format(tmp)['VOICE_ORDER'] == 'SBAT'      # Läufe aus der Zeit des Formats laden weiter
    finally:
        restore()


def test_model_format_restores_held_out_chorales():
    """Ein Modell, das andere Melodien zurückhält als config.py vorgibt, nennt
    sie in seiner run_info.json. load_model_format setzt sie, damit jedes
    Werkzeug dieses Modell auf seinen zurückgehaltenen Chorälen misst und nicht
    auf denen des Standard-Splits, die es im Training gesehen hat. Ein Modell
    ohne die Angabe bekommt wieder die Choräle aus config.py."""
    import json
    import tempfile
    from bach_likeness import select_chorales
    from data_prep import PINNED_CHORALES, load_model_format, load_raw_dataset, split_chorales
    melodies = _unrelated_melodies(6)
    melodies[2] = [p + 3 for p in melodies[0]]       # Choral 2: die Melodie von Choral 0 in anderer Tonart
    restore = _with_config(SPLIT=C.SPLIT, VOICE_ORDER=C.VOICE_ORDER, LOOKAHEAD_STEPS=C.LOOKAHEAD_STEPS,
                           RAW_DATA_FILE=C.RAW_DATA_FILE, VAL_RIEMENSCHNEIDER=C.VAL_RIEMENSCHNEIDER,
                           TEST_RIEMENSCHNEIDER=C.TEST_RIEMENSCHNEIDER, VAL_CHORALES=1, TEST_CHORALES=2,
                           MELODY_ALIGNMENT=C.MELODY_ALIGNMENT)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path = _toy_data_file(tmp, [5, 9, 7, 8, 6, 4], melodies)
            saved = {'SPLIT': 'melody', 'VOICE_ORDER': 'SBAT', 'LOOKAHEAD_STEPS': [4, 8, 16], 'RAW_DATA_FILE': path}

            def model_dir(name, **more):
                folder = os.path.join(tmp, name)
                os.makedirs(folder)
                json.dump({'config': dict(saved, **more)}, open(os.path.join(folder, 'run_info.json'), 'w'))
                return folder

            other = model_dir('anderer-split', VAL_RIEMENSCHNEIDER=[5], TEST_RIEMENSCHNEIDER=[4])
            fmt = load_model_format(other)
            assert (fmt['VAL_RIEMENSCHNEIDER'], fmt['TEST_RIEMENSCHNEIDER']) == ((5,), (4,))
            assert (C.VAL_RIEMENSCHNEIDER, C.TEST_RIEMENSCHNEIDER) == ((5,), (4,))
            raw = load_raw_dataset()
            split = split_chorales(raw)
            # zurückgehalten: R5 (Choral 0), sein Verwandter (Choral 2) und R4 (Choral 5)
            assert split == {'train': [1, 3, 4], 'val': [0, 2], 'test': [5]}
            measured = [index for index, _, _ in select_chorales(raw, 'heldout')]
            assert measured == [0, 2, 5] and not set(measured) & set(split['train'])
            assert [index for index, _, _ in select_chorales(raw, 'calib')] == [2]
            # ein Modell ohne eigene Angabe: wieder die Choräle aus config.py, nicht die des vorigen Modells
            fmt = load_model_format(model_dir('standard'))
            assert (C.VAL_RIEMENSCHNEIDER, C.TEST_RIEMENSCHNEIDER) == (PINNED_CHORALES['VAL_RIEMENSCHNEIDER'],
                                                                      PINNED_CHORALES['TEST_RIEMENSCHNEIDER'])
            assert fmt['TEST_RIEMENSCHNEIDER'] == (366, 367, 369, 370, 371)
            # ebenso ein Modell, dessen run_info.json die Schlüssel leer nennt (Läufe vor der Festlegung)
            load_model_format(other)
            load_model_format(model_dir('leer', VAL_RIEMENSCHNEIDER=None, TEST_RIEMENSCHNEIDER=None))
            assert C.TEST_RIEMENSCHNEIDER == (366, 367, 369, 370, 371)
    finally:
        restore()


def test_training_seed_fixes_start_weights():
    """Zwei Trainingsläufe mit demselben SEED beginnen mit denselben
    Gewichten, ein anderer SEED mit anderen. Vorher hing der Anfang am Zufall
    des Prozesses, und kein Lauf ließ sich wiederholen."""
    import torch
    from music_tokenizer import MusicTokenizer
    from training import build_model
    tok = MusicTokenizer()
    tok.build_vocab([("4/4 C:major C5 _ |", "C5 G4 E4 C3 ; _ _ _ _ ;")])

    def start_weights(seed, align):
        with tempfile.TemporaryDirectory() as tmp:
            restore = _with_config(MODEL_DIR=os.path.join(tmp, 'neu'), FORCE_RETRAIN=False, TRAIN_FROM_SCRATCH=True,
                                   SEED=seed, ALIGN_METRIC=align, LOOKAHEAD_STEPS=0, SCRATCH_D_MODEL=32,
                                   SCRATCH_D_FF=64, SCRATCH_LAYERS=1, SCRATCH_HEADS=2)
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    model, need_to_train = build_model(tok)
            finally:
                restore()
        assert need_to_train
        return torch.cat([p.detach().flatten() for p in model.parameters()])

    for align in (False, True):
        first = start_weights(7, align)
        torch.manual_seed(12345)      # was der Prozess vorher gewürfelt hat, spielt keine Rolle
        assert torch.equal(first, start_weights(7, align))
        assert not torch.equal(first, start_weights(8, align))


def test_search_lowers_rule_score():
    """Umgewichten und Neuziehen nach den Satzregeln senkt den Regel-Score
    gegenüber unabhängigen Rohproben desselben Modells."""
    import torch
    harmonizer = _search_harmonizer()
    key = (0, 'major')
    restore = _with_config(CONSENSUS_WEIGHT=0.0, SAMPLING_FLOOR=0.0)
    try:
        torch.manual_seed(1)
        raw, _ = harmonizer.sample(_SEARCH_SOURCE, 24, search=False)
        best = []
        for _ in range(4):
            outs, info = harmonizer.sample(_SEARCH_SOURCE, 24, search=True)
            best.append(outs[0])
            assert abs(info['rule_scores'][0] - rule_violation_score(outs[0].split(), key)) < 1e-6, \
                "die mitgeführte Regelsumme stimmt mit der Nachmessung überein"
    finally:
        restore()
    raw_mean = sum(rule_violation_score(o.split(), key) for o in raw) / len(raw)
    search_mean = sum(rule_violation_score(o.split(), key) for o in best) / len(best)
    assert search_mean < 0.7 * raw_mean, (search_mean, raw_mean)


def test_search_closes_on_the_final():
    """Mit einem Gewicht für schluss_nicht_grundton setzen sich in der Suche
    die Partikel durch, deren Schlussklang auf dem Grundton der Tonart steht."""
    import torch
    from rules import feature_counts, rule_key
    harmonizer = _search_harmonizer()
    source = _SEARCH_SOURCE.replace('C:major', 'A:minor')   # derselbe Tonvorrat, Schluss auf a
    key, final = rule_key(source)

    def best_settings(weight):
        weights = dict(RULE_WEIGHTS)
        restore = _with_config(CONSENSUS_WEIGHT=0.0, SAMPLING_FLOOR=0.0)
        try:
            RULE_WEIGHTS.update({name: 0.0 for name in RULE_WEIGHTS})
            RULE_WEIGHTS['schluss_nicht_grundton'] = weight
            torch.manual_seed(3)
            return [harmonizer.sample(source, 24, search=True)[0][0] for _ in range(12)]
        finally:
            restore()
            RULE_WEIGHTS.update(weights)

    def misses(settings):
        return sum(feature_counts(out.split(), key, final)['schluss_nicht_grundton'] for out in settings)

    free, steered = best_settings(0.0), best_settings(6.0)
    assert misses(free) >= 6, "das Spielzeugmodell schließt von sich aus meist nicht auf a"
    assert misses(steered) == 0


def test_search_consensus_sharpens_harmony():
    """Der Konsens-Term bevorzugt den Schlag-Akkord, den die meisten Partikel
    teilen: Mit Konsens stimmen die überlebenden Partikel häufiger überein."""
    import torch
    from particle_search import chord_label
    harmonizer = _search_harmonizer()

    def agreement(weight):
        restore = _with_config(CONSENSUS_WEIGHT=weight, RULE_PENALTY_WEIGHT=0.0, SAMPLING_FLOOR=0.0)
        try:
            torch.manual_seed(2)
            total = 0.0
            for _ in range(3):
                outs, _ = harmonizer.sample(_SEARCH_SOURCE, 24, search=True)
                first = []
                for out in outs:        # Akkord des ersten Schlags: C5 mit den drei Unterstimmen
                    g = target_groups(out)[0]
                    first.append(chord_label([token_to_midi(t) if t != '_' else -1 for t in g]))
                top = max(first.count(label) for label in set(first))
                total += top / len(first)
            return total / 3
        finally:
            restore()

    assert agreement(4.0) > agreement(0.0) + 0.1


def test_search_follows_the_analysis():
    """Mit config.ANALYSIS_DECIDES gewinnen die Partikel, deren Klänge die Analyse der Melodie erwartet; ohne den Schalter
    fragt niemand sie, und die Sätze bleiben Ton für Ton dieselben."""
    import torch
    import implied_harmony
    from particle_search import chord_label
    harmonizer, asked = _search_harmonizer(), []

    def only(label):
        def expected(source, repeats=None, closes=None):
            asked.append(source)
            beats = [s for s, place in enumerate(analyze_source(source)['measure_pos']) if place % 4 == 0]
            labels = [(root, third) for root in range(12) for third in 'Mm-']
            return {beat: {own: 0.0 if own == label else -5.0 for own in labels} for beat in beats}
        return expected

    def settings(**values):
        restore = _with_config(RULE_PENALTY_WEIGHT=0.0, SAMPLING_FLOOR=0.0, **values)
        try:
            torch.manual_seed(2)
            return [out for _ in range(3) for out in harmonizer.sample(_SEARCH_SOURCE, 24, search=True)[0]]
        finally:
            restore()

    def share(outs, label):
        first = [chord_label([token_to_midi(token) if token != '_' else -1 for token in target_groups(out)[0]]) for out in outs]
        return first.count(label) / len(first)

    real = implied_harmony.expected_labels
    plain = settings()
    try:
        for label in ((0, 'M'), (9, 'm')):          # zwei Klänge, in denen das c des ersten Schlags liegt
            implied_harmony.expected_labels = only(label)
            assert settings() == plain and not asked
            followed = settings(ANALYSIS_DECIDES=True, ANALYSIS_WEIGHT=2.0, ANALYSIS_CONSENSUS=0.0)
            assert share(followed, label) > share(settings(CONSENSUS_WEIGHT=0.0), label) + 0.2, label
            assert asked and settings(ANALYSIS_DECIDES=True, ANALYSIS_WEIGHT=0.0) == plain
            asked.clear()
    finally:
        implied_harmony.expected_labels = real


def test_analysis_for_the_search_knows_the_training_only():
    """Was die Analyse der Suche sagt, ist an den Trainingschorälen gezählt: Bachs Sätze der zurückgehaltenen Choräle
    ändern daran nichts."""
    import implied_harmony as harmony
    from data_prep import load_raw_dataset, split_chorales
    if not os.path.exists(C.RAW_DATA_FILE):
        raise SkipTest("Datensatz fehlt")
    raw = load_raw_dataset()
    trained = set(split_chorales(raw)['train'])
    held_out = next(number for number in range(len(raw) // 12) if number not in trained)
    source = raw[12 * held_out + 6][0]
    found = harmony.expected_labels(source)
    layout = harmony.read_chorale(source, [])
    beats = harmony.melody_beats(layout)
    assert sorted(found) == [beat.step for beat in beats if beat.tones[1] is not None]
    assert all(set(labels) == {(root, third) for root in range(12) for third in 'Mm-'} for labels in found.values())
    counted = harmony.Harmonies(own for number, own in enumerate(harmony.bach_layouts(C.RAW_DATA_FILE)) if number in trained)
    shares, tonic = counted.read(layout), layout['tonic']
    for beat, own in zip(beats, shares):
        if beat.step in found:
            major = sum(own[harmony.NUMBER[root, 'Dur']] for root in range(12))
            assert abs(sum(math.exp(found[beat.step][root, 'M']) for root in range(12)) - major) < 1e-9
            assert abs(math.exp(found[beat.step][tonic, 'M']) - own[harmony.NUMBER[0, 'Dur']]) < 1e-12
    assert harmony.expected_labels(source.replace(source.split()[1] + ' ', '')) == {}, "ohne Tonart keine Stufen"
    # Ist ein Schlussklang gewählt, entscheidet dort die Wahl, und die Schläge davor laufen auf ihn zu
    line, beat = next(iter(harmony.closing_beats(layout).items()))
    tone = (beats[beat].tones[1] + tonic) % 12
    led = harmony.expected_labels(source, closes=[(line, (tone + 5) % 12, 'M')])       # der Schlusston als Quinte
    assert set(found) - set(led) == {beats[beat].step} and led[beats[beat - 1].step] != found[beats[beat - 1].step]


def test_rule_bass_repetition():
    start = "C5 G4 E4 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; "
    assert 'bass_wiederholung' in _rules(start + "D5 G4 D4 C3 ; _ _ _ _ ;")       # neu angeschlagen
    assert 'bass_wiederholung' not in _rules(start + "D5 G4 D4 _ ; _ _ _ _ ;")    # gehalten
    assert 'bass_wiederholung' not in _rules(start + "D5 G4 D4 B2 ; _ _ _ _ ;")   # anderer Ton


def test_texture_features():
    """Textur-Merkmale: Einsätze der Unterstimmen nach metrischer Stelle,
    nicht terzgeschichtete Klänge auf dem Schlag und auf der zweiten Achtel."""
    from rules import TEXTURE_NAMES, feature_counts
    target = ("C5 G4 E4 C3 ; _ _ _ _ ; _ _ D4 _ ; _ F4 _ _ ; "     # Schlag: 3 Einsätze; Achtel: 1; Sechzehntel: 1
              "D5 G4 C4 E3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;")       # Schlag: 3 Einsätze, Klang c-d-e-g dissonant
    counts = feature_counts(target.split(), (0, 'major'))
    assert set(TEXTURE_NAMES) <= set(counts)
    assert counts['einsatz_schlag'] == 6
    assert counts['einsatz_achtel'] == 1
    assert counts['einsatz_sechzehntel'] == 1
    assert counts['klang_dissonant_achtel'] == 1     # c-d-g-c'' auf der zweiten Achtel
    assert counts['klang_dissonant_schlag'] == 1
    assert counts['bass_schritt'] == 0 and counts['bass_sprung'] == 1   # Bass c-e: Terz
    assert counts['klang_tonika'] == 1 and counts['klang_dominante'] == 0  # nur der erste Schlag ist ein Terzklang
    cadence = "D5 G4 B3 G2 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; C5 G4 E4 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;"
    for key, tonic, dominant in (((0, 'major'), 1, 1), ((7, 'major'), 1, 0), (None, 0, 0)):
        counts = feature_counts(cadence.split(), key)
        assert (counts['klang_tonika'], counts['klang_dominante']) == (tonic, dominant), key
    walking = "C5 G4 E4 C3 ; _ _ _ _ ; _ _ _ D3 ; _ _ _ _ ; _ _ _ D3 ; _ _ _ _ ; _ _ _ G3 ; _ _ _ _ ;"
    counts = feature_counts(walking.split(), (0, 'major'))
    assert counts['bass_schritt'] == 1 and counts['bass_sprung'] == 1   # c-d Schritt, d-d zählt nicht, d-g Sprung
    assert counts['bass_wiederholung'] == 1
    # erste Zeile: Einsätze auf der zweiten Achtel, bis der Ton nach der Fermate die nächste beginnt
    lines = ("C5 G4 E4 C3 ; _ _ _ _ ; _ _ D4 B2 ; _ _ _ _ ; C5^ G4 E4 C3 ; _ _ _ _ ; _ F4 _ _ ; _ _ _ _ ; "
             "D5 G4 D4 B2 ; _ _ _ _ ; _ _ _ A2 ; _ _ _ _ ;")
    counts = feature_counts(lines.split(), (0, 'major'))
    assert (counts['einsatz_achtel'], counts['einsatz_achtel_zeile1']) == (4, 3)
    state = RuleState((0, 'major'))
    state.advance(("C5^", "E4", "G3", "C3"), True, True)
    later = state.copy()
    later.advance(("D5", "F4", "A3", "D3"), True, False)
    assert state.first_line and not later.first_line and not later.copy().first_line
    # ohne Einsatz auf der zweiten Achtel zählt deren Klang nicht
    held = "C5 G4 D4 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;"
    assert feature_counts(held.split(), (0, 'major'))['klang_dissonant_achtel'] == 0
    assert feature_counts(held.split(), (0, 'major'))['klang_dissonant_schlag'] == 1


def test_search_weights_file():
    """Kalibrierte Gewichte gehören zum Modell: search_weights.json im
    Modellverzeichnis überschreibt die eingebauten Werte, ohne Datei gelten
    wieder die eingebauten."""
    import json
    import tempfile
    from rules import TEXTURE_WEIGHTS, load_search_weights
    builtin = (dict(RULE_WEIGHTS), dict(TEXTURE_WEIGHTS))
    restore = _with_config(SEARCH_WEIGHTS_FILE=None)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            assert load_search_weights(tmp) is None
            json.dump({'rules': {'parallelen': 0.25, 'gibt_es_nicht': 9.0},
                       'texture': {'einsatz_achtel': -0.5}},
                      open(os.path.join(tmp, 'search_weights.json'), 'w'))
            assert load_search_weights(tmp) == os.path.join(tmp, 'search_weights.json')
            assert RULE_WEIGHTS['parallelen'] == 0.25 and 'gibt_es_nicht' not in RULE_WEIGHTS
            assert TEXTURE_WEIGHTS['einsatz_achtel'] == -0.5
            assert RULE_WEIGHTS['kreuzung'] == builtin[0]['kreuzung']
        assert load_search_weights('/nicht/vorhanden') is None
        assert (dict(RULE_WEIGHTS), dict(TEXTURE_WEIGHTS)) == builtin
    finally:
        restore()


def test_calibration_step():
    """Nachstellen der Suchgewichte: Regelgewichte bleiben >= 0, Textur-Gewichte
    dürfen negativ werden; ein Vorzeichenwechsel halbiert den Schritt, und eine
    Abweichung im Zählrauschen wird nur anteilig nachgestellt."""
    from measure_rule_weights import STEP_START, adjust
    weights = {'parallelen': 0.2, 'kreuzung': 0.1, 'einsatz_achtel': 0.0, 'septsprung': 0.5}
    steps = {name: STEP_START for name in weights}
    deviation = {'parallelen': 1.0, 'kreuzung': -1.0, 'einsatz_achtel': -0.5, 'septsprung': 0.3}
    counts = {'parallelen': 99, 'kreuzung': 99, 'einsatz_achtel': 399, 'septsprung': 3}
    adjust(weights, steps, deviation, None, counts)
    assert 0.9 < weights['parallelen'] < 1.0          # zu häufig: Gewicht steigt fast um Schritt x Abweichung
    assert weights['kreuzung'] == 0.0                 # seltener als Bach: Regelgewicht endet bei 0
    assert -0.41 < weights['einsatz_achtel'] < -0.38  # Textur: Merkmal wird belohnt
    assert 0.5 < weights['septsprung'] < 0.58         # 3 Ereignisse: Abweichung 0.3 ist kaum belegt
    flipped = dict(deviation, parallelen=-0.5)
    adjust(weights, steps, flipped, deviation, counts)
    assert steps['parallelen'] == STEP_START / 2 and steps['septsprung'] == STEP_START
    # ein Merkmal einzeln nachstellen: Die übrigen Gewichte und Schritte bleiben, wie sie sind
    before, before_steps = dict(weights), dict(steps)
    adjust(weights, steps, {name: 1.0 for name in weights}, flipped, counts, only={'septsprung'})
    assert weights['septsprung'] > before['septsprung']
    assert {name: weights[name] for name in weights if name != 'septsprung'} \
        == {name: before[name] for name in before if name != 'septsprung'}
    assert steps == before_steps


# ====== Zeilenschlüsse nach Bachs Tabelle (phrase_endings, rules.Ending) ======

# zwei Zeilen mit langen Schlusstönen: Unter jedem beginnt ein weiterer Schlag
_LONG_LINES = "4/4 C:major C5 _ _ _ D5 _ _ _ B4^ _ _ _ _ _ _ _ | C5 _ _ _ D5 _ _ _ C5^ _ _ _ _ _ _ _"
_LEADING = ('major', 'major', 11, 'sonst', -3)      # Zeilenschluss auf dem Leitton, im Sprung erreicht
_FINAL = ('major', 'major', 0, 'letzte', -2)        # Schluss des Chorals auf dem Grundton


def _long_lines(first, second="C5^ G4 E4 C3", then="_ _ _ _"):
    """Satz zu _LONG_LINES: unter dem Leitton erst first, einen Schlag später then."""
    return _quarters("C5 G4 E4 C3", "D5 G4 D4 B2", first, then, "|", "C5 G4 E4 C3", "D5 G4 B3 G2", second, "_ _ _ _")


def _toy_ending_table():
    """Bach, wie ihn die Tests brauchen: Unter dem Leitton schließt er fast
    immer auf der Dominante und kommt von der Tonika, selten auf E-Dur; den
    Choral schließt er auf der Tonika, von der Dominante aus."""
    from phrase_endings import EndingTable
    table = EndingTable()
    for _ in range(18):
        table.add(_LEADING, (7, 'M'), (5, 'M'), 0, 0, False)
    for _ in range(2):
        table.add(_LEADING, (4, 'M'), (8, 'M'), 0, 0, False)
    for _ in range(20):
        table.add(_FINAL, (0, 'M'), (7, 'M'), 0, 4, False)
    return table


def _with_ending_table(table):
    """Setzt die Tabelle, die die Suche und die Kalibrierung benutzen, und
    gibt eine Funktion zum Zurücksetzen zurück."""
    import phrase_endings
    original = phrase_endings.training_table
    phrase_endings.training_table = lambda: table
    return lambda: setattr(phrase_endings, 'training_table', original)


def test_beat_sound():
    """Ein Klang am Zeilenschluss ist (Grundton, Terz) mit seiner Stellung."""
    from rules import beat_sound

    def sound(*pcs):
        mask = 0
        for pc in pcs:
            mask |= 1 << pc
        return beat_sound(mask, pcs[0])

    assert sound(0, 4, 7) == ((0, 'M'), 0)          # C-Dur in Grundstellung
    assert sound(4, 0, 7) == ((0, 'M'), 4)          # Sextakkord: die große Terz im Bass
    assert sound(4, 9, 0) == ((9, 'm'), 7)          # a-Moll als Quartsextakkord
    assert sound(7, 2) == ((7, '-'), 0)             # leere Quinte: Grundton ohne Terz
    assert sound(0, 2, 4) is None                   # kein Terzklang


def test_ending_context_from_the_melody():
    """Der Kontext eines Zeilenschlusses kommt allein aus Melodie und
    Tonart-Token: Sopranstufe, Stelle im Choral, Schritt in den Schlusston."""
    from phrase_endings import beats_under, ending_steps
    contexts = ending_steps(_LONG_LINES, repeats=[])
    assert contexts == {8: _LEADING, 24: _FINAL}
    assert ending_steps(_LONG_LINES, repeats=[[0, 2]])[8][3] == 'wiederholung'
    assert ending_steps(_LONG_LINES, repeats=[[0, 5]])[24][3] == 'letzte'      # der Schluss bleibt der Schluss
    # Kirchentonart: Modus des Tokens und Tongeschlecht der Lesart; die Stufe zählt ab der Tonika der Lesart
    phrygian = ending_steps("4/4 E:phrygian F4 _ _ _ E4^ _ _ _", repeats=[])
    assert phrygian == {4: ('phrygian', 'minor', 7, 'letzte', -1)}
    assert ending_steps(_LONG_LINES.replace('C:major ', ''), repeats=[]) == {}
    # nur unter einem langen Schlusston beginnt noch ein Schlag
    assert beats_under(_LONG_LINES) == {8: (12,), 24: (28,)}
    assert beats_under(_TWO_LINES) == {12: (), 28: ()}


def test_ending_features_count_the_last_chord():
    """Die Regelmaschine meldet je Zeile den Schlussklang, den Weg dorthin und
    die Stellungen. Schlussklang ist der letzte Schlagklang unter dem
    Fermatenton: Ein früherer wird abgelöst und zählt dann nicht mehr."""
    from phrase_endings import observed_endings
    from rules import feature_counts

    def counts(target):
        return feature_counts(target.split(), (0, 'major'))

    # V in Grundstellung. Davor steht derselbe Klang als Sextakkord: Der Weg zählt vom letzten anderen
    # Klang aus, der Tonika (Quartfall, Durklang). In die Tonika am Schluss fällt der Grundton eine Quinte.
    dominant = _long_lines("B4^ G4 D4 G3")
    assert observed_endings(_LONG_LINES, dominant, []) == [
        (_LEADING, (7, 'M'), (5, 'M'), 0, 0, False, False),
        (_FINAL, (0, 'M'), (7, 'M'), 0, 0, False, False)]
    assert counts(dominant)['zeilenschluss_III_dur'] == 0
    # die Stellung des Klangs davor: C-Dur als Sextakkord vor der Dominante
    sixth = dominant.replace("C5 G4 E4 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; D5 G4 D4 B2",
                             "C5 G4 C4 E3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; D5 G4 D4 B2")
    assert observed_endings(_LONG_LINES, sixth, [])[0][3:5] == (0, 4)
    # e-Moll unter dem Leitton: die III. Stufe; zweimal im selben Satz zählt das zweite Mal als Wiederholung
    mediant = _long_lines("B4^ G4 E4 E3")
    assert observed_endings(_LONG_LINES, mediant, [])[0][1:3] == ((4, 'm'), (3, 'M'))
    assert counts(mediant)['zeilenschluss_III_dur'] == 1 and counts(mediant)['zeilenschluss_III_wiederholt'] == 0
    twice = "4/4 C:major B4^ _ _ _ B4^ _ _ _ | C5^ _ _ _"
    setting = _quarters("B4^ G4 E4 E3", "B4^ G#4 E4 E3", "|", "C5^ G4 E4 C3")
    both = feature_counts(setting.split(), (0, 'major'))
    assert both['zeilenschluss_III_dur'] == 2 and both['zeilenschluss_III_wiederholt'] == 1
    assert both['zeilenschluss_III_moll'] == 0
    assert observed_endings(twice, setting, [])[1][2] == (0, 'm'), "e-Moll vor E-Dur: Schritt 0 mit anderer Terz"
    # Bach bewegt die Unterstimmen unter der Fermate weiter: e-Moll, dann G-Dur. Es zählt G-Dur.
    moving = _long_lines("B4^ G4 E4 E3", then="_ _ D4 G3")
    first = observed_endings(_LONG_LINES, moving, [])[0]
    assert first == (_LEADING, (7, 'M'), (9, 'm'), 0, 0, True, False)
    assert counts(moving)['zeilenschluss_III_dur'] == 0
    # unter einem Schlusston ohne weiteren Schlag kann nichts wechseln
    assert observed_endings(_TWO_LINES, _two_lines("B4^ G4 D4 G3"), [])[0][5] is None
    # in Moll ist die III. Stufe die Durparallele
    minor = feature_counts(_quarters("C5^ G4 E4 C3").split(), (9, 'minor'))
    assert minor['zeilenschluss_III_moll'] == 1 and minor['zeilenschluss_III_dur'] == 0


def test_inner_line_on_a_seventh_chord():
    """Endet eine Zeile vor der letzten auf einem Septakkord, zählt das als
    eigenes Merkmal. Nicht gemeint sind eine Septime, die sich unter der
    Fermate auflöst, eine, die erst zwischen den Schlägen hinzutritt, und der
    Schlussklang des Chorals."""
    from phrase_endings import count_table, ending_context, expected_features, observed_endings
    from rules import feature_counts

    def sevenths(setting, endings=ending_context(_LONG_LINES, [], _toy_ending_table())):
        return feature_counts(setting.split(), (0, 'major'), 0, endings)['zeilenschluss_septakkord']

    held = _long_lines("B4^ F4 D4 G3")
    assert sevenths(held) == 1
    assert observed_endings(_LONG_LINES, held, [])[0][1:] == ((7, 'M'), (5, 'M'), 0, 0, False, True)
    assert sevenths(_long_lines("B4^ F4 G3 G3")) == 1, "auch ohne Quinte"
    assert sevenths(_long_lines("B4^ F4 D4 G3", then="_ G4 _ _")) == 0
    assert sevenths(_long_lines("B4^ G4 D4 G3", then="_ F4 _ _")) == 1
    plain = _long_lines("B4^ G4 D4 G3")
    passing = plain.replace("_ _ _ _ ; _ _ _ _ ; |", "_ F4 _ _ ; _ _ _ _ ; |")
    assert passing != plain and sevenths(passing) == 0
    assert sevenths(_long_lines("B4^ G4 D4 G3", second="C5^ E4 B-3 C3")) == 0
    assert sevenths(held, None) == 0, "ohne die Melodie weiß die Regelmaschine nicht, welche Zeile die letzte ist"
    # die Zielrate: der Anteil unter allen Zeilen vor der letzten
    table = count_table([(0, _LONG_LINES, held, []), (1, _LONG_LINES, passing, []), (2, _LONG_LINES, passing, []),
                         (3, _LONG_LINES, _long_lines("B4^ G4 D4 G3", second="C5^ E4 B-3 C3"), [])])
    assert table.sevenths == [1, 4]
    assert table.seventh_share(_LEADING) == 0.25 and table.seventh_share(_FINAL) == 0.0
    assert expected_features(_LONG_LINES, [], table)['zeilenschluss_septakkord'] == 0.25


def test_ending_features_cost_what_the_table_says():
    """Mit Bachs Tabelle zählt jeder Zeilenschluss, wie ungewöhnlich sein
    Klang und der Weg dorthin sind (Nats); ein abgelöster Klang kostet nichts
    mehr."""
    from phrase_endings import ending_context
    from rules import feature_counts
    table = _toy_ending_table()
    endings = ending_context(_LONG_LINES, [], table)

    def nats(target):
        counted = feature_counts(target.split(), (0, 'major'), None, endings)
        return counted['zeilenschluss_stufe'], counted['zeilenschluss_weg']

    leading, final = table.chord_costs(_LEADING), table.chord_costs(_FINAL)
    usual = nats(_long_lines("B4^ G4 D4 G3"))
    assert abs(usual[0] - (leading[7, 'M'] + final[0, 'M'])) < 1e-9
    assert abs(usual[1] - (table.route_costs(_LEADING, (7, 'M'))[5, 'M']
                           + table.route_costs(_FINAL, (0, 'M'))[7, 'M'])) < 1e-9
    rare = nats(_long_lines("B4^ G#4 E4 E3"))
    assert rare[0] - usual[0] > 1.5, "E-Dur unter dem Leitton ist bei diesem Bach selten"
    never = nats(_long_lines("B4^ G4 E4 E3"))
    assert never[0] > rare[0], "e-Moll setzt er dort nie"
    # e-Moll, das unter der Fermate in die Dominante weitergeht, kostet nur den ungewohnten Weg
    moving = nats(_long_lines("B4^ G4 E4 E3", then="_ _ D4 G3"))
    assert abs(moving[0] - usual[0]) < 1e-9 and moving[1] > usual[1]
    # ohne Tabelle zählen nur die Schlüsse auf der III. Stufe
    assert feature_counts(_long_lines("B4^ G4 D4 G3").split(), (0, 'major'))['zeilenschluss_stufe'] == 0


def test_ending_feature_rare_route():
    """Ein Zeilenschluss über einen Weg, den Bach fast nie geht, zählt als
    eigenes Merkmal: nur mit Bachs Tabelle, und nur für den Klang, mit dem die
    Zeile am Ende schließt. Wo die Zeile einen Teil des Chorals beschließt
    (letzte Zeile, vor dem Wiederholungszeichen), zählt ein zweites Merkmal:
    Bach geht dort viel seltener einen ungewohnten Weg als im Inneren."""
    from phrase_endings import ending_context
    from rules import CLOSING_PLACES, RARE_ROUTE, Ending, feature_counts
    table = _toy_ending_table()
    endings = ending_context(_LONG_LINES, [], table)
    routes = table.route_probabilities(_LEADING, (7, 'M'))
    assert routes[5, 'M'] > 0.8 and routes[7, 'm'] < RARE_ROUTE and routes[9, 'm'] < RARE_ROUTE

    def rare(target, with_table=True, contexts=endings):
        """(seltene Wege im Inneren, seltene Wege an Teilschlüssen)"""
        counted = feature_counts(target.split(), (0, 'major'), None, contexts if with_table else None)
        return counted['zeilenschluss_weg_selten'], counted['teilschluss_weg_selten']

    usual = _long_lines("B4^ G4 D4 G3")                         # in die Dominante von der Tonika aus
    from_d_minor = usual.replace("D5 G4 D4 B2", "D5 A4 F4 D3")  # von d-Moll aus: bei diesem Bach nie
    assert rare(usual) == (0, 0) and rare(from_d_minor) == (1, 0)
    assert rare(from_d_minor, with_table=False) == (0, 0), "ohne Tabelle ist kein Weg selten"
    # e-Moll, das unter der Fermate in die Dominante weitergeht: der Weg von e-Moll aus zählt
    assert rare(_long_lines("B4^ G4 E4 E3", then="_ _ D4 G3")) == (1, 0)
    # ein ungewohnter Weg in den Schluss des Chorals (von d-Moll in die Tonika) zählt als Teilschluss,
    # ebenso der in die Zeile vor einem Wiederholungszeichen
    assert CLOSING_PLACES == ('letzte', 'wiederholung')
    assert rare(usual.replace("D5 G4 B3 G2", "D5 A4 F4 D3")) == (0, 1)
    before_repeat = ending_context(_LONG_LINES, [[0, 2]], table)
    assert [ending.closing for ending in before_repeat.values()] == [True, True]
    assert [ending.closing for ending in endings.values()] == [False, True]
    assert rare(from_d_minor, contexts=before_repeat) == (0, 1)
    # im Preis eines Schlussklangs steht das Gewicht des Merkmals genau dann, wenn der Weg selten ist
    ending = Ending(_LEADING, 0, table)
    only_rare = (0.0, 0.0, None, 0.0, 2.5)
    assert ending.cost((7, 'M'), (0, 'M'), None, only_rare) == 0.0
    assert ending.cost((7, 'M'), (2, 'm'), None, only_rare) == 2.5


def test_rare_route_target_comes_from_other_melodies():
    """Wie oft Bach einen seltenen Weg geht, zählt eine Kreuzprobe über die
    Melodiefamilien: je Familie gegen die Tabelle aus allen anderen. Die
    Tabelle aus allen Chorälen kennt jeden ihrer Wege und erwartete zu wenig."""
    from phrase_endings import count_table, expected_features, rare_route_factor
    usual = _long_lines("B4^ G4 D4 G3")
    from_d_minor = usual.replace("D5 G4 D4 B2", "D5 A4 F4 D3")
    chorales = [(number, _LONG_LINES, usual, []) for number in range(30)] + [(30, _LONG_LINES, from_d_minor, [])]
    families = [number // 10 for number in range(30)] + [3]      # drei Familien wie üblich, eine eigene
    factors = rare_route_factor(chorales, families)
    factor, counted, expected = factors[False]                   # die Zeilen im Inneren des Chorals
    assert counted == 1, "nur der Weg der eigenen Familie ist den anderen fremd"
    assert expected > 0 and abs(factor - counted / expected) < 1e-12
    # getrennt gezählt: In den Schluss des Chorals geht dieser Bach nie einen seltenen Weg
    assert factors[True][:2] == (0.0, 0.0) and factors[True][2] > 0
    assert rare_route_factor(chorales[:30], families[:30])[False][:2] == (0.0, 0.0)
    assert rare_route_factor([], []) == {False: (1.0, 0.0, 0.0), True: (1.0, 0.0, 0.0)}, \
        "nichts gezählt: wie die Tabelle es erwartet"
    # das Ziel der Kalibrierung: der Anteil nach der Tabelle mal dem Faktor für die Stelle
    table = count_table(chorales)
    plain = expected_features(_LONG_LINES, [], table)
    inside, closing = plain['zeilenschluss_weg_selten'], plain['teilschluss_weg_selten']
    assert abs(inside - table.rare_route_share(_LEADING)) < 1e-12
    assert abs(closing - table.rare_route_share(_FINAL)) < 1e-12 and closing > 0
    table.rare_factor, table.closing_rare_factor = 1.5, 0.5
    scaled = expected_features(_LONG_LINES, [], table)
    assert abs(scaled['zeilenschluss_weg_selten'] - 1.5 * inside) < 1e-12
    assert abs(scaled['teilschluss_weg_selten'] - 0.5 * closing) < 1e-12
    # vor einem Wiederholungszeichen ist auch die erste Zeile ein Teilschluss
    repeated = expected_features(_LONG_LINES, [[0, 2]], table)
    assert repeated['zeilenschluss_weg_selten'] == 0.0 and repeated['teilschluss_weg_selten'] > 0.5 * closing


def test_stored_settings_measured_at_the_table():
    """Nachmessen einer Messdatei an der Tabelle: Schlüsse auf der III. Stufe
    und über einen seltenen Weg, für die Sätze, als Ziel nach der Tabelle und
    für Bachs eigenen Satz, nach Lesart, Sopranstufe und Stelle."""
    import contextlib
    import io
    import json
    from phrase_endings import measure_settings, print_measurement
    table = _toy_ending_table()
    table.rare_factor = 2.0
    usual = _long_lines("B4^ G4 D4 G3")
    from_d_minor = usual.replace("D5 G4 D4 B2", "D5 A4 F4 D3")
    mediant = _long_lines("B4^ G#4 E4 E3")
    with tempfile.TemporaryDirectory() as tmp:
        data_file = os.path.join(tmp, 'daten')
        json.dump([[_LONG_LINES, usual]] * 12, open(data_file, 'w'))
        json.dump({'chorales': [{'riemenschneider': 7, 'bwv': '1', 'title': 'Probe'}], 'excluded': []},
                  open(C.chorale_index_file(data_file), 'w'))
        restore = _with_config(RAW_DATA_FILE=data_file)
        try:
            sums = measure_settings([{'src': _LONG_LINES, 'outs': [usual, from_d_minor, mediant], 'bach': usual}], table)
        finally:
            restore()
    everything, leading = sums['alle',], sums['major', 11]
    assert set(sums) == {('alle',), ('major',), ('major', 11), ('major', 0), ('major', 'sonst'), ('major', 'letzte')}
    assert everything['satz', 'n'] == 6 and everything['bach', 'n'] == 2
    assert leading['satz', 'n'] == 3 and leading['satz', 'III'] == 1 and leading['bach', 'III'] == 0
    assert leading['satz', 'selten'] == 2, "von d-Moll in die Dominante, und der Weg nach E-Dur, den die Tabelle nicht kennt"
    assert leading['bach', 'selten'] == 0 and sums['major', 0]['satz', 'selten'] == 0
    assert abs(leading['ziel', 'III'] - 3 * table.third_share(_LEADING)) < 1e-9
    assert abs(leading['ziel', 'selten'] - 3 * 2.0 * table.rare_route_share(_LEADING)) < 1e-9
    assert abs(everything['satz', 'klang'] - sum(sums[name]['satz', 'klang'] for name in (('major', 11), ('major', 0)))) < 1e-9
    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        print_measurement(sums, minimum=3)
    lines = printed.getvalue().splitlines()
    assert [line.split('  ')[1] for line in lines[1:]] == [
        'alle', 'Lesart Dur', 'Lesart Dur, Sopran 1', 'Lesart Dur, Sopran 7', 'Dur, letzte Zeile', 'Dur, sonst']
    assert '33.3 / ' in lines[4] and '66.7 / ' in lines[4]


def test_ending_table_smoothing():
    """Die Tabelle glättet von grob nach fein: Ein seltener Kontext erbt vom
    gröberen, nichts ist unmöglich, und was Bach nie tut, kostet höchstens,
    was der Boden unter den Anteilen zulässt."""
    import math
    from phrase_endings import CHORD_FLOOR, CHORDS, ROUTE_FLOOR, ROUTES, EndingTable
    table = _toy_ending_table()
    shares = table.chord_probabilities(_LEADING)
    assert abs(sum(shares.values()) - 1.0) < 1e-9 and set(shares) == set(CHORDS)
    assert 0.8 < shares[7, 'M'] < 0.9 and 0.08 < shares[4, 'M'] < 0.12
    lowest = CHORD_FLOOR / len(CHORDS)
    assert lowest <= shares[4, 'm'] < 0.01 and shares[None] >= lowest
    assert max(table.chord_costs(_LEADING).values()) <= -math.log(lowest) + 1e-9
    routes = table.route_probabilities(_LEADING, (7, 'M'))
    assert abs(sum(routes.values()) - 1.0) < 1e-9 and set(routes) == set(ROUTES)
    assert routes[5, 'M'] > 0.7 and routes[7, 'M'] >= ROUTE_FLOOR / len(ROUTES)
    # derselbe Schluss vor einem Wiederholungszeichen kam nie vor: Er erbt von 'Lesart und Sopranstufe'
    unseen = table.chord_probabilities(('major', 'major', 11, 'wiederholung', -3))
    assert unseen[7, 'M'] > 0.6
    # ein Kontext, den nur die Lesart mit etwas Gezähltem verbindet, mischt alle Schlüsse in Dur
    other = table.chord_probabilities(('major', 'major', 4, 'sonst', 2))
    assert other[0, 'M'] > other[7, 'M'] > other[4, 'M'] > lowest
    assert table.chord_probabilities(('minor', 'minor', 0, 'sonst', 2))[0, 'M'] < 0.05      # Moll kennt er nicht
    # Anteil der III. Stufe (in Dur die Mediante) und Stellungen
    assert abs(table.third_share(_LEADING) - shares[4, 'M'] - shares[4, 'm'] - shares[4, '-']) < 1e-12
    final_positions, before_positions = dict(table.position_shares(True)), dict(table.position_shares(False))
    assert final_positions[0] > 0.7 and abs(sum(final_positions.values()) - 1.0) < 1e-9
    assert table.position_shares(False)[0][0] == 0 and before_positions[4] > 0.3 > before_positions[7] > 0
    # eine leere Tabelle weiß nichts: alles gleich wahrscheinlich
    empty = EndingTable().chord_probabilities(_LEADING)
    assert max(empty.values()) - min(empty.values()) < 1e-12


def test_ending_table_counts_moves_under_the_fermata():
    """Wie oft der Klang unter dem Fermatenton noch wechselt, zählt die
    Tabelle unter den Zeilen, in denen dort ein weiterer Schlag beginnt."""
    from phrase_endings import EndingTable, count_table
    table = EndingTable()
    for _ in range(3):
        table.add(_FINAL, (0, 'M'), (7, 'M'), 0, 0, True)
    for _ in range(9):
        table.add(_FINAL, (0, 'M'), (7, 'M'), 0, 0, False)
    for _ in range(30):
        table.add(_LEADING, (7, 'M'), (5, 'M'), 0, 0, None)     # kurzer Schlusston: zählt hier nicht mit
    assert table.moves == [3, 12]
    assert 0.24 < table.move_share(_FINAL) < 0.26
    assert table.move_share(_LEADING) == 0.25, "ohne eigene Zählung gilt der Anteil über alle Zeilen"
    assert EndingTable().move_share(_FINAL) == 0.0
    # aus Sätzen gezählt: einmal wechselt der Klang unter dem Leitton, einmal nicht
    counted = count_table([(0, _LONG_LINES, _long_lines("B4^ G4 E4 E3", then="_ _ D4 G3"), []),
                           (1, _LONG_LINES, _long_lines("B4^ G4 D4 G3"), [])])
    assert counted.moves == [1, 4] and counted.chorales == [0, 1] and counted.endings == 4


def _toy_fermata_file(folder, numbers, melodies, repeats=None):
    """Datendatei wie _toy_data_file, aber mit Zeilenschlüssen: je Melodie
    eine Fermate auf dem zehnten und auf dem letzten Ton, beide über einem
    C-Dur-Klang; repeats nennt Wiederholungszeichen je Nummer ({5: [[0, 9]]}).
    Returns: Pfad der Datendatei."""
    import json
    names = ['C', 'C#', 'D', 'E-', 'E', 'F', 'F#', 'G', 'G#', 'A', 'B-', 'B']
    data = []
    for melody in melodies:
        melody = melody[:9] + [67] + melody[10:-1] + [72]
        notes = [f"{names[p % 12]}{p // 12 - 1}{'^' if k in (9, len(melody) - 1) else ''}"
                 for k, p in enumerate(melody)]
        source = '4/4 C:major ' + ' '.join(f"{note} _ _ _" for note in notes)
        target = ' '.join(f"{note} E4 G3 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;" for note in notes)
        data.extend([[source, target]] * 12)
    path = os.path.join(folder, 'daten')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f)
    with open(C.chorale_index_file(path), 'w', encoding='utf-8') as f:
        json.dump({'chorales': [{'riemenschneider': n, 'bwv': str(100 + n), 'title': f'Choral {n}',
                                 **({'repeats': repeats[n]} if repeats and n in repeats else {})} for n in numbers],
                   'excluded': []}, f)
    return path


def test_ending_table_counts_training_chorales_only():
    """Die Tabelle der Suche stammt allein aus den Trainingschorälen: Bachs
    Satz eines zurückgehaltenen Chorals ändert sie nicht, der eines
    Trainingschorals schon. Gerät ein zurückgehaltener Choral in die Zählung,
    bricht sie ab."""
    import data_prep
    import phrase_endings as pe
    restore = _with_config(SPLIT='melody', VAL_RIEMENSCHNEIDER=(3,), TEST_RIEMENSCHNEIDER=(7,),
                           VAL_CHORALES=1, TEST_CHORALES=1)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            restore_file = _with_config(RAW_DATA_FILE=_toy_fermata_file(tmp, list(range(1, 9)), _unrelated_melodies(8)))
            try:
                raw = data_prep.load_raw_dataset()
                split = data_prep.split_chorales(raw)
                held = set(split['val']) | set(split['test'])
                assert len(held) == 2 and len(split['train']) == 6
                pe._TABLES.clear()
                table = pe.training_table()
                assert sorted(table.chorales) == sorted(split['train']) and not held & set(table.chorales)
                assert table.endings == 12 and pe.training_table() is table, "je Datendatei und Split einmal gezählt"

                def recount(index):
                    """Zählt neu, nachdem der Schlussklang in Bachs Satz dieses Chorals verschwunden ist."""
                    changed = [list(pair) for pair in raw]
                    entry = changed[12 * index + data_prep.ORIGINAL_KEY]
                    assert "C5^ E4 G3 C3" in entry[1]
                    entry[1] = entry[1].replace("C5^ E4 G3 C3", "C5^ R R R")
                    return pe.count_table(pe.training_chorales(changed))

                def content(counted):
                    return [dict(level) for level in counted.chord_counts]

                held_index, train_index = sorted(held)[0], split['train'][0]
                assert content(recount(held_index)) == content(table)
                assert content(recount(train_index)) != content(table)
                assert recount(held_index).rare_route_share(_FINAL) == table.rare_route_share(_FINAL)
                # der Wächter: ein Split, der einen zurückgehaltenen Choral auch ins Training legt
                original = data_prep.split_chorales
                data_prep.split_chorales = lambda raw, *args: dict(split, train=split['train'] + [held_index])
                try:
                    try:
                        pe.training_chorales(raw)
                        raise AssertionError("ein zurückgehaltener Choral ging in die Zählung ein")
                    except ValueError as error:
                        assert 'zurückgehalten' in str(error)
                finally:
                    data_prep.split_chorales = original
            finally:
                restore_file()
                pe._TABLES.clear()
    finally:
        restore()


def test_ending_table_of_the_real_split():
    """An der Datendatei des Projekts: Kein zurückgehaltener Choral und keine
    Melodie eines zurückgehaltenen Chorals steht in der Tabelle der Suche."""
    import data_prep
    import phrase_endings as pe
    if not os.path.exists(C.RAW_DATA_FILE):
        return
    raw = data_prep.load_raw_dataset()
    split = data_prep.split_chorales(raw)
    held = set(split['val']) | set(split['test'])
    table = pe.training_table()
    counted = set(table.chorales)
    assert counted == set(split['train']) and not counted & held
    assert table.endings > 1500
    # bei einer Melodie, die die Tabelle nicht kennt, geht Bach im Inneren des Chorals öfter einen seltenen
    # Weg, als sie erwartet, und an den Teilschlüssen viel seltener
    assert 1.2 < table.rare_factor < 1.9
    assert 0.2 < table.closing_rare_factor < 0.7
    family_of = {index: number for number, family in enumerate(data_prep.melody_families(raw)) for index in family}
    assert not {family_of[index] for index in counted} & {family_of[index] for index in held}


def test_expected_ending_features():
    """Zielwerte der Kalibrierung: was Bachs Tabelle für die Zeilenschlüsse
    einer Melodie erwarten lässt. Bachs Satz dieser Melodie geht nicht ein."""
    from phrase_endings import entropy, expected_features, independent_repeats
    table = _toy_ending_table()
    expected = expected_features(_LONG_LINES, [], table)
    leading, final = table.chord_probabilities(_LEADING), table.chord_probabilities(_FINAL)
    assert abs(expected['zeilenschluss_stufe'] - entropy(leading) - entropy(final)) < 1e-9
    assert expected['zeilenschluss_weg'] > 0
    share = table.third_share(_LEADING) + table.third_share(_FINAL)
    assert abs(expected['zeilenschluss_III_dur'] - share) < 1e-9 and expected['zeilenschluss_III_moll'] == 0
    assert 0.08 < expected['zeilenschluss_III_dur'] < 0.15
    # weitere Schlüsse auf der III. Stufe: Erwartungswert minus Wahrscheinlichkeit für mindestens einen
    assert abs(independent_repeats([0.5, 0.5]) - 0.25) < 1e-12 and independent_repeats([0.3]) < 1e-12
    assert 0 < expected['zeilenschluss_III_wiederholt'] < 0.01
    assert table.repeat_factor('major') == 1.0, "nichts gezählt: wie unabhängige Zeilen"


def test_ending_lookahead_values():
    """Vorausschau am Zeilenschluss: was ein Kandidat zu erwarten hat, bevor
    der Schlussklang steht, und solange er unter der Fermate noch wechseln
    darf."""
    import math
    from rules import Ending
    table = _toy_ending_table()
    ending = Ending(_LEADING, 0, table)
    weights = (1.0, 1.0, None, 0.0, 0.0)
    tonic, dominant, mediant = (0, 'M'), (7, 'M'), (4, 'M')
    # die Kosten des Schlussklangs: Stufe und Weg nach der Tabelle; derselbe Klang davor zählt nicht als Weg
    usual = ending.cost((7, 'M'), tonic, None, weights)
    assert abs(usual - sum(ending.costs((7, 'M'), (5, 'M')))) < 1e-9
    assert ending.cost((7, 'M'), dominant, tonic, weights) == usual
    assert ending.cost((4, 'M'), tonic, None, weights) > usual + 1.5
    # vor der Fermate: Von der Tonika aus ist der Schluss billig, von fis-Moll aus teuer
    assert ending.ahead(tonic, None, weights) < ending.ahead((6, 'm'), None, weights) - 1.0
    # die Schlussregel: am Schluss des Chorals kostet jeder Klang neben dem Grundton und jede Umkehrung
    home = (0.0, 0.0, 0, 5.0, 0.0)
    final = Ending(_FINAL, 0, table)
    assert final.cost((0, 'M'), dominant, None, home) == 0.0
    assert final.cost((0, 'M'), dominant, None, home, position=4) == 5.0
    assert final.cost((9, 'm'), dominant, None, home) == 5.0
    # unter der Fermate: Bach wechselt den Klang dort nie (move 0): Der liegende Klang gilt
    assert ending.move == 0.0 and ending.under(7.0, mediant, tonic, weights) == 7.0
    # wechselt er in jeder vierten Zeile, kostet ein teurer Zwischenklang nur noch die Aussicht weiterzugehen
    ending.move = 0.25
    relieved = ending.under(7.0, mediant, tonic, weights)
    assert abs(relieved + math.log(0.75 * math.exp(-7.0) + 0.25 * math.exp(-ending.ahead(mediant, tonic, weights)))) < 1e-9
    assert relieved < 7.0 and ending.under(0.1, dominant, tonic, weights) < 0.5
    # der Bass allein: Unter der Fermate ist g (Grundton der Dominante) billiger als e, davor c billiger als fis
    ending.move = 0.0
    assert ending.bass_final(7, tonic, None, weights) < ending.bass_final(4, tonic, None, weights) - 1.0
    assert ending.bass_ahead(0, None, None, weights) < ending.bass_ahead(6, None, None, weights) - 0.5
    assert ending.bass_under(7, tonic, None, weights) == ending.bass_final(7, tonic, None, weights)


def test_ending_price_of_a_candidate_chord():
    """Was ein Klang auf dem nächsten Schlag einen Kandidaten am Zeilenschluss
    kostet: Damit lenkt die Suche Alt und Tenor."""
    from rules import TEXTURE_WEIGHTS, Ending, RuleState, beat_sound
    table = _toy_ending_table()
    ending = Ending(_LEADING, 0, table)
    weights = (1.0, 1.0, None, 0.0, 0.0)
    features = dict.fromkeys(TEXTURE_WEIGHTS, 0.0)
    state = RuleState((0, 'major'))
    for group in _quarters("C5 G4 E4 C3").split(' ; ')[:4]:
        state.advance(tuple(group.split()[:4]), group == "C5 G4 E4 C3", False)
    assert state.heard == (0, 'M') and state.heard_position == 0

    def sound(*pcs):
        mask = 0
        for pc in pcs:
            mask |= 1 << pc
        return beat_sound(mask, pcs[0])

    g_major, e_major, e_minor = sound(7, 11, 2), sound(4, 8, 11), sound(4, 7, 11)
    close = state.ending_price(ending, weights, features, g_major, 'schluss')
    assert abs(close - ending.cost((7, 'M'), (0, 'M'), None, weights)) < 1e-9
    assert state.ending_price(ending, weights, features, e_major, 'schluss') > close + 1.5
    # die Schlüsse auf der III. Stufe kosten ihr eigenes Gewicht dazu
    features['zeilenschluss_III_dur'] = 2.0
    assert abs(state.ending_price(ending, weights, features, e_major, 'schluss')
               - ending.cost((4, 'M'), (0, 'M'), None, weights) - 2.0) < 1e-9
    assert state.ending_price(ending, weights, features, g_major, 'schluss') == close
    # der Schlag vor der Fermate: was von diesem Klang aus zu erwarten ist; ohne Terzklang bleibt es beim alten
    assert state.ending_price(ending, weights, features, e_minor, 'davor') == ending.ahead((4, 'm'), (0, 'M'), weights)
    assert state.ending_price(ending, weights, features, None, 'davor') == ending.ahead((0, 'M'), None, weights)
    # ein Schlag unter der Fermate, dem noch einer folgt: wie Ending.under
    ending.move = 0.5
    price = state.ending_price(ending, weights, features, e_minor, 'offen')
    assert price < state.ending_price(ending, weights, features, e_minor, 'schluss')


def test_steered_draw_keeps_the_target():
    """Gelenkter Vorschlag: Gezogen wird aus der Verteilung des Modells mal
    einem Faktor je Token, und der Ausgleich im Partikelgewicht hebt den
    Faktor wieder auf. Gewichtet mit dem Ausgleich haben die gezogenen Töne
    wieder die Häufigkeit des ungelenkten Samplings."""
    import torch
    harmonizer, tok, tb = _toy_harmonizer()
    n = 200000
    names = ('_', 'F4', 'G4', 'A4', 'B4')
    ids = [tok.convert_tokens_to_ids(name) for name in names]
    p = torch.zeros(n, len(tok))
    for token_id, share in zip(ids, (0.6, 0.2, 0.1, 0.07, 0.03)):
        p[:, token_id] = share
    factor = torch.ones(n, len(tok))
    for token_id, value in zip(ids, (0.05, 1.0, 0.2, 3.0, 1.0)):     # Halten wird selten, A4 häufig
        factor[:, token_id] = value
    restore = _with_config(PITCH_TEMPERATURE=0.75, PITCH_TOP_P=1.0, HOLD_BIAS=0.0)
    try:
        torch.manual_seed(0)
        plain = harmonizer._pick(p, tb)
        token, balance = harmonizer._pick(p, tb, factor)
    finally:
        restore()
    assert balance.shape == (n,)
    weight = torch.exp(balance)
    steered_hold = float((token == ids[0]).float().mean())
    assert steered_hold < 0.15 < 0.55 < float((plain == ids[0]).float().mean()), "der Faktor lenkt wirklich"
    assert float((token == ids[3]).float().mean()) > 2 * float((plain == ids[3]).float().mean())
    for token_id in ids:
        target = float((plain == token_id).float().mean())
        weighted = float((weight * (token == token_id)).sum() / n)
        assert abs(weighted - target) < 0.02, (token_id, weighted, target)
    # ein Faktor von überall 1 lenkt nicht: dieselben Zufallszahlen, dieselben Tokens (bis auf Rundung)
    torch.manual_seed(5)
    first = harmonizer._pick(p, tb)
    torch.manual_seed(5)
    again, balance = harmonizer._pick(p, tb, torch.ones(n, len(tok)))
    assert float((first != again).float().mean()) < 1e-4 and float(balance.abs().max()) < 1e-5


def test_chosen_close_costs():
    """Ein gewählter Schlussklang kostet nichts, wie selten er bei Bach auch
    ist, und jeder andere MISSED_WISH, ebenso derselbe in Umkehrung oder mit
    einer Septime. Das steht unter einem eigenen Merkmal; die übrigen Zeilen
    zählen wie zuvor."""
    from phrase_endings import ending_context
    from rules import MISSED_WISH, WISHED, ending_weight, feature_counts, search_cost
    table, key, closes = _toy_ending_table(), (0, 'major'), [(0, 4, 'M')]
    free, chosen = (list(ending_context(_LONG_LINES, [], table, wishes).values()) for wishes in (None, closes))
    assert [ending.wish for ending in free] == [None, None] and [ending.wish for ending in chosen] == [(4, 'M'), None]
    assert chosen[1].chords == free[1].chords and chosen[1].move == free[1].move
    assert set(chosen[0].chords.values()) == {0.0, MISSED_WISH} and chosen[0].chords[4, 'M'] == 0.0
    assert free[0].chords[4, 'M'] > 1.5 and chosen[0].move == 0.0

    def counted(first, then="_ _ _ _"):
        tokens, contexts = _long_lines(first, then=then).split(), ending_context(_LONG_LINES, [], table, closes)
        counts, usual = feature_counts(tokens, key, 0, contexts), feature_counts(tokens, key, 0, dict(zip((8, 24), free)))
        missed = counts.pop(WISHED, 0.0)
        assert {name for name in usual if counts[name] != usual[name]} <= {'zeilenschluss_stufe'}, "sonst ändert sich nichts"
        assert usual['zeilenschluss_stufe'] - counts['zeilenschluss_stufe'] > 0.0, "die Gewohnheit zählt hier nicht mehr"
        cost, _ = search_cost(tokens, key, 0, contexts)
        plain, _ = search_cost(tokens, key, 0, dict(zip((8, 24), free)))
        shift = sum(TEXTURE_WEIGHTS[name] * (counts[name] - usual[name]) for name in TEXTURE_WEIGHTS)
        assert abs(cost - plain - shift - missed) < 1e-9, "das Merkmal wiegt 1"
        return missed

    assert ending_weight(WISHED) == 1.0 and ending_weight('klang_tonika') == TEXTURE_WEIGHTS['klang_tonika']
    assert counted("B4^ G#4 E4 E3") == 0.0
    assert counted("B4^ G4 D4 G3") == counted("B4^ G4 E4 E3") == MISSED_WISH, "G-Dur und e-Moll sind nicht gewählt"
    assert counted("B4^ E4 E4 G#3") == MISSED_WISH and counted("B4^ G#4 D4 E3") == MISSED_WISH, "Umkehrung und Septime"
    assert counted("B4^ F#4 E4 E3") == MISSED_WISH, "auch ein Klang ohne Terz trifft ihn nicht"
    # unter dem langen Ton zählt, was am Ende steht
    assert counted("B4^ G4 E4 E3", then="_ G#4 _ _") == 0.0 and counted("B4^ G#4 E4 E3", then="_ G4 _ _") == MISSED_WISH
    # der Schlusston des Chorals ist dann der Grundton des gewählten Klangs
    last = list(ending_context(_LONG_LINES, [], table, [(1, 9, 'm')]).values())[1]
    assert last.final(0) == 9 and free[1].final(0) == 0 and last.wish == (9, 'm')
    assert ending_context(_LONG_LINES.replace('C:major', 'G:major'), [], table, [(0, 4, 'M')])[8].wish == (9, 'M'), \
        "gewählt ist die Tonklasse, gerechnet wird mit der Stufe"
    assert not chosen[0].missed((4, 'M'), 0, False) and not free[0].missed((7, 'M'), 4, True)
    assert chosen[0].missed((4, 'M'), 4, False) and chosen[0].missed((4, 'M'), 0, True) and chosen[0].missed(None, None, 0)


def test_chosen_close_steers_each_voice():
    """Unter der Fermate passt ein Ton nur, wenn er im gewählten Dreiklang
    liegt, Grundton und Terz noch zusammenkommen und die Durterz nicht doppelt
    steht; der Bass nimmt den Grundton."""
    from rules import MISSED_WISH, Ending

    def fitting(ending, others, left, bass=False):
        prices = [ending.tone_price(pc, others, left, bass) for pc in range(12)]
        assert set(prices) <= {0.0, MISSED_WISH}
        return {pc for pc in range(12) if not prices[pc]}

    major, minor = (Ending(_LEADING, 7, _toy_ending_table(), wish) for wish in ((4, 'M'), (4, 'm')))     # h-Dur, h-Moll
    assert fitting(major, {11}, 2, bass=True) == {11}
    assert fitting(major, {11, 6}, 1) == {11, 3, 6} and fitting(major, {11, 6}, 0) == {3}, "zuletzt fehlt noch die Terz"
    assert fitting(major, {3, 11}, 1) == fitting(major, {3, 11}, 0) == {11, 6}, "keine zweite Durterz"
    assert fitting(minor, {2, 11}, 1) == {11, 2, 6}, "die Mollterz darf doppelt stehen"


def test_ending_plan():
    """Wo die Suche an den Zeilenschlüssen vorausschaut und den Vorschlag
    lenkt: am Schlag vor der Fermate, unter ihr, und unter einem langen
    Schlusston bis zu seinem letzten Schlag."""
    from generation import ChoraleHarmonizer
    from rules import TEXTURE_WEIGHTS
    from token_format import analyze_source
    layout = analyze_source(_LONG_LINES)
    restore_table = _with_ending_table(_toy_ending_table())
    weights = dict(TEXTURE_WEIGHTS)

    def plan(look_ahead, propose, **features):
        restore = _with_config(ENDING_LOOKAHEAD=look_ahead, ENDING_PROPOSAL=propose)
        try:
            TEXTURE_WEIGHTS.update(features)
            endings, watch, steer = ChoraleHarmonizer._ending_plan(_LONG_LINES, layout, 24, 0, [])
            return (sorted(endings), {step: entry[0] for step, entry in watch.items()},
                    {step: [entry[0] for entry in entries] for step, entries in steer.items()})
        finally:
            restore()
            TEXTURE_WEIGHTS.update(weights)

    try:
        assert plan(False, False) == ([], {}, {}), "ohne Gewichte und Schalter läuft die Suche wie zuvor"
        assert plan(False, False, zeilenschluss_weg=0.5) == ([8, 24], {}, {})
        assert plan(False, False, zeilenschluss_septakkord=0.5) == ([8, 24], {}, {})
        # Vorausschau: nach dem Schlag vor der Fermate; unter ihr, solange noch ein Schlag folgt; dann endet sie
        steps, watch, steer = plan(True, False)
        assert steps == [8, 24] and steer == {}
        assert watch == {7: 'vor', 11: 'unter', 15: 'fertig', 23: 'vor', 27: 'unter', 31: 'fertig'}
        # gelenkter Vorschlag ohne Vorausschau: nur der Schlag, auf dem der Schlusston einsetzt
        assert plan(False, True)[2] == {8: ['schluss'], 24: ['schluss']}
        # beides: auch der Schlag davor und jeder Schlag unter dem Schlusston
        steer = plan(True, True)[2]
        assert steer == {4: ['davor'], 8: ['offen'], 12: ['schluss'], 20: ['davor'], 24: ['offen'], 28: ['schluss']}
        # die Schlussregel gilt nur am Schluss des Chorals
        restore = _with_config(ENDING_LOOKAHEAD=True, ENDING_PROPOSAL=True)
        closing = RULE_WEIGHTS['schluss_nicht_grundton']
        try:
            RULE_WEIGHTS['schluss_nicht_grundton'] = 5.0
            _, watch, _ = ChoraleHarmonizer._ending_plan(_LONG_LINES, layout, 24, 0, [])
        finally:
            restore()
            RULE_WEIGHTS['schluss_nicht_grundton'] = closing
        assert watch[7][2][2:4] == (None, 0.0) and watch[27][2][2:4] == (0, 5.0)
        # der seltene Weg hat zwei Gewichte: im Inneren des Chorals und an den Teilschlüssen
        assert plan(False, False, teilschluss_weg_selten=0.5)[0] == [8, 24], "auch dieses Gewicht braucht die Tabelle"
        restore = _with_config(ENDING_LOOKAHEAD=True, ENDING_PROPOSAL=True)
        try:
            TEXTURE_WEIGHTS.update(zeilenschluss_weg_selten=0.5, teilschluss_weg_selten=2.0)
            _, watch, _ = ChoraleHarmonizer._ending_plan(_LONG_LINES, layout, 24, 0, [])
            _, repeated, _ = ChoraleHarmonizer._ending_plan(_LONG_LINES, layout, 24, 0, [[0, 2]])
        finally:
            restore()
            TEXTURE_WEIGHTS.update(weights)
        assert watch[7][2][4] == 0.5 and watch[27][2][4] == 2.0
        assert repeated[7][2][4] == 2.0, "die Zeile vor dem Wiederholungszeichen beschließt einen Teil"
        # ein gewählter Klang braucht weder Gewichte noch Schalter, und nur seine Zeile wird gelenkt
        restore = _with_config(ENDING_LOOKAHEAD=False, ENDING_PROPOSAL=False)
        try:
            endings, watch, steer = ChoraleHarmonizer._ending_plan(_LONG_LINES, layout, 24, 0, [], [(1, 9, 'm')])
        finally:
            restore()
        assert sorted(endings) == [8, 24] and {step: entry[0] for step, entry in watch.items()} == \
            {23: 'vor', 27: 'unter', 31: 'fertig'}
        assert {step: [entry[0] for entry in entries] for step, entries in steer.items()} == \
            {20: ['davor'], 24: ['offen'], 28: ['schluss']}
        assert watch[27][2][:3] == (1.0, 1.0, 9), "Klang und Weg wiegen 1, der Schlusston ist sein Grundton"
    finally:
        restore_table()


def test_search_proposes_the_final_chord():
    """Mit ENDING_PROPOSAL zieht die Suche die Töne des Schlussklangs aus der
    Verteilung des Modells mal dem Faktor der Schlussregel: Fast alle
    Partikel bieten dann den Schluss auf dem Grundton an, und nicht nur der
    eine, den die Auswahl übrig lässt."""
    import torch
    # Der Tenor hat drei Töne: c' und e' ergänzen den Klang auf a, d' zerstört ihn. Mit nur zwei Tönen
    # bliebe ihm am Schluss keiner, den nicht eine Oktavparallele zum Sopran oder die Strafe für den
    # wiederholten Ton trifft, und der gelenkte Vorschlag hätte nichts zu wählen.
    harmonizer = _search_harmonizer((_SEARCH_VOICES[0], ('_', 'C4', 'D4', 'E4'), _SEARCH_VOICES[2]))
    source = "4/4 A:minor C5 _ _ _ D5 _ _ _ E5 _ _ _ D5 _ _ _ | C5^"     # der Schlusston: ein einziges Sechzehntel
    saved = dict(RULE_WEIGHTS)
    restore_table = _with_ending_table(_toy_ending_table())

    def finals(propose):
        restore = _with_config(CONSENSUS_WEIGHT=0.0, SAMPLING_FLOOR=0.0, ENDING_PROPOSAL=propose,
                               ENDING_LOOKAHEAD=False)
        try:
            RULE_WEIGHTS.update({name: 0.0 for name in RULE_WEIGHTS})
            RULE_WEIGHTS['schluss_nicht_grundton'] = 6.0
            torch.manual_seed(1)
            return [target_groups(out)[-1] for _ in range(6) for out in harmonizer.sample(source, 24, search=True)[0]]
        finally:
            restore()
            RULE_WEIGHTS.update(saved)

    def share(groups, voice, names):
        return sum(group[voice] in names for group in groups) / len(groups)

    def closes(groups):
        return sum(group[3] == 'A3' and group[2] != 'D4' for group in groups) / len(groups)

    try:
        free, steered = finals(False), finals(True)
    finally:
        restore_table()
    # das Spielzeugmodell von sich aus: jeder vierte Bass auf a, und oft der Tenor auf d'
    assert share(free, 3, ('A3',)) < 0.4 and share(free, 2, ('D4',)) > 0.2 and closes(free) < 0.35
    # gelenkt: der Bass auf dem Grundton, darüber die Töne des Klangs
    assert share(steered, 3, ('A3',)) > 0.95 and share(steered, 2, ('D4',)) < 0.15
    assert closes(steered) > 0.8
    # und der Schluss zählt wirklich als Schluss auf dem Grundton in Grundstellung
    from rules import feature_counts, rule_key
    key, final = rule_key(source)
    for group in steered:
        closed = feature_counts(("C5 E4 C4 C3 ; " * 16 + ' '.join(group) + ' ;').split(), key, final)
        assert (closed['schluss_nicht_grundton'] == 0) == (group[3] == 'A3' and group[2] != 'D4'), group


def test_search_reaches_the_chosen_close():
    """Die Suche schließt auf dem gewählten Klang, auch wo das Modell ihn
    selten anbietet und ohne die Schalter der Schlüsse. Wer ihn verfehlt,
    steht hinten; gibt das Modell seine Töne nicht her, kommt trotzdem ein
    Satz heraus."""
    import torch
    from phrase_endings import ending_context
    from rules import closed_endings
    harmonizer, table = _search_harmonizer(), _toy_ending_table()
    restore_table = _with_ending_table(table)
    saved = dict(RULE_WEIGHTS)
    restore = _with_config(CONSENSUS_WEIGHT=0.0, SAMPLING_FLOOR=0.0, ENDING_LOOKAHEAD=False, ENDING_PROPOSAL=False,
                           GEN_CANDIDATES=8, REVISION_RULES=())

    def reached(out, close):
        endings = ending_context(_SEARCH_SOURCE, [], table, [close])
        [(ending, chord, _, position, _, _, seventh)] = closed_endings(out.split(), (0, 'major'), close[1], endings)
        return not ending.missed(chord, position, seventh)

    def finals(close=None):
        torch.manual_seed(2)
        outs, info = harmonizer.sample(_SEARCH_SOURCE, 16, search=True, repeats=[], closes=close and [close])
        if close:
            assert [score < 30.0 for score in info['texture_scores']] == [reached(out, close) for out in outs]
        return [' '.join(target_groups(out)[16]) for out in outs]

    try:
        RULE_WEIGHTS.update({name: 0.0 for name in RULE_WEIGHTS})
        assert {group[-2:] for group in finals()} > {'A3', 'C3'}, "ohne Wahl schließt dieses Modell bald hier, bald dort"
        assert finals((0, 9, 'm')) == ['C5^ E4 C4 A3'] * 16
        # in C-Dur kann nur der Alt die Terz singen: Wer dort bei g bleibt, verfehlt den Klang
        major = finals((0, 0, 'M'))
        assert {group[-2:] for group in major} == {'C3'} and 'C5^ E4 C4 C3' in major
        assert len(finals((0, 5, 'M'))) == 16, "f fehlt diesem Modell im Bass"
        for candidates in (8, 1):
            C.GEN_CANDIDATES = candidates
            with contextlib.redirect_stdout(io.StringIO()):
                out = harmonizer.transform(_SEARCH_SOURCE, [], [(0, 9, 'm')])
            assert reached(out, (0, 9, 'm')), candidates
    finally:
        restore()
        restore_table()
        RULE_WEIGHTS.update(saved)


def test_search_accounts_for_endings_exactly():
    """Die Buchführung der Suche an den Zeilenschlüssen: Vorausschau und
    abgelöste Klänge heben sich auf. Am Ende steht bei jedem Kandidaten genau
    die Summe Gewicht mal Merkmal seines fertigen Satzes, auch mit gewählten
    Schlussklängen."""
    import torch
    from phrase_endings import ending_context
    from rules import WISHED, feature_counts, search_cost
    harmonizer = _search_harmonizer()
    # lange Schlusstöne: Unter ihnen kann der Klang noch wechseln
    source = "4/4 A:minor E5 _ _ _ D5 _ _ _ C5^ _ _ _ _ _ _ _ | D5 _ _ _ C5^ _ _ _ _ _ _ _ _ _ _ _"
    table = _toy_ending_table()
    for _ in range(4):      # in Moll wechselt dieser Bach den Klang unter dem Schlusston oft
        table.add(('minor', 'minor', 3, 'letzte', -2), (0, 'm'), (5, 'm'), 0, 0, True)
        table.add(('minor', 'minor', 3, 'sonst', -2), (3, 'M'), (5, 'm'), 0, 0, False)
    saved = dict(RULE_WEIGHTS), dict(TEXTURE_WEIGHTS)
    restore_table = _with_ending_table(table)
    key, final = rule_key(source)
    features = {'zeilenschluss_stufe': 1.0, 'zeilenschluss_weg': 0.5, 'zeilenschluss_III_moll': 0.7,
                'zeilenschluss_III_wiederholt': 0.4, 'zeilenschluss_septakkord': 0.6, 'einsatz_achtel': -0.3}
    try:
        chosen = [(0, 5, 'M'), (1, 9, 'm')]       # F-Dur gibt dieses Modell nicht her, a-Moll schon
        for look_ahead, propose, closes in ((False, False, None), (True, False, None), (True, True, None),
                                            (False, False, chosen), (True, True, chosen)):
            restore = _with_config(CONSENSUS_WEIGHT=0.0, SAMPLING_FLOOR=0.0, ENDING_LOOKAHEAD=look_ahead,
                                   ENDING_PROPOSAL=propose)
            try:
                RULE_WEIGHTS.update({name: 0.0 for name in RULE_WEIGHTS})
                RULE_WEIGHTS['schluss_nicht_grundton'] = 4.0
                TEXTURE_WEIGHTS.update({name: features.get(name, 0.0) for name in TEXTURE_WEIGHTS})
                torch.manual_seed(4)
                outs, info = harmonizer.sample(source, 16, search=True, repeats=[], closes=closes)
                assert info['resamplings'] > 0
                for out, score, rules in zip(outs, info['texture_scores'], info['rule_scores']):
                    endings = ending_context(source, [], table, closes)
                    counted = feature_counts(out.split(), key, final, endings)
                    expected = sum(weight * counted[name] for name, weight in features.items()) + counted.get(WISHED, 0.0)
                    assert abs(score - expected) < 1e-6, (look_ahead, propose, closes, score, expected)
                    cost, events = search_cost(out.split(), key, final, endings)
                    assert abs(cost - score - rules) < 1e-6, "das Nachbessern rechnet wie die Suche"
                    assert events == rule_violation_events(out.split(), key, final)
            finally:
                restore()
                RULE_WEIGHTS.update(saved[0])
                TEXTURE_WEIGHTS.update(saved[1])
    finally:
        restore_table()


def test_search_options_come_with_the_weights():
    """Die Schalter der Suche stehen bei den Gewichten, mit denen sie
    kalibriert sind; eine Datei ohne sie stammt aus der Zeit davor (alles
    aus). Ein Wert in config erzwingt den Schalter."""
    import json
    from rules import SEARCH_OPTIONS, load_search_weights, search_option
    restore = _with_config(SEARCH_WEIGHTS_FILE=None, ENDING_LOOKAHEAD=None, ENDING_PROPOSAL=None)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'search_weights.json')
            json.dump({'rules': {}, 'texture': {}, 'search': {'ENDING_LOOKAHEAD': True, 'UNBEKANNT': True}},
                      open(path, 'w'))
            load_search_weights(tmp)
            assert SEARCH_OPTIONS == {'ENDING_LOOKAHEAD': True, 'ENDING_PROPOSAL': False}
            assert search_option('ENDING_LOOKAHEAD') and not search_option('ENDING_PROPOSAL')
            C.ENDING_LOOKAHEAD, C.ENDING_PROPOSAL = False, True
            assert not search_option('ENDING_LOOKAHEAD') and search_option('ENDING_PROPOSAL')
            C.ENDING_LOOKAHEAD = C.ENDING_PROPOSAL = None
            json.dump({'rules': {}, 'texture': {}}, open(path, 'w'))
            load_search_weights(tmp)
            assert not search_option('ENDING_LOOKAHEAD')
        load_search_weights('/nicht/vorhanden')
        assert not any(SEARCH_OPTIONS.values()) and len(SEARCH_OPTIONS) == 2
    finally:
        restore()


def test_calibration_of_a_new_model_uses_the_current_search():
    """Ohne Startdatei kalibriert measure_rule_weights.py mit den Schaltern aus
    rules.CALIBRATION_OPTIONS; mit Startdatei gelten deren
    Schalter, auch wenn die Datei keine nennt (sonst wechselte --only an einem solchen
    Modell nebenbei die Suche). Ein Wert in
    config geht vor. Die Suche selbst bleibt ohne Datei bei 'alles aus'."""
    import json
    from rules import (CALIBRATION_OPTIONS, SEARCH_OPTIONS, calibration_switches, load_search_weights,
                       search_option)
    restore = _with_config(SEARCH_WEIGHTS_FILE=None, **dict.fromkeys(SEARCH_OPTIONS))
    try:
        assert set(CALIBRATION_OPTIONS) <= set(SEARCH_OPTIONS)
        with tempfile.TemporaryDirectory() as tmp:
            assert load_search_weights(tmp) is None and not any(SEARCH_OPTIONS.values())
            calibration_switches(None)
            assert {name for name, on in SEARCH_OPTIONS.items() if on} == set(CALIBRATION_OPTIONS)
            C.ENDING_PROPOSAL = False
            assert search_option('ENDING_LOOKAHEAD') and not search_option('ENDING_PROPOSAL')
            C.ENDING_PROPOSAL = None

            path = os.path.join(tmp, 'search_weights.json')
            json.dump({'rules': {}, 'texture': {}}, open(path, 'w'))
            calibration_switches(load_search_weights(tmp))
            assert not any(SEARCH_OPTIONS.values())
            json.dump({'rules': {}, 'texture': {}, 'search': {'ENDING_PROPOSAL': True}}, open(path, 'w'))
            calibration_switches(load_search_weights(tmp))
            assert SEARCH_OPTIONS == {'ENDING_LOOKAHEAD': False, 'ENDING_PROPOSAL': True}
    finally:
        load_search_weights('/nicht/vorhanden')
        restore()
    assert not any(SEARCH_OPTIONS.values())


def test_calibration_targets_for_endings():
    """Die Zeilenschluss-Merkmale werden auf das eingestellt, was Bachs
    Tabelle für die Melodien der Messmenge erwarten lässt; gezählt werden die
    fertigen Sätze an derselben Tabelle. Das Gewicht für die Nats wird nie
    negativ."""
    from measure_rule_weights import clip, ending_targets, feature_totals
    from phrase_endings import expected_features
    table = _toy_ending_table()
    restore = _with_ending_table(table)
    try:
        targets = ending_targets([_LONG_LINES, _LONG_LINES])
        expected = expected_features(_LONG_LINES, [], table)
        for name, value in expected.items():
            assert abs(targets[name] - 100.0 * value / 32) < 1e-9, name      # je 100 Sechzehntel der Melodie
        totals, steps, n = feature_totals([(_LONG_LINES, _long_lines("B4^ G#4 E4 E3")),
                                           (_LONG_LINES, _long_lines("B4^ G4 D4 G3"))])
        assert (steps, n) == (64, 2) and totals['zeilenschluss_III_dur'] == 1
        assert totals['zeilenschluss_stufe'] > 2 * table.chord_costs(_FINAL)[0, 'M'] + 2 * table.chord_costs(_LEADING)[7, 'M']
    finally:
        restore()
    # kein Merkmal der Zeilenschlüsse wird belohnt; die übrigen Textur-Merkmale dürfen es
    from rules import ENDING_FEATURES
    for name in ENDING_FEATURES:
        assert clip(name, -0.4) == 0.0 and clip(name, 0.4) == 0.4, name
    assert clip('einsatz_achtel', -0.4) == -0.4 and clip('kadenz_quintfall', -0.4) == -0.4


def test_calibration_warm_start_within_bounds():
    """Ein Warmstart bringt mitgebrachte Gewichte in ihre Grenzen, aber nur
    die, die nachgestellt werden: Eine Datei kann ein negatives Gewicht für ein
    Merkmal enthalten, das nicht belohnt wird."""
    from measure_rule_weights import within_bounds
    start = {'zeilenschluss_III_wiederholt': -0.19, 'zeilenschluss_III_moll': 0.36, 'einsatz_achtel': -0.23,
             'stagnation': 100.0, 'parallelen': 9.5}
    weights = dict(start)
    within_bounds(weights, only={'zeilenschluss_III_wiederholt', 'zeilenschluss_III_moll'})
    assert weights == {**start, 'zeilenschluss_III_wiederholt': 0.0}
    weights = dict(start)
    within_bounds(weights)
    assert weights == {**start, 'zeilenschluss_III_wiederholt': 0.0, 'parallelen': 8.0}, "die Wächter-Regel bleibt"


def test_calibration_starts_new_features_at_the_log_ratio():
    """Beim Warmstart beginnt ein Merkmal, das die Startdatei nicht kennt, wie
    eine Regel beim Kaltstart; was sie kennt, bleibt, wie es gespeichert ist."""
    import json
    from measure_rule_weights import current_weights, log_ratio, start_unknown
    weights = current_weights()
    raw, bach = dict.fromkeys(weights, 0.06), dict.fromkeys(weights, 0.02)
    known = {name: 0.3 for name in weights if name not in ('zeilenschluss_septakkord', 'parallelen', 'einsatz_achtel')}
    before = dict(weights)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'search_weights.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump({'rules': known, 'texture': known}, f)
        assert start_unknown(weights, path, raw, bach, {'zeilenschluss_septakkord'}) == ['zeilenschluss_septakkord']
        start = round(log_ratio(raw, bach, 'zeilenschluss_septakkord'), 2)
        assert start > 0 and weights == {**before, 'zeilenschluss_septakkord': start}
        # ohne only auch die neue Regel, aber kein Merkmal, dessen Gewicht beide Vorzeichen haben kann
        assert set(start_unknown(weights, path, raw, bach)) == {'zeilenschluss_septakkord', 'parallelen'}
    assert start_unknown(weights, None, raw, bach) == []


def _moving_eighths(*beats):
    """Der Satz aus _long_lines; auf der zweiten Achtel dieser Schläge setzen Alt und Bass noch einmal ein."""
    groups = _long_lines("B4^ G4 D4 G3").split(' ;')
    for beat in beats:
        assert groups[beat + 2].split() == ['_'] * 4
        groups[beat + 2] = " _ F4 _ A3"
    return ' ;'.join(groups)


def test_melody_places_and_events():
    """Die Stellen, an denen eine Melodie den Merkmalen Gelegenheit gibt, die
    ihr folgen (Schläge und Fermaten mit ihrem Kontext), und wo diese Merkmale
    in einem Satz fallen."""
    from collections import Counter
    from measure_rule_weights import melody_events, melody_places
    places = melody_places(_LONG_LINES)
    assert sorted(step for kind, step in places if kind == 'schlag') == list(range(0, 32, 4))
    assert sorted(step for kind, step in places if kind == 'fermate') == [8, 24]
    assert places['schlag', 0] == ('major', 0, 'einsatz') and places['schlag', 4] == ('major', 2, 'einsatz')
    assert places['schlag', 8] == ('major', 11, 'einsatz') and places['schlag', 12] == ('major', 11, 'fermate')
    assert places['fermate', 8] == ('major', 11) and places['fermate', 24] == ('major', 0)
    assert {step: context for (kind, step), context in places.items() if kind == 'zeile1'} == dict.fromkeys(
        (0, 4, 8, 12), ('major',)), "die erste Zeile endet mit dem letzten Schlag unter ihrer Fermate"
    # ein Ton, der ohne Fermate über den Schlag liegt; eine Pause; ohne Tonart-Token gibt es keine Stufen
    held = melody_places("4/4 A:minor A4 _ _ _ _ _ _ _ R _ _ _ E5^ _ _ _")
    assert held['schlag', 4] == ('minor', 0, 'liegt') and held['schlag', 8] == ('minor', None, 'einsatz')
    assert held['fermate', 12] == ('minor', 7)
    assert melody_places("4/4 C5 _ _ _") == {}

    events = melody_events(_LONG_LINES, _long_lines("B4^ G4 D4 G3"))
    assert events['schlag', 0] == Counter(einsatz_schlag=3, klang_tonika=1)
    assert events['schlag', 8] == Counter(einsatz_schlag=3, klang_dominante=1)
    assert ('schlag', 12) not in events, "unter dem liegenden Fermatenton setzt nichts ein"
    assert events['fermate', 24] == Counter(kadenz_quintfall=1) and ('fermate', 8) not in events
    # Einsätze auf der zweiten Achtel zählen zum Schlag davor, für sich nur in der ersten Zeile
    events = melody_events(_LONG_LINES, _moving_eighths(4, 16))
    assert events['zeile1', 4] == Counter(einsatz_achtel_zeile1=2) and ('zeile1', 16) not in events
    # löst sich ein Vorhalt erst auf dem nächsten Schlag, zählt der Quintfall zur Fermate, unter der er steht
    late = _quarters("C5 G4 E4 C3", "D5 A4 F#4 D3", "B4^ G4 C4 G3", "_ _ B3 _", "|",
                     "C5 G4 E4 C3", "D5 G4 B3 G2", "C5^ G4 E4 C3", "_ _ _ _")
    events = melody_events(_LONG_LINES, late)
    assert events['fermate', 8] == Counter(kadenz_quintfall=1)
    assert events['schlag', 12] == Counter(einsatz_schlag=1, klang_dominante=1)


def test_melody_targets_follow_the_melody():
    """Zielraten, bezogen auf die Melodie: an jeder Stelle die Rate, die Bach
    an Stellen dieser Art zeigt. Ohne Glättung ergibt das für die Melodien,
    an denen gezählt wurde, genau Bachs Zählung."""
    import measure_rule_weights as M
    pairs = [(_LONG_LINES, _long_lines("B4^ G4 D4 G3"))]
    prior = M.PLACE_PRIOR
    try:
        M.PLACE_PRIOR = 0.0
        exact = M.melody_targets(pairs, [_LONG_LINES])
    finally:
        M.PLACE_PRIOR = prior
    assert set(exact) == set(M.BY_MELODY)
    for name, count in (('einsatz_schlag', 18), ('klang_tonika', 3), ('klang_dominante', 3), ('kadenz_quintfall', 1)):
        assert abs(exact[name] - 100.0 * count / 32) < 1e-9, name
    # geglättet: Jede Art von Stelle erbt von der Rate der Lesart (3 Tonika-Klänge auf 8 Schlägen), die
    # so viel zählt wie PLACE_PRIOR eigene Beobachtungen. Unter dem Grundton im Einsatz steht dreimal
    # von dreimal die Tonika, unter der zweiten Stufe keinmal von zweimal, an drei Stellen je keinmal von einmal.
    smooth = M.melody_targets(pairs, [_LONG_LINES])
    k = M.PLACE_PRIOR
    expected = 3 * (3 + k * 3 / 8) / (3 + k) + 2 * (k * 3 / 8) / (2 + k) + 3 * (k * 3 / 8) / (1 + k)
    assert abs(smooth['klang_tonika'] - 100.0 * expected / 32) < 1e-9
    # eine andere Melodie: Auf dem Grundton erwartet die Zählung die Tonika öfter als auf der zweiten Stufe
    on_tonic = M.melody_targets(pairs, ["4/4 C:major C5 _ _ _ C5 _ _ _ C5 _ _ _ C5 _ _ _"])
    on_second = M.melody_targets(pairs, ["4/4 C:major D5 _ _ _ D5 _ _ _ D5 _ _ _ D5 _ _ _"])
    assert on_tonic['klang_tonika'] > 1.5 * on_second['klang_tonika']
    assert on_second['klang_dominante'] > 1.5 * on_tonic['klang_dominante']
    assert on_tonic['kadenz_quintfall'] == 0.0, "ohne Fermate keine Gelegenheit"
    # Einsätze auf der zweiten Achtel der ersten Zeile: Bachs Zahl je Schlag, hier zwei auf vier Schläge. Eine Melodie
    # aus nur einer Zeile hat doppelt so viele solcher Schläge wie eine aus zwei gleich langen.
    moving = [(_LONG_LINES, _moving_eighths(4, 16))]
    first = [M.melody_targets(moving, [melody])['einsatz_achtel_zeile1']
             for melody in (_LONG_LINES, "4/4 C:major C5 _ _ _ D5 _ _ _ D5 _ _ _ C5^ _ _ _")]
    assert abs(first[0] - 100.0 * 2 / 32) < 1e-9 and abs(first[1] - 100.0 * 2 / 16) < 1e-9


def test_calibration_targets_count_training_chorales_only():
    """Alle Zielraten des Kalibrators stammen aus Bachs Sätzen der
    Trainingschoräle: Der Satz eines zurückgehaltenen Chorals ändert keine
    von ihnen, der eines Trainingschorals schon. Von der Messmenge gehen nur
    die Melodien ein."""
    import data_prep
    import phrase_endings as pe
    from measure_rule_weights import bach_targets
    from rules import RULE_NAMES, TEXTURE_NAMES
    restore = _with_config(SPLIT='melody', VAL_RIEMENSCHNEIDER=(3,), TEST_RIEMENSCHNEIDER=(7,),
                           VAL_CHORALES=1, TEST_CHORALES=1)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            restore_file = _with_config(RAW_DATA_FILE=_toy_fermata_file(tmp, list(range(1, 9)), _unrelated_melodies(8)))
            try:
                raw = data_prep.load_raw_dataset()
                split = data_prep.split_chorales(raw)
                held = sorted(set(split['val']) | set(split['test']))
                sources = [raw[12 * index + data_prep.ORIGINAL_KEY][0] for index in held]
                pe._TABLES.clear()
                targets = bach_targets(sources, pe.training_chorales(raw))
                assert set(targets) == set(RULE_NAMES + TEXTURE_NAMES)
                assert targets['einsatz_schlag'] > 0 and targets['klang_tonika'] > 0

                def recount(index):
                    """Zählt neu, nachdem in Bachs Satz dieses Chorals die Unterstimmen schweigen."""
                    changed = [list(pair) for pair in raw]
                    entry = changed[12 * index + data_prep.ORIGINAL_KEY]
                    assert " E4 G3 C3 ;" in entry[1]
                    entry[1] = entry[1].replace(" E4 G3 C3 ;", " R R R ;")
                    return bach_targets(sources, pe.training_chorales(changed))

                assert recount(held[0]) == targets and recount(held[1]) == targets
                changed = recount(split['train'][0])
                assert changed['einsatz_schlag'] < targets['einsatz_schlag']
                assert changed['klang_tonika'] < targets['klang_tonika']
            finally:
                restore_file()
                pe._TABLES.clear()
    finally:
        restore()


# ====== Stilmodelle (Harmonik-Bigramm, Textur) ======

def test_style_chord_extraction():
    from harmony import parse_key
    from style_model import beat_chords, parse_meter, steps_per_measure
    assert parse_key("4/4 G:major G4 _") == (7, 'major')
    assert parse_key("3/4 B-:minor F4 _") == (10, 'minor')
    assert parse_meter("3/4 G:major G4") == '3/4'
    assert steps_per_measure('3/4') == 12 and steps_per_measure('4/4') == 16
    # C-Dur-Dreiklang in C: relative PCs {0,4,7}; zweiter Schlag hält => gleicher Akkord
    seq = ("C5 G4 E4 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; "
           "_ _ _ _ ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;").split()
    assert beat_chords(seq, 0) == ['0.4.7', '0.4.7']


def test_style_scorer_config():
    from style_model import StyleScorer
    # Ausgeschaltet (enabled=false bzw. weight=0) => Penalty exakt 0
    off = StyleScorer({}, {'chord_lm': {'enabled': False},
                           'texture': {'enabled': True, 'weight': 0.0}})
    assert not off.active
    assert off.penalty("C5 G4 E4 C3 ;".split(), "4/4 C:major C5 _") == 0.0
    # Unbekanntes Preset -> Fehler mit Liste der verfügbaren
    s = StyleScorer({}, {'presets': {'kuehn': {}}})
    try:
        s.set_preset('wild')
        raise AssertionError("KeyError erwartet")
    except KeyError:
        pass


def test_style_presets_defined():
    import json
    from style_model import PRESET_KNOBS
    cfg = json.load(open(C_STYLE_CONFIG))
    for name in ('konservativ', 'ausgewogen', 'kuehn'):
        assert name in cfg['presets']
    # jede Stellschraube eines Presets existiert in config.py
    for preset in cfg['presets'].values():
        for key in preset:
            assert key in PRESET_KNOBS or key.endswith('_target_delta'), key
    assert all(hasattr(C, attr) for attr in PRESET_KNOBS.values())


def test_style_preset_sets_search_knobs():
    from style_model import PRESET_KNOBS, set_preset
    before = {attr: getattr(C, attr) for attr in PRESET_KNOBS.values()}
    try:
        set_preset('kuehn')
        assert C.CONSENSUS_WEIGHT < before['CONSENSUS_WEIGHT'] and C.HOLD_BIAS < 0
        set_preset('konservativ')
        assert C.CONSENSUS_WEIGHT > before['CONSENSUS_WEIGHT'] and C.HOLD_BIAS == before['HOLD_BIAS']
        set_preset('ausgewogen')
        assert {attr: getattr(C, attr) for attr in PRESET_KNOBS.values()} == before
    finally:
        for attr, value in before.items():
            setattr(C, attr, value)


def test_style_calibrated_on_bach():
    """Bachs eigene Sätze müssen unter den Stil-Termen fast straffrei sein."""
    import json
    import statistics

    import config as C
    if not os.path.exists(C.RAW_DATA_FILE):
        raise SkipTest("Datensatz fehlt")
    from style_model import get_style_scorer
    scorer = get_style_scorer()
    if not scorer.active:
        raise SkipTest("Stil-Terme deaktiviert")
    data = json.load(open(C.RAW_DATA_FILE))
    pens = [scorer.penalty(data[i][1].split(), data[i][0])
            for i in range(6, min(len(data), 720), 12)]
    assert statistics.median(pens) < 0.02, f"Bach-Stil-Penalty median {statistics.median(pens):.3f}"
    assert max(pens) < 0.2, f"Bach-Stil-Penalty max {max(pens):.3f}"


def test_style_statistics_per_data_file():
    """Jede Datendatei hat ihren eigenen Cache der Stil-Statistiken, und
    solange beide Stil-Terme ausgeschaltet sind, wird nichts gezählt und
    keine Datei geschrieben."""
    import json

    import style_model
    assert C.style_stats_file(C.LEGACY_DATA_FILE) == C.STYLE_STATS_FILE
    assert C.style_stats_file('daten/neu') == 'daten/neu.style_stats.json'
    saved_scorer = style_model._scorer
    with tempfile.TemporaryDirectory() as tmp:
        path = _toy_data_file(tmp, [3, 7], _unrelated_melodies(2))
        config_file = os.path.join(tmp, 'style.json')
        with open(config_file, 'w', encoding='utf-8') as f:
            json.dump({'chord_lm': {'enabled': False, 'weight': 0.2}, 'texture': {'enabled': True, 'weight': 0.0},
                       'presets': {'ausgewogen': {}}}, f)
        restore = _with_config(RAW_DATA_FILE=path, STYLE_CONFIG_FILE=config_file)
        try:
            assert C.style_stats_file() == path + '.style_stats.json'
            style_model._scorer = None
            scorer = style_model.get_style_scorer()
            assert not scorer.active
            assert scorer.penalty(_SHORT_BACH.split(), _SHORT_SOURCE) == 0.0
            assert not os.path.exists(C.style_stats_file()), "ausgeschaltete Terme zählen keine Statistiken"
            # eingeschaltet: Die Statistiken entstehen beim ersten Gebrauch, neben der Datendatei
            scorer.cfg['texture']['weight'] = 0.2
            assert scorer.active and scorer.penalty(_SHORT_BACH.split(), _SHORT_SOURCE) >= 0.0
            assert os.path.exists(path + '.style_stats.json')
        finally:
            style_model._scorer = saved_scorer
            restore()


# ====== Split und Stimmreihenfolge (data_prep) ======

def _toy_dataset(melodies):
    """Datensatz aus Sopran-Tonfolgen (MIDI), je Choral 12 identische Einträge."""
    names = ['C', 'C#', 'D', 'E-', 'E', 'F', 'F#', 'G', 'G#', 'A', 'B-', 'B']
    data = []
    for mel in melodies:
        src = '4/4 C:major ' + ' '.join(f"{names[p % 12]}{p // 12 - 1} _ _ _" for p in mel)
        tgt = ' '.join(f"{names[p % 12]}{p // 12 - 1} E4 G3 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;" for p in mel)
        data.extend([(src, tgt)] * 12)
    return data


def _unrelated_melodies(count, length=20):
    """Zufällige Tonfolgen (MIDI) für Attrappen-Datensätze; mit festem Seed,
    untereinander nicht verwandt."""
    import random
    rng = random.Random(4)
    return [[rng.randrange(57, 77) for _ in range(length)] for _ in range(count)]


def _toy_data_file(folder, numbers, melodies, excluded=(), repeats=None):
    """Schreibt eine Datendatei (aus _toy_dataset) mit Verzeichnis der Choräle
    nach folder: je Riemenschneider-Nummer aus numbers ein Choral; repeats
    nennt Wiederholungszeichen je Nummer ({5: [[0, 13]]}).
    Returns: Pfad der Datendatei."""
    import json
    path = os.path.join(folder, 'daten')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump([list(pair) for pair in _toy_dataset(melodies)], f)
    index = {'chorales': [{'riemenschneider': n, 'bwv': str(100 + n), 'title': f'Choral {n}',
                           **({'repeats': repeats[n]} if repeats and n in repeats else {})} for n in numbers],
             'excluded': list(excluded)}
    with open(C.chorale_index_file(path), 'w', encoding='utf-8') as f:
        json.dump(index, f)
    return path


def test_melody_families_and_split():
    from data_prep import melody_families, soprano_intervals, split_chorales
    base = [60, 62, 64, 65, 67, 69, 71, 72, 71, 69, 67, 65, 64, 62, 60, 59, 60, 64, 67, 72]
    other = [72, 67, 69, 65, 64, 60, 62, 59, 60, 67, 65, 69, 62, 71, 64, 72, 60, 65, 59, 67]
    third = [65, 60, 64, 67, 62, 71, 60, 69, 72, 59, 67, 64, 62, 65, 69, 60, 71, 62, 64, 59]
    transposed = [p + 5 for p in base]                # dieselbe Melodie, andere Tonart
    variant = base[:16] + [55, 57, 53, 60]            # gleicher Anfang, anderer Schluss
    data = _toy_dataset([base, other, transposed, third, variant])
    # transpositionsunabhängig
    assert soprano_intervals(data[0][0]) == soprano_intervals(data[24][0])
    assert melody_families(data, threshold=0.3) == [[0, 2, 4], [1], [3]]
    # ohne Verzeichnis der Choräle sind die letzten der Datei zurückgehalten
    restore = _with_config(VAL_CHORALES=1, TEST_CHORALES=1, RAW_DATA_FILE='gibt-es-nicht')
    try:
        # zurückgehalten: Choral 3 (Val) und 4 (Test); Choral 4 teilt die Melodie mit 0 und 2
        tail = split_chorales(data, 'tail')
        assert tail == {'train': [0, 1, 2], 'val': [3], 'test': [4]}
        mel = split_chorales(data, 'melody')
        assert mel == {'train': [1], 'val': [3, 0, 2], 'test': [4]}
    finally:
        restore()


def test_split_pinned_by_riemenschneider_number():
    """Zurückgehalten sind die Choräle mit den festgelegten Riemenschneider-
    Nummern, wo immer sie in der Datei stehen. Ohne Verzeichnis, oder wenn es
    keinen von ihnen enthält (Probedatei), gelten die letzten der Datei; steht
    nur ein Teil von ihnen darin, ist das ein Fehler."""
    from data_prep import held_out_blocks, load_raw_dataset, melody_families, split_chorales
    melodies = _unrelated_melodies(6)
    melodies[2] = [p + 3 for p in melodies[0]]       # Choral 2: die Melodie von Choral 0 in anderer Tonart
    with tempfile.TemporaryDirectory() as tmp:
        path = _toy_data_file(tmp, [5, 9, 7, 8, 6, 4], melodies)
        restore = _with_config(RAW_DATA_FILE=path, VAL_RIEMENSCHNEIDER=(8,), TEST_RIEMENSCHNEIDER=(6, 5),
                               VAL_CHORALES=1, TEST_CHORALES=2)
        try:
            raw = load_raw_dataset()
            assert melody_families(raw) == [[0, 2], [1], [3], [4], [5]]
            assert held_out_blocks(6) == ([3], [4, 0]), "in der Reihenfolge der festgelegten Nummern"
            assert split_chorales(raw, 'tail') == {'train': [1, 2, 5], 'val': [3], 'test': [4, 0]}
            assert split_chorales(raw, 'melody') == {'train': [1, 5], 'val': [3, 2], 'test': [4, 0]}
            assert held_out_blocks(5) is None, "das Verzeichnis gehört zu einer Datei mit anderer Choralzahl"

            C.VAL_RIEMENSCHNEIDER, C.TEST_RIEMENSCHNEIDER = (80,), (90, 91)     # keiner davon in der Datei
            assert held_out_blocks(6) is None
            assert split_chorales(raw, 'tail') == {'train': [0, 1, 2], 'val': [3], 'test': [4, 5]}
            C.TEST_RIEMENSCHNEIDER = (5, 91)
            try:
                held_out_blocks(6)
            except ValueError as error:
                assert '[80, 91]' in str(error)
            else:
                raise AssertionError("ein Teil der zurückgehaltenen Choräle fehlt: das muss auffallen")

            C.VAL_RIEMENSCHNEIDER, C.TEST_RIEMENSCHNEIDER = (8,), (6, 5)
            os.remove(C.chorale_index_file(path))
            assert held_out_blocks(6) is None and split_chorales(raw, 'tail')['test'] == [4, 5]
        finally:
            restore()


def _ornamented(notes):
    """Die Tonfolge mit einer Durchgangsnote nach jedem vierten Ton: Kein
    Intervall-8-Gramm bleibt heil, die Melodie ist dieselbe."""
    out = []
    for position, pitch in enumerate(notes, start=1):
        out.append(pitch)
        if position % 4 == 0:
            out.append(pitch + 1)
    return out


def test_melody_alignment():
    """Das zweite Maß der Melodiefamilien: die längste gemeinsame Tonfolge
    zweier Melodien, so wie sie gesungen werden. Es findet die verzierte
    Fassung in anderer Tonart, an der die 8-Gramme scheitern, und die Fassung
    mit ausgeschriebenem Stollen neben der mit Wiederholungszeichen."""
    from data_prep import (_aligned_pairs, _common_notes, _note_positions, melody_alignment, melody_families,
                           soprano_intervals, sung_melody)
    # das Lehrbuchbeispiel: ABCBDAB und BDCABA haben vier Zeichen in gleicher Reihenfolge gemeinsam
    first, second = [0, 1, 2, 1, 3, 0, 1], [1, 3, 2, 0, 1, 0]
    assert _common_notes(first, _note_positions(second), len(second)) == 4
    assert melody_alignment([0, 2, 4, 5], [7, 9, 11, 0]) == 1.0, "dieselbe Tonfolge eine Quinte höher"
    assert melody_alignment([0, 2, 4, 5], [0, 2, 1, 4, 5]) == 8 / 9, "eine Durchgangsnote kostet einen Ton"
    assert melody_alignment([], [0, 2]) == 0.0

    melodies = _unrelated_melodies(8)
    base = melodies[0]
    variant = [p + 5 for p in _ornamented(base)]
    written_out = _ornamented(base[:14]) + _ornamented(base[:14]) + _ornamented(base[14:])
    data = _toy_dataset([base, variant, written_out] + melodies[1:])
    sung = [sung_melody(data[12 * i][0], []) for i in range(len(data) // 12)]
    assert sung[0] == [p % 12 for p in base]
    # mit dem Wiederholungszeichen nach dem 14. Ton steht der Stollen zweimal da
    assert sung_melody(data[0][0], [[0, 13]]) == [p % 12 for p in base[:14] + base[:14] + base[14:]]
    assert sung_melody(data[0][0], [[0, 3], [8, 9]]) == [p % 12 for p in base[:4] + base[:4] + base[4:10]
                                                         + base[8:10] + base[10:]]
    assert melody_alignment(sung[0], sung[1]) == 40 / 45
    assert melody_alignment(sung[0], sung[2]) < 0.7 < 0.9 < melody_alignment(sung_melody(data[0][0], [[0, 13]]), sung[2])
    assert all(melody_alignment(sung[0], other) < 0.6 for other in sung[3:])

    # die Schranke über den Tonvorrat lässt kein Paar aus und kein falsches durch
    for threshold in (0.4, 0.5, 0.76):
        direct = {(a, b) for a in range(len(sung)) for b in range(a + 1, len(sung))
                  if melody_alignment(sung[a], sung[b]) >= threshold - 1e-9}
        assert _aligned_pairs(sung, threshold) == direct, threshold
    assert (0, 1) in _aligned_pairs(sung, 0.76) and _aligned_pairs([[], []], 0.76) == set()

    # das erste Maß sieht die verzierte Fassung nicht (die beiden verzierten beginnen gleich), das zweite schon
    assert soprano_intervals(data[0][0])[:15] != soprano_intervals(data[12][0])[:15]
    restore = _with_config(MELODY_ALIGNMENT=None, RAW_DATA_FILE='gibt-es-nicht')
    try:
        assert melody_families(data)[:2] == [[0], [1, 2]]
        C.MELODY_ALIGNMENT = 0.76
        assert melody_families(data)[0] == [0, 1, 2]
    finally:
        restore()


def test_split_keeps_melody_variants_out_of_training():
    """Die verzierte Fassung einer zurückgehaltenen Melodie wandert mit ihr aus
    dem Training, auch in anderer Tonart und mit ausgeschriebenem Stollen. Ohne
    das zweite Maß (Modelle bis X) bleibt sie im Training, und split_leaks
    nennt sie."""
    from data_prep import load_raw_dataset, melody_families, related_chorales, split_chorales, split_leaks
    melodies = _unrelated_melodies(6)
    base = melodies[0]
    melodies[2] = [p + 5 for p in _ornamented(base)]
    melodies[5] = _ornamented(base[:14]) + _ornamented(base[:14]) + _ornamented(base[14:])
    with tempfile.TemporaryDirectory() as tmp:
        # R5 (Choral 0) trägt ein Wiederholungszeichen nach dem 14. Ton, seine verzierte Fassung R7 (Choral 2)
        # an derselben Stelle (dort ihr 17. Ton); R4 (Choral 5) schreibt den Stollen aus
        path = _toy_data_file(tmp, [5, 9, 7, 8, 6, 4], melodies, repeats={5: [[0, 13]], 7: [[0, 16]]})
        restore = _with_config(RAW_DATA_FILE=path, VAL_RIEMENSCHNEIDER=(8,), TEST_RIEMENSCHNEIDER=(6, 5),
                               VAL_CHORALES=1, TEST_CHORALES=2, MELODY_ALIGNMENT=0.76)
        try:
            raw = load_raw_dataset()
            assert melody_families(raw) == [[0, 2, 5], [1], [3], [4]]
            split = split_chorales(raw, 'melody')
            assert split == {'train': [1], 'val': [3, 2, 5], 'test': [4, 0]}
            assert split_leaks(raw, split) == []
            assert related_chorales(raw[12 * 2 + 6][0], raw) == [0, 2, 5]
            # eine fremde Melodie mit Wiederholungszeichen: erst ausgeschrieben gleicht sie Choral 5
            outside = raw[6][0].replace('C:major', 'D:minor')
            assert 5 not in related_chorales(outside, raw, repeats=[]) and 5 in related_chorales(outside, raw, repeats=[[0, 13]])

            # ohne das zweite Maß: Die beiden verzierten Fassungen erkennen einander am gleichen Anfang,
            # die schlichte Melodie des Testchorals erkennt keine von beiden
            C.MELODY_ALIGNMENT = None
            assert melody_families(raw) == [[0], [1], [2, 5], [3], [4]]
            old = split_chorales(raw, 'melody')
            assert old == {'train': [1, 2, 5], 'val': [3], 'test': [4, 0]}
            assert related_chorales(raw[12 * 2 + 6][0], raw) == [2, 5]
            C.MELODY_ALIGNMENT = 0.76
            assert split_leaks(raw, old) == [(2, [0]), (5, [0])]
        finally:
            restore()


def test_no_melody_on_both_sides_of_the_split():
    """An der Datendatei: Kein Trainingschoral teilt seine Melodie mit einem
    zurückgehaltenen Choral, weder nach den Familien noch im direkten Vergleich
    jedes Paares. Die Teilung der Modelle bis X (ohne das zweite Maß) lässt
    sechs Trainingschoräle neben einer zurückgehaltenen Fassung ihrer Melodie
    stehen; der Test hält fest, welche."""
    from data_prep import (ORIGINAL_KEY, load_chorale_index, load_raw_dataset, melody_alignment, split_chorales,
                           split_leaks, sung_melody)
    if not os.path.exists(C.RAW_DATA_FILE) or load_chorale_index() is None:
        raise SkipTest(f"{C.RAW_DATA_FILE} oder ihr Verzeichnis fehlt")
    raw = load_raw_dataset()
    numbers = [entry['riemenschneider'] for entry in load_chorale_index()['chorales']]
    restore = _with_config(MELODY_ALIGNMENT=C.MELODY_ALIGNMENT, SPLIT='melody')
    try:
        split = split_chorales(raw)
        assert sorted(numbers[i] for i in split['test']) == sorted(C.TEST_RIEMENSCHNEIDER), "die fünf Beispiele"
        assert split_leaks(raw, split) == []
        sung = {i: sung_melody(raw[12 * i + ORIGINAL_KEY][0]) for i in range(len(raw) // 12)}
        close = [(numbers[h], numbers[t]) for h in split['val'] + split['test'] for t in split['train']
                 if melody_alignment(sung[h], sung[t]) >= C.MELODY_ALIGNMENT]
        assert close == [], close

        threshold, C.MELODY_ALIGNMENT = C.MELODY_ALIGNMENT, None
        old = split_chorales(raw)
        C.MELODY_ALIGNMENT = threshold
        assert sorted(numbers[i] for i, _ in split_leaks(raw, old)) == [96, 114, 138, 186, 320, 350]
        assert set(old['train']) - set(split['train']) == {i for i, _ in split_leaks(raw, old)}
        assert old['test'] == split['test'] and set(old['val']) < set(split['val'])
    finally:
        restore()


def test_chorale_index_helpers():
    """Das Verzeichnis neben der Datendatei: Titel zu einem Choral-Index, der
    Choral zu einer gespeicherten Melodie und die Melodien, die nicht in der
    Datei stehen."""
    from data_prep import (chorale_infos, chorale_label, extra_chorales, find_chorale, load_chorale_index,
                           load_raw_dataset, related_chorales)
    from music_tokenizer import MusicTokenizer
    melodies = _unrelated_melodies(2)
    sources = [pair[0] for pair in _toy_dataset(melodies)[::12]]
    outside = [{'riemenschneider': 9, 'bwv': '9', 'title': 'Neun', 'reason': '5 Stimmen',
                'source': sources[1], 'bach': 'anderer Satz'},
               {'riemenschneider': 10, 'bwv': '10', 'title': 'Zehn', 'reason': '8 Stimmen; Taktart 12/8',
                'source': '12/8 C:major C5 _ _ _ _ _', 'bach': 'C5 E4 G3 C3 ;'},
               {'riemenschneider': 11, 'bwv': '11', 'title': 'Elf', 'reason': '5 Stimmen: nur die Melodie',
                'source': sources[0]},
               {'riemenschneider': 12, 'bwv': '12', 'title': 'Zwölf', 'reason': '5 Stimmen; derselbe Satz wie R3',
                'source': sources[0], 'bach': 'C5 E4 G3 C3 ;', 'same_as': 3},
               {'riemenschneider': 13, 'bwv': '13', 'title': 'Dreizehn', 'reason': '5 Stimmen'}]
    with tempfile.TemporaryDirectory() as tmp:
        path = _toy_data_file(tmp, [3, 7], melodies, excluded=outside)
        restore = _with_config(RAW_DATA_FILE=path)
        try:
            raw = load_raw_dataset()
            assert [c['title'] for c in load_chorale_index()['chorales']] == ['Choral 3', 'Choral 7']
            infos = chorale_infos([1, 0, 5])
            assert infos[0]['riemenschneider'] == 7 and infos[1]['title'] == 'Choral 3' and infos[2] is None
            assert chorale_label(infos[0]) == 'Choral 7 (BWV 107)' and chorale_label(None) == ''
            assert find_chorale(raw[6][0])['riemenschneider'] == 3
            assert find_chorale(raw[18][0], raw[18][1])['riemenschneider'] == 7
            assert find_chorale(raw[6][0], 'anderer Satz') is None and find_chorale('4/4 C:major C5') is None

            # nicht in der Datei, aber brauchbar: ohne den Satz, der schon darin steht, und ohne den Choral ohne Melodie
            assert [e['riemenschneider'] for e in extra_chorales()] == [9, 10, 11]
            tokenizer = MusicTokenizer()
            tokenizer.build_vocab(raw)
            assert [e['riemenschneider'] for e in extra_chorales(tokenizer)] == [9, 11], "'12/8' kennt das Modell nicht"
            assert related_chorales(outside[0]['source'], raw) == [1]
            assert related_chorales(outside[1]['source'], raw) == []

            C.RAW_DATA_FILE = os.path.join(tmp, 'ohne-verzeichnis')
            assert load_chorale_index() is None and chorale_infos([0]) == [None]
            assert extra_chorales() == [] and find_chorale(raw[6][0]) is None
        finally:
            restore()


def test_reorder_voices():
    from data_prep import reorder_voices
    t = "C5 A4 F4 F3 ; _ _ _ _ ; | D5 B4 G4 G3 ;"
    assert reorder_voices(t, 'SATB') == t
    assert reorder_voices(t, 'SBAT') == "C5 F3 A4 F4 ; _ _ _ _ ; | D5 G3 B4 G4 ;"
    for order in ('SBAT', 'STBA', 'SBTA'):
        assert reorder_voices(reorder_voices(t, order), order, inverse=True) == t


# ====== Kennzahlen (bach_likeness) ======

def test_likeness_classify():
    from bach_likeness import DISSONANT, classify, third_quality
    assert classify([72, 64, 55, 48]) == ('Dur', 0)
    assert classify([72, 69, 65, 50]) == ('Moll7', 2)        # d-Moll-Septakkord
    assert classify([72, 62, 55, 48]) == (DISSONANT, None)   # C-D-G: kein Terzklang
    assert classify([72, 67, 55, 48]) == ('leere Quinte', 0)
    assert third_quality([69, 64, 60, 45]) == 'Mollterz'
    assert third_quality([69, 64, 61, 45]) == 'Durterz'
    assert third_quality([69, 64, 57, 45]) == 'ohne Terz'


def test_likeness_degree_label_and_show():
    import io
    from bach_likeness import degree_label, show
    assert degree_label([72, 67, 64, 48], 0, 'major') == 'I'
    assert degree_label([72, 67, 60, 52], 0, 'major') == 'I6'
    assert degree_label([72, 64, 60, 55], 0, 'major') == 'I64'
    assert degree_label([74, 65, 62, 57], 0, 'major') == 'ii64'
    assert degree_label([71, 65, 62, 55], 0, 'major') == 'V7'
    assert degree_label([74, 67, 65, 59], 0, 'major') == 'V65'
    assert degree_label([74, 65, 62, 59], 0, 'major') == 'viio'
    assert degree_label([76, 68, 64, 59], 9, 'minor') == 'V64'       # E-Dur in a-Moll: Dominante
    assert degree_label([72, 69, 64, 57], 9, 'minor') == 'i'
    assert degree_label([72, 65, 62, 55], 0, 'major') == 'x'         # Vorhaltsklang
    assert degree_label([72, None, None, 48], 0, 'major') == '.'
    out = io.StringIO()
    show("4/4 C:major C5 _ _ _ D5 _ _ _ | C5^ _ _ _",
         "C5 G4 E4 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; D5 G4 D4 B2 ; _ _ _ _ ; _ _ F4 _ ; _ _ _ _ ; "
         "| C5^ G4 A4 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;", out=out)
    text = out.getvalue()
    assert 'T1 ' in text and 'T2 ' in text and '1^' in text
    assert 'V6' in text and 'V65' in text
    assert 'kreuzung' in text, "Regelverstöße stehen mit Ort unter dem Takt"


def test_harmony_roman_numeral_and_key_name():
    """Stufe, Zeichen und Generalbass-Ziffern eines Klangs; deutsche Tonartnamen."""
    from harmony import key_name, note_name, roman_numeral
    assert roman_numeral('Dur', 0, 0, 0, 'major') == ('I', '', '')
    assert roman_numeral('Dom7', 7, 11, 0, 'major') == ('V', '', '65')
    assert roman_numeral('Dom7', 7, 5, 0, 'major') == ('V', '', '2')
    assert roman_numeral('vermindert', 11, 2, 0, 'major') == ('vii', 'o', '6')
    assert roman_numeral('Halbverm7', 2, 5, 0, 'major') == ('ii', 'ø', '65')
    assert roman_numeral('Maj7', 5, 5, 0, 'major') == ('IV', 'maj', '7')
    assert roman_numeral('Dur', 2, 2, 0, 'major') == ('II', '', ''), "die Dominante der Dominante heißt II"
    assert roman_numeral('Dur', 10, 10, 0, 'major') == ('bVII', '', '')
    # Moll: die Stufen der natürlichen Leiter sind die Stammstufen
    assert roman_numeral('Moll', 9, 9, 9, 'minor') == ('i', '', '')
    assert roman_numeral('Dur', 0, 0, 9, 'minor') == ('III', '', '') and roman_numeral('Dur', 7, 7, 9, 'minor')[0] == 'VII'
    assert roman_numeral('Dur', 4, 4, 9, 'minor') == ('V', '', '')
    assert roman_numeral('Verm7', 8, 8, 9, 'minor') == ('#vii', 'o', '7')
    assert roman_numeral('Moll', 2, 9, 9, 'minor') == ('iv', '', '64')
    assert roman_numeral('Terz-Zweiklang', 0, 0, 0, 'major') == ('I', '', '')
    assert roman_numeral('Terz-Zweiklang', 0, 0, 0, 'major', minor_third=True) == ('i', '', '')
    assert roman_numeral('leere Quinte', 7, 7, 0, 'major') == ('V', '5', '')

    assert [key_name(pc, 'major') for pc in (0, 1, 3, 6, 8, 10, 11)] == \
        ['C-Dur', 'Des-Dur', 'Es-Dur', 'Fis-Dur', 'As-Dur', 'B-Dur', 'H-Dur']
    assert [key_name(pc, 'minor') for pc in (9, 10, 11, 1, 3, 6, 5)] == \
        ['a-Moll', 'b-Moll', 'h-Moll', 'cis-Moll', 'dis-Moll', 'fis-Moll', 'f-Moll']
    # ein Dreiklang heißt, wie er in der Vorzeichnung des Satzes geschrieben wird
    assert key_name(6, 'major', 2) == 'Fis-Dur' and key_name(6, 'major', -5) == 'Ges-Dur'
    assert [note_name(pc, signature) for pc, signature in ((10, -1), (11, 0), (3, -3), (8, 4), (8, -4), (4, 0))] == \
        ['b', 'h', 'es', 'gis', 'as', 'e']


def test_harmony_cadence_type():
    """Die vier Schlussformeln; alles andere bleibt ohne Namen."""
    from harmony import cadence_type
    c, d, e, f, g, a = 0, 2, 4, 5, 7, 9
    major = lambda before, final: cadence_type(before, final, c, 'major')    # noqa: E731
    assert major((g, 'Dom7', g), (c, 'Dur', c)) == 'GS'
    assert major((d, 'Dur', d), (g, 'Dur', g)) == 'GS (V)', "Ganzschluss auf der Dominante, kein Halbschluss"
    assert major((e, 'Dur', e), (a, 'Moll', a)) == 'GS (vi)'
    assert major((f, 'Dur', f), (g, 'Dur', g)) == 'HS' and major(None, (g, 'Dur', g)) == 'HS'
    assert major((g, 'Dur', g), (a, 'Moll', a)) == 'TS'
    assert major((f, 'Dur', f), (c, 'Dur', c)) == 'PS'
    assert major((g, 'Dom7', 11), (c, 'Dur', c)) == '', "Dominante als Sextakkord: kein Ganzschluss"
    assert major((g, 'Dur', g), (c, 'Dur', e)) == '' and major((g, 'Dur', g), (c, 'Maj7', c)) == ''
    assert major((g, 'Moll', g), (c, 'Dur', c)) == '', "eine Molldominante schließt nicht"
    assert major((a, 'Moll', a), (e, 'Dur', e)) == '' and major(None, None) == ''
    minor = lambda before, final: cadence_type(before, final, a, 'minor')    # noqa: E731
    assert minor((e, 'Dur', e), (a, 'Moll', a)) == 'GS' and minor((e, 'Dur', e), (a, 'Dur', a)) == 'GS'
    assert minor((g, 'Dom7', g), (c, 'Dur', c)) == 'GS (III)'
    assert minor((d, 'Moll', f), (e, 'Dur', e)) == 'HS', "phrygischer Halbschluss"
    assert minor((e, 'Dur', e), (f, 'Dur', f)) == 'TS'
    assert minor((d, 'Moll', d), (a, 'Moll', a)) == 'PS'
    assert minor((d, 'Moll', d), (e, 'Moll', e)) == '', "die Molldominante ist kein Halbschluss"


def test_analysis_line_endings():
    """Der Schluss jeder Zeile: der letzte Terzklang unter dem Schlusston, der
    Klang davor aus derselben Zeile, die Schlussformel."""
    from analysis import cadence_rows, degree_rows, line_endings, line_spans, line_texts, numeral_text
    from notation import read_chorale
    chorale = read_chorale(_LINES_SOURCE, _LINES_VOICES, _LINES_TEXT)
    assert line_spans(chorale) == [(0, 16), (16, 36)]
    assert line_endings(chorale) == [
        {'step': 12, 'before': (7, 'Dur', 7), 'final': (0, 'Dur', 0), 'cadence': 'GS'},
        {'step': 28, 'before': (2, 'Moll', 5), 'final': (7, 'Dur', 7), 'cadence': 'HS'}]
    assert line_texts(chorale) == ['1. Nun danket Gott,', 'und singet.']
    assert line_texts(read_chorale(_LINES_SOURCE, _LINES_VOICES)) == []
    assert degree_rows(chorale)[1] == [(4, ('IV', '', '')), (4, ('V', '', '')), (4, ('I', '', '')), (4, ('V', '', '6'))]
    assert degree_rows(chorale)[2][3] == (4, None), "dieselbe Stufe wird nicht wiederholt"
    assert [label for row in cadence_rows(chorale) for _, label in row if label] == ['GS', 'HS']
    assert numeral_text((2, 'Moll', 5), chorale) == 'ii6' and numeral_text(None, chorale) == '·'

    # Bach bewegt die Unterstimmen unter der Fermate weiter: Es zählt der Klang, mit dem die Zeile endet
    src = "4/4 C:major C5 _ _ _ D5 _ _ _ C5^ _ _ _ _ _ _ _"
    moving = read_chorale(src, ["E4 _ _ _ G4 _ _ _ A4 _ _ _ G4 _ _ _".split(), "G3 _ _ _ B3 _ _ _ F4 _ _ _ E4 _ _ _".split(),
                                "C3 _ _ _ G3 _ _ _ F3 _ _ _ C3 _ _ _".split()])
    assert line_endings(moving) == [{'step': 12, 'before': (5, 'Dur', 5), 'final': (0, 'Dur', 0), 'cadence': 'PS'}]
    # kein Terzklang unter dem Schlusston: nichts zu benennen
    harsh = read_chorale(src, ["E4 _ _ _ G4 _ _ _ D4 _ _ _ _ _ _ _".split(), "G3 _ _ _ B3 _ _ _ F3 _ _ _ _ _ _ _".split(),
                               "C3 _ _ _ G3 _ _ _ E3 _ _ _ _ _ _ _".split()])
    assert line_endings(harsh)[0]['final'] is None and line_endings(harsh)[0]['cadence'] == ''
    # der Klang davor stammt aus derselben Zeile: Die zweite beginnt hier mit ihrem Schlusston
    lone = read_chorale("4/4 C:major C5^ _ _ _ C5^ _ _ _", ["E4 _ _ _ E4 _ _ _".split(), "G3 _ _ _ G3 _ _ _".split(),
                                                           "C3 _ _ _ C3 _ _ _".split()])
    assert [ending['before'] for ending in line_endings(lone)] == [None, None]
    # ohne Fermate am Ende zählt der Rest als weitere Zeile; ohne Tonart gibt es Klänge, aber keine Stufen
    open_end = read_chorale(_LINES_SOURCE.replace('D5^', 'D5'), _LINES_VOICES)
    assert line_spans(open_end) == [(0, 16), (16, 36)]
    keyless = read_chorale(_LINES_SOURCE.replace('C:major ', ''), _LINES_VOICES)
    assert degree_rows(keyless) == [] and line_endings(keyless)[0]['cadence'] == ''
    assert line_endings(keyless)[0]['final'] == (0, 'Dur', 0)


def test_analysis_comparison():
    """Die Übersicht stellt Fassungen derselben Melodie Zeile für Zeile
    nebeneinander: Schlüsse als Tabelle, darunter die Stufen aller Schläge."""
    from notation import compare_versions
    bach = _voices_to_target(_LINES_SOURCE, _LINES_VOICES)
    # eigene Fassung: Die zweite Zeile schließt auf der VII. Stufe (h-Moll) statt auf der Dominante
    other = [list(voice) for voice in _LINES_VOICES]
    other[1][28], other[2][28] = 'F#4', 'B2'
    own = _voices_to_target(_LINES_SOURCE, other)
    lines = compare_versions(_LINES_SOURCE, [('Bach', bach), ('ausgewogen', own)], _LINES_TEXT)
    assert lines[0] == 'Zeilenschlüsse in C-Dur: Klang davor – Schlussklang, Schlussformel'
    assert lines[1].split() == ['Zeile', 'Text', 'Bach', 'ausgewogen']
    assert lines[2].split()[-4:] == ['V–I', 'GS', 'V–I', 'GS'] and '1. Nun danket Gott,' in lines[2]
    assert lines[3].endswith('ii6–V  HS  ii6–vii'), "ohne Schlussformel bleibt es bei den beiden Klängen"
    assert lines[4] == '  Schlussklang auf derselben Stufe wie bei Bach: ausgewogen 1 von 2'
    assert lines[5] == ('  Nicht auf dem Grundton der Tonart schließen: Bach auf V (G-Dur; mixolydisch gelesen ist g der '
                        'Grundton), ausgewogen auf vii (h-Moll)')
    assert lines[6:9] == ['', 'Stufen je Schlag (· kein Terzklang, | Taktstrich)', '  Zeile 1: 1. Nun danket Gott,']
    assert lines[9] == '    Bach        I | IV V I' and lines[12] == '    Bach        V6 | I ii6 V V'
    assert lines[13] == '    ausgewogen  V6 | I ii6 vii vii'
    short = compare_versions(_LINES_SOURCE, [('Bach', bach), ('ausgewogen', own)], degrees=False)
    assert len(short) == 6 and short[1].split() == ['Zeile', 'Bach', 'ausgewogen'] and short[2].split()[0] == '1'
    assert len(compare_versions(_LINES_SOURCE, [('ChoraleHarmonizer', own)], degrees=False)) == 5
    assert compare_versions(_LINES_SOURCE.replace('C:major ', ''), [('Bach', bach)]) == []


def test_analysis_close_off_the_tonic():
    """Schließt ein Satz nicht auf der Tonika seiner Tonartangabe, sagt die
    Analyse, wo er schließt. Auf der fünften Stufe ist das bei Bach meist eine
    Kirchentonart: in Moll phrygisch, in Dur mixolydisch."""
    from analysis import off_tonic_close
    from notation import lilypond_source, read_chorale
    # a-Moll, Schluss auf E-Dur: wie Bachs phrygische Choräle
    source = "4/4 A:minor C5 _ _ _ B4 _ _ _ A4 _ _ _ G#4^ _ _ _"
    voices = ["E4 _ _ _ E4 _ _ _ F4 _ _ _ E4 _ _ _".split(), "A3 _ _ _ G#3 _ _ _ A3 _ _ _ B3 _ _ _".split(),
              "A2 _ _ _ E3 _ _ _ D3 _ _ _ E3 _ _ _".split()]
    phrygian = read_chorale(source, voices)
    assert off_tonic_close(phrygian) == 'V (E-Dur; phrygisch gelesen ist e der Grundton)'
    assert ('Der Satz schließt auf V (E-Dur; phrygisch gelesen ist e der Grundton), nicht auf dem Grundton der '
            'Tonart.') in lilypond_source(phrygian, 'Titel')
    # derselbe Satz als b-Moll gelesen: Der Schlussklang heißt wie in der Vorzeichnung, Ges und nicht Fis
    flat = read_chorale("4/4 B-:minor F5 _ _ _ F#5^ _ _ _",
                        ["B-4 _ _ _ B-4 _ _ _".split(), "C#4 _ _ _ C#4 _ _ _".split(), "B-2 _ _ _ F#3 _ _ _".split()])
    assert off_tonic_close(flat) == 'VI (Ges-Dur)'
    # die Tonartangabe trifft den Satz nicht: Mollparallele, Durparallele oder eine Quinte zu hoch
    close = ["C5 _ _ _ C5^ _ _ _", ["G4 _ _ _ G4 _ _ _".split(), "E4 _ _ _ E4 _ _ _".split(), "C3 _ _ _ C3 _ _ _".split()]]
    assert off_tonic_close(read_chorale("4/4 A:minor " + close[0], close[1])) == 'III (C-Dur, eher die Tonart des Satzes)'
    assert off_tonic_close(read_chorale("4/4 G:major " + close[0], close[1])) == 'IV (C-Dur, eher die Tonart des Satzes)'
    relative = ["A4 _ _ _ A4 _ _ _".split(), close[1][1], "A2 _ _ _ A2 _ _ _".split()]
    assert off_tonic_close(read_chorale("4/4 C:major " + close[0], relative)) == 'vi (a-Moll, eher die Tonart des Satzes)'
    picardy = ["C#5 _ _ _ C#5^ _ _ _", ["A4 _ _ _ A4 _ _ _".split(), "E4 _ _ _ E4 _ _ _".split(), "A2 _ _ _ A2 _ _ _".split()]]
    assert off_tonic_close(read_chorale("4/4 C:major " + picardy[0], picardy[1])) == \
        'VI (A-Dur; der Satz steht eher in a-Moll)'
    # Dur mit Schluss auf der Dominante: mixolydisch gelesen
    assert off_tonic_close(read_chorale(_LINES_SOURCE, _LINES_VOICES)) == \
        'V (G-Dur; mixolydisch gelesen ist g der Grundton)'
    # Schluss auf der Tonika, kein Terzklang am Schluss, keine Tonart: kein Hinweis
    tonic = [list(voice) for voice in _LINES_VOICES]
    tonic[0][28], tonic[1][28], tonic[2][28] = 'G4', 'E4', 'C3'
    assert off_tonic_close(read_chorale(_LINES_SOURCE.replace('D5^ _ _ _ _ _ _ _', 'C5^ _ _ _ _ _ _ _'), tonic)) == ''
    assert 'nicht auf dem Grundton' not in lilypond_source(
        read_chorale(_LINES_SOURCE.replace('D5^ _ _ _ _ _ _ _', 'C5^ _ _ _ _ _ _ _'), tonic), 'Titel')
    hollow = [list(voice) for voice in _LINES_VOICES]
    hollow[0][28], hollow[1][28], hollow[2][28] = 'D4', 'D4', 'D3'
    assert off_tonic_close(read_chorale(_LINES_SOURCE, hollow)) == ''
    assert off_tonic_close(read_chorale(_LINES_SOURCE.replace('C:major ', ''), _LINES_VOICES)) == ''


def test_analysis_church_mode():
    """Steht der Choral in einer Kirchentonart, nennen Notenblatt und Analyse
    sie beim Namen, lesen die Stufen in ihrer tonalen Lesart und erwarten den
    Schluss auf ihrem Grundton."""
    from analysis import church_mode_note, comparison, key_text, off_tonic_close
    from bach_likeness import analyze
    from notation import lilypond_source, read_chorale
    # die Töne von a-Moll, Schluss auf E-Dur
    melody = "C5 _ _ _ B4 _ _ _ A4 _ _ _ G#4^ _ _ _"
    voices = ["E4 _ _ _ E4 _ _ _ F4 _ _ _ E4 _ _ _".split(), "A3 _ _ _ G#3 _ _ _ A3 _ _ _ B3 _ _ _".split(),
              "A2 _ _ _ E3 _ _ _ D3 _ _ _ E3 _ _ _".split()]
    phrygian = read_chorale("4/4 E:phrygian " + melody, voices)
    assert (phrygian['tonic'], phrygian['mode'], phrygian['final'], phrygian['key_mode']) == (9, 'minor', 4, 'phrygian')
    assert phrygian['signature'] == 0
    assert key_text(phrygian) == 'e-phrygisch (Stufen in a-Moll)'
    assert off_tonic_close(phrygian) == '', "der Schluss auf E-Dur ist der Grundton"
    source = lilypond_source(phrygian, 'Titel')
    assert '\\key a \\minor' in source and 'instrumentName = "a-Moll:"' in source
    assert ('Der Choral steht in e-phrygisch: Die Stufen sind in a-Moll gelesen, sein Grundton e ist dort die '
            'V. Stufe. Stufen in a-Moll:') in source
    assert 'nicht auf dem Grundton' not in source
    lines = comparison([('Bach', phrygian)])
    assert lines[0] == 'Zeilenschlüsse in e-phrygisch (Stufen in a-Moll): Klang davor – Schlussklang, Schlussformel'
    assert lines[2] == '  1     iv–V  HS' and lines[6] == '    Bach  i V iv V'
    assert not any('Grundton der Tonart' in line for line in lines)
    # dieselben Noten mit der geschätzten Tonart: Stufen und Vorzeichnung gleich, nur der Schluss gilt als fremd
    estimated = read_chorale("4/4 A:minor " + melody, voices)
    assert (estimated['final'], estimated['key_mode']) == (9, 'minor') and key_text(estimated) == 'a-Moll'
    assert off_tonic_close(estimated) == 'V (E-Dur; phrygisch gelesen ist e der Grundton)'
    assert comparison([('Bach', estimated)])[2] == lines[2]
    # ein Satz, der in a-Moll schließt statt auf dem Grundton e
    tonal_close = read_chorale("4/4 E:phrygian C5 _ _ _ B4 _ _ _ A4^ _ _ _",
                               ["E4 _ _ _ E4 _ _ _ E4 _ _ _".split(), "A3 _ _ _ G#3 _ _ _ C4 _ _ _".split(),
                                "A2 _ _ _ E3 _ _ _ A2 _ _ _".split()])
    assert off_tonic_close(tonal_close) == 'i (a-Moll)'
    assert 'Der Satz schließt auf i (a-Moll), nicht auf dem Grundton der Tonart.' in lilypond_source(tonal_close, 'T')

    lower = ["A4 _ _ _ A4 _ _ _".split(), "F4 _ _ _ F4 _ _ _".split(), "D3 _ _ _ D3 _ _ _".split()]
    dorian = read_chorale("4/4 D:dorian D5 _ _ _ D5^ _ _ _", lower)
    assert (dorian['tonic'], dorian['mode'], dorian['final'], dorian['signature']) == (2, 'minor', 2, -1)
    assert church_mode_note(dorian) == ('Der Choral steht in d-dorisch: Die Stufen sind in d-Moll gelesen, die sechste '
                                        'Stufe ist hier meist die große.')
    assert off_tonic_close(dorian) == ''
    upper = ["G4 _ _ _ G4 _ _ _".split(), "B3 _ _ _ B3 _ _ _".split(), "G2 _ _ _ G2 _ _ _".split()]
    mixolydian = read_chorale("4/4 G:mixolydian D5 _ _ _ D5^ _ _ _", upper)
    assert (mixolydian['tonic'], mixolydian['mode'], mixolydian['final'], mixolydian['signature']) == (0, 'major', 7, 0)
    assert church_mode_note(mixolydian) == ('Der Choral steht in G-mixolydisch: Die Stufen sind in C-Dur gelesen, '
                                            'sein Grundton g ist dort die V. Stufe.')
    assert off_tonic_close(mixolydian) == ''
    assert church_mode_note(estimated) == '' and church_mode_note(read_chorale("4/4 " + melody, voices)) == ''

    # die Kennzahlen: Der Schluss auf dem Grundton zählt als Schluss auf der Tonika, Stufen bleiben in a-Moll
    target = _voices_to_target("4/4 E:phrygian " + melody, voices)
    measured, guessed = analyze("4/4 E:phrygian " + melody, target), analyze("4/4 A:minor " + melody, target)
    assert measured.counts['schluss'] == {'Tonika-Dur': 1} and guessed.counts['schluss'] == {'anderes: Dur': 1}
    assert measured.counts['stufe_minor'] == guessed.counts['stufe_minor'] and measured.rule_scores == guessed.rule_scores


def _voices_to_target(source, lower):
    """Quelle und Unterstimmen (Token-Listen) -> Satz als Token-Text."""
    soprano = [t for t in source.split() if t != '|' and '/' not in t and ':' not in t]
    bars = set()
    step = 0
    for token in source.split():
        if token == '|':
            bars.add(step)
        elif '/' not in token and ':' not in token:
            step += 1
    out = []
    for step, group in enumerate(zip(soprano, *lower)):
        out += ['|'] if step in bars else []
        out.append(' '.join(group) + ' ;')
    return ' '.join(out)


def test_outputs_are_stored_for_reading():
    """write_test_outputs legt die Sätze auch als Token-Folgen ab, lesbar mit
    `bach_likeness.py show`."""
    import contextlib
    import io
    from bach_likeness import load_result, show
    from generation import write_test_outputs
    src = "4/4 C:major C5 _ _ _ D5 _ _ _ | C5^ _ _ _"
    bach = ("C5 G4 E4 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; D5 G4 D4 B2 ; _ _ _ _ ; _ _ F4 _ ; _ _ _ _ ; "
            "| C5^ G4 E4 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;")
    setting = bach.replace("D5 G4 D4 B2", "D5 G4 B3 G2")

    class Stub:
        def transform(self, source, repeats=None, closes=None):
            return setting

    with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
        write_test_outputs(Stub(), [(src, bach)], output_dir=d)
        stored = load_result(os.path.join(d, 'saetze.json'))
        assert os.path.exists(os.path.join(d, '1-ChoraleHarmonizer.mid'))
    entry = stored['chorales'][0]
    assert (entry['index'], entry['src'], entry['bach'], entry['outs']) == (1, src, bach, [setting])
    assert entry['name'] == '1' and entry['files'] == ['1-Bach', '1-ChoraleHarmonizer'] and 'title' not in entry
    assert stored['meta']['data_file'] == C.RAW_DATA_FILE
    out = io.StringIO()
    show(entry['src'], entry['outs'][0], out=out)
    assert 'T2 ' in out.getvalue() and 'V' in out.getvalue()


# Der Alt wiederholt sein c über den Taktstrich, dort als Vorhalt zum d, und löst ihn nach einer Achtel auf
_SUSPENSION_SOURCE = "1/4 C:major E5 _ _ _ | D5 _ _ _ | C5^ _ _ _"
_SUSPENSION = ("E5 C5 G4 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; | D5 C5 G4 G3 ; _ _ _ _ ; _ B4 _ _ ; _ _ _ _ ; "
               "| C5^ C5 G4 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;")


def test_suspensions_are_tied():
    """Über den Taktstrich bleibt der Vorhalt liegen, der wiederholte Akkordton nicht; kein Ton ändert seine Höhe, und
    der Schritt lässt sich zurücknehmen."""
    from ties import repeated_notes, strike_again, tie_over
    if not os.path.exists(C.TIES_DATA_FILE):
        raise SkipTest("Datei mit Überbindungen fehlt")
    source, setting = _SUSPENSION_SOURCE, _SUSPENSION
    notes = repeated_notes(source, setting)
    assert [(note.step, note.voice, note.tied) for note in notes] == [(4, 1, False), (4, 2, False), (8, 2, False)]
    assert notes[0].traits == (True, True, False, True, False, False, False)
    tied = tie_over(source, setting)
    assert tied == setting.replace('| D5 C5 G4', '| D5 _ G4')
    assert strike_again(source, tied) == setting == strike_again(source, setting)
    assert [note.tied for note in repeated_notes(source, tied)] == [True, False, False]
    assert [note.traits for note in repeated_notes(source, tied)] == [note.traits for note in notes]
    assert tie_over(source, setting, repeats=[(0, 0)]) == setting, "nicht über ein Wiederholungszeichen"
    assert tie_over(source.replace('E5', 'E5^'), setting.replace('E5', 'E5^')) == setting.replace('E5', 'E5^'), \
        "nicht in eine neue Zeile"
    restore = _with_config(TIES_LIKE_BWV=None)
    try:
        assert tie_over(source, setting) == setting
    finally:
        restore()


def test_ties_are_counted_on_bach():
    """Die Bindungen stehen in der Datei mit Überbindungen, sonst gleicht sie der Hauptdatei. Gezählt wird an den
    Trainingschorälen der gewählten Werke: In der Sammlung bindet Bach viel öfter als in den Kantaten."""
    import ties
    if not (os.path.exists(C.TIES_DATA_FILE) and os.path.exists(DATA_FILES[2])):
        raise SkipTest("Datendateien fehlen")
    main, bach = _load_data_file(DATA_FILES[2])[0][6::12], ties._bach(C.TIES_DATA_FILE)
    assert len(main) == len(bach) == 366
    notes = [ties.repeated_notes(*pair) for pair in bach]
    assert (sum(map(len, notes)), sum(note.tied for own in notes for note in own)) == (3258, 599)
    assert all(sounding_tokens(plain) == sounding_tokens(own) for (_, plain), (_, own) in zip(main, bach))
    struck = [(ties.strike_again(source, own), plain) for (source, own), (_, plain) in zip(bach, main)]
    assert sum(own == plain for own, plain in struck) == 265, "die übrigen binden auch innerhalb eines Taktes"
    assert sum(ties.bach_with_ties(plain) == own for (_, plain), (_, own) in zip(main, bach)) == 365, \
        "BWV 274 steht zweimal da, mit verschiedenen Bindungen"

    def chance(works, *traits):
        weights = ties._habit(C.TIES_DATA_FILE, works, C.SPLIT, tuple(C.VAL_RIEMENSCHNEIDER), tuple(C.TEST_RIEMENSCHNEIDER))
        return 1 / (1 + math.exp(-weights[0] - sum(weights[1 + ties.TRAITS.index(trait)] for trait in traits)))
    suspension = ('dissonant auf der Eins', 'danach abwärts', 'danach kurz')
    assert chance((253, 438), *suspension) > 0.5 > 0.25 > chance((1, 252), *suspension)
    assert chance((253, 438)) < 0.05, "ein wiederholter Akkordton setzt neu ein"


def test_outputs_are_tied():
    """Gespeichert und notiert ist der Satz mit Bindungen; die Regelereignisse sind die des Satzes, wie das Modell ihn
    kennt."""
    import gui
    from generation import write_test_outputs
    from rules import rule_key, rule_violation_events
    if not os.path.exists(C.TIES_DATA_FILE):
        raise SkipTest("Datei mit Überbindungen fehlt")
    source = _SUSPENSION_SOURCE

    class Stub:
        def transform(self, source, repeats=None, closes=None):
            return _SUSPENSION

    with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
        restore = _with_config(OUTPUT_DIR=d, EXPORT_PDF=False, EXPORT_MP3=False, EXPORT_LILYPOND=True)
        try:
            entry = write_test_outputs(Stub(), [(source, None)], output_dir=os.path.join(d, 'lauf'))[0]
            with open(os.path.join(d, 'lauf', '1-ChoraleHarmonizer.ly'), encoding='utf-8') as handle:
                notes = handle.read()
            view = gui.setting_view('lauf', '1')['versions'][0]['layout']
        finally:
            restore()
    assert entry['outs'] == [_SUSPENSION.replace('| D5 C5 G4', '| D5 _ G4')]
    assert "c''4~" in notes
    alto = view['voices'][1]
    assert [piece[:3] for piece in alto[0] + alto[1]] == [['C5', 4, True], ['C5', 2, False], ['B4', 2, False]]
    assert view['events'] == [list(event) for event in rule_violation_events(_SUSPENSION.split(), *rule_key(source))]


_SHORT_SOURCE = "4/4 C:major C5 _ _ _ D5 _ _ _ | C5^ _ _ _"
_SHORT_BACH = ("C5 G4 E4 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; D5 G4 D4 B2 ; _ _ _ _ ; _ _ F4 _ ; _ _ _ _ ; "
               "| C5^ G4 E4 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;")
_SHORT_SETTING = _SHORT_BACH.replace("D5 G4 D4 B2", "D5 G4 B3 G2")


def test_outputs_name_the_chorale():
    """Titel und BWV-Nummer stehen in der Ausgabe, über den Noten, in
    saetze.json und in der Übersicht am Ende. Eine Melodie ohne Bachs Satz
    bekommt nur die eigenen Fassungen."""
    from bach_likeness import load_result
    from generation import write_test_outputs
    from notation import read_chorale, to_music21

    class Stub:
        def transform(self, source, repeats=None, closes=None):
            return _SHORT_SETTING

    info = {'riemenschneider': 7, 'bwv': '17.7', 'title': 'Nun lob, mein’ Seel’, den Herren'}
    restore = _with_config(EXPORT_PDF=False, EXPORT_LILYPOND=True)
    try:
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as printed:
            entries = write_test_outputs(Stub(), [(_SHORT_SOURCE, _SHORT_BACH), (_SHORT_SOURCE, None)], output_dir=d,
                                         presets=['konservativ'], infos=[info, None], names=['1', 'R150'])
            stored = load_result(os.path.join(d, 'saetze.json'))['chorales']
            files = sorted(os.listdir(d))
            own = open(os.path.join(d, '1-ChoraleHarmonizer-konservativ.ly'), encoding='utf-8').read()
            bach = open(os.path.join(d, '1-Bach.ly'), encoding='utf-8').read()
            nameless = open(os.path.join(d, 'R150-ChoraleHarmonizer-konservativ.ly'), encoding='utf-8').read()
    finally:
        restore()
        from style_model import set_preset
        set_preset('ausgewogen')
    assert stored == entries and len(entries) == 2
    assert [entries[0][key] for key in ('name', 'title', 'bwv', 'riemenschneider')] == ['1', info['title'], '17.7', 7]
    assert entries[0]['files'] == ['1-Bach', '1-ChoraleHarmonizer-konservativ']
    assert entries[1]['bach'] is None and entries[1]['files'] == ['R150-ChoraleHarmonizer-konservativ']
    assert 'title' not in entries[1]
    assert '1-Bach.mid' in files and 'R150-ChoraleHarmonizer-konservativ.mxl' in files
    assert not any(name.startswith('R150-Bach') for name in files)

    assert f'title = "{info["title"]}"' in own and 'subtitle = "BWV 17.7"' in own
    assert 'composer = "Satz: ChoraleHarmonizer (konservativ)"' in own
    assert 'composer = "Satz: Johann Sebastian Bach"' in bach
    assert 'title = "R150-ChoraleHarmonizer-konservativ"' in nameless      # ohne Eintrag: der Dateiname, wie bisher
    assert 'subtitle' not in nameless and 'composer' not in nameless
    score = to_music21(read_chorale(_SHORT_SOURCE, lower_voices(_SHORT_BACH)), info['title'], composer='Satz: X')
    assert score.metadata.title == info['title'] and score.metadata.composer == 'Satz: X'

    text = printed.getvalue()
    assert f'─── BEISPIEL 1: {info["title"]} (BWV 17.7) ───' in text and '─── BEISPIEL R150 ───' in text
    overview = text[text.index('ÜBERSICHT'):]
    assert f'1     {info["title"]} (BWV 17.7, Riemenschneider 7)' in overview
    assert 'R150  4/4 C:major' in overview and '1-Bach, 1-ChoraleHarmonizer-konservativ' in overview


def test_outputs_seed_each_setting():
    """write_test_outputs mit seed: Jede Fassung bekommt ihren eigenen Zufall
    aus Seed, Riemenschneider-Nummer und Preset. Sie fällt dann gleich aus,
    egal welche Choräle und Presets vor ihr an der Reihe waren. Ohne seed
    läuft ein einziger Zufallsstrom durch alle Fassungen."""
    import torch
    from bach_likeness import load_result
    from generation import preset_number, write_test_outputs

    class Stub:
        """Merkt sich je Fassung, was der Zufall als Nächstes geliefert hätte."""
        def __init__(self):
            self.draws = []

        def transform(self, source, repeats=None, closes=None):
            self.draws.append(round(float(torch.rand(1)), 6))
            return _SHORT_SETTING

    first, second = {'riemenschneider': 7, 'bwv': '17.7', 'title': 'Eins'}, {'riemenschneider': 9, 'bwv': '9.9', 'title': 'Zwei'}

    def draws(infos, presets, seed, start=0):
        """Die Würfe je Fassung, in der Reihenfolge Choral, dann Preset."""
        stub = Stub()
        restore = _with_config(EXPORT_PDF=False, EXPORT_LILYPOND=False, EXPORT_ANALYSIS=False)
        torch.manual_seed(start)
        try:
            with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
                write_test_outputs(stub, [(_SHORT_SOURCE, _SHORT_BACH)] * len(infos), output_dir=d, presets=presets,
                                   infos=infos, seed=seed)
                meta = load_result(os.path.join(d, 'saetze.json'))['meta']
        finally:
            restore()
            from style_model import set_preset
            set_preset('ausgewogen')
        assert meta['seed'] == seed
        return stub.draws

    both = draws([first, second], ['konservativ', 'ausgewogen'], seed=0)
    assert len(set(both)) == 4, "jede Fassung würfelt anders"
    assert draws([second], ['ausgewogen'], seed=0) == [both[3]], "unabhängig von Choral und Preset davor"
    assert draws([second, first], ['ausgewogen', 'konservativ'], seed=0, start=5) == [both[3], both[2], both[1], both[0]]
    assert draws([first, second], ['konservativ', 'ausgewogen'], seed=1) != both, "ein anderer Seed, andere Würfe"
    # ohne Eintrag im Verzeichnis zählt die Stelle des Chorals
    third = {'riemenschneider': 2, 'bwv': '2.2', 'title': 'Drei'}
    assert draws([None, None], None, seed=0)[1] == draws([None, third], None, seed=0)[1]
    numbers = {preset_number(name) for name in ('konservativ', 'ausgewogen', 'kuehn', None)}
    assert len(numbers) == 4 and all(0 <= number < 1000 for number in numbers)

    # ohne seed: ein Strom; die zweite Fassung hängt daran, dass es eine erste gab
    stream = draws([first, second], None, seed=None)
    assert draws([first, second], None, seed=None) == stream, "bei gleichem Start wiederholbar"
    assert draws([second], None, seed=None) == [stream[0]] and stream[0] != stream[1]


def test_outputs_carry_text_and_analysis():
    """Der Liedtext aus dem Verzeichnis steht unter dem Sopran, die
    Wiederholungszeichen im Notenbild, Stufen und Schlussformeln unter dem
    Bass; analyse.txt stellt die Fassungen nebeneinander. Beides lässt sich in
    config.py abschalten, die MIDI-Datei bleibt davon unberührt."""
    import json
    from generation import write_test_outputs
    bach = _voices_to_target(_LINES_SOURCE, _LINES_VOICES)
    other = [list(voice) for voice in _LINES_VOICES]
    other[1][28], other[2][28] = 'F#4', 'B2'
    own = _voices_to_target(_LINES_SOURCE, other)

    class Stub:
        def transform(self, source, repeats=None, closes=None):
            return own

    info = {'riemenschneider': 7, 'bwv': '17.7', 'title': 'Nun danket Gott', 'text': _LINES_TEXT, 'repeats': [[0, 3]]}

    def run(**switches):
        restore = _with_config(EXPORT_PDF=False, EXPORT_LILYPOND=True, **switches)
        try:
            with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as printed:
                write_test_outputs(Stub(), [(_LINES_SOURCE, bach), (_LINES_SOURCE, None)], output_dir=d,
                                   infos=[info, None], names=['1', 'eigene'])
                files = {name: open(os.path.join(d, name), 'rb').read() for name in sorted(os.listdir(d))}
        finally:
            restore()
        return files, printed.getvalue()

    files, printed = run()
    score = files['1-ChoraleHarmonizer.ly'].decode('utf-8')
    assert '\\lyricsto "sopran" \\textA' in score and '\\lyricsto "sopran" \\textB' in score
    assert '"1. Nun" "dan" -- "ket" "Gott,"' in score and '\\bar ":|."' in score
    assert 'Stufen in C-Dur' in score and 'HS Halbschluss' not in score, "die eigene Fassung schließt auf vii"
    assert 'GS Ganzschluss, HS Halbschluss' in files['1-Bach.ly'].decode('utf-8')
    assert 'lyricsto' not in files['eigene-ChoraleHarmonizer.ly'].decode('utf-8'), "ohne Eintrag im Verzeichnis kein Text"
    analysis = files['analyse.txt'].decode('utf-8').splitlines()
    assert analysis[0].startswith('Harmonische Analyse der Sätze in diesem Verzeichnis (Modell ')
    assert 'Kirchentonarten: Steht ein Choral dorisch, phrygisch oder mixolydisch' in analysis[8]
    start = analysis.index('1  Nun danket Gott (BWV 17.7)')
    assert analysis[start + 2] == 'Zeilenschlüsse in C-Dur: Klang davor – Schlussklang, Schlussformel'
    assert analysis[start + 3].split() == ['Zeile', 'Text', 'Bach', 'ChoraleHarmonizer']
    assert '    Bach               V6 | I ii6 V V' in analysis
    assert 'eigene  4/4 C:major' in analysis, "ohne Bachs Satz steht die eigene Fassung allein"
    assert printed.count('Zeilenschlüsse in C-Dur') == 2 and 'Stufen je Schlag' not in printed
    assert printed.splitlines()[-2].endswith('analyse.txt') and printed.splitlines()[-1].startswith('  Gebraucht: ')
    times = json.loads(files['zeiten.json'])
    assert times['start'] == 0 and {name: len(rows) for name, rows in times['chorales'].items()} == {'1': 1, 'eigene': 1}

    without_text, _ = run(EXPORT_LYRICS=False)
    assert 'lyricsto "sopran"' not in without_text['1-Bach.ly'].decode('utf-8')
    assert '\\bar ":|."' not in without_text['1-Bach.ly'].decode('utf-8') and 'analyse.txt' in without_text
    without_analysis, printed = run(EXPORT_ANALYSIS=False)
    plain = without_analysis['1-Bach.ly'].decode('utf-8')
    assert 'Stufen in' not in plain and 'lyricsto "sopran"' in plain
    assert 'analyse.txt' not in without_analysis and 'Zeilenschlüsse' not in printed and 'analyse.txt' not in printed
    assert files['1-Bach.mid'] == without_text['1-Bach.mid'] == without_analysis['1-Bach.mid'], \
        "die MIDI-Datei enthält nur die Töne"


def test_likeness_chorales_outside_the_data_file():
    """Die Messmenge 'extra' (Bachs Sätze, die nicht in der Datendatei
    stehen), die Datendatei, zu der eine Messung gehört, und Einträge ohne
    Bachs Satz: Sie zählen in keinem Vergleich mit."""
    import json

    from bach_likeness import data_file_of, evaluate, main, paired_difference, run_spread, select_chorales, with_bach
    from data_prep import EXTRA_INDEX, load_raw_dataset
    from music_tokenizer import MusicTokenizer
    compound = '12/8 C:major C5 _ _ _ _ _'
    outside = [{'riemenschneider': 9, 'bwv': '9', 'title': 'Neun', 'reason': '5 Stimmen',
                'source': _SHORT_SOURCE, 'bach': _SHORT_BACH},
               {'riemenschneider': 11, 'bwv': '11', 'title': 'Elf', 'reason': 'nur die Melodie', 'source': _SHORT_SOURCE},
               {'riemenschneider': 10, 'bwv': '10', 'title': 'Zehn', 'reason': 'Taktart 12/8',
                'source': compound, 'bach': _SHORT_BACH}]
    with tempfile.TemporaryDirectory() as tmp:
        path = _toy_data_file(tmp, [3, 7], _unrelated_melodies(2), excluded=outside)
        restore = _with_config(RAW_DATA_FILE=path)
        try:
            raw = load_raw_dataset()
            assert select_chorales(raw, 'extra') == [(EXTRA_INDEX + 9, _SHORT_SOURCE, _SHORT_BACH),
                                                     (EXTRA_INDEX + 10, compound, _SHORT_BACH)]
            tokenizer = MusicTokenizer()
            tokenizer.build_vocab(raw + [[_SHORT_SOURCE, _SHORT_BACH]])
            assert [index for index, _, _ in select_chorales(raw, 'extra', tokenizer)] == [EXTRA_INDEX + 9]
        finally:
            restore()

        entries = [{'index': 1, 'src': _SHORT_SOURCE, 'bach': _SHORT_BACH, 'outs': [_SHORT_SETTING],
                    'title': 'Neun', 'bwv': '9', 'riemenschneider': 9},
                   {'index': 2, 'src': _SHORT_SOURCE, 'bach': None, 'outs': [_SHORT_SETTING]}]
        new, old = os.path.join(tmp, 'neu.json'), os.path.join(tmp, 'alt.json')
        with open(new, 'w', encoding='utf-8') as f:
            json.dump({'meta': {'data_file': 'daten/x'}, 'chorales': entries}, f)
        with open(old, 'w', encoding='utf-8') as f:
            json.dump({'meta': {}, 'chorales': entries}, f)
        assert data_file_of(new) == 'daten/x' and data_file_of(f'{new},{old}') == 'daten/x'
        assert data_file_of(old) == C.LEGACY_DATA_FILE and data_file_of([old, new]) == C.LEGACY_DATA_FILE
        assert len(with_bach(entries)) == 1 and evaluate(entries)['n_chorales'] == 1
        difference = paired_difference(old, new, samples=20, family_of={(_SHORT_SOURCE, _SHORT_BACH): 'x'})
        assert difference['n_chorales'] == 1 and len(run_spread(new)['laeufe']) == 1

        # show nennt den Titel; ohne Bachs Satz gibt es keinen zu zeigen
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            main(['show', new, '1'])
        assert printed.getvalue().startswith('Choral 1, Neun (BWV 9), 4/4 C:major, Fassung 0')
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                main(['show', new, '2', '--bach'])
        except SystemExit:
            pass
        else:
            raise AssertionError("zu einer Melodie ohne Bachs Satz gibt es keinen Satz von Bach zu zeigen")


def test_likeness_dissonance_treatment():
    from bach_likeness import dissonance_counts
    from token_format import parse_grid
    # Durchgang im Bass (C3-D3-E3 in Achteln): dissonant, aber schrittweise
    # erreicht und verlassen => weder D1 noch D2
    passing = ("C5 E4 G3 C3 ; _ _ _ _ ; _ _ _ D3 ; _ _ _ _ ; "
               "_ _ _ E3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;")
    c = dissonance_counts(parse_grid(passing.split()))
    assert c['paare_leicht'] == 3 and c['D1_leicht'] == 0 and c['D2_leicht'] == 0
    # Alt springt auf leichter Zeit in die Sekunde zum liegenden Tenor (E4 -> A4
    # gegen G3) und springt wieder ab, der Tenor springt ebenfalls weiter
    leap = ("C5 E4 G3 C3 ; _ _ _ _ ; _ A4 _ _ ; _ _ _ _ ; "
            "_ E4 C4 _ ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;")
    c = dissonance_counts(parse_grid(leap.split()))
    assert c['D2_leicht'] == 1 and c['D3_leicht'] == 1 and c['D1_leicht'] == 1
    assert c['D2_schwer'] == 0
    # Dieselbe angesprungene Dissonanz, aber schrittweise abwärts aufgelöst: nur D2
    resolved = ("C5 E4 G3 C3 ; _ _ _ _ ; _ A4 _ _ ; _ _ _ _ ; "
                "_ G4 _ _ ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;")
    c = dissonance_counts(parse_grid(resolved.split()))
    assert c['D2_leicht'] == 1 and c['D3_leicht'] == 0 and c['D1_leicht'] == 0


def test_likeness_headline_and_agreement():
    from bach_likeness import agreement, analyze, evaluate, headline, tvd
    src = "4/4 C:major C5 _ _ _ D5 _ _ _ E5 _ _ _ C5^ _ _ _"
    plain = ("C5 E4 G3 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; "
             "D5 D4 G3 B2 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; "
             "E5 E4 G3 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; "
             "C5^ E4 G3 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;")
    moving = plain.replace("C5 E4 G3 C3 ; _ _ _ _ ; _ _ _ _ ;", "C5 E4 G3 C3 ; _ _ _ _ ; _ _ _ D3 ;", 1)
    a = analyze(src, plain)
    h = headline(a)
    assert a.steps == 16 and h['achtelbewegung'] == 0.0
    assert h['einsaetze'] == 12.0            # 4 Schläge x 3 Stimmen auf 16 Sechzehntel
    assert h['schluss_tonika_dur'] == 100.0 and h['schluss_mollterz'] == 0.0
    assert h['schlag_dissonant'] == 0.0
    m = analyze(src, moving)
    assert headline(m)['achtelbewegung'] == 25.0   # einer von vier Schlägen
    assert headline(m)['achtel_dissonant'] == 100.0  # C-E-G über D: kein Terzklang
    # Übereinstimmung: mit sich selbst 100 %, Schlag-Klänge bleiben trotz Durchgang gleich
    same = agreement([m], a)
    assert same['n'] == 4 and same['grundton'] == same['n_grundton'] == 4 and same['tonklassen'] == 4
    assert h['dissonanz_kette'] == 0.0 and h['kadenz_unklar'] == 0.0
    assert h['dur_dreiklang_dur'] == 100.0 and h['septakkorde'] == 0.0
    # zweiter und dritter Schlag ohne Terzklang, dazwischen bleibt alles liegen:
    # eine Kette, und der Schlag vor der Fermate ist unklar
    blurred = plain.replace("D5 D4 G3 B2", "D5 E4 G3 C3").replace("E5 E4 G3 C3", "E5 D4 G3 C3")
    b = headline(analyze(src, blurred))
    assert b['dissonanz_kette'] == 100 / 16 and b['kadenz_unklar'] == 100.0
    # dieselben Ereignisse zählt die Regelmaschine der Suche
    assert _rules(blurred).count('dissonanz_kette') == 1 and _rules(blurred).count('kadenz_unklar') == 1
    seventh = headline(analyze(src, plain.replace("D5 D4 G3 B2", "D5 F4 G3 B2")))   # G7 auf dem zweiten Schlag
    assert seventh['septakkorde'] == 25.0 and seventh['dur_dreiklang_dur'] == 75.0
    minor_end = plain.replace("C5^ E4 G3 C3", "C5^ E-4 G3 C3")
    result = evaluate([{'src': src, 'bach': plain, 'outs': [minor_end]}])
    assert result['modell']['schluss_mollterz'] == 100.0 and result['bach']['schluss_mollterz'] == 0.0
    assert result['kontrolle']['gleiche_tonklassen'] == 75.0
    assert tvd({'a': 1}, {'a': 1}) == 0.0 and tvd({'a': 1}, {'b': 1}) == 1.0


def _quarters(*beats):
    """Satz aus Viertelklängen ('S A T B' je Schlag, '|' für den Taktstrich)."""
    return ' '.join(beat if beat == '|' else f"{beat} ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;" for beat in beats)


_TWO_LINES = "4/4 C:major C5 _ _ _ D5 _ _ _ E5 _ _ _ B4^ _ _ _ | C5 _ _ _ D5 _ _ _ D5 _ _ _ C5^ _ _ _"


def _two_lines(first_close, second_close="C5^ G4 E4 C3"):
    """Satz zu _TWO_LINES: Die erste Zeile endet unter dem Leitton auf first_close."""
    return _quarters("C5 G4 E4 C3", "D5 G4 D4 B2", "E5 G4 E4 C3", first_close, "|",
                     "C5 G4 E4 C3", "D5 A4 F4 D3", "D5 G4 B3 G2", second_close)


def test_likeness_line_endings():
    """Zeilenschlüsse im Maßstab: Gezählt wird der Klang, mit dem die Zeile
    endet, als Stufe der tonalen Lesart; verglichen wird er mit Bachs Klang
    an derselben Zeile (Grundton und Terz)."""
    from bach_likeness import agreement, analyze, evaluate, headline, line_endings_of
    bach = _two_lines("B4^ G4 D4 G3")             # unter dem Leitton die Dominante
    mediant = _two_lines("B4^ G#4 E4 E3")         # E-Dur: die III. Stufe
    endings = line_endings_of(_TWO_LINES, mediant)
    assert [(e['sopran'], e['stufe'], e['klang'], e['stelle'], e['fermate']) for e in endings] == [
        ('7', 'III', 'III', 'sonst', True), ('1', 'I', 'I', 'letzte', True)]
    assert endings[1]['davor'] == 'V' and endings[1]['grundstellung'] and endings[0]['schritt'] == 12
    assert [e['ton'] for e in endings] == [3, 7]
    # die Terz gehört zum Klang, nicht zur Stufe: e-Moll ist dieselbe Stufe, aber ein anderer Klang
    minor = line_endings_of(_TWO_LINES, _two_lines("B4^ G4 E4 E3"))[0]
    assert (minor['stufe'], minor['klang']) == ('III', 'iii')
    # das Wiederholungszeichen kommt aus dem Verzeichnis der Choräle: Töne 0 bis 3 werden wiederholt
    assert line_endings_of(_TWO_LINES, mediant, repeats=[[0, 3]])[0]['stelle'] == 'wiederholung'
    assert line_endings_of(_TWO_LINES, mediant, repeats=[[0, 7]])[0]['stelle'] == 'sonst'   # letzte Zeile bleibt 'letzte'
    assert line_endings_of(_TWO_LINES.replace('C:major ', ''), mediant) == []               # ohne Tonart keine Stufen
    # Bach bewegt eine Unterstimme unter der Fermate weiter: Es zählt der Klang, mit dem die Zeile endet
    suspended = _two_lines("B4^ G4 D4 G3").replace("B4^ G4 D4 G3 ; _ _ _ _ ; _ _ _ _ ;",
                                                   "B4^ A4 D4 G3 ; _ _ _ _ ; _ G4 _ _ ;")
    moved = analyze(_TWO_LINES, suspended)
    assert moved.endings[0]['klang'] == 'V' and moved.counts['fermatenschlag'] == {'anders': 1, 'gleich': 1}
    # Zählungen und Kennzahlen
    a = analyze(_TWO_LINES, mediant)
    assert a.counts['zeilenschluss_major'] == {'III': 1, 'I': 1} and a.counts['mehrfach_III_major'] == {'nein': 1}
    assert a.counts['fermatenschlag'] == {'gleich': 2}
    h = headline(a)
    assert h['zeile_III_dur'] == 50.0 and h['mehrfach_III_dur'] == 0.0
    assert h['zeile_III_moll'] != h['zeile_III_moll'], "kein Moll-Choral: kein Wert"
    twice = headline(analyze(_TWO_LINES.replace("C5^ _ _ _", "B4^ _ _ _"),
                             _two_lines("B4^ G#4 E4 E3", "B4^ G#4 E4 E3")))
    assert twice['zeile_III_dur'] == 100.0 and twice['mehrfach_III_dur'] == 100.0
    # Kontrollgröße: eine von zwei Zeilen endet wie bei Bach; Mollterz statt Durterz ist ein anderer Klang
    reference = analyze(_TWO_LINES, bach)
    counts = agreement([a], reference)
    assert (counts['zeilen'], counts['n_zeilen']) == (1, 2)
    assert agreement([analyze(_TWO_LINES, bach)], reference)['zeilen'] == 2
    result = evaluate([{'src': _TWO_LINES, 'bach': bach, 'outs': [mediant, bach]}])
    assert result['kontrolle']['zeilenschluss'] == 75.0
    assert result['modell']['zeile_III_dur'] == 25.0 and result['bach']['zeile_III_dur'] == 0.0
    assert result['abstand']['zeilenschluss_major'] == 0.25
    assert result['abstand']['zeilenschluss_minor'] != result['abstand']['zeilenschluss_minor']
    # eine Zeile ohne Terzklang am Ende ist kein Treffer und verschiebt die folgenden Zeilen nicht
    unclear = analyze(_TWO_LINES, _two_lines("B4^ C4 F3 G2"))
    assert unclear.endings[0]['klang'] is None and unclear.endings[0]['stufe'] == 'x'
    assert agreement([unclear], reference)['zeilen'] == 1


def test_likeness_phrygian_close():
    """Der Schluss eines phrygischen Chorals: in Grundstellung auf dem
    Grundton des Tokens, und erreicht auf einem der Wege, die Bach nimmt (aus
    der i., ii. oder II. Stufe der Lesart)."""
    from bach_likeness import analyze, headline
    src = "4/4 E:phrygian A4 _ _ _ B4 _ _ _ C5 _ _ _ E4^ _ _ _"      # gelesen in a-Moll; die Melodie endet auf dessen Quinte
    opening = ("A4 E4 C4 A2", "B4 E4 G#3 E3")
    formula = analyze(src, _quarters(*opening, "C5 E4 A3 A2", "E4^ B3 G#3 E3"))        # i – V
    other_way = analyze(src, _quarters(*opening, "C5 E4 G3 C3", "E4^ B3 G#3 E3"))      # III – V
    mediant = analyze(src, _quarters(*opening, "C5 E4 A3 A2", "E4^ C4 G3 C3"))         # schließt auf C-Dur
    inverted = analyze(src, _quarters(*opening, "C5 E4 A3 A2", "E4^ B3 E3 G#2"))       # E-Dur als Sextakkord
    assert formula.counts['schluss_phrygisch'] == {'formel': 1}
    assert other_way.counts['schluss_phrygisch'] == {'grundton': 1}
    assert mediant.counts['schluss_phrygisch'] == {'anders': 1} == inverted.counts['schluss_phrygisch']
    assert formula.counts['schluss_moll_quinte'] == {'V': 1} and mediant.counts['schluss_moll_quinte'] == {'III': 1}
    assert formula.counts['zeilenschluss_phrygian'] == {'V': 1} and not formula.counts['zeilenschluss_minor']
    total = formula.merge(other_way).merge(mediant).merge(inverted)
    h = headline(total)
    assert h['schluss_phrygisch'] == 50.0 and h['schluss_phrygisch_formel'] == 25.0 and h['schluss_quinte_V'] == 75.0
    # ein Moll-Choral, dessen Melodie auf der Quinte endet, zählt bei der Quinte mit, aber nicht als phrygisch
    plain = analyze(src.replace('E:phrygian', 'A:minor'), _quarters(*opening, "C5 E4 A3 A2", "E4^ C4 A3 A2"))
    assert plain.counts['schluss_moll_quinte'] == {'I': 1} and not plain.counts['schluss_phrygisch']


def test_likeness_opening():
    """Der Choralanfang im Maßstab: Bewegung der Unterstimmen auf der zweiten
    Achtel der Schläge, getrennt nach erster Zeile und Rest, der Bass in den
    ersten zwei Schlägen und Bass-Ketten in der ersten Zeile."""
    from bach_likeness import analyze, chain_lengths, headline
    src = ("4/4 C:major C5 _ _ _ D5 _ _ _ E5 _ _ _ D5 _ _ _ | E5 _ _ _ D5^ _ _ _ "
           "C5 _ _ _ D5 _ _ _ | D5 _ _ _ C5^ _ _ _")                 # erste Zeile sechs Schläge, zweite vier
    chords = ["C5 G4 E4 C3", "D5 G4 D4 B2", "E5 G4 E4 C3", "D5 G4 D4 B2", "|", "E5 G4 E4 C3", "D5^ G4 D4 G2",
              "C5 G4 E4 C3", "D5 A4 F4 D3", "|", "D5 G4 D4 G2", "C5^ G4 E4 C3"]

    def setting(bass_eighths=(), alto_eighths=()):
        """Viertelsatz; auf den genannten Schlägen (ab 0) setzt der Bass bzw. der Alt zur zweiten Achtel neu ein."""
        out, beat = [], 0
        for chord in chords:
            if chord == '|':
                out.append('|')
                continue
            second = f"_ {'A4' if beat in alto_eighths else '_'} _ {'E3' if beat in bass_eighths else '_'}"
            out.append(f"{chord} ; _ _ _ _ ; {second} ; _ _ _ _ ;")
            beat += 1
        return ' '.join(out)

    still = headline(analyze(src, setting()))
    assert still['achtel_zeile1'] == 0.0 and still['achtel_rest'] == 0.0 and still['bass_anfang'] == 0.0
    assert still['basskette_zeile1'] == 0.0 and still['basskette_zeile1_saetze'] == 0.0
    start = headline(analyze(src, setting(bass_eighths=(0, 1))))
    assert start['bass_anfang'] == 100.0 and abs(start['achtel_zeile1'] - 100 / 3) < 1e-9
    assert start['basskette_zeile1'] == 0.0, "zwei Schläge in Folge sind noch keine Kette"
    late = headline(analyze(src, setting(bass_eighths=(2,), alto_eighths=(7,))))
    assert late['bass_anfang'] == 0.0 and abs(late['achtel_zeile1'] - 100 / 6) < 1e-9 and late['achtel_rest'] == 25.0
    chain = headline(analyze(src, setting(bass_eighths=(1, 2, 3, 4))))
    assert abs(chain['basskette_zeile1'] - 100 * 4 / 6) < 1e-9 and chain['basskette_zeile1_saetze'] == 100.0
    assert chain['bass_anfang'] == 50.0
    # eine Kette, die erst in der zweiten Zeile entsteht, zählt nicht zur ersten
    assert headline(analyze(src, setting(bass_eighths=(4, 5, 6, 7, 8))))['basskette_zeile1'] == 0.0
    assert chain_lengths([True, True, False, True, False, False, True, True, True]) == [2, 1, 3]
    # ein Choral mit einer einzigen Zeile hat keine Zeilengliederung: Er zählt nur bei den ersten zwei Schlägen
    single = analyze(src.replace("D5^ _ _ _", "D5 _ _ _"), setting(bass_eighths=(0, 1, 2, 3)).replace("D5^", "D5"))
    assert single.counts['bass_anfang'] == {'einsatz': 2} and not single.counts['achtel_zeile1']
    assert not single.counts['basskette_zeile1_satz']
    # derselbe Anfang zählt getrennt nach Chorälen mit und ohne Auftakt; dieser beginnt volltaktig
    assert start['bass_anfang_volltakt'] == 100.0 and math.isnan(start['bass_anfang_auftakt'])
    assert abs(start['achtel_zeile1_volltakt'] - 100 / 3) < 1e-9 and math.isnan(start['auftakt_achtel'])


def test_metric_positions_and_beat_weight():
    """Die Stelle im Takt zählt einen Auftakt vom Taktende her, und das
    Gewicht eines Schlags folgt der Taktart."""
    from token_format import beat_weight, meter_of, metric_positions
    upbeat = "4/4 G:major D5 _ _ _ | G5 _ _ _ F#5 _ _ _ G5 _ _ _ A5 _ _ _ | B5^ _ _ _"
    positions, per_bar, pickup = metric_positions(upbeat)
    assert (per_bar, pickup) == (16, 4)
    assert positions == [12, 13, 14, 15] + list(range(16)) + [0, 1, 2, 3], "der Auftakt steht auf der Vier"
    assert analyze_source(upbeat)['measure_pos'][:4] == [0, 1, 2, 3], "das alte Raster zählt ihn wie eine Eins"
    assert metric_positions("3/4 C:major C5 _ _ _ | D5 _ _ _ _ _ _ _ E5 _ _ _") == ([8, 9, 10, 11] + list(range(12)), 12, 4)
    # volltaktig, ohne Taktstrich und ohne lesbare Taktart
    assert metric_positions("4/4 C:major C5 _ _ _ D5 _ _ _")[1:] == (16, 0)
    assert metric_positions("C:major C5 _ | D5 _")[0] == [14, 15, 0, 1]
    assert meter_of("3/2 D:dorian D4 _") == (3, 2) and meter_of("C:major C5 _") == (4, 4)
    # schwer: die Eins; in 4/4 und 6/4 auch die Taktmitte; in 3/2 jede Halbe
    assert [beat_weight(p, (4, 4)) for p in (0, 4, 8, 12)] == ['schwer', 'leicht', 'schwer', 'leicht']
    assert [beat_weight(p, (3, 4)) for p in (0, 4, 8)] == ['schwer', 'leicht', 'leicht']
    assert [beat_weight(p, (3, 2)) for p in (0, 4, 8, 12)] == ['schwer', 'leicht', 'schwer', 'leicht']
    assert [beat_weight(p, (6, 4)) for p in (0, 8, 12, 16)] == ['schwer', 'leicht', 'schwer', 'leicht']
    assert beat_weight(2, (4, 4)) is None and beat_weight(5, (3, 4)) is None


def test_likeness_by_beat_weight_and_upbeat():
    """Der Maßstab getrennt nach schweren und leichten Schlägen und, am
    Choralanfang, nach Chorälen mit und ohne Auftakt."""
    from bach_likeness import analyze, headline
    # Auftakt, dann zwei volle Takte: Schläge auf 12 | 0 4 8 12 | 0 4 8 12
    src = "4/4 C:major G4 _ _ _ | C5 _ _ _ D5 _ _ _ E5 _ _ _ D5^ _ _ _ | C5 _ _ _ D5 _ _ _ E5 _ _ _ C5^ _ _ _"

    def setting(eighth_after=(), held=()):
        """Viertelsatz. eighth_after: Schläge (ab 0), nach denen der Bass auf
        der zweiten Achtel neu einsetzt; held: Schläge, auf denen die
        Unterstimmen liegen bleiben."""
        chords = ["G4 D4 B3 G2", "|", "C5 G4 E4 C3", "D5 G4 D4 B2", "E5 G4 E4 C3", "D5^ G4 D4 G2",
                  "|", "C5 G4 E4 C3", "D5 A4 F4 D3", "E5 G4 E4 C3", "C5^ G4 E4 C3"]
        out, beat = [], 0
        for chord in chords:
            if chord == '|':
                out.append('|')
                continue
            if beat in held:
                chord = chord.split()[0] + " _ _ _"
            out.append(f"{chord} ; _ _ _ _ ; _ _ _ {'E3' if beat in eighth_after else '_'} ; _ _ _ _ ;")
            beat += 1
        return ' '.join(out)

    plain = headline(analyze(src, setting()))
    assert plain['einsatz_schwer'] == 3.0 and plain['einsatz_leicht'] == 3.0
    assert plain['achtel_nach_schwer'] == 0.0 and plain['achtel_nach_leicht'] == 0.0
    # Klangwechsel: Nur der Schlussklang (ein leichter Schlag) hat die Tonklassen des Schlags davor
    assert plain['wechsel_schwer'] == 100.0 and plain['wechsel_leicht'] == 75.0
    assert plain['dissonant_schwer'] == 0.0 and plain['dissonant_leicht'] == 0.0
    # schwer sind die Schläge 1, 3, 5, 7 (Eins und Drei beider Takte), leicht der Auftakt und 2, 4, 6, 8
    moved = analyze(src, setting(eighth_after=(1, 2), held=(8,)))
    assert moved.counts['schlaege'] == {'leicht': 5, 'schwer': 4}
    h = headline(moved)
    assert h['achtel_nach_schwer'] == 25.0 and h['achtel_nach_leicht'] == 20.0
    assert h['einsatz_schwer'] == 3.0 and h['einsatz_leicht'] == 12 / 5, "auf Schlag 8 bleiben die Unterstimmen liegen"
    # der Auftakt: Der Choral zählt bei denen mit Auftakt, und seine zweite Achtel eigens
    assert math.isnan(h['achtel_zeile1_volltakt']) and h['achtel_zeile1_auftakt'] == 40.0
    assert h['bass_anfang_auftakt'] == 50.0 and h['auftakt_achtel'] == 0.0
    assert headline(analyze(src, setting(eighth_after=(0,))))['auftakt_achtel'] == 100.0


def test_likeness_with_keys():
    """Messungen eines Modells mit geschätzter Tonart lassen sich mit den
    Tonart-Tokens einer anderen Datendatei auswerten: Die Sätze bleiben, nur
    das Token der Quelle wird ersetzt."""
    import contextlib
    import io
    import json
    import tempfile

    from bach_likeness import report, with_keys
    bach = _two_lines("B4^ G4 D4 G3")
    measured = _TWO_LINES.replace('C:major', 'G:mixolydian')
    other = "4/4 A:minor A4 _ _ _ B4 _ _ _ C5 _ _ _ A4^ _ _ _"
    other_bach = _quarters("A4 E4 C4 A2", "B4 E4 G#3 E3", "C5 E4 A3 A2", "A4^ E4 C4 A2")
    with tempfile.TemporaryDirectory() as tmp:
        data_file = os.path.join(tmp, 'gemessen')
        json.dump([[measured, bach]] * 12 + [[other, other_bach]] * 12, open(data_file, 'w'))
        chorales = [{'src': _TWO_LINES, 'bach': bach, 'outs': [bach]},
                    {'src': other, 'bach': other_bach, 'outs': [other_bach]},
                    {'src': "4/4 C:major C5 _ _ _ C5^ _ _ _", 'bach': "", 'outs': []}]
        rekeyed, changed, missing = with_keys(chorales, data_file)
        assert (changed, missing) == (1, 1)
        assert [entry['src'].split()[1] for entry in rekeyed] == ['G:mixolydian', 'A:minor', 'C:major']
        assert rekeyed[0]['outs'] == chorales[0]['outs'] and chorales[0]['src'] == _TWO_LINES, "die Eingabe bleibt"
        # report --keys: Die Zeilenschlüsse stehen dann unter dem Modus der anderen Datei
        measurement = os.path.join(tmp, 'messung.json')
        json.dump({'meta': {}, 'chorales': chorales[:2]}, open(measurement, 'w'))
        restore = _with_config(RAW_DATA_FILE=C.RAW_DATA_FILE)
        try:
            with contextlib.redirect_stdout(io.StringIO()) as printed:
                result = report([measurement], keys=data_file)
            assert C.RAW_DATA_FILE == data_file, "auch Bachs Streubereich wird aus dieser Datei gezählt"
        finally:
            restore()
        assert 'bei 1 von 2 Chorälen geändert' in printed.getvalue()
        assert result[0]['abstand']['zeilenschluss_kirchenton'] == 0.0
        assert result[0]['abstand']['zeilenschluss_major'] != result[0]['abstand']['zeilenschluss_major']


def test_likeness_ending_tables():
    """Der Befehl 'endings': Zeilenschlüsse nach Melodieton, Stelle im Choral
    und Modus, mit dem Vergleich zu Bachs Klang an derselben Zeile."""
    import contextlib
    import io
    import json
    import tempfile

    from bach_likeness import ending_tables, main
    bach = _two_lines("B4^ G4 D4 G3")
    mediant = _two_lines("B4^ G#4 E4 E3")
    unclear = _two_lines("B4^ C4 F3 G2")          # erste Zeile endet ohne Terzklang
    with tempfile.TemporaryDirectory() as tmp:
        data_file = os.path.join(tmp, 'daten')
        json.dump([[_TWO_LINES, bach]] * 12, open(data_file, 'w'))
        json.dump({'chorales': [{'riemenschneider': 7, 'bwv': '1', 'title': 'Probe', 'repeats': [[0, 3]]}],
                   'excluded': []}, open(C.chorale_index_file(data_file), 'w'))
        restore = _with_config(RAW_DATA_FILE=data_file)
        try:
            tables = ending_tables([(_TWO_LINES, [mediant, bach, unclear], bach)])
            assert tables['sopran']['major', '7'] == {'III': 1, 'V': 1, 'x': 1}
            assert tables['sopran']['major', '1'] == {'I': 3}
            assert tables['je_satz']['major'] == {1: 1, 0: 2} and tables['schluss']['major'] == {'I': 3}
            # die erste Zeile endet vor dem Wiederholungszeichen (aus dem Verzeichnis der Datendatei)
            assert tables['stelle']['major', 'wiederholung'] == {'III': 1, 'V': 1, 'x': 1}
            assert tables['wie_bach']['major', 'wiederholung'] == [1, 3]
            assert tables['wie_bach']['major', 'letzte'] == [3, 3], "eine Zeile ohne Terzklang verschiebt nichts"
            assert tables['schlag'] == {'gleich': 6} and not tables['phrygisch']
            assert not ending_tables([(_TWO_LINES, [bach], None)])['wie_bach']
            measurement = os.path.join(tmp, 'messung.json')
            json.dump({'meta': {'data_file': data_file},
                       'chorales': [{'src': _TWO_LINES, 'bach': bach, 'outs': [mediant, bach], 'riemenschneider': 7,
                                     'title': 'Probe'}]}, open(measurement, 'w'))
            with contextlib.redirect_stdout(io.StringIO()) as printed:
                main(['endings', measurement])
                main(['endings', measurement, '--chorale', 'R7'])
        finally:
            restore()
    text = printed.getvalue()
    assert 'Bach, alle 1 Choräle' in text and 'Sopran  7: n=   2  III 50 %, V 50 %' in text
    assert 'vor Wiederholung n=   2  wie Bach  50.0 %' in text
    assert 'Zeile 1: Bach V     | III 50 %, V 50 %' in text


def test_likeness_setting_seed():
    """--seed-each: Jeder Satz bekommt seinen eigenen Startwert, der nur von
    Seed, Choral und Lauf abhängt und nicht davon, was vorher erzeugt wurde."""
    from generation import setting_seed
    seeds = {setting_seed(seed, chorale, run) for seed in (0, 1) for chorale in range(1, 372) for run in range(8)}
    assert len(seeds) == 2 * 371 * 8, "kein Startwert kommt zweimal vor"
    assert all(0 <= value < 2 ** 31 for value in seeds)
    assert setting_seed(0, 367, 2) == setting_seed(0, 367, 2)
    # auch für Melodien außerhalb der Datendatei (Nummer mit Versatz, data_prep.EXTRA_INDEX)
    from data_prep import EXTRA_INDEX
    assert 0 <= setting_seed(7, EXTRA_INDEX + 371, 3) < 2 ** 31


def test_likeness_paired_difference():
    """Gepaarter Vergleich zweier Messdateien: gleiche Dateien ergeben exakt
    null, ein Unterschied in jedem Choral liegt außerhalb des Rauschens,
    verglichen wird nur auf gemeinsamen Chorälen (erkannt an Melodie und
    Bach-Satz, auch ohne Index), und ein doppelt vorhandener Choral zählt
    als einer."""
    import json
    import tempfile

    from bach_likeness import paired_difference
    src = "4/4 C:major C5 _ _ _ D5 _ _ _ E5 _ _ _ C5^ _ _ _"
    voicings = [("E4", "G3"), ("G4", "E4"), ("G4", "E3")]    # C-Dur vollständig, je anders gelegt

    def setting(k, second="D5 D4 G3 B2"):
        (a1, t1), (a2, t2) = voicings[k % 3], voicings[k // 3]
        return (f"C5 {a1} {t1} C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; {second} ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; "
                f"E5 E4 G3 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; C5^ {a2} {t2} C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;")

    good = lambda ks: [{'index': k, 'src': src, 'bach': setting(k), 'outs': [setting(k)]} for k in ks]
    # zweiter Schlag: d-Moll statt G-Dur
    bad = [{'src': src, 'bach': setting(k), 'outs': [setting(k, "D5 D4 F3 D3")]} for k in range(6)]
    with tempfile.TemporaryDirectory() as tmp:
        paths = {}
        for name, data in (('gut', {'meta': {}, 'chorales': good(range(6))}), ('schlecht', bad),
                           ('teil', {'meta': {}, 'chorales': good(range(3, 9))}),
                           ('doppelt', {'meta': {}, 'chorales': good([0, 0, 1])})):
            paths[name] = os.path.join(tmp, name + '.json')
            json.dump(data, open(paths[name], 'w'))
        same = paired_difference(paths['gut'], paths['gut'], samples=200)
        assert same['n_chorales'] == 6
        assert all(same[k]['differenz'] == same[k]['low'] == same[k]['high'] == 0.0
                   for k in ('grundton', 'tonklassen', 'bass', 'zeilen'))
        diff = paired_difference(paths['schlecht'], paths['gut'], samples=200)   # Datei ohne Index gegen Datei mit
        assert diff['n_chorales'] == 6
        assert diff['grundton']['a'] == 75.0 and diff['grundton']['b'] == 100.0
        assert diff['grundton']['differenz'] == 25.0 and diff['grundton']['low'] == 25.0   # in jedem Choral gleich
        assert diff['tonklassen']['differenz'] == 25.0 and diff['bass']['differenz'] == 25.0
        assert diff['zeilen']['a'] == diff['zeilen']['b'] == 100.0, "der Schluss der Zeile ist in beiden derselbe"
        assert paired_difference(paths['gut'], paths['teil'], samples=50)['n_chorales'] == 3
        assert paired_difference(paths['doppelt'], paths['gut'], samples=50)['n_chorales'] == 2
        # Dieselben Choräle mit anderem Tonart-Token (gemessene statt geschätzter Tonart) bleiben im Vergleich
        modal = [dict(entry, src=src.replace('C:major', 'G:mixolydian')) for entry in bad]
        paths['modal'] = os.path.join(tmp, 'modal.json')
        json.dump(modal, open(paths['modal'], 'w'))
        rekeyed = paired_difference(paths['modal'], paths['gut'], samples=200)
        assert rekeyed['n_chorales'] == 6 and rekeyed['n_familien'] == 6
        assert all(rekeyed[k] == diff[k] for k in ('grundton', 'tonklassen', 'bass', 'zeilen'))
        # Ebenso mit gehaltenem statt neu angeschlagenem Ton in Bachs Satz (so schreibt ihn die Datei mit
        # Überbindungen): Erkannt wird der Satz an seinem Klang, und gezählt wird dasselbe
        from bach_likeness import chorale_key
        held = lambda k: setting(k).replace("E5 E4 G3 C3", "E5 E4 _ C3")
        assert held(0) != setting(0) and chorale_key(src, held(0)) == chorale_key(src, setting(0))
        assert chorale_key(src, setting(0)) != chorale_key(src, setting(1))
        assert chorale_key(src, None) == chorale_key(src, '') != chorale_key(src, setting(0))
        tied = [{'src': src, 'bach': held(k), 'outs': [setting(k, "D5 D4 F3 D3")]} for k in range(6)]
        paths['gehalten'] = os.path.join(tmp, 'gehalten.json')
        json.dump(tied, open(paths['gehalten'], 'w'))
        with_ties = paired_difference(paths['gehalten'], paths['gut'], samples=200)
        assert with_ties['n_chorales'] == 6
        assert all(with_ties[k] == diff[k] for k in ('grundton', 'tonklassen', 'bass', 'zeilen'))
        # mehrere Messungen je Seite werden je Choral zusammengelegt
        pooled = paired_difference(paths['schlecht'] + ',' + paths['gut'], [paths['gut'], paths['gut']], samples=50)
        assert pooled['n_chorales'] == 6
        assert pooled['grundton']['a'] == 87.5 and pooled['grundton']['b'] == 100.0
        # Streuung zwischen den Läufen: die k-ten Fassungen aller Choräle bilden einen Lauf
        from bach_likeness import run_spread
        two_runs = [{'src': src, 'bach': setting(k), 'outs': [setting(k), setting(k, "D5 D4 F3 D3")]}
                    for k in [0, 0, 1, 2]]                                   # ein Choral steht doppelt
        paths['zwei'] = os.path.join(tmp, 'zwei.json')
        json.dump({'meta': {}, 'chorales': two_runs}, open(paths['zwei'], 'w'))
        spread = run_spread([paths['zwei']])
        # je Lauf: Grundton, Tonklassenmenge, Bass je Schlag und der Zeilenschluss auf Bachs Stufe
        assert [values for _, values in spread['laeufe']] == [(100.0, 100.0, 100.0, 100.0), (75.0, 75.0, 75.0, 100.0)]
        assert spread['mittel'] == (87.5, 87.5, 87.5, 100.0)
        assert all(abs(sd - 12.5 * 2 ** 0.5) < 1e-9 for sd in spread['sd'][:3]) and spread['sd'][3] == 0.0
        more = run_spread(paths['zwei'] + ',' + paths['gut'])                # weitere Datei: ein Lauf mehr
        assert len(more['laeufe']) == 3 and abs(more['mittel'][0] - 275 / 3) < 1e-9
        assert run_spread([paths['gut']])['sd'] is None                      # ein Lauf allein hat keine Streuung
        # report legt Messungen derselben Choräle zu einer Spalte zusammen
        import contextlib
        import io

        from bach_likeness import load_pooled, report
        both = load_pooled(paths['gut'] + ',' + paths['schlecht'])
        assert [len(entry['outs']) for entry in both['chorales']] == [2] * 6
        assert len(load_pooled(paths['gut'])['chorales'][0]['outs']) == 1
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            columns = report([paths['gut'], paths['gut'] + ',' + paths['schlecht']])
        assert [c['n_outputs'] for c in columns] == [6, 12]
        assert [c['kontrolle']['gleicher_grundton'] for c in columns] == [100.0, 87.5]
        assert 'gut (+1)' in printed.getvalue()
        try:
            load_pooled(paths['gut'] + ',' + paths['teil'])                  # andere Choräle: kein stilles Mischen
            assert False, "verschiedene Choräle dürfen nicht zusammengelegt werden"
        except ValueError:
            pass


def test_likeness_difference_over_melody_families():
    """Sätze derselben Melodie sind nicht unabhängig: paired_difference gibt
    einen zweiten Bereich an, bei dem ganze Melodiefamilien gezogen werden.
    Ist B in der einen Familie besser und in der anderen schlechter, ist
    dieser Bereich breiter als der über einzelne Choräle; ohne Familien
    (jeder Choral für sich) wird über die Choräle gezogen. chorale_families
    findet die Familien im Datensatz."""
    import json
    import tempfile

    from bach_likeness import chorale_families, paired_difference
    src = "4/4 C:major C5 _ _ _ D5 _ _ _ E5 _ _ _ C5^ _ _ _"
    voicings = [("E4", "G3"), ("G4", "E4"), ("G4", "E3")]

    def setting(k, second="D5 D4 G3 B2"):
        (a1, t1), (a2, t2) = voicings[k % 3], voicings[k // 3]
        return (f"C5 {a1} {t1} C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; {second} ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; "
                f"E5 E4 G3 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; C5^ {a2} {t2} C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;")

    def entry(k, good):   # gut: Bachs Satz; schlecht: auf dem zweiten Schlag d-Moll statt G-Dur
        return {'src': src, 'bach': setting(k), 'outs': [setting(k) if good else setting(k, "D5 D4 F3 D3")]}

    family_of = {(src, setting(k)): 'x' if k < 3 else 'y' for k in range(6)}
    with tempfile.TemporaryDirectory() as tmp:
        a, b = os.path.join(tmp, 'a.json'), os.path.join(tmp, 'b.json')
        json.dump({'meta': {}, 'chorales': [entry(k, good=k < 3) for k in range(6)]}, open(a, 'w'))
        json.dump({'meta': {}, 'chorales': [entry(k, good=k >= 3) for k in range(6)]}, open(b, 'w'))
        diff = paired_difference(a, b, samples=400, family_of=family_of)
        assert diff['n_chorales'] == 6 and diff['n_familien'] == 2
        for name in ('grundton', 'tonklassen', 'bass'):
            r = diff[name]
            assert r['differenz'] == 0.0
            # zwei Familien gezogen: beide x (-25), beide y (+25) oder je eine (0)
            assert r['low_familien'] == -25.0 and r['high_familien'] == 25.0, r
            assert -25.0 < r['low'] < 0.0 < r['high'] < 25.0, r
        alone = paired_difference(a, b, samples=400, family_of={key: key for key in family_of})
        assert alone['n_familien'] == 6
        assert -25.0 < alone['grundton']['low_familien'] < 0.0 < alone['grundton']['high_familien'] < 25.0
        # Choräle, die nicht im Datensatz stehen, bilden je eine eigene Familie
        assert paired_difference(a, b, samples=50)['n_familien'] == 6
    if not os.path.exists(C.RAW_DATA_FILE):
        print("  (Datensatz nicht vorhanden - Familien im Datensatz nicht geprüft)")
        return
    from data_prep import ORIGINAL_KEY, melody_families
    data = json.load(open(C.RAW_DATA_FILE))
    family = max(melody_families(data), key=len)
    assert len(family) >= 2
    other = next(i for i in range(len(data) // 12) if i not in family)
    keys = [tuple(data[12 * i + ORIGINAL_KEY]) for i in (family[0], family[-1], other)]
    found = chorale_families(keys + [(src, setting(0))])
    assert found[keys[0]] == found[keys[1]] != found[keys[2]]
    assert found[(src, setting(0))] not in (found[keys[0]], found[keys[2]])
    # mit dem Tonart-Token einer anderen Datendatei findet sich der Choral in derselben Familie
    source, bach = keys[0]
    other_token = ' '.join('X:major' if ':' in token else token for token in source.split())
    assert other_token != source and chorale_families([(other_token, bach)])[(other_token, bach)] == found[keys[0]]


def test_likeness_agreement_breakdown():
    """Aufschlüsselung der Grundton-Übereinstimmung: nach Abstand zur
    Fermate, Schlag im Takt, Stufe von Bachs Klang und danach, ob der
    Sopran neu einsetzt; dazu die Verwechslungen."""
    import json
    import tempfile

    from bach_likeness import agreement_breakdown, print_breakdown
    src = "4/4 C:major C5 _ _ _ D5 _ _ _ _ _ _ _ C5^ _ _ _ | E5 _ _ _"
    bach = ("C5 E4 G3 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; D5 D4 G3 B2 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; "
            "_ _ _ G2 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; C5^ E4 G3 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; "
            "| E5 G4 C4 C3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;")
    # zweiter Schlag d-Moll statt G-Dur, dritter Schlag (Sopran liegt) wie Bach G-Dur
    out = bach.replace("D5 D4 G3 B2", "D5 D4 F3 D3").replace("_ _ _ G2", "_ _ G3 G2")
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'm.json')
        json.dump({'meta': {}, 'chorales': [{'index': 0, 'src': src, 'bach': bach, 'outs': [out, bach]}]},
                  open(path, 'w'))
        result = agreement_breakdown([path])
        onsets = agreement_breakdown([path], onsets_only=True)
    # zwei Fassungen: eine mit einer Abweichung auf dem zweiten Schlag, eine identisch mit Bach
    assert result['vor_fermate'] == {3: [2, 2], 2: [1, 2], 1: [2, 2], 0: [2, 2], None: [2, 2]}
    assert result['schlag'] == {0: [4, 4], 1: [1, 2], 2: [2, 2], 3: [2, 2]}
    assert result['stufe'] == {('major', 'I'): [6, 6], ('major', 'V'): [3, 4]}
    assert result['sopran'] == {True: [7, 8], False: [2, 2]}
    assert dict(result['verwechslung']) == {('major', 'V', 'II'): 1}
    # nur Schläge mit neuem Melodieton (so zählt bach_vs_bach): der dritte Schlag fällt weg
    assert onsets['schlag'] == {0: [4, 4], 1: [1, 2], 3: [2, 2]} and onsets['sopran'] == {True: [7, 8]}
    import contextlib
    import io
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        print_breakdown(result)
    assert 'zwei Schläge davor            50.0 %' in buffer.getvalue() and 'V → II 100 %' in buffer.getvalue()


def test_likeness_bach_vs_bach_breakdown():
    """Bach gegen Bach mit derselben Aufschlüsselung wie 'where': zwei Sätze
    derselben Melodie, die an drei bekannten Schlägen auseinandergehen."""
    from bach_likeness import bach_vs_bach, print_breakdown
    melody = "C5 D5 E5 D5 | C5 D5 E5 C5^ | E5 D5 C5 D5 | E5 D5 D5 C5^".split()
    chord = {'C5': "E4 G3 C3", 'D5': "D4 G3 B2", 'E5': "G4 C4 C3"}          # I, V, I

    def setting(changes):
        src, tgt, k = ["4/4", "C:major"], [], 0
        for token in melody:
            if token == '|':
                src.append('|')
                tgt.append('|')
                continue
            src.append(token + " _ _ _")
            tgt.append(f"{token} {changes.get(k, chord[token.rstrip('^')])} ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ;")
            k += 1
        return ' '.join(src), ' '.join(tgt)

    # Zählung der Melodietöne ohne Taktstriche: Ton 5 und 6 stehen zwei und einen Schlag vor der
    # ersten Fermate, Ton 12 drei Schläge vor der zweiten; dort II statt V, VI statt I, VI statt I
    other = {5: "D4 F3 D3", 6: "C4 A3 A2", 12: "C4 A3 A2"}
    raw = [setting({})] * 12 + [setting(other)] * 12
    result = bach_vs_bach(raw)
    assert (result['paare'], result['identisch'], result['n']) == (1, 0, 16)
    assert abs(result['grundton'] - 13 / 16) < 1e-9 and abs(result['tonklassen'] - 13 / 16) < 1e-9
    where = result['wo']
    assert where['vor_fermate'] == {5: [6, 6], 4: [2, 2], 3: [1, 2], 2: [1, 2], 1: [1, 2], 0: [2, 2]}
    assert where['schlag'] == {0: [3, 4], 1: [3, 4], 2: [3, 4], 3: [4, 4]}
    assert where['stufe'] == {('major', 'I'): [7, 9], ('major', 'V'): [6, 7]}
    assert where['sopran'] == {True: [13, 16]}
    assert dict(where['verwechslung']) == {('major', 'V', 'II'): 1, ('major', 'I', 'VI'): 2}
    # beide Zeilen enden in beiden Sätzen auf der Tonika; mit a-Moll am Ende der ersten nur noch eine
    assert (result['zeilen'], result['n_zeilen']) == (1.0, 2)
    deceptive = bach_vs_bach([setting({})] * 12 + [setting({**other, 7: "E4 A3 A2"})] * 12)
    assert (deceptive['zeilen'], deceptive['n_zeilen']) == (0.5, 2)
    # fast identische Sätze (über 90 % gleiche Klänge) zählen nicht
    assert bach_vs_bach([setting({})] * 12 + [setting({5: "D4 F3 D3"})] * 12)['identisch'] == 1
    import contextlib
    import io
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        print_breakdown(where, reference="der andere Bach-Satz", degree_of="des Klangs im ersten Satz",
                        arrow="erster → zweiter Satz")
    text = buffer.getvalue()
    assert 'wie der andere Bach-Satz' in text and 'drei Schläge davor            50.0 %' in text
    assert 'Sopran' not in text and 'I → VI 67 %' in text


# ====== Datensatz aus dem Korpus (bach_chorales.py) ======

_TINY_CHORALE = ("c'4 d'4 e'2 f'4 e'8 d'8 c'2",   # Sopran
                 "g4 g4 g2~ g4 g4 e2",            # Alt: übergebunden in den zweiten Takt
                 "e4 d4 c2 r4 c4 G2",             # Tenor: Pause auf der Eins des zweiten Takts
                 "c4 B4 A2 D4 G4 C2")             # Bass


def _tiny_score(lines=_TINY_CHORALE, fermata=True):
    """Kleine vierstimmige music21-Partitur (zwei Viervierteltakte), mit
    Fermate auf dem letzten Sopranton."""
    from music21 import converter, expressions, stream
    score = stream.Score()
    for line in lines:
        score.insert(0, converter.parse(f'tinynotation: 4/4 {line}'))
    if fermata:
        score.parts[0].flatten().notes[-1].expressions.append(expressions.Fermata())
    return score


def test_dataset_encode_chorale():
    """Vom Notentext zum Raster: ein Token je Sechzehntel, Taktstrich vor der
    Eins, Fermate nur im Sopran, Pause als 'R'."""
    from bach_chorales import bar_starts, encode_chorale, voice_tokens
    voices = [list(part.flatten().notesAndRests) for part in _tiny_score().parts]
    assert voice_tokens(voices[3]) == ['C4', '_', '_', '_', 'B3', '_', '_', '_', 'A3'] + ['_'] * 7 + \
        ['D3', '_', '_', '_', 'G3', '_', '_', '_', 'C3'] + ['_'] * 7
    assert bar_starts(voices[0]) == {16}, "nur der zweite Takt, nicht der Anfang des Stücks"

    src, tgt = encode_chorale(voices, '4/4', 'C:major')
    assert src == "4/4 C:major C5 _ _ _ D5 _ _ _ E5 _ _ _ _ _ _ _ | F5 _ _ _ E5 _ D5 _ C5^ _ _ _ _ _ _ _"
    groups = target_groups(tgt)
    assert len(groups) == 32 and all(len(g) == 4 for g in groups)
    assert groups[0] == ['C5', 'G4', 'E4', 'C4']
    assert groups[22] == ['D5', '_', '_', '_'], "Achtel im Sopran, die anderen halten"
    assert groups[24] == ['C5^', 'E4', 'G3', 'C3'], "die Fermate steht nur am Sopranton"
    tokens = tgt.split()
    assert tokens.count('|') == 1 and tokens[tokens.index('|') + 1] == 'F5'
    # Eigenheit des Formats: music21 liefert die Überbindung im Alt als zwei
    # Noten, die zweite wird neu angeschlagen statt gehalten ('G4' statt '_')
    assert groups[16] == ['F5', 'G4', 'R', 'D3']


def test_dataset_ties_as_holds():
    """Mit hold_ties klingt ein übergebundener Ton der Unterstimmen weiter;
    der Sopran und ein Bogen zwischen verschiedenen Tönen bleiben Einsätze."""
    from music21 import tie

    from bach_chorales import chorale_entries, chorale_grid, voice_tokens
    voices = [list(part.flatten().notesAndRests) for part in _tiny_score().parts]
    assert voice_tokens(voices[1], hold_ties=True)[8:20] == ['G4'] + ['_'] * 11, "g2~ g4: ein Ton von drei Vierteln"
    assert voice_tokens(voices[1])[16] == 'G4', "ohne den Schalter wie bisher: neu angeschlagen"

    # derselbe Bogen im Sopran bleibt ein Einsatz (die Melodie ist die Eingabe)
    tied = _tiny_score(("c'4 d'4 e'2~ e'4 e'8 d'8 c'2",) + _TINY_CHORALE[1:])
    voices = [list(part.flatten().notesAndRests) for part in tied.parts]
    grids, bars = chorale_grid(voices, hold_ties=True)
    assert grids[0][16] == 'E5' and grids[1][16] == '_' and bars == {16}
    assert chorale_grid(voices)[0][1][16] == 'G4'

    # ein Bogen zwischen verschiedenen Tönen ist keine Überbindung, einer nach einer Pause auch nicht
    voices[3][1].tie = tie.Tie('stop')
    assert voice_tokens(voices[3], hold_ties=True)[4] == 'B3'
    voices[2][4].tie = tie.Tie('stop')
    assert voice_tokens(voices[2], hold_ties=True)[16:24] == ['R', '_', '_', '_', 'C4', '_', '_', '_']

    # alle zwölf Transpositionen: gleiche Quellen, im Satz genau dieser eine Einsatz weniger
    plain, held = chorale_entries(_tiny_score()), chorale_entries(_tiny_score(), hold_ties=True)
    assert [source for source, _ in plain] == [source for source, _ in held]
    for (_, struck), (_, kept) in zip(plain, held):
        differing = [(a, b) for a, b in zip(struck.split(), kept.split()) if a != b]
        assert len(differing) == 1 and differing[0][1] == '_'


def test_ties_data_file_only_holds_what_was_struck_again():
    """config.TIES_DATA_FILE gegen die Hauptdatei (nur wenn beide da sind):
    dieselben Quellen, derselbe Sopran; anders ist der Satz nur dort, wo eine
    Unterstimme den Ton, der gerade klingt, hält statt ihn neu anzuschlagen."""
    main, ties = _load_data_file(DATA_FILES[2]), _load_data_file(C.TIES_DATA_FILE)
    if main is None or ties is None:
        raise SkipTest("eine der beiden Datendateien fehlt")
    assert [source for source, _ in main[0]] == [source for source, _ in ties[0]], "die Quellen sind dieselben"
    held = [0, 0, 0, 0]
    for (_, struck), (_, kept) in zip(main[0][6::12], ties[0][6::12]):      # die Originaltonarten
        sounding = [None] * 4
        for a, b in zip(target_groups(struck), target_groups(kept)):
            for voice in range(4):
                if a[voice] != b[voice]:
                    assert b[voice] == '_' and a[voice] == sounding[voice], "nur ein gehaltener statt eines wiederholten Tons"
                    held[voice] += 1
                if a[voice] != '_':
                    sounding[voice] = a[voice]
    assert held == [0, 388, 234, 188], "Sopran unverändert; Alt, Tenor, Bass wie am Korpus gezählt"
    # Das Verzeichnis ist dasselbe bis auf einen Zwilling: R245 gleicht R170 nur, solange Überbindungen
    # neu angeschlagen werden (eine der beiden Ausgaben bindet einen Ton, den die andere wiederholt)
    differing = [(a['riemenschneider'], sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k)))
                 for a, b in zip(main[1]['chorales'], ties[1]['chorales']) if a != b]
    assert differing == [(245, ['same_as'])], differing


def test_dataset_rejects_what_does_not_fit():
    from music21 import converter

    from bach_chorales import encode_chorale, voice_tokens
    short = list(converter.parse('tinynotation: 4/4 c32 c32 c16 c8 c4 c2').flatten().notesAndRests)
    for call in (lambda: voice_tokens(short),
                 lambda: encode_chorale([short] * 4, '4/4', 'C:major')):
        try:
            call()
        except ValueError as error:
            assert 'Sechzehntel' in str(error)
        else:
            raise AssertionError("Zweiunddreißigstel passen nicht ins Raster")
    voices = [list(part.flatten().notesAndRests) for part in _tiny_score().parts]
    try:
        encode_chorale(voices[:3] + [voices[3][:-1]], '4/4', 'C:major')
    except ValueError as error:
        assert 'ungleich lang' in str(error)
    else:
        raise AssertionError("ungleich lange Stimmen müssen auffallen")


def test_dataset_twelve_transpositions():
    """Zwölf Einträge je Choral, die Originaltonart an Stelle 6
    (data_prep.ORIGINAL_KEY), die Tonart wandert mit."""
    from bach_chorales import chorale_entries
    from data_prep import ORIGINAL_KEY
    entries = chorale_entries(_tiny_score())
    assert len(entries) == 12
    firsts = [(src.split()[1], src.split()[2]) for src, _ in entries]
    assert firsts[ORIGINAL_KEY] == ('C:major', 'C5')
    assert firsts[0] == ('F#:major', 'F#4') and firsts[11] == ('F:major', 'F5')
    pitches = [token_to_midi(note) for _, note in firsts]
    assert [b - a for a, b in zip(pitches, pitches[1:])] == [1] * 11
    assert len({len(tgt.split()) for _, tgt in entries}) == 1
    assert all(src.split()[0] == '4/4' for src, _ in entries)


def _setting_of(chords, length=4):
    """Satz aus Klängen ('S A T B' als Notennamen), jeder length Sechzehntel lang."""
    return ' '.join(' '.join([chord + ' ;'] + ['_ _ _ _ ;'] * (length - 1)) for chord in chords)


def test_dataset_measured_key():
    """Die Tonart eines Satzes, an ihm selbst gemessen: Grundton ist der des
    Schlussklangs, den Modus entscheidet der Tonvorrat. Eine Kirchentonart
    gilt erst, wenn sie deutlich besser passt als Dur oder Moll."""
    from bach_chorales import CHURCH_MODE_MARGIN, final_chord_root, measured_key, mode_shares, sounding_chords
    c_major, g_major = "C5 G4 E4 C3", "D5 G4 B3 G2"
    a_minor, d_minor, e_major = "E5 A4 C4 A2", "D5 A4 F4 D3", "E5 G#4 B3 E3"
    assert measured_key(_setting_of([c_major, g_major, c_major])) == (0, 'major')
    assert measured_key(_setting_of([a_minor, e_major, a_minor])) == (9, 'minor'), "ohne Sexte: Moll, nicht dorisch"
    # die Töne von a-Moll, Schluss auf E-Dur: e-phrygisch; dieselbe Folge einen Ganzton höher: fis-phrygisch
    assert measured_key(_setting_of([a_minor, d_minor, "D5 A4 F4 F3", e_major])) == (4, 'phrygian')
    assert measured_key(_setting_of(["F#5 B4 D4 B2", "E5 B4 G4 E3", "F#5 A#4 C#4 F#3"])) == (6, 'phrygian')
    # die Töne von C-Dur, Schluss auf G: mixolydisch; mit fis statt f wäre es G-Dur
    assert measured_key(_setting_of([c_major, d_minor, g_major])) == (7, 'mixolydian')
    assert measured_key(_setting_of([c_major, "D5 A4 F#4 D3", g_major])) == (7, 'major')
    # d-Moll mit G-Dur als vierter Stufe (h statt b)
    home, fourth, fifth = "D5 A4 F4 D3", "D5 B4 G4 G3", "E5 A4 C#4 A2"
    assert measured_key(_setting_of([home, fourth, fifth, home])) == (2, 'dorian')
    # ein Hauch große Sexte macht Moll nicht dorisch: erst ab CHURCH_MODE_MARGIN der klingenden Dauer
    little, more = _setting_of([home] * 15 + [fourth, home]), _setting_of([home] * 15 + [fourth, fourth, home])
    shares = [mode_shares(sounding_chords(setting), 2) for setting in (little, more)]
    assert shares[0]['dorian'] - shares[0]['minor'] < CHURCH_MODE_MARGIN < shares[1]['dorian'] - shares[1]['minor']
    assert measured_key(little) == (2, 'minor') and measured_key(more) == (2, 'dorian')
    # Schlussklang: der letzte Terzklang unter dem letzten Sopranton, hier nach dem Quartvorhalt
    suspended = "C5 G4 F4 C3 ; _ _ _ _ ; _ _ E4 _ ; _ _ _ _ ;"
    assert final_chord_root(sounding_chords(suspended)) == 0
    assert final_chord_root(sounding_chords("C5 G4 F4 C3 ; _ _ _ _ ;")) is None
    assert measured_key("C5 G4 F4 C3 ; _ _ _ _ ;") is None and measured_key("C5 G4 F4 C3 ; _ _ _ _ ;", (5, 'major')) == (5, 'major')
    # eine Pause im Sopran am Ende zählt nicht als letzter Ton
    assert measured_key(_setting_of([c_major, g_major]) + " R _ _ _ ; _ _ _ _ ;") == (7, 'major')


def test_dataset_key_of_each_entry():
    """Jede der zwölf Transpositionen trägt die gemessene Tonart; mit
    measured=False die Schätzung von music21. Das Verzeichnis hält fest, wo
    die beiden sich unterscheiden."""
    from bach_chorales import _key_entries, chorale_entries, estimated_key
    from harmony import key_token
    # die Töne von a-Moll, Schluss auf E-Dur
    phrygian = _tiny_score(("e'4 e'4 d'4 d'4 e'1", "a4 a4 a4 a4 g#1", "c4 c4 f4 f4 B1", "A4 A4 D4 F4 E1"))
    entries = chorale_entries(phrygian)
    keys = [src.split()[1] for src, _ in entries]
    assert keys[6] == 'E:phrygian' and keys[0] == 'A#:phrygian' and keys[11] == 'A:phrygian'
    assert len(set(keys)) == 12
    estimate = estimated_key(phrygian)
    assert estimate[1] in ('major', 'minor')
    estimated = chorale_entries(phrygian, measured=False)
    assert estimated[6][0].split()[1] == key_token(*estimate)
    assert [(_without_key(a[0]), a[1]) for a in entries] == [(_without_key(b[0]), b[1]) for b in estimated]
    assert [src.split()[1] for src, _ in chorale_entries(_tiny_score())] == \
        [src.split()[1] for src, _ in chorale_entries(_tiny_score(), measured=False)], "C-Dur ist C-Dur"

    assert _key_entries("4/4 E:phrygian E5 _", (9, 'minor'), True) == {'key': 'E:phrygian', 'key_music21': 'A:minor'}
    assert _key_entries("4/4 C:major C5 _", (0, 'major'), True) == {'key': 'C:major'}
    assert _key_entries("4/4 E:phrygian E5 _", (9, 'minor'), False) == {}


def _named_score(parts, meter='4/4', fermata_on=None):
    """music21-Partitur aus (Stimmname, tinynotation)-Paaren. fermata_on: Nummer
    des Soprantons (ab 0, Pausen nicht mitgezählt), der eine Fermate bekommt."""
    from music21 import converter, expressions, stream
    score = stream.Score()
    for name, line in parts:
        part = converter.parse(f'tinynotation: {meter} {line}')
        part.partName = name
        score.insert(0, part)
    if fermata_on is not None:
        score.parts[0].flatten().notes[fermata_on].expressions.append(expressions.Fermata())
    return score


# Kantatensatz im Kleinen: ein Takt Vorspiel, die erste Zeile, anderthalb Takte
# Zwischenspiel, die zweite Zeile mit Auftakt auf der Vier, ein Takt Nachspiel.
# Die Geige spielt durch.
_CANTATA_CHORALE = (('Soprano Oboe 1', "r1 c'4 d'4 e'2 r1 r2 r4 f'4 e'4 d'4 c'2 r1"),
                    ('Alto', "r1 g4 g4 g2 r1 r2 r4 a4 g4 g4 e2 r1"),
                    ('Tenor Viola', "r1 e4 d4 c2 r1 r2 r4 c4 c4 B4 G2 r1"),
                    ('Bass', "r1 c4 B4 A2 r1 r2 r4 F4 G4 G4 C2 r1"),
                    ('Violin 1', "c''1 c''1 c''1 c''1 c''1 c''1"))
_CANTATA_SOURCE = ("4/4 C:major C5 _ _ _ D5 _ _ _ E5^ _ _ _ _ _ _ _ | R _ _ _ _ _ _ _ _ _ _ _ F5 _ _ _ "
                   "| E5 _ _ _ D5 _ _ _ C5^ _ _ _ _ _ _ _")


def test_dataset_snap_to_grid():
    """Verzierungen unter dem Raster entfallen, der Ton davor klingt weiter:
    Vorschlagsnoten ganz, von zwei Zweiunddreißigsteln bleibt das erste als
    Sechzehntel."""
    from music21 import converter, note

    from bach_chorales import snap_to_grid, voice_tokens
    figure = list(converter.parse("tinynotation: 4/4 c'8. d'32 e'32 f'4 g'2").flatten().notesAndRests)
    kept, dropped = snap_to_grid(figure)
    assert dropped == 1
    assert voice_tokens(kept) == ['C5', '_', '_', 'D5', 'F5', '_', '_', '_', 'G5'] + ['_'] * 7

    plain = list(converter.parse("tinynotation: 4/4 c'4 d'4 e'2").flatten().notesAndRests)
    graced = [plain[0], note.Note('B4').getGrace(), plain[1], plain[2]]
    kept, dropped = snap_to_grid(graced)
    assert dropped == 1 and voice_tokens(kept) == ['C5', '_', '_', '_', 'D5', '_', '_', '_', 'E5'] + ['_'] * 7
    untouched = list(converter.parse("tinynotation: 4/4 c'4 d'8 e'16 f'16 g'2").flatten().notesAndRests)
    assert snap_to_grid(untouched) == (untouched, 0)


def test_dataset_cut_interludes():
    """Wo keine Stimme klingt, fallen ganze Takte heraus: Der Einsatz danach
    behält seine Stelle im Takt, ein Vorspiel entfällt ganz, ein Nachspiel
    ab dem nächsten Taktanfang. Fermaten kommen nur dazu, wenn der Sopran
    keine einzige hat."""
    from bach_chorales import cut_interludes

    def grid(*runs):
        """('C5', 8), ('R', 4) -> Tokens: Einsatz und Haltezeichen."""
        return [token for onset, length in runs for token in [onset] + ['_'] * (length - 1)]

    # Takte zu 16: Vorspiel | Zeile 1 | Pause | Pause bis zur Vier, Auftakt | Zeile 2 | Nachspiel
    soprano = grid(('R', 16), ('C5', 8), ('E5', 8), ('R', 16), ('R', 12), ('F5', 4), ('E5', 8), ('C5', 8), ('R', 16))
    alto = grid(('R', 16), ('G4', 16), ('R', 16), ('R', 12), ('A4', 4), ('G4', 16), ('R', 16))
    # der Tenor setzt in Zeile 1 einen Schlag später ein: Seine Pause beginnt im Vorspiel
    tenor = grid(('R', 20), ('E4', 12), ('R', 28), ('C4', 4), ('C4', 16), ('R', 16))
    bass = grid(('R', 16), ('C3', 16), ('R', 28), ('F3', 4), ('G3', 8), ('C3', 8), ('R', 16))
    bars = {16, 32, 48, 64, 80}
    grids, new_bars, removed, added = cut_interludes([soprano, alto, tenor, bass], bars)
    assert removed == 48 and added == 2
    assert grids[0] == grid(('C5', 8), ('E5^', 8), ('R', 12), ('F5', 4), ('E5', 8), ('C5^', 8))
    assert grids[1] == grid(('G4', 16), ('R', 12), ('A4', 4), ('G4', 16))
    assert grids[2] == grid(('R', 4), ('E4', 12), ('R', 12), ('C4', 4), ('C4', 16)), \
        "die Pause des Tenors beginnt jetzt am Anfang des Stücks: ihr 'R' steht wieder da"
    assert grids[3] == grid(('C3', 16), ('R', 12), ('F3', 4), ('G3', 8), ('C3', 8))
    assert new_bars == {16, 32}, "der Auftakt bleibt auf der Vier des Takts davor"

    # mit einer Fermate im Sopran sind die Zeilenenden schon bezeichnet
    marked = ['E5^' if token == 'E5' else token for token in soprano]
    grids, _, removed, added = cut_interludes([marked, alto, tenor, bass], bars)
    assert removed == 48 and added == 0 and grids[0].count('C5^') == 0

    # eine Pause, die kürzer ist als ein Takt, bleibt; ohne Schnitt kommt alles unverändert zurück
    short = [grid(('C5', 16), ('R', 8), ('D5', 8), ('E5', 16)) for _ in range(4)]
    assert cut_interludes(short, {16, 32}) == (short, {16, 32}, 0, 0)
    # pausiert nur ein Teil der Stimmen, ist das kein Zwischenspiel
    partly = [grid(('C5', 16), ('R', 32), ('E5', 16))] * 3 + [grid(('C3', 64))]
    assert cut_interludes(partly, {16, 32, 48})[2] == 0
    # Dreiertakt: herausgenommen werden ganze Takte zu zwölf
    triple = [grid(('C5', 12), ('R', 12), ('R', 8), ('D5', 4), ('E5', 12)) for _ in range(4)]
    grids, new_bars, removed, _ = cut_interludes(triple, {12, 24, 36})
    assert removed == 12 and new_bars == {12, 24}
    assert grids[0] == grid(('C5^', 12), ('R', 8), ('D5', 4), ('E5', 12))


def test_dataset_rescue_vocal_parts():
    """Aus einem Kantatensatz bleiben die vier Singstimmen ohne die Instrumente
    und ihre Zwischenspiele; bei fünf Singstimmen nur die Melodie; ohne
    benannten Sopran nichts."""
    from bach_chorales import rescue_chorale
    source, setting, changes = rescue_chorale(_named_score(_CANTATA_CHORALE))
    assert source == _CANTATA_SOURCE
    assert changes == ['ohne die Instrumentalstimmen', 'Zwischenspiele herausgenommen (48 Sechzehntel)',
                       '2 Fermaten an den Zeilenenden ergänzt']
    groups = target_groups(setting)
    assert len(groups) == 48 and groups[0] == ['C5', 'G4', 'E4', 'C4']
    assert groups[16] == ['R', 'R', 'R', 'R'] and groups[28] == ['F5', 'A4', 'C4', 'F3']
    assert [g[0] for g in groups] == [t for t in source.split()[2:] if t != '|']
    assert setting.split().count('|') == 2

    # die Fermate des Notentexts gilt: keine wird ergänzt
    source, _, changes = rescue_chorale(_named_score(_CANTATA_CHORALE, fermata_on=2))
    assert 'C5^' not in source and 'E5^' in source and len(changes) == 2

    # transponiert: dieselben Schritte, eine Quarte höher
    up, up_setting, _ = rescue_chorale(_named_score(_CANTATA_CHORALE), interval=5)
    assert up.split()[:3] == ['4/4', 'F:major', 'F5'] and len(target_groups(up_setting)) == 48

    # die Reihenfolge der Stimmen im Notentext spielt keine Rolle
    shuffled = [_CANTATA_CHORALE[k] for k in (4, 3, 1, 0, 2)]
    assert rescue_chorale(_named_score(shuffled))[:2] == rescue_chorale(_named_score(_CANTATA_CHORALE))[:2]

    five_voices = _CANTATA_CHORALE[:1] + (('Soprano 2', _CANTATA_CHORALE[1][1]),) + _CANTATA_CHORALE[1:4]
    source, setting, changes = rescue_chorale(_named_score(five_voices))
    assert setting is None and source == _CANTATA_SOURCE
    assert changes[0] == 'nur der Sopran (der Satz hat 5 Singstimmen)'

    unnamed = _tiny_score()
    unnamed.insert(0, _tiny_score().parts[0])
    assert len(unnamed.parts) == 5 and rescue_chorale(unnamed) is None


def _measured_part(name, measures):
    """music21-Stimme aus Takten, wie der Korpus sie liefert. Je Takt (Nummer,
    [(Tonname, Viertel)], Wiederholungszeichen am Ende). Steht ein Zeichen
    mitten im Takt, teilt der Korpus den Takt in zwei mit derselben Nummer;
    der zweite Teil trägt dann, wie viel vor ihm fehlt (paddingLeft)."""
    from music21 import bar, meter, note, stream
    part = stream.Part()
    part.partName = name
    offset, filled, last_number = 0.0, 0.0, None
    for number, notes, repeat in measures:
        measure = stream.Measure(number=number)
        if offset == 0:
            measure.insert(0, meter.TimeSignature('4/4'))
        if number == last_number:
            measure.paddingLeft = filled
        position = 0.0
        for pitch, quarters in notes:
            measure.insert(position, note.Note(pitch, quarterLength=quarters))
            position += quarters
        if repeat:
            measure.rightBarline = bar.Repeat(direction='end')
        part.insert(offset, measure)
        offset, filled, last_number = offset + position, position, number
    return part


def _score_with_text():
    """Choral im Kleinen, wie der Korpus ihn schreibt: Der erste Teil wird
    wiederholt und hat zwei Textzeilen, das Zeichen steht mitten im zweiten
    Takt; danach geht der Text in der zweiten Textzeile des Korpus weiter."""
    from music21 import expressions, note, stream
    quarters = lambda names: [(name, 1.0) for name in names.split()]  # noqa: E731
    soprano = _measured_part('Soprano', [(1, quarters('C5 D5 E5 D5'), False), (2, [('C5', 2.0)], True),
                                         (2, quarters('E5 F5'), False), (3, quarters('G5 F5 E5 D5'), False),
                                         (4, [('C5', 4.0)], False)])
    notes = list(soprano.flatten().notes)
    for index in (4, 11):
        notes[index].expressions.append(expressions.Fermata())
    first = (('Lo', 'begin'), ('bet', 'end'), ('Gott', 'single'), ('den', 'single'), ('Herrn,', 'single'))
    second = (('der', 'single'), ('uns', 'single'), ('er', 'begin'), ('hal', 'middle'), ('ten', 'end'))
    after = (('1. Drum', 'single'), ('sin', 'begin'), ('get', 'end'), ('ihm', 'single'), ('ein', 'single'), None,
             ('Lied.', 'single'))
    for element, one, two in zip(notes, first, second):
        element.lyrics.append(note.Lyric(text=one[0], number=1, syllabic=one[1]))
        element.lyrics.append(note.Lyric(text=two[0], number=2, syllabic=two[1]))
    for element, syllable in zip(notes[5:], after):
        if syllable:
            element.lyrics.append(note.Lyric(text=syllable[0], number=2, syllabic=syllable[1]))
    score = stream.Score()
    score.insert(0, soprano)
    for name, pitch in (('Alto', 'G4'), ('Tenor', 'E4'), ('Bass', 'C3')):
        score.insert(0, _measured_part(name, [(1, [(pitch, 4.0)], False), (2, [(pitch, 2.0)], True),
                                              (2, [(pitch, 2.0)], False), (3, [(pitch, 4.0)], False),
                                              (4, [(pitch, 4.0)], False)]))
    return score


def test_dataset_text_and_repeats():
    """Liedtext und Wiederholungen kommen aus dem Korpus ins Verzeichnis: je
    Einsatz des Soprans eine Silbe, die Textzeilen in jeder Zeile des Chorals
    von oben gefüllt, die Wiederholung als erster und letzter Ton."""
    import json
    import types

    import bach_chorales as B
    from music21 import note, spanner
    score = _score_with_text()
    source = B.chorale_entries(score)[6][0]
    assert source.split()[2:] == ("C5 _ _ _ D5 _ _ _ E5 _ _ _ D5 _ _ _ | C5^ _ _ _ _ _ _ _ E5 _ _ _ F5 _ _ _ | "
                                  "G5 _ _ _ F5 _ _ _ E5 _ _ _ D5 _ _ _ | C5^ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _").split(), \
        "der geteilte Takt ist im Raster ein Takt"
    extras = B.text_and_repeats(score, source)
    assert extras == {'text': ['Lo- bet Gott den Herrn, 1._Drum sin- get ihm ein _ Lied.', 'der uns er- hal- ten'],
                      'repeats': [[0, 4]]}
    notes = B.grid_notes(score.parts[0])
    assert len(notes) == 12 and notes[5][0] == 6.0 and B.note_text(notes[5][1]) == {2: '1._Drum'}

    # zwei Strophen mit je zwei Durchgängen unter dem wiederholten Teil, danach
    # zwei Zeilen: Jede Strophe behält ihre eigene Zeile
    def sung(syllables):
        element = note.Note('C5')
        for number, syllable in syllables.items():
            element.lyrics.append(note.Lyric(text=syllable, number=number, syllabic='single'))
        return (0.0, element)

    stanzas = [sung({1: 'A', 2: 'B', 3: 'C', 4: 'D'}), sung({1: 'a', 2: 'b', 3: 'c', 4: 'd'}),
               sung({2: 'X', 4: 'Y'}), sung({2: 'x', 4: 'y'})]
    two_lines = "4/4 C:major C5 _ _ _ C5^ _ _ _ C5 _ _ _ C5^ _ _ _"
    assert B.chorale_text(stanzas, two_lines) == ['A a X x', 'B b', 'C c Y y', 'D d']
    assert B.chorale_text(stanzas[:3], two_lines) == [], "Töne und Einsätze passen nicht zusammen"
    assert B.chorale_text([sung({}) for _ in range(4)], two_lines) == []

    # ohne Text und ohne Zeichen stehen die Schlüssel nicht im Verzeichnis
    plain = _tiny_score()
    assert B.text_and_repeats(plain, B.chorale_entries(plain)[6][0]) == {}
    # Voltenklammern: der Datensatz enthält beide Schlüsse, also keine Wiederholung
    volta = _score_with_text()
    measures = list(volta.parts[0].getElementsByClass('Measure'))
    volta.parts[0].insert(0, spanner.RepeatBracket(measures[1], number=1))
    assert 'repeats' not in B.text_and_repeats(volta, source) and 'text' in B.text_and_repeats(volta, source)

    # build_dataset und write_index tragen beides ins Verzeichnis
    catalog = {1: {'bwv': '1.6', 'title': 'Choral mit Text'}, 2: {'bwv': '2.6', 'title': 'Choral ohne Text'}}
    fake = types.SimpleNamespace(chorales=types.SimpleNamespace(
        Iterator=lambda: iter([_score_with_text(), _tiny_score()]),
        ChoraleListRKBWV=lambda: types.SimpleNamespace(byRiemenschneider=catalog)))
    real_corpus = B.corpus
    B.corpus = fake
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            chorales, excluded = B.build_dataset()
        assert excluded == [] and chorales[0]['text'] == extras['text'] and chorales[0]['repeats'] == [[0, 4]]
        assert 'text' not in chorales[1] and 'repeats' not in chorales[1]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'daten')
            B.write_index(path, chorales, excluded)
            with open(C.chorale_index_file(path), encoding='utf-8') as f:
                index = json.load(f)
        assert index['chorales'][0] == {'riemenschneider': 1, 'bwv': '1.6', 'title': 'Choral mit Text',
                                        'key': 'C:major', **extras}
        assert index['chorales'][1] == {'riemenschneider': 2, 'bwv': '2.6', 'title': 'Choral ohne Text',
                                        'key': 'C:major'}
    finally:
        B.corpus = real_corpus


def test_dataset_build_filter_and_files():
    """Der Filter (Stimmenzahl, Raster, Länge), das Retten, die Kennzeichnung
    doppelter Choräle und die beiden Dateien, an einem Korpus aus Attrappen."""
    import json
    import types

    import bach_chorales as B
    from music21 import converter, stream

    five_parts = _tiny_score()
    five_parts.insert(0, converter.parse("tinynotation: 4/4 c1 c1"))
    with_32nd = _tiny_score(("c'32 c'32 c'16 c'8 c'4 c'2", "g1", "e1", "c1"), fermata=False)
    too_long = _tiny_score(tuple(' '.join([line] * 4) for line in ("c'1", "g1", "e1", "c1")), fermata=False)
    assert isinstance(five_parts, stream.Score) and len(five_parts.parts) == 5
    five_voices = _named_score(_CANTATA_CHORALE[:1] + (('Soprano 2', _CANTATA_CHORALE[1][1]),) + _CANTATA_CHORALE[1:4])
    compound = _named_score((('Soprano', "c'4. d'4. e'4. f'4."), ('Alto', "g4. g4. g4. a4."), ('Tenor', "e4. d4. c4. c4."),
                             ('Bass', "c4. B4. A4. F4."), ('Violin', "c''1.")), meter='12/8')
    scores = [_tiny_score(), five_parts, _tiny_score(), with_32nd, too_long,
              _named_score(_CANTATA_CHORALE), _named_score(_CANTATA_CHORALE), five_voices, compound]
    catalog = {n: {'bwv': str(100 + n), 'title': f'Choral {n}'} for n in range(1, len(scores) + 1)}
    fake = types.SimpleNamespace(chorales=types.SimpleNamespace(
        Iterator=lambda: iter(scores),
        ChoraleListRKBWV=lambda: types.SimpleNamespace(byRiemenschneider=catalog)))
    real_corpus, real_limit = B.corpus, B.MAX_STEPS
    B.corpus, B.MAX_STEPS = fake, 32
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            chorales, excluded = B.build_dataset()
            plain, plain_excluded = B.build_dataset(rescued=False)
            assert len(B.build_dataset(max_chorales=1)[0]) == 1
            assert [c['riemenschneider'] for c in B.build_dataset(max_chorales=3)[0]] == [1, 3, 4]
        # erst, was ohne Eingriff passt, dann die geretteten
        assert [c['riemenschneider'] for c in chorales] == [1, 3, 4, 5, 6]
        assert 'same_as' not in chorales[0] and chorales[1]['same_as'] == 1
        assert chorales[0]['title'] == 'Choral 1' and chorales[0]['bwv'] == '101'
        assert all(c['key'] == 'C:major' and 'key_music21' not in c for c in chorales)
        assert excluded[2]['key'] == 'C:major', "ohne Satz: die Schätzung"
        assert all(len(c['entries']) == 12 for c in chorales)
        assert [(c.get('rescued_from'), c.get('changes')) for c in chorales[1:]] == [
            (None, None),
            ('Notenwert unter einem Sechzehntel',
             ['1 Ton unter dem Sechzehntelraster weggelassen (Vorschlag oder Zweiunddreißigstel)']),
            ('64 Sechzehntel lang (Grenze 32)', []),
            ('5 Stimmen', ['ohne die Instrumentalstimmen', 'Zwischenspiele herausgenommen (48 Sechzehntel)',
                           '2 Fermaten an den Zeilenenden ergänzt'])]
        assert chorales[2]['entries'][6][0] == "4/4 C:major C5 C5 C5 _ C5 _ _ _ C5 _ _ _ _ _ _ _"
        assert chorales[4]['entries'][6][0] == _CANTATA_SOURCE
        firsts = [src.split()[2] for src, _ in chorales[4]['entries']]
        assert firsts[0] == 'F#4' and firsts[11] == 'F5', "die geretteten stehen in denselben zwölf Tonarten"

        assert [(e['riemenschneider'], e['reason']) for e in excluded] == [
            (2, '5 Stimmen'),
            (7, '5 Stimmen; derselbe Satz wie R6'),
            (8, '5 Stimmen: kein vierstimmiger Satz, nur die Melodie ist brauchbar'),
            (9, '5 Stimmen; Taktart 12/8: das Raster zählt Schläge aus vier Sechzehnteln')]
        assert 'source' not in excluded[0], "ohne benannte Singstimmen ist nichts brauchbar"
        assert excluded[1]['same_as'] == 6 and excluded[1]['bach'] == chorales[4]['entries'][6][1]
        assert excluded[2]['source'] == _CANTATA_SOURCE and 'bach' not in excluded[2]
        assert excluded[3]['source'].split()[0] == '12/8' and 'bach' in excluded[3]

        # ohne die geretteten: derselbe Anfang, und was brauchbar wäre, steht im Verzeichnis
        assert [c['riemenschneider'] for c in plain] == [1, 3]
        assert B.dataset_pairs(chorales)[:24] == B.dataset_pairs(plain)
        assert [e['riemenschneider'] for e in plain_excluded] == [2, 4, 5, 6, 7, 8, 9]
        assert [e['reason'] for e in plain_excluded[1:4]] == [
            'Notenwert unter einem Sechzehntel', '64 Sechzehntel lang (Grenze 32)', '5 Stimmen']
        assert plain_excluded[3]['bach'] == chorales[4]['entries'][6][1] and plain_excluded[4]['same_as'] == 6

        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, 'neu', 'daten')
            with contextlib.redirect_stdout(io.StringIO()) as printed:
                B.main(['--out', out])
            text = printed.getvalue()
            assert '5 Choräle in 12 Transpositionen' in text and 'doppelt' in text
            assert 'Darunter 3 gerettete' in text and 'R5   Choral 5 (BWV 105)' in text and 'unverändert' in text
            assert 'Nicht aufgenommen: 4' in text and '(im Verzeichnis: Melodie)' in text
            assert 'Tonarten, am Satz gemessen: 5 major' in text and 'schätzt music21' not in text
            with open(out, encoding='utf-8') as f:
                pairs = json.load(f)
            assert len(pairs) == 60 and pairs[:12] == pairs[12:24] and len(pairs[0]) == 2
            with open(C.chorale_index_file(out), encoding='utf-8') as f:
                index = json.load(f)
            assert [c['title'] for c in index['chorales']] == [f'Choral {n}' for n in (1, 3, 4, 5, 6)]
            assert all('entries' not in c for c in index['chorales'])
            assert [e['riemenschneider'] for e in index['excluded']] == [2, 7, 8, 9]
            # eine vorhandene Datei bleibt, wie sie ist
            before = os.path.getmtime(out)
            try:
                B.main(['--out', out])
            except SystemExit as stop:
                assert 'nichts geschrieben' in str(stop)
            else:
                raise AssertionError("eine vorhandene Datendatei darf nicht überschrieben werden")
            assert os.path.getmtime(out) == before
            with contextlib.redirect_stdout(io.StringIO()):
                B.main(['--out', out, '--overwrite'])

            # --estimated-keys: die Tonarten von music21, ohne Vermerk im Verzeichnis
            guessed = os.path.join(tmp, 'geschätzt')
            with contextlib.redirect_stdout(io.StringIO()) as printed:
                B.main(['--out', guessed, '--estimated-keys'])
            assert 'am Satz gemessen' not in printed.getvalue()
            with open(guessed, encoding='utf-8') as f:
                assert json.load(f) == pairs, "bei diesen Attrappen schätzt music21 dieselben Tonarten"
            with open(C.chorale_index_file(guessed), encoding='utf-8') as f:
                assert not any('key' in c for c in json.load(f)['chorales'])

            # --without-rescued: nur, was ohne Eingriff passt
            small = os.path.join(tmp, 'alt')
            with contextlib.redirect_stdout(io.StringIO()) as printed:
                B.main(['--out', small, '--without-rescued'])
            assert 'gerettete' not in printed.getvalue() and 'Nicht aufgenommen: 7' in printed.getvalue()
            with open(small, encoding='utf-8') as f:
                assert json.load(f) == pairs[:24]
            # --index-only schreibt das Verzeichnis neu und lässt die Datendatei in Ruhe
            before = os.path.getmtime(small)
            os.remove(C.chorale_index_file(small))
            with contextlib.redirect_stdout(io.StringIO()) as printed:
                B.main(['--out', small, '--without-rescued', '--index-only'])
            assert '(unverändert)' in printed.getvalue() and os.path.getmtime(small) == before
            with open(C.chorale_index_file(small), encoding='utf-8') as f:
                assert len(json.load(f)['excluded']) == 7
            os.remove(C.chorale_index_file(small))
            for arguments, message in ((['--out', small, '--index-only'], 'passt nicht'),
                                       (['--out', os.path.join(tmp, 'fehlt'), '--index-only'], 'fehlt')):
                try:
                    with contextlib.redirect_stdout(io.StringIO()):
                        B.main(arguments)
                except SystemExit as stop:
                    assert message in str(stop), stop
                else:
                    raise AssertionError(f"{arguments} hätte abbrechen müssen")
            assert not os.path.exists(C.chorale_index_file(small)), "kein Verzeichnis zu einer Datei, die nicht passt"
    finally:
        B.corpus, B.MAX_STEPS = real_corpus, real_limit


# Die Datendateien des Projekts (config.py): die ursprüngliche mit 343 Chorälen;
# dieselbe mit den geretteten Chorälen; die Hauptdatei, in der die Tonarten am
# Satz gemessen sind
DATA_FILES = (C.LEGACY_DATA_FILE, C.ESTIMATED_KEYS_DATA_FILE, C.RAW_DATA_FILE)


def _keys_measured(path):
    """Stehen in dieser Datendatei gemessene Tonarten (sonst: die Schätzung
    von music21)? Verglichen wird mit dem Namen beim Laden der Tests: Einige
    Tests stellen config.RAW_DATA_FILE vorübergehend um."""
    return path == DATA_FILES[2]


def _without_key(source):
    """Quelle ohne ihr Tonart-Token."""
    return ' '.join(token for token in source.split() if ':' not in token)


def _load_data_file(path):
    """(Paare, Verzeichnis) einer Datendatei; None, wenn sie oder ihr Verzeichnis fehlt."""
    import json
    if not (os.path.exists(path) and os.path.exists(C.chorale_index_file(path))):
        return None
    with open(path, encoding='utf-8') as f:
        data = json.load(f)
    with open(C.chorale_index_file(path), encoding='utf-8') as f:
        return data, json.load(f)


def test_dataset_file_matches_corpus():
    """Die gespeicherten Datensätze lassen sich aus dem Korpus wieder erzeugen:
    der erste Choral und zwei gerettete, Zeichen für Zeichen. Schlägt das
    fehl, liefert die installierte music21-Version andere Noten als die, mit
    der die Dateien entstanden, und die Modelle passen nicht mehr zu einem
    Neubau."""
    from bach_chorales import chorale_entries, estimated_key, rescue_chorale
    from music21 import corpus
    for path in DATA_FILES:
        loaded = _load_data_file(path)
        if loaded is None:
            print(f"  (übersprungen: {path} fehlt)")
            continue
        data, index = loaded
        measured = _keys_measured(path)
        first = chorale_entries(next(iter(corpus.chorales.Iterator(1, 1))), measured)
        assert [list(pair) for pair in first] == data[:12], path
        block = {c['riemenschneider']: i for i, c in enumerate(index['chorales'])}
        # R46: Instrumente und Zwischenspiele herausgenommen; R86: ein Zweiunddreißigstel weggelassen
        for number in (46, 86):
            chorale = next(iter(corpus.chorales.Iterator(number, number)))
            key = estimated_key(chorale)
            original, lowest = rescue_chorale(chorale, 0, key, measured), rescue_chorale(chorale, -6, key, measured)
            if number in block:
                assert data[12 * block[number] + 6] == list(original[:2]), (path, number)
                assert data[12 * block[number]] == list(lowest[:2]), (path, number)
                assert index['chorales'][block[number]]['changes'] == original[2]
            else:   # nicht aufgenommen: Melodie und Satz stehen im Verzeichnis
                entry = next(e for e in index['excluded'] if e['riemenschneider'] == number)
                assert (entry['source'], entry['bach'], entry['changes']) == original, (path, number)


def test_dataset_index_matches_file():
    """Das Verzeichnis der Choräle gehört zur Datendatei: ein Eintrag je
    Zwölferblock, erst die Choräle, die ohne Eingriff passen, dann die
    geretteten; Dubletten sind wirklich zeichengleich."""
    for path in DATA_FILES:
        loaded = _load_data_file(path)
        if loaded is None:
            print(f"  (übersprungen: {path} oder ihr Verzeichnis fehlt)")
            continue
        data, index = loaded
        chorales = index['chorales']
        assert len(chorales) * 12 == len(data), path
        plain = [c['riemenschneider'] for c in chorales if 'rescued_from' not in c]
        rescued = [c['riemenschneider'] for c in chorales if 'rescued_from' in c]
        assert plain == sorted(set(plain)) and rescued == sorted(set(rescued)), "Reihenfolge der Riemenschneider-Nummern"
        assert [c['riemenschneider'] for c in chorales] == plain + rescued and not set(plain) & set(rescued)
        assert all('changes' in c for c in chorales if 'rescued_from' in c)
        excluded = {e['riemenschneider'] for e in index['excluded']}
        assert not (set(plain) | set(rescued)) & excluded
        assert sorted(set(plain) | set(rescued) | excluded) == list(range(1, 372)), "jeder Choral des Korpus kommt vor"
        assert all(c['title'] and c['bwv'] for c in chorales)
        block = {c['riemenschneider']: i for i, c in enumerate(chorales)}
        twins = [c for c in chorales if 'same_as' in c]
        for c in twins:
            a, b = block[c['same_as']], block[c['riemenschneider']]
            assert a < b and data[12 * a:12 * a + 12] == data[12 * b:12 * b + 12]
        distinct = {tuple(map(tuple, data[12 * i:12 * i + 12])) for i in range(len(chorales))}
        assert len(distinct) == len(chorales) - len(twins), "jede Dublette ist im Verzeichnis vermerkt"
        # jeder Eintrag: gleich viele Schritte in Quelle und Satz, der Sopran des Satzes ist die Quelle
        for src, tgt in data[6::12]:
            groups = target_groups(tgt)
            assert [g[0] for g in groups] == source_steps(src) and all(len(g) == 4 for g in groups)


def test_dataset_366_file_extends_legacy_file():
    """Die Datei mit 366 Chorälen ist die Datei mit 343 Chorälen mit den
    geretteten dahinter: Die Choral-Indizes der kleineren Datei gelten weiter,
    das Vokabular und die Register der Stimmen sind dieselben. Gerettet ist
    genau, was das Verzeichnis der kleineren Datei als brauchbaren
    vierstimmigen Satz führt."""
    from data_prep import build_voice_token_sets
    from music_tokenizer import MusicTokenizer
    loaded = [_load_data_file(path) for path in (C.LEGACY_DATA_FILE, C.ESTIMATED_KEYS_DATA_FILE)]
    if None in loaded:
        raise SkipTest("eine der beiden Datendateien fehlt")
    (legacy, legacy_index), (main, main_index) = loaded
    assert main[:len(legacy)] == legacy
    count = len(legacy_index['chorales'])
    assert main_index['chorales'][:count] == legacy_index['chorales']
    rescued = main_index['chorales'][count:]
    assert len(rescued) == 23 and all('rescued_from' in c for c in rescued)
    assert not any('rescued_from' in c for c in main_index['chorales'][:count])

    usable = {e['riemenschneider']: e for e in legacy_index['excluded']
              if 'bach' in e and 'same_as' not in e and e['source'].split()[0] != '12/8'}
    assert sorted(usable) == [c['riemenschneider'] for c in rescued]
    for position, chorale in enumerate(rescued, count):
        entry = usable[chorale['riemenschneider']]
        assert main[12 * position + 6] == [entry['source'], entry['bach']]
        assert chorale['changes'] == entry['changes'] and chorale['rescued_from'] == entry['reason']
    left_out = {e['riemenschneider']: e for e in main_index['excluded']}
    assert sorted(left_out) == [150, 195, 305, 344, 353]
    assert 'bach' not in left_out[150] and left_out[195]['same_as'] == left_out[305]['same_as'] == 86
    assert left_out[353]['same_as'] == 313 and left_out[344]['source'].startswith('12/8 ')

    tokenizers = []
    for data in (legacy, main):
        tokenizer = MusicTokenizer()
        tokenizer.build_vocab(data)
        tokenizers.append(tokenizer)
    assert tokenizers[0].dict == tokenizers[1].dict, "die geretteten Choräle bringen kein neues Token mit"
    assert build_voice_token_sets(legacy, tokenizers[0]) == build_voice_token_sets(main, tokenizers[1])


def test_dataset_measured_keys_file():
    """Die Hauptdatei ist die Datei mit geschätzten Tonarten, nur das
    Tonart-Token ist ein anderes: an Bachs Satz gemessen. Das Verzeichnis
    nennt die Tonart jedes Chorals und die Schätzung, wo sie abweicht; Split
    und Melodiefamilien bleiben, das Vokabular bekommt drei Marken dazu."""
    from bach_chorales import measured_key
    from data_prep import ORIGINAL_KEY, split_chorales
    from harmony import key_token, parse_key
    from music_tokenizer import MusicTokenizer
    loaded = [_load_data_file(path) for path in (C.ESTIMATED_KEYS_DATA_FILE, C.RAW_DATA_FILE)]
    if None in loaded:
        raise SkipTest("eine der beiden Datendateien fehlt")
    (estimated, estimated_index), (measured, index) = loaded
    assert len(measured) == len(estimated)
    assert all(_without_key(a[0]) == _without_key(b[0]) and a[1] == b[1] for a, b in zip(measured, estimated))
    # jeder Eintrag trägt, was an seinem eigenen Satz gemessen ist: Die Messung wandert mit der Transposition
    assert all(source.split()[1] == key_token(*measured_key(setting)) for source, setting in measured)

    chorales = index['chorales']
    for position, chorale in enumerate(chorales):
        assert measured[12 * position + ORIGINAL_KEY][0].split()[1] == chorale['key']
        assert estimated[12 * position + ORIGINAL_KEY][0].split()[1] == chorale.get('key_music21', chorale['key'])
    keys = {chorale['riemenschneider']: chorale['key'] for chorale in chorales}
    assert collections.Counter(key.split(':')[1] for key in keys.values()) == {
        'major': 184, 'minor': 142, 'phrygian': 29, 'dorian': 6, 'mixolydian': 5}
    differing = [chorale for chorale in chorales if 'key_music21' in chorale]
    tonal = [chorale for chorale in differing
             if key_token(*parse_key('4/4 ' + chorale['key'])) == chorale['key_music21']]
    assert (len(differing), len(tonal)) == (62, 35), "35 Kirchentonarten, deren tonale Lesart music21 trifft"
    # der Passionschoral: sechsmal phrygisch, zweimal in Dur gesetzt
    assert [keys[n] for n in (21, 89, 270, 286, 345, 367)] == ['E:phrygian'] * 3 + ['F#:phrygian', 'E:phrygian',
                                                                'F#:phrygian']
    assert (keys[74], keys[98]) == ('F:major', 'D:major')
    assert (keys[10], keys[127], keys[371], keys[43]) == ('E:phrygian', 'G:mixolydian', 'E:dorian', 'E:major')

    def rest(entries):
        return [{k: v for k, v in entry.items() if k not in ('key', 'key_music21', 'source')} for entry in entries]
    assert rest(chorales) == rest(estimated_index['chorales'])
    assert rest(index['excluded']) == rest(estimated_index['excluded'])

    vocabularies = []
    for data in (estimated, measured):
        tokenizer = MusicTokenizer()
        tokenizer.build_vocab(data, lookahead=0)
        vocabularies.append(set(tokenizer.dict))
    assert vocabularies[1] - vocabularies[0] == {':dorian', ':phrygian', ':mixolydian'}
    assert not vocabularies[0] - vocabularies[1]
    splits = []
    for path, data in ((C.ESTIMATED_KEYS_DATA_FILE, estimated), (C.RAW_DATA_FILE, measured)):
        restore = _with_config(RAW_DATA_FILE=path)
        try:
            splits.append([split_chorales(data, split) for split in ('tail', 'melody')])
        finally:
            restore()
    assert splits[0] == splits[1]


def test_listening_examples_stay_the_same():
    """Beispiel 1 bis 5 von chorale_harmonizer.py sind in allen Datendateien
    und bei jedem Split dieselben fünf Choräle, und auch die zehn festen
    Validierungschoräle bleiben dieselben: Sie sind über ihre
    Riemenschneider-Nummern festgelegt, nicht über ihre Stelle in der Datei.
    Nur die Tonartangabe unterscheidet sich: geschätzt oder gemessen."""
    from data_prep import chorale_infos, chorale_pairs, load_raw_dataset, split_chorales
    examples = [(366, '394', "4/4 C#5 _ B4 _ | A4 _ _ _ B4"),      # O Welt, sieh’ hier dein Leben
                (367, '271', "4/4 F#4 _ _ _ | B4 _ _ _ A4"),       # Befiehl du deine Wege
                (369, '354', "4/4 F5 _ _ _ F5 _ _ _ C5"),          # Jesu, der du meine Seele
                (370, '74.8', "4/4 A4 _ _ _ | A4 _ _ _ A4"),       # Kommt her zu mir, spricht Gottes Sohn
                (371, '278', "4/4 B4 _ _ _ | B-4 _ _ _ B4")]       # Christ lag in Todesbanden
    keys = {False: ('A:major', 'B:minor', 'B-:minor', 'A:minor', 'E:minor'),
            True: ('A:major', 'F#:phrygian', 'B-:minor', 'A:minor', 'E:dorian')}
    assert tuple(n for n, _, _ in examples) == C.TEST_RIEMENSCHNEIDER
    held_out = {}
    for path in DATA_FILES:
        if _load_data_file(path) is None:
            print(f"  (übersprungen: {path} fehlt)")
            continue
        restore = _with_config(RAW_DATA_FILE=path)
        try:
            raw = load_raw_dataset()
            for split in ('tail', 'melody'):
                parts = split_chorales(raw, split)
                infos = chorale_infos(parts['test'])
                assert [(i['riemenschneider'], i['bwv']) for i in infos] == [(n, bwv) for n, bwv, _ in examples]
                pairs = chorale_pairs(raw, parts['test'])
                for (src, _), (_, _, beginning) in zip(pairs, examples):
                    assert _without_key(src).startswith(beginning), (path, split, src[:40])
                assert tuple(src.split()[1] for src, _ in pairs) == keys[_keys_measured(path)], path
                fixed = parts['val'][:len(C.VAL_RIEMENSCHNEIDER)]
                assert tuple(i['riemenschneider'] for i in chorale_infos(fixed)) == C.VAL_RIEMENSCHNEIDER
                assert not set(parts['train']) & set(parts['val'] + parts['test'])
                assert sorted(parts['train'] + parts['val'] + parts['test']) == list(range(len(raw) // 12))
            parts = split_chorales(raw, 'tail')
            held_out[path] = [(_without_key(src), setting) for part in ('test', 'val')
                              for src, setting in chorale_pairs(raw, parts[part])]
            if not _keys_measured(path):
                held_out[path, 'keys'] = [src.split()[1] for part in ('test', 'val')
                                          for src, _ in chorale_pairs(raw, parts[part])]
        finally:
            restore()
    files = [path for path in DATA_FILES if path in held_out]
    for path in files[1:]:
        assert held_out[path] == held_out[files[0]], "dieselben Melodien und Sätze in allen Dateien"
    if (C.LEGACY_DATA_FILE, 'keys') in held_out and (C.ESTIMATED_KEYS_DATA_FILE, 'keys') in held_out:
        assert held_out[C.LEGACY_DATA_FILE, 'keys'] == held_out[C.ESTIMATED_KEYS_DATA_FILE, 'keys']


# ====== Eigene Melodien (melody_input.py, key_suggestion.py) ======

def _melody_xml(path, bars, key_object=None, meter_text='4/4', title=None, composer=None, repeat_after=None,
                others=(), edit=None):
    """Schreibt eine Melodie als MusicXML, mit kurzen Takten, wie MuseScore
    sie speichert (Auftakt, geteilter Takt). bars: je Takt eine Liste von
    (Ton oder 'R', Viertel[, Zusatz]); der Zusatz beginnt mit '^' für eine
    Fermate, danach die Silben der Textzeilen, durch '|' getrennt. others:
    weitere Stimmen als (Name, bars) darunter; edit(score) ändert die Partitur
    vor dem Schreiben."""
    from music21 import bar, expressions, key, meter, metadata, note, stream
    score = stream.Score()
    if title or composer:
        score.metadata = metadata.Metadata(title=title, composer=composer)
    full = int(meter_text.split('/')[0]) * 4 / int(meter_text.split('/')[1])
    for name, content in (('Melodie', bars),) + tuple(others):
        part = stream.Part()
        part.partName = name
        short_before = False
        for number, entries in enumerate(content):
            measure = stream.Measure(number=number)
            if number == 0:
                measure.insert(0, key_object if key_object is not None else key.KeySignature(0))
                measure.insert(0, meter.TimeSignature(meter_text))
            for entry in entries:
                pitch, length, extra = (tuple(entry) + ('',))[:3]
                element = note.Rest(quarterLength=length) if pitch == 'R' else note.Note(pitch, quarterLength=length)
                if extra.startswith('^'):
                    sign = expressions.Fermata()
                    sign.type = 'upright'
                    element.expressions.append(sign)
                for line, syllable in enumerate(extra.lstrip('^').split('|'), 1):
                    if syllable:
                        element.addLyric(syllable, lyricNumber=line)
                measure.append(element)
            length = sum(entry[1] for entry in entries)
            if length < full:
                if number == 0 or short_before:
                    measure.paddingLeft = full - length
                else:
                    measure.paddingRight = full - length
            short_before = length < full and not short_before
            if repeat_after == number:
                measure.rightBarline = bar.Repeat(direction='end')
            part.append(measure)
        score.insert(0, part)
    if edit is not None:
        edit(score)
    score.write('mxl' if str(path).endswith('.mxl') else 'musicxml', fp=str(path))
    return str(path)


# Kleine Melodie für die Tests: Auftakt, zwei Zeilen, die erste wiederholt, Pause nach der ersten Fermate,
# ein Melisma, Text mit zweitem Durchgang; in der Datei als g-dorisch bezeichnet.
_OWN_BARS = [
    [('G4', 1, 'Der|Und')],
    [('G4', 1, 'Tag|wie-'), ('A4', 1, 'be-|der'), ('B-4', 1, 'ginnt|kommt'), ('C5', 1, 'mit|ein')],
    [('D5', 2, '^Licht,|Tag,'), ('R', 1)],
    [('D5', 1, 'die')],
    [('C5', 1, 'Nacht'), ('B-4', 1, 'ver-'), ('A4', 0.5, 'geht'), ('G4', 0.5), ('A4', 1, 'im')],
    [('G4', 3, '^Schein.')],
]
_OWN_SOURCE = ("4/4 G:dorian G4 _ _ _ | G4 _ _ _ A4 _ _ _ B-4 _ _ _ C5 _ _ _ | D5^ _ _ _ _ _ _ _ R _ _ _ D5 _ _ _ "
               "| C5 _ _ _ B-4 _ _ _ A4 _ G4 _ A4 _ _ _ | G4^ _ _ _ _ _ _ _ _ _ _ _")
_OWN_TEXT = ['Der Tag be- ginnt mit Licht, die Nacht ver- geht _ im Schein.', 'Und wie- der kommt ein Tag,']


def _melody_error(function, *args, **kwargs):
    """Die Meldung, mit der das Einlesen abbricht."""
    from melody_input import MelodyError
    try:
        function(*args, **kwargs)
    except MelodyError as error:
        return str(error)
    raise AssertionError("erwartet war ein MelodyError")


def test_melody_from_musicxml():
    """MusicXML -> Melodie: Auftakt, geteilter Takt vor dem
    Wiederholungszeichen, Fermaten, Pause, Text mit zweitem Durchgang, Titel
    und Verfasser, die Tonart mit Modus aus der Datei."""
    from music21 import key

    from melody_input import melody_entry, melody_source, read_melody
    with tempfile.TemporaryDirectory() as tmp:
        path = _melody_xml(os.path.join(tmp, 'lied.musicxml'), _OWN_BARS, key.Key('G', 'dorian'), title='Probelied',
                           composer='N. N.', repeat_after=2)
        melody = read_melody(path)
        assert melody_source(melody) == _OWN_SOURCE
        assert melody.meter == '4/4' and melody.key == (7, 'dorian') and melody.key_origin == 'Datei'
        assert melody.bars == {4, 20, 36, 52}             # der geteilte Takt 3 ist ein Takt geblieben
        assert melody.text == _OWN_TEXT and melody.repeats == [[0, 5]]
        assert (melody.title, melody.author) == ('Probelied', 'N. N.') and melody.notes == []
        entry = melody_entry(melody, 'lied')
        assert entry['source'] == _OWN_SOURCE and entry['subtitle'] == 'Melodie: N. N.'
        assert entry['text'] == _OWN_TEXT and entry['repeats'] == [[0, 5]] and entry['name'] == 'lied'
        assert entry['seed_id'] == melody_entry(read_melody(path), 'anders')['seed_id']   # hängt nur an der Melodie

        # komprimiert, ohne Kopffelder und ohne Modus: der Dateiname als Titel, keine Tonart
        plain = read_melody(_melody_xml(os.path.join(tmp, 'ohne.mxl'), _OWN_BARS, key.KeySignature(-1)))
        assert plain.steps == melody.steps and plain.bars == melody.bars
        assert plain.key is None and plain.title == 'ohne' and plain.author is None and plain.repeats == []

        # Auftakt als voller Takt mit Pausen davor, Pausen nach dem Schluss: Beides fällt weg
        padded = [[('R', 3), ('G4', 1)]] + _OWN_BARS[1:-1] + [[('G4', 3, '^'), ('R', 1)], [('R', 4)]]
        assert read_melody(_melody_xml(os.path.join(tmp, 'pausen.musicxml'), padded)).steps == melody.steps
        assert read_melody(os.path.join(tmp, 'pausen.musicxml')).bars == melody.bars

        # jeder Ton heißt mit einem der zwölf Namen des Datensatzes
        spelled = [[('A#4', 1), ('D-5', 1), ('E#4', 1), ('C-5', 1, '^')]]
        assert read_melody(_melody_xml(os.path.join(tmp, 'namen.musicxml'), spelled)).steps[::4] == \
            ['B-4', 'C#5', 'F4', 'B4^']


def test_melody_from_token_text():
    """Token-Text -> Melodie: Kopfzeilen, Wiederholungszeichen, Taktstriche;
    dieselbe Melodie wie aus MusicXML."""
    from melody_input import melody_source, read_melody
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'lied.txt')
        with open(path, 'w', encoding='utf-8') as f:
            f.write("# ein Kommentar\nTitel: Probelied\nVerfasser: N. N.\n"
                    f"Text: {_OWN_TEXT[0]}\nText: {_OWN_TEXT[1]}\n\n"
                    "4/4 G:dorian\n[: G4 _ _ _ | G4 _ _ _ A#4 _ _ _ B-4 _ _ _ C5 _ _ _\n"
                    " | D5^ _ _ _ _ _ _ _ R _ _ _ :] D5 _ _ _ | C5 _ _ _ B-4 _ _ _ A4 _ G4 _ A4 _ _ _ |\n"
                    "G4^ _ _ _ _ _ _ _ _ _ _ _ |\n".replace('A#4', 'A4'))
        melody = read_melody(path)
        assert melody_source(melody) == _OWN_SOURCE and melody.bars == {4, 20, 36, 52}
        assert melody.text == _OWN_TEXT and melody.repeats == [[0, 5]]
        assert (melody.title, melody.author, melody.key, melody.key_origin) == ('Probelied', 'N. N.', (7, 'dorian'), 'Datei')
        assert melody.notes == []

        # ohne Kopf und ohne Taktstriche: Takte nach der Taktart, mit Hinweis; '[:' am Anfang darf fehlen
        with open(path, 'w', encoding='utf-8') as f:
            f.write("3/4 C4 _ _ _ D4 _ _ _ E4^ _ _ _ :] F4 _ _ _ E4 _ _ _ D4 _ _ _ C4^ _ _ _ _ _ _ _ _ _ _ _")
        melody = read_melody(path)
        assert melody.bars == {12, 24} and melody.repeats == [[0, 2]] and melody.key is None
        assert melody.title == 'lied' and melody.text == []
        assert len(melody.notes) == 1 and 'keine Taktstriche' in melody.notes[0] and '--upbeat' in melody.notes[0]


def test_melody_examples_agree():
    """Die Beispielmelodie des Repositorys, von MuseScore als MusicXML
    gespeichert und als Token-Text, ergibt beide Male dasselbe."""
    from melody_input import read_melody
    folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'examples')
    saved, text = read_melody(os.path.join(folder, 'morgenlied.musicxml')), read_melody(os.path.join(folder, 'morgenlied.txt'))
    for field in ('steps', 'bars', 'meter', 'text', 'repeats', 'title', 'author'):
        assert getattr(saved, field) == getattr(text, field), field
    assert saved.steps[:8] == ['D4', '_', '_', '_', 'G4', '_', '_', '_'] and min(saved.bars) == 4   # Auftakt
    assert saved.repeats == [[0, 15]] and len(saved.text) == 2 and 'Wäl- _ dern;' in saved.text[0]
    assert sum(token.endswith('^') for token in saved.steps) == 5
    assert saved.key is None and text.key == (7, 'major')        # MuseScore 3 speichert keinen Modus
    assert saved.notes == [] and text.notes == []


def test_example_songs_are_independent():
    """Die Lieder in examples/ lassen sich ohne Hinweis einlesen, jeder Ton hat
    seine Silbe, und keines ist mit einem Choral des Datensatzes verwandt. Die
    Oberfläche bietet alle an."""
    import gui
    from data_prep import load_raw_dataset, related_chorales
    from melody_input import melody_source, read_melody
    folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'examples')
    songs = {'der-mond-ist-aufgegangen.txt': ('4/4 F:major', 42, 6), 'alle-voegel-sind-schon-da.txt': ('4/4 D:major', 44, 6),
             'komm-lieber-mai.txt': ('3/4 F:major', 64, 4)}
    sources = {}
    for name, (head, notes, lines) in songs.items():
        melody = read_melody(os.path.join(folder, name))
        source = sources[name] = melody_source(melody)
        assert source.startswith(head + ' ') and melody.notes == [], name
        assert len(melody.onsets()) == len(melody.text[0].split()) == notes, name
        assert sum(token.endswith('^') for token in melody.steps) == lines and melody.steps[melody.onsets()[-1]].endswith('^')
        assert gui.example_file(name)['state']['title'] == melody.title == gui.example_titles()[name]
    assert set(songs) | {'morgenlied.txt'} == set(gui.example_titles())
    if not os.path.exists(C.RAW_DATA_FILE):
        raise SkipTest("Datensatz fehlt")
    raw = load_raw_dataset()
    for name, source in sources.items():
        assert related_chorales(source, raw) == [], name


def test_melody_chosen_closes():
    """Gewählte Schlussklänge: im Kopf der Datei und auf der Kommandozeile,
    transponiert mit der Melodie, im Eintrag für die Ausgabe und im
    Token-Text, den das Programm selbst schreibt."""
    from melody_input import MelodyOptions, chosen_text, melody_entry, melody_text, parse_token_text, read_closes, read_melody
    assert read_closes('4=e:moll, 2=G:major;') == [[1, 7, 'M'], [3, 4, 'm']] == read_closes('2=G:dur,4=E:minor')
    assert chosen_text([[1, 7, 'M'], [3, 4, 'm']]) == 'Zeile 2 G-Dur, Zeile 4 e-Moll'
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'lied.txt')
        with open(path, 'w', encoding='utf-8') as f:
            f.write("Schlussklänge: 1=E:minor\n4/4 C:major C4 _ _ _ D4 _ _ _ E4 _ _ _ G4^ _ _ _ | A4 _ _ _ F4 _ _ _ D4 _ _ _ "
                    "C4 _ _ _")

        def read(**options):
            return read_melody(path, MelodyOptions(**options))

        assert read().closes == [[0, 4, 'm']] and melody_entry(read(), 'lied')['closes'] == [[0, 4, 'm']]
        assert read(closes='1=C:major,2=A:minor').closes == [[0, 0, 'M'], [1, 9, 'm']]      # die letzte Zeile ohne Fermate
        assert read(closes='keine').closes == [] and 'closes' not in melody_entry(read(closes='keine'), 'lied')
        moved = read(transpose=-2)
        assert moved.closes == [[0, 2, 'm']] and moved.key == (10, 'major')
        written = parse_token_text(melody_text(moved))
        assert written.closes == moved.closes and written.steps == moved.steps

        for closes, message in (
                ('G:major', "--closes 'G:major': Erwartet wird die Nummer der Zeile und ihr Klang"),
                ('1=G:dorian', "--closes '1=G:dorian': Erwartet wird"), ('1=H:dur', "--closes '1=H:dur': Erwartet wird"),
                ('0=G:major', "--closes '0=G:major': Die Zeilen sind ab 1 gezählt."),
                ('3=G:major', "--closes nennt Zeile 3, die Melodie hat 2."),
                ('1=D:minor', "--closes: Zeile 1 endet auf G, und der Ton kommt in d-Moll nicht vor. Es passen G:major, "
                              "E-:major, C:major, G:minor, E:minor, C:minor.")):
            assert _melody_error(read_melody, path, MelodyOptions(closes=closes)).startswith(message), closes


def test_melody_options_override_the_file():
    """Die Angaben der Kommandozeile ersetzen, was die Datei sagt."""
    from melody_input import MelodyOptions, melody_source, read_key, read_melody
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'lied.txt')
        with open(path, 'w', encoding='utf-8') as f:
            f.write("Titel: Aus der Datei\nText: a b c\n4/4 C:major C4 _ _ _ | D4 _ _ _ E4 _ _ _ F4 _ _ _ G4^ _ _ _ "
                    "| A4 _ _ _ G4 _ _ _ F4 _ _ _ E4 _ _ _ :] | D4 _ _ _ C4^ _ _ _ _ _ _ _")

        def read(**options):
            return read_melody(path, MelodyOptions(**options))

        assert read().bars == {4, 20, 36} and read().repeats == [[0, 8]]
        assert read(meter='3/4').bars == {4, 16, 28, 40} and read(meter='3/4').meter == '3/4'   # der Auftakt bleibt
        assert read(upbeat=0).bars == {16, 32} and read(upbeat=0.5).bars == {2, 18, 34}
        assert read(meter='3/4', upbeat=2).bars == {8, 20, 32, 44}
        marked = read(fermatas='3,11')
        assert [token for token in marked.steps if token.endswith('^')] == ['E4^', 'C4^']
        assert read(repeats='1-5').repeats == [[0, 4]] and read(repeats='1-5,6-9').repeats == [[0, 4], [5, 8]]
        assert read(repeats='keine').repeats == []
        assert read(text=['x y']).text == ['x y'] and read().text == ['a b c']
        assert read(title='Neu', author='Ich').title == 'Neu' and read(author='Ich').author == 'Ich'
        assert read().title == 'Aus der Datei' and read().key == (0, 'major')
        assert read(key='e:phrygisch').key == (4, 'phrygian') and read(key='e:phrygisch').key_origin == 'Kommandozeile'
        assert read_key('Bb:major') == (10, 'major') and read_key('F#:Moll') == (6, 'minor')
        assert read_key('B-:dorian') == (10, 'dorian') and read_key('g:aeolian') == (7, 'minor')
        moved = read(transpose=2)
        assert melody_source(moved).startswith("4/4 D:major D4 _ _ _ | E4 _ _ _ F#4 _ _ _ G4 _ _ _ A4^ _ _ _ |")
        assert moved.notes == ["Die Melodie ist einen Ganzton höher gesetzt (--transpose +2)."]
        assert melody_source(read(transpose=-1, key='C:minor')).startswith("4/4 B:minor B3 _ _ _ | C#4")


def test_melody_with_chord_symbols():
    """Akkordsymbole über der Melodie ändern nichts am Gelesenen, auch nicht
    zwischen zwei Tönen und bei der Wahl der Stimme. Ein Mehrklang und ein
    Vorschlag daneben werden weiter gemeldet."""
    from dataclasses import asdict

    from music21 import chord, harmony, key, note, stream

    from melody_input import read_melody

    def symbols(score):
        for part in score.parts:
            bars = list(part.getElementsByClass(stream.Measure))
            bars[0].insert(0, harmony.ChordSymbol('Gm'))
            bars[1].insert(0, harmony.ChordSymbol('E-'))
            bars[1].insert(1.5, harmony.ChordSymbol('D7'))
            bars[4].insert(2, harmony.NoChord())
            bars[5].insert(0, harmony.ChordSymbol('Gm'))

    def symbols_and_chord(score):
        symbols(score)
        target = list(score.parts[0].getElementsByClass(stream.Measure))[5]
        target.remove(target.getElementsByClass(note.Note)[0])
        target.insert(0, chord.Chord(['G4', 'B-4'], quarterLength=3))

    def symbols_and_grace(score):
        symbols(score)
        list(score.parts[0].getElementsByClass(stream.Measure))[5].insert(0, note.Note('A4', quarterLength=0.25).getGrace())

    low = [[('G3', sum(entry[1] for entry in bar))] for bar in _OWN_BARS]
    with tempfile.TemporaryDirectory() as tmp:
        def written(name, edit=None, others=()):
            os.makedirs(os.path.join(tmp, name), exist_ok=True)
            return _melody_xml(os.path.join(tmp, name, 'lied.musicxml'), _OWN_BARS, key.Key('G', 'dorian'),
                               repeat_after=2, edit=edit, others=others)

        for others in ((), (('Bass', low),)):
            with_symbols = written('mit', symbols, others)
            with open(with_symbols, encoding='utf-8') as f:
                assert f.read().count('<harmony') == 5 * (1 + len(others))
            assert asdict(read_melody(with_symbols)) == asdict(read_melody(written('ohne', others=others)))
        assert "Mehrere Töne zugleich in Takt 5." in _melody_error(read_melody, written('klang', symbols_and_chord))
        assert "Vorschlagsnote in Takt 5." in _melody_error(read_melody, written('vorschlag', symbols_and_grace))


def test_melody_messages_musicxml():
    """Jede Meldung des MusicXML-Wegs: was nicht ins Raster passt, mehrere
    Stimmen, und die Hinweise, mit denen das Einlesen weitergeht."""
    from music21 import chord, key, meter, note, spanner, stream

    from melody_input import MelodyOptions, read_melody
    plain = [[('C4', 1), ('D4', 1), ('E4', 1), ('F4', 1)], [('G4', 4, '^')]]
    with tempfile.TemporaryDirectory() as tmp:
        counter = iter(range(1000))

        def written(bars=plain, **kwargs):
            return _melody_xml(os.path.join(tmp, f"m{next(counter)}.musicxml"), bars, **kwargs)

        def measure(score, number, part=0):
            return list(score.parts[part].getElementsByClass(stream.Measure))[number]

        assert _melody_error(read_melody, os.path.join(tmp, 'fehlt.musicxml')) == "Die Datei gibt es nicht."
        broken = os.path.join(tmp, 'kaputt.musicxml')
        with open(broken, 'w', encoding='utf-8') as f:
            f.write("das ist kein XML")
        assert "lässt sich nicht als MusicXML lesen" in _melody_error(read_melody, broken)

        # mehrere Stimmen
        low = [[('C3', 4)], [('G3', 4)]]
        high = [[('C5', 4)], [('G5', 4, '^')]]
        two = written(others=(('Bass', low),))
        assert read_melody(two).steps[0] == 'C4'
        assert read_melody(two).notes == ["Die Datei hat 2 Stimmen (1 Melodie, 2 Bass); als Melodie gilt die oberste. "
                                          "--part N wählt eine andere."]
        unclear = written(others=(('Oberstimme', high),))
        message = _melody_error(read_melody, unclear)
        assert "2 Stimmen (1 Melodie, 2 Oberstimme)" in message and "nicht klar, welche die Melodie ist" in message
        assert "--part N" in message
        assert read_melody(unclear, MelodyOptions(part='2')).steps[0] == 'C5'
        assert read_melody(unclear, MelodyOptions(part='oberstimme')).steps[0] == 'C5'
        assert read_melody(unclear, MelodyOptions(part='1')).notes == []
        assert _melody_error(read_melody, unclear, MelodyOptions(part='3')) == \
            "Die Stimme '3' gibt es in der Datei nicht. Vorhanden: 1 Melodie, 2 Oberstimme."

        # was nicht ins Raster passt, mit Takt und Rat
        def second_voice(score):
            target = measure(score, 0)
            voices = [stream.Voice(), stream.Voice()]
            for element in list(target.notes):
                target.remove(element)
                voices[0].append(element)
            voices[1].append(note.Note('C4', quarterLength=4))
            for voice in voices:
                target.insert(0, voice)

        def with_chord(score):
            target = measure(score, 1)
            target.remove(target.notes[0])
            target.insert(0, chord.Chord(['E4', 'G4'], quarterLength=4))

        def with_grace(score):
            measure(score, 1).insert(0, note.Note('A4', quarterLength=0.25).getGrace())

        triplet = [[('C4', 2 / 3), ('D4', 2 / 3), ('E4', 2 / 3), ('F4', 2)], [('G4', 4, '^')]]
        thirty_second = [[('C4', 0.125), ('D4', 0.125), ('E4', 0.75), ('F4', 3)], [('G4', 4, '^')]]
        for path, expected in (
                (written(edit=second_voice), "Zwei Stimmen auf einem System in Takt 0. Die Melodie muss einstimmig sein"),
                (written(edit=with_chord), "Mehrere Töne zugleich in Takt 1. Die Melodie muss einstimmig sein"),
                (written(edit=with_grace), "Vorschlagsnote in Takt 1. Das Raster kennt nur Notenwerte ab einem Sechzehntel"),
                (written(triplet), "Triole in Takt 0. Triolen passen nicht ins Sechzehntelraster"),
                (written(thirty_second), "Notenwert unter einem Sechzehntel in Takt 0."),
                (written([[('C4', 0.375), ('D4', 0.625), ('E4', 3)], [('G4', 4, '^')]]),
                 "Notenwert außerhalb des Sechzehntelrasters in Takt 0.")):
            assert expected in _melody_error(read_melody, path), expected

        # Hinweise: Das Einlesen geht weiter
        def change_meter(score):
            measure(score, 1).insert(0, meter.TimeSignature('3/4'))

        changing = read_melody(written([[('C4', 1), ('D4', 1), ('E4', 1), ('F4', 1)], [('G4', 3, '^')]], edit=change_meter))
        assert changing.meter == '4/4' and changing.notes == [
            "Die Taktart wechselt (4/4, 3/4); es gilt die erste, die Taktstriche bleiben, wo sie stehen."]

        def tie(score):
            from music21 import tie as m21tie
            measure(score, 0).notes[3].tie = m21tie.Tie('start')
            measure(score, 1).notes[0].tie = m21tie.Tie('stop')

        tied = read_melody(written([[('C4', 1), ('D4', 1), ('E4', 1), ('F4', 1)], [('F4', 2), ('G4', 2, '^')]], edit=tie))
        assert tied.steps[12:20] == ['F4', '_', '_', '_', 'F4', '_', '_', '_']
        assert tied.notes == ["1 übergebundener Ton wird neu angeschlagen (so stehen sie auch in den Daten des Modells)."]

        def voltas(score):
            part = score.parts[0]
            part.insert(0, spanner.RepeatBracket(measure(score, 1), number=1))
            part.insert(0, spanner.RepeatBracket(measure(score, 2), number=2))

        three_bars = [[('C4', 1), ('D4', 1), ('E4', 1), ('F4', 1)], [('G4', 4, '^')], [('C4', 4, '^')]]
        bracketed = read_melody(written(three_bars, repeat_after=1, edit=voltas))
        assert bracketed.repeats == [] and len(bracketed.notes) == 1 and "Voltenklammern" in bracketed.notes[0]
        assert read_melody(written(three_bars, repeat_after=1)).repeats == [[0, 4]]

        verses = [[('C4', 1, 'eins|zwei|drei'), ('D4', 1, 'a|b|c'), ('E4', 1, 'd|e|f'), ('F4', 1)], [('G4', 4, '^g|h|i')]]
        sung = read_melody(written(verses))
        assert sung.text == ['eins a d _ g']
        assert sung.notes == ["Die Datei hat 3 Textzeilen; ins Notenbild kommt die erste (die erste Strophe)."]

        lydian = read_melody(written(key_object=key.Key('F', 'lydian')))
        assert lydian.key is None and lydian.notes == ["Die Datei nennt den Modus 'lydian'; den kennt das Modell nicht."]
        assert read_melody(written(key_object=key.Key('A', 'aeolian'))).key == (9, 'minor')

        on_rest = read_melody(written([[('C4', 1), ('D4', 1), ('E4', 1), ('R', 1, '^')], [('G4', 4, '^')]]))
        assert on_rest.steps[8] == 'E4^' and on_rest.steps[12] == 'R'
        assert on_rest.notes == ["1 Fermate über einer Pause gilt für den Ton davor."]

        def hide_rest(score):
            measure(score, 0).notesAndRests[3].style.hideObjectOnPrint = True

        hidden = read_melody(written([[('C4', 1), ('D4', 1), ('E4', 1), ('R', 1)], [('G4', 4, '^')]], edit=hide_rest))
        assert hidden.steps[12] == 'R' and len(hidden.notes) == 1
        assert "1 unsichtbare Pause; sie zählt wie jede Pause" in hidden.notes[0]


def test_melody_messages_token_text():
    """Jede Meldung des Textwegs nennt das Token und sagt, was erwartet wird."""
    from melody_input import MelodyOptions, read_melody
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'lied.txt')

        def message(content, **options):
            with open(path, 'w', encoding='utf-8') as f:
                f.write(content)
            return _melody_error(read_melody, path, MelodyOptions(**options))

        assert "enthält keine Tokens" in message("# nur ein Kommentar\nTitel: Leer\n")
        assert message("4/4 C4 _ 3/4 D4^") == "Token 4 '3/4': Die Taktart steht einmal, ganz vorn."
        assert message("4/4 C:major D:minor C4^") == "Token 3 'D:minor': Die Tonart steht einmal, vor dem ersten Ton."
        assert message("4/4 C4 _ C:major D4^") == "Token 4 'C:major': Die Tonart steht einmal, vor dem ersten Ton."
        assert "'G:lydian' ist keine Tonart" in message("4/4 G:lydian C4^")
        assert message("4/4 [: :] C4^") == "Token 3 ':]': Davor steht kein Ton, der wiederholt würde."
        assert message("4/4 _ C4^") == "Die Melodie beginnt mit '_'; davor fehlt der Ton, der gehalten wird."
        for wrong in ('H4', 'c4', 'C4^^', 'C', 'X'):
            text = message(f"4/4 C4 _ {wrong} _ D4^")
            assert text.startswith(f"Token 4 '{wrong}' ist kein Ton. Töne heißen C, C#, D, E-, E, F, F#, G, G#, A, B-, B")
            assert "B das deutsche h" in text and "'^' dahinter ist eine Fermate" in text
        assert message("C4 _ _ _ D4^ _ _ _").startswith("Die Taktart fehlt. Stell sie als erstes Token in die Datei")
        assert message("4/4 C4 _ _ _ D4^", part='1') == \
            "--part gilt für MusicXML; eine Textdatei enthält nur die Melodie."
        with open(path, 'wb') as f:
            f.write(b'\xff\xfe\x00\x81')
        assert "lässt sich nicht als Text lesen" in _melody_error(read_melody, path)


def test_melody_messages_options():
    """Jede Meldung zu den Zusatzangaben; ohne Fermaten bricht das Einlesen
    ab und nennt die Töne mit ihren Nummern."""
    from melody_input import MelodyOptions, bar_steps, read_melody
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'lied.txt')

        def write(content):
            with open(path, 'w', encoding='utf-8') as f:
                f.write(content)

        def message(**options):
            return _melody_error(read_melody, path, MelodyOptions(**options))

        write("4/4 C4 _ _ _ | D4 _ _ _ E4 _ _ _ F4^ _ _ _ G4 _ _ _ | C4^ _ _ _")
        for meter in ('4/0', 'x', '7/32', '0/4'):
            assert message(meter=meter) == \
                f"'{meter}' ist keine Taktart, die ins Sechzehntelraster passt (erwartet etwa 4/4 oder 3/4)."
        assert bar_steps('4/4') == 16 and bar_steps('3/2') == 24 and bar_steps('6/8') == 12
        for upbeat in (4, -1, 0.3):
            assert message(upbeat=upbeat).startswith(f"--upbeat {upbeat:g}: Der Auftakt wird in Vierteln angegeben")
        for fermatas in ('a,b', '99', '0'):
            assert message(fermatas=fermatas).startswith(f"--fermatas '{fermatas}': erwartet werden Nummern von Tönen")
            assert "(die Melodie hat 6 Töne)" in message(fermatas=fermatas)
        assert message(repeats='5-2').startswith("--repeats '5-2': Ein wiederholter Teil reicht vom ersten bis zum letzten")
        assert message(repeats='x').startswith("--repeats 'x,x': erwartet werden Nummern")
        assert message(text=['a b c d e f g']).startswith("Der Text hat 7 Wörter, die Melodie nur 6 Töne.")
        for key in ('H:dur', 'G', 'G:lydian', ':major'):
            assert message(key=key).startswith(f"'{key}' ist keine Tonart. Erwartet wird Grundton:Modus")

        write("4/4 C4 _ _ _ | D4 _ _ _ E4 _ _ _ F4 _ _ _ G4 _ _ _ | C4 _ _ _")
        text = message()
        assert text.startswith("Die Melodie hat keine Fermaten.") and "--fermatas 7,14,21,28" in text
        assert "Palette 'Artikulationen'" in text and text.endswith("Die Töne der Melodie: 1 C4, 2 D4, 3 E4, 4 F4, 5 G4, 6 C4")
        closed = read_melody(path, MelodyOptions(fermatas='4'))
        assert [token for token in closed.steps if token.endswith('^')] == ['F4^', 'C4^']
        assert closed.notes == ["Der letzte Ton bekommt eine Fermate: Mit ihm endet die letzte Zeile (so steht es bei "
                                "365 von Bachs 366 Chorälen)."]
        write("4/4 R _ _ _ | R _ _ _")
        assert message() == "Die Melodie enthält keinen Ton."


def test_melody_checks_against_the_model():
    """Taktart und Töne, die das Modell vom Sopran nicht kennt, brechen ab
    und nennen den Ausweg; Seltenes und Randlagen werden vermerkt."""
    from melody_input import Melody, check_for_model, fitting_transposition, soprano_knowledge
    names = ('C', 'C#', 'D', 'E-', 'E', 'F', 'F#', 'G', 'G#', 'A', 'B-', 'B')
    scale = ' '.join(f"{name}4 _" for name in names) + " C5^ _"
    closes = ' '.join(f"{name}4^ _" for name in names[:-1])            # jeder Ton auch mit Fermate, nur das h nicht
    known = soprano_knowledge(["4/4 C:major " + scale] * 48 + ["4/4 C:major " + closes] * 12
                              + ["3/2 C:major C4 _ C5 _"] * 12)
    assert known['meters'] == {'4/4': 60, '3/2': 12} and known['longest'] == 26
    assert 'C5^' in known['tokens'] and 'C5' in known['tokens'] and 'B4^' not in known['tokens']

    def melody(tokens, meter='4/4'):
        return Melody(steps=tokens.split(), bars=set(), meter=meter)

    text = _melody_error(check_for_model, melody("C4 _ C5^ _", '6/8'), known)
    assert text.startswith("Die Taktart 6/8 kennt das Modell nicht (es kennt 4/4, 3/2).")
    assert "punktierten Schlägen" in text
    assert _melody_error(check_for_model, melody("C4 _ C5^ _", '2/2'), known).endswith(
        "Alla breve hat dieselben Takte wie 4/4: --meter 4/4.")
    assert "--meter 4/4 (mit --upbeat" in _melody_error(check_for_model, melody("C4 _ C5^ _", '2/4'), known)
    assert _melody_error(check_for_model, melody("C4 _ C5^ _", '6/4'), known).endswith("--meter 3/4.")
    rare = melody("C4 _ C5^ _", '3/2')
    check_for_model(rare, known)
    assert rare.notes == ["Die Taktart 3/2 kennt das Modell nur aus einem Choral; der Satz kann darunter leiden."]
    fine = melody("C4 _ E4 _ C5^ _")
    check_for_model(fine, known)
    assert fine.notes == []

    high = melody("D4 _ E4 _ D5 _ C5^ _")
    assert fitting_transposition(high.steps, known['tokens']) == -2
    assert _melody_error(check_for_model, high, known) == (
        "Die Melodie enthält Töne, die das Modell vom Sopran nicht kennt: D5. Es kennt C4 bis C5. "
        "Einen Ganzton tiefer passt die Melodie: --transpose -2.")
    low = melody("B3 _ C4 _ B4^ _")
    assert "B3, B4 mit Fermate" in _melody_error(check_for_model, low, known)
    assert _melody_error(check_for_model, low, known).endswith("Einen Halbton höher passt die Melodie: --transpose +1.")
    wide = melody("C4 _ C6^ _")
    assert fitting_transposition(wide.steps, known['tokens']) is None
    assert _melody_error(check_for_model, wide, known).endswith(
        "Auch transponiert passt sie nicht: Ihr Umfang ist zu groß.")

    outside = melody("F4 _ A4 _ C5^ _")
    check_for_model(outside, known, original_range=(60, 67))
    assert outside.notes == ["Die Melodie reicht von F4 bis C5; Bachs Soprane liegen zwischen C4 und G4. Die "
                             "Unterstimmen haben dann weniger Raum als bei ihm. Eine Quarte tiefer liegt sie darin: "
                             "--transpose -5."]
    long = melody(' '.join(['C4 _'] * 13 + ['C5^ _']))
    check_for_model(long, known)
    assert len(long.notes) == 1 and long.notes[0].startswith(
        "Die Melodie ist mit 28 Sechzehnteln länger als jeder Choral, den das Modell kennt (26).")


def _key_sources():
    """Kleine Sammlung für den Tonart-Vorschlag: Melodien in Dur, Moll und
    phrygisch auf verschiedenen Grundtönen, je mit ihrer Tonart."""
    major = (0, 2, 4, 5, 7, 9, 11)
    shapes = {'major': [0, 2, 4, 5, 4, 2, 7, 4, 2, 0], 'minor': [0, 2, 3, 5, 7, 8, 7, 3, 2, 0],
              'phrygian': [7, 5, 3, 1, 0, 3, 5, 3, 1, 0]}
    names = ('C', 'C#', 'D', 'E-', 'E', 'F', 'F#', 'G', 'G#', 'A', 'B-', 'B')
    sources = []
    for mode, shape in shapes.items():
        for final in (0, 2, 5, 7, 9):
            notes = [f"{names[(final + step) % 12]}4" for step in shape]
            notes[-1] += '^'
            from harmony import key_token
            sources.append(f"4/4 {key_token(final, mode)} " + ' '.join(f"{name} _ _ _" for name in notes))
    assert len(major) == 7
    return sources


def test_key_suggestion_counts_and_suggests():
    """Der Vorschlag zählt je Modus Schlussstufe und Tonprofil und nennt für
    eine neue Melodie die Tonart, zu der sie passt; ein Tonart-Token in der
    Quelle spielt keine Rolle."""
    from key_suggestion import count_tables, melody_profile, suggest_key
    sources = _key_sources()
    tables = count_tables(sources)
    assert tables['modes'] == {'major': 5, 'minor': 5, 'phrygian': 5}
    assert tables['ends']['major'] == {0: 5} and abs(sum(tables['tones']['minor']) - 5) < 1e-9
    durations, last = melody_profile("4/4 C:major C4 _ _ _ R _ E4 _ | G4^ _ _ _")
    assert last == 7 and durations[0] == 4 and durations[4] == 2 and durations[7] == 4 and sum(durations) == 10
    assert melody_profile("4/4 C:major R _ _ _") == (None, None)

    def suggestion(notes, key='C:major'):
        return suggest_key(f"4/4 {key} " + ' '.join(f"{name} _ _ _" for name in notes.split()), tables)

    assert suggestion("E4 F#4 G#4 A4 G#4 F#4 B4 G#4 F#4 E4^") == (4, 'major')
    assert suggestion("E4 F#4 G4 A4 B4 C5 B4 G4 F#4 E4^") == (4, 'minor')
    assert suggestion("B4 A4 G4 F4 E4 G4 A4 G4 F4 E4^") == (4, 'phrygian')
    assert suggestion("E4 F#4 G4 A4 B4 C5 B4 G4 F#4 E4^", key='A:phrygian') == (4, 'minor')
    assert suggest_key("4/4 C:major R _ _ _", tables) == (None, None)
    assert suggest_key("4/4 C:major C4^ _ _ _", count_tables([])) == (None, None)


def test_key_suggestion_hit_rate():
    """Die Trefferquote, die die Ausgabe zum Vorschlag nennt, ist die der
    Kreuzprobe an der Datendatei (nur wenn sie vorhanden ist)."""
    import json

    from key_suggestion import HIT_RATE, cross_validate, hit_rate_text, hits_by_mode
    assert hit_rate_text() == ("Ein solcher Vorschlag trifft bei 349 von Bachs 366 Chorälen die gemessene Tonart "
                               "(95 %): bei Dur und Moll fast immer, phrygisch bei 25 von 29, dorisch und mixolydisch "
                               "nur bei 2 von 11")
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'bach-chorales', 'chorales-366-modes')
    if not os.path.exists(path):
        return
    with open(path, encoding='utf-8') as f:
        raw = json.load(f)
    restore = _with_config(RAW_DATA_FILE=path, MELODY_SIMILARITY=0.5, MELODY_ALIGNMENT=0.76)
    try:
        assert hits_by_mode(cross_validate(raw)) == HIT_RATE
    finally:
        restore()


def test_melody_key_is_decided():
    """Die Tonart: die genannte, wenn der Satz darin schließen kann; sonst
    der Vorschlag aus der Melodie, mit dem Satz dazu, wie oft er trifft."""
    from key_suggestion import count_tables, hit_rate_text
    from melody_input import Melody, decide_key
    tables = count_tables(_key_sources())

    def decided(tokens, key=None, origin=None, counted=tables):
        melody = Melody(steps=tokens.split(), bars=set(), meter='4/4', key=key, key_origin=origin)
        decide_key(melody, counted)
        return melody

    minor = "E4 _ F#4 _ G4 _ A4 _ B4 _ C5 _ B4 _ G4 _ F#4 _ E4^ _"
    suggested = decided(minor)
    assert suggested.key == (4, 'minor') and suggested.key_origin == 'Vorschlag'
    assert suggested.notes == [f"Tonart: E:minor (e-Moll), aus der Melodie vorgeschlagen. {hit_rate_text()}. "
                               f"--key nennt eine andere, etwa --key E:dorian."]
    assert decided("E4 _ F#4 _ G#4 _ A4 _ G#4 _ F#4 _ B4 _ G#4 _ F#4 _ E4^ _").notes[0].endswith(
        "--key nennt eine andere, etwa --key E:mixolydian.")

    named = decided(minor, (4, 'minor'), 'Datei')
    assert named.key == (4, 'minor') and named.notes == ["Tonart: E:minor (e-Moll), laut Datei."]
    other = decided(minor, (4, 'dorian'), 'Datei')
    assert other.key == (4, 'dorian') and other.key_origin == 'Datei'
    assert other.notes == ["Tonart: E:dorian (e-dorisch), laut Datei. Aus der Melodie allein wäre der Vorschlag E:minor."]
    fifth = decided(minor, (9, 'minor'), 'Datei')          # e ist die Quinte des Schlussklangs auf a: möglich
    assert fifth.key == (9, 'minor') and "laut Datei" in fifth.notes[0]

    impossible = decided(minor, (2, 'major'), 'Datei')     # e gehört nicht zum Schlussklang auf d
    assert impossible.key == (4, 'minor') and impossible.key_origin == 'Vorschlag'
    assert impossible.notes[0] == ("Die Datei nennt D:major; darin kann der Satz nicht schließen, weil die Melodie "
                                   "auf E endet.")
    assert impossible.notes[1].startswith("Tonart: E:minor (e-Moll), aus der Melodie vorgeschlagen.")
    insisted = decided(minor, (2, 'major'), 'Kommandozeile')
    assert insisted.key == (2, 'major') and insisted.notes == [
        "Tonart: D:major (D-Dur), laut Kommandozeile. Achtung: Die Melodie endet auf E, und dieser Ton gehört nicht "
        "zum Schlussklang auf D. Aus der Melodie allein wäre der Vorschlag E:minor."]

    assert decided(minor, (4, 'minor'), 'Datei', counted=count_tables([])).notes == [
        "Tonart: E:minor (e-Moll), laut Datei."]
    assert _melody_error(decided, minor, counted=count_tables([])).startswith(
        "Die Tonart fehlt, und sie lässt sich hier nicht vorschlagen. Nenne sie mit --key")


def test_melody_knowledge_counts_training_chorales_only():
    """Was das Einlesen über Bachs Choräle weiß (bekannte Töne und Taktarten,
    die Zählung für den Tonart-Vorschlag, Bachs Sopranlage), stammt allein aus
    den Trainingschorälen: Ein zurückgehaltener Choral ändert nichts daran,
    ein Trainingschoral schon. Gerät ein zurückgehaltener Choral in die
    Zählung, bricht sie ab."""
    import data_prep
    from melody_input import model_knowledge
    restore = _with_config(SPLIT='melody', VAL_RIEMENSCHNEIDER=(3,), TEST_RIEMENSCHNEIDER=(7,),
                           VAL_CHORALES=1, TEST_CHORALES=1)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            restore_file = _with_config(RAW_DATA_FILE=_toy_fermata_file(tmp, list(range(1, 9)), _unrelated_melodies(8)))
            try:
                raw = data_prep.load_raw_dataset()
                split = data_prep.split_chorales(raw)
                held = sorted(set(split['val']) | set(split['test']))
                assert len(held) == 2 and len(split['train']) == 6
                knowledge = model_knowledge(raw)
                assert knowledge['known']['meters'] == {'4/4': 72} and knowledge['tables']['modes'] == {'major': 6}
                assert knowledge['range'][0] >= 57 and knowledge['range'][1] <= 76

                def recount(index):
                    """Zählt neu, nachdem dieser Choral im Dreihalbetakt steht, in d-Moll und mit einem hohen Ton."""
                    changed = [list(pair) for pair in raw]
                    for shift in range(12):
                        entry = changed[12 * index + shift]
                        assert entry[0].startswith('4/4 C:major ')
                        entry[0] = '3/2 D:minor C7 _ _ _ ' + entry[0][len('4/4 C:major '):]
                    return model_knowledge(changed)

                assert recount(held[0]) == knowledge and recount(held[1]) == knowledge
                changed = recount(split['train'][0])
                assert changed['known']['meters'] == {'4/4': 60, '3/2': 12} and 'C7' in changed['known']['tokens']
                assert changed['tables']['modes'] == {'major': 5, 'minor': 1} and changed['range'][1] == 96

                overlapping = data_prep.split_chorales
                data_prep.split_chorales = lambda raw_dataset, split=None: {'train': [0, 1], 'val': [1], 'test': []}
                try:
                    model_knowledge(raw)
                    raise AssertionError("zurückgehaltener Choral im Training: erwartet ValueError")
                except ValueError as error:
                    assert 'zurückgehalten' in str(error)
                finally:
                    data_prep.split_chorales = overlapping
            finally:
                restore_file()
    finally:
        restore()


def _toy_knowledge():
    """Wissen eines Attrappen-Modells: die Töne von c' bis c'' mit und ohne
    Fermate im Viervierteltakt, die Zählung aus _key_sources."""
    from key_suggestion import count_tables
    from melody_input import soprano_knowledge
    names = ('C', 'C#', 'D', 'E-', 'E', 'F', 'F#', 'G', 'G#', 'A', 'B-', 'B')
    scale = ' '.join(f"{name}4 _ {name}4^ _" for name in names) + " C5 _ C5^ _ R _"
    return {'known': soprano_knowledge(["4/4 C:major " + scale] * 60), 'tables': count_tables(_key_sources()),
            'range': (60, 72)}


def test_melodies_are_prepared_for_the_model():
    """prepare_melodies liest mehrere Dateien, prüft sie gegen das Modell und
    legt die Tonart fest; die Einträge tragen, was Suche und Notenbild
    brauchen. Eine Meldung nennt die Datei."""
    from melody_input import MelodyOptions, prepare_melodies, print_reports
    from music_tokenizer import MusicTokenizer
    knowledge = _toy_knowledge()
    with tempfile.TemporaryDirectory() as tmp:
        os.mkdir(os.path.join(tmp, 'a'))
        os.mkdir(os.path.join(tmp, 'b'))
        first, second = os.path.join(tmp, 'a', 'lied.txt'), os.path.join(tmp, 'b', 'lied.txt')
        with open(first, 'w', encoding='utf-8') as f:
            f.write("Titel: Erstes\nVerfasser: Ich\nText: a b c d\n"
                    "4/4 E4 _ _ _ | F#4 _ _ _ G4^ _ _ _ :] A4 _ _ _ B4 _ _ _ | C5 _ _ _ B4 _ _ _ G4 _ _ _ F#4 _ _ _ | E4^ _ _ _")
        with open(second, 'w', encoding='utf-8') as f:
            f.write("4/4 A:phrygian C5 _ _ _ | B-4 _ _ _ A4^ _ _ _")
        entries, reports = prepare_melodies([first, second], MelodyOptions(), knowledge)
        assert [entry['name'] for entry in entries] == ['lied', 'lied-2']          # gleiche Dateinamen: nummeriert
        assert entries[0]['source'].startswith("4/4 E:minor E4 _ _ _ | F#4") and entries[0]['title'] == 'Erstes'
        assert entries[0]['subtitle'] == 'Melodie: Ich' and entries[0]['text'] == ['a b c d']
        assert entries[0]['repeats'] == [[0, 2]]
        assert entries[1]['source'] == "4/4 A:phrygian C5 _ _ _ | B-4 _ _ _ A4^ _ _ _" and entries[1]['title'] == 'lied'
        assert 'text' not in entries[1] and 'repeats' not in entries[1] and 'subtitle' not in entries[1]
        assert entries[0]['seed_id'] != entries[1]['seed_id']
        assert [path for path, _ in reports] == [first, second]
        assert 'aus der Melodie vorgeschlagen' in reports[0][1][0] and reports[1][1] == [
            "Tonart: A:phrygian (a-phrygisch), laut Datei."]
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            print_reports(entries, reports)
        text = printed.getvalue()
        assert f"{first}: Erstes, 10 Töne in 2 Zeilen, 1 Wiederholung(en), mit Text" in text
        assert f"{second}: lied, 3 Töne in 1 Zeilen" in text and "  Tonart: A:phrygian" in text

        # eine Angabe für eine einzelne Melodie bei mehreren Dateien
        assert _melody_error(prepare_melodies, [first, second], MelodyOptions(fermatas='3'), knowledge).startswith(
            "--fermatas, --closes, --repeats, --text, --title und --part gehören zu einer einzelnen Melodie")
        assert len(prepare_melodies([first, second], MelodyOptions(transpose=-1, author='Wir'), knowledge)[0]) == 2
        # die Meldung nennt die Datei
        with open(second, 'w', encoding='utf-8') as f:
            f.write("6/8 C5 _ _ _ B-4 _ _ _ A4^ _ _ _")
        assert _melody_error(prepare_melodies, [first, second], MelodyOptions(), knowledge).startswith(
            f"{second}: Die Taktart 6/8 kennt das Modell nicht")
        # letzte Probe am Vokabular des Modells: Die Marke der Kirchentonart fehlt ihm hier
        tokenizer = MusicTokenizer()
        tokenizer.build_vocab([("4/4 E:minor D:minor E4 F#4 G4 G4^ A4 B4 C5 E4^ B-4 A4^ _ |", "R")])
        assert len(prepare_melodies([first], MelodyOptions(), knowledge, tokenizer)[0]) == 1
        with open(second, 'w', encoding='utf-8') as f:
            f.write("4/4 A:phrygian C5 _ _ _ | B-4 _ _ _ A4^ _ _ _")
        assert _melody_error(prepare_melodies, [second], MelodyOptions(), knowledge, tokenizer) == \
            f"{second}: Das Modell kennt diese Tokens nicht: :phrygian."


def test_own_melody_reaches_search_and_score():
    """Der Eintrag einer eigenen Melodie kommt bei Suche und Notenbild an:
    Wiederholungszeichen und gewählte Schlussklänge gehen in die Suche, Titel,
    Verfasser, Text und Wiederholung ins Notenbild und nach saetze.json; der
    Zufall einer Fassung hängt an der Melodie. Einen Satz von Bach gibt es
    nicht."""
    import generation
    from bach_likeness import load_result
    from generation import preset_number, setting_seed, write_test_outputs
    asked, seeds = [], []

    class Stub:
        def transform(self, source, repeats=None, closes=None):
            asked.append((source, repeats, closes))
            return _SHORT_SETTING

    entry = {'name': 'lied', 'source': _SHORT_SOURCE, 'title': 'Mein Lied', 'subtitle': 'Melodie: Ich',
             'text': ['Ei- ne Zeil'], 'repeats': [[0, 1]], 'closes': [[0, 9, 'm']], 'seed_id': 4711}
    plain = {'name': 'ohne', 'source': _SHORT_SOURCE, 'title': 'ohne', 'seed_id': 12}
    restore = _with_config(EXPORT_PDF=False, EXPORT_LILYPOND=True)
    reseed, generation.reseed = generation.reseed, seeds.append
    try:
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as printed:
            entries = write_test_outputs(Stub(), [(_SHORT_SOURCE, None)] * 2, output_dir=d, presets=['kuehn'],
                                         infos=[entry, plain], names=['lied', 'ohne'], seed=5,
                                         overrides={'SEARCH_WEIGHTS_FILE': 'andere.json'})
            result = load_result(os.path.join(d, 'saetze.json'))
            stored = result['chorales']
            files = sorted(os.listdir(d))
            score = open(os.path.join(d, 'lied-ChoraleHarmonizer-kuehn.ly'), encoding='utf-8').read()
            bare = open(os.path.join(d, 'ohne-ChoraleHarmonizer-kuehn.ly'), encoding='utf-8').read()
    finally:
        generation.reseed = reseed
        restore()
        from style_model import set_preset
        set_preset('ausgewogen')
    assert asked == [(_SHORT_SOURCE, [[0, 1]], [[0, 9, 'm']]), (_SHORT_SOURCE, None, None)]
    assert seeds == [setting_seed(5, 4711, preset_number('kuehn')), setting_seed(5, 12, preset_number('kuehn'))]
    assert not any('Bach' in name for name in files) and 'lied-ChoraleHarmonizer-kuehn.mxl' in files
    assert 'title = "Mein Lied"' in score and 'subtitle = "Melodie: Ich"' in score
    assert 'composer = "Satz: ChoraleHarmonizer (kuehn)"' in score
    assert '"Ei" -- "ne" "Zeil"' in score and '\\bar ":|."' in score
    # ohne Text, Wiederholung und Verfasser: derselbe Weg, nur ohne diese Zeilen
    assert 'title = "ohne"' in bare and 'subtitle' not in bare and 'lyricsto "sopran" \\text' not in bare
    assert '\\bar ":|."' not in bare
    assert stored == entries and entries[0]['bach'] is None and 'bwv' not in entries[0]
    # wie die Ausgabe entstand, steht dabei: Seed, Presets und was der Aufruf überschrieben hat (--set)
    assert result['meta']['seed'] == 5 and result['meta']['presets'] == ['kuehn']
    assert result['meta']['overrides'] == {'SEARCH_WEIGHTS_FILE': 'andere.json'}
    assert [entries[0][key] for key in ('name', 'title', 'subtitle', 'text', 'repeats', 'closes')] == \
        ['lied', 'Mein Lied', 'Melodie: Ich', ['Ei- ne Zeil'], [[0, 1]], [[0, 9, 'm']]]
    assert entries[1]['title'] == 'ohne' and not {'text', 'repeats', 'closes'} & set(entries[1])
    text = printed.getvalue()
    assert '─── BEISPIEL lied: Mein Lied ───' in text
    overview = text[text.index('ÜBERSICHT'):]
    assert 'lied  Mein Lied' in overview and 'lied-ChoraleHarmonizer-kuehn' in overview


def test_melody_command_line():
    """Die Zusatzangaben als Optionen, und der Aufruf, der eine Datei liest
    und prüft, ohne zu setzen."""
    import argparse
    import json

    import melody_input
    from melody_input import MelodyOptions, add_melody_arguments, melody_options
    parser = argparse.ArgumentParser()
    parser.add_argument('files', nargs='*')
    add_melody_arguments(parser)
    args = parser.parse_args(['a.musicxml', 'b.txt', '--key', 'G:dorian', '--upbeat', '1', '--text', 'a b',
                              '--text', 'c d', '--transpose', '-2', '--meter', '3/4', '--part', 'Sopran',
                              '--closes', '2=G:major'])
    assert args.files == ['a.musicxml', 'b.txt']
    assert melody_options(args) == MelodyOptions(key='G:dorian', meter='3/4', upbeat=1.0, text=['a b', 'c d'],
                                                 part='Sopran', transpose=-2, closes='2=G:major')
    assert melody_options(parser.parse_args([])) == MelodyOptions()

    # der Einstiegspunkt nimmt daneben --set wie die Messwerkzeuge (beim Laden meldet er die Grafikkarte)
    with contextlib.redirect_stdout(io.StringIO()):
        import chorale_harmonizer
    args = chorale_harmonizer.parse_args(['--seed', '0', '--set', 'SEARCH_WEIGHTS_FILE=models/NAME/andere.json',
                                          '--set', 'ENDING_LOOKAHEAD=True'])
    assert C.parse_overrides(args.set) == {'SEARCH_WEIGHTS_FILE': 'models/NAME/andere.json', 'ENDING_LOOKAHEAD': True}
    assert chorale_harmonizer.parse_args([]).set == []

    keys = ('SPLIT', 'VOICE_ORDER', 'LOOKAHEAD_STEPS', 'RAW_DATA_FILE', 'MELODY_ALIGNMENT', 'MELODY_SIMILARITY',
            'VAL_RIEMENSCHNEIDER', 'TEST_RIEMENSCHNEIDER', 'VAL_CHORALES', 'TEST_CHORALES', 'MODEL_DIR')
    restore = _with_config(**{key: getattr(C, key) for key in keys})
    try:
        with tempfile.TemporaryDirectory() as tmp:
            data = _toy_fermata_file(tmp, list(range(1, 9)), _unrelated_melodies(8))
            model_dir = os.path.join(tmp, 'modell')
            os.mkdir(model_dir)
            with open(os.path.join(model_dir, 'run_info.json'), 'w', encoding='utf-8') as f:
                json.dump({'config': {'SPLIT': 'melody', 'RAW_DATA_FILE': data, 'VAL_RIEMENSCHNEIDER': [3],
                                      'TEST_RIEMENSCHNEIDER': [7]}}, f)
            C.VAL_CHORALES, C.TEST_CHORALES = 1, 1
            # die Melodie des ersten Trainingschorals, ohne ihr Tonart-Token: Ihre Töne kennt das Modell sicher
            with open(data, encoding='utf-8') as f:
                source = json.load(f)[0][0]
            tune = source.replace('C:major ', '')
            path = os.path.join(tmp, 'lied.txt')
            with open(path, 'w', encoding='utf-8') as f:
                f.write(tune)
            with contextlib.redirect_stdout(io.StringIO()) as printed:
                melody_input.main([path, '--model-dir', model_dir, '--title', 'Kurz'])
            text = printed.getvalue()
            assert f"{path}: Kurz, 20 Töne in 2 Zeilen" in text and "Tonart: C:major (C-Dur), aus der Melodie" in text
            assert f"lied: {source[:40]}" in text
            with open(path, 'w', encoding='utf-8') as f:
                f.write(tune.replace('^', ''))
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    melody_input.main([path, '--model-dir', model_dir])
                raise AssertionError("ohne Fermaten: erwartet SystemExit")
            except SystemExit as stop:
                assert str(stop).startswith(f"{path}: Die Melodie hat keine Fermaten.")
    finally:
        restore()


# ====== Oberfläche (gui.py) ======

_GUI_STATE = {'title': 'Kurz', 'author': 'N. N.', 'meter': '4/4', 'upbeat': 4, 'key': 'G:major', 'bars': None,
              'notes': [{'midi': midi, 'len': length, 'fermata': fermata} for midi, length, fermata in
                        ((67, 4, False), (69, 4, False), (71, 2, False), (72, 2, False), (74, 8, True), (None, 4, False),
                         (74, 4, False), (69, 4, False), (66, 4, False), (67, 8, True))],
              'repeats': [[0, 4]], 'text': ['Ein kur- _ zes Lied, mit zwei- en Zei-', '']}


def _gui_state(**changes):
    import copy
    return {**copy.deepcopy(_GUI_STATE), **changes}


def test_gui_melody_as_token_text():
    """Der Zustand des Editors wird zu einem Token-Text, den melody_input
    genauso wieder liest: Töne, Takte, Fermaten, Wiederholung, Text. Taktstriche,
    die nicht aus Taktart und Auftakt folgen, bleiben stehen."""
    import gui
    from melody_input import MelodyError, read_token_text
    melody = gui.melody_from_state(_gui_state())
    text = gui.melody_text(melody)
    assert "Titel: Kurz" in text and "4/4 G:major" in text
    tokens = ' '.join(text.split('4/4 G:major')[1].split())
    assert tokens.startswith("[: G4 _ _ _ | A4 _ _ _ B4 _ C5 _ D5^ _ _ _ _ _ _ _ :] | R _ _ _ D5")
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'kurz.txt')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)
        again = read_token_text(path)
    assert (again.steps, again.bars, again.repeats, again.key) == (melody.steps, melody.bars, [[0, 4]], (7, 'major'))
    assert gui.melody_to_state(again) == {**_gui_state(), 'text': [_GUI_STATE['text'][0]]}

    odd = gui.melody_from_state(_gui_state(bars=[4, 12, 20]))
    assert odd.bars == {4, 12, 20} and gui.melody_to_state(odd)['bars'] == [4, 12, 20]

    # ein gewählter Schlussklang steht beim letzten Ton seiner Zeile, auch wenn der (noch) keine Fermate hat
    state = _gui_state()
    state['notes'][4]['close'], state['notes'][-1]['close'] = [7, 'M'], [4, 'm']
    chosen = gui.melody_from_state(state)
    assert chosen.closes == [[0, 7, 'M'], [1, 4, 'm']] and "Schlussklänge: 1=G:major, 2=E:minor" in gui.melody_text(chosen)
    assert gui.melody_to_state(chosen) == {**state, 'text': [_GUI_STATE['text'][0]]}
    state['notes'][-1]['fermata'] = False
    assert gui.melody_from_state(state).closes == chosen.closes
    state['notes'][1]['close'] = [2, 'M']
    assert gui.melody_from_state(state).closes == chosen.closes, "mitten in der Zeile zählt er nicht"
    for wrong in ({'notes': [{'midi': 67, 'len': 0}]}, {'notes': [{'len': 'x'}]}, {'repeats': [[3, 99]]},
                  {'repeats': [[0, 4], [4, 6]]}, {'upbeat': 16}, {'key': 'X:major'}, {'meter': '4/0'},
                  {'notes': [{'midi': 67, 'len': 4, 'close': [12, 'M']}]}, {'notes': [{'midi': 67, 'len': 4, 'close': 'G'}]}):
        try:
            gui.melody_from_state(_gui_state(**wrong))
            raise AssertionError(f"erwartet MelodyError: {wrong}")
        except MelodyError:
            pass


def test_melody_harmonies():
    """Die harmonische Analyse einer Melodie: die Stellen in der Zeile, ihre Trefferquoten in der Kreuzprobe, und dass
    Bachs Satz zu derselben Melodie nicht mitzählt."""
    import implied_harmony as harmony
    from analysis import beats
    from data_prep import load_raw_dataset, related_chorales
    from harmony import triad
    if not os.path.exists(C.RAW_DATA_FILE):
        raise SkipTest("Datensatz fehlt")
    # Auftakt, zwei Zeilen, der letzte Ton zwei Schläge lang, dazwischen eine Pause; E-phrygisch liest sich in a-Moll
    notes = ['A4'], ['B4', 'C5', 'B4', 'A4^'], ['R', 'G4', 'F4', 'F4'], ['E4^', None]
    source = "4/4 E:phrygian " + ' | '.join(' '.join(f"{name or '_'} _ _ _" for name in bar) for bar in notes)
    layout = harmony.read_chorale(source, [])
    row = harmony.melody_beats(layout)
    assert [beat.place for beat in row] == ['innen', 'innen', 'zwei', 'eins', 'schluss', 'innen', 'innen', 'zwei', 'eins',
                                            'schluss', 'danach']
    assert [beat.move for beat in row] == ['beginn', 'schwer', 'leicht', 'eins', 'schluss', 'beginn', 'leicht', 'schwer',
                                           'eins', 'schluss', 'danach']
    assert [beat.final for beat in row] == [None] * 8 + [7, 7, 7]
    assert row[1].tones == (0, 2, 3) and row[0].tones == (None, 0, 2) and row[5].tones == (0, None, 10)
    found = harmony.analyse(source)
    assert [length for length, _ in (segment for bar in found['harmony'] for segment in bar)] == [4] * 11
    chords = [chord for _, _, chord in beats(found)]
    assert chords[5] is None and None not in chords[:5] + chords[6:] and found['related'] == 0
    assert chords[-1] == (4, 'Dur', 4), "phrygisch schließt Bach auf dem Durklang des Grundtons"
    assert all(abs(own.sum() - 1) < 1e-9 for own in found['shares'])
    assert [close['line'] for close in harmony.closes(found)] == [0, 1]
    assert harmony.report(found)[0] == ("Harmonische Analyse in e-phrygisch (Stufen in a-Moll), ein Vorschlag nach Bachs "
                                        "Sätzen (? unsicher):")
    assert harmony.closing_report(found).endswith(', V')
    # zur Wahl stehen je Zeile die sechs Dreiklänge mit ihrem Schlusston, der naheliegende zuerst
    [first, last] = harmony.closes(found)
    assert [len(close['choices']) for close in (first, last)] == [6, 6] and last['choices'][0][:2] == (4, 'M')
    assert all(9 in harmony_triad for harmony_triad in (triad(root, third) for root, third, _ in first['choices']))
    # auf einen gewählten Klang läuft die Melodie zu: Er steht dort, der Schlag davor ändert sich mit, die übrige Zeile kaum
    fixed = harmony.analyse(source, closes=[(0, 5, 'M')])
    assert harmony.closing_beats(found) == {0: 4, 1: 10} and beats(fixed)[4][2] == (5, 'Dur', 5) != chords[4]
    moved = [float(abs(new - old).sum()) for new, old in zip(fixed['shares'], found['shares'])]
    assert moved[4] > moved[3] > moved[1] and max(moved[7:]) < 0.05
    open_ended = harmony.analyse(source.replace('^', ''))       # noch ohne Fermaten
    assert len(harmony.closes(open_ended)) == 1 and {beat.place for beat in harmony.melody_beats(open_ended)} == {'innen'}

    raw = load_raw_dataset()
    number = next(n for n in range(len(raw) // 12) if len(related_chorales(raw[12 * n + 6][0], raw)) > 1)
    source = raw[12 * number + 6][0]
    own = frozenset(related_chorales(source, raw))
    alone, whole = harmony.analyse(source), harmony.harmonies(C.RAW_DATA_FILE)
    assert alone['related'] == len(own) and number in own
    assert (alone['shares'] == harmony.harmonies(C.RAW_DATA_FILE, own).read(alone)).all()
    assert (alone['shares'] != whole.read(alone)).any()

    assert harmony.cross_validate() == harmony.HIT_RATE
    rates, settings = harmony.agreement()
    assert rates == harmony.AGREEMENT and settings == 116
    text = harmony.__doc__
    for name in harmony.HIT_RATE:
        assert f"{harmony.HIT_RATE[name]} %          {rates[name]} %".replace('.', ',') in text, name


def test_gui_analyses_the_melody():
    """Die harmonische Analyse im Editor: Klänge an den Noten, die Schlüsse der Zeilen, was davon zu halten ist."""
    import gui
    if not os.path.exists(C.RAW_DATA_FILE):
        raise SkipTest("Datensatz fehlt")
    state = gui.example_file('der-mond-ist-aufgegangen.txt')['state']
    view = gui.harmony_view(state)
    layout, plain = view['layout'], gui.check_melody(state)['layout']
    assert plain['chords'] == plain['degrees'] == plain['cadences'] == []
    assert {name: layout[name] for name in ('voices', 'bars', 'lyrics', 'lines')} == \
        {name: plain[name] for name in ('voices', 'bars', 'lyrics', 'lines')}
    assert len(layout['chords']) == len(layout['degrees']) > 20 and layout['cadences'][-1][2] == 'GS'
    assert set(layout['unsure']) < {4 * beat for beat in range(sum(plain['bars']) // 4)}
    assert [line['line'] for line in view['lines']] == list(range(6)) and view['lines'][0]['text'].startswith('Der Mond')
    last = dict(view['lines'][-1])
    choices = last.pop('choices')
    assert last == {'line': 5, 'text': 'der weiße Nebel wunderbar.', 'tone': 'f', 'ending': 'V–I  GS', 'share': 100,
                    'others': '', 'close': None}
    assert choices[0] == {'close': [5, 'M'], 'name': 'F-Dur', 'degree': 'I', 'share': 100} and len(choices) == 6
    assert {choice['name'] for choice in choices} == {'F-Dur', 'f-Moll', 'B-Dur', 'b-Moll', 'Des-Dur', 'd-Moll'}
    assert '62 %' in view['about'] and 'ohne die zu dieser Melodie' not in view['about']
    chorale = gui.harmony_view(gui.load_chorale(0)['state'])
    assert 'ohne die zu dieser Melodie' in chorale['about']
    phrygian = gui.harmony_view({**state, 'key': 'A:phrygian'})
    assert 'Die Stufen sind in d-Moll gelesen' in phrygian['about']
    # Ein gewählter Klang: Die Noten laufen auf ihn zu, die Tabelle sagt weiter, wie Bach wohl schlösse
    state['notes'][-1]['close'] = [2, 'm']
    chosen = gui.harmony_view(state)
    assert [line['close'] for line in chosen['lines']] == [None] * 5 + [[2, 'm']]
    assert [{**line, 'close': None} for line in chosen['lines']] == view['lines']
    assert layout['degrees'][-1][2] == ('I', '', '') and chosen['layout']['degrees'][-1][2] == ('vi', '', '')
    assert 'läuft er auf die gewählten Schlussklänge zu' in chosen['about'] and 'gewählten' not in view['about']
    # Zum Mitspielen: jeder Schlag mit Klang, der letzte auf dem gewählten Schluss
    total = sum(length for _, length, _ in view['sound'])
    assert total == sum(length for _, length, _ in chosen['sound']) == sum(plain['bars']) and view['sound'][0][0] == 0
    assert [own['sound'][-1][2][0] % 12 for own in (view, chosen)] == [5, 2]
    empty = gui.harmony_view(_gui_state(notes=[], repeats=[]))
    assert empty['layout'] is None and empty['sound'] == []
    assert gui.harmony_view(_gui_state(key=''))['layout']['key'], "ohne gewählte Tonart gilt der Vorschlag"


def test_accompaniment_of_a_melody():
    """Die Klänge zum Mitspielen: der Dreiklang vollständig, eng unter der Melodie, beim verminderten die Terz im Bass. Ein
    Klang bleibt liegen, solange er passt, aber nicht über ein Zeilenende."""
    from implied_harmony import accompaniment
    from notation import read_chorale
    layout = read_chorale("4/4 C:major C5 _ _ _ E5 _ _ _ D5 _ _ _ B4 _ _ _ | C5^ _ _ _ C5 _ _ _ G4 _ E4 _ R _ _ _", [])
    c_major, g_major, diminished = (0, 'Dur', 0), (7, 'Dur', 7), (11, 'vermindert', 11)
    layout['harmony'] = [[(4, c_major), (4, c_major), (4, g_major), (4, diminished)],
                         [(4, c_major), (4, c_major), (4, c_major), (4, None)]]
    assert accompaniment(layout) == [
        (0, 8, [48, 64, 67]),       # c, e′ und g′ unter c″; unter e″ fehlt auch nichts
        (8, 4, [43, 67, 71]),       # die Melodie hat die Quinte, also der Grundton noch einmal
        (12, 4, [50, 62, 65]),      # d im Bass, d′ und f′ unter dem Leitton
        (16, 4, [48, 64, 67]),
        (20, 4, [48, 64, 67]),      # derselbe Klang, aber eine neue Zeile
        (24, 4, [48, 52, 60])]      # unter dem tiefsten Ton des Schlags; in der Pause klingt nichts


def test_gui_checks_like_the_command_line():
    """Die Prüfung im Editor ist die von melody_input.py; ihre Meldungen nennen
    die Felder der Oberfläche statt der Optionen, und eine vorgeschlagene
    Transposition kommt als Zahl mit. Das Notenbild gibt es auch, solange noch
    Fermaten fehlen."""
    import gui
    if not os.path.exists(C.RAW_DATA_FILE):
        raise SkipTest("Datensatz fehlt")
    good = gui.check_melody(_gui_state())
    assert good['error'] is None and good['key'] == {'token': 'G:major', 'name': 'G-Dur', 'chosen': True}
    assert good['layout']['signature'] == 1 and good['layout']['bars'] == [4, 16, 16, 8]
    assert good['layout']['voices'][0][0] == [['G4', 4, False, False]] and len(good['layout']['voices']) == 1
    open_key = gui.check_melody(_gui_state(key=''))
    assert open_key['error'] is None and not open_key['key']['chosen']

    notes = [{**note, 'fermata': False} for note in _GUI_STATE['notes']]
    unfinished = gui.check_melody(_gui_state(notes=notes))
    assert 'keine Fermaten' in unfinished['error'] and unfinished['layout'] is not None
    high = [{**note, 'midi': note['midi'] and note['midi'] + 14} for note in _GUI_STATE['notes']]
    too_high = gui.check_melody(_gui_state(notes=high, key=''))
    assert 'nicht kennt' in too_high['error'] and too_high['transpose'] < 0
    assert gui.check_melody(_gui_state(notes=[]))['layout'] is None
    before = {key: getattr(C, key) for key in dir(C) if key.isupper()}
    messages = [m for result in (good, open_key, unfinished, too_high, gui.check_melody(_gui_state(meter='6/8')),
                                 gui.check_melody(_gui_state(meter='2/4', upbeat=0)))
                for m in [result['error'] or '', *result['notes']]]
    assert not any('--' in message for message in messages), messages
    assert {key: getattr(C, key) for key in dir(C) if key.isupper()} == before, "die Prüfung ändert config nicht"


def test_gui_chorales_of_the_data_file():
    """Jeder Choral der Datendatei geht unverändert durch den Editor, bis auf
    Pausen am Rand. Gekennzeichnet sind die Choräle, die nach der Teilung aus
    config.py und nach der ohne MELODY_ALIGNMENT zurückgehalten sind, und Bachs Satz findet
    sich zur Melodie wieder."""
    import gui
    from data_prep import load_chorale_index, load_raw_dataset, split_chorales
    from melody_input import melody_source
    if not os.path.exists(C.RAW_DATA_FILE):
        raise SkipTest("Datensatz fehlt")
    raw, index = load_raw_dataset(), load_chorale_index()['chorales']
    book = gui.chorale_book(C.RAW_DATA_FILE)
    trimmed = 0
    for number, (source, setting, entry) in enumerate(book):
        original = raw[12 * number + 6][0]
        state = gui.source_state(source, entry)
        assert melody_source(gui.melody_from_state(state)) == source, entry['title']
        assert len(source_steps(source)) == len(target_groups(setting))
        assert [t for t in source_steps(source) if t not in ('_', 'R')] == \
            [t for t in source_steps(original) if t not in ('_', 'R')]
        trimmed += source != original
    assert len(book) == len(index) == 366 and trimmed == 11

    listed = gui.list_chorales()
    held = split_chorales(raw)
    marked = {entry['number'] for entry in listed if not entry['training']}
    assert set(held['test']) <= marked <= set(held['val']) | set(held['test'])
    older = {entry['riemenschneider'] for entry in listed if entry['training'] and entry['number'] not in held['train']}
    assert older == {96, 114, 138, 186, 320, 350}, "die sechs, die nur die Modelle bis X kennen"
    for number in (min(marked), min(held['train'])):
        loaded = gui.load_chorale(number)
        assert ('nicht für das Training verwendet' in loaded['notes'][0]) == (number in marked)
        assert loaded['state']['author'] == f"aus BWV {index[number]['bwv']}"

    source, setting, entry = book[366 - 5]
    assert (setting, entry) in gui.bach_settings(source, C.RAW_DATA_FILE)
    other_key = source.replace(source.split()[1], 'C:major')
    assert (setting, entry) in gui.bach_settings(other_key, C.RAW_DATA_FILE), "auch in anders gelesener Tonart"
    assert gui.bach_settings(source.replace('^', ''), C.RAW_DATA_FILE) == []


def test_gui_shows_stored_settings():
    """Ein Lauf erscheint mit allen Fassungen; Bachs Satz steht vorn, die
    Zeilenschlüsse sagen, wo sie auf seiner Stufe liegen. Ein Verzeichnis mit
    kaputter saetze.json stört die übrigen nicht."""
    import gui
    from generation import write_test_outputs

    class Stub:
        def transform(self, source, repeats=None, closes=None):
            return _SHORT_SETTING

    info = {'title': 'Eigene', 'text': ['a b c'], 'repeats': [[0, 1]], 'closes': [[0, 9, 'm']], 'seed_id': 1}
    with tempfile.TemporaryDirectory() as tmp:
        restore = _with_config(OUTPUT_DIR=tmp, EXPORT_LILYPOND=False)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                write_test_outputs(Stub(), [(_SHORT_SOURCE, _SHORT_BACH), (_SHORT_SOURCE, None)],
                                   output_dir=os.path.join(tmp, 'gui', 'lauf'), presets=['ausgewogen', 'kuehn'],
                                   infos=[None, info], names=['1', 'eigene'], seed=3)
            os.mkdir(os.path.join(tmp, 'kaputt'))
            with open(os.path.join(tmp, 'kaputt', 'saetze.json'), 'w') as f:
                f.write('{')
            runs = gui.list_runs()
            assert [run['dir'] for run in runs] == ['gui/lauf', 'kaputt'] and 'nicht lesbar' in runs[1]['error']
            assert [entry['name'] for entry in runs[0]['chorales']] == ['1', 'eigene']
            view = gui.setting_view('gui/lauf', '1')
            own = gui.setting_view('gui/lauf', 'eigene')
            for wrong in (('gui/lauf', '9'), ('..', '1'), ('fehlt', '1')):
                try:
                    gui.setting_view(*wrong)
                    raise AssertionError(f"erwartet KeyError: {wrong}")
                except KeyError:
                    pass
        finally:
            restore()
            from style_model import set_preset
            set_preset('ausgewogen')
    assert [(v['label'], v['bach']) for v in view['versions']] == [('Bach', True), ('ausgewogen', False), ('kuehn', False)]
    times = [version['seconds'] for version in view['versions']]    # Bachs Satz hat keine, jede Fassung zwei
    assert times[0] is None and all(len(pair) == 2 and min(pair) >= 0 for pair in times[1:]), times
    assert all(len(version['seconds']) == 2 for version in own['versions'])
    assert sorted(view['versions'][1]['files']) == ['mid', 'mxl'] and view['seed'] == 3 and view['training'] is None
    assert view['versions'][1]['files']['mid'] == 'gui/lauf/1-ChoraleHarmonizer-ausgewogen.mid'
    events = rule_violation_events(_SHORT_SETTING.split(), ((0, 'major')), 0)
    assert view['versions'][1]['layout']['events'] == [list(event) for event in events]
    assert len(view['endings']) == 1 and all(cell['same'] for cell in view['endings'][0]['cells'])
    assert [v['label'] for v in own['versions']] == ['ausgewogen', 'kuehn'] and own['title'] == 'Eigene'
    assert own['state']['repeats'] == [[0, 1]] and own['versions'][0]['layout']['lyrics'] == [['a', 'b', 'c']]
    # der gewählte Schlussklang steht über den Noten und im Editor, und der Schlusston ist seiner: Dieser Satz verfehlt ihn
    assert own['options'] == ['Schlussklänge gewählt: Zeile 1 a-Moll'] and view['options'] == []
    assert own['state']['notes'][-1]['close'] == [9, 'm']
    assert own['versions'][0]['layout']['events'] == \
        [list(event) for event in rule_violation_events(_SHORT_SETTING.split(), (0, 'major'), 9)] != \
        view['versions'][1]['layout']['events']


def _stored_run(directory, *infos, presets=('ausgewogen',), bach=None, **options):
    """Schreibt einen Lauf mit einem Satz je Eintrag, wie chorale_harmonizer.py es täte, nur ohne Modell."""
    from generation import write_test_outputs

    class Stub:
        def transform(self, source, repeats=None, closes=None):
            return _SHORT_SETTING
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            write_test_outputs(Stub(), [(_SHORT_SOURCE, bach)] * len(infos), output_dir=directory, presets=presets,
                               infos=infos, names=[str(info['title']).lower() for info in infos], **options)
    finally:
        from style_model import set_preset
        set_preset('ausgewogen')


def test_gui_keeps_changed_settings_apart():
    """Was in der Seite entsteht, erscheint neben den gespeicherten Fassungen und sagt, was es geändert hat. Gesichert wird
    es in einem neuen Lauf mit allen Fassungen und ihren Dateien; am alten ändert sich nichts."""
    import json

    import gui
    from workbench import SettingError
    info = {'title': 'Eigene', 'text': ['a b c'], 'closes': [[0, 9, 'm']], 'seed_id': 1}
    with tempfile.TemporaryDirectory() as tmp:
        restore = _with_config(OUTPUT_DIR=tmp, EXPORT_LILYPOND=True)
        try:
            _stored_run(os.path.join(tmp, 'gui', 'lauf'), info, bach=_SHORT_BACH, seed=3, overrides={'GEN_CANDIDATES': 8})
            before = {path.name: path.read_bytes() for path in Path(tmp, 'gui', 'lauf').iterdir()}
            here = {'dir': 'gui/lauf', 'name': 'eigene'}
            own = gui.setting_view(**{'directory': 'gui/lauf', 'name': 'eigene'})
            assert [version['setting'] for version in own['versions']] == [_SHORT_BACH, _SHORT_SETTING]
            assert own['beats'] == [0, 4, 8, 12] and not any(v['unsaved'] or v['change'] for v in own['versions'])

            answer = gui.move_note({**here, 'setting': _SHORT_SETTING, 'voice': 3, 'step': 5, 'by': 1})
            assert answer['step'] == 4 and answer['setting'] == _SHORT_SETTING.replace('B3 G2', 'B3 A2')
            extras = [{'label': 'Entwurf', 'setting': answer['setting'], 'root': 'ausgewogen'}]
            view = gui.setting_view('gui/lauf', 'eigene', extras)
            assert [version['label'] for version in view['versions']] == ['Bach', 'ausgewogen', 'Entwurf']
            assert view['summary'] == own['summary'] and len(view['endings'][0]['cells']) == 3
            draft = view['versions'][-1]
            assert draft['unsaved'] and not draft['bach'] and draft['files'] == {} and draft['seconds'] is None
            assert draft['change']['root'] == 'ausgewogen' and draft['change']['notes'] == [[3, 4]]
            assert draft['change']['places'] == [[4, 8, 'Auftakt, Schlag 4']]
            events = [[tuple(event) for event in version['layout']['events']] for version in view['versions'][1:]]
            for own_events, other, named in zip(events[::-1], events, (draft['change']['new'], draft['change']['gone'])):
                assert sorted((step, rule) for step, rule, *_ in named) == \
                    sorted((collections.Counter(own_events) - collections.Counter(other)).elements())
            assert all(where.startswith(('Auftakt', 'Takt')) and grave == (rule in gui.GRAVE)
                       for _, rule, where, grave in draft['change']['new'] + draft['change']['gone'])
            found = gui.compare_settings({**here, 'setting': answer['setting'], 'other': _SHORT_SETTING, 'chords': False})
            assert [place['where'] for place in found['places']] == ['Auftakt, Schlag 4']
            try:
                gui.setting_view('gui/lauf', 'eigene', [{**extras[0], 'setting': _OCTAVES}])
                raise AssertionError("ein Satz zu einer anderen Melodie wurde hingenommen")
            except SettingError:
                pass

            saved = [gui.save_setting({**here, 'setting': answer['setting'], 'root': 'ausgewogen'})]
            saved.append(gui.save_setting({**saved[0], 'setting': _SHORT_SETTING, 'root': 'ausgewogen-2'}))
            saved.append(gui.save_setting({**here, 'setting': answer['setting'], 'root': 'Bach'}))
            assert [one['label'] for one in saved] == ['ausgewogen-2', 'ausgewogen-3', 'Bach-2']
            assert len({one['dir'] for one in saved} | {'gui/lauf'}) == 4 and all(one['name'] == 'eigene' for one in saved)
            assert {path.name: path.read_bytes() for path in Path(tmp, 'gui', 'lauf').iterdir()} == before

            view = gui.setting_view(saved[1]['dir'], 'eigene')
            assert [version['label'] for version in view['versions']] == ['Bach', 'ausgewogen', 'ausgewogen-2', 'ausgewogen-3']
            assert [version['change'] and version['change']['root'] for version in view['versions']] == \
                [None, None, 'ausgewogen', 'ausgewogen-2']
            assert [version['setting'] for version in view['versions'][1:]] == [_SHORT_SETTING, answer['setting'], _SHORT_SETTING]
            assert all(sorted(version['files']) == ['ly', 'mid', 'mxl'] for version in view['versions'])
            assert not any(version['unsaved'] for version in view['versions']) and view['seed'] == 3 and view['analysis']
            assert view['options'] == own['options'] and view['title'] == 'Eigene'
            folder = Path(tmp, saved[1]['dir'])
            assert (folder / 'eigene-Bach.mid').read_bytes() == before['eigene-Bach.mid']
            assert 'Satz: ChoraleHarmonizer (ausgewogen), geändert' in \
                (folder / 'eigene-ChoraleHarmonizer-ausgewogen-3.ly').read_text(encoding='utf-8')
            assert 'Satz: Johann Sebastian Bach, geändert' in \
                Path(tmp, saved[2]['dir'], 'eigene-ChoraleHarmonizer-Bach-2.ly').read_text(encoding='utf-8')
            text = (folder / 'analyse.txt').read_text(encoding='utf-8')
            assert 'ausgewogen-2' in text and 'ausgewogen-3' in text
            stored = json.loads((folder / 'saetze.json').read_text(encoding='utf-8'))
            assert stored['meta']['overrides'] == {'GEN_CANDIDATES': 8} and stored['chorales'][0]['closes'] == [[0, 9, 'm']]
            assert gui.list_runs()[0]['chorales'][0]['name'] == 'eigene'
        finally:
            restore()


def test_gui_saves_with_the_repeats_of_the_run():
    """Klingen in einem Lauf die Wiederholungen, sagt es die Ansicht des Satzes, und eine gesicherte Änderung klingt ebenso.
    Der Spieler der Seite erfährt die Reihenfolge der Stücke in jedem Fall."""
    import gui
    from audio import midi_seconds
    info = {'title': 'Eigene', 'repeats': [[0, 1]], 'seed_id': 1}
    with tempfile.TemporaryDirectory() as tmp:
        restore = _with_config(OUTPUT_DIR=tmp)
        try:
            for name, overrides, seconds in (('einmal', {}, 1.5), ('zweimal', {'PLAY_REPEATS': True}, 2.5)):
                _stored_run(os.path.join(tmp, name), info, overrides=overrides)
                view = gui.setting_view(name, 'eigene')
                assert view['versions'][0]['layout']['played'] == [(0, 8), (0, 12)]
                assert view['options'] == ['MIDI und MP3 mit Wiederholungen'] * bool(overrides)
                saved = gui.save_setting({'dir': name, 'name': 'eigene', 'setting': _SHORT_SETTING, 'root': 'ausgewogen'})
                assert midi_seconds(Path(tmp, saved['dir'], 'eigene-ChoraleHarmonizer-ausgewogen-2.mid')) == seconds
        finally:
            restore()


def test_gui_rewrites_like_the_run():
    """Eine Stelle entsteht neu mit dem Modell, dem Preset und den Schaltern des Laufs, aus dem der Satz stammt. Fehlt sein
    Modell hier, schreibt das eingestellte, ohne die Schalter. Zwei Aufträge zugleich gibt es nicht."""
    import gui

    class Asked:
        def __init__(self, model):
            self.model, self.requests, self.warm = model, [], True

        def ask(self, request):
            self.requests.append(request)

        def read(self):
            yield b'[Fassung 1]\n[Fassung 2]\n'
            yield {'code': 0, 'result': [[1, 'neu']]}

        def alive(self):
            return True

        def close(self):
            pass

    info = {'title': 'Eigene', 'repeats': [[0, 1]], 'closes': [[0, 9, 'm']], 'seed_id': 1}
    services = {}
    saved = gui.model_service, gui.missing_packages, gui.model_dirs, gui._job
    gui.model_service, gui.missing_packages = lambda model: services.setdefault(model, Asked(model)), lambda: []
    gui._job = None
    with tempfile.TemporaryDirectory() as tmp:
        models = [os.path.join(tmp, name) for name in ('eigenes', 'anderes')]
        for model in models:
            os.mkdir(model)
        for model in models[:1]:
            open(os.path.join(model, 'model.safetensors'), 'w').close()
        restore = _with_config(OUTPUT_DIR=os.path.join(tmp, 'output'), MODEL_DIR=models[0], EXPORT_LILYPOND=False)
        try:
            own, other = (os.path.join(tmp, 'output', 'gui', name) for name in ('eigen', 'fremd'))
            _stored_run(own, info, bach=_SHORT_BACH, presets=['kuehn'], seed=3, overrides={'GEN_CANDIDATES': 8, 'X_ALT': 1})
            C.MODEL_DIR = models[1]
            _stored_run(other, info, seed=None, overrides={'GEN_CANDIDATES': 8})
            C.MODEL_DIR = models[0]
            request = {'dir': 'gui/eigen', 'name': 'eigene', 'setting': _SHORT_SETTING, 'root': 'kuehn-2', 'from': 'Entwurf',
                       'start': 4, 'stop': 8}

            def asked(**changes):
                job = gui.start_rewriting({**request, **changes})
                gui._job._reader.join(20)
                return services[models[0]].requests[-1], job
            order, job = asked()
            assert order == {'do': 'rewrite', 'source': _SHORT_SOURCE, 'setting': _SHORT_SETTING, 'start': 4, 'stop': 8,
                             'repeats': [[0, 1]], 'closes': [[0, 9, 'm']], 'count': gui.REWRITTEN, 'seed': 3, 'first': 1,
                             'known': [], 'preset': 'kuehn', 'overrides': {'GEN_CANDIDATES': 8}}
            assert job['dir'] is None and job['versions'] == gui.REWRITTEN and job['about'] == {
                'dir': 'gui/eigen', 'name': 'eigene', 'root': 'kuehn-2', 'from': 'Entwurf', 'start': 4, 'stop': 8,
                'model': models[0], 'warm': True}
            done = gui.current_job().view()
            assert (done['state'], done['result'], done['started'], done['number']) == ('done', [[1, 'neu']], 2, job['number'])
            order, job = asked(root='Bach', setting=_SHORT_BACH, first=5, known=[_SHORT_SETTING])
            assert (order['preset'], order['closes'], order['first'], order['known']) == ('ausgewogen', None, 5, [_SHORT_SETTING])
            assert job['number'] > done['number']
            order, job = asked(dir='gui/fremd', root='ausgewogen')
            assert order['overrides'] == {} and order['seed'] == 0 and list(services) == models[:1]
            gui._job.state = 'running'
            for problem, change in (('läuft schon', {}), ('nicht zur Melodie', {'setting': _OCTAVES})):
                try:
                    gui.start_rewriting({**request, **change})
                    raise AssertionError(f"erwartet eine Meldung: {problem}")
                except ValueError as error:
                    assert problem in str(error)
            gui.model_dirs = lambda: []
            try:
                gui.start_rewriting(request)
                raise AssertionError("ohne Modell schreibt nichts")
            except gui.RunError as error:
                assert 'kein fertig trainiertes Modell' in str(error)
        finally:
            restore()
            gui.model_service, gui.missing_packages, gui.model_dirs, gui._job = saved


def test_gui_runs_need_a_model():
    """Ohne fertiges Modell startet nichts: chorale_harmonizer.py würde es sonst
    trainieren. Mit Modell nennt der Aufruf Melodie, Tonart, Presets und Ziel."""
    import gui
    if not os.path.exists(C.RAW_DATA_FILE):
        raise SkipTest("Datensatz fehlt")
    request = {'kind': 'melody', 'state': _gui_state(), 'presets': ['kuehn', 'ausgewogen'], 'seed': '7'}

    def refused(**changes):
        try:
            gui.run_arguments({**request, **changes}, 'ziel')
        except gui.RunError as error:
            return str(error)
        raise AssertionError(f"erwartet RunError: {changes}")

    with tempfile.TemporaryDirectory() as tmp:
        model = os.path.join(tmp, 'modell')
        os.mkdir(model)
        restore = _with_config(MODEL_DIR=model)
        try:
            assert model not in gui.model_dirs() and 'kein fertig trainiertes Modell' in refused(model=model)
            open(os.path.join(model, 'model.safetensors'), 'w').close()
            with open(os.path.join(model, 'run_info.json'), 'w', encoding='utf-8') as f:
                f.write('{"config": {"SPLIT": "melody", "RAW_DATA_FILE": "%s"}}' % C.RAW_DATA_FILE)
            assert gui.model_dirs()[0] == model
            arguments, versions, text = gui.run_arguments({**request, 'model': model}, 'ziel')
            assert arguments[0] == 'ziel/kurz.txt' and versions == 2
            assert arguments[1:] == ['--key', 'G:major', '--presets', 'kuehn,ausgewogen', '--seed', '7', '--model-dir',
                                     model, '--output-dir', 'ziel']
            assert text == gui.melody_text(gui.melody_from_state(_gui_state()))
            assert '--analysis' in gui.run_arguments({**request, 'model': model, 'analysis': True}, 'ziel')[0]
            played = {**request, 'model': model, 'play_repeats': True}      # nur, wo es etwas zu wiederholen gibt
            assert '--play-repeats' in gui.run_arguments(played, 'ziel')[0]
            assert '--play-repeats' in gui.run_arguments({**played, 'kind': 'chorales', 'count': 5}, 'ziel')[0]
            assert '--play-repeats' not in gui.run_arguments({**played, 'state': _gui_state(repeats=[])}, 'ziel')[0]
            chorales, versions, _ = gui.run_arguments({**request, 'kind': 'chorales', 'count': 5, 'model': model},
                                                      'ziel')
            assert chorales[:2] == ['--num-chorales', '5'] and versions == 10
            assert 'Preset' in refused(model=model, presets=[]) and 'Preset' in refused(model=model, presets=['x'])
            assert 'ganze Zahlen' in refused(model=model, seed='x')
            assert 'keinen Ton' in refused(model=model, state=_gui_state(notes=[], repeats=[]))
            assert '1 bis 60' in refused(model=model, kind='chorales', count=0)
        finally:
            restore()
    assert gui.file_stem('Ach Gott, wie ß & Übel/../x') == 'ach-gott-wie-ss-uebel-x' and gui.file_stem('?') == 'melodie'


def _program(code, **options):
    """Ein Prozess, der statt des Modells diese Zeilen Python ausführt."""
    from model_service import Service
    return Service([sys.executable, '-c', code], env={**os.environ, 'PYTHONUNBUFFERED': '1'}, **options)


def _model_service(jobs):
    """Ein Prozess wie model_service.py, der statt der Aufträge an das Modell diese kennt: {Name: Python-Funktion}."""
    return _program('import model_service as M, config as C, signal, sys, time\n'
                    + 'signal.signal(signal.SIGINT, signal.SIG_IGN)\n'       # wie nach einem Start im Hintergrund
                    + f'M.JOBS = {{{", ".join(f"{name!r}: {code}" for name, code in jobs.items())}}}\n'
                    + "def load():\n    print('geladen', flush=True)\n    return 'Modell', 'Daten'\n"
                    + 'M.serve(load, C.KEEP_MODEL_MINUTES)')


def test_model_stays_loaded_between_jobs():
    """Ein Prozess erledigt einen Auftrag nach dem anderen. Weder ein Fehler noch Strg+C beendet ihn, und was ein
    Auftrag an config.py ändert, ist beim nächsten vergessen."""
    service = _model_service({
        'melden': "lambda model, data, request: print(model, data, C.PITCH_TOP_P) or [request['wert'], 'ü']",
        'aendern': "lambda model, data, request: setattr(C, 'PITCH_TOP_P', 0.1)",
        'scheitern': 'lambda *args: 1 / 0', 'aufhoeren': "lambda *args: sys.exit('so nicht')",
        'warten': 'lambda *args: print("los") or time.sleep(60)'})

    def answer(**request):
        service.ask(request)
        *texts, end = service.read()
        return b''.join(texts).decode('utf-8'), end
    try:
        assert not service.warm
        text, end = answer(do='melden', wert=7)
        assert text == f"geladen\nModell Daten {C.PITCH_TOP_P}\n" and end == {'code': 0, 'result': [7, 'ü']}
        assert service.warm and answer(do='aendern')[1]['code'] == 0
        assert answer(do='melden', wert=8) == (f"Modell Daten {C.PITCH_TOP_P}\n", {'code': 0, 'result': [8, 'ü']})
        assert answer(do='scheitern') == ("Fehler im Programm: ZeroDivisionError('division by zero')\n", {'code': 1})
        assert answer(do='aufhoeren') == ("so nicht\n", {'code': 1}) and answer(do='unbekannt')[1] == {'code': 1}
        service.ask({'do': 'warten'})
        reading = service.read()
        assert next(reading).startswith(b'los')
        service.interrupt()
        assert list(reading)[-1] == {'code': 130}, "abgebrochen ist der Auftrag, nicht der Prozess"
        assert answer(do='melden', wert=9)[1]['result'] == [9, 'ü'] and service.alive()
    finally:
        service.close()
    assert not service.alive()


def test_model_is_unloaded_after_a_while():
    """Kommt lang genug kein Auftrag, beendet sich der Prozess."""
    service = _program("import model_service as M\nM.JOBS = {'x': lambda *args: 1}\nM.serve(lambda: (), 0.01)")
    service.ask({'do': 'x'})
    assert list(service.read()) == [{'code': 0, 'result': 1}]
    service.process.wait(20)
    assert not service.alive() and list(service.read()) == [{'code': 0}]


def test_gui_scripts_declare_each_name_once():
    """Ein Name, den eine Datei der Seite zweimal vergibt, ist ein Syntaxfehler: Der Browser lädt sie dann gar nicht."""
    for path in sorted((Path(__file__).resolve().parent / 'gui_web').glob('*.js')):
        names = []
        for line in path.read_text(encoding='utf-8').splitlines():
            if found := re.match(r'(?:export )?(?:async )?(?:function|class) (\w+)', line):
                names.append(found[1])
            elif found := re.match(r'(?:export )?(?:const|let|var) (.*)', line):
                names += re.findall(r'(?:^|, )(\w+)(?= =|,|;|$)', found[1].split(' = ')[0] + ' = ' if ', ' not in found[1]
                                    else re.sub(r'\([^()]*\)|\[[^\[\]]*\]|\{[^{}]*\}|\'[^\']*\'', '', found[1].split(';')[0]))
        assert names and len(names) == len(set(names)), (path.name, [name for name in names if names.count(name) > 1])


def test_gui_job_follows_the_program():
    """Ein Lauf liest die Ausgabe mit, eine Fortschrittsanzeige belegt eine
    Zeile; er ist erst fertig, wenn es Sätze gibt, und lässt sich abbrechen."""
    import time

    import gui

    def finished(job):
        job._reader.join(20)
        return job.view()

    def start(code):
        return gui.Job(_program(code), {}, tmp, 1)

    with tempfile.TemporaryDirectory() as tmp:
        restore = _with_config(OUTPUT_DIR=tmp)
        try:
            write = f"open({os.path.join(tmp, 'saetze.json')!r}, 'w').close()"
            talk = "import sys; sys.stdout.write('eins\\r 50%\\r100%\\nzwei ü\\n  [Preset: kuehn]\\nEnde'); "
            failed = finished(start(talk))
            assert failed['state'] == 'failed', "ohne saetze.json ist nichts fertig"
            assert failed['lines'] == ['100%', 'zwei ü', '  [Preset: kuehn]', 'Ende'] and failed['started'] == 1
            done = start(talk + write)
            assert finished(done)['state'] == 'done'
            assert done.view(3)['lines'] == ['Ende'] and done.view(3)['next'] == 3
            crashed = finished(start('raise SystemExit(3)'))
            assert crashed['state'] == 'failed' and '(beendet mit Code 3)' in crashed['lines']
            running = start('import time; time.sleep(60)')
            begun = time.time()
            running.cancel()
            assert finished(running)['state'] == 'cancelled' and time.time() - begun < 10
            deaf = start('import signal, time; signal.signal(signal.SIGINT, signal.SIG_IGN); print(1); time.sleep(60)')
            while not deaf.view()['lines']:
                time.sleep(0.05)
            deaf.cancel(attempts=2, patience=0.1)
            assert finished(deaf)['state'] == 'cancelled' and not deaf.service.alive(), "wer nicht hört, wird beendet"
            hard = start('import signal, sys, time\nheard = []\nsignal.signal(signal.SIGINT, lambda *_: heard.append(1))\n'
                         'print(1)\nwhile len(heard) < 2: time.sleep(0.01)')
            while not hard.view()['lines']:
                time.sleep(0.05)
            hard.cancel(attempts=100, patience=0.1)
            assert finished(hard)['state'] == 'cancelled' and hard.service.process.returncode == 0, "zweimal gerufen"

            service = _model_service({'x': "lambda *args: print('  [Preset: kuehn]')"})
            try:
                for _ in range(2):
                    assert finished(gui.Job(service, {'do': 'x'}, tmp, 1))['state'] == 'done'
                assert gui.Job(service, {'do': 'x'}, tmp, 1).service.alive()
            finally:
                service.close()
        finally:
            restore()


def test_gui_says_how_long_it_takes():
    """Vor dem Setzen gilt das Tempo früherer Läufe mit demselben Modell, danach das der fertigen Fassungen."""
    import json
    import time

    import gui
    source = "4/4 C:major C4 _ _ _ D4 _ _ _ | E4 _ _ _ C4^ _ _ _"      # 16 Sechzehntel
    with tempfile.TemporaryDirectory() as tmp:
        model = os.path.join(tmp, 'modell')
        os.mkdir(model)
        open(os.path.join(model, 'model.safetensors'), 'w').close()
        restore = _with_config(OUTPUT_DIR=os.path.join(tmp, 'output'), MODEL_DIR=model)
        try:
            request = {'kind': 'melody', 'state': {'notes': [{'midi': 60, 'len': 4}] * 8}, 'presets': ['a', 'b'],
                       'model': model}
            assert gui.pace(model) is None and gui.forecast(request) == {'seconds': None}
            for name, start, warm, seconds in (('1', 8.0, False, [[6.4, 1.0], [3.2, 3.0]]),
                                               ('2', 10.0, False, [[8.0, 2.0]]), ('3', 0, False, []),
                                               ('4', 0.1, True, [[6.4, 1.0], [4.8, 3.0]])):
                run = os.path.join(tmp, 'output', 'gui', name)
                os.makedirs(run)
                with open(os.path.join(run, 'saetze.json'), 'w', encoding='utf-8') as f:
                    json.dump({'meta': {'model_dir': model}, 'chorales': [{'name': 'x', 'src': source}]}, f)
                if seconds:                         # ein Lauf ohne zeiten.json zählt nicht
                    with open(os.path.join(run, 'zeiten.json'), 'w', encoding='utf-8') as f:
                        json.dump({'start': start, 'warm': warm, 'chorales': {'x': seconds}}, f)
            # das Tempo nach den Sätzen eines angelaufenen Modells; was der erste mehr braucht, gehört zum Anfang
            known = gui.pace(model)
            assert (round(known.step, 6), known.export) == (0.3, 2.0) and abs(known.start - (9.6 + 13.2) / 2) < 1e-6
            assert abs(gui.forecast(request)['seconds'] - (11.4 + 2 * (32 * 0.3 + 2))) < 1e-6
            gui._service = _program('import time; time.sleep(60)', model=model)
            try:
                assert gui.loaded_model() == model and gui.expected_pace(model) == known, "es lädt noch"
                gui._service.warm = True
                assert abs(gui.forecast(request)['seconds'] - 2 * (32 * 0.3 + 2)) < 1e-6
            finally:
                gui.unload()
            assert gui.loaded_model() is None and gui.expected_pace(model) == known
            known = gui.Pace(9.0, 0.3, 2.0)
            assert gui.forecast({**request, 'model': 'fremd'}) == gui.forecast({**request, 'presets': []}) \
                == gui.forecast({**request, 'state': None}) == {'seconds': None}

            job = gui.Job(_program('import time; time.sleep(60)'), {}, os.path.join(tmp, 'output', 'gui'), 2, [32, 32],
                          known)
            try:
                now = time.monotonic()
                assert abs(job.rest() - 32.2) < 1 and job.view()['rest'] is not None
                job.begun, job.marks = now - 20, [now - 5]          # die erste Fassung läuft: 11,6 s sind geschätzt
                assert abs(job.rest() - (11.6 + 11.6 - 5)) < 1
                job.marks = [now - 25, now - 5]                     # sie hat 20 s gebraucht, also auch die zweite
                assert abs(job.rest() - 15) < 1 and abs(job.view()['seconds'] - 20) < 1
                job.marks = [now - 50, now - 40]
                assert job.rest() == 0, "nie weniger als nichts"
                job.start, job.shares, job.marks = None, [32, 32], []
                assert job.rest() is None, "ohne früheren Lauf erst nach der ersten Fassung"
                job.marks = [now - 25, now - 5]
                assert abs(job.rest() - 15) < 1
            finally:
                job.cancel()
            job._reader.join(20)
            assert job.rest() is None and job.view()['seconds'] == job.view()['seconds'] > 0
        finally:
            restore()


def test_gui_draws_with_one_thread():
    """Die Oberfläche rechnet mit einem Thread wie compose.py, der Lauf des Modells behält die Umgebung."""
    import subprocess

    import gui
    show = "import os; print(os.environ['OMP_NUM_THREADS'])"
    start = ("import contextlib, runpy, sys; sys.argv = ['gui.py', '--help']\n"
             "with contextlib.suppress(SystemExit): runpy.run_path('gui.py', run_name='__main__')\n")
    main = subprocess.run([sys.executable, '-c', start + show], env={**os.environ, 'OMP_NUM_THREADS': '7'},
                          capture_output=True, text=True, check=True)
    assert main.stdout.splitlines()[-1] == '1'
    before, started = dict(gui.SHELL), []
    real, gui.Service = gui.Service, lambda command, cwd, env, model: started.append((command, env))
    gui.SHELL['OMP_NUM_THREADS'] = '7'
    try:
        gui.model_service('models/x')
        (command, env), = started
        assert command[1:] == ['model_service.py', '--model-dir', 'models/x'] and env['OMP_NUM_THREADS'] == '7'
    finally:
        gui.Service, gui._service = real, None
        gui.SHELL.clear()
        gui.SHELL.update(before)


def test_gui_server_stays_at_home():
    """Der Server antwortet nur seiner eigenen Seite, liefert nichts außerhalb
    von output/ und gui_web/ aus und kann einen Ausschnitt einer Datei senden."""
    import http.client
    import threading

    import gui
    assert gui.same_site('localhost:8765', None) and gui.same_site('127.0.0.1:1', 'http://127.0.0.1:1')
    assert not gui.same_site('evil.example', None) and not gui.same_site(None, None)
    assert not gui.same_site('localhost:8765', 'http://localhost:9999')
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, 'output')
        os.mkdir(out)
        for path, text in ((os.path.join(out, 'satz.ly'), '0123456789'), (os.path.join(out, 'geheim.json'), '{}'),
                           (os.path.join(tmp, 'aussen.txt'), 'x')):
            with open(path, 'w') as f:
                f.write(text)
        restore = _with_config(OUTPUT_DIR=out)
        server = gui.Server(('127.0.0.1', 0), gui.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def ask(method, path, body=None, **headers):
            connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=10)
            connection.request(method, path, body, {key.replace('_', '-'): value for key, value in headers.items()})
            response = connection.getresponse()
            data = response.read()
            connection.close()
            return response.status, data
        try:
            assert ask('GET', '/')[0] == 200 and b'ChoraleHarmonizer' in ask('GET', '/')[1]
            for name in os.listdir(gui.WEB_DIR):
                assert ask('GET', '/' + name)[0] == 200, name
            assert ask('GET', '/output/satz.ly') == (200, b'0123456789')
            assert ask('GET', '/output/satz.ly', Range='bytes=2-4') == (206, b'234')
            for path in ('/output/geheim.json', '/output/../aussen.txt', '/output/%2e%2e/aussen.txt', '/gui.py',
                         '/../gui.py', '/output/' + os.path.join(tmp, 'aussen.txt'), '/api/nichts'):
                assert ask('GET', path)[0] == 404, path
            assert ask('GET', '/', Host='evil.example')[0] == 403
            assert ask('POST', '/api/cancel', '{}', Content_Type='application/json', Origin='http://evil.example')[0] == 403
            assert ask('POST', '/api/cancel', '{}', Content_Type='text/plain')[0] == 415
            assert ask('POST', '/api/cancel', '[1]', Content_Type='application/json')[0] == 400
            assert ask('POST', '/api/cancel', '{}', Content_Type='application/json')[0] == 200
        finally:
            server.shutdown()
            server.server_close()
            restore()


# ====== Melodien messen (melody_notes.py, melody_features.py) ======

# Vier Zeilen in C-Dur, Höhen über c'':
#   1:  0  4  2  0 -5         Schritte +4 -2 -2 -5
#   2: -3 -3 -1 -3 -5 -3 -3 -3         0 +2 -2 -2 +2  0  0
#   3:  0  4  2  0 -5                 +4 -2 -2 -5
#   4: -5  1  0 -1 -3  0              +6 -1 -1 -2 +3
# also 24 Töne und 20 Schritte. Rhythmus: Viertel mit einem Viertel Auftakt; in Zeile 2 zwei Achtel,
# am Ende von Zeile 2 und 4 je eine Halbe.
COUNTED_TUNE = (
    "4/4 C:major C5 _ _ _ | E5 _ _ _ D5 _ _ _ C5 _ _ _ G4^ _ _ _ | "
    "A4 _ _ _ A4 _ _ _ B4 _ A4 _ G4 _ _ _ | A4 _ _ _ A4 _ _ _ A4^ _ _ _ _ _ _ _ | "
    "C5 _ _ _ E5 _ _ _ D5 _ _ _ C5 _ _ _ | G4^ _ _ _ G4 _ _ _ C#5 _ _ _ C5 _ _ _ | "
    "B4 _ _ _ A4 _ _ _ C5^ _ _ _ _ _ _ _")
# Ein Text dazu, in Zeile 2 mit einem gebundenen Achtel. Verschieden hohe Silben auf schwer und leicht vor dem
# Schlusston: Him-mel, Vö-gel, hal-ten, sei-nen fallen, lo-ben steigt.
COUNTED_TEXT = ("Der Him- mel lacht mir Al- le Vö- _ gel sin- gen froh "
                "lo- ben Gott den Herrn und hal- ten sei- nen Bund")


def test_tune_reads_frame_and_pitches():
    from melody_notes import read_tune
    tune = read_tune(COUNTED_TUNE, [[0, 12]])
    assert (tune.tonic, tune.mode, tune.meter, tune.upbeat, tune.repeats) == (72, 'major', (4, 4), 4, ((0, 12),))
    assert tune.lines == ((0, 4, 2, 0, -5), (-3, -3, -1, -3, -5, -3, -3, -3), (0, 4, 2, 0, -5), (-5, 1, 0, -1, -3, 0))
    first, eighth, final = tune.slots[0], tune.slots[8], tune.slots[-1]
    assert (first.pos, first.beat, first.left, first.end, first.before, first.after) == (12, 'leicht', 4, -5, 0, 4)
    assert (eighth.line, eighth.index, eighth.pos, eighth.beat, eighth.length, eighth.before) == \
        (1, 3, 10, 'dazwischen', 2, 2)
    assert (final.left, final.last, final.end, final.length, final.after) == (0, True, 0, 8, 0)
    assert [slot.last for slot in tune.slots] == [False] * 18 + [True] * 6
    # Der Grundton liegt unter dem Schlusston; Pausen sind keine Töne
    phrygian = read_tune("3/4 E:phrygian B4 _ _ _ R _ _ _ G4^ _ _ _ | A4 _ _ _ F4 _ _ _ B4^ _ _ _")
    assert phrygian.tonic == 64 and phrygian.pitches == (7, 3, 5, 1, 7) and phrygian.upbeat == 0
    assert [slot.pos for slot in phrygian.slots] == [0, 8, 0, 4, 8]


def test_tune_features_by_hand():
    """Jeder Kennwert an COUNTED_TUNE; die Zählungen stehen daneben."""
    from melody_features import GROUPS, features, interval_grams
    from melody_notes import read_tune
    from syllables import read_row
    tune = read_tune(COUNTED_TUNE)
    grams = interval_grams(tune.pitches)
    assert len(grams) == 16                                           # 23 Intervalle, auch über die Zeilen hinweg

    class Usage:
        """Üblich sind in Dur die Schlüsse c g, g g und b c, dazu Wiederholungen vor dem Schlusston, Sekunden und
        die untere Wechselnote in Vierteln."""
        @staticmethod
        def rare(contexts, event, limit=3):
            usual = {(('Schluss', 0, 7), -5), (('Schluss', 0, 7), 0), (('Schluss', 0, 0), 2),
                     ((False, 'leicht', 4, 4), True), (('Rückkehr', -1, False, 'schwer', 4, 4), True)}
            return abs(event) > 1 if contexts[-1][0] == 'Schritt' else (contexts[-1], event) not in usual
    found = features(tune, set(sorted(grams)[:4]) | {(0,) * 8}, rows=[read_row(COUNTED_TEXT)], usage=Usage)
    assert found.pop('große Sexte in Moll fällt um einen Ganzton') is None          # die Melodie steht in Dur
    assert found.pop('Bits je Ton') is None                           # das weiß nur, wer das Tonhöhenmodell fragt
    expected = {
        'Umfang in Halbtönen': 9,                                     # -5 bis 4
        'Umfang einer Zeile': (9 + 4 + 9 + 6) / 4,
        'Terzen': 100 * 3 / 20,                                       # +4, +4, +3
        'Sprünge ab einer Quarte': 100 * 3 / 20,                      # -5, -5, +6
        'Tritonus, Septime, über die Oktave': 100 * 1 / 20,           # +6
        'Zeilen mit vier Tönen in Tonleiterschritten': 100 * 1 / 4,   # Zeile 4: -1 -1 -2
        'Zeilen mit einem Lauf über einen Tritonus': 0,               # der Sprung um +6 ist kein Lauf
        'Terz oder Sprung in den Schlusston': 100 * 3 / 4,            # -5, 0, -5, +3
        'seltener Schritt in den Schlusston': 100 * 2 / 4,            # 0 nach a' und +3 nach c'' fehlen in Usage
        'seltene Tonwiederholung': 100 * 1 / 20,                      # von dreien die in den Schlusston a'
        'seltene Schrittfolge': 100 * 6 / 20,                         # +4, -5, +4, -5, +6, +3
        'seltene Rückkehr zum vorletzten Ton': 100 * 1 / 14,          # a' h' a' in Achteln, nicht a' g' a'
        'Töne außerhalb der Leiter': 100 * 1 / 24,                    # cis
        'fremder Ton ohne Halbtonschritt danach': 0,                  # cis geht nach c
        'chromatischer Halbton': 100 * 1 / 20,                        # derselbe Schritt
        'höchster Ton nur in einer Zeile': 0,                         # e'' in Zeile 1 und 3
        'höchster Ton schon in der ersten Zeile': 100,
        'tiefster Ton in der letzten Zeile': 100,                     # g' in jeder
        'Gipfel oder Tiefpunkt wie in der Zeile davor': 100,          # g' in Zeile 2 und 4; Zeile 3 gleicht Zeile 1
        'Motiv aus vier Tönen kehrt wieder': 100 * 4 / 12,            # von 2 + 5 + 2 + 3 Motiven die zwei aus Zeile 1
        'Tonwiederholungen': 100 * 3 / 20,
        'Sekundschritte': 100 * 11 / 20,                              # 2 + 4 + 2 + 3
        'Sprünge ab einer Quarte an Achteln': 0,                      # zu und von dem zweiten Achtel je -2
        'nach einem Sprung in Gegenrichtung': 100,                    # nach +6 folgt -1; nach -5 folgt kein Schritt
        'Richtungswechsel': 100 * 6 / 16,                             # 1 von 3, 2 von 6, 1 von 3, 2 von 4
        'Tonwiederholung in den Schlusston': 100 * 1 / 4,
        'Terz oder Sprung zwischen zwei Zeilen': 100 * 1 / 3,         # -5 auf -3, -3 auf 0, -5 auf -5
        'Anfang auf Grundton, Terz oder Quinte': 100,
        'Zeilen ab sieben Tönen mit höchstens drei Höhen': 100,       # Zeile 2: -5, -3, -1
        'Zeile gleicht einer früheren': 100 * 1 / 3,
        'Melodien mit einer solchen Zeile': 100,
        'Halbtöne zwischen den Mitten der Zeilen': (3.2 + 3.2 + 0.2 + 8 / 6) / 3,      # 1/5, -24/8, 1/5, -8/6
        'Umfang der letzten Zeile gegen die mittlere': 6 - (9 + 4 + 9 + 6) / 4,
        'bekannte Wendungen aus acht Intervallen': 100 * 4 / 16,
        'fünf gleiche Töne in einer Zeile': 0,
        'Lauf aufwärts über sieben Sekunden': 0,
        'Zeile ab 14 Halbtönen': 0,
        'gesungene Zeile mit einer gleichen': 100 * 2 / 4,            # Zeile 1 und 3
        'gesungenes Motiv kehrt wieder': 100 * 4 / 12,                # die beiden aus Zeile 1, zweimal
        'mittlere Schrittgröße': (13 + 8 + 13 + 13) / 20,
        'Halbtöne unter den Sekunden': 100 * 2 / 11,                  # cis c h in Zeile 4
        'Zeilen': 4,
        'Töne je Zeile': 6,
        'Schläge je Zeile': (5 + 8 + 5 + 7) / 4,
        'Töne zwischen den Schlägen': 100 * 1 / 24,                   # das zweite Achtel
        'Halbe und länger': 100 * 2 / 24,
        'Zeilen ohne Ton zwischen den Schlägen': 100 * 3 / 4,
        'Rhythmus gleicht einer früheren Zeile': 0,                   # Zeile 3 beginnt auf der Eins, Zeile 1 auftaktig
        'innere Zeilen auf dem Grundton': 0,
        'innere Zeilen auf der Sekunde': 0,
        'innere Zeilen auf der Terz': 0,
        'innere Zeilen auf der Quinte': 100 * 2 / 3,                  # g', a', g'
        'letzte Zeile auf dem Grundton': 100,
        'Schlusston wie in der Zeile davor': 0,
        'Halbtöne zwischen den Schlusstönen': (2 + 2 + 5) / 3,
        'tiefster Ton (MIDI)': 67,
        'höchster Ton (MIDI)': 76,
        'fallender Wortakzent': 100 * 4 / 5,
        'Gipfel der Zeile auf betonter Silbe': 100 * 3 / 4,           # Him, Vö, ben, hal
        'Töne ohne eigene Silbe': 100 * 1 / 24,
    }
    assert set(found) == set(expected)
    assert len(found) + 2 == sum(map(len, GROUPS.values()))
    wrong = {name: (found[name], value) for name, value in expected.items() if abs(found[name] - value) > 1e-9}
    assert not wrong, wrong
    # Mit Wiederholungszeichen um die ersten beiden Zeilen gleichen sich fünf von sechs gesungenen (1 2 1 2 3 4), und
    # nur die drei Motive der letzten stehen allein
    found = features(read_tune(COUNTED_TUNE, [[0, 12]]), groups=('Typen',), bits=1.25)
    assert found['Bits je Ton'] == 1.25
    assert abs(found['gesungene Zeile mit einer gleichen'] - 100 * 5 / 6) < 1e-9
    assert abs(found['gesungenes Motiv kehrt wieder'] - 100 * 16 / 19) < 1e-9


def test_tune_features_count_extremes():
    """Die Grenzen der drei Extreme, je an einer Zeile, die sie gerade noch
    einhält, und an einer, die sie überschreitet."""
    from melody_features import EXTREMES, Shape
    from melody_notes import Tune, make_slots
    equal, run, wide = EXTREMES
    for line, expected in (((0, 7, 7, 7, 7, 5), set()), ((0, 7, 7, 7, 7, 7), {equal}),
                           ((0, 2, 4, 5, 7, 9, 11, 9), set()), ((0, 2, 4, 5, 7, 9, 11, 12), {run}),
                           ((12, 11, 9, 7, 5, 4, 2, 0), set()), ((-1, 12, 7), set()), ((-2, 12, 7), {wide}),
                           ((7, 7, 7, 7, 12, 14, 0), {wide})):
        slots = make_slots([[(4 * place % 16, 4, line[-1]) for place in range(len(line))]], (4, 4))
        shape = Shape(Tune(slots, line, 'major', (4, 4), 60, ()))
        assert {name for name, count in EXTREMES.items() if count(shape)} == expected, line
    # Über die Zeilengrenze zählt nichts
    slots = make_slots([[(4 * place, 4, 7) for place in range(4)]] * 2, (4, 4))
    assert not any(count(Shape(Tune(slots, (7,) * 8, 'major', (4, 4), 60, ()))) for count in EXTREMES.values())


def test_tune_features_count_oddities():
    """Was COUNTED_TUNE nicht hat: fremde Töne ohne Auflösung, Sprünge an Achteln, einen Gipfel auf zwei Silben."""
    from melody_features import features
    from melody_notes import read_tune
    from syllables import read_row
    # Fis gehört zur melodischen Form von a-Moll, B geht in die Terz: ein Schritt von sechs
    minor = features(read_tune("4/4 A:minor E4 _ _ _ F#4 _ _ _ E4 _ _ _ A4 _ _ _ | "
                               "B-4 _ _ _ G4 _ _ _ A4^ _ _ _ _ _ _ _"))
    assert abs(minor['fremder Ton ohne Halbtonschritt danach'] - 100 / 6) < 1e-9
    assert abs(minor['große Sexte in Moll fällt um einen Ganzton'] - 100 / 6) < 1e-9
    assert {minor[name] for name in minor if name.startswith('selten')} == {None}                       # ohne usage
    # Phrygisch ist es die Sexte der Molltonart auf der Quarte (fis über a, Grundton e); dorisch gehört sie zur Leiter
    for key, count in (('E:phrygian', 100 / 3), ('A:dorian', None)):
        tune = read_tune(f"4/4 {key} G4 _ _ _ F#4 _ _ _ E4 _ _ _ E4^ _ _ _")
        assert features(tune)['große Sexte in Moll fällt um einen Ganzton'] == count, key
    assert abs(minor['Töne außerhalb der Leiter'] - 200 / 7) < 1e-9
    # Die Schritte zu und von den Achteln neben den Schlägen: +7 -3, 0 -5 und in Zeile 2 +5
    eighths = features(read_tune("4/4 C:major C5 _ G5 _ E5 _ _ _ E5 _ E5 _ B4 _ _ _ | C5^ _ _ _ _ _ _ _ "
                                 "C5 _ _ _ C5 _ F5^ _"))
    assert eighths['Sprünge ab einer Quarte an Achteln'] == 100 * 3 / 5
    # Über den Tritonus gehen f g a h, c h a g f e (von h bis f) und h c d e f; c d e f g a, f a h (Terz) und
    # f g a g a h (kehrt um) nicht
    runs = features(read_tune("4/4 C:major F4 _ _ _ G4 _ _ _ A4 _ _ _ B4^ _ _ _ | C5 _ B4 _ A4 _ G4 _ F4 _ E4^ _ "
                              "B4 _ C5 _ | D5 _ E5 _ F5^ _ _ _ C4 _ D4 _ E4 _ F4 _ | G4 _ A4^ _ F4 _ A4 _ B4^ _ _ _ "
                              "F4 _ G4 _ | A4 _ G4 _ A4 _ B4^ _ _ _ _ _ _ _ _ _"))
    assert runs['Zeilen mit einem Lauf über einen Tritonus'] == 100 * 3 / 6
    # Gipfel h c f a h h, Tiefpunkte f e h c f f: Nur die letzte Zeile hat etwas mit der davor gemeinsam
    assert runs['Gipfel oder Tiefpunkt wie in der Zeile davor'] == 100 * 1 / 5
    assert runs['höchster Ton schon in der ersten Zeile'] == runs['tiefster Ton in der letzten Zeile'] == 0
    # Der höchste Ton liegt auf Lie (betont) und auf be; Lie steht leicht, also kein Paar für den Wortakzent
    text = "4/4 C:major C5 _ _ _ E5 _ _ _ E5 _ _ _ D5 _ _ _ | C5^ _ _ _ _ _ _ _"
    shared = features(read_tune(text), rows=[read_row("Komm Lie- be schnell her")])
    assert shared['Gipfel der Zeile auf betonter Silbe'] == 50 and shared['fallender Wortakzent'] is None
    assert features(read_tune(text))['Töne ohne eigene Silbe'] is None


def test_tune_features_rare_in_the_chorales():
    """Selten ist, was die Choräle an vergleichbarer Stelle in weniger als drei Prozent der Fälle tun, bei
    Schrittfolgen in weniger als einem (Usage)."""
    from melody_features import RARE_PAIR, Usage, closing_steps, repetitions, step_pairs
    from melody_notes import read_tune
    tune = read_tune("4/4 A:minor E4 _ _ _ D4 _ _ _ E4^ _ _ _ G4^ _ _ _ | G#4 _ _ _ A4^ _ _ _ _ _ _ _ _ _ _ _")
    fifth, tonic = ((('Schluss', reading), ('Schluss', reading, degree)) for reading, degree in ((1, 7), (1, 0)))
    assert closing_steps(tune) == [(fifth, 2), (tonic, 1)]            # die Zeile aus einem Ton hat keinen
    # Sechs Zeilen aus zwei Vierteln in C-Dur, gewichtet: Schlüsse d c, g c und fis g, dann zwei und ein Schluss c c
    lines = [read_tune(f"4/4 C:major {a} _ _ _ {b}^ _ _ _") for a, b in (("D5", "C5"), ("G4", "C5"), ("G4", "C5"),
                                                                         ("F#4", "G4"))]
    usage, others = Usage(lines, (98, 2, 3, 10)), Usage(lines[2:], (3, 10))
    without, major = usage.without(others), [(('Schluss', 0), ('Schluss', 0, degree)) for degree in (0, 2)]
    # (5 + 2 * 5/113) / (103 + 2) = 4,8 %, ohne die letzten beiden (2 + 2 * 2/100) / (100 + 2) = 2 %
    assert not usage.rare(major[0], 5) and without.rare(major[0], 5)
    # Auf der Sekunde schließt hier nichts: Dort entscheidet der Anteil an allen Schlüssen
    assert not any(usage.rare(major[1], step) for step in (-2, 5, 1)) and without.rare(major[1], 1)
    # c d d e e, dann zwei Achtel: je Ton nach dem ersten, ob er wiederholt, mit Schlag und Dauern
    row = read_tune("4/4 C:major C5 _ _ _ D5 _ _ _ D5 _ _ _ E5 _ E5 _ | E5^ _ _ _ _ _ _ _")
    assert [(contexts[-1], again) for contexts, again in repetitions(row)] == [
        ((False, 'leicht', 4, 4), False), ((False, 'schwer', 4, 4), True), ((False, 'leicht', 4, 2), False),
        ((False, 'dazwischen', 2, 2), True), ((True, 'schwer', 2, 8), True)]
    # Knapp über und knapp unter drei Prozent Wiederholungen; ein Platz, den es nicht gibt, erbt vom Schlag
    steps = [read_tune(f"4/4 C:major C5 _ _ _ {b} _ _ _ G4^ _ _ _") for b in ("C5", "D5")]
    for weight, rare in ((3.2, False), (2.8, True)):
        usage = Usage(steps, (weight, 100 - weight))
        place = False, (False, 'leicht'), (False, 'leicht', 4, 4)
        assert usage.rare(place, True) == rare == usage.rare((*place[:2], (False, 'leicht', 1, 1)), True)
    # c d c c g, dann a h: Richtung und Art der Schritte nach dem davor, und wo c d c zurückkehrt
    steps, returns = step_pairs(read_tune("4/4 C:major C5 _ D5 _ C5 _ _ _ C5 _ _ _ G4^ _ _ _ | "
                                          "A4 _ _ _ B4^ _ _ _ _ _ _ _ _ _ _ _"))
    assert [(contexts[-1][1:], event) for contexts, event in steps] == [
        ((None, False, 'dazwischen', 2, 2), 1), ((1, False, 'leicht', 2, 4), -1), ((-1, False, 'schwer', 4, 4), 0),
        ((0, True, 'leicht', 4, 4), -3), ((None, True, 'leicht', 4, 12), 1)]
    assert [(contexts[-1], back) for contexts, back in returns] == [
        (('Rückkehr', 1, False, 'leicht', 2, 4), True), (('Rückkehr', -1, False, 'schwer', 4, 4), False)]
    assert [len(context) for context in returns[0][0]] == [2, 4, 6] and returns[0][0][1][-1] == 'leicht'
    # Dieselbe Stelle kehrt in 1,2 oder in 0,8 % der Fälle zurück, in den übrigen geht es weiter nach e
    lines = [read_tune(f"4/4 C:major C5 _ D5 _ {b} _ _ _ G4^ _ _ _") for b in ("C5", "E5")]
    for weight, rare in ((1.2, False), (0.8, True)):
        usage = Usage(lines, (weight, 100 - weight))
        assert usage.rare(*returns[0], RARE_PAIR) == rare == usage.rare(*steps[1], RARE_PAIR)
        assert usage.rare(*returns[0]) and not usage.rare(steps[1][0], 1, RARE_PAIR)


def test_tune_features_rare_against_the_corpus():
    """Was die Choräle selten tun, zählt eine Familie nicht an sich selbst."""
    from melody_features import RARE_PAIR, Usage, chorale_usage, closing_steps, repetitions, step_pairs
    from melody_notes import members
    chorales = _tune_corpus()
    usage = chorale_usage()

    def close(reading, degree, step):
        return usage.rare((('Schluss', reading), ('Schluss', reading, degree)), step)

    def again(closing, *place):
        return usage.rare((closing, (closing, place[0]), (closing, *place)), True)
    assert not (close(0, 0, -2) or close(0, 7, 1) or close(1, 0, 1))          # d c und fis g in C-Dur, h c in c-Moll
    assert close(0, 7, 2) and close(1, 0, 2) and close(2, 0, -2)              # f g in C-Dur, b c in c-Moll, d c phrygisch
    # Zwei Achtel auf einem Schlag; Viertel dagegen wiederholen sich, und eine Achtel nimmt den Schlusston vorweg
    assert again(False, 'dazwischen', 2, 2) and again(False, 'leicht', 2, 4)
    assert not (again(False, 'leicht', 4, 4) or again(False, 'schwer', 4, 4) or again(True, 'schwer', 2, 8))

    def turns(before, *place):
        return usage.rare(tuple(('Rückkehr', before, *place[:size]) for size in (0, 2, 4)), True, RARE_PAIR)
    # c d c mit d als Achtel zwischen den Schlägen; c h c gibt es, und beides in Vierteln
    assert turns(1, False, 'leicht', 2, 4) and turns(1, False, 'schwer', 2, 4)
    assert not (turns(-1, False, 'leicht', 2, 4) or turns(1, False, 'leicht', 4, 4) or turns(-1, False, 'leicht', 4, 4))
    for families in ({3}, {5, 80, 200}):
        own, found = set(members(chorales.families[family] for family in families)), chorale_usage(frozenset(families))
        rest = Usage(*zip(*((tune, weight) for number, (tune, weight) in enumerate(zip(chorales.tunes, chorales.weights))
                            if number not in own)))
        steps = [step for tune in chorales.tunes
                 for step in (*closing_steps(tune), *repetitions(tune), *sum(step_pairs(tune), []))]
        assert [found.rare(*step) for step in steps] == [rest.rare(*step) for step in steps]


def test_tune_features_leave_out_what_is_missing():
    """Was eine Melodie nicht hat, fehlt bei ihr und zählt nicht als null."""
    from melody_features import distance, features, summary
    from melody_notes import read_tune
    single = features(read_tune("4/4 G:major G4 _ _ _ A4 _ _ _ G4^ _ _ _ _ _ _ _"))
    for name in ('nach einem Sprung in Gegenrichtung', 'Terz oder Sprung zwischen zwei Zeilen',
                 'Zeile gleicht einer früheren', 'Zeilen ab sieben Tönen mit höchstens drei Höhen',
                 'bekannte Wendungen aus acht Intervallen', 'innere Zeilen auf dem Grundton'):
        assert single[name] is None, name
    assert single['Richtungswechsel'] == 100 and single['Melodien mit einer solchen Zeile'] == 0
    rows = [{'x': value} for value in (1, None, 3, 5, None, 7)]
    average, error, spread = summary(rows, 'x')
    assert average == 4 and abs(error - (20 / 3) ** 0.5 / 2) < 1e-12 and spread == [1, 5, 7]
    assert summary([{'x': None}], 'x') is None and distance([{'x': None}], rows, 'x') is None
    assert abs(distance([{'x': 6}], rows, 'x') - 2 / error) < 1e-12


def test_tune_features_groups_are_disjoint():
    """Kein Kennwert belegt etwas, nach dem schon ausgewählt wird."""
    from melody_features import CHOSEN, CONTROL, GROUPS
    names = [name for group in GROUPS.values() for name in group]
    assert len(names) == len(set(names))
    assert len(CHOSEN) == 23 and len(CONTROL) == 12
    assert {'höchster Ton schon in der ersten Zeile', 'tiefster Ton in der letzten Zeile',
            'Gipfel oder Tiefpunkt wie in der Zeile davor',
            'Zeilen mit einem Lauf über einen Tritonus',
            'fremder Ton ohne Halbtonschritt danach', 'Sprünge ab einer Quarte an Achteln',
            'seltener Schritt in den Schlusston', 'seltene Tonwiederholung',
            'seltene Schrittfolge', 'seltene Rückkehr zum vorletzten Ton',
            'große Sexte in Moll fällt um einen Ganzton',
            'chromatischer Halbton', 'Zeilen ab sieben Tönen mit höchstens drei Höhen'} <= set(CHOSEN)


def test_tune_corpus_and_folds():
    """Eine Familie steht nie auf zwei Seiten der Teilung, und jede wird genau einmal gemessen."""
    from melody_notes import FOLDS, TUNING_FAMILIES, corpus, folds, members
    if not os.path.exists(C.RAW_DATA_FILE):
        raise SkipTest("Datensatz fehlt")
    chorales = corpus()
    assert len(chorales.tunes) == 366 and len(chorales.families) == 201
    assert sum(len(tune.pitches) for tune in chorales.tunes) == 18403
    assert abs(sum(chorales.weights) - 201) < 1e-9
    parts = folds(chorales.families)
    assert len(parts) == FOLDS and sorted(chorale for test, _, _ in parts for chorale in members(test)) == \
        list(range(366))
    for test, tuning, train in parts:
        sides = [{chorales.family_of[chorale] for chorale in members(side)} for side in (test, tuning, train)]
        assert len(sides[1]) == TUNING_FAMILIES and sum(map(len, sides)) == 201 == len(set.union(*sides))


def test_tune_own_keys_by_hand():
    """Der Modus folgt aus der Terz und dem Ton, der ihn ausmacht. Wer auf der erhöhten Terz schließt, die er sonst
    nicht hat, behält die Tonart des Verzeichnisses; Fassungen einer Melodie bekommen eine gemeinsame."""
    from melody_keys import in_own_keys, raises_the_third, scale_mode
    from melody_notes import Tune, make_slots

    def tune(pitches, mode='major', tonic=60):
        slots = make_slots([[(4 * number, 4, pitches[-1]) for number in range(len(pitches))]], (4, 4))
        return Tune(slots, tuple(pitches), mode, (4, 4), tonic)

    for pitches, mode in (((0, 4, 5, 7, 9, 11, 12, 0), 'major'), ((0, 4, 5, 7, 9, 10, 12, 0), 'mixolydian'),
                          ((0, 3, 5, 7, 8, 7, 3, 0), 'minor'), ((0, 3, 5, 7, 9, 7, 3, 0), 'dorian'),
                          ((0, 1, 3, 5, 7, 8, 1, 0), 'phrygian')):
        assert scale_mode([tune(pitches)]) == mode, (pitches, scale_mode([tune(pitches)]))
        assert scale_mode([tune([pitch + 5 for pitch in pitches])]) == mode
    on_the_third = tune((7, 5, 4, 0, 2, 5, 4))              # phrygisch auf e, im Verzeichnis C-Dur
    raised = tune((7, 5, 3, 0, 2, 5, 4), 'minor')           # e statt es nur im Schluss
    plain = tune((0, 2, 4, 5, 4, 2, 0))
    assert [raises_the_third(one) for one in (on_the_third, raised, plain)] == [False, True, False]
    turned, kept, same = in_own_keys((on_the_third, raised, plain), ((0,), (1,), (2,)))
    assert kept is raised and same is plain
    assert (turned.mode, turned.tonic, turned.pitches) == ('phrygian', 64, (3, 1, 0, -4, -2, 1, 0))
    assert [slot.end for slot in turned.slots] == [0] * 7
    versions = tune((0, 3, 5, 7, 9, 7, 3, 0), 'minor'), tune((0, 3, 5, 7, 9, 7, 2, 0), 'dorian')
    assert {one.mode for one in in_own_keys(versions, ((0, 1),))} == {'dorian'}


def test_tune_own_keys_of_the_chorales():
    """Keine Familie hat zwei Tonarten, und bis auf drei Melodien mit erhöhter Terz am Schluss ist der Schlusston der
    Grundton. Alle übrigen Choräle bleiben, wie sie sind, und die Töne klingen dieselben."""
    from melody_notes import corpus
    _tune_corpus()
    before, after = corpus(), corpus(own_keys=True)
    changed = [number for number, (a, b) in enumerate(zip(before.tunes, after.tunes)) if a != b]
    assert changed == [2, 13, 69, 75, 77, 92, 175, 240, 248, 249]
    assert (before.families, before.weights) == (after.families, after.weights)
    for a, b in zip(before.tunes, after.tunes):
        assert [a.tonic + pitch for pitch in a.pitches] == [b.tonic + pitch for pitch in b.pitches]
    assert sum(len({before.tunes[number].mode for number in family}) > 1 for family in before.families) == 2
    assert all(len({after.tunes[number].mode for number in family}) == 1 for family in after.families)
    off_tonic = [number for number, tune in enumerate(after.tunes) if tune.pitches[-1] % 12]
    assert off_tonic == [153, 154, 296]
    passion, easter = (next(family for family in after.families if number in family) for number in (271, 13))
    assert len(passion) == 9 and {after.tunes[number].mode for number in passion} == {'phrygian'}
    assert easter == (13, 175, 248, 342) and {after.tunes[number].mode for number in easter} == {'dorian'}


def test_tune_comparison_tool():
    """Das Werkzeug liest Dateien und stellt sie neben die Choräle; die Zahlen der Choräle sind die des Auftrags."""
    import melody_features
    if not os.path.exists(C.RAW_DATA_FILE):
        raise SkipTest("Datensatz fehlt")
    reference = melody_features.chorale_features()
    assert len(reference) == 201
    for name, average, error in (('Umfang in Halbtönen', 11.73, 0.17), ('Sekundschritte', 73.58, 0.77),
                                 ('Terz oder Sprung in den Schlusston', 6.57, 0.87), ('Richtungswechsel', 28.92, 0.69),
                                 ('höchster Ton nur in einer Zeile', 47.76, 3.53),
                                 ('Zeile gleicht einer früheren', 10.44, 1.15)):
        found = melody_features.summary(reference, name)
        assert (round(found[0], 2), round(found[1], 2)) == (average, error), (name, found)
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, 'melodie.txt')
        with open(path, 'w', encoding='utf-8') as file:
            file.write(COUNTED_TUNE)
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            melody_features.main([path, path])
        text = said.getvalue()
        assert text.startswith("2 Melodien neben 201 vorhandenen")
        line = next(line for line in text.splitlines() if 'Anfang auf Grundton' in line)
        assert '96.02' in line and '100.00' in line and '+2.9 !' in line      # (100 - 96,02) / 1,38
        with open(path, 'w', encoding='utf-8') as file:
            file.write(COUNTED_TUNE.replace('C:major ', ''))
        try:
            melody_features.main([path])
            raise AssertionError("ohne Tonart gibt es keine Kennwerte")
        except SystemExit as error:
            assert 'Tonart fehlt' in str(error)


# ====== Melodien erfinden: Netze, Bauplan, Auswahl, Sammlungen ======

def _tune_corpus():
    from melody_notes import corpus
    if not os.path.exists(C.RAW_DATA_FILE):
        raise SkipTest("Datensatz fehlt")
    return corpus()


def _tune_model():
    from melody_model import has_model, load_model
    _tune_corpus()
    if not has_model():
        raise SkipTest(f"{C.MELODY_MODEL_DIR} fehlt")
    return load_model()[0]


def test_tune_dice_are_the_same_everywhere():
    """Der Zufallsstrom hängt nicht an der Version von NumPy: Diese Zahlen gelten auf jedem Rechner."""
    import numpy as np
    from melody_model import Dice
    assert Dice(0).random(3).tolist() == [0.6369616873214543, 0.2697867137638703, 0.04097352393619469]
    assert Dice(2, 5).random(2).tolist() == [0.8205848747771507, 0.6775301140781638]
    p = np.array([0, 0.3, 0, 0.7 - 1e-12, 0, 0])            # Summe knapp unter 1, Unmögliches an beiden Enden
    drawn = Dice(1).draw(np.tile(p, (20000, 1)))
    assert set(drawn.tolist()) == {1, 3} and abs((drawn == 1).mean() - 0.3) < 0.01
    assert Dice(7).choice('abc', [0, 1, 0]) == 'b' and Dice(7).pick([0, 0, 1]) == 2


def _tune_networks(count):
    """Untrainierte Netze des Melodiemodells; auch die Tabellen, die bei null beginnen, haben Werte."""
    import torch
    from melody_model import Encoder
    from train_melody_model import make_network
    torch.manual_seed(0)
    networks = [make_network(Encoder.for_corpus()).eval() for _ in range(count)]
    with torch.no_grad():
        for network in networks:
            for layer in (*network.ahead, *network.along):
                layer.distance.weight.normal_(0, 0.3)
                layer.relation.weight.normal_(0, 0.3)
    return networks


def test_tune_networks_equal_torch():
    """Die Netze in NumPy (melody_model.Networks) rechnen dasselbe wie die in torch, an denen trainiert wird."""
    import numpy as np
    import torch
    from melody_model import START, Encoder, Networks
    from train_melody_model import examples, network_arrays
    tune, encoder, parts = _tune_corpus().tunes[5], Encoder.for_corpus(), _tune_networks(2)
    inputs, _, weights = examples(encoder, [tune], [0.5])[0]
    assert weights.tolist() == [0.5 * (slot.left > 0) for slot in tune.slots]
    networks, past = Networks(network_arrays(parts), encoder), (START, START) + tune.pitches
    with torch.no_grad():
        logs = [torch.log_softmax(network.double()(torch.from_numpy(inputs)[None])[0], -1).numpy() for network in parts]
    state = networks.start(tune.slots, tune.mode, tune.meter, 2)        # zwei Verläufe, der zweite weicht ab
    for number in range(len(tune.slots)):
        b, a = (np.array([pitch, START if pitch == START else encoder.low]) for pitch in past[number:number + 2])
        found = networks.step(state, a, b)
        assert abs(found[0] - (logs[0][number] + logs[1][number]) / 2).max() < 1e-12
        assert number == 0 or abs(found[1] - found[0]).max() > 1e-6


def test_tune_networks_see_the_frame_but_no_later_pitch():
    """Eine Vorhersage hängt vom ganzen Gerüst ab, aber von keiner Höhe ab dem gefragten Ton, und nicht davon, wie
    weit ein Stapel aufgefüllt ist."""
    import dataclasses
    import torch
    from melody_model import Encoder
    from train_melody_model import examples, stacked
    tunes, encoder, (network,) = _tune_corpus().tunes, Encoder.for_corpus(), _tune_networks(1)
    short, long = sorted(tunes[:12], key=lambda tune: len(tune.slots))[::11]
    changed, last = 20, len(short.slots) - 1
    later = dataclasses.replace(short, pitches=tuple(
        pitch + 1 if number >= changed and slot.left else pitch
        for number, (pitch, slot) in enumerate(zip(short.pitches, short.slots))))
    longer = dataclasses.replace(short, slots=(*short.slots[:last], dataclasses.replace(
        short.slots[last], length=short.slots[last].length + 4)))
    with torch.no_grad():
        plain, pitches, frame, padded = (network(stacked(examples(encoder, group, [1.0] * len(group)))[0])[0]
                                         for group in ([short], [later], [longer], [short, long]))
    first = [number for number in range(last + 1) if not torch.allclose(plain[number], pitches[number], atol=1e-5)][0]
    assert first == changed + 1, first
    assert not torch.allclose(plain[0], frame[0], atol=1e-5)
    assert torch.allclose(plain, padded[:last + 1], atol=1e-4) and len(padded) == len(long.slots)


def test_tune_training_stays_on_one_device():
    """Netz, Stapel und Optimierer liegen beim Training auf demselben Gerät. Geprüft ohne Grafikkarte: Das Gerät
    „meta" rechnet nur Formen, und ein Aufpasser sieht jede Operation an."""
    import torch
    from torch.utils._python_dispatch import TorchDispatchMode
    from torch.utils._pytree import tree_leaves
    from melody_model import Encoder
    from train_melody_model import descend, examples, make_network, parted
    seen = set()

    class Watch(TorchDispatchMode):
        def __torch_dispatch__(self, operation, types, args=(), kwargs=None):
            places = {leaf.device.type for leaf in tree_leaves((args, kwargs)) if isinstance(leaf, torch.Tensor)}
            moves = operation.overloadpacket.__name__ in ('_to_copy', 'copy_')
            assert len(places) < 2 or moves, f"{operation} mischt {places}"
            seen.update(places)
            return operation(*args, **(kwargs or {}))
    encoder, tunes = Encoder.for_corpus(), _tune_corpus().tunes[:4]
    network = make_network(encoder).to('meta')
    optimizer = torch.optim.AdamW(network.parameters())
    with Watch():
        descend(network, optimizer, parted(examples(encoder, tunes, [1.0] * len(tunes))))
    assert 'meta' in seen


def test_tune_training_in_parts_keeps_the_gradient():
    """Ein Stapel, in Teilen aus ähnlich langen Melodien gerechnet, gibt denselben Gradienten wie am Stück."""
    import torch
    import train_melody_model as T
    from melody_model import Encoder
    chorales, encoder, (network,) = _tune_corpus(), Encoder.for_corpus(), _tune_networks(1)
    rows, found = T.examples(encoder, chorales.tunes[:30], [0.3 + number % 3 for number in range(30)]), []
    parts = T.parted(rows)
    assert len(parts) == 3 or T.device().type == 'cuda'
    assert abs(sum(share for _, share in parts) - 1) < 1e-6
    for batches in ([(T.stacked(rows), 1.0)], parts):
        network.zero_grad()
        for batch, share in batches:
            (share * T.loss(network, batch)).backward()
        found.append(torch.cat([parameter.grad.flatten() for parameter in network.parameters()]))
    assert abs(found[0] - found[1]).max() < 1e-6 < abs(found[0]).max()


def test_tune_training_sets_every_dropout():
    """Vortraining und Feinabstimmung dünnen verschieden stark aus, und keine Stelle des Netzes bleibt dabei
    vergessen."""
    import random
    from unittest import mock
    from torch import nn
    import train_melody_model as T
    from melody_model import Encoder
    (network,), seen, descend = _tune_networks(1), [], T.descend

    def found():
        inside = {part.dropout if isinstance(part, nn.MultiheadAttention) else part.p for part in network.modules()
                  if isinstance(part, (nn.Dropout, nn.MultiheadAttention)) and part is not network.drop}
        return network.drop.p, inside

    def watched(*args):
        seen.append(found())
        descend(*args)
    assert found() == (T.DROPOUT, {T.LAYER_DROPOUT})
    songs = T.examples(Encoder.for_corpus(), _tune_corpus().tunes[:2], [1.0] * 2)
    with mock.patch.multiple(T, FOLK_EPOCHS=1, FOLK_DROPOUT=0.2, FOLK_LAYER_DROPOUT=0.3, descend=watched):
        T.pretrain(network, songs, random.Random(0))
    assert seen == [(0.2, {0.3})] and found() == (T.DROPOUT, {T.LAYER_DROPOUT})


def test_tune_training_learns_and_hands_over_its_weights():
    """Ein kurzes Training senkt den Fehler auf seinen Melodien, und das Modell in NumPy rechnet danach mit den
    gelernten Gewichten."""
    from unittest import mock
    import numpy as np
    import torch
    import train_melody_model as T
    from melody_model import START, Encoder, Networks
    chorales, encoder = _tune_corpus(), Encoder.for_corpus()
    rows = T.examples(encoder, chorales.tunes[:12], [1.0] * 12)
    with mock.patch.multiple(T, FOLK_EPOCHS=2, FOLK_BATCH=4):
        (first, _), (network, epochs) = (T.train_network(encoder, rows, epochs=count, seed=3, songs=songs)
                                         for count, songs in ((0, None), (4, rows)))
    with torch.no_grad():
        before, after = (float(T.loss(net, T.stacked(rows))) for net in (first, network))
    assert epochs == 4 and after < 0.8 * before, (before, after)
    tune, networks = chorales.tunes[3], Networks(T.network_arrays([network]), encoder)
    state, past, nats, count = networks.start(tune.slots, tune.mode, tune.meter, 1), (START, START) + tune.pitches, 0, 0
    for number, slot in enumerate(tune.slots):
        logs = networks.step(state, *(np.array([past[number + back]]) for back in (1, 0)))
        if slot.left:
            nats, count = nats - logs[0, tune.pitches[number] - encoder.low], count + 1
    with torch.no_grad():
        assert abs(nats / count - float(T.loss(network, T.stacked(rows[3:4])))) < 1e-5


def test_tune_guard_bars_what_the_features_flag():
    """Der Wächter sperrt auf dem Weg eines Chorals genau dann einen Ton, wenn
    der Choral ein Extrem oder eine Seltenheit hat. Choräle mit Zeilen, die eine
    frühere wiederholen, zieht das Modell nicht Ton für Ton; sie zählen nicht."""
    import numpy as np

    from melody_features import EXTREMES, RARITIES, chorale_usage, features
    from melody_guard import Guard, Shunned
    from melody_model import pitch_range
    from melody_notes import corpus
    from melody_plan import borrowed_plan
    for shunned, names in ((Shunned(extremes=True), EXTREMES), (Shunned(rarities=True), RARITIES)):
        seen = collections.Counter()
        for number, tune in enumerate(corpus().tunes):
            plan = borrowed_plan(number)
            if plan.copied:
                continue
            guard, barred = Guard(plan, shunned, pitch_range(), chorale_usage()), False
            guard.start(1)
            for place, (slot, pitch) in enumerate(zip(plan.slots, tune.pitches)):
                if slot.left:
                    barred |= bool(guard.barred(place)[:, 0, pitch - guard.pitches[0]].any())
                guard.add(place, np.array([pitch]))
            row = features(tune, groups=('Auswahl', 'Extreme'), usage=chorale_usage())
            seen[any(row[name] for name in names), barred] += 1
        assert not seen[True, False] and not seen[False, True], (names, seen)
        assert seen[True, True] >= 10 and seen[False, False] >= 60, (names, seen)


def _guarded_line(end, count, **shunned):
    """Ein Wächter für eine Zeile aus vier Tönen auf den Höhen 0 bis 5, die auf 0 beginnt und auf `end` schließt."""
    import numpy as np
    from melody_guard import Guard, Shunned
    from melody_plan import make_plan
    plan = make_plan([[(0, 4), (4, 4), (8, 4), (12, 4)]], [end], 0, [0], 'major', (4, 4), 60, (), (0, 0))
    guard = Guard(plan, Shunned(**shunned), np.arange(6), None)
    guard.start(count)
    guard.add(0, np.zeros(count, int))
    return guard


def test_tune_guard_weighs_what_it_bars():
    """Mit den Gewichten des Wächters sind die Kandidaten eine Stichprobe aus
    der Verteilung des Modells, bedingt darauf, dass nichts Gesperrtes vorkommt,
    auch wenn unterwegs gute Verläufe die schlechten ersetzen. Nachgerechnet an
    einem Modell, das jede Höhe unabhängig zieht: Alle Verläufe sind abzählbar."""
    import itertools
    from unittest import mock

    import numpy as np

    from melody_model import Dice
    share, count = np.array([0.3, 0.1, 0.1, 0.1, 0.1, 0.3]), 40000
    cases = [   # auf den dritten und den vierten Ton keine Terz aufwärts
             (4, {'leaps': (False, False, True, True)}, lambda a, b: b - a < 3 and 4 - b < 3),
                # der dritte Ton allein am höchsten; das eine oder das andere Vorkommen eines Worts
             (2, {'peaks': ((((2,), (0, 1, 3)),),)}, lambda a, b: b > max(0, a, 2)),
             (2, {'peaks': ((((2,), (0, 1, 3)), ((1,), (0, 2, 3))),)}, lambda a, b: a != b and max(a, b) > 2),
                # ein Wort auf zwei Tönen: Einer davon liegt am höchsten
             (2, {'peaks': ((((1, 2), (0, 3)),),)}, lambda a, b: max(a, b) > 2)]
    for (end, shunned, allowed), surviving in itertools.product(cases, (0, 1)):
        exact = {(a, b): share[a] * share[b] for a, b in itertools.product(range(6), repeat=2) if allowed(a, b)}
        guard, dice, drawn = _guarded_line(end, count, **shunned), Dice(5), np.zeros((count, 0), int)
        with mock.patch('melody_guard.SURVIVING', surviving):
            for place in (1, 2):
                chosen = dice.draw(guard.choose(place, np.tile(share, (count, 1))))
                guard.add(place, chosen)
                drawn, order = np.column_stack([drawn, chosen]), guard.renewed(dice)
                assert (order is None) == (surviving == 0) or not np.ptp(guard.log_weights)
                drawn = drawn if order is None else drawn[order]
        weights, found = np.exp(guard.log_weights), collections.Counter()
        for pair, weight in zip(map(tuple, drawn.tolist()), weights.tolist()):
            found[pair] += weight / weights.sum()
        assert {pair for pair, weight in found.items() if weight} == set(exact), (shunned, surviving)
        assert all(abs(found[pair] - p / sum(exact.values())) < 0.012 for pair, p in exact.items()), (shunned, surviving)
        # Das mittlere Gewicht ist die Wahrscheinlichkeit, dass das Modell von sich aus nichts Gesperrtes zieht
        assert abs(weights.mean() - sum(exact.values())) < 0.01, (shunned, surviving)


def test_tune_guard_gives_in_before_nothing_is_left():
    """Eine Forderung, mit der kein Verlauf weiterkäme, gilt an diesem Ton
    nicht. Kommt nur einer nicht weiter, zählt er nicht mehr. Ein Gipfel, für
    den zu wenige übrig blieben, ist aufgegeben."""
    import numpy as np
    from melody_guard import LEAST
    guard = _guarded_line(4, 2, leaps=(False, False, True, True))
    guard.add(1, np.array([0, 1]))
    p = np.array([[0, 0, 0, 0.5, 0.5, 0]] * 2)
    assert guard.choose(2, p).tolist() == [[0, 0, 0, 0.5, 0.5, 0], [0, 0, 0, 1, 0, 0]]
    assert np.isneginf(guard.log_weights[0]) and guard.log_weights[1] == np.log(0.5)
    guard = _guarded_line(4, 2, leaps=(False, False, True, True))
    guard.add(1, np.zeros(2, int))
    assert guard.choose(2, p).tolist() == p.tolist() and not guard.log_weights.any()
    for good in (LEAST + 1, LEAST - 1):     # so viele Verläufe können den Gipfel noch erreichen
        guard = _guarded_line(2, 40, peaks=((((2,), (0, 1, 3)),),))
        guard.choose(1, np.full((40, 6), 1 / 6))
        guard.add(1, np.where(np.arange(40) < good, 3, 4))
        chosen = guard.choose(2, np.array([[0, 0, 0, 0, 1.0, 0]] * 40))
        assert len(guard.peaks) == (good > LEAST) and chosen.tolist() == [[0, 0, 0, 0, 1, 0]] * 40
        assert np.isfinite(guard.log_weights).sum() == (good if good > LEAST else 40)


def test_tune_weights_fit_the_targets():
    """fit_weights trifft die verlangten Erwartungswerte, bei der Mischung wie bei der Auswahl."""
    import numpy as np
    from melody_features import CHOSEN
    from melody_model import fit_weights, mixed
    from melody_selection import Selection, fit_selection
    rng = np.random.default_rng(0)
    values = rng.normal(size=(200, 2, 30))
    target = rng.normal(0.2, 0.1, size=(200, 2))
    p = mixed(values, fit_weights(values, target, np.ones(200), np.zeros(2), ridge=0))
    assert abs(np.einsum('tr,tvr->v', p, values) / 200 - target.mean(0)).max() < 1e-9
    values = rng.normal(5, 2, size=(120, len(CHOSEN), 40))
    target = rng.normal(5.5, 2, size=(300, len(CHOSEN)))
    selection = fit_selection(values, target)
    again = Selection.from_info({'selection': selection.info()})
    for chosen in (selection, again):
        reached = np.mean([rows @ chosen.probabilities(rows) for rows in values], 0)
        assert abs(reached - target.mean(0)).max() < 0.01, reached - target.mean(0)


def test_tune_measurement_leaves_out_what_the_check_rejects():
    """Die Messung zeigt, was compose.py ausgibt: Melodien mit einem Sprung, den kein Choral macht, fehlen."""
    import numpy as np
    import melody_selection
    from melody_features import CHOSEN
    from melody_notes import foreign_steps

    class Model:
        """Zieht abwechselnd die Tonleiter und dieselbe Melodie mit einer Duodezime am Anfang."""
        def draw(self, plan, count, dice):
            nonlocal frame
            frame, row = plan, [slot.index % 2 * 2 for slot in plan.slots]
            return np.array([row, [row[0], row[0] + 19, *row[2:]]] * (count // 2))

        def bits(self, tune):
            return np.ones(len(tune.pitches))

    frame, info = None, {'selection': {name: [0, 0, 1] for name in CHOSEN}}
    before = melody_selection.load_model, melody_selection.DRAWN
    melody_selection.load_model, melody_selection.DRAWN = lambda *_: (Model(), info), 60
    try:
        rows, p = melody_selection.measured(0, None, None, 'typisch')
    finally:
        melody_selection.load_model, melody_selection.DRAWN = before
    plain, leaping = map(frame.tune, Model().draw(frame, 2, None))
    assert foreign_steps(plain) == [] and foreign_steps(leaping) == [-19, 19]
    assert abs(p - 1 / melody_selection.CANDIDATES).max() < 1e-12
    assert 10 < len(rows) < 50 and {row['Umfang in Halbtönen'] for row in rows} == {2}


def test_tune_index_by_hand():
    """Der Index eines Typs ist die Summe seiner Kennwerte in Streuungen der Choräle, selbst wieder in Streuungen der
    Choräle: Bei ihnen hat er das Mittel null und die Streuung eins."""
    from melody_selection import Index
    rows = [{'a': 1, 'b': 10, 'c': 5}, {'a': 3, 'b': 30, 'c': 5}, {'a': 2, 'b': None, 'c': 7}]
    index = Index.of((('a', 1), ('b', -1)), rows)
    # a: Mittel 2, Streuung Wurzel aus 2/3; b: Mittel 20, Streuung 10. Die Summen sind -1,2247 + 1, 1,2247 - 1 und 0
    # (der fehlende Wert zählt wie das Mittel), ihre Streuung ist also 0,2247 mal Wurzel aus 2/3
    assert [round(index(row), 6) for row in rows] == [round(way * 1.5 ** 0.5, 6) for way in (-1, 1, 0)]
    assert index({'a': 2, 'b': 20}) == 0 and index({'a': 2, 'b': 10}) > 0 > index({'a': 1, 'b': 20})


def test_tune_index_weights_move_only_the_index():
    """Mit den Gewichten eines Typs liegt sein Index im Mittel um die verlangte Strenge über den Chorälen, und jeder
    andere Kennwert bleibt, wo er mit den Gewichten aller Typen lag."""
    import numpy as np

    from melody_selection import INDEX, Selection, fit_index, index_selection
    rng = np.random.default_rng(1)
    base, names = Selection([0.4, -0.2], [1, 0], [2, 1], ['a', 'c']), ['a', 'b', INDEX]
    a, b, c = rng.normal(size=(3, 150, 60))
    values = np.stack([a, b, 0.5 * a - 0.3 * b + rng.normal(size=(150, 60))], axis=1)
    p = np.array([base.probabilities(np.stack([one, three])) for one, three in zip(a, c)])
    weights, middle, spread = fit_index(p, values, 0.7)
    selection = index_selection(base, names, weights, middle, spread, None)
    assert selection.names == ('a', 'c', 'b', INDEX)
    shares = [selection.probabilities(np.stack([one[0], three, one[1], one[2]])) for one, three in zip(values, c)]
    before, after = (np.einsum('tr,tvr->v', np.array(share), values) / len(p) for share in (p, shares))
    assert abs(after - [*before[:2], 0.7]).max() < 1e-3 < abs(before[2] - 0.7), (before, after)


def test_tune_drawing_counts_bits():
    """Beim Ziehen fallen die Bits jeder Melodie ab, so wie das Modell sie einer fertigen Melodie zuschreibt, auch wenn
    ein Wächter Höhen sperrt. An den Melodien ändert das Zählen nichts."""
    import numpy as np

    from melody_features import chorale_usage
    from melody_guard import Guard, Shunned
    from melody_model import Dice
    from melody_plan import composed_plan, plan_book
    model = _tune_model()
    plan = composed_plan(plan_book(), 7, 'minor', Dice(3))
    for guarded in (False, True):
        guard, bits = [guarded and Guard(plan, Shunned(True, True), model.pitches, chorale_usage())
                       for _ in range(2)], np.zeros(8)
        drawn = model.draw(plan, 8, Dice(4), guard[0] or None, bits)
        assert (drawn == model.draw(plan, 8, Dice(4), guard[1] or None)).all()
        assert np.allclose(bits, [model.bits(plan.tune(row)).sum() for row in drawn])


def test_tune_forms_with_returning_lines():
    """Der Zug zu wiederkehrenden Zeilen macht solche Formen häufiger; ohne ihn bleibt jeder Bauplan, wie er war."""
    import statistics

    from melody_model import Dice
    from melody_plan import Form, composed_plan, plan_book, returning
    form = Form(0, (4, 4), ((0, 4),) * 4, (0, 1, 2, 3), (0, 1, 2, 1), ((0, 1),))
    assert returning(form) == 5 / 6          # gesungen 0 1 0 1 2 1: nur die 2 steht allein
    _tune_corpus()
    book, shares = plan_book(), []
    for pull in (0.0, 3.0):
        plans = [composed_plan(book, 0, 'major', Dice(5, number), pull=pull) for number in range(150)]
        shares.append(statistics.mean(returning(book.forms[plan.origins[0]]) for plan in plans))
    assert composed_plan(book, 0, 'major', Dice(5, 7), pull=0.0) == composed_plan(book, 0, 'major', Dice(5, 7))
    assert shares[1] > shares[0] + 0.1, shares


def test_tune_types_without_switches_are_typical():
    """Sind alle Schalter in config.py aus, gibt jeder Typ Ton für Ton die Melodien von „typisch“, auch zu einem
    Gedicht mit Lesart. Mit ihnen gibt „herausragend“ andere."""
    from unittest import mock

    from melody_types import TYPES, Rules, rules
    from poem_readings import reading_of
    switches = {name: False for name in vars(C) if name.startswith('MELODY_') and getattr(C, name) is True}
    assert len(switches) == 9 and rules('typisch') == Rules() != rules(C.MELODY_TYPE)
    poem = 'Gute Nacht', _poem('Gute Nacht')
    reading = reading_of('examples/gedichte/winterreise.txt', poem[0])
    calls = [(('G:major',), {}), (('D:dorian',), {}), (('D:minor',), {'poem': poem, 'reading': reading})]

    def tune(compose, args, more, kind):
        return compose.invent(compose.read_wishes(*args, **more, kind=kind), 11).tune
    with _few_candidates(16) as compose:
        wanted = [tune(compose, *call, 'typisch') for call in calls]
        assert wanted != [tune(compose, *call, 'herausragend') for call in calls]
        with mock.patch.multiple(C, **switches):
            for kind in TYPES:
                assert [tune(compose, *call, kind) for call in calls] == wanted, kind


def test_tune_type_weights_belong_to_model_and_switches():
    """Ein Typ mit Index braucht Gewichte, die für dieses Modell und den Stand der Schalter bestimmt sind."""
    import json
    import shutil
    from pathlib import Path
    from unittest import mock

    from melody_input import MelodyError
    from melody_model import load_model
    from melody_selection import INDEX, TYPES_FILE, indexed_types, type_selection
    _tune_model()
    info = load_model()[1]
    assert indexed_types() == ['eingaengig', 'schlicht', 'ausdrucksvoll']
    for kind in indexed_types():
        selection = type_selection(kind, info)
        assert selection.names[-1] == INDEX and selection.weights[-1] > 0
    # Für die Gerüste zu Gedichten und die Lesarten gelten dieselben Gewichte
    with mock.patch.multiple(C, MELODY_READINGS=False, MELODY_END_SYLLABLES=False, MELODY_OWN_FRAMES=False):
        type_selection('schlicht', info)

    def refused(directory=None):
        try:
            type_selection('schlicht', info, directory)
        except MelodyError as error:
            return '--calibrate-types' in str(error)
    with mock.patch.object(C, 'MELODY_DROP_EXTREMES', False):
        assert refused()
    with tempfile.TemporaryDirectory() as tmp:
        assert type_selection('herausragend', info, tmp).index is None
        for name in ('model.json', TYPES_FILE):
            shutil.copy(Path(C.MELODY_MODEL_DIR) / name, tmp)
        assert not refused(tmp)
        path = Path(tmp) / 'model.json'
        path.write_text(json.dumps(info, indent=2), encoding='utf-8')       # dieselben Zahlen, eine andere Datei
        assert refused(tmp)
        (Path(tmp) / TYPES_FILE).unlink()
        assert refused(tmp)


def test_tune_batches_until_enough_count():
    """Sind zu wenige verschiedene Kandidaten wirksam, kommen neue dazu, höchstens BATCHES Mal."""
    from unittest import mock

    import numpy as np

    import melody_selection
    from melody_model import Dice
    from melody_types import Rules
    assert melody_selection.different(np.array([0.25] * 4), [(1, 2), (1, 2), (1, 3), (1, 3)]) == 2
    sizes = iter([(20, 5), (24, 24), (2, 1), (2, 1), (2, 1), (2, 1)])     # (Kandidaten, verschiedene)

    def drawn(*_):
        count, kinds = next(sizes)
        number = next(numbers)
        return (np.column_stack([np.full(count, number), np.arange(count) % kinds]), [{'a': 0.0}] * count,
                np.zeros(count), np.zeros((1, count), bool))
    selection = melody_selection.Selection([0.0], [0.0], [1.0], ['a'])
    for expected in (20 + 24, melody_selection.BATCHES * 2):
        numbers = iter(range(9))
        with mock.patch.object(melody_selection, 'candidates_on', drawn):
            found, rows, p = melody_selection.weighed(None, selection, None, Dice(0), Rules())
        assert len(found) == len(rows) == len(p) == expected and abs(p.sum() - 1) < 1e-12


def test_tune_fixed_notes_wide_and_close():
    """`reach` zieht die Anfangs- und Schlusstöne weiter auseinander oder enger zusammen; ohne ihn kostet die Wahl
    keine Zufallszahl mehr als vorher."""
    import statistics

    from melody_model import Dice
    from melody_plan import composed_plan, plan_book
    _tune_corpus()
    book, spans = plan_book(), []
    for reach in (-1 / 3, 0.0, 1 / 3):
        plans = [composed_plan(book, 2, 'minor', Dice(6, number), reach=reach) for number in range(60)]
        fixed = [[plan.start, *(slot.end for slot in plan.slots if not slot.left)] for plan in plans]
        spans.append(statistics.mean(max(row) - min(row) for row in fixed))
    assert spans[0] + 1 < spans[1] < spans[2] - 1, spans
    dice = Dice(6, 1), Dice(6, 1)
    assert composed_plan(book, 2, 'minor', dice[0]) == composed_plan(book, 2, 'minor', dice[1], reach=0.0)
    assert dice[0].random(1) == dice[1].random(1)


def test_tune_mixture_ignores_held_out_chorales():
    """Die Mischung einer Teilung sieht ihre Testfamilien nicht, auch wenn deren Belege mit übergeben werden."""
    import numpy as np
    from melody_model import TERMS, VOICES
    from train_melody_model import fit_mixture
    chorales, rng = _tune_corpus(), np.random.default_rng(0)
    evidence = {number: rng.normal(size=(len(chorales.tunes[number].pitches), len(VOICES) + len(TERMS), 48))
                for number in (3, 8, 11)}
    first = fit_mixture(evidence, held_out=[8])
    evidence[8] = 5 * evidence[8]
    assert np.array_equal(first, fit_mixture(evidence, held_out=[8]))
    assert not np.allclose(first, fit_mixture(evidence))


def test_tune_training_keeps_families_apart():
    """Woran die Netze einer Teilung lernen, ist mit keiner ihrer Test- und Abstimmungsfamilien verwandt: nicht
    die Choräle und nicht die Volks- und Kirchenlieder."""
    import folk_songs
    import train_melody_model as train
    from hymns import tunes
    from melody_model import Encoder
    from melody_notes import folds, members
    from melody_plan import borrowed_plan
    chorales, encoder = _tune_corpus(), Encoder.for_corpus()
    seen = []

    def lessons(_, related, corpus, numbers, held_out=()):
        seen.append((set(numbers), set(held_out)))
        raise StopIteration
    original, train.lessons = train.lessons, lessons
    try:
        for fold in range(5):
            with contextlib.suppress(StopIteration):
                train.fold_network(fold, 0, {})
    finally:
        train.lessons = original
    for (learned, held_out), (test, tuning, _) in zip(seen, folds(chorales.families)):
        assert held_out == set(members(test + tuning))
        assert learned | held_out == set(range(366)) and not learned & held_out
        assert not {chorales.family_of[number] for number in learned} & {chorales.family_of[n] for n in held_out}
    # Verwandte eines Lieds: der Choral, dem es gleicht, auch in anderer Tonart
    number = 17
    plan = borrowed_plan(number, tonic=chorales.tunes[number].tonic + 3)
    assert number in folk_songs.relatives(plan.tune(chorales.tunes[number].pitches))
    held_out, few = members(folds(chorales.families)[0][0]), members(folds(chorales.families)[0][2])[:3]
    kept = [index for index in range(len(tunes())) if index not in held_out]
    assert 100 < len(kept) < len(tunes())
    original, folk_songs.songs = folk_songs.songs, tunes            # dieselben Lieder in beiden Sammlungen
    try:
        related = [[index] for index in range(len(tunes()))]        # Lied Nr. i ähnele Choral Nr. i
        songs, rows = train.lessons(encoder, {'folk': related, 'hymns': related}, chorales, few, held_out)
    finally:
        folk_songs.songs = original
    notes = [len(tunes()[index].pitches) for index in kept]
    assert [len(row[1]) for row in songs] == notes == [len(row[1]) for row in rows[3:]]
    weights = [float(weight.max()) for _, _, weight in rows]
    assert all(abs(found - chorales.weights[number]) < 1e-6 for found, number in zip(weights, few))
    assert all(abs(weight - train.HYMN_WEIGHT) < 1e-6 for weight in weights[3:])


def test_tune_chorales_come_back():
    """Ein Choral, der als Vorlage taugt, kommt als Melodie Zeichen für Zeichen zurück: Takt, Rhythmus, Höhen,
    Fermaten und Wiederholungszeichen gehen auf dem Weg über Gerüst und Bauplan nicht verloren."""
    from melody_input import melody_source, melody_text, parse_token_text
    from melody_plan import borrowed_plan, borrowed_tonics, plan_book, tune_melody
    chorales, forms = _tune_corpus(), plan_book().forms
    assert len(forms) == 280
    for number in forms:
        tune = chorales.tunes[number]
        plan = borrowed_plan(number)
        assert plan.slots == tune.slots and plan.repeats == tune.repeats and plan.start == tune.pitches[0]
        melody = tune_melody(plan.tune(tune.pitches), title='Probe')
        assert melody_source(melody) == chorales.sources[number], number
        again = parse_token_text(melody_text(melody))
        assert (again.steps, again.key, again.repeats) == (melody.steps, melody.key, melody.repeats)
        assert tune.tonic in borrowed_tonics(number, tune.tonic % 12) or min(tune.pitches) + tune.tonic < 60 \
            or max(tune.pitches) + tune.tonic > 79


def test_tune_plans_from_foreign_lines():
    """Ein neues Gerüst geht im Takt auf, und seine Zeilen stammen aus anderen Familien als die Form."""
    from harmony import MODES
    from melody_model import Dice
    from melody_notes import bar_length, line_bounds
    from melody_plan import HIGHEST, LOWEST, composed_plan, plan_book, rhythm
    chorales, book, own = _tune_corpus(), plan_book(), []
    for seed in range(120):
        final, mode = seed % 12, list(MODES)[seed % 5]
        plan = composed_plan(book, final, mode, Dice(11, seed))
        assert plan.tonic % 12 == final and plan.mode == mode and LOWEST <= plan.tonic + plan.start <= HIGHEST
        assert all(LOWEST <= plan.tonic + slot.end <= HIGHEST for slot in plan.slots)
        bar = bar_length(plan.meter)
        assert all((a.pos + a.length) % bar == b.pos for a, b in zip(plan.slots, plan.slots[1:]))
        form, *lines = plan.origins
        for number, (first, last) in zip(lines, line_bounds(plan.slots)):
            row = rhythm(plan.slots[first:last + 1])
            rows = [rhythm(chorales.tunes[number].slots[a:b + 1]) for a, b in line_bounds(chorales.tunes[number].slots)]
            assert row[:-1] in [other[:-1] for other in rows]       # die Dauer des Schlusstons darf abweichen
            own.append(chorales.family_of[number] == chorales.family_of[form])
        for new, old in plan.copied.items():
            assert old < new and plan.slots[new].end == plan.slots[old].end
        for first, last in plan.repeats:
            assert (plan.slots[last].pos + plan.slots[last].length) % bar == plan.slots[first].pos
    assert sum(own) < 0.15 * len(own)       # gibt es keine passende fremde Zeile, bleibt die eigene: 9 %


def test_tune_end_tables_know_the_scale():
    """Schluss- und Anfangstöne: Leiterfremde Höhen wiegen in jeder Tonart so viel wie in allen Zählungen zusammen."""
    import numpy as np
    from harmony import key_pitch_classes
    from melody_model import READINGS, Dice
    from melody_plan import EndTable, composed_plan, plan_book
    table = EndTable(range(-3, 5), alpha=8)                 # h c des es... über dem Grundton: -3 -1 0 2 4 in Dur
    table.add('major', ('a',), 0, 3)
    table.add('major', ('a',), 1, 1)
    p = dict(zip(table.heights.tolist(), table.probabilities('major', ('a',))))
    assert abs(sum(p.values()) - 1) < 1e-12 and abs(p[-2] + p[1] + p[3] - 1 / 4) < 1e-12       # eine von vier
    assert abs(p[0] / p[2] - (3 + 1) / 1) < 1e-12 and abs(p[1] / p[3] - (1 + 1) / 1) < 1e-12   # je Höhe 8/8 dazu
    assert abs(p[-3] - p[2]) < 1e-12 and abs(p[0] - 3 / 4 * 4 / 8) < 1e-12
    # Mixolydische Schlüsse auf der siebten Stufe zählen zur selben Lesart wie Dur und kommen trotzdem nicht dorthin
    chorales, book = _tune_corpus(), plan_book()
    last = {reading: {chorales.tunes[number].pitches[-1] for number in book.forms
                      if READINGS[chorales.tunes[number].mode] == reading} for reading in range(3)}
    foreign, total = 0, 0
    assert any(form.melodies[-1] < len(form.lines) - 1 for form in book.forms.values())
    for seed in range(300):         # auch Formen, deren letzte Zeile eine frühere wiederholt
        mode = ('major', 'minor', 'phrygian', 'dorian', 'mixolydian')[seed % 5]
        plan, scale = composed_plan(book, seed % 12, mode, Dice(15, seed)), key_pitch_classes(0, mode)
        *inner, final = [slot.end for slot in plan.slots if not slot.left]
        assert final in last[READINGS[mode]] and plan.start % 12 in scale
        foreign, total = foreign + sum(end % 12 not in scale for end in inner), total + len(inner)
    assert abs(book.ends.foreign - 2) < 1e-9 and 670 < book.ends.weight < 680 and book.starts.foreign == 0
    assert foreign < 0.01 * total


def test_tune_plans_meet_wishes():
    from melody_input import MelodyError
    from melody_model import Dice
    from melody_notes import line_bounds
    from melody_plan import composed_plan, matching_forms, plan_book
    _tune_corpus()
    book = plan_book()
    for wishes in ({'meter': (3, 4)}, {'lines': 4, 'repeat': True}, {'lines': 9, 'meter': (3, 4)},
                   {'meter': (3, 4), 'repeat': True, 'lines': 5}, {'lines': 5, 'repeat': False}):
        for seed in range(6):
            plan = composed_plan(book, 7, 'minor', Dice(12, seed), **wishes)
            assert plan.meter == wishes.get('meter', plan.meter)
            assert len(line_bounds(plan.slots)) == wishes.get('lines', len(line_bounds(plan.slots)))
            assert bool(plan.repeats) == wishes.get('repeat', bool(plan.repeats))
    # Der einzige Choral im 3/2-Takt taugt nicht als Vorlage
    for wishes, words in (({'meter': (5, 4)}, "5/4-Takt"), ({'meter': (3, 2)}, "Es gibt 4/4 und 3/4"),
                          ({'lines': 3}, "3 Zeilen: Die Vorlagen haben 4 bis"), ({'lines': 40}, "40 Zeilen")):
        try:
            matching_forms(book, **wishes)
        except MelodyError as error:
            assert words in str(error), str(error)
        else:
            raise AssertionError(wishes)


def _opening(*rows, start=12, meter=(4, 4), repeats=(), text=()):
    """Ein Anfang (melody_plan.Opening) aus Zeilen mit diesen Dauern in Sechzehnteln, ab dieser Stelle im Takt. Jede
    beginnt auf g' und steigt mit jedem Ton um einen Halbton."""
    from melody_notes import bar_length
    from melody_plan import Opening
    lines = []
    for row in rows:
        lines.append([])
        for length in row:
            lines[-1].append((start, length))
            start = (start + length) % bar_length(meter)
    pitches = tuple(tuple(range(67, 67 + len(row))) for row in rows)
    return Opening(meter, tuple(map(tuple, lines)), pitches, repeats, text)


def test_tune_opening_in_a_form_by_hand():
    """Vorgegebene Zeilen ersetzen die ersten einer Form, wenn sie im Takt ebenso liegen und ebenso lang sind, mit
    stretch auch um ganze Takte länger oder kürzer. Was die Form daraus wiederholt, folgt ihnen."""
    import dataclasses
    from melody_model import Dice
    from melody_plan import Form, begun, own_close, plan_book
    _tune_corpus()
    eight, other, seven = (12, 32, 8, True), (12, 32, 9, False), (12, 32, 7, True)
    form = Form(0, (4, 4), (eight, other, eight, eight, seven), (0, 1, 0, 0, 4), (0, 1, 0, 3, 4), ())
    opening = _opening([4] * 6 + [8])
    found = begun(form, opening)
    assert found == dataclasses.replace(form, lines=(seven, other, seven, seven, seven))
    longer = dataclasses.replace(form, lines=((12, 48, 12, True), other, (12, 48, 12, True), (12, 64, 12, True), seven))
    assert begun(longer, opening) is None
    assert begun(longer, opening, stretch=True).lines == (seven, other, seven, (12, 48, 7, True), seven)
    for wrong in (_opening([4] * 6 + [8], start=0), _opening([4] * 7), _opening([4] * 6 + [8], meter=(3, 4))):
        assert begun(form, wrong) is begun(form, wrong, stretch=True) is None

    # Beginnt die Wiederkehr anderswo im Takt, verschiebt sich der Rhythmus mit
    shifted = begun(dataclasses.replace(form, lines=(eight, other, (4, 32, 8, True), eight, seven)), opening)
    rhythms, origins = plan_book().draw_rhythms(shifted, Dice(1), opening.rows)
    assert rhythms[0] == opening.rows[0] and origins[0] is origins[2] is None and None not in (origins[1], origins[4])
    assert rhythms[2] == ((4, 4), (8, 4), (12, 4), (0, 4), (4, 4), (8, 4), (12, 8))
    # Bleibt dem Schlusston keine Zeit, wird die Zeile eine eigene
    short = dataclasses.replace(form, lines=(seven, other, (12, 28, 7, True), seven, seven))
    kept = begun(short, _opening([4] * 8))
    assert kept.lines[2] == (12, 28, 7, True) and kept.melodies[2] == kept.rhythms[2] == 2 and kept.rhythms[3] == 0
    # Zwei gleiche Zeilen im Anfang bleiben gleich, auch wo die Form zwei verschiedene hatte
    twice = begun(form, _opening([4] * 6 + [8], [4] * 6 + [8]))
    assert twice.melodies == (0, 0, 0, 3, 4) and twice.rhythms == (0, 0, 0, 0, 4)
    assert own_close(dataclasses.replace(form, melodies=(0, 1, 0, 3, 0))) == form

    # Wiederholungszeichen, die im Anfang enden, müssen dieselben sein
    repeated = dataclasses.replace(form, melodies=(0, 1, 2, 3, 4), rhythms=(0, 1, 2, 3, 4), repeats=((0, 1),))
    pair = [4] * 6 + [8], [4] * 8
    assert opening.begins(repeated) and _opening(*pair, repeats=((0, 1),)).begins(repeated)
    assert not _opening(*pair).begins(repeated) and not _opening(*pair, repeats=((0, 1),)).begins(form)
    assert _opening(*pair * 2).begins(form) and not _opening(*pair * 2, pair[0]).begins(form)      # vier Zeilen, fünf
    assert _opening([4] * 8).resembles(form) and not opening.resembles(form)
    alike = dataclasses.replace(form, lines=(eight,) * 5)
    assert not _opening([4] * 8, [4] * 8).resembles(alike)          # die Form hat dort zwei verschiedene Zeilen
    assert _opening([4] * 8, [4] * 8).resembles(dataclasses.replace(alike, rhythms=(0,) * 5, melodies=(0,) * 5))


def test_tune_opening_weighs_the_forms():
    """Eine Form zählt so viel, wie sie zum Anfang passt: Kann ihre letzte Zeile die erste nicht wiederholen, weil die
    nicht schließt, bekommt sie eine eigene, und Formen mit ebensolchen ersten Zeilen gehen vor."""
    import dataclasses
    from melody_model import Dice
    from melody_notes import first_lines
    from melody_plan import Opening, composed_plan, plan_book
    chorales, book = _tune_corpus(), plan_book()
    form = next(form for form in book.forms.values() if form.melodies[-1] == 0 and not form.repeats)
    tune = chorales.tunes[form.chorale]
    closing, key = Opening.of(first_lines(tune, 1)), (tune.tonic % 12, tune.mode)
    assert closing.resembles(form)
    found, weight = book.beginning_with(form, closing, *key)
    assert found == form and weight > 0
    asking = dataclasses.replace(closing, pitches=((*closing.pitches[0][:-1], closing.pitches[0][-1] + 2),))
    found, less = book.beginning_with(form, asking, *key)
    assert found.melodies == (*form.melodies[:-1], len(form.lines) - 1) and less > 0
    # Ein Schlusston, auf dem kein Choral schließt, macht die Form fast unmöglich, einer außerhalb der Tabellen ganz
    usual, strange, none = (book.chance(found, dataclasses.replace(closing, pitches=(
        (*closing.pitches[0][:-1], tune.tonic + end),)), tune.mode, tune.tonic) for end in (2, 12, 30))
    assert 0 == none < strange < 1e-4 * usual
    opening = _opening([4] * 8)
    drawn = [composed_plan(book, 7, 'minor', Dice(35, seed), opening=opening).origins[0] for seed in range(40)]
    assert len(set(drawn)) > 15 and sum(opening.resembles(book.forms[number]) for number in drawn) >= 30, drawn


def test_tune_opening_starts_the_plan():
    """Ein Bauplan mit vorgegebenem Anfang: Die Zeilen stehen vorn, mit Rhythmus, Tönen und Wiederholungszeichen, der
    Takt geht auf, und das Modell zieht nur, was folgt. Auch ein Rhythmus, den kein Choral hat, kann beginnen."""
    import itertools
    from harmony import MODES
    from melody_model import Dice
    from melody_notes import bar_length, first_lines, line_bounds
    from melody_plan import HIGHEST, LOWEST, Opening, composed_plan, plan_book, rhythm
    model, book, tried, returned = _tune_model(), plan_book(), 0, 0
    openings = [(7, 'minor', _opening([4, 2, 6, 4, 2, 6, 8])), (0, 'major', _opening([6, 2] * 4, [4] * 6 + [8]))]
    for seed in range(24):
        key = seed % 12, list(MODES)[seed % 5]
        plan = composed_plan(book, *key, Dice(31, seed))
        tune = plan.tune(model.draw(plan, 1, Dice(32, seed))[0])
        openings += [(*key, Opening.of(first_lines(tune, lines))) for lines in (1, 2, 3) if len(tune.lines) > lines]
    for number, (final, mode, opening) in enumerate(openings):
        lines, count = len(opening.rows), sum(map(len, opening.rows))
        plan = composed_plan(book, final, mode, Dice(33, number), opening=opening)
        bounds, bar = line_bounds(plan.slots), bar_length(plan.meter)
        assert len(bounds) > lines and plan.meter == opening.meter and plan.tonic % 12 == final
        assert tuple(rhythm(plan.slots[a:b + 1]) for a, b in bounds[:lines]) == opening.rows
        assert [plan.slots[b].end for _, b in bounds[:lines]] == opening.ends(plan.tonic)
        assert all((a.pos + a.length) % bar == b.pos for a, b in itertools.pairwise(plan.slots))
        assert tuple((plan.slots[a].line, plan.slots[b].line) for a, b in plan.repeats if b < count) == opening.repeats
        assert plan.origins[1:lines + 1] == (None,) * lines
        drawn = model.draw(plan, 4, Dice(34, number)) + plan.tonic
        assert (drawn[:, :count] == [pitch for line in opening.pitches for pitch in line]).all()
        assert drawn[:, count:].min() >= LOWEST and drawn[:, count:].max() <= HIGHEST
        for new, old in plan.copied.items():
            assert (drawn[:, new] == drawn[:, old]).all() and (new >= count or old < count)
            returned += new >= count > old
        tried += 1
    assert tried > 60 and returned > 50


def test_tune_terms_by_hand():
    """Die Terme der Mischung (melody_model.term_values), für einen Ton von Hand hingeschrieben."""
    import dataclasses
    import numpy as np
    from melody_model import FEW_EIGHTHS, HABITS, TERMS, eighth_steps, term_values
    from melody_notes import read_tune
    tune, pitches = _tune_corpus().tunes[0], np.arange(-5, 13)
    slot = next(slot for slot in tune.slots if slot.index == 4 and slot.left)
    used = np.isin(pitches, [0, 2, 6])[None]

    def heights(name, past, mode='major', eighth=False, few=True, slot=slot):
        row = term_values(slot, pitches, np.array([past]), used, mode, eighth, few)[0, TERMS.index(name)]
        assert set(row) <= {0, 1}
        return set(pitches[row > 0].tolist())
    # Davor lagen 2, 0, 2: Zurück zur 0 wäre das Pendeln
    assert heights('Tonwiederholung', (2, 0, 2)) == {2} and heights('Pendeln', (2, 0, 2)) == {0}
    assert heights('Terz', (2, 0, 2)) == {-2, -1, 5, 6} and heights('Pendeln', (2, 0, 0)) == set()
    assert heights('Sprung', (2, 0, 2)) == {-5, -4, -3} | set(range(7, 13))
    assert heights('neue Höhe nach höchstens drei', (2, 0, 2)) == set(range(-5, 13)) - {0, 2, 6}
    # f nach fis und umgekehrt, aber nicht über andere Töne hinweg; phrygisch ist die große Sexte fremd
    assert heights('chromatischer Halbton', (6, 0, 9)) == {5} and heights('chromatischer Halbton', (5, 0, 9)) == {6}
    assert heights('chromatischer Halbton', (4, 9, 5)) == set()
    # Vor dem Schlusston f auch der Halbton dorthin, also fis, und cis nach c
    before = dataclasses.replace(slot, left=1, end=5)
    rows = term_values(before, pitches, np.array([(0, 2, 0)]), used, 'major', False, True)[0]
    assert set(pitches[rows[TERMS.index('chromatischer Halbton')] > 0].tolist()) == {1, 6}
    assert 9 in heights('phrygisch: leiterfremd', (2, 0, 2), 'phrygian')
    assert heights('phrygisch: leiterfremd', (2, 0, 2)) == set()
    leaps, eighths = heights('Sprung', (2, 0, 2)), 'Achtelsprung bei wenigen Achteln'
    assert heights(eighths, (2, 0, 2), eighth=True) == leaps
    assert not heights(eighths, (2, 0, 2)) and not heights(eighths, (2, 0, 2), eighth=True, few=False)
    # Wechselnote: c d (Achtel zwischen den Schlägen) und zurück; nicht nach unten (c h c), nicht nach einer Terz,
    # nicht nach Vierteln oder Sechzehnteln und nicht, wo der Ton selbst zwischen den Schlägen steht
    neighbour, back = 'obere Wechselnote in Achteln', dataclasses.replace(slot, beat='schwer', before=2)
    assert heights(neighbour, (2, 0, 2), eighth=True, slot=back) == {0} == heights(
        neighbour, (1, 0, 2), eighth=True, slot=back)
    assert not any(heights(neighbour, past, eighth=True, slot=back) for past in ((-1, 0, 2), (3, 0, 2), (0, 0, 2)))
    for wrong in dict(before=4), dict(before=1), dict(beat='dazwischen'):
        assert not heights(neighbour, (2, 0, 2), eighth=True, slot=dataclasses.replace(back, **wrong)), wrong
    assert not heights(neighbour, (2, 0, 2), slot=back)         # zwei Töne auf den Schlägen
    # Am Zeilenanfang gilt keiner
    slot = next(slot for slot in tune.slots if slot.index == 0 and slot.line)
    assert not term_values(slot, pitches, np.array([(2, 0, 2)]), used, 'major', True, True).any()
    # Schritte an Achteln: zu und von F5, in der zweiten Zeile zu C5 zwischen den Schlägen
    tune = read_tune("4/4 C:major C5 _ _ _ E5 _ F5 _ E5^ _ _ _ E5 _ _ _ | D5 _ _ C5 C5^ _ _ _")
    assert eighth_steps(tune.slots) == [False, False, True, True, False, False, True, True]
    assert len(TERMS) == 9 + 1 + len(HABITS) and FEW_EIGHTHS == 24


def test_tune_views_by_hand():
    """Die drei Sichten des Zählmodells, von grob nach fein von Hand gerechnet: je Stufe (Fälle + 8 p) / (alle + 8)."""
    import dataclasses
    import numpy as np
    from melody_model import VIEWS, CountModel
    from melody_notes import read_tune
    # Zweimal e d c in Viertel, Viertel, Halbe
    tune = read_tune("4/4 C:major E5 _ _ _ D5 _ _ _ C5^ _ _ _ _ _ _ _ | E5 _ _ _ D5 _ _ _ C5^ _ _ _ _ _ _ _")
    counts, slot = CountModel([tune], [1.0], range(5)), tune.slots[3]

    def finest(size, *cases):
        """Wahrscheinlichkeit der einzigen gezählten und jeder anderen von `size` Möglichkeiten."""
        hit = other = 1 / size
        for number in cases:
            hit, other = (number + 8 * hit) / (number + 8), 8 * other / (number + 8)
        return hit, other
    # Der zweite Zeilenanfang, davor e d c: gezählt ist überall nur e. Nach dem Ton davor (erste Zeile: keiner) steht
    # es einmal da, sonst zweimal; Intervalle und Abstände reichen von -4 bis 4, im Umfang liegen fünf davon
    logs = counts.log_views(slot, 0, np.array([(0, 2, 4)]))[0]
    for row, size, cases in zip(logs, (9, 5, 9), ((1, 1, 1, 1), (2, 1, 1, 1), (2, 2, 1, 1))):
        hit, other = finest(size, *cases)
        assert np.allclose(np.exp(row), np.array([other] * 4 + [hit]) / (hit + 4 * other))
    # Als Achtel hat der Abstand zum Schlusston nur noch seine gröbste Zählung, die anderen Sichten ändert das nicht
    short = counts.log_views(dataclasses.replace(slot, length=2), 0, np.array([(0, 2, 4)]))[0]
    hit, other = finest(9, 2)
    assert list(VIEWS) == ['Intervall', 'Schlag', 'Abstand'] and np.array_equal(short[:2], logs[:2])
    assert np.allclose(np.exp(short[2]), np.array([other] * 4 + [hit]) / (hit + 4 * other))


def test_tune_repeats_by_note_values():
    """Wie oft ein Ton den vor ihm wiederholt, je nach Schlag und beiden Dauern (melody_model.REPEATS), an den Chorälen
    nachgezählt; als Term gilt es dem Ton davor und am vorletzten Ton auch dem Schlusston."""
    import numpy as np
    from math import log
    from melody_model import CountModel, pitch_range
    from melody_notes import read_tune
    chorales, pitches = _tune_corpus(), np.array(pitch_range())
    counts = CountModel(chorales.tunes, chorales.weights, pitches)

    def seen(closing, beat=None, before=None, length=None):
        """(Wiederholungen, Paare), gewichtet."""
        pairs = [(tune.pitches[number] == tune.pitches[number - 1], weight)
                 for tune, weight in zip(chorales.tunes, chorales.weights) for number, slot in enumerate(tune.slots)
                 if slot.index and (slot.left == 0) == closing and beat in (None, slot.beat)
                 and (before is None or (before, length) == (slot.before, slot.length))]
        return sum(weight for same, weight in pairs if same), sum(weight for _, weight in pairs)

    def expected(closing, beat, before, length):
        """Logarithmen für dieselbe Höhe und für jede andere: 8 Beobachtungen wiegt die gröbere Zählung."""
        same, every = seen(closing)
        p = usual = same / every
        for same, every in seen(closing, beat), seen(closing, beat, before, length):
            p = (same + 8 * p) / (every + 8)
        return log(p / usual), log((1 - p) / (1 - usual))
    # Viertel, Viertel, zwei Achtel, Viertel, Achtel in die Halbe am Schluss
    tune = read_tune("4/4 C:major C5 _ _ _ D5 _ _ _ E5 _ F5 _ E5 _ _ D5 | C5^ _ _ _ _ _ _ _ G5 _ _ _ G5 _ A5 _ | "
                     "G5^ _ _ _ _ _ _ _")
    for number, within, close in ((1, ('leicht', 4, 4), None), (3, ('dazwischen', 2, 2), None),
                                  (5, ('dazwischen', 3, 1), ('schwer', 1, 8)),
                                  (9, ('dazwischen', 2, 2), ('schwer', 2, 8))):
        slot, wanted = tune.slots[number], np.zeros(len(pitches))
        for contexts, origin, closing in ((within, tune.pitches[number - 1], False), (close, slot.end, True)):
            if contexts:
                same, other = expected(closing, *contexts)
                wanted += np.where(pitches == origin, same, other)
        assert (slot.left == 1) == (close is not None)
        got = counts.log_repeats(slot, tune.slots[number + 1], np.array([tune.pitches[number - 1]]))[0]
        assert np.allclose(got, wanted, atol=2e-3), (number, got, wanted)
    # Zwei Achtel auf einem Schlag wiederholen sich fast nie, eine Achtel vor dem Schlusston nimmt ihn meist vorweg
    same, every = seen(False, 'dazwischen', 2, 2)
    assert every > 200 and same < 0.01 * every and expected(False, 'dazwischen', 2, 2)[0] < -2
    same, every = seen(True, 'schwer', 2, 8)
    assert same > 0.5 * every and expected(True, 'schwer', 2, 8)[0] > 1
    # Der erste Ton einer Zeile hat keinen vor sich
    first = next(number for number, slot in enumerate(tune.slots) if slot.line and not slot.index and slot.left > 1)
    assert not counts.log_repeats(tune.slots[first], tune.slots[first + 1], np.array([0])).any()


def test_tune_habits_follow_the_melody():
    """Woran eine Melodie festhält (melody_model.Habits), nachgezählt: Was sie öfter hat als die Choräle, wird
    wahrscheinlicher, und umgekehrt."""
    import numpy as np
    from math import log
    from melody_model import START, Habits, eighth_steps, pitch_range
    from melody_notes import read_tune
    chorales = _tune_corpus()
    habits, pitches = Habits(chorales.tunes, chorales.weights), np.array(pitch_range())
    assert np.allclose(habits.kinds.sum(1), 1) and habits.kinds[1, 3] < 0.03 < habits.kinds[0, 3]
    # Zeile 1: Wiederholung und Terz an Vierteln, Achtel in Sekunden, Terz in den Schlusston; Zeile 2 mit cis
    tune = read_tune("4/4 C:major C5 _ _ _ C5 _ _ _ E5 _ F5 _ E5 _ _ _ | C5^ _ _ _ C#5 _ _ _ D5 _ _ _ B4 _ _ _ | "
                     "C5^ _ _ _ _ _ _ _")
    seen, past, rows = habits.start(1), START, []
    for slot, eighth, pitch in zip(tune.slots, eighth_steps(tune.slots), tune.pitches):
        rows.append(habits.values(seen, slot, eighth, np.array([past]), tune.mode, pitches)[0])
        habits.add(seen, slot, eighth, np.array([past]), np.array([pitch]))
        past = pitch

    def ratio(count, total, usual, prior):
        return log((count + prior * usual) / (total + prior) / usual)
    at = {pitch: number for number, pitch in enumerate(pitches)}
    # Ton 3 (E5, an Vierteln) nach einer Wiederholung; Ton 4 (F5) ist der erste Schritt an Achteln
    assert np.isclose(rows[2][0, at[0]], ratio(1, 1, habits.kinds[0, 0], 64))
    assert np.isclose(rows[2][0, at[4]], ratio(0, 1, habits.kinds[0, 2], 64)) and not rows[3][0].any()
    # Vor dem zweiten Schluss: Der erste kam mit einer Terz, jetzt läge sie bei E5
    assert not rows[4][1].any() and np.isclose(rows[8][1, at[4]], ratio(1, 1, habits.kinds[2, 2], 4))
    # Fremde Töne: vor cis keiner unter sechs Tönen, danach einer unter sieben; eigene Töne bleiben, wie sie sind
    assert np.isclose(rows[6][2, at[1]], ratio(0, 6, habits.classes[0, 1], 8))
    assert np.isclose(rows[7][2, at[1]], ratio(1, 7, habits.classes[0, 1], 8)) and rows[7][2, at[1]] > 0
    assert not rows[7][2, [at[0], at[2], at[4]]].any()


def test_tune_drawing_keeps_the_plan():
    """Anfangston, Schlusstöne, wiederkehrende Zeilen und Lage legt der Bauplan fest; gezogen wird der Rest."""
    from melody_model import Dice
    from melody_plan import HIGHEST, LOWEST, borrowed_plan, composed_plan, plan_book
    model, book = _tune_model(), plan_book()
    returning = next(number for number, form in book.forms.items() if form.melodies != tuple(range(len(form.lines))))
    plans = [composed_plan(book, final, mode, Dice(13, final)) for final, mode in ((0, 'major'), (2, 'dorian'))]
    for seed, plan in enumerate([*plans, borrowed_plan(returning)]):
        drawn = model.draw(plan, 16, Dice(14, seed))
        assert (drawn == model.draw(plan, 16, Dice(14, seed))).all()
        assert (drawn[:, 0] == plan.start).all() and len({tuple(row) for row in drawn.tolist()}) > 12
        assert drawn.min() + plan.tonic >= LOWEST and drawn.max() + plan.tonic <= HIGHEST
        for number, slot in enumerate(plan.slots):
            assert slot.left or (drawn[:, number] == slot.end).all()
            if number in plan.copied:
                assert (drawn[:, number] == drawn[:, plan.copied[number]]).all()
    assert plan.copied


def test_tune_church_modes_keep_their_degree():
    """Dorisch und mixolydisch liest das Modell als Moll und Dur; der Tonvorrat holt die große Sexte und die
    kleine Septime zurück."""
    from melody_model import mode_factors
    chorales = _tune_corpus()
    factors = mode_factors(chorales.tunes, chorales.weights, range(12))
    assert set(factors) == {'dorian', 'mixolydian'}
    assert factors['dorian'][9] > 0.5 > 0 > factors['dorian'][8]
    assert factors['mixolydian'][10] > 0.5 > 0 > factors['mixolydian'][11]


def test_tune_church_modes_have_their_tone():
    """Verlangt ein Typ den Ton des Modus, fällt eine dorische Melodie ohne große Sexte durch und eine mixolydische
    ohne kleine Septime, und die Auswahl zieht keine, solange andere da sind. Der Tonvorrat wiegt dann stärker."""
    import dataclasses

    import numpy as np

    from melody_model import MODAL_EXPONENT, MODAL_TONES, MODE_EXPONENT, Dice, load_model, mode_factors
    from melody_notes import Tune, corpus, make_slots
    from melody_plan import composed_plan, plan_book
    from melody_selection import Selection, weighed
    from melody_types import Rules
    chorales, modal = _tune_corpus(), Rules(modal_tones=True)
    for own in (False, True):       # Bach hält sich daran, gleich in welcher Tonart man seine Melodien liest
        tunes = [tune for tune in corpus(own).tunes if tune.mode in MODAL_TONES]
        assert len(tunes) >= 11 and all(MODAL_TONES[tune.mode] in {pitch % 12 for pitch in tune.pitches}
                                        for tune in tunes)
    plain, strong = (mode_factors(chorales.tunes, chorales.weights, range(12), exponent)
                     for exponent in (MODE_EXPONENT, MODAL_EXPONENT))
    assert all(np.allclose(strong[mode], plain[mode] * MODAL_EXPONENT / MODE_EXPONENT) for mode in plain)
    with _few_candidates(40) as compose:
        for mode, words, pitches in (('dorian', 'große Sexte', (7, 5, 3, 2, 3, 5, 3, 0)),
                                     ('mixolydian', 'kleine Septime', (7, 5, 4, 2, 4, 5, 4, 0))):
            slots = make_slots([[(4 * number, 4, 0) for number in range(8)]], (4, 4))
            tune = Tune(slots, pitches, mode, (4, 4), 62)
            assert words in compose.objection(tune, compose.chorale_knowledge(), modal)
            assert words not in (compose.objection(tune, compose.chorale_knowledge()) or '')
            assert words not in (compose.objection(dataclasses.replace(tune, mode='minor'),
                                                   compose.chorale_knowledge(), modal) or '')
            model, info = load_model(None, True, True)
            lacking = 0
            for seed in range(4):
                dice = Dice(7, seed)
                plan = composed_plan(plan_book(True), 2, mode, dice)
                drawn, _, p = weighed(model, Selection.from_info(info), plan, dice, modal)
                without = (drawn % 12 != MODAL_TONES[mode]).all(1)
                lacking += without.any()
                assert abs(p.sum() - 1) < 1e-9 and (without.all() or p[without].sum() == 0)
            assert lacking, mode                    # sonst prüfte die Schleife nichts


# Zwei Zeilen mit Auftakt; das Kreuz vor c gilt bis zum Taktstrich
FOLK_SONG = """
T:Probe
M:4/4
L:1/8
K:G
D2|G2GAB2A2|G2B2d2d2|
e2d2^c2c2|c2A2G2z2|
"""


def test_syllables_by_rule():
    """Trennung und Betonung deutscher Wörter, von Hand hingeschrieben: '|' trennt, '*' steht vor der betonten Silbe."""
    from syllables import notated, plain, read_verse, read_word
    words = """ver|*ach|ten *glück|lich be|*gnü|gen hin|*aus voll|*en|den stu|*die|ren Me|lo|*dei Er|*bar|mer *Him|mel
        *Kö|ni|gin *lieb|li|che Ge|*sang be|*glei|ten *Mor|gen|stern Barm|*her|zig|keit zu|*rück her|*ab um|*fan|gen
        al|*lein da|*hin wo|*hin *Vor|spiel *Knos|pe Ge|*dan|ken er|*bar|men *Ern|te *En|te *Er|de *ge|ben ge|*bo|ren
        *be|ten *se|lig *Va|ter|land *Lin|den|baum *un|ter *wie|der wi|der|*ste|hen *an|dern *freu|en *ei|nen
        *Lei|er|mann *Ne|ben|son|nen Ge|*duld *je|der *al|le ü|ber|*all *wie|der|er|ste|hen""".split()
    for word in words:
        assert notated(read_word(plain(word))) == word, (word, notated(read_word(plain(word))))
    for verse, expected in (
            # Funktionswörter wiegen leichter als einsilbige Inhaltswörter; 's geht mit dem Nachbarn auf einen Ton
            ("Der Mai war mir gewogen", "~Der *Mai ~war ~mir ge|*wo|gen"),
            ("’s ist ein Schnitter, der heißt Tod", "~’s_ist ~ein *Schnit|ter, ~der *heißt *Tod"),
            ("Ob’s stürmt oder schneit", "~Ob’s *stürmt *o|der *schneit"),
            # „an" ist einmal Präposition, einmal der Zusatz zu „sehen"
            ("Sieh’s an dem Bach dir an.", "*Sieh’s ~an ~dem *Bach ~dir *an."),
            ("Geht aus, mein Herz", "*Geht *aus, ~mein *Herz"),
            # Am Anfang des Verses sagt der große Buchstabe nichts über die Wortart, sonst schon
            ("Überdeckt vom Überfluß", "Ü|ber|*deckt ~vom *Ü|ber|fluß")):
        assert ' '.join(map(notated, read_verse(verse))) == expected, ' '.join(map(notated, read_verse(verse)))


def test_syllables_by_hand():
    """Was im Text festgelegt ist, gilt; die Schreibweise lässt sich wieder herausnehmen und zurücklesen."""
    import glob
    from syllables import notated, plain, read_verse, read_word, with_stress
    from text_plan import read_poems
    word = read_word('wi|der|*fah|ren')
    assert (word.syllables, word.marks, word.by_hand) == (('wi', 'der', 'fah', 'ren'), (0, 0, 2, 0), True)
    assert read_word('ei|nes').marks == (2, 0) and not read_word('ei|nes').by_hand      # nur die Trennung
    assert (read_word('*ein').marks, read_word('~Herz').marks) == ((2,), (1,))
    assert read_word('Mühl|').syllables == ('Mühl',) and plain('wi|der|*fah|ren ~Herz') == 'widerfahren Herz'
    # Ein Wort, das nur von Hand einsilbig ist, bleibt es, wenn man die Betonung umlegt
    assert with_stress('die Ruhe| hier', 1, 0) == 'die ~Ruhe| hier' and notated(read_word('*Ruhe|')) == '*Ruhe|'
    for path in glob.glob('examples/gedichte/*.txt'):
        with open(path, encoding='utf-8') as file:
            poems = read_poems(file.read())
        for verse in (verse for _, stanzas in poems for stanza in stanzas for verse in stanza):
            words = read_verse(verse)
            again = read_verse(' '.join(map(notated, words)))
            assert again == words, verse


def test_syllables_against_the_chorales():
    """Die Regeln an allen Texten der Choräle: Zahl der Silben, Trennstellen, und wie oft in einem Paar aus betonter
    und unbetonter Silbe die betonte auf dem schweren Schlag steht."""
    import itertools
    import re
    import numpy as np
    from data_prep import load_chorale_index
    from syllables import read_row, split
    chorales, index = _tune_corpus(), load_chorale_index()
    if index is None:
        raise SkipTest("Verzeichnis der Choräle fehlt")
    counts, cuts, pairs = [], [], np.zeros(2)
    for tune, weight, entry in zip(chorales.tunes, chorales.weights, index['chorales']):
        if 'text' not in entry:
            continue
        words = {}
        for onset, word, _ in read_row(entry['text'][0]):
            if onset < len(tune.slots):
                words.setdefault(id(word), (word, []))[1].append(tune.slots[onset].beat)
        marks = []
        for word, beats in words.values():
            parts = [re.sub(r'\W', '', part) for part in word.syllables]
            if all(parts):
                counts.append(len(split(''.join(parts))) == len(parts))
                cuts.append(split(''.join(parts)) == parts)
                marks += [(mark == 2, beat) for mark, beat in zip(word.marks, beats)]
                for (a, left), (b, right) in itertools.pairwise(zip(word.marks, beats)):
                    if (a == 2) != (b == 2) and {left, right} == {'schwer', 'leicht'}:
                        pairs += weight * ((left == 'schwer') == (a == 2)), weight
    assert len(counts) > 10000
    assert sum(counts) >= 0.998 * len(counts) and sum(cuts) >= 0.977 * len(cuts)
    assert pairs[0] >= 0.90 * pairs[1], pairs[0] / pairs[1]


def _poem(title):
    import glob
    from text_plan import read_poems
    for path in glob.glob('examples/gedichte/*.txt'):
        with open(path, encoding='utf-8') as file:
            for name, stanzas in read_poems(file.read()):
                if name == title:
                    return stanzas
    raise AssertionError(title)


def test_text_poems_and_misplaced_words():
    from syllables import read_verse
    from text_plan import misplaced, read_poems
    poems = read_poems("# Quelle\nTitel: Eins\n\nVers eins\nVers zwei\n\n\nVers drei\n\nTitel: Zwei\nNur einer\n")
    assert poems == [('Eins', (('Vers eins', 'Vers zwei'), ('Vers drei',))), ('Zwei', (('Nur einer',),))]
    assert read_poems("  Ohne Titel  \nzweiter Vers") == [(None, (('Ohne Titel', 'zweiter Vers'),))]
    assert read_poems("# nichts\n") == []
    # Plätze: 3 die Eins, 2 ein anderer schwerer Schlag, 1 ein leichter, 0 dazwischen
    words = read_verse("Das Leben singt")
    for places, wrong in (((1, 3, 1, 2), []), ((1, 2, 1, 3), []), ((3, 2, 1, 2), [1]), ((2, 1, 3, 1), [1, 1, 2]),
                          ((1, 2, 2, 3), [1]), ((0, 1, 0, 1), [])):
        assert misplaced(words, places) == wrong, (places, misplaced(words, places))
    # Zwei Funktionswörter nebeneinander sagen nichts; ein festgelegtes gehört auf den schweren Schlag
    assert misplaced(read_verse("und er"), (3, 1)) == [] == misplaced(read_verse("und *er"), (1, 2))
    assert misplaced(read_verse("und *er"), (2, 1)) == [1, 1]


def test_text_library():
    """Die Texte im Projekt: jeder einmal, die Verse ohne die Zeichen der Notenzeile und ohne Druckfehler. Das Textfeld der
    Oberfläche liest denselben Text und dieselbe Lesart, wie die Kommandozeile sie nimmt."""
    import itertools
    import re

    import text_library
    from melody_input import MelodyError
    from poem_readings import apart, reading_of
    from syllables import letters
    from text_plan import read_poems
    found = text_library.songs()
    assert list(dict.fromkeys(song.group for song in found)) == list(text_library.GROUPS)
    titles = [letters(song.title) for song in found]
    assert len(found) > 300 and len(set(titles)) == len(titles)
    for song in found:
        text, readings = apart(song.text)
        assert read_poems(text) == [(song.title, song.stanzas)] and readings.get(letters(song.title)) == song.reading
        assert song.source and all(stanza and all(stanza) for stanza in song.stanzas), song.title
        for verse in itertools.chain.from_iterable(song.stanzas):
            assert not {'_', '|'} & set(verse) and not re.search(r'\w-( |$)', verse), (song.title, verse)
            assert song.group != 'Choräle Bachs' or not text_library.MISPRINT.search(verse), (song.title, verse)

    linden = text_library.find('der LINDENBAUM')
    assert linden.reading == reading_of('examples/gedichte/winterreise.txt', 'Der Lindenbaum')
    assert (linden.source, linden.scheme, linden.mode, linden.reasons) == ('Winterreise', '7.6.7.6', 'major', [])
    assert [text_library.find(title).credit for title in ('Der Lindenbaum', 'Erlkönig', "Ein’ feste Burg ist unser Gott")] \
        == ['Wilhelm Müller, Winterreise', 'Johann Wolfgang Goethe', 'nach BWV 302']
    assert text_library.find('Erlkönig').reasons and text_library.find('Kein schöner Land in dieser Zeit').mode is None
    # Die Wiederholung des Stollens gehört zu zwei Versen, und ein Wort über mehrere Töne steht einmal da
    castle = text_library.find("Ein’ feste Burg ist unser Gott")
    assert castle.stanzas[0][:4] == ("Ein' feste Burg ist unser Gott,", "ein' gute Wehr und Waffen.",
                                     "Er hilft uns frei aus aller Noth,", "die uns jetzt hat betroffen.")
    assert castle.scheme.startswith('8.7.8.7') and castle.mode == 'major'
    assert text_library.find("Ach Gott, vom Himmel sieh’ darein").mode == 'phrygian'

    assert {song.group for song in text_library.matching('volkslieder')} == {'Volkslieder'}
    assert castle in text_library.matching("feste BURG bwv") and not text_library.matching('gibt es nicht')
    rows = text_library.listing('winterreise')
    assert rows[0] == "Schubertlieder: 24 Texte, 21 geeignet" and len(rows) == 25
    assert [row[0] for row in rows if 'Gute Nacht' in row or 'Die Post' in row] == [' ', '-']
    try:
        text_library.find('Der Lindenbaun')
    except MelodyError as error:
        assert "Gemeint ist vielleicht „Der Lindenbaum“" in str(error)
    else:
        raise AssertionError("erwartet MelodyError")


def test_text_suitable_poems():
    """Welche Gedichte sich eignen, und dass bei den anderen der Grund genannt ist."""
    import glob
    from syllables import read_verse
    from text_plan import read_poems, text_book, unsuitable
    _tune_corpus()
    book, reasons = text_book(), {}
    for path in sorted(glob.glob('examples/gedichte/*.txt')):
        with open(path, encoding='utf-8') as file:
            for title, stanzas in read_poems(file.read()):
                reasons[title] = ' '.join(unsuitable([read_verse(verse) for verse in stanzas[0]], book))
    suited = [title for title, reason in reasons.items() if not reason]
    assert len(reasons) == 50 and len(suited) == 31
    assert {'Gute Nacht', 'Wasserfluth', 'Der greise Kopf', 'Morgengruß', 'Der Leiermann'} <= set(suited)
    # „Ich folg’ ihm gern, und seh’s ihm an": nur mit betontem „an" (syllables.PARTICLES)
    assert 'Täuschung' in suited and 'Trockne Blumen' not in suited
    assert "in Vers 1 („Wer reitet so spät durch Nacht und Wind?“), Vers 3 (" in reasons['Erlkönig']
    assert "Choralzeilen haben 4 bis 10 Silben, Vers " in ' '.join(reasons.values())
    assert unsuitable([read_verse("Nur ein einziger Vers")], book)[0] == \
        "Die Strophe hat 1 Vers; Choräle haben 4 bis 10 Zeilen."


def test_text_chains_against_brute_force():
    """Chains findet unter allen Folgen von Choralzeilen, die im Takt aufgehen, die mit den wenigsten verkehrten
    Betonungen und ihr gemeinsames Gewicht; gezogen wird jede nach ihrem Gewicht."""
    from melody_model import Dice
    from melody_notes import bar_length
    from melody_plan import plan_book
    from syllables import read_verse
    from text_plan import Chains, TextBook, misplaced, sung_order
    chorales = _tune_corpus()
    verses = [read_verse(verse) for verse in ("Leise rieselt der Schnee", "Still ruht der See", "Hört nur, wie lieblich es",
                                              "Schallt und erklingt")]
    counts = [sum(len(word.syllables) for word in words) for words in verses]
    assert counts == [6, 4, 6, 4]
    book = TextBook(plan_book(), range(0, 366, 3))
    checked = 0
    for repeats in ((), ((0, 1),)):
        form = next(form for form in plan_book().forms.values() if form.meter == (4, 4) and form.repeats == repeats
                    and len(form.lines) == (4 if not repeats else 5))
        if repeats:         # fünf Zeilen mit Wiederholung der ersten beiden: sieben Verse
            verses, counts = verses[:2] * 2 + verses[2:] + verses[:1], counts[:2] * 2 + counts[2:] + counts[:1]
        chains, bar = Chains(book, form, counts, verses), bar_length(form.meter)
        order, options = sung_order(form), []
        for number in range(len(form.lines)):
            sung = [verse for verse, line in enumerate(order) if line == number]
            lines = book.lines[form.meter, counts[sung[0]]]
            whole = sum(chorales.weights[line.chorale] for line in lines)
            options.append([(line, sum(len(misplaced(verses[verse], line.places)) for verse in sung),
                             chorales.weights[line.chorale] / whole
                             * math.exp(sum(book.likelihood(verses[verse], line.places) for verse in sung)))
                            for line in lines])
        found = {}

        def follow(number, first, anchor, pos, wrong, weight, path):
            if number == len(options):
                found.setdefault(wrong, collections.Counter())[path] += weight
                return
            if number in {a for a, _ in form.repeats}:
                anchor = pos
            for line, errors, share in options[number]:
                end = line.end(bar)
                if line.start == pos and not (number in {b for _, b in form.repeats} and end != anchor) \
                        and not (number == len(options) - 1 and end != first) and wrong + errors <= 2:
                    follow(number + 1, first, anchor, end, wrong + errors, weight * share,
                           (*path, (line.chorale, line.row, line.sung)))
        for pos in sorted({line.start for line, _, _ in options[0]}):
            follow(0, pos, pos, pos, 0, 1.0, ())
        least, total = chains.least()
        assert least == min(found) and len(found[least]) > 3
        assert abs(math.exp(total) / sum(found[least].values()) - 1) < 1e-9
        drawn = [tuple((line.chorale, line.row, line.sung) for line in chains.draw(form, Dice(16, seed)))
                 for seed in range(40)]
        assert set(drawn) <= set(found[least]) and len(set(drawn)) > 3
        checked += 1
    assert checked == 2


def test_text_on_a_whole_chorale():
    """„Gute Nacht“ passt auf das Gerüst eines ganzen Chorals. Jede Silbe hat einen Ton, der zweite Durchgang des
    wiederholten Teils eine eigene Textzeile, und die Strophen 2 bis 4 passen auf dieselbe Melodie."""
    from melody_input import melody_text, parse_token_text
    from melody_model import Dice
    from melody_plan import tune_melody
    from syllables import read_row, read_verse
    from text_plan import other_stanzas, sung_order, text_book, text_plan, text_rows
    chorales, stanzas = _tune_corpus(), [[read_verse(verse) for verse in stanza] for stanza in _poem('Gute Nacht')]
    plan, fitting = text_plan(text_book(), [7, 6] * 4, stanzas[0], 2, 'minor', Dice(5, 1))
    assert fitting.whole and fitting.scheme() == (7, 6) * 4 and not fitting.misplaced(stanzas[0])
    assert plan.origins == (fitting.form.chorale,) * 7 and plan.repeats and plan.tonic % 12 == 2
    assert [slot.length for slot in plan.slots] == [slot.length for slot in chorales.tunes[plan.origins[0]].slots]
    assert sung_order(fitting.form) == [0, 1, 0, 1, 2, 3, 4, 5]
    rows = text_rows(fitting, stanzas[0])
    assert len(rows) == 2 and rows[1].startswith("Der Mai war mir ge- wo- gen Mit man-")
    sung = [sum(token != '_' for token in row.split()) for row in rows]
    assert sung == [6 * 7 - 3, 13] and sung[0] == sum(plan.sung)
    # Zurückgelesen sind es dieselben Wörter in der gesungenen Folge
    words = [[word for _, word, index in read_row(row) if index == 0] for row in rows]
    spoken = [''.join(word.syllables) for words_ in words for word in words_]
    verses = [stanzas[0][number] for number in (0, 1, 4, 5, 6, 7, 2, 3)]
    assert spoken == [''.join(word.syllables) for verse in verses for word in verse]
    # Der Leser des Token-Formats behält beide Zeilen
    tune = plan.tune([slot.end for slot in plan.slots])
    assert parse_token_text(melody_text(tune_melody(tune, text=rows))).text == rows
    assert other_stanzas(fitting, stanzas[1:]) == [(2, None), (3, None), (4, None)]
    short = [stanzas[1][:-1], [*stanzas[1][:3], stanzas[1][0], *stanzas[1][4:]]]
    assert [reason for _, reason in other_stanzas(fitting, short)] == [
        "7 statt 8 Verse", "Vers 4 hat 7 statt 6 Silben"]


def test_text_verse_by_verse():
    """„Wasserfluth“ hat Silbenzahlen, die viele Choräle haben, aber andere Betonungen: Dort hilft nur Zeile für
    Zeile. Das Gerüst geht im Takt auf, und ein Strophenmaß ohne Text geht denselben Weg."""
    import itertools
    from melody_input import MelodyError
    from melody_model import Dice
    from melody_notes import bar_length, line_bounds
    from syllables import read_verse
    from text_plan import text_book, text_plan
    _tune_corpus()
    verses = [read_verse(verse) for verse in _poem('Wasserfluth')[0]]
    for seed in range(12):
        for counts, words, wishes in (((8, 7, 8, 7), verses, {}), ((8, 7, 8, 7), [], {}),
                                      ((8, 7, 8, 7), verses, {'meter': (4, 4)}),
                                      ((8, 7, 8, 7, 8, 8, 7), [], {'repeat': True})):
            plan, fitting = text_plan(text_book(), counts, words, 9, 'minor', Dice(17, seed), **wishes)
            assert not fitting.whole and fitting.scheme() == counts
            assert not words or not fitting.misplaced(words)
            assert plan.meter == wishes.get('meter', plan.meter) and bool(plan.repeats) == wishes.get('repeat', False)
            bar, bounds = bar_length(plan.meter), line_bounds(plan.slots)
            assert all((a.pos + a.length) % bar == b.pos for a, b in itertools.pairwise(plan.slots))
            assert (plan.slots[-1].pos + plan.slots[-1].length) % bar == plan.slots[0].pos
            assert all(plan.sung[first] for first, _ in bounds) and len(plan.sung) == len(plan.slots)
    for counts, wishes, words in (([99] * 4, {}, "Zu 99.99.99.99 Silben gehen keine Choralzeilen"),
                                  ([8, 7], {}, "Verse: 2. Vorlagen gibt es mit 4, 5, 6,"),
                                  ([8, 7, 8, 7], {'meter': (5, 4)}, "im 5/4-Takt gehen keine"),
                                  ([8, 7, 8, 7], {'repeat': True}, "mit Wiederholung gehen keine")):
        try:
            text_plan(text_book(), counts, [], 0, 'major', Dice(0), **wishes)
        except MelodyError as error:
            assert words in str(error), str(error)
        else:
            raise AssertionError(counts)


def test_text_with_an_opening():
    """Zu einem Gedicht mit vorgegebenem Anfang: Welche Töne darin eine Silbe tragen, sagt sein Text, sonst eine
    Choralzeile mit diesem Rhythmus. Der Rest der Strophe liegt wie ohne Anfang auf Choralzeilen."""
    import itertools
    from melody_input import MelodyError
    from melody_model import Dice
    from melody_notes import bar_length, first_lines
    from melody_plan import Opening
    from syllables import read_verse
    from text_plan import given_lines, text_book, text_plan, text_rows
    chorales, book = _tune_corpus(), text_book()
    verses, counts = [read_verse(verse) for verse in _poem('Gute Nacht')[0]], [7, 6] * 4
    bound = "Fremd bin ich ein- _ ge- zo- gen"
    for opening, sung in ((_opening([4] * 6 + [8]), (True,) * 7),
                          (_opening([4] * 8, text=(bound,)), (True,) * 4 + (False,) + (True,) * 3),
                          (_opening([4, 4, 4, 2, 2, 4, 4, 8]), (True,) * 4 + (False,) + (True,) * 3)):
        (line,) = given_lines(book, opening, counts)
        assert line.row == opening.rows[0] and line.sung == sung and len(line.places) == 7
        for seed in range(4):
            plan, fitting = text_plan(book, counts, verses, 2, 'minor', Dice(36, seed), opening=opening)
            assert fitting.scheme() == tuple(counts) and fitting.lines[0].row == opening.rows[0]
            assert plan.given == opening.heights(plan.tonic) and plan.sung[:len(line.row)] == sung
            bar = bar_length(plan.meter)
            assert all((a.pos + a.length) % bar == b.pos for a, b in itertools.pairwise(plan.slots))
            assert text_rows(fitting, verses)[0].replace('_ ', '').startswith("Fremd bin ich ein- ge- zo- gen, Fremd")
    # Ein ganzer Choral bleibt möglich, wenn er so beginnt
    whole = text_plan(book, counts, verses, 2, 'minor', Dice(5, 1))[1]
    assert whole.whole
    opening = Opening.of(first_lines(chorales.tunes[whole.form.chorale], 1))
    assert any(text_plan(book, counts, verses, 2, 'minor', Dice(37, seed), opening=opening)[1].whole
               for seed in range(6))
    for opening, words in ((_opening([4] * 4 + [16]), "Vers 1 hat 7 Silben, Zeile 1 des Anfangs aber 5 Töne"),
                           (_opening([4] * 8, text=("Fremd bin ich ge- zo- gen _ _",)), "Zeile 1 des Anfangs aber 6."),
                           (_opening([4] * 8, text=("_ Fremd bin ich ein- ge- zo- gen",)), "trägt keine Silbe"),
                           (_opening(*[[4] * 6 + [8]] * 8), "Der Anfang reicht schon über 8 gesungene Zeilen")):
        try:
            given_lines(book, opening, counts)
        except MelodyError as error:
            assert words in str(error), str(error)
        else:
            raise AssertionError(words)


@contextlib.contextmanager
def _few_candidates(count=6):
    """compose.py mit wenigen Kandidaten: Was die Tests prüfen, hängt nicht an ihrer Zahl."""
    import compose
    import melody_types
    from melody_model import load_model
    _tune_model()
    if 'selection' not in load_model()[1]:
        raise SkipTest(f"{C.MELODY_MODEL_DIR} ohne Gewichte der Auswahl")
    before = melody_types.CANDIDATES, melody_types.MORE_CANDIDATES
    melody_types.CANDIDATES = melody_types.MORE_CANDIDATES = count
    try:
        yield compose
    finally:
        melody_types.CANDIDATES, melody_types.MORE_CANDIDATES = before


def test_compose_in_every_key_and_mode():
    """Jede Melodie lässt sich ohne Angaben und ohne Einwand setzen: Tonart, Lage, Zeilen, Taktart. Derselbe Aufruf
    gibt dieselbe Datei, eine andere Nummer eine andere Melodie."""
    from harmony import MODES, key_name, key_token
    from melody_input import MelodyOptions, model_knowledge, prepare_melodies
    from melody_plan import HIGHEST, LOWEST
    known, texts = model_knowledge(), []
    with _few_candidates() as compose, tempfile.TemporaryDirectory() as tmp:
        for final in range(12):
            wishes = compose.Wishes((final, list(MODES)[final % 5]))
            invention = compose.invent(wishes, seed=3, number=final + 1)
            texts.append(compose.file_text(invention, wishes, 3, final + 1))
            path = os.path.join(tmp, f'{final}.txt')
            with open(path, 'w', encoding='utf-8') as file:
                file.write(texts[-1])
            _, reports = prepare_melodies([path], MelodyOptions(), known)
            token = key_token(*wishes.key)          # der einzige Hinweis nennt die Tonart
            (note,) = reports[0][1]
            assert note.startswith(f"Tonart: {token} ({key_name(*wishes.key)}), laut Datei."), note
            tune = invention.tune
            assert (tune.tonic % 12, tune.mode) == wishes.key
            assert LOWEST <= tune.tonic + min(tune.pitches) and tune.tonic + max(tune.pitches) <= HIGHEST
            assert compose.objection(tune, known) is None
        assert compose.file_text(compose.invent(wishes, 3, 12), wishes, 3, 12) == texts[-1]
        assert compose.invent(wishes, 3, 13).tune != invention.tune
    assert len(set(texts)) == 12


# Was drei Aufrufe von compose.py mit dem Modell aus docs/results.md ergeben: die Angaben, die Höhen (MIDI) und
# hashlib.sha256 der ganzen Datei. Ein neu trainiertes oder neu kalibriertes Modell ergibt andere Melodien, dann
# wird der Test übersprungen.
FIXED_MODEL = '8fe5cff8ed522651451bbfd40be2fa269c956ba2abb2998a1cfe995a740ad42a'
FIXED_MELODIES = (
    (('G:minor', None, None, None, None),
     '67 67 72 72 70 70 69 72 74 74 67 70 69 67 67 67 67 72 72 70 70 69 66 66 67 67 69 67 67 69 70 69 72 '
     '72 72 65 67 67 69 66 66 67 67 69 67',
     'cef9b624007916361f6d2525956312bbec1d50a5b66d8e324446b096b60daa1c'),
    (('E:phrygian', None, '4', True, None),
     '69 72 71 69 71 69 68 69 71 72 74 69 67 65 64 67 69 71 72 71 69 69 69 64 67 69 71 72 74 71 72 69 67 '
     '65 64',
     '58f41b76ce11dad1160416a7693817419fe85588ec1946f8e0f9591466bf11ab'),
    (('D:minor', None, None, None, 'Wasserfluth'),
     '62 64 65 67 69 67 65 67 69 70 69 69 67 65 64 65 67 69 67 65 64 69 71 72 70 69 69 74 69 62 64 65 67 '
     '65 64 62',
     'eb02c9a81c69ad23f0e776fefcf36e21f171cc719f71fbf368af53eeefda03bb'),
)


def _digest(*names):
    """hashlib.sha256 dieser Dateien des Melodiemodells"""
    import hashlib
    from pathlib import Path
    _tune_model()
    return hashlib.sha256(b''.join((Path(C.MELODY_MODEL_DIR) / name).read_bytes() for name in names)).hexdigest()


def _need_fixed_model():
    if _digest('network.npz', 'model.json') != FIXED_MODEL:
        raise SkipTest(f"{C.MELODY_MODEL_DIR} ist nicht das Modell, zu dem die festgehaltenen Melodien gehören")


def test_compose_gives_the_same_melodies_everywhere():
    """Derselbe Aufruf gibt auf jedem Rechner dieselbe Datei."""
    import hashlib
    import compose
    _need_fixed_model()
    for (key, meter, lines, repeat, title), pitches, digest in FIXED_MELODIES:
        wishes = compose.read_wishes(key, meter, lines, repeat, (title, _poem(title)) if title else (None, ()), 'typisch')
        invention = compose.invent(wishes, seed=20261226)
        found = ' '.join(str(pitch + invention.tune.tonic) for pitch in invention.tune.pitches)
        assert found == pitches, (key, found)
        # Die Prüfsummen gelten der Datei ohne die Angabe des Typs in der Kopfzeile
        text = compose.file_text(invention, wishes, 20261226, 1)
        before = text.replace(' --type typisch', '')
        assert before != text and hashlib.sha256(before.encode('utf-8')).hexdigest() == digest, (key, text)


# Dasselbe für die übrigen Typen, wenn alle Schalter in config.py an sind: Typ -> [(Tonart oder None für „Gute Nacht“
# mit FIXED_READING, die Höhen, hashlib.sha256 der Datei)]. FIXED_WEIGHTS gehört zu types.json.
FIXED_WEIGHTS = 'a1a023af8764048ef167dd2ee2799436b2b18aa9b34c62e3fae2734e4ec3bfd3'
FIXED_READING = """Titel: Gute Nacht
Tonart: Moll
Schlüsselwörter: Mai (3), Liebe (5), Schnee (8)
Bögen: 5-6 steigend bis „Eh’“"""
FIXED_BY_TYPE = {
    'herausragend': (
        ('E:phrygian',
         '64 64 64 69 71 72 71 69 67 67 67 69 67 65 64 64 64 64 69 67 65 64 65 67 69 71 72 72 71 72 69 68',
         '126c76053407c5a8d7676b3181ea33ea824f2ed9af18cab8a31624a802f518ba'),
        (None,
         '67 70 70 69 70 72 74 74 72 70 69 69 67 67 67 64 66 66 67 69 67 67 69 67 65 65 67 69 70 67 70 70 '
         '69 70 72 74 74 72 70 69 69 67',
         'dee8bd2727f99116683314a5d6546acca1419053f0143d1986e6dae86935fbdd'),
    ),
    'eingaengig': (
        ('F:major',
         '77 72 74 72 72 70 69 72 72 74 74 74 72 72 70 72 72 70 69 67 67 65 72 72 70 69 67 67 65',
         '0f1577e22bc4361387a21c379082e8511d8d3a1edaec8accb837966934533cfb'),
    ),
    'schlicht': (
        ('A:minor',
         '69 69 69 71 69 67 66 67 72 72 74 72 71 69 69 69 69 69 71 69 67 69 71 69 71 72 74 72 71 69 71 69',
         '2b3ff9c7f657e200f52a4c21641d7d28b51e1bb798340f6208746ca228da8d54'),
    ),
    'ausdrucksvoll': (
        ('D:dorian',
         '69 65 69 67 72 65 67 64 69 69 69 69 67 65 64 64 71 72 74 74 72 71 69 74 73 74 69 69 67 65 64 62',
         'ffa7000cda64a37d5b5a2ff3460cdd02ddd87e581f5db2c4e42ad6ef95b3ae76'),
    ),
}


def _same_melodies_by_type(kind):
    import hashlib
    from unittest import mock

    import compose
    from poem_readings import read_readings
    _need_fixed_model()
    assert _digest('types.json') == FIXED_WEIGHTS, \
        "types.json ist neu bestimmt: In tests.py gehören dazu neue FIXED_WEIGHTS und FIXED_BY_TYPE"
    switches = {name: True for name in vars(C) if name.startswith('MELODY_') and isinstance(getattr(C, name), bool)}
    for key, pitches, digest in FIXED_BY_TYPE[kind]:
        song = {} if key else {'poem': ('Gute Nacht', _poem('Gute Nacht')),
                               'reading': read_readings(FIXED_READING)['gutenacht']}
        with mock.patch.multiple(C, **switches):
            wishes = compose.read_wishes(key, **song, kind=kind)
            invention = compose.invent(wishes, seed=20261227)
        found = ' '.join(str(pitch + invention.tune.tonic) for pitch in invention.tune.pitches)
        text = compose.file_text(invention, wishes, 20261227, 1)
        assert (found, hashlib.sha256(text.encode('utf-8')).hexdigest()) == (pitches, digest), (kind, key, text)


def test_compose_gives_the_same_outstanding_melodies():
    _same_melodies_by_type('herausragend')


def test_compose_gives_the_same_catchy_melodies():
    _same_melodies_by_type('eingaengig')


def test_compose_gives_the_same_simple_melodies():
    _same_melodies_by_type('schlicht')


def test_compose_gives_the_same_expressive_melodies():
    _same_melodies_by_type('ausdrucksvoll')


def test_compose_rejects_known_melodies():
    """Die Melodie eines Chorals fällt durch, auch versetzt und in anderer Tonart."""
    from melody_plan import borrowed_plan
    chorales = _tune_corpus()
    with _few_candidates() as compose:
        for number, shift in ((17, 0), (100, 3)):
            plan = borrowed_plan(number, tonic=chorales.tunes[number].tonic + shift)
            reason = compose.objection(plan.tune(chorales.tunes[number].pitches), compose.chorale_knowledge())
            assert reason.startswith('verwandt mit '), reason


def test_compose_rejects_leaps_that_no_chorale_takes():
    """Kein Choral springt weiter als eine Oktave, um eine große Septime oder um eine kleine abwärts. Was das tut,
    fällt durch: in der Zeile, zwischen zweien und vom Wiederholungszeichen zurück an den Anfang."""
    from data_prep import ORIGINAL_KEY, load_raw_dataset
    from melody_notes import Tune, make_slots
    from token_format import token_to_midi
    chorales = _tune_corpus()
    assert {-12, 12, 10} <= chorales.steps <= set(range(-12, 13)) - {-11, -10, 11}
    sounding = [[token_to_midi(token.rstrip('^')) for token in source.split() if token[0] in 'ABCDEFG' and ':' not in token]
                for source, _ in load_raw_dataset()[ORIGINAL_KEY::12]]
    assert {b - a for row in sounding for a, b in zip(row, row[1:])} <= chorales.steps
    with _few_candidates() as compose:
        for pitches, repeats, words in (((0, 2, 4, 5, 2, 0), (), None), ((0, 15, 4, 5, 2, 0), (), 'um 15 Halbtöne aufw'),
                                        ((0, 2, 4, -6, 2, 0), (), 'um 10 Halbtöne abw'), ((13, 7, 0, 5, 2, 0), (), None),
                                        ((13, 7, 0, 5, 2, 0), ((0, 2),), 'um 13 Halbtöne aufw')):
            slots = make_slots([[(pos, 4, end) for pos in (0, 4, 8)] for end in (pitches[2], pitches[5])], (4, 4))
            tune = Tune(slots, pitches, 'major', (4, 4), 60, repeats)
            reason = compose.objection(tune, compose.chorale_knowledge()) or ''
            assert ('Sprung' in reason) == (words is not None) and (words or '') in reason, (pitches, reason)


def test_compose_sets_a_poem():
    """Zu einem Gedicht: Jede Silbe hat einen Ton, und ein Ton ohne eigene Silbe wiederholt den vorigen nicht."""
    from melody_input import parse_token_text
    from syllables import read_row, read_verse
    with _few_candidates() as compose:
        for title, whole in (('Gute Nacht', True), ('Wasserfluth', False)):
            stanzas = _poem(title)
            wishes = compose.read_wishes('D:minor', poem=(title, stanzas))
            assert compose.text_objections(wishes) == []
            invention = compose.invent(wishes, 0, 1)
            assert invention.fitting.whole == whole
            melody = parse_token_text(compose.file_text(invention, wishes, 0, 1))
            assert (melody.title, melody.author) == (title, compose.AUTHOR)
            rows = [read_row(row) for row in melody.text]
            syllables = sorted(word.syllables[index] for row in rows for _, word, index in row)
            assert syllables == sorted(part for verse in stanzas[0] for word in read_verse(verse)
                                       for part in word.syllables)
            pitches, sung = invention.tune.pitches, invention.plan.sung
            assert sum(sung) == len(rows[0]) and sung[0]
            assert not any(a == b for a, b, syllable in zip(pitches, pitches[1:], sung[1:]) if not syllable)
            text = '\n'.join(compose.report(invention, wishes))
            assert "alle Betonungen liegen richtig" in text and "passen die Strophen 2, 3 und 4" in text


READING = """# ein Kommentar
Titel: Abend
Lage: Einer steht am Fenster,
  und es wird dunkel.
Tonart: Dorisch
Schlüsselwörter: Mond (1), Nacht (2, 4)
Bögen: 1-2, 3-4 steigend bis „Haus“
Betonung: Der *Mond ~geht *auf

Titel: Leer
"""


def test_poem_readings_by_hand():
    """Eine Lesart: ihre Felder, fortgesetzte Zeilen, die Stellen ihrer Wörter, eigene Betonungen vor geschriebenen."""
    from poem_readings import PoemReading, Wish, read_readings
    from syllables import read_verse
    found = read_readings(READING)
    assert list(found) == ['abend', 'leer'] and found['leer'] == PoemReading('Leer')
    reading = found['abend']
    assert reading == PoemReading('Abend', 'Einer steht am Fenster, und es wird dunkel.', 'dorian',
                                  ((1, 'Mond'), (2, 'Nacht'), (4, 'Nacht')), ((1, 2, None), (3, 4, 'Haus')),
                                  ('Der *Mond ~geht *auf',))
    stanzas = (('Der Mond geht auf,', 'Die stille Nacht,'), ('Der *Mond geht auf,', 'Mein altes Haus, dein Haus.'))
    assert reading.stressed(stanzas) == (('Der *Mond ~geht *auf', 'Die stille Nacht,'), stanzas[1])
    verses = [read_verse(verse) for verse in ('Der Mond geht auf,', 'Die Mitternacht, die Nacht,',
                                              'Mein altes Haus,', 'dein Haus, die Nacht')]
    # Ein Wort im Inneren eines längeren zählt nicht; der Bogen gilt für beide Verse, das Wort kann in jedem stehen
    assert reading.wishes(verses) == (Wish(0, 0, ((0, 1),), 'Mond'), Wish(1, 1, ((1, 5),), 'Nacht'),
                                      Wish(3, 3, ((3, 3),), 'Nacht'), Wish(2, 3, ((2, 3), (3, 1)), 'Haus', arc=True))
    # Angaben zu Versen, die es nicht gibt, gehören zur Doppelstrophe
    assert reading.wishes(verses[:2]) == (Wish(0, 0, ((0, 1),), 'Mond'), Wish(1, 1, ((1, 5),), 'Nacht'))


def test_poem_readings_say_what_is_wrong():
    from melody_input import MelodyError
    from poem_readings import read_readings
    from syllables import read_verse
    for row, words in (('Mond (1)', "keine Zeile einer Lesart"), ('Ton: Dur', "keine Zeile einer Lesart"),
                       ('Tonart: H', "kein Modus"), ('Schlüsselwörter: Mond', "„Mond“ nicht lesbar"),
                       ('Schlüsselwörter: Mond (0)', "nicht lesbar"), ('Bögen: 2-1', "„2-1“ nicht lesbar"),
                       ('Bögen: Mond', "nicht lesbar")):
        try:
            read_readings(f"Titel: A\n{row}")
        except MelodyError as error:
            assert words in str(error), str(error)
        else:
            raise AssertionError(row)
    for text, words in (("Lage: hier", "beginnt mit einer Zeile 'Titel:'"),
                        ("Titel: A\nSchlüsselwörter: Mond (1)", "„Mond“, aber in Vers 1 steht das Wort nicht")):
        try:
            read_readings(text)['a'].wishes([read_verse('Die Sonne')])
        except MelodyError as error:
            assert words in str(error), str(error)
        else:
            raise AssertionError(text)


def test_poem_readings_inside_the_text():
    """Die Zeilen einer Lesart dürfen beim Gedicht stehen; das Gedicht bleibt dabei, was es ist."""
    from poem_readings import apart
    from text_plan import read_poems
    poem = "Titel: Abend\n\nDer Mond geht auf,\nDie stille Nacht,\n\nMein altes Haus\n"
    assert apart(poem) == (poem, {})
    head, _, body = poem.partition('\n')
    text, readings = apart(f"{head}\nTonart: Moll\nBögen: 1-2\n  steigend bis Nacht\n{body}")
    assert read_poems(text) == read_poems(poem) and len(text.split('\n')) == len(poem.split('\n')) + 3
    assert readings['abend'].mode == 'minor' and readings['abend'].arcs == ((1, 2, 'Nacht'),)
    text, readings = apart("Schlüsselwörter: Mond (1)\nDer Mond geht auf")
    assert read_poems(text) == [(None, (('Der Mond geht auf',),))] and readings[''].keywords == ((1, 'Mond'),)


def test_poem_readings_of_the_examples():
    """Jedes geeignete Gedicht hat eine Lesart, und ihre Angaben passen zu ihm: Die Wörter stehen, wo sie es sagt, ihre
    Betonungen gehören zu Versen, sie macht aus keinem geeigneten Gedicht ein ungeeignetes."""
    from pathlib import Path

    import compose
    from poem_readings import beside, reading_of, read_readings
    from syllables import letters, plain, read_verse
    from text_plan import read_poems, text_book, unsuitable
    _tune_corpus()
    count, double = 0, []
    for path in sorted(Path('examples/gedichte').glob('*.txt')):
        poems = read_poems(path.read_text(encoding='utf-8'))
        known = read_readings(beside(path).read_text(encoding='utf-8')) if beside(path).exists() else {}
        assert set(known) <= {letters(title or '') for title, _ in poems}, path
        for title, stanzas in poems:
            reading, first = reading_of(path, title), [read_verse(verse) for verse in stanzas[0]]
            if unsuitable(first, text_book(True)):
                continue
            count += 1
            assert reading and reading.mode and reading.situation and reading.keywords, title
            verses = {letters(verse) for stanza in stanzas for verse in stanza}
            assert {letters(plain(verse)) for verse in reading.verses} <= verses, title
            sung = compose.sung_stanzas(stanzas, reading)
            assert not unsuitable([read_verse(verse) for verse in sung[0]], text_book(True)), title
            reading.wishes([read_verse(verse) for verse in sung[0]])
            if len(stanzas) % 2 == 0 and len(stanzas[0]) + len(stanzas[1]) <= 8:
                pair = [read_verse(verse) for verse in compose.sung_stanzas(stanzas, reading, double=True)[0]]
                if not unsuitable(pair, text_book(True)):
                    reading.wishes(pair)
                    double.append(title)
    assert count == 31 and len(double) == 9, (count, double)


def _sung_poem(rows, ends, start, verses, wishes=(), melodies=None, repeats=(), sung=None):
    """Verse auf einem Gerüst von Hand: rows: je Zeile (Stelle im Takt, Dauer) der Töne; sung: je Zeile, welche davon
    eine Silbe tragen, sonst alle."""
    from melody_plan import Form, make_plan
    from sung_text import SungText
    from syllables import read_verse
    from text_plan import Fitting, SungLine
    melodies = melodies or tuple(range(len(rows)))
    sung = sung or [(True,) * len(row) for row in rows]
    form = Form(0, (4, 4), tuple(map(tuple, rows)), tuple(range(len(rows))), tuple(melodies), tuple(repeats))
    plan = make_plan(rows, ends, start, melodies, 'major', (4, 4), 60, repeats, (0,) * (len(rows) + 1))
    lines = tuple(SungLine(0, tuple(row), own, (2,) * sum(own)) for row, own in zip(rows, sung))
    stanzas = {number: [read_verse(verse) for verse in stanza] for number, stanza in verses.items()}
    return SungText(plan, Fitting(form, lines, True), stanzas, wishes)


def test_sung_text_end_syllables():
    """Kein Sprung aufwärts auf die unbetonte Silbe nach einer betonten im selben Wort, in keiner gesungenen Strophe.
    Teile mit Wiederholungszeichen und Zeilen, die eine frühere wiederholen, stehen nur einmal in den Noten."""
    import numpy as np

    from sung_text import end_syllables, syllable_notes, word_at
    from syllables import read_verse
    words = read_verse('Fremd bin ich *ein|ge|*zo|gen')
    assert end_syllables(words) == [4, 6] and end_syllables(read_verse('Der Mond geht auf')) == []
    assert ''.join(word_at(words, 6).syllables) == 'eingezogen'
    assert syllable_notes((True, False, True, True, False)) == [[0, 1], [2], [3, 4]]
    row = [(0, 4), (4, 4), (8, 4), (12, 4)]
    text = _sung_poem([row] * 2, [0, 0], 0, {1: ['Liebe Sonne', 'Mond und Sterne'], 3: ['Mond und Sterne', 'Liebe Leute']})
    # Strophe 1 hat Endsilben auf den Tönen 1 und 3, dann auf 7, Strophe 3 auf 3, dann auf 5 und 7
    assert text.leaps == (False, True, False, True, False, True, False, True)
    drawn = np.array([[0, 2, 0, 0, 0, 4, 0, 0], [0, 3, 0, 0, 0, 2, -3, 0]])
    assert [np.flatnonzero(row).tolist() for row in text.leaping(drawn)] == [[5], [1, 7]]
    leaps, wishes = text.missed(drawn[1])
    assert [(number, verse, ''.join(word.syllables)) for number, verse, word in leaps] == [
        (1, 0, 'Liebe'), (1, 1, 'Sterne'), (3, 1, 'Leute')] and wishes == []
    # Dieselbe Melodie für beide Verse: als Wiederholung und als ausgeschriebene Zeile
    verses = {1: ['Mond und Sonne', 'Liebe Sterne']}
    text = _sung_poem([row], [0], 0, verses, repeats=[(0, 0)])
    assert text.leaps == (False, True, False, True)
    text = _sung_poem([row] * 2, [0, 0], 0, verses, melodies=(0, 0))
    assert text.plan.copied and text.leaps == (False, True, False, True) + (False,) * 4


def test_sung_text_keywords():
    """Ein Schlüsselwort trägt die Eins, den längsten oder den höchsten Ton seines Verses, und zwar seine betonte
    Silbe allein. Die ersten beiden sieht man dem Gerüst an."""
    import numpy as np

    from poem_readings import Wish
    plain, dotted = [(0, 4), (4, 4), (8, 4), (12, 4)], [(4, 4), (8, 8), (0, 4), (4, 4)]

    def wish(verse, syllable, word):
        return Wish(verse, verse, ((verse, syllable),), word)
    wishes = [wish(0, 0, 'Liebe'), wish(0, 2, 'Sonne'), wish(1, 1, 'und'), wish(1, 2, 'Sterne'), wish(1, 0, 'Mond'),
              Wish(0, 1, ((0, 2), (1, 2)), 'Bogen', arc=True)]
    text = _sung_poem([plain, dotted], [0, 0], 0, {1: ['Liebe Sonne', 'Mond und Sterne']}, wishes)
    # auf der Eins „Liebe“ und „Sterne“, am längsten „und“; ein Bogen will immer den höchsten Ton
    assert text.framed == [wishes[0], wishes[2], wishes[3]]
    assert [peak.wish for peak in text.peaks] == [wishes[1], wishes[4], wishes[5]]
    assert text.summits() == (((((2,), (0, 1, 3))),), (((4,), (5, 6, 7)),),
                              (((2,), (0, 1, 3, 4, 5, 6, 7)), ((6,), (0, 1, 2, 3, 4, 5, 7))))
    drawn = np.array([[0, 2, 4, 0, 2, 0, 1, 0], [0, 4, 4, 0, 2, 2, 5, 0], [0, 1, 2, 0, 3, 0, 4, 0]])
    assert text.peaking(drawn).tolist() == [[True, True, True], [False, False, True], [True, False, True]]
    assert text.missed(drawn[1])[1] == [wishes[1], wishes[4]]
    # Eine betonte Silbe auf zwei Tönen: Es genügt, dass einer davon der höchste ist
    text = _sung_poem([dotted], [0], 0, {1: ['Der Sonne']}, [wish(0, 1, 'Sonne')], sung=[(True, True, False, True)])
    assert text.framed and not text.peaks
    text = _sung_poem([[(4, 4), (8, 4), (12, 4), (0, 8)]], [0], 0, {1: ['Der Sonne']}, [wish(0, 1, 'Sonne')],
                      sung=[(True, True, False, True)])
    assert text.summits() == ((((1, 2), (0, 3)),),)
    assert text.peaking(np.array([[0, 2, 5, 0], [5, 2, 5, 0]])).tolist() == [[True], [False]]
    # Anfangston und Schlusstöne stehen fest: Liegt einer ebenso hoch, bekommt das Wort den höchsten Ton nicht mehr
    row, verses = [(4, 4), (8, 4), (12, 4), (0, 4)], {1: ['Fremd bin ich nun', 'gar von der Eh’']}
    first, arc = wish(0, 0, 'Fremd'), Wish(0, 1, ((1, 3),), 'Eh’', arc=True)
    for start, ends, number in ((0, [2, 4], 1), (2, [2, 4], 1), (3, [2, 4], 0), (3, [2, 3], 1), (5, [7, 4], 2)):
        assert _sung_poem([row] * 2, ends, start, verses, [first, arc]).ruled_out() == number, (start, ends)
    assert _sung_poem([row] * 2, [2, 4], 0, verses, [wish(0, 1, 'bin')]).ruled_out() == 0


def test_text_fixed_notes_leave_room_for_keywords():
    """„Fremd“ steht auf dem Anfangston, „Eh’“ auf einem Schlusston: Beide werden so gezogen, dass kein Wort der Lesart um
    seinen Gipfel kommt. Was schon passt, bleibt, wie es ohne Lesart gezogen würde."""
    import compose
    from melody_model import Dice
    from melody_plan import plan_book
    from poem_readings import reading_of
    _tune_corpus()
    wishes = compose.read_wishes('G:minor', poem=('Gute Nacht', _poem('Gute Nacht')), kind='herausragend',
                                 reading=reading_of('examples/gedichte/winterreise.txt', 'Gute Nacht'))
    assert {wish.word for wish in wishes.keywords} >= {'Fremd', 'Eh’'}
    for number in range(8):
        ((plan, fitting),) = wishes.plans(Dice(4, number), (Dice(4, 0), number))
        assert wishes.sung(plan, fitting).ruled_out() == 0, number
    book, form = plan_book(True), fitting.form

    def drawn(misses=None):
        return [book.draw_fixed(form, 7, 'minor', Dice(4, number), misses=misses) for number in range(8)]
    plain, lowest = drawn(), drawn(lambda tonic, ends, start: start + 99)
    assert drawn(lambda *fixed: 0) == plain
    assert lowest != plain and all(low[2] <= first[2] for low, first in zip(lowest, plain))


def test_text_every_suggestion_has_its_own_frame():
    """Vorschläge mit verschiedenen Nummern bekommen verschiedene ganze Choräle, gleiche Rhythmen zusammen gezählt;
    sind sie aufgebraucht, geht es Vers für Vers weiter."""
    from melody_model import Dice
    from syllables import read_verse
    from text_plan import fittings, text_book
    _tune_corpus()

    def frame(found):
        return found.form.meter, found.form.repeats, tuple((line.row, line.sung) for line in found.lines)
    for title, least in (('Gute Nacht', 5), ('Rast', 1)):
        verses = [read_verse(verse) for verse in _poem(title)[0]]
        counts = [sum(len(word.syllables) for word in words) for words in verses]
        found = [fittings(text_book(True), counts, verses, Dice(3, number), turn=(Dice(3, 0), number))
                 for number in range(20)]
        whole = sum(fitting.whole for fitting in found)
        assert least <= whole < 20 and all(fitting.whole for fitting in found[:whole]), (title, whole)
        assert len(set(map(frame, found[:whole]))) == whole and len(set(map(frame, found[whole:]))) > 1, title
        # Welches Gerüst als zweites kommt, hängt am Seed und nicht am Würfel des Vorschlags
        if whole > 1:
            assert frame(fittings(text_book(True), counts, verses, Dice(9), turn=(Dice(3, 0), 1))) == frame(found[1])


def test_compose_follows_a_reading():
    """Zu einem Gedicht mit Lesart: Der Modus kommt aus ihr, ihre Wörter liegen fast immer, wo sie sollen, und keine
    unbetonte Endsilbe wird mit einem Sprung aufwärts erreicht, außer die Meldung nennt sie."""
    from poem_readings import reading_of
    kept = asked = 0
    with _few_candidates(64) as compose:
        for title, double in (('Wasserfluth', False), ('Die Krähe', False), ('Der Lindenbaum', True)):
            reading = reading_of('examples/gedichte/winterreise.txt', title)
            wishes = compose.read_wishes(None, poem=(title, _poem(title)), reading=reading, double=double)
            assert wishes.key == (compose.USUAL_FINALS[reading.mode], reading.mode)
            assert len(wishes.stanzas[0]) == 4 * (1 + double) and wishes.keywords
            invention = compose.invent(wishes, 2)
            leaps, missed = invention.sung.missed(invention.tune.pitches)
            text = '\n'.join(compose.report(invention, wishes))
            assert bool(leaps) == ("nicht zu vermeiden: ein Sprung aufwärts" in text)
            asked, kept = asked + len(wishes.keywords), kept + len(wishes.keywords) - len(missed)
            assert f"Schlüsselwörter mit dem höchsten oder längsten Ton oder auf der Eins: " in text
            assert not wishes.meter and 'doppelt' in compose.wish_words(wishes) or not double
        assert kept >= 0.7 * asked, (kept, asked)
        # „typisch“ sieht von der Lesart ab
        plain = compose.read_wishes('D:minor', poem=(title, _poem(title)), reading=reading, kind='typisch')
        assert plain.reading is None and plain.stanzas == _poem(title) and compose.invent(plain).sung is None


def test_compose_says_what_is_wrong():
    from melody_input import MelodyError
    with _few_candidates() as compose:
        poems = [('Eins', (('Ein Vers',),)), ('Zwei', (('Noch einer',),))]
        assert compose.pick_poem(poems, 'ZWEI!') == poems[1] and compose.pick_poem(poems[:1]) == poems[0]
        for call, words in (
                (lambda: compose.pick_poem([]), "keinen Vers"),
                (lambda: compose.pick_poem(poems), "2 Gedichte; --poem nennt eines: Eins, Zwei."),
                (lambda: compose.pick_poem(poems, 'Zwo'), "Gemeint ist vielleicht „Zwei“"),
                (lambda: compose.read_wishes('H:major'), "ist keine Tonart"),
                (lambda: compose.read_wishes('C:major', meter='3'), "ist keine Taktart"),
                (lambda: compose.read_wishes('C:major', lines='8.x'), "Strophenmaß wie 8.7.8.7"),
                (lambda: compose.read_wishes('C:major', lines='4', poem=poems[0]), "Lass --lines weg"),
                (lambda: compose.invent(compose.read_wishes('C:major', meter='5/4')), "Es gibt 4/4 und 3/4"),
                (lambda: compose.invent(compose.read_wishes('C:major', lines='30.30.30.30')),
                 "Zu 30.30.30.30 Silben")):
            try:
                call()
            except MelodyError as error:
                assert words in str(error), str(error)
            else:
                raise AssertionError(words)
        wishes = compose.read_wishes('D:minor', poem=('Erlkönig', _poem('Erlkönig')))
        assert "in Vers 1 (" in compose.text_objections(wishes)[0]
        assert compose.read_wishes('C:major', lines='8.7.8.7').scheme == (8, 7, 8, 7)
        assert compose.read_wishes('C:major', lines='6').lines == 6


def test_compose_command_line():
    """Die Datei nennt den Aufruf, der sie noch einmal erzeugt; eine vorhandene mit anderem Inhalt bleibt stehen."""
    import shlex
    from pathlib import Path
    with _few_candidates() as compose, tempfile.TemporaryDirectory() as tmp:
        out = io.StringIO()

        def run(*args):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                try:
                    compose.main([*args, '--output-dir', tmp])
                except SystemExit as stop:
                    return str(stop.code)
        assert run('--key', 'G:minor', '--lines', '8.7.8.7', '--seed', '5', '--count', '2') is None
        files = sorted(Path(tmp).iterdir())
        assert [path.name for path in files] == [
            f'g-moll-8-7-8-7-{C.MELODY_TYPE}-seed5-{number}.txt' for number in (1, 2)]
        text = files[1].read_text(encoding='utf-8')
        call = shlex.split(text.split('\n')[1].lstrip('# '))
        assert call[call.index('--type') + 1] == C.MELODY_TYPE
        assert call[:2] == ['python', 'compose.py'] and call[-2:] == ['--number', '2']
        files[1].unlink()
        assert run(*call[2:]) is None and files[1].read_text(encoding='utf-8') == text
        files[1].write_text('meins', encoding='utf-8')
        assert '--overwrite' in run(*call[2:]) and files[1].read_text(encoding='utf-8') == 'meins'
        assert run(*call[2:], '--overwrite') is None and files[1].read_text(encoding='utf-8') == text
        poem = ('--key', 'D:minor', '--type', 'typisch', '--text', 'examples/gedichte/erlkoenig.txt')
        assert "--force" in run(*poem) and len(list(Path(tmp).iterdir())) == 2
        assert run(*poem, '--force') is None and "verkehrt betont" in out.getvalue()
        assert '--force' in (Path(tmp) / 'd-moll-erlkoenig-typisch-seed0-1.txt').read_text(encoding='utf-8')
        # Ein Text aus dem Projekt (text_library.py): Die Lesart nennt den Modus, die Datei den Aufruf ohne --text
        before = set(Path(tmp).iterdir())
        assert run('--poem', 'wasserfluth', '--count', '1') is None
        path, = set(Path(tmp).iterdir()) - before
        text = path.read_text(encoding='utf-8')
        call = shlex.split(text.split('\n')[1].lstrip('# '))
        assert '--text' not in call and call[call.index('--poem') + 1] == 'Wasserfluth'
        assert text.count("Bach schlösse") == 0 and "Bach schlösse die Zeilen wohl auf " in out.getvalue()
        path.unlink()
        assert run(*call[2:]) is None and path.read_text(encoding='utf-8') == text
        assert "Gemeint ist vielleicht „Wasserfluth“" in run('--poem', 'Wasserflut')
        out.truncate(0)
        assert run('--texts', 'volkslieder röslein') is None
        assert out.getvalue().lstrip('\0').splitlines()[0] == "Volkslieder: 1 Text, 1 geeignet"
        assert run('--key', 'D:minor', '--seed', '-1') == '2' and "keine ganze Zahl ab 0" in out.getvalue()


def test_compose_command_line_with_a_reading():
    """Neben dem Gedicht liegt seine Lesart: Sie ersetzt --key, und es entstehen drei Vorschläge. --no-reading sieht von
    ihr ab, --double fasst je zwei Strophen zusammen."""
    from pathlib import Path
    with _few_candidates() as compose, tempfile.TemporaryDirectory() as tmp:
        poem, out = Path(tmp) / 'lied.txt', Path(tmp) / 'melodien'
        stanzas = ['\n'.join(stanza) for stanza in _poem('Wasserfluth')]
        poem.write_text("Titel: Wasserfluth\n\n" + '\n\n'.join(stanzas), encoding='utf-8')
        poem.with_suffix('.lesarten').write_text("Titel: Wasserfluth\nTonart: Moll\nSchlüsselwörter: Schnee (2)",
                                                 encoding='utf-8')

        def run(*args):
            """(Fehlermeldung oder None, was die Kommandozeile sagt, die neuen Dateien)"""
            said, before = io.StringIO(), set(out.glob('*'))
            with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
                try:
                    stopped = compose.main([*args, '--output-dir', str(out)])
                except SystemExit as stop:
                    stopped = str(stop.code)
            return stopped, said.getvalue(), sorted(path.name for path in set(out.glob('*')) - before)
        name = f'g-moll-wasserfluth-{C.MELODY_TYPE}-seed0-'
        stopped, said, files = run('--text', str(poem))
        assert stopped is None and files == [f'{name}{number}.txt' for number in (1, 2, 3)]
        assert said.count("Schlüsselwörter mit dem höchsten oder längsten Ton oder auf der Eins: ") == 3
        stopped, said, files = run('--text', str(poem), '--double', '--count', '1')
        assert stopped is None and files == [name.replace('-wasserfluth-', '-wasserfluth-doppelt-') + '1.txt'], files
        assert '--double --seed 0' in (out / files[0]).read_text(encoding='utf-8')
        assert "Es fehlt eine Tonart" in run('--text', str(poem), '--no-reading')[0]
        stopped, said, files = run('--text', str(poem), '--no-reading', '--key', 'D:minor', '--count', '1')
        assert stopped is None and len(files) == 1 and "Schlüsselwörter" not in said
        poem.write_text("Titel: Wasserfluth\n\n" + '\n\n'.join(stanzas[:3]), encoding='utf-8')
        assert "Das Gedicht hat 3." in run('--text', str(poem), '--double')[0]
        assert "gehören zu --poem oder --text" in run('--key', 'D:minor', '--double')[0]


def _said(function, *args):
    """(Fehlermeldung oder None, was dabei auf der Kommandozeile steht)"""
    said = io.StringIO()
    with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
        try:
            stopped = function(*args)
        except SystemExit as stop:
            stopped = str(stop.code)
    return stopped, said.getvalue()


def test_compose_openings_command_line():
    """--openings schreibt die ersten Zeilen der Melodien, die derselbe Aufruf ohne --openings gibt. Mit --continue
    beginnen neue Melodien mit einer solchen Datei, mit --keep nur mit ihren ersten Zeilen."""
    import shlex
    from pathlib import Path
    from melody_input import melody_source, parse_token_text
    from melody_notes import first_lines, read_tune

    def tune_in(path):
        melody = parse_token_text(path.read_text(encoding='utf-8'))
        return melody, read_tune(melody_source(melody), melody.repeats)

    def lines_of(tune, count):
        tune = first_lines(tune, count)
        return [(slot.pos, slot.length, slot.left, tune.tonic + pitch) for slot, pitch in zip(tune.slots, tune.pitches)]
    with _few_candidates() as compose, tempfile.TemporaryDirectory() as tmp:
        def run(*args):
            before = set(Path(tmp).iterdir())
            stopped, said = _said(compose.main, [*args, '--output-dir', tmp])
            assert stopped is None, stopped
            return said, sorted(set(Path(tmp).iterdir()) - before)
        whole = run('--key', 'G:minor', '--seed', '5', '--count', '3')[1]
        said, begun = run('--key', 'G:minor', '--seed', '5', '--openings', '--keep', '2')
        assert [path.name for path in begun] == [
            f'g-moll-{C.MELODY_TYPE}-seed5-{number}-anfang.txt' for number in range(1, compose.OPENINGS + 1)]
        assert said.count("g-Moll, ") == said.count(" | ") == compose.OPENINGS
        for path, opening in zip(whole, begun):
            tune, first = tune_in(path)[1], tune_in(opening)[1]
            assert len(first.lines) == 2 and lines_of(first, 2) == lines_of(tune, 2)
            assert first.repeats == first_lines(tune, 2).repeats

        # Die Datei nennt den Aufruf, mit dem es weitergeht, und den, der die Melodie noch einmal schreibt
        rows = begun[0].read_text(encoding='utf-8').split('\n')
        onward, again = (shlex.split(rows[number].lstrip('# ')) for number in (1, 3))
        assert onward[2:4] == ['--continue', str(begun[0])] and again[-4:] == ['--seed', '5', '--number', '1']
        said, new = run(*onward[2:])
        assert len(new) == compose.SUGGESTIONS and said.count("Zeilen 1 bis 2 waren vorgegeben") == len(new)
        melodies = [tune_in(path)[1] for path in new]
        assert len(set(melodies)) == len(new) and tune_in(whole[0])[1] not in melodies
        for tune in melodies:
            assert lines_of(tune, 2) == lines_of(tune_in(begun[0])[1], 2) and len(tune.lines) > 2
        melody = tune_in(new[1])[0]
        assert (melody.title, melody.author) == (
            "Erfundene Melodie in g-Moll, Seed 0, Nr. 2, mit vorgegebenem Anfang", compose.AUTHOR)

        # Den Rest einer ganzen Melodie neu erfinden, und derselbe Aufruf gibt dieselbe Datei
        (path,) = run('--continue', str(new[1]), '--keep', '3', '--count', '1', '--seed', '8', '--type', 'schlicht')[1]
        assert path.name == f'{new[1].stem}-weiter-ab-zeile-4-g-moll-schlicht-seed8-1.txt'
        assert lines_of(tune_in(path)[1], 3) == lines_of(tune_in(new[1])[1], 3)
        text = path.read_text(encoding='utf-8')
        path.unlink()
        assert run(*shlex.split(text.split('\n')[1].lstrip('# '))[2:])[1] == [path]
        assert path.read_text(encoding='utf-8') == text

        # Eine Zeile von Hand, ohne Tonart und ohne Fermate, mit Titel, Namen und Text
        own = Path(tmp) / 'eigene.txt'
        own.write_text("Titel: Lied\nVerfasser: N. N.\nText: Fremd bin ich ein- ge- zo- _ gen\n4/4\n"
                       "D4 _ _ _ | G4 _ _ _ A4 _ _ _ B-4 _ _ _ A4 _ _ _ | G4 _ _ _ F#4 _ _ _ G4 _ _ _ _ _ _ _\n",
                       encoding='utf-8')
        (path,) = run('--continue', str(own), '--key', 'G:minor', '--count', '1')[1]
        melody, tune = tune_in(path)
        assert (melody.title, melody.author) == ('Lied', f'N. N. (Anfang), {compose.AUTHOR}')
        assert melody.text == ["Fremd bin ich ein- ge- zo- _ gen"]
        assert [tune.tonic + pitch for pitch in tune.lines[0]] == [62, 67, 69, 70, 69, 67, 66, 67]
        (path,) = run('--continue', str(own), '--text', 'examples/gedichte/winterreise.txt', '--poem', 'Gute Nacht',
                      '--no-reading', '--key', 'G:minor', '--count', '1')[1]
        melody = tune_in(path)[0]
        assert melody.title == 'Gute Nacht' and melody.text[0].startswith("Fremd bin ich ein- ge- zo- _ gen, Fremd")


def test_compose_says_what_is_wrong_with_an_opening():
    from pathlib import Path
    quarters = "G4 _ _ _ | A4 _ _ _ B-4 _ _ _ C5 _ _ _ B-4 _ _ _ | A4 _ _ _ G4 _ _ _"
    with _few_candidates() as compose, tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'anfang.txt'
        for text, args, words in (
                (f"4/4 G:minor {quarters} F#4^ _ _ _ _ _ _ _", ('--keep', '2'), "--keep 2: Die Melodie hat eine Zeile"),
                (f"4/4 G:minor {quarters} F#4^ _ _ _ _ _ _ _", ('--keep', '0'), "Mindestens eine Zeile"),
                (f"4/4 G:minor {quarters} F#4^ _ _ _ _ _ _ _", ('--meter', '3/4'), "im 4/4-Takt: Lass --meter weg"),
                (f"4/4 G:minor {quarters} F#4^ _ _ _ _ _ _ _", ('--lines', '1'), "So viele Zeilen hat schon"),
                (f"4/4 G:minor {quarters} F#4^ _ _ _ _ _ _ _", ('--openings',), 'not allowed with argument'),
                (f"4/4 {quarters} F#4^ _ _ _ _ _ _ _", (), "Es fehlt die Tonart: --key, etwa G:minor."),
                (f"6/8 G:minor G4 _ _ _ _ _ A4 _ _ _ _ _ | B-4 _ _ _ _ _ A4^ _ _ _ _ _", (), "Im 6/8-Takt gibt es"),
                (f"4/4 G:minor {quarters} F#4 _ _ _ R _ _ _ | G4^ _ _ _ _ _ _ _", (), "enthält eine Pause"),
                (f"4/4 G:minor {quarters} F#4 _ _ _ | G4^ _ _ _ _ _ _ _", (), "Nach dem 8. Ton steht ein Taktstrich"),
                (f"4/4 G:minor {quarters} F#3^ _ _ _ _ _ _ _", (), "reicht von F#3 bis C5; erfundene Melodien liegen"),
                (f"4/4 G:minor {quarters} F#4 _ _ _ F5^ _ _ _", (),
                 "Im Anfang steht ein Sprung um 11 Halbtöne aufwärts"),
                ("4/4 G:minor " + "G4 _ _ _ A4 _ _ _ " * 9 + "G4^ _ _ _", (), "Zeile 1 ist 19 Schläge lang"),
                ("4/4 G:minor G4 _ _ _ A4 _ _ _ B-4 _ _ _ A4 _ _ _ | G4 _ _ _ F#4 _ _ _ G4^ _ _ _ _ _", (),
                 "nach einer Zeile ginge es auf Schlag 4,5 weiter. Es passt, wenn der letzte Ton einen Schlag dauert, "
                 "nicht 1,5 Schläge.")):
            path.write_text(text, encoding='utf-8')
            stopped, said = _said(compose.main, ['--continue', str(path), *args, '--output-dir', tmp])
            assert words in f"{stopped} {said}", (words, stopped, said)
        assert list(Path(tmp).iterdir()) == [path]
        stopped, _ = _said(compose.main, ['--key', 'G:minor', '--keep', '2', '--output-dir', tmp])
        assert stopped == "--keep gehört zu --continue oder --openings."


def test_compose_leaves_the_given_lines_alone():
    """Was der Typ meidet, gilt nur für die neuen Zeilen: Ein Extrem in einer vorgegebenen verwirft die Melodie nicht,
    dasselbe in einer neuen schon."""
    from melody_check import Excuses, extremes
    from melody_input import MelodyOptions, apply_options, parse_token_text
    from melody_types import rules
    with _few_candidates() as compose:
        melody = apply_options(parse_token_text(
            "4/4 C:major G4 _ _ _ | G4 _ _ _ G4 _ _ _ G4 _ _ _ G4 _ _ _ | A4 _ _ _ B4 _ _ _ C5 _ _ _"),
            MelodyOptions(one_line=True))
        wishes = compose.read_wishes('C:major', opening=compose.opening_of(melody), kind='herausragend')
        equal, known, wanted = 'fünf gleiche Töne in einer Zeile', compose.chorale_knowledge(), rules('herausragend')
        invention = compose.invent(wishes, 1)
        assert equal not in invention.rejected and extremes(invention.tune) == [equal]
        assert compose.objection(invention.tune, known, wanted, Excuses(lines=(0,))) is None
        assert compose.objection(invention.tune, known, wanted) == equal
        # Seed und Nummer meinen zu jedem Anfang eine andere Melodie, und zum selben dieselbe
        assert compose.invent(wishes, 1).tune == invention.tune != compose.invent(wishes, 1, 2).tune


# ====== WÜNSCHE AN ZEILEN, NEUE ZEILEN ======

def test_line_wishes_read_and_refused():
    """Wünsche an Zeilen und den Umfang, wie die Kommandozeile sie nennt: gelesen und wieder geschrieben. Was nicht
    zusammengeht, sagt es."""
    from line_wishes import LineWish, limit_options, limit_words, read_limits
    from melody_input import MelodyError
    limits = read_limits('3=G4, 1=B-4', '3=D5', None, 'd4 - G5')
    assert limits.lines == ((1, LineWish(end=70)), (3, LineWish(end=67, top=74))) and limits.span == (62, 79)
    options = ['--end', '1=B-4,3=G4', '--top', '3=D5', '--range', 'D4-G5']
    assert limit_options(limits) == options and read_limits('1=B-4,3=G4', '3=D5', '', 'D4-G5') == limits
    assert limit_words(limits, 'Vers') == ["Vers 1: Schlusston B-4", "Vers 3: Schlusston G4, höchster Ton D5",
                                           "Umfang D4 bis G5"]
    assert (limits.last, limits.widest) == (3, 7) and not read_limits() and read_limits(span='D4-G5')
    assert limits.lines[1][1].met((69, 74, 67)) and not any(map(limits.lines[1][1].met, ((69, 72, 67), (74, 69))))
    for args, words in ((('1:A4',), "ist kein Wunsch an eine Zeile"), (('1=H4',), "„H4“ ist kein Ton"),
                        (('0=A4',), "Zeilen zählen ab 1"), (('1=A4,1=G4',), "Schlusston A4 und G4, beides zugleich"),
                        (('1=A3',), "A3 liegt außerhalb der Lage: Erfundene Melodien reichen von C4 bis G5"),
                        (('1=E5', '1=D5'), "Zeile 1: Schlusston E5, höchster Ton D5 geht nicht zusammen"),
                        (('2=C4', None, None, 'D4-D5'), "Zeile 2: C4 liegt nicht im Umfang von D4 bis D5"),
                        ((None, None, None, 'D4-F4'), "wenigstens eine Quarte"), ((None, None, None, 'D4'), "kein Umfang")):
        try:
            read_limits(*args)
        except MelodyError as error:
            assert words in str(error), str(error)
        else:
            raise AssertionError(args)


def test_line_wishes_settle_on_a_form():
    """Für welche Zeile ein Wunsch gilt: Nummern zählen geschriebene Zeilen oder Verse, und kehrt eine Zeile wieder, gilt
    er für beide; widersprechen sich zwei, wird die spätere eine eigene. Vorgegebene Zeilen erfüllen ihn oder nicht."""
    from line_wishes import Demand, LineWish, limits_of
    from melody_input import MelodyError
    from melody_plan import Form
    form = Form(0, (4, 4), ((12, 32, 8, True),) * 5, (0, 1, 0, 3, 1), (0, 1, 0, 3, 1), ((0, 1),))

    def demands(entries, **more):
        settled = limits_of(entries).settled(form, **more)
        return settled and (settled[0].melodies, [(demand.end, demand.reached) for demand in settled[1]])
    free = (None, ())
    assert demands([(3, 'end', 67)]) == ((0, 1, 0, 3, 1), [(67, ()), free, (67, ()), free, free])
    assert demands([(1, 'end', 69), (3, 'end', 67)]) == ((0, 1, 2, 3, 1), [(69, ()), free, (67, ()), free, free])
    assert demands([(2, 'end', 69), (5, 'top', 72)])[1] == [free, (69, (72,)), free, free, (69, (72,))]
    assert demands([(5, 'end', 67)], verses=True)[1][0] == (67, ()) == demands([(1, 'end', 67)], verses=True)[1][2]
    assert demands([(4, 'end', 67)], verses=True)[1][1] == (67, ())             # der zweite Vers im zweiten Durchgang
    assert demands([(6, 'end', 67)]) is None and demands([(7, 'end', 67)], verses=True)[1][4] == (67, ())
    assert demands([(1, 'end', 67), (3, 'end', 69)], verses=True) is None       # derselbe Vers, zwei Schlüsse
    given = _opening([4] * 7)                                                   # g' in Halbtönen aufwärts bis cis''
    assert demands([(3, 'end', 73)], opening=given)[0] == form.melodies
    assert demands([(3, 'end', 72)], opening=given)[0] == (0, 1, 2, 3, 1)
    assert demands([(1, 'top', 73)], opening=given) and demands([(1, 'top', 74)], opening=given) is None
    limits = limits_of([(2, 'top', 72), (4, 'end', 67)], (62, 77))
    assert limits.demand(limits.lines[0][1]) == Demand(62, 72, None, (72,)) and limits.demand() == Demand(62, 77)
    assert limits.demand(LineWish(end=65, bottom=64)) == Demand(64, 77, 65, (64,))
    # Nur für eine geschriebene Zeile, auch wenn die Nummern Verse zählen
    verses = [0, 1, 0, 1, 2]
    assert limits.only(1, verses) == limits_of([(2, 'top', 72), (2, 'end', 67)], (62, 77))
    assert limits.only(3, range(4)).lines == limits.lines[1:] and limits.only(2, verses) == limits_of([], (62, 77))
    try:
        limits_of([(2, 'top', 72), (4, 'top', 76)]).only(1, verses)
    except MelodyError as error:
        assert "Die Wünsche an Zeile 2, die wiederholt wird, gehen nicht zusammen" in str(error)
    else:
        raise AssertionError("Vers 2 bis C5 und Vers 4 bis E5")


def test_line_wishes_fixed_notes():
    """Anfangs- und Schlusstöne unter Wünschen: Alle passen, und das Gewicht eines Vorschlags ist der Anteil dessen, was
    ohne Wünsche ebenso gezogen würde. Nur die letzte Zeile schließt nie anders als ein Choral."""
    import math

    import numpy as np
    from line_wishes import limits_of
    from melody_model import Dice
    from melody_plan import Unmet, plan_book
    _tune_corpus()
    book, count = plan_book(True), 3000
    form = next(form for form in book.forms.values() if form.melodies == (0, 1, 2, 3) and not form.repeats)
    limits = limits_of([(2, 'end', 69)], (62, 74))
    demands = limits.settled(form)[1]

    def meets(tonic, ends, start):
        return tonic + ends[1] == 69 and all(62 <= tonic + height <= 74 for height in (start, *ends))
    plain = np.array([meets(*book.draw_fixed(form, 7, 'minor', Dice(1, number))) for number in range(count)])
    weights = np.zeros(count)
    for number in range(count):
        try:
            weight, fixed = book.draw_within(form, demands, 7, 'minor', Dice(2, number))
        except Unmet:       # Von diesem Grundton aus liegt kein Schluss im Umfang
            continue
        assert meets(*fixed)
        weights[number] = math.exp(weight)
    error = math.hypot(plain.std(), weights.std()) / count ** 0.5
    assert abs(plain.mean() - weights.mean()) < 3.5 * error, (plain.mean(), weights.mean(), error)
    found = book.draw_wished(lambda: form, limits, 7, 'minor', Dice(3), 8)
    assert len(found) == 8 and all(meets(*fixed) for _, _, fixed in found)
    # Eine innere Zeile darf schließen, wie es kein Choral tut, die letzte nicht
    strange = book.draw_wished(lambda: form, limits_of([(2, 'end', 68)]), 7, 'minor', Dice(4), 2)
    assert all(tonic + ends[1] == 68 for _, _, (tonic, ends, _) in strange)
    try:
        book.draw_wished(lambda: form, limits_of([(4, 'end', 69)]), 7, 'minor', Dice(5), 2)
    except Unmet as error:
        assert "Die letzte Zeile schließt in dieser Tonart auf G oder B, wie bei den Chorälen, nicht auf A4" in str(error)
    else:
        raise AssertionError("ein Schluss auf a in g-Moll")


def _toy_pitches(steps):
    """Ein Tonhöhenmodell, das nur den Ton davor kennt. steps: je Höhe davor die Verteilung der nächsten."""
    import numpy as np
    from melody_model import PitchModel

    class Toy(PitchModel):
        def __init__(self):
            self.pitches = np.arange(len(steps))

        def run(self, slots, mode, meter, count):
            last = np.zeros(count, int)
            while True:
                chosen, order = yield last
                last = chosen if order is None else chosen[order]

        def probabilities(self, evidence, slot, mode):
            return steps[evidence]
    return Toy()


def _drawn_and_exact(plans, steps, met):
    """(Anteile der Melodien, wie melody_selection.pooled sie zieht, und wie sie sein sollen), je {(Bauplan, Höhen):
    Anteil}. Aufgezählt werden alle Melodien auf den Bauplänen; met sagt zu einer, ob sie erfüllt, was verlangt ist."""
    import collections
    import itertools
    from unittest import mock

    import melody_selection
    import melody_types
    import numpy as np
    from melody_features import chorale_usage, features
    from melody_model import Dice
    selection = melody_selection.Selection([1.0, -0.7], [30.0, 2.0], [20.0, 1.5], ['Terzen', 'Umfang in Halbtönen'])
    exact = {}
    for number, plan in enumerate(plans):
        free, slots, own = plan.free(), plan.slots, {}
        places = [note for note in range(len(slots)) if note not in free.fixed]
        for heights in itertools.product(range(len(steps)), repeat=len(places)):
            row = free.fixed | dict(zip(places, heights))
            row = tuple(row[note] for note in range(len(slots)))
            values = features(plan.tune(row), groups=('Auswahl',), usage=chorale_usage())
            score = selection.scores(np.array([[values[name]] for name in selection.names]))[0]
            own[row] = np.exp(score) * np.prod([steps[row[note - 1], row[note]] for note in places])
        total = sum(own.values())
        exact |= {(number, row): share / total for row, share in own.items() if met(row)}
    whole = sum(exact.values())
    with mock.patch.object(melody_selection, 'FREE', 8000), mock.patch.object(melody_types, 'CANDIDATES', 24000):
        melodies, _, p = melody_selection.pooled(_toy_pitches(steps), selection, plans, Dice(3), melody_types.Rules())
    found = collections.Counter()
    for melody, share in zip(melodies, p.tolist()):
        found[melody] += share
    return {melody: share for melody, share in found.items() if share}, {melody: share / whole
                                                                        for melody, share in exact.items()}


def test_line_wishes_by_enumeration():
    """Mit einem Wunsch an ihre Zeile sind die Melodien die, die es auch ohne ihn gäbe, unter der Bedingung, dass sie ihn
    erfüllen, auch über mehrere Baupläne hinweg: An einem kleinen Modell lassen sie sich alle aufzählen."""
    import numpy as np
    from line_wishes import Demand
    from melody_plan import make_plan
    steps, rows = np.tile([0.3, 0.1, 0.1, 0.1, 0.1, 0.3], (6, 1)), [[(0, 4), (4, 4), (8, 4), (12, 4)]]
    for demand, met in ((Demand(60, 64, None, (64,)), lambda row: max(row) == 4),
                        (Demand(60, 65, None, (63,)), lambda row: 3 in row)):
        plans = [make_plan(rows, [end], 0, [0], 'major', (4, 4), 60, (), (0, 0), demands=[demand]) for end in (0, 2, 4)]
        found, exact = _drawn_and_exact(plans, steps, met)
        assert found.keys() == exact.keys() and len(exact) > 15
        assert max(abs(found[melody] - share) for melody, share in exact.items()) < 0.02


def test_new_line_weighs_what_follows():
    """Eine neue Zeile ist gezogen, als wäre die ganze Melodie es, unter der Bedingung, dass alles andere so dasteht: Was
    danach kommt, zählt mit. Aufgezählt an einem kleinen Modell."""
    import numpy as np
    from melody_plan import make_plan
    steps = np.array([[0.1, 0.6, 0.2, 0.1], [0.4, 0.1, 0.4, 0.1], [0.1, 0.3, 0.1, 0.5], [0.05, 0.05, 0.8, 0.1]])
    rows = [[(0, 4), (4, 4), (8, 4), (12, 4)], [(0, 4), (4, 4), (8, 8)]]
    standing = {4: 2, 5: 3, 6: 0}
    plans = [make_plan(rows, [end, 0], 0, [0, 1], 'major', (4, 4), 60, (), (0, 0, 0), standing=standing)
             for end in (0, 1, 3)]
    found, exact = _drawn_and_exact(plans, steps, lambda row: row[4:] == (2, 3, 0))
    assert found.keys() == exact.keys() and len(exact) == 3 * 16
    assert max(abs(found[melody] - share) for melody, share in exact.items()) < 0.02
    # Der Schluss, von dem aus die zweite Zeile wahrscheinlich ist, kommt öfter vor als der, von dem aus sie es nicht ist
    share = [sum(p for (number, _), p in found.items() if number == plan) for plan in range(3)]
    assert share[2] > 3 * share[0], share


def _line_tones(tune):
    return [[tune.tonic + pitch for pitch in line] for line in tune.lines]


def test_compose_meets_wishes_for_lines():
    """Was an eine Zeile oder den Umfang gewünscht ist, erfüllt die Melodie, in jedem Typ, mit Strophenmaß, Text und
    Anfang; derselbe Aufruf gibt dieselbe."""
    import dataclasses

    from line_wishes import read_limits
    from melody_plan import sung_order
    poem = 'Wasserfluth', _poem('Wasserfluth')
    with _few_candidates(40) as compose:
        first = compose.invent(compose.read_wishes('G:minor', '4/4'), 2)
        opening = compose.opening_of(compose.as_melody(first, compose.read_wishes('G:minor'), 2, 1), 1)
        for number, (key, limits, more) in enumerate((
                ('G:minor', ('1=B-4', '3=D5', None, 'D4-F5'), {}), ('D:dorian', (None, None, '2=E4', 'D4-D5'), {'lines': '5'}),
                ('F:major', ('2=A4', '2=C5'), {'meter': '3/4', 'kind': 'schlicht'}),
                ('E:phrygian', (None, '1=C5', '1=E4'), {'kind': 'typisch'}),
                ('B-:major', ('2=F4', None, None, 'D4-E-5'), {'kind': 'eingaengig', 'repeat': True, 'lines': '6'}),
                ('G:major', ('3=D5', '4=E5'), {'kind': 'ausdrucksvoll', 'lines': '8.7.8.7'}),
                ('A:minor', ('3=C5', '2=E5'), {'poem': poem}), ('G:minor', ('2=D5', '3=E-5'), {'opening': opening})), 1):
            wishes = compose.read_wishes(key, limits=read_limits(*limits), **more)
            invention = compose.invent(wishes, 5, number)
            tones, (low, high) = _line_tones(invention.tune), wishes.limits.span
            order = sung_order(invention.fitting.form) if invention.fitting else range(len(tones))
            assert compose.line_name(wishes) == ('Vers' if invention.fitting else 'Zeile')
            for line, wish in wishes.limits.lines:
                assert wish.met(tones[order[line - 1]]), (key, line, wish, tones)
            assert all(low <= tone <= high for line in tones for tone in line), (key, tones)
            assert any(row.startswith("gewünscht waren ") for row in compose.report(invention, wishes))
            if number in (1, 7):
                assert compose.invent(wishes, 5, number).tune == invention.tune
        assert tuple(tones[0]) == opening.pitches[0]
        # Ohne Wünsche ist es die Melodie, die es auch vorher war
        plain = compose.read_wishes('G:minor', '4/4')
        assert compose.invent(dataclasses.replace(plain, limits=read_limits()), 2).tune == first.tune


def test_compose_wishes_command_line():
    """--end, --top, --bottom und --range: Die Datei nennt sie wieder, und was nicht geht, sagt eine Meldung."""
    import shlex
    from pathlib import Path
    from melody_input import melody_source, parse_token_text
    from melody_notes import read_tune
    with _few_candidates(24) as compose, tempfile.TemporaryDirectory() as tmp:
        args = ['--key', 'G:minor', '--end', '1=B-4', '--top', '1=D5,2=D5', '--range', 'D4-E-5', '--seed', '4']
        stopped, said = _said(compose.main, [*args, '--output-dir', tmp])
        (path,) = Path(tmp).iterdir()
        assert stopped is None and "gewünscht waren Zeile 1: Schlusston B-4, höchster Ton D5, Zeile 2: höchster Ton D5, " \
                                   "Umfang D4 bis E-5" in said, (stopped, said)
        text = path.read_text(encoding='utf-8')
        melody = parse_token_text(text)
        tones = _line_tones(read_tune(melody_source(melody), melody.repeats))
        assert (tones[0][-1], max(tones[0]), max(tones[1])) == (70, 74, 74) and 62 <= min(map(min, tones))
        path.unlink()
        call = shlex.split(text.split('\n')[1].lstrip('# '))
        assert _said(compose.main, [*call[2:], '--output-dir', tmp])[0] is None and path.read_text(encoding='utf-8') == text
        for wrong, words in ((('--end', '1=B-4,9=G4', '--lines', '4'), "Zeile 9: Die Melodie hat nur 4 Zeilen."),
                             (('--end', '9=G4', '--lines', '8.7.8.7'), "Vers 9: Die Melodie hat nur 4 Verse."),
                             (('--top', '30=G4'), "Zeile 30: Die Melodie hätte höchstens"),
                             (('--end', '4=A4', '--lines', '4'), "Die letzte Zeile schließt in dieser Tonart auf G"),
                             (('--continue', str(path), '--keep', '2', '--end', '2=A4'),
                              "Zeile 2 steht mit dem Anfang schon fest; wünschen lässt sich etwas ab Zeile 3."),
                             (('--continue', str(path), '--keep', '1', '--range', 'E-4-C5'), "Der Anfang reicht von"),
                             (('--line', '2'), "--line und --same-rhythm gehören zu --renew.")):
            stopped, _ = _said(compose.main, ['--key', 'G:minor', *wrong, '--output-dir', tmp])
            assert words in str(stopped), (words, stopped)
        assert [found.name for found in Path(tmp).iterdir()] == [path.name]


def _written(text, **options):
    """Eine Melodie im Token-Format, wie melody_input.read_melody sie läse."""
    from melody_input import MelodyOptions, apply_options, parse_token_text
    return apply_options(parse_token_text(text), MelodyOptions(**options))


# Zwei Zeilen, die erste kehrt als dritte wieder, die zweite hat fünf gleiche Töne; mit Text und gewählten Schlussklängen
RENEWED = """Titel: Lied
Verfasser: N. N.
Text: Der Mond ist auf- ge- gan- gen, die gold- nen Stern- lein pran- gen und al- le Vö- gel schwei- gen
Schlussklänge: 1=F:major, 2=C:major
4/4 F:major
F4 _ _ _ | G4 _ _ _ F4 _ _ _ B-4 _ _ _ A4 _ _ _ | G4 _ _ _ F4^ _ _ _ _ _ _ _
A4 _ _ _ | A4 _ _ _ A4 _ _ _ A4 _ _ _ A4 _ _ _ | B-4 _ _ _ G4^ _ _ _ _ _ _ _
F4 _ _ _ | G4 _ _ _ F4 _ _ _ B-4 _ _ _ A4 _ _ _ | G4 _ _ _ F4^ _ _ _ _ _ _ _
"""


def test_new_line_task_by_hand():
    """Was eine neue Zeile vorfindet: welche Töne sie hat, was ihr Schlusston sein darf und was den übrigen Zeilen nicht
    vorzuwerfen ist."""
    import dataclasses

    import numpy as np
    from line_wishes import limits_of
    from melody_check import chorale_knowledge, objection
    from melody_input import MelodyError
    from melody_plan import Unmet, plan_book
    from melody_types import rules
    from new_line import Task, closing_shares, rhythms
    _tune_corpus()
    melody, book = _written(RENEWED), plan_book(True)
    task = Task(melody, 0, 'herausragend')
    task.check()
    assert list(task.notes) == list(range(7)) and task.form.melodies == (0, 1, 2) and task.sung == (True,) * 21
    assert Task(melody, 1, 'herausragend').form.melodies == (0, 1, 0)       # Zeile 3 gleicht der ersten nur, wenn die bleibt
    heights, p = closing_shares(book, task, True)
    assert set((heights[p > 0] + task.tune.tonic) % 12) == {5, 9, 0}                    # der gewählte Klang ist F-Dur
    free = dataclasses.replace(task, melody=dataclasses.replace(melody, closes=[]))
    heights, p = closing_shares(book, free, True)
    assert set((heights[p > 0] + task.tune.tonic) % 12) > {5, 9, 0}
    wished = dataclasses.replace(free, limits=limits_of([(1, 'end', 74)]))
    heights, p = closing_shares(book, wished, True)
    assert (heights[p > 0] + task.tune.tonic).tolist() == [74]
    for limits in (limits_of([(1, 'end', 74)]), limits_of([(1, 'end', 72)], (62, 74))):
        both = dataclasses.replace(task, limits=limits)
        try:
            assert (closing_shares(book, both, True)[0] + 65)[np.argmax(closing_shares(book, both, True)[1])] == 72
        except Unmet as error:
            assert "Zeile 1 kann in diesen Grenzen nicht schließen" in str(error) and limits.lines[0][1].end == 74
    # Mit Text bleibt der Rhythmus, ohne ihn hat er so viele Töne in derselben Zeit
    assert [number for number, _ in rhythms(book, task)] == [None]
    bare = dataclasses.replace(task, melody=dataclasses.replace(melody, text=[]))
    found = rhythms(book, bare)
    assert len(found) > 5 and {(len(row), row[0][0], sum(length for _, length in row)) for _, row in found} == {(7, 12, 32)}
    assert rhythms(book, dataclasses.replace(bare, keep_rhythm=True))[0][0] is None
    # Ein Extrem in einer Zeile, die bleibt, zählt nicht, in der neuen schon
    known, wanted = chorale_knowledge(), rules('herausragend')
    excused = task.excuses(known)
    assert excused.lines == (1, 2) and excused.extremes == () and {0, 1, -2} <= excused.steps
    assert objection(task.tune, known, wanted, excused) is None
    other = Task(melody, 1, 'herausragend')
    assert objection(other.tune, known, wanted, other.excuses(known)) == 'fünf gleiche Töne in einer Zeile'

    far = "4/4 B-:major C4 _ _ _ D4 _ _ _ E-4 _ _ _ F4 _ _ _ | G4 _ _ _ A4 _ _ _ B-4^ _ _ _ _ _ _ _"
    for asked, words in (
            (Task(dataclasses.replace(melody, key=None), 0), "Es fehlt die Tonart"),
            (Task(melody, 3), "Zeile 4 gibt es nicht: Die Melodie hat 3 Zeilen"), (Task(melody, -1), "Zeile 0 gibt es nicht"),
            (Task(melody, 0, limits=limits_of([(2, 'end', 67)])), "Zeile 2 bleibt, wie sie ist"),
            (Task(_written(RENEWED.replace('A4 _ _ _ | G4', 'A4 _ R _ | G4')), 0), "Die Melodie enthält eine Pause"),
            (Task(_written(RENEWED.replace('F4 _ _ _ | G4', 'F3 _ _ _ | G4', 1)), 0), "Die Melodie reicht von F3 bis B-4"),
            (Task(_written(far.replace('B-:major', 'C:major').replace('C4', 'G5')), 0), "entfernt sich weiter von")):
        try:
            asked.check()
        except MelodyError as error:
            assert words in str(error), str(error)
        else:
            raise AssertionError(words)


def test_new_line_changes_only_that_line():
    """Jede Fassung ist außerhalb der Zeile Schritt für Schritt die alte Melodie, und keine gleicht der alten Zeile oder
    einer anderen Fassung. Derselbe Seed gibt dieselbe Folge."""
    import itertools

    from line_wishes import limits_of
    from melody_features import likeness
    from new_line import ALIKE, Task, new_lines
    with _few_candidates(60) as compose:
        melodies = [(_written(RENEWED), 'herausragend'), (_written(RENEWED.replace('Text:', '# Text:')), 'schlicht')]
        for number, (key, kind) in enumerate((('G:minor', 'herausragend'), ('E:phrygian', 'typisch')), 1):
            wishes = compose.read_wishes(key, kind=kind)
            melodies.append((compose.as_melody(compose.invent(wishes, 6, number), wishes, 6, number), kind))
        for melody, kind in melodies:
            count = len(Task(melody, 0).tune.lines)
            for line in {0, 1, count - 1}:
                task = Task(melody, line, kind)
                found, old = list(new_lines(task, 1, count=3)), task.tune
                begin, end = (sum(slot.length for slot in old.slots[:note]) for note in (task.notes[0], task.notes[-1] + 1))
                for new in found:
                    renewed = new.melody()
                    assert renewed.steps[:begin] == melody.steps[:begin] and renewed.steps[end:] == melody.steps[end:]
                    assert renewed.steps[begin:end] != melody.steps[begin:end] and len(renewed.steps) == len(melody.steps)
                    assert (renewed.bars, renewed.repeats, renewed.text, renewed.closes, renewed.title) == (
                        melody.bars, melody.repeats, melody.text, melody.closes, melody.title)
                    said = new.report()
                    assert said[0] == f"Zeile {line + 1} ist neu, alles andere ist geblieben"
                    if melody.text:                                     # hier gleichen sich die erste und die dritte Zeile
                        other = {0: "Zeile 3", count - 1: "Zeile 1"}.get(line)
                        assert [part for part in said if "glich" in part] == (
                            [f"die alte glich {other}; dort steht sie weiter"] if other else [])
                    if melody.text:
                        assert new.rhythm_of is None and "Rhythmus wie vorher" in new.report()
                rows = [old.lines[line], *(new.tune.lines[line] for new in found)]
                assert all(likeness(a, b) < ALIKE for a, b in itertools.combinations(rows, 2)), rows
                assert [new.tune for new in new_lines(task, 1, 2, 2)] == [new.tune for new in found[1:]]
        # Wünsche an die Zeile gelten auch hier, und der Rhythmus bleibt auf Verlangen
        melody, kind = melodies[2]
        task = Task(melody, 1, kind, True, limits_of([(2, 'top', 74), (2, 'end', 69)], (65, 79)))
        for new in new_lines(task, 3, count=2):
            tones = _line_tones(new.tune)[1]
            assert (max(tones), tones[-1]) == (74, 69) and min(tones) >= 65 and new.rhythm_of is None
            assert [slot.length for slot in new.tune.slots] == [slot.length for slot in task.tune.slots]


def test_new_line_command_line():
    """--renew schreibt Fassungen einer Melodie mit einer neuen Zeile; ihr Aufruf steht darin und gibt dieselbe Datei."""
    import shlex
    from pathlib import Path
    with _few_candidates(40) as compose, tempfile.TemporaryDirectory() as tmp:
        given = Path(tmp) / 'lied.txt'
        given.write_text(RENEWED, encoding='utf-8')
        target = Path(tmp) / 'neu'

        def run(*args):
            return _said(compose.main, ['--renew', str(given), *args, '--output-dir', str(target)])
        stopped, said = run('--line', '2', '--count', '2', '--seed', '3')
        paths = sorted(target.iterdir())
        assert stopped is None and [path.name for path in paths] == [
            f'lied-zeile-2-neu-{C.MELODY_TYPE}-seed3-{number}.txt' for number in (1, 2)], (stopped, said)
        assert said.count("Zeile 2 ist neu, alles andere ist geblieben") == 2 and said.count("Rhythmus wie vorher") == 2
        text = paths[1].read_text(encoding='utf-8')
        rows = text.split('\n')
        assert "Titel: Lied" in rows and "Verfasser: N. N., Zeile 2: ChoraleHarmonizer" in rows
        assert "Schlussklänge: 1=F:major, 2=C:major" in rows
        paths[1].unlink()
        call = shlex.split(rows[2].lstrip('# '))
        assert _said(compose.main, [*call[2:], '--output-dir', str(target)])[0] is None
        assert paths[1].read_text(encoding='utf-8') == text
        for args, words in ((('--line', '5'), "Zeile 5 gibt es nicht"), ((), "--renew braucht --line"),
                            (('--line', '1', '--meter', '3/4', '--keep', '1'), "Lass --meter und --keep weg"),
                            (('--line', '1', '--top', '2=C5'), "Zeile 2 bleibt, wie sie ist")):
            stopped, _ = run(*args)
            assert words in str(stopped), (words, stopped)


def test_gui_invents_melodies():
    """Das Feld „Melodie erfinden“: Verse mit Betonungen, umgelegte Betonungen, die Melodie für den Editor."""
    import re

    import gui
    from melody_input import MelodyError
    from melody_plan import meter_name, plan_book
    text = "Titel: Wasserfluth\n\n" + '\n\n'.join('\n'.join(stanza) for stanza in _poem('Wasserfluth'))
    with _few_candidates():
        view = gui.verses_view(text)
        assert view['reasons'] == [] and len(view['verses']) == 4
        assert [word['syllables'] for word in view['verses'][0]] == [
            ('Man', 'che'), ('Thrän’',), ('aus',), ('mei', 'nen'), ('Au', 'gen')]
        changed = gui.stressed_text(text, 0, 2, 0)
        assert changed == text.replace("Thrän’ aus meinen", "Thrän’ *aus meinen")
        assert gui.verses_view(changed)['verses'][0][2]['marks'] == (2,) and gui.verses_view('') == {
            'text': '', 'reasons': [], 'verses': []}
        # Mit den Zeilen einer Lesart: Ihre Betonung gilt, bis jemand sie umlegt, und nur, wo der Typ sich danach richtet
        head, _, body = text.partition('\n')
        read = f"{head}\nTonart: Moll\nSchlüsselwörter: Thränen (1)\nBetonung: Manche ~Thrän’ *aus meinen Augen\n{body}"
        marks = [[word['marks'] for word in gui.verses_view(read, kind)['verses'][0]] for kind in ('schlicht', 'typisch')]
        assert marks == [[(2, 0), (1,), (2,), (2, 0), (2, 0)], [(2, 0), (2,), (1,), (2, 0), (2, 0)]]
        changed = gui.stressed_text(read, 0, 2, 0, 'schlicht')
        assert changed == read.replace("Manche Thrän’ aus meinen", "Manche ~Thrän’ ~aus meinen")
        assert [word['marks'] for word in gui.verses_view(changed)['verses'][0]][1:3] == [(1,), (1,)]
        # Doppelstrophen: zwei Strophen im Bild, und die Betonung des sechsten Verses steht in der zweiten
        assert len(gui.verses_view(read, double=True)['verses']) == 8
        changed = gui.stressed_text(read, 5, 0, 0, double=True)
        assert changed == read.replace("Weht daher", "~Weht daher") != read
        answer = gui.invented_melody({'key': 'A:minor', 'text': text, 'seed': '4', 'number': 2, 'meter': '4/4',
                                      'type': 'typisch'})
        state = answer['state']
        assert (state['title'], state['key'], state['meter']) == ('Wasserfluth', 'A:minor', '4/4')
        assert "als „typisch“ mit Seed 4, Nr. 2" in answer['notes'][0]
        asked = read.replace('Thränen (1)', 'Augen (1), Schnee (2)')
        answer = gui.invented_melody({'key': 'A:minor', 'text': asked, 'double': True})
        assert "Schlüsselwörter mit dem höchsten oder längsten Ton oder auf der Eins: " in answer['notes'][0]
        assert len(answer['state']['text'][0].split()) > 40, answer['state']['text']
        assert state['text'][0].startswith('Man- che Thrän’')
        checked = gui.check_melody(state)
        assert checked['error'] is None and checked['notes'] == ["Tonart: A:minor (a-Moll), laut Auswahl."]
        for request, words in (({'key': 'A:minor', 'text': text, 'lines': '4'}, "Lass das Feld Zeilen leer"),
                               ({'key': 'A:minor', 'text': "Nur ein Vers"}, "Die Strophe hat 1 Vers"),
                               ({'key': 'A:minor', 'text': "Titel: A\nb\nTitel: C\nd"}, "Im Textfeld stehen 2 Gedichte"),
                               ({'key': 'A:minor', 'seed': '-1'}, "eine ganze Zahl ab 0"),
                               ({'key': 'A:minor', 'seed': 'x'}, "eine ganze Zahl"),
                               ({'key': 'A:minor', 'type': 'schön'}, "Den Typ „schön“ gibt es nicht")):
            try:
                gui.invented_melody(request)
            except MelodyError as error:
                assert words in gui.gui_words(str(error)), str(error)
            else:
                raise AssertionError(words)
    page = (gui.WEB_DIR / 'index.html').read_text(encoding='utf-8')
    offered = re.search(r'<select id="invent-meter">(.*?)</select>', page, re.DOTALL).group(1)
    meters = {meter_name(form.meter) for form in plan_book().forms.values()}
    assert set(re.findall(r'<option>(.*?)</option>', offered)) == meters


def test_gui_offers_texts():
    """Die Texte im Projekt zur Auswahl; der gewählte steht samt Lesart im Textfeld und lässt sich vertonen. Dass es sie
    gibt, sagt die Seite schon, solange „Melodie erfinden“ zugeklappt ist."""
    import re

    import gui
    import text_library
    offered = gui.list_songs()
    assert offered['groups'] == text_library.GROUPS and len(offered['songs']) == len(text_library.songs())
    entry = next(song for song in offered['songs'] if song['title'] == 'Wasserfluth')
    assert entry == {'number': entry['number'], 'group': 'Schubertlieder', 'title': 'Wasserfluth', 'source': 'Winterreise',
                     'scheme': '8.7.8.7', 'verse': 'Manche Thrän’ aus meinen Augen', 'stanzas': 4, 'mode': 'Moll',
                     'suited': True}
    assert not next(song for song in offered['songs'] if song['title'] == 'Erlkönig')['suited']
    song = gui.load_song(entry['number'])
    assert (song['title'], song['mode']) == ('Wasserfluth', 'minor') and song['text'].startswith('Titel: Wasserfluth\n')
    with _few_candidates():
        assert gui.verses_view(song['text'])['reasons'] == []
        notes = gui.invented_melody({'key': 'A:minor', 'text': song['text']})['notes']
        assert "Schlüsselwörter mit dem höchsten oder längsten Ton oder auf der Eins: " in notes[0]
    for wrong in (-1, len(offered['songs'])):
        try:
            gui.load_song(wrong)
        except KeyError:
            continue
        raise AssertionError(f"erwartet KeyError: {wrong}")
    page = (gui.WEB_DIR / 'index.html').read_text(encoding='utf-8')
    closed = re.search(r'<summary>Melodie erfinden <small>(.*?)</small></summary>', page).group(1)
    assert [group for group in text_library.GROUPS if group not in closed] == []
    # Was picker.js in einem Auswahlfeld sucht, hat jedes: das für die Choräle und das für die Texte
    fields = page.split('class="picker"')[1:]
    assert len(fields) == 2
    for field in fields:
        for part in ('role="combobox"', 'class="opener"', 'class="picker-box"', 'class="picker-list"'):
            assert part in field, (part, field[:200])


def test_gui_continues_melodies():
    """Anfänge zum Aussuchen und Zeilen, die bleiben: dieselben Melodien wie auf der Kommandozeile, mit Meldungen, die
    die Felder nennen. Der Editor prüft auch, während eine Melodie entsteht."""
    import re
    import threading

    import gui
    from melody_input import MelodyError
    with _few_candidates():
        request = {'key': 'G:minor', 'type': 'herausragend', 'seed': '3', 'number': 2}
        whole, first = gui.invented_melody(request)['state'], gui.invented_melody({**request, 'openings': True})
        opening = first['state']
        count = len(opening['notes'])
        assert [note['fermata'] for note in opening['notes']] == [False] * (count - 1) + [True]
        assert opening['notes'] == whole['notes'][:count] and opening['title'].endswith("Nr. 2 (Anfang)")
        assert sum(first['layout']['bars']) == sum(note['len'] for note in opening['notes']) and first['notes'] == []

        # Weiterführen: Tonart und Taktart des Anfangs gelten, nicht die der Felder
        onward = gui.invented_melody({'key': 'C:major', 'meter': '3/4', 'begin': opening, 'keep': 1})
        state = onward['state']
        assert onward['kept'] == count and state['notes'][:count] == opening['notes'] and len(state['notes']) > count
        assert (state['key'], state['meter']) == ('G:minor', opening['meter'])
        assert "Zeile 1 war vorgegeben" in onward['notes'][0] and gui.check_melody(state)['error'] is None
        assert state['title'] == "Erfundene Melodie in g-Moll, Seed 0, Nr. 1, mit vorgegebenem Anfang"
        ends = [number for number, note in enumerate(state['notes']) if note['fermata']]
        again = gui.invented_melody({'begin': state, 'keep': 2, 'number': 2})
        assert again['kept'] == ends[1] + 1 and again['state']['notes'][:ends[1] + 1] == state['notes'][:ends[1] + 1]
        assert again['state']['notes'] != state['notes']
        assert again['state']['title'].endswith("Nr. 2, mit vorgegebenem Anfang")

        # Eine Zeile, die im Editor noch keine Fermate hat
        notes = [{'midi': midi, 'len': 4, 'fermata': False} for midi in (67, 67, 69, 70, 72, 74, 72, 70)]
        own = {'title': 'Lied', 'author': 'N. N.', 'meter': '4/4', 'upbeat': 4, 'key': 'G:minor', 'notes': notes}
        state = gui.invented_melody({'begin': own, 'keep': 1})['state']
        assert [note['midi'] for note in state['notes'][:8]] == [note['midi'] for note in notes]
        assert (state['title'], state['author']) == ('Lied', 'N. N. (Anfang), ChoraleHarmonizer')
        for changes, words in (({'begin': {**own, 'key': ''}}, "noch keine Tonart. Wähl sie unter Angaben."),
                               ({'begin': own, 'lines': '1'}, "Das Feld Zeilen verlangt 1"),
                               ({'begin': {**own, 'notes': [*notes[:3], {'midi': None, 'len': 4}, *notes[4:]]}},
                                "enthält eine Pause")):
            try:
                gui.invented_melody({'keep': 1, **changes})
            except MelodyError as error:
                assert words in gui.gui_words(str(error)) and '--' not in gui.gui_words(str(error)), str(error)
            else:
                raise AssertionError(words)
        answers = []
        with gui.config_values():           # so hält eine Anfrage, die gerade erfindet, die Einstellungen fest
            check = threading.Thread(target=lambda: answers.append(gui.check_melody(own)), daemon=True)
            check.start()
            check.join(30)
            assert len(answers) == 1, "die Prüfung wartet auf die Melodie"
    # Was das Skript anspricht, gibt es in der Seite
    page, script = ((gui.WEB_DIR / name).read_text(encoding='utf-8') for name in ('index.html', 'app.js'))
    wanted = set(re.findall(r"\$\('([\w-]+)'\)", script))
    assert len(wanted) > 60 and not wanted - set(re.findall(r'id="([\w-]+)"', page))


def test_gui_wishes_and_new_lines():
    """Wünsche an Zeilen und „Zeile neu erfinden“ in der Seite: Es sind die Melodien der Kommandozeile. Mit einem
    Strophenmaß zählen die Wünsche Verse, und gewählte Schlussklänge bleiben, wo ihre Zeile bleibt."""
    import itertools

    import gui
    from line_wishes import limits_of
    from melody_input import MelodyError
    from new_line import Task, new_lines

    def lines(state):
        ends = [0, *(number + 1 for number, note in enumerate(state['notes']) if note['fermata'])]
        return [state['notes'][a:b] for a, b in itertools.pairwise(ends)]

    def tones(line):
        return [note['midi'] for note in line]
    assert gui.tones()[0] == [60, 'c′ (C4)'] and gui.tones()[-1] == [79, 'g″ (G5)'] and [70, 'b′ (B-4)'] in gui.tones()
    with _few_candidates(40):
        request = {'key': 'G:minor', 'seed': '3', 'wishes': [['1', 'end', '70'], ['2', 'top', '74']], 'range': ['62', None]}
        answer = gui.invented_melody(request)
        state = answer['state']
        first, second = map(tones, lines(state)[:2])
        assert first[-1] == 70 and max(second) == 74 and min(tones(state['notes'])) >= 62
        assert "gewünscht waren Zeile 1: Schlusston B-4, Zeile 2: höchster Ton D5, Umfang D4 bis G5" in answer['notes'][0]
        lines(state)[0][-1]['close'] = [7, 'm']
        onward = gui.invented_melody({'begin': state, 'keep': 1, 'seed': '3'})['state']
        assert lines(onward)[0] == lines(state)[0] and not any('close' in note for note in onward['notes'][len(first):])

        # Nur der Wunsch an die Zeile gilt; die Folge ist die von new_line.py, und Gefragtes kommt noch einmal ebenso
        renew = {'begin': state, 'line': 2, 'seed': '3', 'wishes': [[2, 'end', 67], [9, 'top', 60]]}
        found = [gui.renewed_melody({**renew, 'number': number}) for number in (1, 2, 3, 2)]
        assert found[3] == found[1] and len({str(entry['state']['notes']) for entry in found}) == 3
        task = Task(gui.melody_from_state(state), 1, limits=limits_of([(2, 'end', 67)]))
        for entry, new in zip(found, new_lines(task, 3, count=3)):
            assert entry['first'] == len(first) and entry['state'] == gui.melody_to_state(new.melody()) | {
                'author': 'ChoraleHarmonizer'}
            fresh = lines(entry['state'])
            assert [a == b for a, b in zip(fresh, lines(state))] == [line != 1 for line in range(len(fresh))]
            assert tones(fresh[1])[-1] == 67 and entry['notes'][0].startswith("Zeile 2 neu als „")
            assert gui.check_melody(entry['state'])['error'] is None

        # Mit einem Strophenmaß meint der dritte Vers die erste Zeile, die wiederholt wird, und der fünfte die dritte
        sung = gui.melody_to_state(_written(RENEWED.replace('Schlussklänge:', '#').replace('G4^ _ _ _ _ _ _ _',
                                                                                        'G4^ _ _ _ _ _ _ _ :]')))
        assert sung['repeats'] == [[0, 13]]
        renew = {'begin': sung, 'lines': '7.6.7.6.7', 'wishes': [[3, 'end', 69], [5, 'end', 72]], 'rhythm': True}
        entry = gui.renewed_melody({**renew, 'line': 1})
        assert tones(lines(entry['state'])[0])[-1] == 69 and entry['state']['author'] == "N. N., Zeile 1: ChoraleHarmonizer"
        assert [note['len'] for note in entry['state']['notes']] == [note['len'] for note in sung['notes']]
        for function, wrong, words in (
                (gui.renewed_melody, {**renew, 'line': 9}, "Zeile 9 gibt es nicht"),
                (gui.renewed_melody, {**renew, 'begin': {**sung, 'key': ''}}, "noch keine Tonart. Wähl sie unter Angaben."),
                (gui.renewed_melody, {**renew, 'wishes': [[1, 'end', 60], [3, 'end', 69]]}, "gehen nicht zusammen"),
                (gui.renewed_melody, {**renew, 'type': 'schön'}, "Den Typ „schön“ gibt es nicht"),
                (gui.invented_melody, {**request, 'wishes': [[1, 'schluss', 60]]}, "sind nicht lesbar"),
                (gui.invented_melody, {**request, 'range': ['x', None]}, "sind nicht lesbar"),
                (gui.invented_melody, {**request, 'range': [70, 72]}, "wenigstens eine Quarte"),
                (gui.invented_melody, {**request, 'lines': '4', 'wishes': [[5, 'end', 67]]}, "Zeile 5: Die Melodie hat nur 4")):
            try:
                function(wrong)
            except MelodyError as error:
                assert words in gui.gui_words(str(error)) and '--' not in gui.gui_words(str(error)), str(error)
            else:
                raise AssertionError(words)


def test_compose_needs_no_torch():
    """Erfinden, Prüfen und die Oberfläche laufen ohne torch und ohne transformers."""
    import subprocess
    code = ("import sys, compose, gui; from melody_model import load_model; load_model(); "
            "print([name for name in ('torch', 'transformers') if name in sys.modules])")
    _tune_model()
    run = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=120)
    assert run.stdout.strip() == '[]', run.stdout + run.stderr


def test_tune_folk_song_reader():
    from folk_songs import read_abc, song_tune
    tune = song_tune(FOLK_SONG)
    assert (tune.tonic, tune.mode, tune.meter, tune.upbeat) == (67, 'major', (4, 4), 4)
    assert tune.lines == ((-5, 0, 0, 2, 4, 2, 0, 4, 7, 7), (9, 7, 6, 6, 5, 2, 0))
    assert [slot.length for slot in tune.slots[:6]] == [4, 4, 2, 2, 4, 4]
    assert [slot.pos for slot in tune.slots[:6]] == [12, 0, 4, 6, 8, 12] and tune.slots[-1].pos == 8
    # Dasselbe Lied in Halben im 4/2-Takt steht nach dem Strecken ebenso da
    assert song_tune(FOLK_SONG.replace('M:4/4', 'M:4/2').replace('L:1/8', 'L:1/4')) == tune
    # Kleine Terz, überwiegend kleine Sekunde, Schluss auf dem Grundton: phrygisch
    phrygian = song_tune("\nM:4/4\nL:1/4\nK:E\n=GEE=F|=GAB=c|B4|\n=cBA=G|A=G=FE|E4|\n")
    assert phrygian.mode == 'phrygian' and phrygian.pitches[-1] == 0
    for block in (FOLK_SONG.replace('M:4/4', 'M:frei'), FOLK_SONG.replace('K:G', ''), FOLK_SONG.replace('M:4/4', 'M:9/8'),
                  '\n'.join(FOLK_SONG.splitlines()[:6]), FOLK_SONG.replace('GA', 'G/3A/3')):
        assert song_tune(block) is None, block
    assert read_abc("M:4/4\nK:G\n") is None


def test_tune_folk_songs_of_the_collection():
    from folk_songs import songs
    found = songs()
    assert len(found) == 6969 and all(len(tune.lines) >= 2 and len(tune.pitches) >= 16 for tune in found)
    assert {tune.mode for tune in found} == {'major', 'minor', 'phrygian'}


def test_tune_hymns_of_the_collection():
    """hymns/: Jede Datei ist lesbar, jede Zeile hat eine Fermate, der Text ein Wort je Ton, und kein Lied der
    Choralbücher steht mit seinen Wendungen bei Bach."""
    from hymns import melodies, tunes
    from melody_features import interval_grams
    from melody_input import first_stanza
    chorales, found = _tune_corpus(), melodies()
    songs = [melody for melody in found if melody.text]
    assert (len(found), len(songs), len(tunes())) == (167, 38, 166)
    assert all(melody.key and melody.title and melody.author for melody in found)
    for melody in found:
        assert sum(token.endswith('^') for token in melody.steps) >= 2, melody.title
        for number, row in enumerate(melody.text):
            words = row.split()
            assert len(words) <= len(melody.onsets()) and (number or len(words) == len(melody.onsets())), melody.title
            assert words[0] != '_' or number, melody.title
        assert len(melody.text) <= 2 and first_stanza(melody.text, melody.repeats) == melody.text, melody.title
    known = [interval_grams(tune.pitches) for tune in chorales.tunes]
    for melody, tune in zip(found, tunes()):
        if not melody.text:
            grams = interval_grams(tune.pitches)
            assert all(len(grams & other) < 0.3 * min(len(grams), len(other)) for other in known), melody.title


def test_tune_hymns_in_quarters():
    """Lieder in Achteln stehen für das Modell in Vierteln, wie Bachs Choräle."""
    from hymns import in_quarters
    from melody_notes import read_tune
    short = read_tune("4/4 C:major G4 _ | C5 _ C5 _ D5 _ D5 _ E5^ _ _ _ E5 _ F5 _ | E5 _ D5 _ C5^ _ _ _ _ _")
    long = in_quarters(short)
    assert long.meter == (8, 4) and long.pitches == short.pitches
    assert [(slot.pos, slot.length) for slot in long.slots] == [(2 * slot.pos, 2 * slot.length) for slot in short.slots]
    assert in_quarters(long) is long


# ====== Liedblatt (song_sheet.py) ======

# Die erste Zeile zweimal, die zweite mit einer Bindung; vier Verse mit 4, 4, 4 und 3 Silben
SHEET = """Titel: Lied
Verfasser: N. N., 1700, Text: A. B.
Text: Al- le Vö- gel sin- gen _ wie- der, lobt den Herrn.
Text: flie- gen mun- ter,
4/4 C:major
[: C4 _ _ _ D4 _ _ _ E4 _ _ _ F4^ _ _ _ :] | G4 _ _ _ F4 _ E4 _ D4 _ _ _ E4^ _ _ _ | E4 _ _ _ D4 _ _ _ C4^ _ _ _ _ _ _ _
"""
FIRST = 'Alle Vögel', 'fliegen munter,', 'singen wieder,', 'lobt den Herrn.'
SECOND = 'Morgen kommen', 'auch die andern,', 'alle Kinder,', 'Groß und Klein.'
AGAINST = 'Gesang erklingt', 'aus jedem Haus', 'bei Tag und Nacht', 'am Abend.'         # gegen den Takt


def test_song_sheet_by_hand():
    """Welche Strophen unter die Noten kommen und wie: Die dort steht, bleibt, wie sie ist, und sagt den anderen, welche
    Töne eine Silbe tragen."""
    import dataclasses

    from melody_input import MelodyError
    from poem_readings import PoemReading
    from song_sheet import Poem, report, sheet_stanzas
    melody = _written(SHEET)
    short, long = FIRST[:3], ('Morgen kommen', 'auch die vielen andern,', *SECOND[2:])
    stanzas = sheet_stanzas(melody, Poem((FIRST, SECOND, long, AGAINST, short)))
    assert [(stanza.number, stanza.rows) for stanza in stanzas] == [
        ('1', tuple(melody.text)), ('2', ('Mor- gen kom- men al- le _ Kin- der, Groß und Klein.', 'auch die an- dern,')),
        ('3', ()), ('4', ()), ('5', ())]
    assert [stanza.reason for stanza in stanzas[:3]] == [None, None, 'Vers 2 hat 6 statt 4 Silben']
    assert stanzas[3].reason.startswith('11 Betonungen lägen verkehrt: „Gesang“ in Vers 1, „erklingt“ in Vers 1')
    assert stanzas[4].reason == '3 statt 4 Verse' and stanzas[4].verses == short
    assert report(stanzas)[:2] == ['unter den Noten stehen 2 von 5 Strophen',
                                   'Strophe 3 steht als Text darunter: Vers 2 hat 6 statt 4 Silben']
    # Betonungen lassen sich übergehen, Silben nicht; eine Lesart legt sie von Hand anders
    poem = FIRST, long, AGAINST
    assert [bool(stanza.rows) for stanza in sheet_stanzas(melody, Poem(poem), True)] == [True, False, True]
    reading = PoemReading('Lied', verses=('*Ge|sang *er|klingt', '*aus je|*dem ~Haus', '*bei ~Tag *und ~Nacht', '*am A|*bend.'))
    read = sheet_stanzas(melody, Poem(poem, reading))[2]
    assert read.verses == AGAINST and read.rows == ('Ge- sang er- klingt bei Tag _ und Nacht am A- bend.', 'aus je- dem Haus')

    # Ohne Gedicht nur, was dasteht; ein anderes Gedicht tritt an seine Stelle
    alone, = sheet_stanzas(melody)
    assert (alone.number, alone.verses, alone.rows) == ('1', FIRST, tuple(melody.text))
    assert report([alone]) == ['auf dem Blatt steht eine Strophe']
    other, = sheet_stanzas(melody, Poem((SECOND,)))
    assert other.rows == stanzas[1].rows
    # Zwei Strophen unter den Noten bleiben beide, auch wenn dazwischen eine fehlt
    both = dataclasses.replace(melody, text=[*melody.text, *stanzas[1].rows])
    assert [stanza.rows for stanza in sheet_stanzas(both)] == [tuple(melody.text), stanzas[1].rows]
    third = 'Heute scheinen', 'alle Sterne', 'über allen', 'Dächern hell.'
    found = sheet_stanzas(both, Poem((FIRST, third, SECOND)))
    assert [stanza.rows[0] for stanza in found] == [
        melody.text[0], 'Heu- te schei- nen ü- ber _ al- len Dä- chern hell.', stanzas[1].rows[0]]

    for wrong, poem, words in ((dataclasses.replace(melody, text=[]), None, 'Unter den Noten steht kein Text'),
                               (melody, Poem((long, AGAINST)), 'Keine Strophe passt auf die Melodie. Strophe 1:'),
                               (dataclasses.replace(melody, key=None), None, 'Es fehlt die Tonart: --key'),
                               (dataclasses.replace(melody, steps=['R'] * 16), None, 'Die Melodie enthält keinen Ton')):
        try:
            sheet_stanzas(wrong, poem)
            raise AssertionError(words)
        except MelodyError as error:
            assert words in str(error), error


def test_song_sheet_finds_the_verses():
    """Welcher Vers auf welche Zeile kommt, sagt der Text unter den Noten: zwei auf eine, einer zweimal, zwei Strophen
    des Gedichts auf einmal."""
    import dataclasses

    from song_sheet import Poem, Underlay, poem_below, sheet_stanzas

    def melody(rows, text=()):
        """Viertel ohne Bindung, je Zeile so viele Töne wie angegeben."""
        lines = [' | '.join(' '.join('C4^ _ _ _' if last and note == 3 else 'C4 _ _ _' for note in range(4))
                            for last in [False] * (count // 4 - 1) + [True]) for count in rows]
        return dataclasses.replace(_written('4/4 C:major\n' + ' |\n'.join(lines)), text=list(text))

    def rows(tune, *stanzas):
        return [stanza.rows[0] if stanza.rows else stanza.reason for stanza in sheet_stanzas(tune, Poem(stanzas))]
    first = 'Al- le Vö- gel flie- gen mun- ter, sin- gen wie- der, lo- ben Gott nun.'
    second = 'Mor- gen kom- men auch die an- dern, al- le Kin- der, Groß und Klei- ne.'
    short = 'Alle Vögel', 'fliegen munter,', 'singen wieder,', 'loben Gott nun.'
    other = 'Morgen kommen', 'auch die andern,', 'alle Kinder,', 'Groß und Kleine.'
    long, along = ((f'{a} {b}', f'{c} {d}') for a, b, c, d in (short, other))
    assert rows(melody((8, 8), [first]), short, other) == [first, second]
    assert rows(melody((4, 4, 4, 4), [first]), long, along) == [first, second]
    # Ein wiederholter Vers kehrt in jeder Strophe wieder, auch wenn ihn das Gedicht anders schreibt
    twice = melody((4, 4, 4), ['Al- le Vö- gel flie- gen mun- ter, flie- gen mun- ter.'])
    for verse in ('fliegen munter.', 'flogen munter.'):
        assert rows(twice, ('Alle Vögel', verse), other[:2]) == [
            twice.text[0], 'Mor- gen kom- men auch die an- dern, auch die an- dern,']
    ends = rows(melody((4, 4), [' '.join(first.split()[:8])]), long[:1], ('Morgen wiederkommen andre,',), along[:1])
    assert ends[1:] == ['Eine Zeile der Melodie endet mitten in einem Wort', ' '.join(second.split()[:8])]

    pair = melody((8, 8, 8, 8), [f'{first} {second}'])
    third = 'Heute scheinen alle Sterne', 'über allen Dächern helle.'
    found = sheet_stanzas(pair, Poem((long, along, third)))
    assert [(stanza.number, stanza.reason) for stanza in found] == [('1–2', None), ('3', '2 statt 4 Verse')]
    assert found[0].rows == tuple(pair.text) and found[0].verses == long + along
    assert [stanza.number for stanza in sheet_stanzas(pair, Poem((long, along, third, long)))] == ['1–2', '3–4']
    # Ohne Text gehört zu jeder Zeile ein Vers; bricht er ab, schreibt das Blatt ihn aus
    assert rows(melody((8, 8)), long, along) == rows(melody((8, 8), [first[:33]]), long, along) == [first, second]
    assert [stanza.number for stanza in sheet_stanzas(melody((8, 8, 8, 8)), Poem((long, along)))] == ['1–2']
    # Das Gedicht unter den Noten, auch in seiner zweiten Strophe; ein anderes ist es nicht
    here = [Poem((third,)), Poem((long, along), source='A. B.')]
    assert poem_below(Underlay(melody((8, 8), [second])), here) is here[1]
    assert poem_below(Underlay(melody((8, 8), [first])), here[:1]) is None


def test_refrain_belongs_to_every_stanza():
    """Steht der Kehrvers nur bei der ersten Strophe, gehört er zu jeder: Er bricht dort mit „…“ ab, oder allen fehlen
    dieselben Verse."""
    import gui
    from compose import sung_stanzas
    from text_library import songs
    from text_plan import sung_places, with_refrain
    first = 'Alle Vögel singen heut,', 'alle Blumen blühen.', 'Kommt und singt, ihr lieben Leut,', 'kommt und lasst uns ziehen!'
    second, third = ('Morgen ist ein neuer Tag,', 'neue Sonnen scheinen.'), ('Abends kommt die Nacht heran,',
                                                                            'still und klar die Sterne.')
    assert with_refrain((first, second, third)) == (first, second + first[2:], third + first[2:])
    assert sung_places((first, second, third))[1] == [(1, 0), (1, 1), (0, 2), (0, 3)]
    # Zwei Strophen sagen es nicht, ein anderes Maß auch nicht, und wo die Zahl der Verse wechselt, fehlt nichts
    other = 'Im Winter', 'da schneit es.'
    for poem in ((first, second), (first, other, other), (first, second, other), (first, second, first), (first,), ()):
        assert with_refrain(poem) == poem
    assert with_refrain((first, second + ('Kommt und singt …',))) == (first, second + first[2:])
    assert with_refrain((first, second + ('…',))) == (first, second + first[2:])
    silent = second + ('Niemand weiß es …',)       # drei Punkte, die nichts abkürzen
    assert with_refrain((first, silent)) == (first, silent)

    found = {song.title: with_refrain(song.stanzas) for song in songs() if with_refrain(song.stanzas) != song.stanzas}
    assert list(found) == ['Maria, breit den Mantel aus', 'Menschen, die ihr wart verloren']
    assert all(stanza[-2:] == ('Patronin voller Güte,', 'uns allezeit behüte.') for stanza in found['Maria, breit den Mantel aus'])
    # Im Textfeld ändert die Betonung eines Kehrverses die Zeile, in der er steht, auch von der zweiten Strophe aus
    assert sung_stanzas((first, second, third, second), double=True)[0] == first + second + first[2:]
    text = '\n\n'.join('\n'.join(stanza) for stanza in (first, second, third, second))
    changed = [gui.stressed_text(text, verse, 2, 0, double=True) for verse in (2, 6)]
    assert changed[0] == changed[1] == text.replace('Kommt und singt,', 'Kommt und ~singt,')
    assert gui.stressed_text(text, 4, 1, 0, double=True) == text.replace('Morgen ist', 'Morgen *ist', 1)


def test_song_sheets_of_the_hymns():
    """Zu jeder Melodie im Projekt, unter der ein Gedicht aus dem Projekt steht: Unter den Noten sind es dessen Wörter,
    auf den Tönen, die auch in der ersten Strophe eine Silbe tragen."""
    import collections
    from pathlib import Path

    from melody_input import melody_source, read_melody
    from melody_notes import read_tune
    from song_sheet import Underlay, arranged, poem_below, poems_here, sheet_stanzas
    from syllables import letters
    from text_library import rows_below, verse_of
    poems, tally = poems_here(), collections.Counter()
    for path in sorted(Path(C.HYMN_DIR, 'songs').glob('*.txt')) + sorted(Path('examples').glob('*.txt')):
        melody = read_melody(path)
        poem = poem_below(Underlay(melody), poems)
        if poem is None:
            tally['ohne Gedicht'] += 1
            continue
        stanzas, tune = sheet_stanzas(melody, poem), read_tune(melody_source(melody), melody.repeats)
        carried = [[token != '_' for token in line] for line in rows_below(melody.text, tune)[0]]
        texts = {number: [letters(verse) for verse in verses] for option in arranged(poem.stanzas) for number, verses in option}
        for stanza in stanzas:
            tally['unter den Noten' if stanza.rows else 'Betonungen' if 'Betonungen' in stanza.reason else 'Maß'] += 1
            assert [letters(verse) for verse in stanza.verses] == texts[stanza.number], path.stem
            if not stanza.rows:
                continue
            lines, = rows_below(stanza.rows, tune)
            if stanza.rows != tuple(melody.text):
                assert [[token != '_' for token in line] for line in lines] == [
                    marks[:len(line)] for marks, line in zip(carried, lines)], path.stem
                sung, whole = [letters(verse_of(line)) for line in lines], ''.join(texts[stanza.number])
                assert all(line in whole for line in sung) and all(
                    verse in ''.join(sung) for verse in texts[stanza.number]), (path.stem, stanza.number)
    assert tally == {'unter den Noten': 166, 'Betonungen': 13, 'Maß': 21, 'ohne Gedicht': 1}, tally


def test_song_sheet_files():
    """Was auf dem Blatt steht, in LilyPond und in MusicXML: alle Strophen mit ihrer Nummer, von wem Text und Melodie
    sind, und was nicht passt, als Text darunter."""
    import shutil

    from melody_input import read_melody
    from song_sheet import Poem, credits_of, sheet_stanzas, write_sheet
    try:
        import music21
    except ImportError:
        raise SkipTest("music21 fehlt")
    melody, long = _written(SHEET), ('Morgen kommen', 'auch die „vielen" andern,', *SECOND[2:])
    stanzas = sheet_stanzas(melody, Poem((FIRST, SECOND, long)))
    assert credits_of(melody) == ('Text: A. B.', 'Melodie: N. N., 1700')
    melody.author = 'N. N.'
    assert credits_of(melody) == (None, 'Melodie: N. N.')
    assert credits_of(melody, Poem((FIRST,), source='C. D.')) == ('Text: C. D.', 'Melodie: N. N.')
    melody.author = None
    assert credits_of(melody) == (None, None)
    with tempfile.TemporaryDirectory() as tmp:
        stem = Path(tmp) / 'lied'
        files = write_sheet(melody, stanzas, stem, Poem((FIRST,), source='C. D.'))
        assert [file.name for file in files] == (['lied.pdf'] if shutil.which('lilypond') else []) + ['lied.ly', 'lied.mxl']
        source = (Path(tmp) / 'lied.ly').read_text(encoding='utf-8')
        assert 'title = "Lied"' in source and 'poet = "Text: C. D."' in source and 'composer' not in source
        # Vier Textzeilen, zwei je Strophe, und nur die erste davon trägt die Nummer
        assert re.findall(r'instrumentName = (\S+(?: \\bold "\d\.")?) ', source) == [
            '\\markup \\bold "1."', '""', '\\markup \\bold "2."', '""']
        assert source.count('\\lyricsto "melodie"') == 4 and '"kom" -- "men" "al" -- "le" __ _ "Kin"' in source
        assert '"3." \\column { "Morgen kommen" "auch die „vielen\' andern,"' in source
        score = music21.converter.parse(stem.with_suffix('.mxl'))
        assert (score.metadata.movementName, score.metadata.lyricist) == ('Lied', 'Text: C. D.')
        first = next(iter(score.flatten().notes))
        assert [(lyric.number, lyric.text) for lyric in first.lyrics] == [
            (1, '1. Al'), (2, 'flie'), (3, '2. Mor'), (4, 'auch')]
        assert read_melody(stem.with_suffix('.mxl')).steps == melody.steps
        # Ein anderes Blatt überschreibt es nur mit overwrite, dasselbe entsteht noch einmal
        assert write_sheet(melody, stanzas, stem, Poem((FIRST,), source='C. D.')) == files
        assert write_sheet(melody, stanzas[:1], stem) is None and (Path(tmp) / 'lied.ly').read_text(encoding='utf-8') == source
        assert write_sheet(melody, stanzas[:1], stem, overwrite=True) == files
        source = (Path(tmp) / 'lied.ly').read_text(encoding='utf-8')
        assert '"1."' not in source and '\\markuplist' not in source      # Eine einzige Strophe braucht keine Nummer


def test_song_sheet_command_line():
    """Das Gedicht findet sich von selbst, wird genannt oder steht in einer Datei; ein anderes Blatt bleibt stehen."""
    import song_sheet
    with tempfile.TemporaryDirectory() as tmp:
        tune = Path(tmp) / 'abend.txt'
        tune.write_text(Path('examples/der-mond-ist-aufgegangen.txt').read_text(encoding='utf-8'), encoding='utf-8')

        def run(*args):
            return _said(song_sheet.main, [str(tune), *args])
        stopped, said = run()
        assert stopped is None and 'unter den Noten stehen 7 von 7 Strophen' in said, (stopped, said)
        written = sorted(path.name for path in Path(tmp).iterdir() if path.suffix != '.pdf')
        assert written == ['abend-liedblatt.ly', 'abend-liedblatt.mxl', 'abend.txt'] and 'abend-liedblatt.ly' in said
        source = (Path(tmp) / 'abend-liedblatt.ly').read_text(encoding='utf-8')
        assert 'poet = "Text: Matthias Claudius' in source and source.count('\\lyricsto') == 7
        # Dasselbe mit dem Titel; eine eigene Datei gibt ein anderes Blatt
        assert run('--poem', 'der mond ist AUFGEGANGEN')[0] is None
        poem = Path(tmp) / 'gedicht.txt'
        lines = 'Der Tag ist nun vergangen,', 'die güldnen Sterne prangen', 'am blauen Himmelssaal;', 'Also werd ich auch stehen,', \
            'wann mich wird heißen gehen', 'mein Gott aus diesem Jammertal.'
        poem.write_text('\n'.join(lines), encoding='utf-8')
        stopped, _ = run('--text', str(poem))
        assert 'gibt es schon, mit anderem Inhalt. --overwrite ersetzt das Blatt' in stopped
        stopped, said = run('--text', str(poem), '--output-dir', str(Path(tmp) / 'neu'))
        assert stopped is None and 'auf dem Blatt steht eine Strophe' in said, (stopped, said)
        for args, words in ((('--poem', 'gibt es nicht'), 'gibt es im Projekt nicht'),
                            (('--text', str(Path(tmp) / 'fehlt.txt')), 'fehlt.txt'),
                            (('--poem', 'Der Lindenbaum'), 'Keine Strophe passt auf die Melodie.')):
            stopped, _ = run(*args)
            assert words in str(stopped), (words, stopped)


def test_gui_makes_a_song_sheet():
    """Das Liedblatt aus dem Editor: Das Gedicht im Textfeld gilt, wenn es unter den Noten steht oder dort nichts steht,
    sonst das aus dem Projekt. Jedes Blatt bekommt ein eigenes Verzeichnis."""
    import gui
    from melody_input import MelodyError
    poem = 'Titel: Vögel\n\n' + '\n\n'.join('\n'.join(stanza) for stanza in (FIRST, SECOND, AGAINST))
    with tempfile.TemporaryDirectory() as tmp:
        restore = _with_config(OUTPUT_DIR=tmp)
        try:
            state = gui.melody_to_state(_written(SHEET))
            answer = gui.make_sheet({'state': state, 'text': poem})
            assert answer['says'][0] == 'unter den Noten stehen 2 von 3 Strophen' and answer['refused']
            assert {'ly', 'mxl'} <= set(answer['files']) <= {'ly', 'mxl', 'pdf'}
            assert re.fullmatch(r'gui/[\d_-]+-lied-liedblatt/lied\.ly', answer['files']['ly']), answer['files']
            assert all((Path(tmp) / name).exists() for name in answer['files'].values())
            everything = gui.make_sheet({'state': state, 'text': poem, 'all': True})
            assert everything['says'] == ['unter den Noten stehen 3 von 3 Strophen'] and not everything['refused']
            assert everything['files']['ly'] != answer['files']['ly']
            # Ohne Text unter den Noten gilt das Textfeld, auch sein Titel; ohne beides gibt es nichts zu setzen
            bare = {**state, 'title': '', 'text': []}
            named = gui.make_sheet({'state': bare, 'text': poem})
            assert named['files']['ly'].endswith('-voegel-liedblatt/voegel.ly')
            # Ein Text aus dem Projekt findet sich ohne Textfeld und trotz eines fremden darin, mit dem, von wem er ist
            known = gui.melody_to_state(_written(Path('examples/der-mond-ist-aufgegangen.txt').read_text(encoding='utf-8')))
            for field in ('', poem, gui.load_song(next(song['number'] for song in gui.list_songs()['songs']
                                                       if song['title'] == 'Der Mond ist aufgegangen'))['text']):
                found = gui.make_sheet({'state': known, 'text': field})
                assert found['says'] == ['unter den Noten stehen 7 von 7 Strophen'], found
                assert 'Matthias Claudius' in (Path(tmp) / found['files']['ly']).read_text(encoding='utf-8')
            before = len(list((Path(tmp) / 'gui').iterdir()))
            for request, words in (({'state': bare, 'text': ''}, 'steht kein Text'),
                                   ({'state': {**bare, 'notes': [], 'repeats': []}, 'text': poem}, 'enthält keinen Ton')):
                try:
                    gui.make_sheet(request)
                except MelodyError as error:
                    assert words in str(error), error
                else:
                    raise AssertionError(words)
            assert len(list((Path(tmp) / 'gui').iterdir())) == before      # und es bleibt kein leeres Verzeichnis
        finally:
            restore()


# ====== Kalibrierung an echtem Bach (nur wenn Datensatz vorhanden) ======

def test_rules_calibrated_on_bach():
    """Echte Bach-Sätze müssen unter den gewichteten Satzregeln niedrig
    scoren, sonst würde die Suche normalen Bach bestrafen. Zusätzlich: hart
    gewichtete Regeln (ab 3.0, derzeit nur der Wächter 'stagnation') müssen
    bei Bach tatsächlich selten sein.

    Die Höhe des Scores hängt an der Kalibrierung: Mit den eingebauten
    Gewichten liegt Bachs Median über alle 343 Choräle bei 4.2 gewichteten
    Verstößen je 100 Sechzehntel (5-95 %: 2.1-7.3; in der Stichprobe dieses
    Tests 4.0). Die Schranke 5 fängt ein versehentlich
    viel zu hohes Gewicht ab; ob die Suche überreguliert, zeigt die Zeile
    'Regel-Score' in bach_likeness.py (fertige Sätze gegen Bachs Streuung).
    Bachs Raten je Regel stehen als Kommentar an RULE_WEIGHTS."""
    import json
    import statistics

    import config as C
    if not os.path.exists(C.RAW_DATA_FILE):
        raise SkipTest("Datensatz fehlt")
    data = json.load(open(C.RAW_DATA_FILE))
    per_100_weighted = []
    strict_totals = {name: 0 for name, w in RULE_WEIGHTS.items() if w >= 3.0}
    total_steps = 0
    for idx in range(6, min(len(data), 720), 12):  # Originaltonarten (Stichprobe)
        src, tgt = data[idx]
        steps = num_steps(src)
        total_steps += steps
        per_100_weighted.append(100 * rule_violation_score(tgt.split()) / steps)
        for name, n in count_rule_violations_by_rule(tgt.split()).items():
            if name in strict_totals:
                strict_totals[name] += n
    # kalibrierte Gewichte + Kaskaden-Dämpfung + Idiom-Erlass (PAIR_IDIOMS)
    median = statistics.median(per_100_weighted)
    assert median < 5, f"Bach-Median {median:.1f} gewichtete Verstöße/100 — Gewichte zu streng?"
    for name, n in strict_totals.items():
        rate = 100 * n / total_steps
        assert rate < 0.5, f"Regel '{name}' ist streng gewichtet, aber Bach verstößt {rate:.2f}/100 dagegen"


# ====== Der Testlauf selbst ======

def test_runner_goes_on_after_errors():
    """Kein Ausgang eines Tests beendet den Lauf. Übersprungen ist nur, wozu
    etwas fehlt; ein installiertes Paket, das nicht lädt, ist ein Fehler. Was
    ein Test in config ändert, gilt für den nächsten nicht mehr."""
    def fails():
        print("vorher geschrieben")
        assert 1 == 2

    def breaks():
        raise RuntimeError("kaputt")

    def leaves():
        sys.exit(3)

    def skips():
        raise SkipTest("Datensatz fehlt")

    def lacks_package():
        import gibt_es_nicht_als_paket  # noqa: F401

    def lacks_part():
        raise ModuleNotFoundError("Could not import module 'X'")      # so meldet es transformers

    def lacks_own_module():
        raise ModuleNotFoundError("No module named 'rules'", name='rules')

    def partly():
        print("  (übersprungen: a.json fehlt)\nsonst nichts")

    def changes_settings():
        C.RAW_DATA_FILE = 'eine andere Datei'
        raise RuntimeError("kaputt")

    def outcome(function):
        return _run_test('test', function)[1:3]

    assert outcome(partly) == ('ok', "(übersprungen: a.json fehlt)") and outcome(lambda: None) == ('ok', '')
    assert outcome(skips) == ('übersprungen', "Datensatz fehlt")
    assert outcome(lacks_package) == ('übersprungen', "Paket gibt_es_nicht_als_paket fehlt")
    for function, words in ((fails, ("assert 1 == 2", "vorher geschrieben")), (breaks, ("RuntimeError: kaputt",)),
                            (leaves, ("SystemExit: 3",)), (lacks_part, ("Could not import",)),
                            (lacks_own_module, ("'rules'",))):
        status, message = outcome(function)
        assert status == 'gescheitert' and all(word in message for word in words), function.__name__
    data_file = C.RAW_DATA_FILE
    assert outcome(changes_settings)[0] == 'gescheitert' and C.RAW_DATA_FILE == data_file


# ====== Runner ======

def _missing_package(error):
    """Name des Pakets, wenn ein Import scheitert, weil es nicht installiert
    ist, sonst None. Ein installiertes Paket, das sich nicht laden lässt, und
    ein fehlendes Modul des Projekts sind Fehler."""
    import importlib.util
    name = (getattr(error, 'name', None) or '').split('.')[0]
    if not isinstance(error, ModuleNotFoundError) or not name:
        return None
    own = os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), name + '.py'))
    return None if own or importlib.util.find_spec(name) else name


def _run_test(name, function=None):
    """Führt einen Test aus. Was er schreibt, erscheint nur bei einem Fehler,
    dazu die Zeilen über übersprungene Teile. Was er an den Einstellungen in
    config ändert, gilt nur für ihn: Der nächste läuft im selben Prozess.
    Returns (Name, 'ok' | 'übersprungen' | 'gescheitert', Meldung, Sekunden)."""
    import time
    import traceback
    said, start = io.StringIO(), time.perf_counter()
    settings = {key: value for key, value in vars(C).items() if key.isupper()}
    try:
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
            (function or globals()[name])()
        status = 'ok'
        message = '\n'.join(line.strip() for line in said.getvalue().splitlines() if '(übersprungen' in line)
    except SkipTest as reason:
        status, message = 'übersprungen', str(reason)
    except (Exception, SystemExit) as error:
        package = _missing_package(error)
        status = 'übersprungen' if package else 'gescheitert'
        message = f"Paket {package} fehlt" if package else traceback.format_exc() + said.getvalue()
    vars(C).update(settings)
    return name, status, message, time.perf_counter() - start


def _main(argv=None):
    import argparse
    from concurrent.futures import ProcessPoolExecutor
    parser = argparse.ArgumentParser(description="Tests für ChoraleHarmonizer")
    parser.add_argument('names', nargs='*', help="nur Tests, deren Name einen dieser Texte enthält")
    parser.add_argument('-j', '--jobs', type=int, default=min(4, os.cpu_count() or 1),
                        help="Prozesse (Standard: %(default)s)")
    parser.add_argument('--slowest', type=int, default=0, metavar='N', help="am Ende die N langsamsten Tests nennen")
    args = parser.parse_args(argv)
    names = [name for name, value in sorted(globals().items()) if name.startswith('test_') and callable(value)
             and (not args.names or any(part in name for part in args.names))]
    if not names:
        parser.error("kein Test heißt so")

    if args.jobs > 1:      # sonst rechnet torch in jedem Prozess auf allen Kernen
        os.environ.setdefault('OMP_NUM_THREADS', '1')
    results = []
    with ProcessPoolExecutor(args.jobs) if args.jobs > 1 else contextlib.nullcontext() as pool:
        for result in (pool.map if pool else map)(_run_test, names):
            name, status, message, _ = result
            results.append(result)
            if status == 'gescheitert':
                print(f"✗ {name}\n    " + message.rstrip().replace('\n', '\n    '), flush=True)
            else:
                sign, note = '✓' if status == 'ok' else '○', f"  ({message.strip('()')})" if message else ''
                print(f"{sign} {name}{note}", flush=True)
    for name, _, _, seconds in sorted(results, key=lambda result: -result[3])[:args.slowest]:
        print(f"{seconds:6.1f} s  {name}")
    count = {status: sum(result[1] == status for result in results) for status in ('ok', 'übersprungen', 'gescheitert')}
    print(f"\n{count['ok']} von {len(results)} Tests bestanden, {count['übersprungen']} übersprungen, "
          f"{count['gescheitert']} gescheitert")
    return 1 if count['gescheitert'] else 0


if __name__ == "__main__":
    sys.exit(_main())
