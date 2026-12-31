"""Kirchenlieder, die Bach nicht gesetzt hat (config.HYMN_DIR), als Melodien für das Melodiemodell.

  books/     Melodien aus Choralbüchern des 18. Jahrhunderts, viele je Datei: Ein neues Lied beginnt mit
             seiner Zeile "Titel:".
  songs/     Lieder mit der ersten Strophe unter den Noten, eines je Datei, wie examples/*.txt.
  texts.txt  weitere Strophen dazu, im Format von examples/gedichte/*.txt.

Herkunft, Auswahl und Lizenz stehen dort in README.md: Die MIT-Lizenz des Repositorys gilt für sie nicht.
train_melody_model.py gibt sie den Netzen in der Feinabstimmung mit kleinem Gewicht zu den Chorälen dazu.
"""

import functools
import re
import statistics
from pathlib import Path

import config as C
from melody_input import melody_source, parse_token_text
from melody_notes import Tune, bar_length, line_bounds, make_slots, read_tune


@functools.lru_cache(1)
def melodies():
    """Alle Lieder als melody_input.Melody: erst die Choralbücher, dann die Lieder mit Text."""
    root = Path(C.HYMN_DIR)
    blocks = [block for path in sorted((root / 'books').glob('*.txt'))
              for block in re.split(r'(?m)^(?=Titel:)', path.read_text(encoding='utf-8'))[1:]]
    blocks += [path.read_text(encoding='utf-8') for path in sorted((root / 'songs').glob('*.txt'))]
    return tuple(map(parse_token_text, blocks))


def in_quarters(tune):
    """Die Melodie mit verdoppelten Dauern, wenn ihr mittlerer Ton nur ein Achtel dauert: Bei Bach trägt
    das Viertel die Silbe."""
    if statistics.median(slot.length for slot in tune.slots) > 2:
        return tune
    rows = [[(2 * slot.pos, 2 * slot.length, slot.end) for slot in tune.slots[first:last + 1]]
            for first, last in line_bounds(tune.slots)]
    meter = 2 * tune.meter[0], tune.meter[1]
    return Tune(slots=make_slots(rows, meter), pitches=tune.pitches, mode=tune.mode, meter=meter, tonic=tune.tonic,
                repeats=tune.repeats)


@functools.lru_cache(1)
def tunes():
    """Die Lieder als Tunes, ohne solche mit Taktwechsel."""
    out = []
    for melody in melodies():
        tune = in_quarters(read_tune(melody_source(melody), melody.repeats))
        bar = bar_length(tune.meter)
        if all((slot.pos + slot.length) % bar == after.pos for slot, after in zip(tune.slots, tune.slots[1:])):
            out.append(tune)
    return tuple(out)
