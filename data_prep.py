"""Einlesen der Daten: Rohdatensatz laden, Splits bilden, tokenisieren.

Erwartet die von bach_chorales.py erzeugte Datendatei (Format v2.2):
  Quelle:  "4/4 G:major C5 _ _ _ | ..."    (Sopran mit Taktart-/Tonart-Token und Fermaten ^)
  Ziel:    "C5 A4 F4 F3 ; _ _ _ _ ; ..."   (pro 16tel "S A T B ;", Taktstriche |)

Der Datensatz enthält je Choral 12 Transpositionen als aufeinanderfolgende
Einträge (Index 6 jedes Blocks = Originaltonart). "Choral-Index" meint im
Folgenden die Nummer des Blocks (ab 0). Welcher Choral ein Block ist, steht im
Verzeichnis neben der Datendatei (load_chorale_index).
"""

import functools
import json
from pathlib import Path

import numpy as np

import config as C
from music_tokenizer import PREVIEW, MusicTokenizer
from token_format import (REPEAT_AHEAD, REPEAT_NONE, analyze_source, melody_of, model_source, source_steps,
                          token_to_midi)


def load_raw_dataset():
    if not Path(C.RAW_DATA_FILE).exists():
        raise FileNotFoundError(f"Daten nicht gefunden: {C.RAW_DATA_FILE} "
                                f"(erzeugen mit: python bach_chorales.py)")
    with open(C.RAW_DATA_FILE, 'r', encoding='utf-8') as f:
        return json.load(f)


def calculate_max_length(raw_dataset):
    max_length = 0
    for src, tgt in raw_dataset:
        src_len = len(src.split()) + 2  # + 2: BOS/SEP token
        tgt_len = len(tgt.split()) + 2
        max_length = max(max_length, src_len, tgt_len)
    print(f"Max length: {max_length}")
    return max_length


def split_into_phrases(src, tgt, min_steps=8, with_bounds=False):
    """Zerlegt ein (Quelle, Ziel)-Paar an den Fermaten in Phrasen.

    Globale Präfix-Token (Taktart '/', Tonart ':') werden jeder Phrase
    vorangestellt; Taktstriche werden dem vorangehenden Schritt zugeordnet,
    sodass Quelle und Ziel konsistent geschnitten sind. Phrasen kürzer als
    min_steps Sechzehntel entfallen; besteht das Stück nur aus einer Phrase,
    wird nichts zurückgegeben (wäre ein Duplikat). with_bounds: je Phrase
    zusätzlich (erster Schritt, Schritt hinter dem letzten) im ganzen Stück,
    für alles, was je Schritt der Melodie gezählt ist (repeat_marks)."""
    src_toks = src.split()
    prefix = []
    i = 0
    while i < len(src_toks) and ('/' in src_toks[i] or ':' in src_toks[i]):
        prefix.append(src_toks[i])
        i += 1

    # Quelle in 16tel-Schritte gliedern (Taktstriche an den vorigen Schritt)
    src_steps = []
    fermata = []
    for tok in src_toks[i:]:
        if tok == '|':
            if src_steps:
                src_steps[-1].append('|')
            continue
        src_steps.append([tok])
        fermata.append(tok.endswith('^'))

    # Ziel ebenso: eine Gruppe endet mit ';'
    tgt_steps = []
    cur = []
    for tok in tgt.split():
        if tok == '|':
            if tgt_steps:
                tgt_steps[-1].append('|')
            continue
        cur.append(tok)
        if tok == ';':
            tgt_steps.append(cur)
            cur = []

    if len(tgt_steps) != len(src_steps):
        return []  # inkonsistentes Paar — lieber keine Phrasen erzeugen

    # Phrasenanfänge: erster Onset nach einer Fermate
    starts = [0]
    after = False
    for s, toks in enumerate(src_steps):
        if toks[0] != '_' and after:
            starts.append(s)
            after = False
        if fermata[s]:
            after = True
    if len(starts) < 2:
        return []

    phrases = []
    bounds = starts + [len(src_steps)]
    for a, b in zip(bounds, bounds[1:]):
        if b - a < min_steps:
            continue
        src_p = ' '.join(prefix + [t for st in src_steps[a:b] for t in st])
        tgt_p = ' '.join(t for st in tgt_steps[a:b] for t in st)
        phrases.append((src_p, tgt_p, (a, b)) if with_bounds else (src_p, tgt_p))
    return phrases


# ====== VERZEICHNIS DER CHORÄLE ======

ORIGINAL_KEY = 6  # Index der Originaltonart innerhalb eines 12er-Blocks
EXTRA_INDEX = 1000  # Kennung eines Chorals außerhalb der Datendatei: 1000 + Riemenschneider-Nummer


def load_chorale_index(data_file=None):
    """Verzeichnis der Choräle zu einer Datendatei (Standard: C.RAW_DATA_FILE),
    wie bach_chorales.py es schreibt:
        {'chorales': [je Block der Datei 'riemenschneider', 'bwv', 'title', ...],
         'excluded': [Choräle des Korpus, die nicht in der Datei stehen]}
    None, wenn die Datei kein Verzeichnis hat."""
    path = Path(C.chorale_index_file(data_file))
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else None


def chorale_infos(indices):
    """Verzeichniseinträge der Choräle mit diesen Choral-Indizes (None je
    Choral, wenn die Datendatei kein Verzeichnis hat)."""
    index = load_chorale_index()
    entries = index['chorales'] if index else []
    return [entries[i] if i < len(entries) else None for i in indices]


def chorale_label(info):
    """'Titel (BWV 394)' zu einem Verzeichniseintrag; '' ohne Eintrag. Eine
    eigene Melodie (melody_input.py) hat keine BWV-Nummer: nur ihr Titel."""
    if not info:
        return ''
    return f"{info['title']} (BWV {info['bwv']})" if 'bwv' in info else info['title']


@functools.lru_cache(maxsize=4)
def _originals(data_file):
    """[(Quelle, Satz, Verzeichniseintrag)] der Choräle einer Datendatei in der
    Originaltonart; leer, wenn die Datei oder ihr Verzeichnis fehlt."""
    index = load_chorale_index(data_file)
    if index is None or not Path(data_file).exists():
        return []
    with open(data_file, encoding='utf-8') as f:
        raw = json.load(f)
    return [(*raw[12 * i + ORIGINAL_KEY], entry) for i, entry in enumerate(index['chorales'])]


def find_chorale(source, bach=None):
    """Verzeichniseintrag des Chorals mit dieser Melodie (und, wenn angegeben,
    diesem Satz) in der Originaltonart; None, wenn er nicht in der Datendatei
    steht oder sie kein Verzeichnis hat. Für gespeicherte Sätze, die ihren
    Choral nicht nennen."""
    for src, tgt, entry in _originals(C.RAW_DATA_FILE):
        if src == source and bach in (None, tgt):
            return entry
    return None


@functools.lru_cache(maxsize=4)
def _repeats_by_melody(data_file):
    return {melody_of(source): entry.get('repeats') or [] for source, _, entry in _originals(data_file)}


def melody_repeats(source):
    """Wiederholungen der Melodie dieser Quelle, wie das Verzeichnis der
    Choräle sie nennt: Paare (erster Ton, letzter Ton), gezählt über die
    Einsätze des Soprans ab 0. Gesucht wird nach der Melodie ohne ihr
    Tonart-Token; [] für eine Melodie ohne Wiederholung oder eine, die nicht
    in der Datendatei steht. Das Wiederholungszeichen gehört zur Melodie und
    nicht zu Bachs Satz."""
    return _repeats_by_melody(C.RAW_DATA_FILE).get(melody_of(source), [])


def repeat_marks(source, repeats=None):
    """Was das Modell mit config.ALIGN_REPEAT über die Wiederholungen einer
    Melodie erfährt: je Sechzehntel-Schritt, ob die Zeile, in der er liegt,
    vor einem Wiederholungszeichen endet (token_format.REPEAT_AHEAD) oder
    nicht (REPEAT_NONE). Eine Zeile reicht bis zum Ende ihres Fermatentons;
    vor dem Zeichen endet sie, wenn dieser Ton der letzte eines wiederholten
    Teils ist (dieselbe Stelle, die die Suche 'vor Wiederholung' nennt,
    phrase_endings.ending_steps).

    repeats: Paare (erster Ton, letzter Ton), gezählt über die Töne des
    Soprans ab 0; None: wie das Verzeichnis der Choräle sie nennt."""
    if repeats is None:
        repeats = melody_repeats(source)
    steps = source_steps(source)
    notes = [step for step, token in enumerate(steps) if isinstance(token_to_midi(token), int)]
    before_repeat = {notes[last] for _, last in repeats if 0 <= last < len(notes)}
    marks = [REPEAT_NONE] * len(steps)
    lines = analyze_source(source)['phrase_start_steps'] + [len(steps)]
    for begin, end in zip(lines, lines[1:]):
        if any(steps[step].endswith('^') and step in before_repeat for step in range(begin, end)):
            marks[begin:end] = [REPEAT_AHEAD] * (end - begin)
    return marks


def extra_chorales(music_tokenizer=None):
    """Choräle des Korpus, die nicht in der Datendatei stehen, von denen aber
    die Melodie brauchbar ist: Verzeichniseinträge mit 'source' und, wo es
    einen vierstimmigen Satz gibt, 'bach'. Ein Satz, der schon in der Datei
    steht ('same_as'), zählt nicht. Mit music_tokenizer nur die Melodien, die
    das Modell lesen kann (alle Tokens im Vokabular)."""
    index = load_chorale_index()
    entries = [e for e in (index['excluded'] if index else []) if 'source' in e and 'same_as' not in e]
    if music_tokenizer is not None:
        entries = [e for e in entries
                   if all(token in music_tokenizer.dict for token in model_source(e['source']).split())]
    return entries


def held_out_blocks(num_chorales):
    """Choral-Indizes der festgelegten Validierungs- und Testchoräle
    (config.VAL_RIEMENSCHNEIDER, config.TEST_RIEMENSCHNEIDER) in der aktuellen
    Datendatei: (val, test).

    None, wenn das Verzeichnis fehlt, nicht zu num_chorales Chorälen passt
    oder keinen der Choräle enthält (eine Probedatei mit wenigen Chorälen):
    Dann gelten die letzten Choräle der Datei als zurückgehalten. ValueError,
    wenn nur ein Teil von ihnen in der Datei steht."""
    index = load_chorale_index()
    if index is None or len(index['chorales']) != num_chorales:
        return None
    block = {entry['riemenschneider']: i for i, entry in enumerate(index['chorales'])}
    wanted = tuple(C.VAL_RIEMENSCHNEIDER) + tuple(C.TEST_RIEMENSCHNEIDER)
    missing = [number for number in wanted if number not in block]
    if len(missing) == len(wanted):
        return None
    if missing:
        raise ValueError(f"{C.RAW_DATA_FILE} enthält die zurückgehaltenen Choräle nur zum Teil; es fehlen die "
                         f"Riemenschneider-Nummern {missing} (config.VAL_RIEMENSCHNEIDER, TEST_RIEMENSCHNEIDER).")
    return [block[r] for r in C.VAL_RIEMENSCHNEIDER], [block[r] for r in C.TEST_RIEMENSCHNEIDER]


# ====== SPLIT (in ganzen Chorälen) ======

def soprano_intervals(src):
    """Melodie als Folge der Halbtonschritte zwischen den Sopran-Einsätzen —
    unabhängig von Transposition, Rhythmus, Pausen und Fermaten."""
    pitches = [token_to_midi(t) for t in source_steps(src)]
    pitches = [p for p in pitches if isinstance(p, int)]
    return tuple(b - a for a, b in zip(pitches, pitches[1:]))


def _interval_grams(intervals, ngram):
    return {intervals[k:k + ngram] for k in range(len(intervals) - ngram + 1)}


def _same_melody(intervals_a, grams_a, intervals_b, grams_b, threshold, prefix):
    """Gleicher Anfang (prefix Intervalle) oder genug gemeinsame n-Gramme?"""
    if not grams_a or not grams_b:
        return False
    shared = len(grams_a & grams_b) / min(len(grams_a), len(grams_b))
    same_start = len(intervals_a) >= prefix and intervals_a[:prefix] == intervals_b[:prefix]
    return shared >= threshold or same_start


def sung_melody(source, repeats=None):
    """Die Melodie, wie sie gesungen wird: Tonklassen der Sopran-Einsätze, jeder
    Abschnitt vor einem Wiederholungszeichen zweimal. `repeats` sind Paare
    (erster Ton, letzter Ton) über die Einsätze (Standard: melody_repeats).
    Zwei Sätze derselben Melodie unterscheiden sich oft nur darin, ob der
    Stollen ausgeschrieben ist oder ein Wiederholungszeichen trägt."""
    pitches = [p % 12 for p in map(token_to_midi, source_steps(source)) if isinstance(p, int)]
    sung, done = [], 0
    for first, last in sorted(melody_repeats(source) if repeats is None else repeats):
        sung += pitches[done:last + 1] + pitches[first:last + 1]
        done = last + 1
    return sung + pitches[done:]


def _note_positions(melody):
    """Je Tonklasse eine Bitmaske: an welchen Stellen der Melodie sie steht."""
    masks = [0] * 12
    for position, pitch in enumerate(melody):
        masks[pitch] |= 1 << position
    return masks


def _common_notes(melody, masks, length):
    """Länge der längsten gemeinsamen Tonfolge von `melody` mit der Melodie
    der Länge `length`, deren Bitmasken `masks` sind. Die Töne müssen in
    beiden Melodien in derselben Reihenfolge stehen, aber nicht unmittelbar
    aufeinander folgen (bitparallel nach Allison und Dix: je Ton von `melody`
    eine Addition über alle Stellen der anderen Melodie)."""
    full = (1 << length) - 1
    row = full
    for pitch in melody:
        hit = row & masks[pitch]
        row = ((row + hit) | (row - hit)) & full
    return length - row.bit_count()


def melody_alignment(melody_a, melody_b):
    """Wie viel zwei gesungene Melodien (sung_melody) gemeinsam haben: zweimal
    die längste gemeinsame Tonfolge, geteilt durch die Summe der Längen, in der
    günstigsten der zwölf Transpositionen (0 bis 1; 1 = Ton für Ton gleich).

    Anders als die Intervall-n-Gramme übersteht das Maß Durchgangsnoten und
    kleine Varianten: Eine eingefügte Note kostet einen Ton und nicht alle
    n-Gramme, in denen sie steht."""
    if not melody_a or not melody_b:
        return 0.0
    masks = _note_positions(melody_b)
    common = max(_common_notes([(pitch + shift) % 12 for pitch in melody_a], masks, len(melody_b))
                 for shift in range(12))
    return 2 * common / (len(melody_a) + len(melody_b))


def _aligned_pairs(melodies, threshold):
    """Alle Paare (a, b) mit a < b, deren melody_alignment mindestens
    `threshold` beträgt. Vor der Rechnung steht eine Schranke: Zwei Melodien
    haben höchstens so viele Töne gemeinsam, wie ihre Tonvorräte hergeben (je
    Tonklasse die kleinere Anzahl). Sie erspart die meisten Vergleiche."""
    lengths = np.array([len(melody) for melody in melodies])
    counts = np.array([[melody.count(pitch) for pitch in range(12)] for melody in melodies]).reshape(-1, 12)
    masks = [_note_positions(melody) for melody in melodies]
    # so viele gemeinsame Töne braucht ein Paar (mindestens einen: zwei leere Melodien sind nicht verwandt)
    needed = np.maximum(threshold * (lengths[:, None] + lengths[None, :]) / 2 - 1e-9, 1)
    pairs = set()
    for shift in range(12):
        possible = np.minimum(np.roll(counts, shift, axis=1)[:, None, :], counts[None, :, :]).sum(axis=2)
        for a, b in zip(*np.nonzero(np.triu(possible >= needed, k=1))):
            if (a, b) in pairs:
                continue
            transposed = [(pitch + shift) % 12 for pitch in melodies[a]]
            if _common_notes(transposed, masks[b], len(melodies[b])) >= needed[a, b]:
                pairs.add((int(a), int(b)))
    return pairs


def related_chorales(source, raw_dataset, threshold=None, ngram=8, prefix=15, repeats=None):
    """Choral-Indizes der Choräle des Datensatzes, deren Melodie mit der
    Melodie `source` verwandt ist (dieselben beiden Maße wie melody_families).
    `repeats` nennt die Wiederholungszeichen einer Melodie, die nicht in der
    Datendatei steht."""
    if threshold is None:
        threshold = C.MELODY_SIMILARITY
    sources = [raw_dataset[12 * i + ORIGINAL_KEY][0] for i in range(len(raw_dataset) // 12)]
    intervals = soprano_intervals(source)
    grams = _interval_grams(intervals, ngram)
    related = set()
    for i, other_source in enumerate(sources):
        other = soprano_intervals(other_source)
        if _same_melody(intervals, grams, other, _interval_grams(other, ngram), threshold, prefix):
            related.add(i)
    if C.MELODY_ALIGNMENT is not None:
        melodies = [sung_melody(source, repeats)] + [sung_melody(other_source) for other_source in sources]
        related |= {b - 1 for a, b in _aligned_pairs(melodies, C.MELODY_ALIGNMENT) if a == 0}
    return sorted(related)


def melody_families(raw_dataset, threshold=None, ngram=8, prefix=15):
    """Gruppiert die Choräle nach Melodie (Bach hat viele Kirchenlieder
    mehrfach gesetzt). Zwei Choräle gehören zusammen, wenn eines von zwei
    Maßen sie verwandt nennt; Familien sind die Zusammenhangskomponenten
    dieser Beziehung.

    1. Die Melodien beginnen gleich (prefix Intervalle = 16 Töne), oder
       mindestens `threshold` (config.MELODY_SIMILARITY) der Intervall-n-Gramme
       der kürzeren Melodie kommen in der anderen vor.
    2. Die Melodien, wie sie gesungen werden, haben mindestens den Anteil
       config.MELODY_ALIGNMENT ihrer Töne in gleicher Reihenfolge gemeinsam
       (melody_alignment). Das findet verzierte Fassungen, an denen das erste
       Maß scheitert; None schaltet es ab (so ist das Modell der Voreinstellung geteilt).

    Returns: Liste von Familien (sortierte Listen von Choral-Indizes)."""
    if threshold is None:
        threshold = C.MELODY_SIMILARITY
    n = len(raw_dataset) // 12
    sources = [raw_dataset[12 * i + ORIGINAL_KEY][0] for i in range(n)]
    intervals = [soprano_intervals(source) for source in sources]
    grams = [_interval_grams(iv, ngram) for iv in intervals]

    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    by_gram = {}
    for i, gs in enumerate(grams):
        for g in gs:
            by_gram.setdefault(g, []).append(i)
    candidates = {(a, b) for members in by_gram.values()
                  for k, a in enumerate(members) for b in members[k + 1:]}
    for a, b in candidates:
        if _same_melody(intervals[a], grams[a], intervals[b], grams[b], threshold, prefix):
            parent[find(a)] = find(b)
    if C.MELODY_ALIGNMENT is not None:
        for a, b in _aligned_pairs([sung_melody(source) for source in sources], C.MELODY_ALIGNMENT):
            parent[find(a)] = find(b)

    families = {}
    for i in range(n):
        families.setdefault(find(i), []).append(i)
    return sorted(families.values())


def split_leaks(raw_dataset, split):
    """Trainingschoräle, deren Melodie mit einem zurückgehaltenen Choral
    verwandt ist: [(Trainingschoral, [verwandte zurückgehaltene Choräle])],
    nach den Familien der aktuellen Einstellung (melody_families). Leer bei
    einer Teilung, die mit derselben Einstellung gebildet ist; ein Modell, das
    mit einem engeren Maß geteilt wurde, zeigt hier, welche Melodien es aus dem
    Training kennt."""
    held = set(split['val']) | set(split['test'])
    train = set(split['train'])
    leaks = []
    for family in melody_families(raw_dataset):
        relatives = sorted(held & set(family))
        if relatives:
            leaks += [(i, relatives) for i in family if i in train]
    return sorted(leaks)


def split_chorales(raw_dataset, split=None):
    """Choral-Indizes je Teilmenge: {'train': [...], 'val': [...], 'test': [...]}.

    Zurückgehalten sind immer dieselben 15 Choräle, festgelegt über ihre
    Riemenschneider-Nummern (held_out_blocks): 10 für die Validierung, 5 für
    den Test (die Beispiele 1-5). In config.LEGACY_DATA_FILE sind es die
    letzten 15; hat eine Datei kein Verzeichnis, gelten ihre letzten Choräle.

    'tail':   alle übrigen Choräle sind Training.
    'melody': zusätzlich wandern alle Trainingschoräle in die Validierung,
              deren Melodie mit einem zurückgehaltenen Choral verwandt ist —
              das Training sieht keine Melodie der zurückgehaltenen Menge
              mehr."""
    split = split or C.SPLIT
    n = len(raw_dataset) // 12
    pinned = held_out_blocks(n)
    if pinned is not None:
        val, test = pinned
    else:
        test = list(range(n - C.TEST_CHORALES, n))
        val = list(range(n - C.TEST_CHORALES - C.VAL_CHORALES, n - C.TEST_CHORALES))
    held = set(val) | set(test)
    train = [i for i in range(n) if i not in held]
    if split == 'tail':
        pass
    elif split == 'melody':
        related = set()
        for family in melody_families(raw_dataset):
            if held & set(family):
                related |= set(family) - held
        val = val + sorted(related)
        train = [i for i in train if i not in related]
    else:
        raise ValueError(f"Unbekannter SPLIT '{split}' (erlaubt: 'tail', 'melody')")
    return {'train': train, 'val': val, 'test': test}


def chorale_pairs(raw_dataset, indices, transposition=ORIGINAL_KEY):
    """(Quelle, Bach-Satz) der Choräle in einer Transposition (Standard: Original)."""
    return [raw_dataset[12 * i + transposition] for i in indices]


# Ein Harmonie-Format ist gemessen und nicht enthalten: Auf jedem Schlag nannte
# das Modell den Akkord, bevor es die Stimmen schrieb. Auf dem besten Format
# stimmten die Sätze damit nicht öfter mit Bachs Satz überein, beim Bass seltener.


# Die zurückgehaltenen Choräle, wie config.py sie festlegt (beim Laden dieses Moduls): Sie
# gelten für jedes Modell, das keine eigenen nennt.
PINNED_CHORALES = {key: tuple(getattr(C, key)) for key in ('VAL_RIEMENSCHNEIDER', 'TEST_RIEMENSCHNEIDER')}


def has_final_model(path):
    """Fertig trainiertes Modell (nicht nur Checkpoints) vorhanden?"""
    return any((Path(path) / name).exists() for name in ('model.safetensors', 'pytorch_model.bin'))


def load_model_format(model_dir):
    """Liest aus <model_dir>/run_info.json, mit welchem Split, welcher
    Stimmreihenfolge und welcher Vorschau ein Modell trainiert wurde, und
    setzt config entsprechend (Modelle ohne run_info.json: 'tail', 'SATB',
    keine Vorschau, config.LEGACY_DATA_FILE). So harmonisieren und
    messen alle Werkzeuge mit den Einstellungen, die zum Modell passen. Auch
    die Datendatei gehört dazu: Aus ihr entstehen das Vokabular, die Register
    der Stimmen und der Split. Vor dem Laden der Daten aufrufen.

    Zum Split gehören die festgelegten Choräle (VAL_RIEMENSCHNEIDER,
    TEST_RIEMENSCHNEIDER): Ein Modell, das andere Melodien zurückhält als
    config.py vorgibt, wird sonst auf seinen eigenen Trainingschorälen
    gemessen. Nennt ein Modell keine, gelten die von config.py
    (PINNED_CHORALES), auch wenn vorher ein anderes Modell geladen war.
    Ebenso das zweite Maß der Melodiefamilien: Ein Modell, das
    MELODY_ALIGNMENT nicht nennt, ist ohne es geteilt (None)."""
    info_file = Path(model_dir) / 'run_info.json'
    fmt = {'SPLIT': 'tail', 'VOICE_ORDER': 'SATB', 'LOOKAHEAD_STEPS': 0, 'RAW_DATA_FILE': C.LEGACY_DATA_FILE,
           'MELODY_ALIGNMENT': None, **PINNED_CHORALES}
    if info_file.exists():
        saved = json.loads(info_file.read_text(encoding='utf-8')).get('config', {})
        if saved.get('HARMONY_TOKENS'):
            raise ValueError(f"{model_dir} ist im Harmonie-Format trainiert (HARMONY_TOKENS), das dieser Code "
                             f"nicht kennt.")
        fmt.update({k: saved[k] for k in fmt if k in saved and k not in PINNED_CHORALES})
        fmt.update({k: tuple(saved[k]) for k in PINNED_CHORALES if saved.get(k)})
        if 'MELODY_SIMILARITY' in saved:
            fmt['MELODY_SIMILARITY'] = saved['MELODY_SIMILARITY']
    for key, value in fmt.items():
        setattr(C, key, value)
    return fmt


# ====== VORSCHAU ======

def lookahead_horizons(steps=None):
    """LOOKAHEAD_STEPS als Tupel der Vorschau-Weiten: 0 -> (), 4 -> (4,),
    (4, 8) bzw. [4, 8] (so steht es in run_info.json) -> (4, 8)."""
    steps = C.LOOKAHEAD_STEPS if steps is None else steps
    if not steps:
        return ()
    return tuple(steps) if isinstance(steps, (list, tuple)) else (steps,)


def soprano_preview(src, steps=None):
    """Vorschau-Tokens einer Melodie. Eintrag u nennt je Vorschau-Weite den
    Sopranton, der so viele Sechzehntel nach Schritt u klingt: '>D5', mit
    Fermate '>D5^', Pause '>R', hinter dem Schluss '>E'. Eintrag u steht im
    Ziel VOR Schritt u, also als Trennzeichen hinter Gruppe u-1; die Liste
    hat deshalb einen Eintrag mehr, als die Melodie Schritte hat (Eintrag 0
    bleibt ungenutzt, weil vor dem ersten Schritt kein Trennzeichen steht).
    Returns: Liste von Tupeln (ein Token je Vorschau-Weite)."""
    horizons = lookahead_horizons(steps)
    sounding, current = [], 'R'
    for tok in src.split():
        if tok == '|' or '/' in tok or ':' in tok:
            continue
        if tok != '_':
            current = tok
        sounding.append(current)
    n = len(sounding)
    return [tuple(PREVIEW + (sounding[u + h] if u + h < n else 'E') for h in horizons)
            for u in range(n + 1)]


def add_lookahead(src, target, steps=None):
    """Vorschau-Format: ersetzt im Ziel jedes ';' durch die Vorschau auf
    den Sopran (siehe soprano_preview). Ohne Vorschau (LOOKAHEAD_STEPS = 0)
    bleibt das Ziel unverändert."""
    if not lookahead_horizons(steps):
        return target
    preview = soprano_preview(src, steps)
    out, group = [], 0
    for tok in target.split():
        if tok == ';':
            group += 1
            out.extend(preview[min(group, len(preview) - 1)])
        else:
            out.append(tok)
    return ' '.join(out)


def to_model_view(src, target):
    """Satz im gespeicherten Format ('S A T B ;') -> Zielsequenz, wie das
    Modell sie sieht: Stimmreihenfolge (VOICE_ORDER), Vorschau statt ';'
    (LOOKAHEAD_STEPS)."""
    return add_lookahead(src, reorder_voices(target))


# ====== STIMMREIHENFOLGE ======

def reorder_voices(target, order=None, inverse=False):
    """Sortiert die vier Stimmen jeder Gruppe von 'S A T B' in die
    Reihenfolge des Modells um (inverse=True: zurück nach 'S A T B').
    Gruppen mit anderer Länge (unvollständig) bleiben unverändert."""
    order = order or C.VOICE_ORDER
    if order == 'SATB':
        return target
    perm = ['SATB'.index(v) for v in order]
    if inverse:
        perm = [perm.index(k) for k in range(4)]
    out, group = [], []
    for tok in target.split():
        if tok in (';', '|'):
            if group:
                out.extend([group[k] for k in perm] if len(group) == 4 else group)
                group = []
            out.append(tok)
        else:
            group.append(tok)
    out.extend([group[k] for k in perm] if len(group) == 4 else group)
    return ' '.join(out)


def load_or_compute_dataset():
    """Lädt Rohdaten, baut Tokenizer-Vokabular, splittet und tokenisiert.

    Returns: (tokenized_train, tokenized_val, raw_dataset, test_data, music_tokenizer)
    """
    from datasets import Dataset  # erst hier: der Import ist schwer, und die Werkzeuge ohne Training brauchen ihn nicht

    raw_dataset = load_raw_dataset()
    calculate_max_length(raw_dataset)

    # ===== MUSIC TOKENIZER ERSTELLEN =====
    music_tokenizer = MusicTokenizer()
    music_tokenizer.build_vocab(raw_dataset)

    print(f"Tokens ({len(music_tokenizer)}): "
          f"{sorted([t for t in music_tokenizer.inverse_dict.values() if t not in music_tokenizer.special_tokens])[:20]}...")

    # ====== SPLITS ERSTELLEN ======
    # Val/Test werden in ganzen Chorälen abgetrennt (alle Transpositionen
    # eines zurückgehaltenen Chorals bleiben dem Training fern).
    assert len(raw_dataset) % 12 == 0
    split = split_chorales(raw_dataset)

    def block(i):
        return raw_dataset[12 * i:12 * i + 12]

    train_data = [pair for i in split['train'] for pair in block(i)]
    if C.SPLIT == 'tail':
        val_data = [pair for i in split['val'] for pair in block(i)]
    else:
        val_data = [raw_dataset[12 * i + t] for i in split['val'] for t in C.VAL_TRANSPOSITIONS]
    test_data = [pair for i in split['test'] for pair in block(i)]

    # Wissen über die Melodie je Sechzehntel (ALIGN_REPEAT): über die Töne des Soprans gezählt und
    # deshalb für alle zwölf Transpositionen eines Chorals dasselbe
    with_info = bool(C.ALIGN_METRIC and C.ALIGN_REPEAT)
    train_info = val_info = None
    if with_info:
        infos = chorale_infos(range(len(raw_dataset) // 12))

        def marks(i):
            return repeat_marks(raw_dataset[12 * i][0], (infos[i] or {}).get('repeats') or [])

        train_info = [marks(i) for i in split['train'] for _ in range(12)]
        val_info = [marks(i) for i in split['val']
                    for _ in (range(12) if C.SPLIT == 'tail' else C.VAL_TRANSPOSITIONS)]

    print(f"Split '{C.SPLIT}': {len(split['train'])} Train-, {len(split['val'])} Val-, "
          f"{len(split['test'])} Test-Choräle")
    print(f"Train: {len(train_data)}, Val: {len(val_data)}, Test: {len(test_data)}")

    # Phrasen-Augmentierung: Kadenzen konzentriert lernen. Nur aus den
    # Originaltonarten des Trainingssplits (jeder 12. Eintrag, Intervall 0),
    # damit die Epochenzeit nicht explodiert. Val/Test bleiben unberührt.
    if C.AUGMENT_PHRASES:
        extra = []
        for k in range(ORIGINAL_KEY, len(train_data), 12):
            for src, tgt, (a, b) in split_into_phrases(*train_data[k], with_bounds=True):
                extra.append((src, tgt))
                if with_info:
                    train_info.append(train_info[k][a:b])     # die Zeile bringt ihren Ausschnitt der Angaben mit
        print(f"Phrasen-Augmentierung: +{len(extra)} Beispiele")
        train_data = train_data + extra

    # Fester Seed: bei Resume eines abgebrochenen Trainings spult der Trainer
    # die Dataloader-Reihenfolge vor, um bereits gesehene Batches zu
    # überspringen — das ist nur mit reproduzierbarem Shuffle korrekt.
    def columns(data, info):
        table = {"source": [src for src, tgt in data], "target": [tgt for src, tgt in data]}
        if with_info:
            table["melody_info"] = info
        return table

    train_dataset = Dataset.from_dict(columns(train_data, train_info)).shuffle(seed=C.SEED)
    val_dataset = Dataset.from_dict(columns(val_data, val_info)).shuffle(seed=C.SEED)

    # ====== TOKENISIERUNG ======
    def tokenize_function(examples):
        """Tokenisiert mit MusicTokenizer; Padding macht später der DataCollator."""
        source_tokens = [music_tokenizer.encode_source(src) for src in examples["source"]]
        target_tokens = [music_tokenizer.encode(to_model_view(src, tgt))
                         for src, tgt in zip(examples["source"], examples["target"])]
        # Entferne erstes CLS aus Target (Decoder-Start setzt der Collator)
        target_tokens = [t[1:] for t in target_tokens]
        return {"input_ids": source_tokens, "labels": target_tokens}

    print("Tokenisiere Trainingsdaten...")
    tokenized_train = train_dataset.map(
        tokenize_function, batched=True,
        remove_columns=["source", "target"], desc="Tokenizing train",
    )

    print("Tokenisiere Validierungsdaten...")
    tokenized_val = val_dataset.map(
        tokenize_function, batched=True,
        remove_columns=["source", "target"], desc="Tokenizing val",
    )

    return tokenized_train, tokenized_val, raw_dataset, test_data, music_tokenizer


def build_voice_token_sets(raw_dataset, music_tokenizer):
    """Erlaubte Tokens pro Unterstimme, aus den Daten gelernt.

    Register-Constraints wie in DeepBach (eigenes Vokabular pro Stimme):
    Alt/Tenor/Bass dürfen bei der Generierung nur Tokens erzeugen, die im
    Datensatz in genau dieser Stimme vorkommen (inkl. '_' und 'R').
    Verhindert Stimmkreuzungen und Registerfehler.
    """
    sets = [set(), set(), set()]
    for _, tgt in raw_dataset:
        slot = 0  # 0 = Sopran-Slot, 1..3 = Alt/Tenor/Bass
        for tok in tgt.split():
            if tok == '|':
                continue
            if tok == ';':
                slot = 0
                continue
            if 1 <= slot <= 3:
                sets[slot - 1].add(tok)
            slot += 1
    return [music_tokenizer.convert_tokens_to_ids(sorted(s)) for s in sets]
