"""Das Token-Format der Choräle (v2.2): Quelle und Satz lesen und zerlegen.

Ein Choral liegt auf einem Sechzehntelraster und besteht aus zwei Texten:

  Quelle:  4/4 G:major D5 _ _ _ | G5 _ _ _ F#5 _ _ _ G5^ _ _ _
           Kopf (Taktart, Tonart), dann der Sopran: ein Token je Sechzehntel.
           Die Tonart nennt den Grundton, auf dem der Choral schließt, und
           den Modus: major, minor oder eine Kirchentonart (dorian, phrygian,
           mixolydian), siehe harmony.MODES. Jedes Token des Kopfs enthält
           '/' oder ':'; daran erkennen es alle, die eine Quelle lesen.
  Satz:    D5 B4 G4 G3 ; _ _ _ _ ; _ _ _ _ ; _ _ _ _ ; | G5 B4 D4 G3 ; ...
           je Sechzehntel eine Gruppe 'S A T B ;'. Das ist die Zielsequenz
           des Modells und die Form, in der fertige Sätze gespeichert werden.

Tokens einer Stimme:

  C5  F#4  B-3   Einsatz eines Tons: Notenname mit Oktave in der Schreibweise
                 von music21 ('#' Kreuz, '-' Be). Es kommen nur die zwölf Namen
                 C C# D E- E F F# G G# A B- B vor; die tonartgerechte
                 Schreibweise stellt harmony.spell_midi wieder her.
  G5^            Einsatz mit Fermate (nur im Sopran)
  _              der Klang des vorigen Sechzehntels hält an
  R              Einsatz einer Pause
  |              Taktstrich, in Quelle und Satz vor dem ersten Sechzehntel
                 jedes Takts außer dem ersten (ein Auftakt ist der erste,
                 kürzere Takt)

Der Sopran steht auch im Satz, obwohl er vorgegeben ist (Idee aus DeepBach
und constraint-transformer-bach): Der Decoder sieht Melodie, Metrum und
Fermaten an jeder Stelle vor sich, statt sie über die Cross-Attention
abzählen zu müssen. Beim Erzeugen sind diese Stellen erzwungen.

Den Datensatz schreibt bach_chorales.py. Das Modell sieht den Satz in einer
eigenen Ansicht (Stimmreihenfolge, Vorschau-Tokens): data_prep.to_model_view,
und die Quelle mit der Tonart in tonaler Lesart: model_source.

Dieses Modul hängt nur von harmony.py ab.
"""

from harmony import CHURCH_MODES, key_token, name_to_midi, parse_mode, tonal_key

GROUP_TOKENS = 5  # Tokens einer Gruppe im Satz: 'S A T B ;'


# Wissen über die Melodie je Sechzehntel-Schritt, das nicht in der Quelle steht (config.ALIGN_REPEAT;
# data_prep.repeat_marks zählt es, aligned_model.py legt es als Einbettung auf die Eingaben): Endet die
# laufende Zeile vor einem Wiederholungszeichen? Unbekannt ist ein eigener Wert, damit das Modell auch
# setzt, wenn niemand es sagt.
REPEAT_UNKNOWN, REPEAT_NONE, REPEAT_AHEAD = 0, 1, 2
INFO_VALUES = 3


# ====== TONHÖHEN ======

_MIDI_CACHE = {}


def token_to_midi(tok):
    """Notenname (music21-Stil, z.B. 'B-3', 'C#4', 'E-4^') -> MIDI-Nummer;
    'R'/'_' werden unverändert zurückgegeben, Unparsebares -> None."""
    try:
        return _MIDI_CACHE[tok]
    except KeyError:
        pass
    name = tok.rstrip('^')
    result = name if name in ('R', '_') else name_to_midi(name)
    _MIDI_CACHE[tok] = result
    return result


# ====== QUELLE ======

def source_steps(source):
    """Die Sopran-Tokens der Quelle, eines je Sechzehntel (ohne Kopf und Taktstriche)."""
    return [t for t in source.split() if t != '|' and '/' not in t and ':' not in t]


def melody_of(source):
    """Die Melodie einer Quelle: alles außer dem Tonart-Token. Daran lässt
    sich ein Choral über Datendateien mit verschiedenen Tonart-Tokens hinweg
    wiedererkennen ('B:minor' geschätzt, 'F#:phrygian' gemessen)."""
    return ' '.join(token for token in source.split() if ':' not in token)


def model_source(source):
    """Quelle, wie der Encoder sie sieht. Dur und Moll bleiben, wie sie
    dastehen. Eine Kirchentonart wird zu ihrer tonalen Lesart mit einer Marke
    dahinter: 'F#:phrygian' -> 'B:minor :phrygian'. So steht vorn weiter eines
    der 24 Tokens, die das Modell aus allen Chorälen kennt, und die Marke gilt
    in jeder Transposition: Für die wenigen Choräle einer Kirchentonart muss
    es nicht je Grundton ein eigenes Token lernen."""
    tokens = source.split()
    for position, token in enumerate(tokens):
        if ':' in token:
            final, mode = parse_mode(token)
            if mode not in CHURCH_MODES:
                return source
            tokens[position:position + 1] = [key_token(*tonal_key(final, mode)), ':' + mode]
            return ' '.join(tokens)
    return source


def num_steps(source):
    """Länge der Melodie in Sechzehnteln; mindestens 1, damit sie als Nenner taugt."""
    return max(1, len(source_steps(source)))


def analyze_source(sequence: str):
    """Aufbau einer Quelle: wo im Satz jedes Sechzehntel steht, wo Takte,
    Fermaten und Zeilen liegen.

    Returns dict:
      step_tokens:        Sopran-Token je 16tel-Schritt (inkl. '^' und '_')
      group_starts:       Zielposition (Decoder) des Gruppenanfangs je Schritt
      bar_positions:      Zielpositionen der Taktstriche
      bar_before:         je Schritt: steht ein Taktstrich unmittelbar davor?
      measure_pos:        je Schritt: Sechzehntel-Index im Takt (Schlag = Vielfaches von 4)
      fermata_steps:      Schrittindizes mit Fermate
      phrase_start_steps: Schrittindizes, an denen eine neue Phrase beginnt
                          (Stückanfang und jeder erste Onset nach einer Fermate)
      total_len:          Gesamtlänge der Zielsequenz in Tokens
    """
    step_tokens = []
    group_starts = []
    bar_positions = []
    bar_before = []
    measure_pos = []
    fermata_steps = set()
    phrase_start_steps = [0]
    pos = 0
    idx_in_measure = 0
    pending_bar = False
    after_fermata = False
    for tok in sequence.split():
        if '/' in tok or ':' in tok:
            continue  # Taktart-/Tonart-Token: nur Encoder-Info, kein 16tel-Schritt
        if tok == '|':
            bar_positions.append(pos)
            pos += 1
            idx_in_measure = 0
            pending_bar = True
            continue
        if tok != '_' and after_fermata:
            phrase_start_steps.append(len(step_tokens))
            after_fermata = False
        step_tokens.append(tok)
        group_starts.append(pos)
        bar_before.append(pending_bar)
        measure_pos.append(idx_in_measure)
        pending_bar = False
        idx_in_measure += 1
        if tok.endswith('^'):
            fermata_steps.add(len(step_tokens) - 1)
            after_fermata = True
        pos += GROUP_TOKENS
    return {
        'step_tokens': step_tokens,
        'group_starts': group_starts,
        'bar_positions': bar_positions,
        'bar_before': bar_before,
        'measure_pos': measure_pos,
        'fermata_steps': fermata_steps,
        'phrase_start_steps': phrase_start_steps,
        'total_len': pos,
    }


def beat_steps(layout):
    """Die Rasterstellen, an denen ein Schlag beginnt, dazu das Ende: Gezählt wird ab dem Taktstrich, ein Auftakt ab
    seinem Anfang. layout: aus analyze_source."""
    return {step for step, position in enumerate(layout['measure_pos']) if position % 4 == 0} | {len(layout['measure_pos'])}


# ====== METRUM ======

def meter_of(source):
    """(Zähler, Nenner) der Taktart einer Quelle; (4, 4), wenn sie keine lesbare nennt."""
    for token in source.split():
        if '/' in token:
            try:
                count, unit = (int(part) for part in token.split('/'))
            except ValueError:
                break
            if count > 0 and unit > 0:
                return count, unit
            break
    return 4, 4


def metric_positions(source):
    """Wo im vollen Takt jedes Sechzehntel einer Quelle steht.

    Returns (Stellen, Sechzehntel je Takt, Auftakt): Stellen ist je Schritt
    das Sechzehntel im Takt ab dem Taktanfang. Anders als measure_pos aus
    analyze_source zählt ein Auftakt (ein erster Takt, der kürzer ist als die
    Taktart) vom Taktende her: Ein Viertel Auftakt in 4/4 steht auf 12, der
    vierten Zählzeit, und nicht auf 0. Auftakt ist seine Länge in
    Sechzehnteln (0: der Choral beginnt volltaktig)."""
    count, unit = meter_of(source)
    per_bar = max(1, round(16 * count / unit))
    positions, first_bar, index = [], None, 0
    for token in source.split():
        if '/' in token or ':' in token:
            continue
        if token == '|':
            if first_bar is None:
                first_bar = len(positions)
            index = 0
            continue
        positions.append(index)
        index += 1
    upbeat = first_bar if first_bar is not None and 0 < first_bar < per_bar else 0
    if upbeat:
        positions[:upbeat] = range(per_bar - upbeat, per_bar)
    return positions, per_bar, upbeat


def beat_weight(position, meter):
    """Das Gewicht eines Schlags nach seiner Stelle im Takt (Sechzehntel ab
    dem Taktanfang) und der Taktart (Zähler, Nenner): 'schwer', 'leicht' oder
    None abseits der Viertelschläge. Schwer sind die Eins und, wo der Takt
    sich in zwei gleiche Hälften teilt (4/4, 6/4), seine Mitte; in Takten mit
    Halben als Zählzeit (3/2) jede Halbe."""
    if position % 4:
        return None
    count, unit = meter
    if unit == 2:
        strong = position % 8 == 0
    elif unit == 4 and count in (4, 6):
        strong = position % (2 * count) == 0
    else:
        strong = position == 0
    return 'schwer' if strong else 'leicht'


# ====== SATZ ======

def parse_grid(tokens):
    """Satz als Token-Liste -> je Sechzehntel (Tokens der vier Stimmen, Sechzehntel im Takt,
    Fermate?). Gruppen ohne genau vier Stimmen werden übergangen."""
    steps, group, index = [], [], 0
    for tok in tokens:
        if tok == '|':
            index = 0
        elif tok == ';':
            if len(group) == 4:
                steps.append((group, index, '^' in group[0]))
                index += 1
            group = []
        else:
            group.append(tok)
    return steps


def target_groups(target):
    """Satz -> je Sechzehntel die Tokens der Stimmen (Sopran zuerst), ohne Taktstriche."""
    return [g.split() for g in target.replace('|', ' ').split(';') if g.strip()]


def joined_groups(source, groups):
    """Je Sechzehntel die Tokens der Stimmen -> der Satz, mit den Taktstrichen der Quelle: das Gegenstück zu
    target_groups."""
    bars = analyze_source(source)['bar_before']
    return ' '.join(f"{'| ' * bar}{' '.join(group)} ;" for bar, group in zip(bars, groups))


def sounding_tokens(target):
    """Satz -> je Sechzehntel, welcher Ton in jeder Stimme klingt, gleich ob gehalten oder neu angeschlagen."""
    rows, now = [], ()
    for group in target_groups(target):
        now = tuple(before if token == '_' else token for before, token in zip(now or group, group))
        rows.append(now)
    return rows


def lower_voices(target):
    """Satz -> die Unterstimmen als Token-Listen, eine je Stimme (für notation.read_chorale)."""
    groups = target_groups(target)
    count = max((len(g) for g in groups), default=0)
    return [[g[v] if v < len(g) else '_' for g in groups] for v in range(1, count)]
