"""Tests für ChoraleHarmonizer.

Aufruf:  python tests.py        (oder: pytest tests.py, falls pytest installiert)

Getestet werden die reinen Logik-Bausteine (Satzregeln, Tokenverarbeitung,
Export) — kein Training, kein Modell nötig.
"""

import contextlib
import io
import math
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

C_STYLE_CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'style_config.json')

import config as C
from notation import export_chorale
from rules import (RULE_WEIGHTS, RuleState, count_rule_violations, count_rule_violations_by_rule,
                   rule_violation_events, rule_violation_score)
from token_format import (analyze_source, lower_voices, num_steps, parse_grid, source_steps,
                          target_groups, token_to_midi)


C.EXPORT_PDF = False  # die Export-Tests sollen LilyPond nicht brauchen; der PDF-Test schaltet es selbst ein
C.EXPORT_MP3 = False  # und MuseScore auch nicht; die MP3-Tests schalten es selbst ein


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
        return  # ohne LilyPond gibt es kein PDF; der Export selbst ist oben geprüft
    src = "3/4 A:minor A4 _ _ _ B4 _ _ _ C5^ _ _ _"
    tgt = "E4 C4 A3 ; _ _ _ ; _ _ _ ; _ _ _ ; E4 B3 G#3 ; _ _ _ ; _ _ _ ; _ _ _ ; E4 C4 A3 ; _ _ _ ; _ _ _ ; _ _ _ ;"
    C.EXPORT_PDF = True
    try:
        with tempfile.TemporaryDirectory() as d:
            files = _export(src, tgt, os.path.join(d, 't4'))
            assert files[-1].endswith('.pdf') and os.path.getsize(files[-1]) > 1000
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
        return  # ohne MuseScore gibt es keine MP3-Datei; dass der Export dann weiterläuft, steht unten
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
    das gilt auch für die Hörproben."""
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
        return  # ohne LilyPond gibt es kein PDF; der Quelltext ist oben geprüft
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
        return  # ohne MuseScore gibt es keine MP3-Dateien (test_export_goes_on_without_musescore)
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
    from generation import chord_label, systematic_resample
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
    from generation import chord_label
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
        (_LEADING, (7, 'M'), (5, 'M'), 0, 0, False),
        (_FINAL, (0, 'M'), (7, 'M'), 0, 0, False)]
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
    assert first == (_LEADING, (7, 'M'), (9, 'm'), 0, 0, True)
    assert counts(moving)['zeilenschluss_III_dur'] == 0
    # unter einem Schlusston ohne weiteren Schlag kann nichts wechseln
    assert observed_endings(_TWO_LINES, _two_lines("B4^ G4 D4 G3"), [])[0][5] is None
    # in Moll ist die III. Stufe die Durparallele
    minor = feature_counts(_quarters("C5^ G4 E4 C3").split(), (9, 'minor'))
    assert minor['zeilenschluss_III_moll'] == 1 and minor['zeilenschluss_III_dur'] == 0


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


def test_search_accounts_for_endings_exactly():
    """Die Buchführung der Suche an den Zeilenschlüssen: Vorausschau und
    abgelöste Klänge heben sich auf. Am Ende steht bei jedem Kandidaten genau
    die Summe Gewicht mal Merkmal seines fertigen Satzes."""
    import torch
    from phrase_endings import ending_context
    from rules import TEXTURE_WEIGHTS, feature_counts, rule_key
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
                'zeilenschluss_III_wiederholt': 0.4, 'einsatz_achtel': -0.3}
    try:
        for look_ahead, propose in ((False, False), (True, False), (True, True)):
            restore = _with_config(CONSENSUS_WEIGHT=0.0, SAMPLING_FLOOR=0.0, ENDING_LOOKAHEAD=look_ahead,
                                   ENDING_PROPOSAL=propose)
            try:
                RULE_WEIGHTS.update({name: 0.0 for name in RULE_WEIGHTS})
                RULE_WEIGHTS['schluss_nicht_grundton'] = 4.0
                TEXTURE_WEIGHTS.update({name: features.get(name, 0.0) for name in TEXTURE_WEIGHTS})
                torch.manual_seed(4)
                outs, info = harmonizer.sample(source, 16, search=True, repeats=[])
                assert info['resamplings'] > 0
                for out, score in zip(outs, info['texture_scores']):
                    counted = feature_counts(out.split(), key, final, ending_context(source, [], table))
                    expected = sum(weight * counted[name] for name, weight in features.items())
                    assert abs(score - expected) < 1e-6, (look_ahead, propose, score, expected)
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
    """Ohne Startdatei kalibriert measure_rule_weights.py mit den Schaltern des
    heutigen Stands (rules.CALIBRATION_OPTIONS); mit Startdatei gelten deren
    Schalter, auch wenn die Datei aus der Zeit vor den Schaltern stammt (sonst
    wechselte --only an einem älteren Modell nebenbei die Suche). Ein Wert in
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
    """Ein Warmstart bringt mitgebrachte Gewichte in die Grenzen von heute,
    aber nur die, die nachgestellt werden: Eine ältere Datei kann ein
    negatives Gewicht für ein Merkmal enthalten, das nicht mehr belohnt wird."""
    from measure_rule_weights import within_bounds
    start = {'zeilenschluss_III_wiederholt': -0.19, 'zeilenschluss_III_moll': 0.36, 'einsatz_achtel': -0.23,
             'stagnation': 100.0, 'parallelen': 9.5}
    weights = dict(start)
    within_bounds(weights, only={'zeilenschluss_III_wiederholt', 'zeilenschluss_III_moll'})
    assert weights == {**start, 'zeilenschluss_III_wiederholt': 0.0}
    weights = dict(start)
    within_bounds(weights)
    assert weights == {**start, 'zeilenschluss_III_wiederholt': 0.0, 'parallelen': 8.0}, "die Wächter-Regel bleibt"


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
        print("  (übersprungen: Datensatz fehlt)")
        return
    from style_model import get_style_scorer
    scorer = get_style_scorer()
    if not scorer.active:
        print("  (übersprungen: Stil-Terme deaktiviert)")
        return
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
        print(f"  (übersprungen: {C.RAW_DATA_FILE} oder ihr Verzeichnis fehlt)")
        return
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
        def transform(self, source, repeats=None):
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
        def transform(self, source, repeats=None):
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

        def transform(self, source, repeats=None):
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
    from generation import write_test_outputs
    bach = _voices_to_target(_LINES_SOURCE, _LINES_VOICES)
    other = [list(voice) for voice in _LINES_VOICES]
    other[1][28], other[2][28] = 'F#4', 'B2'
    own = _voices_to_target(_LINES_SOURCE, other)

    class Stub:
        def transform(self, source, repeats=None):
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
    assert printed.rstrip().endswith('analyse.txt')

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
        print("  (übersprungen: eine der beiden Datendateien fehlt)")
        return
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
        print("  (übersprungen: eine der beiden Datendateien fehlt)")
        return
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
    import collections

    from bach_chorales import measured_key
    from data_prep import ORIGINAL_KEY, split_chorales
    from harmony import key_token, parse_key
    from music_tokenizer import MusicTokenizer
    loaded = [_load_data_file(path) for path in (C.ESTIMATED_KEYS_DATA_FILE, C.RAW_DATA_FILE)]
    if None in loaded:
        print("  (übersprungen: eine der beiden Datendateien fehlt)")
        return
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
            "--fermatas, --repeats, --text, --title und --part gehören zu einer einzelnen Melodie")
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
    Wiederholungszeichen gehen in die Suche, Titel, Verfasser, Text und
    Wiederholung ins Notenbild und nach saetze.json; der Zufall einer Fassung
    hängt an der Melodie. Einen Satz von Bach gibt es nicht."""
    import generation
    from bach_likeness import load_result
    from generation import preset_number, setting_seed, write_test_outputs
    asked, seeds = [], []

    class Stub:
        def transform(self, source, repeats=None):
            asked.append((source, repeats))
            return _SHORT_SETTING

    entry = {'name': 'lied', 'source': _SHORT_SOURCE, 'title': 'Mein Lied', 'subtitle': 'Melodie: Ich',
             'text': ['Ei- ne Zeil'], 'repeats': [[0, 1]], 'seed_id': 4711}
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
    assert asked == [(_SHORT_SOURCE, [[0, 1]]), (_SHORT_SOURCE, None)]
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
    assert [entries[0][key] for key in ('name', 'title', 'subtitle', 'text', 'repeats')] == \
        ['lied', 'Mein Lied', 'Melodie: Ich', ['Ei- ne Zeil'], [[0, 1]]]
    assert entries[1]['title'] == 'ohne' and 'text' not in entries[1] and 'repeats' not in entries[1]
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
                              '--text', 'c d', '--transpose', '-2', '--meter', '3/4', '--part', 'Sopran'])
    assert args.files == ['a.musicxml', 'b.txt']
    assert melody_options(args) == MelodyOptions(key='G:dorian', meter='3/4', upbeat=1.0, text=['a b', 'c d'],
                                                 part='Sopran', transpose=-2)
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
        print("  (übersprungen: Datensatz fehlt)")
        return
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


# ====== Runner ======

if __name__ == "__main__":
    tests = [(name, fn) for name, fn in sorted(globals().items())
             if name.startswith('test_') and callable(fn)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"✓ {name}")
        except AssertionError as e:
            failed += 1
            print(f"✗ {name}: {e}")
    print(f"\n{len(tests) - failed}/{len(tests)} Tests bestanden")
    sys.exit(1 if failed else 0)