"""Fertige Sätze vergleichen, von Hand ändern und als neuen Lauf sichern.

Was die Oberfläche (gui.py) mit den Fassungen eines Satzes tut, außer sie neu schreiben zu lassen (rewriting.py). Das geht
ohne torch.

    compared     die Stellen, an denen zwei Fassungen auseinandergehen, und worauf dort zu hören ist
    moved        derselbe Satz mit einem Ton, der eine Stufe oder einen Halbton höher oder tiefer liegt
    rule_change  welche Regelereignisse eine Änderung bringt und welche sie nimmt
    save         eine geänderte Fassung als neuer Lauf; der alte bleibt, wie er ist

Ein Satz ist überall der 'S A T B ;'-Text aus saetze.json, eine Rasterstelle ein Sechzehntel ab 0.
"""

import collections
import itertools
import re
import shutil
from pathlib import Path

from analysis import NO_CHORD, beats, line_spans
from harmony import MAJOR_SCALE, chord_text, note_name, spell_midi
from melody_input import midi_to_token
from notation import has_pickup, nominal_bar, read_chorale, voice_events
from rules import rule_key, rule_violation_events
from run_files import FILE_KINDS, analysis_rows, export_setting, version_stem, write_analysis, write_settings
from ties import strike_again
from token_format import joined_groups, lower_voices, source_steps, sounding_tokens, target_groups, token_to_midi

VOICES = ('Sopran', 'Alt', 'Tenor', 'Bass')
NAMED_BEATS = 4             # bis zu so vielen Schlägen nennt eine Stelle die Töne aller Stimmen, darüber nur die des Basses
LOWEST, HIGHEST = 28, 84    # E bis c‴: Weiter reicht kein Chor


class SettingError(ValueError):
    """Ein Satz passt nicht zur Melodie, oder er lässt sich so nicht ändern."""


def checked(source, setting):
    """Derselbe Satz, wenn er zu dieser Melodie gehört und lesbar ist; sonst SettingError."""
    groups = target_groups(str(setting))
    if [group[0] for group in groups] != source_steps(source) or any(len(group) != 4 for group in groups):
        raise SettingError("Der Satz passt nicht zur Melodie.")
    unknown = sorted({token for group in groups for token in group[1:] if token_to_midi(token) is None})
    if unknown:
        raise SettingError(f"Im Satz steht etwas anderes als Töne: {', '.join(unknown)}")
    return joined_groups(source, groups)


# ====== STELLEN BENENNEN ======

def bar_and_beat(layout, step):
    """(Takt, Schlag) einer Rasterstelle, gezählt wie in der Oberfläche: Der Auftakt ist Takt 0, und seine Schläge zählen
    vom Ende des vollen Takts her."""
    bars, number, begin = layout['bars'], 0, 0
    while number < len(bars) - 1 and begin + bars[number] <= step:
        begin += bars[number]
        number += 1
    first, meter = [change for change in layout['meters'] if change[0] <= number][-1]
    missing = max(0, nominal_bar(meter) - bars[number]) if number == first else 0
    return number + (not has_pickup(layout)), (step - begin + missing) // 4 + 1


def place_name(layout, start, stop):
    """'Takt 3, Schlag 2 bis 4', 'Takt 3 bis 4', 'Auftakt': die Schritte start bis vor stop."""
    barlines = {0, *itertools.accumulate(layout['bars'])}
    (bar, beat), (last_bar, last_beat) = bar_and_beat(layout, start), bar_and_beat(layout, stop - 1)

    def name(number):
        return f'Takt {number}' if number else 'Auftakt'

    if start in barlines and stop in barlines:
        return name(bar) if bar == last_bar else f"{name(bar)} bis {last_bar if bar else name(last_bar)}"
    if (bar, beat) == (last_bar, last_beat):
        return f'{name(bar)}, Schlag {beat}'
    return f'{name(bar)}, Schlag {beat} bis ' + (str(last_beat) if bar == last_bar else f'{name(last_bar)}, Schlag {last_beat}')


def pitch_name(midi, signature):
    """Ein Ton mit seiner Oktave: 'G', 'c', 'fis', 'b′', 'c″'."""
    text, octave = note_name(midi % 12, signature), int(spell_midi(midi, signature).lstrip('ABCDEFG#-'))
    return text + ' ′″‴'[min(octave, 6) - 3].strip() if octave >= 3 else text.capitalize() + '₁' * (octave < 2)


# ====== ZWEI FASSUNGEN VERGLEICHEN ======

def _pitches(setting):
    return [[token_to_midi(token) for token in row] for row in sounding_tokens(setting)]


def _runs(values):
    """Aufeinanderfolgende Wiederholungen nur einmal."""
    return [value for value, _ in itertools.groupby(values)]


def _joined(grid, differing, lines):
    """Aufeinanderfolgende Schläge, die sich unterscheiden, als [Beginn, Ende]; mit ihrer Zeile endet auch eine Stelle."""
    out, ends = [], {end for _, end in lines}
    for (step, length, _), differs in zip(grid, differing):
        if differs and out and out[-1][1] == step and step not in ends:
            out[-1][1] = step + length
        elif differs:
            out.append([step, step + length])
    return out


def compared(source, setting, other, harmony_only=False):
    """Wo zwei Sätze zu einer Melodie auseinandergehen.

    harmony_only: nur die Stellen, an denen ein anderer Klang steht, gleich in welcher Umkehrung. Zwei ganze Fassungen
    haben fast auf jedem Schlag irgendeinen anderen Ton; erst der Klang sagt dort, wo sich das Hinhören lohnt.

    Returns: {'places': je Stelle 'start', 'stop', 'where' (place_name) und 'text' (was der erste Satz statt des zweiten
    hat); 'notes': je Satz die Töne, in denen der andere etwas anderes hat: [Stimme, Rasterstelle]}"""
    layout, other_layout = (read_chorale(source, lower_voices(text)) for text in (setting, other))
    rows, others, signature = _pitches(setting), _pitches(other), layout['signature'] or 0
    grid, chords = beats(layout), [[chord for *_, chord in beats(own)] for own in (layout, other_layout)]
    voices = [[voice for voice in (3, 2, 1) if any(rows[s][voice] != others[s][voice] for s in range(step, step + length))]
              for step, length, _ in grid]
    harmony = [(own and own[:2]) != (then and then[:2]) for own, then in zip(*chords)]

    def tones(table, voice, start, stop):
        return ' '.join(pitch_name(midi, signature) if isinstance(midi, int) else 'Pause'
                        for midi in _runs(table[s][voice] for s in range(start, stop)))

    places = []
    for start, stop in _joined(grid, harmony if harmony_only else voices, line_spans(layout)):
        inside = [i for i, (step, *_) in enumerate(grid) if start <= step < stop]
        changed = [voice for voice in (3, 2, 1) if any(voice in voices[i] for i in inside)]
        named = [voice for voice in changed if voice == 3 or not harmony_only and len(inside) <= NAMED_BEATS]
        own, then = ([chord_text(chord, signature) if chord else NO_CHORD for chord in _runs(column[i] for i in inside)]
                     for column in chords)
        parts = [f"{' '.join(own)} statt {' '.join(then)}"] if any(harmony[i] for i in inside) else []
        parts += [f'{VOICES[voice]} {tones(rows, voice, start, stop)} statt {tones(others, voice, start, stop)}' for voice in named]
        rest = ' und '.join(VOICES[voice] for voice in reversed(changed) if voice not in named)
        if rest and 3 not in changed:
            parts.append(f'{rest} anders, der Bass bleibt')
        elif rest and not harmony_only:
            parts.append(f'{rest} anders')
        places.append({'start': start, 'stop': stop, 'where': place_name(layout, start, stop), 'text': '; '.join(parts)})
    notes = [[[voice, begin] for voice, tokens in enumerate(lower_voices(text), 1)
              for begin, length, midi, _ in voice_events(tokens)
              if any(mine[s][voice] != theirs[s][voice] for s in range(begin, begin + length))]
             for text, mine, theirs in ((setting, rows, others), (other, others, rows))]
    return {'places': places, 'notes': notes}


# ====== EINEN SATZ ÄNDERN ======

def moved(source, setting, voice, step, by, chromatic=False):
    """Der Satz, in dem der Ton, den diese Stimme (1: Alt bis 3: Bass) an der Rasterstelle singt, um by Stufen der
    Tonleiter höher (negativ: tiefer) liegt, mit chromatic um so viele Halbtöne. Der ganze Ton bewegt sich, auch über den
    Taktstrich. Returns: (Satz, Rasterstelle, an der der Ton beginnt)."""
    groups = target_groups(setting)
    if voice not in (1, 2, 3) or not 0 <= step < len(groups) or not by:
        raise SettingError("Ändern lassen sich Alt, Tenor und Bass, Ton für Ton.")
    while step >= 0 and groups[step][voice] == '_':
        step -= 1
    midi = token_to_midi(groups[step][voice]) if step >= 0 else None
    if not isinstance(midi, int):
        raise SettingError(f"Im {VOICES[voice]} klingt dort kein Ton.")
    signature = read_chorale(source, [])['signature'] or 0
    scale, direction = {(7 * signature + degree) % 12 for degree in MAJOR_SCALE}, 1 if by > 0 else -1
    for _ in range(abs(by)):
        midi += direction
        while not chromatic and midi % 12 not in scale:
            midi += direction
    if not LOWEST <= midi <= HIGHEST:
        raise SettingError(f"Weiter reicht der Umfang nicht: {pitch_name(midi, signature)}.")
    groups[step][voice] = midi_to_token(midi)
    return joined_groups(source, groups), step


def rule_events(source, setting, closes=None):
    """Regelereignisse eines Satzes: [(Rasterstelle, Regelname)]. closes: gewählte Schlussklänge; der der letzten Zeile
    ist der Schlusston, an dem der Satz gemessen wird."""
    key, final = rule_key(source)
    lines = sum(token.endswith('^') for token in source_steps(source))
    final = next((root for line, root, _ in closes or () if line == lines - 1), final)
    return rule_violation_events(strike_again(source, setting).split(), key, final)


def rule_change(before, after):
    """Was sich an Regelereignissen (rule_events) ändert -> (neue, weggefallene)."""
    old, new = (collections.Counter(map(tuple, events)) for events in (before, after))
    return sorted((new - old).elements()), sorted((old - new).elements())


# ====== SICHERN ======

def origin(label):
    """Womit eine Fassung angefangen hat: 'ausgewogen-2' -> 'ausgewogen', 'Bach, BWV 269' -> 'Bach'; 'Fassung', wenn es
    kein Preset gab."""
    return 'Bach' if label.startswith('Bach') else 'Fassung' if label == 'ChoraleHarmonizer' else re.sub(r'-\d+$', '', label)


def save(old_dir, new_dir, meta, entry, info, root, setting):
    """Sichert eine geänderte Fassung im neuen Verzeichnis new_dir, zusammen mit allen Fassungen, die der Choral im alten
    schon hat, und ihren Dateien. Das alte bleibt, wie es ist.

    meta, entry: aus der saetze.json des alten Laufs; info: was über den Choral bekannt ist (Titel, Text, Wiederholungen);
    root: wie die Fassung heißt, aus der sie entstanden ist, 'ausgewogen' oder 'Bach'. Returns: ihr Name, 'ausgewogen-2'."""
    source, name, presets = entry['src'], entry.get('name', str(entry['index'])), list(meta.get('presets') or [None])
    setting, first = checked(source, setting), origin(root)
    label = next(text for text in (f'{first}-{number}' for number in itertools.count(2)) if text not in presets)
    kept = [version_stem(name, own) for own in ['Bach'] * bool(entry.get('bach')) + presets[:len(entry['outs'])]]
    Path(new_dir).mkdir(parents=True)
    for stem, kind in itertools.product(kept, FILE_KINDS):
        if (path := Path(old_dir) / f'{stem}.{kind}').is_file():
            shutil.copy2(path, new_dir)
    by = {'Bach': 'Johann Sebastian Bach', 'Fassung': 'ChoraleHarmonizer'}.get(first, f'ChoraleHarmonizer ({first})')
    export_setting(source, setting, Path(new_dir) / version_stem(name, label), info if 'title' in info else None,
                   f'{by}, geändert', (meta.get('overrides') or {}).get('PLAY_REPEATS'))
    outs, title = [*entry['outs'], setting], info.get('title') or ' '.join(source.split()[:2])
    versions = [('Bach', entry['bach'])] * bool(entry.get('bach')) \
        + [(own or 'ChoraleHarmonizer', text) for own, text in zip([*presets, label], outs)]
    write_analysis(new_dir, [(f'{name}  {title}', analysis_rows(source, versions, info.get('text'))[1])], meta.get('model_dir'))
    write_settings(new_dir, {**meta, 'presets': [*presets, label]},
                   [{**entry, 'outs': outs, 'files': [*kept, version_stem(name, label)],
                     'changed': {**(entry.get('changed') or {}), label: root}}])
    return label
