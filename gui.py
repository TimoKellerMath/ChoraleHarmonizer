"""Grafische Oberfläche: Melodien eingeben, setzen lassen, Sätze ansehen und anhören.

Das Programm startet einen kleinen Webserver auf diesem Rechner und öffnet die
Oberfläche im Browser. Es braucht keine Pakete über die des Projekts hinaus.

    python gui.py [--port 8765] [--no-browser]

Liegt das Modell auf einem anderen Rechner, läuft das Programm dort, und ein
Tunnel holt die Oberfläche her:

    ssh -L 8765:localhost:8765 RECHNER     # dort: python gui.py --no-browser
                                           # hier: http://localhost:8765/

Zwei Ansichten (gui_web/):

  Melodie   Noten eingeben, eine Datei öffnen (MusicXML, Token-Text), einen
            Choral der Datendatei laden oder zu Tonart, Strophenmaß und Text
            eine Melodie erfinden lassen (compose.py): ganz, aus einem von
            mehreren vorgeschlagenen Anfängen oder hinter den Zeilen, die im
            Editor stehen, auf Wunsch mit bestimmten Tönen in einzelnen Zeilen
            (line_wishes.py). «Zeile neu erfinden» ersetzt nur die mit dem
            gewählten Ton (new_line.py). Der Text ist ein eigener oder einer
            aus dem Projekt (text_library.py); seine Betonungen lassen sich
            anklicken. «Liedblatt» setzt die Melodie mit allen Strophen, die
            auf sie passen (song_sheet.py). Jede Änderung wird geprüft wie von
            melody_input.py, und eine harmonische Analyse (implied_harmony.py)
            schreibt an die Noten, welche Klänge die Melodie nahelegt.
            «Setzen» gibt sie chorale_harmonizer.py, in einem eigenen Prozess,
            der das Modell für den nächsten Lauf geladen hält
            (model_service.py); jeder Lauf bekommt sein eigenes Verzeichnis
            unter output/gui/, zusammen mit der Melodie, aus der er entstand.
            Wie lange er dauert, schätzt die Seite aus den letzten Läufen mit
            demselben Modell (Pace).
  Sätze     alles unter output/, wozu es eine saetze.json gibt: Notenbild mit
            Stufen, Schlussformeln und Regelereignissen, Wiedergabe mit
            einzeln abschaltbaren Stimmen, auf Wunsch auch der Wiederholungen,
            Wechsel zwischen den Fassungen an derselben Stelle. Steht die
            Melodie genauso in der Datendatei, erscheint Bachs Satz daneben,
            auch wenn der Lauf ihn nicht kennt.
            «Vergleichen» nennt die Stellen, an denen zwei Fassungen
            auseinandergehen, und spielt eine davon abwechselnd (workbench.py).
            «Ändern» lässt markierte Takte neu schreiben (rewriting.py) und
            verschiebt einzelne Töne. Was dabei entsteht, liegt in der Seite,
            bis «Sichern» daraus einen neuen Lauf unter output/gui/ macht.

Erfinden, Prüfen, Ansehen, Anhören und Verschieben gehen ohne torch und ohne
Grafikkarte. Gesetzt und neu geschrieben wird nur mit einem fertig trainierten
Modell: chorale_harmonizer.py würde ein fehlendes sonst erst trainieren, und
das soll kein Knopfdruck auslösen.

Der Server ist nur von diesem Rechner aus erreichbar (127.0.0.1). Er liefert
aus output/ nur Noten-, Klang- und Textdateien aus und nimmt Anfragen nur von
seiner eigenen Seite an (same_site).
"""

import os

SHELL = dict(os.environ)        # damit startet model_service.py: Die Grenze hier gilt nur für die Oberfläche
if __name__ == '__main__':      # Zum Ziehen einer Melodie genügt ein Thread, siehe compose.py
    os.environ.update(dict.fromkeys(('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'), '1'))

import argparse
import base64
import binascii
import contextlib
import dataclasses
import datetime
import functools
import importlib.util
import itertools
import json
import mimetypes
import re
import statistics
import sys
import tempfile
import threading
import time
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import config as C
from analysis import (beats, cadence_rows, church_mode_note, comparison, degree_rows, ending_text, key_text, line_endings,
                      line_spans, line_texts, numeral_text)
from data_prep import (ORIGINAL_KEY, chorale_label, find_chorale, has_final_model, load_chorale_index,
                       load_model_format, load_raw_dataset, split_chorales)
from excerpts import cut
from harmony import MODES, THIRD_MODES, chord_text, key_name, key_token, note_name, parse_mode, spell_midi, triad_name
from key_suggestion import suggest_key
from melody_input import (MUSICXML_SUFFIXES, Melody, MelodyError, MelodyOptions, apply_options, bar_steps, chosen_text,
                          melody_source, melody_text, midi_to_token, model_knowledge, prepare_melodies, read_key,
                          read_musicxml, read_token_text)
from melody_types import TYPES
from model_service import Service
from notation import played_parts, read_chorale, voice_events
from run_files import FILE_KINDS, version_stem
from ties import bach_with_ties
from token_format import analyze_source, beat_steps, lower_voices, source_steps
from workbench import SettingError, checked, compared, moved, origin, place_name, rule_change, rule_events, save

PROJECT = Path(__file__).resolve().parent
WEB_DIR = PROJECT / 'gui_web'
RUN_DIR = 'gui'                          # Läufe der Oberfläche: output/gui/<Zeit>-<Name>/
SERVED = {'.' + kind for kind in FILE_KINDS} | {'.txt'}
MAX_STEPS = 16 * 400                     # Schutz vor Unsinn, nicht das Maß des Modells: Das prüft melody_input
MAX_BODY = 20 * 2 ** 20
REWRITTEN = 4                            # so viele Fassungen einer Stelle auf einmal
GRAVE = (*C.REVISION_RULES, 'parallelen')   # diese Regelereignisse einer Änderung fallen in der Seite sofort auf


# ====== CONFIG FÜR EINE ANFRAGE ======

_config_lock = threading.RLock()


@contextlib.contextmanager
def config_values(**values):
    """config.changed für eine Anfrage: Die übrigen warten so lange."""
    with _config_lock, C.changed(**values):
        yield


# ====== MODELLE ======

def model_dirs():
    """Fertige Modelle: das aus config.py zuerst, dann die übrigen unter models/."""
    root = Path('models')
    found = [path.as_posix() for path in sorted(root.iterdir()) if has_final_model(path)] if root.is_dir() else []
    default = os.path.normpath(C.MODEL_DIR)
    if has_final_model(default):
        found = [default] + [path for path in found if path != default]
    return found


def missing_packages():
    """Was dem Setzen an Paketen fehlt (gesucht, nicht geladen)."""
    return [name for name in ('torch', 'transformers', 'accelerate', 'datasets')
            if importlib.util.find_spec(name) is None]


def presets():
    """Die Stil-Presets aus style_config.json."""
    path = Path(C.STYLE_CONFIG_FILE)
    return list(json.loads(path.read_text(encoding='utf-8')).get('presets', {})) if path.exists() else []


_knowledge = {}


def knowledge(model_dir=None):
    """melody_input.model_knowledge für ein Modell. Ohne fertiges Modell gelten
    Datendatei und Split aus config.py. Was schon bekannt ist, wartet nicht auf
    andere Anfragen: Der Editor prüft auch, während eine Melodie entsteht."""
    model_dir = model_dir if model_dir and has_final_model(model_dir) else None
    if model_dir not in _knowledge:
        with config_values():
            if model_dir not in _knowledge:
                if model_dir:
                    load_model_format(model_dir)
                _knowledge[model_dir] = {**model_knowledge(), 'data_file': C.RAW_DATA_FILE}
    return _knowledge[model_dir]


# ====== CHORÄLE DER DATENDATEI ======

@functools.lru_cache(maxsize=4)
def chorale_book(data_file):
    """Die Choräle einer Datendatei in der Originaltonart, so wie sie durch den
    Editor gehen: ohne Pausen am Rand des Soprans (melody_input lässt sie weg;
    das trifft 11 der 366). Bachs Satz ist genauso geschnitten.
    Returns: [(Quelle, Satz, Eintrag im Verzeichnis)]; leer ohne Verzeichnis."""
    with config_values(RAW_DATA_FILE=data_file):
        index, raw = load_chorale_index(), load_raw_dataset()
    book = []
    for number, entry in enumerate(index['chorales'] if index else []):
        source, setting = raw[12 * number + ORIGINAL_KEY]
        steps = source_steps(source)
        sung = [step for step, token in enumerate(steps) if token not in ('_', 'R')]
        end = next((step for step in range(sung[-1] + 1, len(steps)) if steps[step] == 'R'), len(steps))
        if sung[0] > 0 or end < len(steps):
            source, setting, _ = cut(source, setting, sung[0], end)
        book.append((source, setting, entry))
    return book


@functools.lru_cache(maxsize=16)
def training_set(model_dir=None):
    """Die Nummern der Choräle (ab 0), mit denen ein Modell trainiert ist.

    Ohne Modell: was die Teilung aus config.py ins Training gibt oder die
    ohne das zweite Maß für verwandte Melodien (MELODY_ALIGNMENT). Nach ihr ist
    das Modell der Voreinstellung geteilt, das deshalb sechs Choräle mehr kennt.
    Wer hier fehlt, ist nach beiden Teilungen zurückgehalten."""
    with config_values():
        if model_dir:
            load_model_format(model_dir)
            return frozenset(split_chorales(load_raw_dataset())['train'])
        raw = load_raw_dataset()
        trained = set(split_chorales(raw)['train'])
        C.MELODY_ALIGNMENT = None
        return frozenset(trained | set(split_chorales(raw)['train']))


def list_chorales(model_dir=None):
    """Die Choräle zur Auswahl. 'training': Ist das Modell mit dem Choral
    trainiert (training_set)?"""
    trained = training_set(model_dir if model_dir in model_dirs() else None)
    return [{'number': number, 'title': entry['title'], 'bwv': entry['bwv'], 'riemenschneider': entry['riemenschneider'],
             'key': key_name(*parse_mode(source)), 'training': number in trained}
            for number, (source, _, entry) in enumerate(chorale_book(knowledge(model_dir)['data_file']))]


def seen_in_training(source, model_dir):
    """Ob das Modell eines Laufs mit einem Choral dieser Melodie trainiert ist:
    True, False oder None, wenn das Modell hier nicht vorliegt oder die Melodie
    nicht in seiner Datendatei steht."""
    model_dir = os.path.normpath(model_dir or '')
    if model_dir not in model_dirs():
        return None
    numbers = [number for number, (own, *_) in enumerate(chorale_book(knowledge(model_dir)['data_file']))
               if tune(own) == tune(source)]
    return any(number in training_set(model_dir) for number in numbers) if numbers else None


def load_chorale(number, model_dir=None):
    """Ein Choral der Datendatei -> {'state', 'notes'} wie import_melody."""
    chorales = list_chorales(model_dir)
    if not 0 <= number < len(chorales):
        raise KeyError(number)
    source, _, entry = chorale_book(knowledge(model_dir)['data_file'])[number]
    note = f"{chorale_label(entry)}, Riemenschneider {entry['riemenschneider']}. Nach dem Setzen steht Bachs Satz daneben."
    if chorales[number]['training']:
        note += (" Der Choral gehört samt Bachs Satz zum Training: Was das Modell hier setzt, sagt wenig darüber, wie "
                 "es fremde Melodien setzt.")
    else:
        note += " Der Choral ist nicht für das Training verwendet."
    return {'state': {**source_state(source, entry), 'author': f"aus BWV {entry['bwv']}"}, 'notes': [note]}


def tune(source):
    """Die Melodie einer Quelle ohne ihr Tonart-Token."""
    return [token for token in source.split() if ':' not in token]


def bach_settings(source, data_file):
    """Bachs Sätze zu genau dieser Melodie: gleiche Töne, Fermaten und
    Taktstriche in gleicher Lage. Die Tonart darf anders gelesen sein.
    Returns: [(Satz, Eintrag)], jeden Satz einmal."""
    wanted, found = tune(source), {}
    for own, setting, entry in chorale_book(data_file) if Path(data_file).exists() else []:
        if tune(own) == wanted:
            found.setdefault(bach_with_ties(setting) if C.TIES_LIKE_BWV else setting, entry)
    return list(found.items())


# ====== MELODIE: ZUSTAND DER OBERFLÄCHE <-> TOKEN-TEXT ======
#
# Der Zustand, wie ihn der Editor hält:
#   {'title', 'author', 'meter': '4/4', 'upbeat': Sechzehntel, 'key': 'G:major' oder '',
#    'notes': [{'midi': 67 oder None (Pause), 'len': Sechzehntel, 'fermata': bool}],
#    'repeats': [[erster, letzter Ton ab 0]], 'text': [Textzeilen], 'bars': None oder [Rasterstellen]}
# 'bars' steht nur da, wenn die Taktstriche einer Datei nicht aus Taktart und Auftakt folgen.

def regular_bars(meter, upbeat, steps):
    """Taktstriche nach Taktart und Auftakt, als Rasterstellen."""
    bar = bar_steps(meter)
    return {position for position in range(1, steps) if (position - upbeat) % bar == 0}


def one_line(value):
    return ' '.join(str(value or '').split())


def chosen_close(value):
    """Ein gewählter Schlussklang, wie ihn die Seite schickt: [Tonklasse des Grundtons, Terz]."""
    try:
        root, third = value
        if third in THIRD_MODES and 0 <= int(root) < 12:
            return [int(root), third]
    except (TypeError, ValueError):
        pass
    raise MelodyError(f"Die Melodie ist nicht lesbar: {value!r} ist kein Schlussklang.")


def melody_from_state(state):
    """Zustand der Oberfläche -> Melody; MelodyError, wenn er keine Melodie ist."""
    try:
        notes = [(None if note.get('midi') is None else int(note['midi']), int(note['len']), bool(note.get('fermata')))
                 for note in state.get('notes') or []]
        meter, upbeat = str(state.get('meter') or '4/4'), int(state.get('upbeat') or 0)
        spans = [(int(first), int(last)) for first, last in state.get('repeats') or []]
        given = state.get('bars')
        given = None if given is None else {int(position) for position in given}
        rows = [one_line(row) for row in state.get('text') or []]
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise MelodyError(f"Die Melodie ist nicht lesbar: {error!r}") from error
    if any(length < 1 or (midi is not None and not 12 <= midi <= 119) for midi, length, _ in notes):
        raise MelodyError("Die Melodie enthält einen Ton ohne Dauer oder außerhalb des Tonumfangs.")
    total = sum(length for _, length, _ in notes)
    if total > MAX_STEPS:
        raise MelodyError("Die Melodie ist zu lang.")
    if not 0 <= upbeat < bar_steps(meter):
        raise MelodyError("Der Auftakt ist länger als ein Takt.")

    steps, closes, line = [], [], 0
    for midi, length, fermata in notes:
        steps += ['R' if midi is None else midi_to_token(midi) + ('^' if fermata else '')] + ['_'] * (length - 1)
    sounding = [note for note in state.get('notes') or [] if note.get('midi') is not None]
    for number, note in enumerate(sounding, 1):         # der gewählte Klang steht beim letzten Ton seiner Zeile
        if note.get('close') and (note.get('fermata') or number == len(sounding)):
            closes.append([line, *chosen_close(note['close'])])
        line += bool(note.get('fermata'))
    count, last = sum(1 for midi, *_ in notes if midi is not None), -1
    for first, end in sorted(spans):
        if not last < first <= end < count:
            raise MelodyError(f"Die Wiederholung {first + 1}-{end + 1} passt nicht: Erwartet werden Töne von-bis, "
                              f"gezählt ab 1, ohne Überschneidung (die Melodie hat {count} Töne).")
        last = end
    bars = regular_bars(meter, upbeat, total) if given is None else {p for p in given if 0 < p < total}
    return Melody(steps=steps, bars=bars, meter=meter, key=read_key(state['key']) if state.get('key') else None,
                  text=[row for row in rows if row], repeats=[list(span) for span in sorted(spans)], closes=closes,
                  title=one_line(state.get('title')) or None, author=one_line(state.get('author')) or None)


def melody_to_state(melody, name=''):
    """Eine eingelesene Melodie -> Zustand der Oberfläche. Pausen am Rand
    entfallen, wie beim Setzen (melody_input.apply_options)."""
    events = voice_events(melody.steps)
    while events and events[0][2] is None:
        events.pop(0)
    while events and events[-1][2] is None:
        events.pop()
    if not events:
        raise MelodyError("Die Melodie enthält keinen Ton.")
    first, total = events[0][0], sum(event[1] for event in events)
    meter = melody.meter or '4/4'
    bar = bar_steps(meter)
    bars = {position - first for position in melody.bars if first < position < first + total}
    upbeat = min(bars) % bar if bars else 0
    notes = [{'midi': midi, 'len': length, 'fermata': fermata} for _, length, midi, fermata in events]
    ends = [note for note in notes if note['fermata'] or note is notes[-1]]
    for line, *close in melody.closes:
        ends[line]['close'] = close
    return {'title': melody.title or name, 'author': melody.author or '', 'meter': meter, 'upbeat': upbeat,
            'key': key_token(*melody.key) if melody.key else '',
            'notes': notes,
            'repeats': [list(span) for span in melody.repeats], 'text': list(melody.text),
            'bars': None if not bars or bars == regular_bars(meter, upbeat, total) else sorted(bars)}


# Was die Meldungen von melody_input.py und compose.py an Optionen nennen, heißt in der Oberfläche anders.
_GUI_WORDS = (
    (r'Lass --lines weg\.', 'Lass das Feld Zeilen leer.'),
    (r'--lines (\d+): So viele Zeilen hat schon der Anfang\.',
     r'Das Feld Zeilen verlangt \1, und so viele sollen schon bleiben.'),
    (r'Es fehlt die Tonart: --key, etwa G:minor\.', 'Die Zeilen im Editor haben noch keine Tonart. Wähl sie unter '
                                                    'Angaben.'),
    (r'laut Kommandozeile', 'laut Auswahl'),
    (r'--key nennt eine andere, etwa --key (\S+?)\.', r'Das Feld Tonart legt eine andere fest, etwa \1.'),
    (r'Nenne sie mit --key, etwa --key \S+ oder --key \S+\.', 'Wähl sie im Feld Tonart.'),
    (r' Setz in MuseScore auf den letzten Ton .*', ' Wähl den letzten Ton jeder Zeile an und drück die Eingabetaste.'),
    (r'--part N nennt sie\.', 'Nenn sie im Feld Stimme (Nummer oder Name) und lies die Datei noch einmal.'),
    (r'--part N wählt eine andere\.', 'Das Feld Stimme wählt eine andere.'),
    (r'--upbeat nennt einen Auftakt in Vierteln', 'das Feld Auftakt nennt einen Auftakt'),
    (r': --meter (\d+/\d+) \(mit --upbeat,', r': Taktart \1 (mit Auftakt,'),
    (r'--meter (\d+/\d+)', r'Taktart \1'),
    (r': --transpose ([+-]\d+)\.', r' (\1 Halbtöne).'),
)
_FIELD_NAMES = {'key': 'Tonart', 'meter': 'Taktart', 'upbeat': 'Auftakt', 'fermatas': 'Fermate',
                'closes': 'Schlussklang', 'repeats': 'Wiederholung', 'text': 'Liedtext', 'title': 'Titel',
                'author': 'Verfasser', 'part': 'Stimme', 'transpose': 'Transponieren'}


def gui_words(text):
    """Eine Meldung von melody_input.py mit den Namen der Felder statt der Optionen."""
    for pattern, replacement in _GUI_WORDS:
        text = re.sub(pattern, replacement, text, flags=re.DOTALL)
    return re.sub(r'--(\w+)', lambda match: f"Feld {_FIELD_NAMES.get(match.group(1), match.group(1))}", text)


def proposed_transposition(text):
    """Die Transposition, die eine Meldung von melody_input.py vorschlägt, oder None."""
    match = re.search(r'--transpose ([+-]\d+)', text)
    return int(match.group(1)) if match else None


def editor_key(melody, known):
    """Die Tonart einer Melodie im Editor: die gewählte, sonst der Vorschlag (key_suggestion.py)."""
    key = melody.key or suggest_key(melody_source(melody, (0, 'major')), known['tables'])
    return (0, 'major') if key[0] is None else key


def check_melody(state, model_dir=None):
    """Prüft den Zustand des Editors genau so, wie ihn ein Lauf lesen würde:
    als Token-Text durch melody_input.prepare_melodies.

    Returns: {'layout': Notenbild (score_view) oder None, 'key': {'token', 'name',
    'chosen'}, 'error': Meldung oder None, 'notes': Hinweise, 'transpose':
    vorgeschlagene Transposition oder None}. Das Notenbild gibt es auch zu einer
    Melodie, die noch nicht fertig ist."""
    known = knowledge(model_dir)
    result = {'layout': None, 'key': None, 'error': None, 'notes': [], 'transpose': None}
    try:
        melody = melody_from_state(state)
    except MelodyError as error:
        return {**result, 'error': gui_words(str(error))}
    chosen = melody.key
    if melody.onsets():
        key = editor_key(melody, known)
        result['key'] = {'token': key_token(*key), 'name': key_name(*key), 'chosen': chosen is not None}
        result['layout'] = score_view(read_chorale(melody_source(melody, key), [], melody.text, melody.repeats))
    try:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'melodie.txt'
            path.write_text(melody_text(melody), encoding='utf-8')
            options = MelodyOptions(key=key_token(*chosen) if chosen else None)
            try:
                _, reports = prepare_melodies([str(path)], options, known)
            except MelodyError as error:
                raise MelodyError(str(error).removeprefix(f'{path}: ')) from error
    except MelodyError as error:
        return {**result, 'error': gui_words(str(error)), 'transpose': proposed_transposition(str(error))}
    notes = reports[0][1]
    result['transpose'] = next((step for step in map(proposed_transposition, notes) if step is not None), None)
    return {**result, 'notes': [gui_words(note) for note in notes]}


def harmony_view(state, model_dir=None):
    """Die harmonische Analyse der Melodie im Editor (implied_harmony.py) -> {'layout': ihr Notenbild mit Klängen und
    'unsure', den Rasterstellen der unsicheren, 'sound': dieselben Klänge zum Mitspielen (accompaniment), 'lines': je
    Zeile, wie Bach sie wohl schlösse, welche Klänge zur Wahl stehen ('choices') und welcher gewählt ist ('close'),
    'about': was davon zu halten ist}; 'layout' ist None, solange kein Ton dasteht. Sind Schlussklänge gewählt, laufen die
    Klänge in Noten und Klang auf sie zu."""
    from implied_harmony import accompaniment, analyse, closes, hit_rate_text, others_text, unsure
    melody = melody_from_state(state)
    if not melody.onsets():
        return {'layout': None, 'sound': [], 'lines': [], 'about': ''}
    source = melody_source(melody, editor_key(melody, knowledge(model_dir)))
    with config_values():
        free = analyse(source, melody.text, melody.repeats)
        layout = analyse(source, melody.text, melody.repeats, melody.closes) if melody.closes else free
    texts, signature, chosen = line_texts(layout), layout['signature'], {line: close for line, *close in melody.closes}

    def choice(root, third, share):
        return {'close': [root, third], 'name': triad_name(root, third, signature), 'share': round(100 * share),
                'degree': numeral_text((root, 'Dur' if third == 'M' else 'Moll', root), layout)}
    return {
        'layout': {**score_view(layout), 'unsure': unsure(layout)},
        'sound': accompaniment(layout),
        'lines': [{'line': close['line'], 'text': texts[close['line']] if texts else '',
                   'tone': note_name(close['tone'], signature), 'ending': ending_text(close, free),
                   'share': round(100 * close['share']), 'others': others_text(close, free),
                   'choices': [choice(*own) for own in close['choices']], 'close': chosen.get(close['line'])}
                  for close in closes(free)],
        'about': ' '.join(filter(None, (
            f"Ein Vorschlag, gezählt an Bachs Sätzen{', ohne die zu dieser Melodie' if layout['related'] else ''}.",
            "In den Noten läuft er auf die gewählten Schlussklänge zu." if chosen else None,
            hit_rate_text(), "Blass ist, was unsicher ist. Umkehrungen und Septimen sagt sie nicht.",
            church_mode_note(layout))))}


def import_melody(name, data, part=None):
    """Eine hochgeladene Datei -> {'state', 'notes'}. Was noch fehlt (Fermaten,
    Taktart), lässt sich im Editor ergänzen; MelodyError nur, wenn die Datei
    sich nicht als Melodie lesen lässt."""
    path_name = Path(name.replace('\\', '/')).name or 'melodie.txt'
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / ('melodie' + Path(path_name).suffix.lower())
        path.write_bytes(data)
        melody = read_musicxml(path, part or None) if path.suffix in MUSICXML_SUFFIXES else read_token_text(path)
    return {'state': melody_to_state(melody, Path(path_name).stem), 'notes': [gui_words(note) for note in melody.notes]}


# ====== MELODIE ERFINDEN ======

def poem_in(text):
    """Das Textfeld: ((Titel, Strophen) des Gedichts darin (text_plan.read_poems), ohne Vers (None, ()); die Lesart aus
    den Zeilen, die dabeistehen (poem_readings.apart), oder None)."""
    from poem_readings import apart
    from syllables import letters
    from text_plan import read_poems
    text, readings = apart(str(text or ''))
    poems = read_poems(text)
    if len(poems) > 1:
        raise MelodyError(f"Im Textfeld stehen {len(poems)} Gedichte. Lass eines davon stehen.")
    poem = poems[0] if poems else (None, ())
    return poem, readings.get(letters(poem[0] or ''))


def verses_to_sing(text, kind=None, double=False):
    """Die Verse im Textfeld, die vertont werden (compose.sung_stanzas), mit den Betonungen der Lesart."""
    import compose
    from melody_types import rules
    (_, stanzas), reading = poem_in(text)
    with config_values():
        stanzas = compose.sung_stanzas(stanzas, reading if rules(kind or C.MELODY_TYPE).readings else None, double)
    return stanzas[0] if stanzas else ()


def verses_view(text, kind=None, double=False):
    """Die erste Strophe, wie das Programm sie liest: {'text', 'verses': je Vers seine Wörter mit 'syllables' und
    'marks' (syllables.Word), 'reasons': weshalb sie sich nicht für einen Choral eignet}. kind: melody_types.TYPES;
    double: je zwei Strophen zusammen."""
    from melody_types import rules
    from syllables import read_verse
    from text_plan import text_book, unsuitable
    verses = [read_verse(verse) for verse in verses_to_sing(text, kind, double)]
    with config_values():
        reasons = unsuitable(verses, text_book(rules(kind or C.MELODY_TYPE).own_keys)) if verses else []
    return {'text': str(text or ''), 'reasons': reasons,
            'verses': [[{'syllables': word.syllables, 'marks': word.marks} for word in words] for words in verses]}


def stressed_text(text, verse, word, syllable, kind=None, double=False):
    """Das Textfeld, nachdem die Betonung einer Silbe der Verse aus verses_view umgelegt ist (syllables.with_stress). Ein
    Kehrvers, der dort nur einmal steht, ändert sich für beide Strophen."""
    from poem_readings import apart
    from syllables import with_stress
    from text_plan import sung_places
    rows, shown, stanzas = str(text).split('\n'), verses_to_sing(text, kind, double), poem_in(text)[0][1]
    written = [number for number, row in enumerate(apart(str(text))[0].split('\n'))
               if row.strip() and not row.startswith('#') and not row.strip().startswith('Titel:')]
    try:
        number, own = [place for places in sung_places(stanzas) for place in places][verse]
        rows[written[sum(map(len, stanzas[:number])) + own]] = with_stress(shown[verse], word, syllable)
    except (IndexError, TypeError) as error:
        raise MelodyError(f"Diese Silbe gibt es im Text nicht: {error}") from error
    return '\n'.join(rows)


@functools.lru_cache(1)
def list_songs():
    """Die Texte im Projekt zur Auswahl (text_library.songs), nach Sammlungen, ohne ihre Strophen."""
    from text_library import GROUPS, first_verse, mode_name, songs
    with config_values():
        return {'groups': GROUPS, 'songs': [
            {'number': number, 'group': song.group, 'title': song.title, 'source': song.source, 'scheme': song.scheme,
             'verse': first_verse(song.stanzas[0]), 'stanzas': len(song.stanzas),
             'mode': mode_name(song.mode) if song.mode else '', 'suited': not song.reasons}
            for number, song in enumerate(songs())]}


def load_song(number):
    """Ein Text aus list_songs für das Textfeld -> {'title', 'text', 'mode': aus harmony.MODES oder None}."""
    from text_library import songs
    with config_values():
        if not 0 <= number < len(songs()):
            raise KeyError(number)
        song = songs()[number]
        return {'title': song.title, 'text': song.text, 'mode': song.mode}


def tones():
    """Die Töne der Lage erfundener Melodien zur Auswahl: [[MIDI-Nummer, 'd″ (D5)'], ...]."""
    from melody_plan import HIGHEST, LOWEST
    return [[midi, f"{note_name(midi % 12, -1)}{'′' if midi < 72 else '″'} ({midi_to_token(midi)})"]
            for midi in range(LOWEST, HIGHEST + 1)]


def seed_and_number(request):
    try:
        seed, number = int(request.get('seed') or 0), int(request.get('number') or 1)
    except (TypeError, ValueError) as error:
        raise MelodyError("Der Seed ist eine ganze Zahl.") from error
    if seed < 0 or number < 1:
        raise MelodyError("Der Seed ist eine ganze Zahl ab 0.")
    return seed, number


def wished_limits(request):
    """Die Wünsche an einzelne Zeilen und den Umfang (line_wishes.Limits): 'wishes' als [[Zeile ab 1, Name aus
    line_wishes.KINDS, MIDI-Nummer], ...], 'range' als [tiefster, höchster Ton], wo None die Wahl lässt."""
    from line_wishes import HIGHEST, KINDS, LOWEST, limits_of
    try:
        entries = [(int(line), KINDS[kind] and kind, int(tone)) for line, kind, tone in request.get('wishes') or []]
        low, high = request.get('range') or (None, None)
        span = int(low or LOWEST), int(high or HIGHEST)
    except (KeyError, TypeError, ValueError) as error:
        raise MelodyError(f"Die Wünsche an die Zeilen sind nicht lesbar: {error!r}") from error
    return limits_of(entries, span)


def invented_melody(request):
    """Eine erfundene Melodie (compose.py) zu den Angaben der Oberfläche -> {'state', 'notes'} wie import_melody.

    request: 'key', 'type' (melody_types.TYPES), 'meter', 'lines', 'text', 'double', 'seed', 'number', 'force',
    'wishes' und 'range' (wished_limits) und 'model', das die Melodie setzen soll. Mit 'begin', einem Zustand des
    Editors, und 'keep' beginnt sie mit so vielen seiner Zeilen; Tonart und Taktart gelten dann von dort, und 'kept' in
    der Antwort sagt, wie viele Töne das sind. Mit 'openings' kommt nur ihre erste Zeile, dazu 'layout', das
    Notenbild."""
    import compose
    known, (seed, number), limits = knowledge(request.get('model')), seed_and_number(request), wished_limits(request)
    poem, reading = poem_in(request.get('text'))
    key, meter, begun = str(request.get('key') or ''), one_line(request.get('meter')), {}
    with config_values():
        if request.get('begin'):
            first = apply_options(melody_from_state(request['begin']), MelodyOptions(one_line=True))
            begun = {'opening': compose.opening_of(first, int(request.get('keep') or 1)),
                     'begun': (first.title, first.author)}
            key, meter = key_token(*first.key), ''
        wishes = compose.read_wishes(key, meter, one_line(request.get('lines')), poem=poem,
                                     kind=one_line(request.get('type')), reading=reading,
                                     double=bool(request.get('double')), limits=limits, **begun)
        reasons = compose.text_objections(wishes)
        if reasons and not request.get('force'):
            raise MelodyError(f"Der Text eignet sich nicht für einen Choral. {' '.join(reasons)}")
        invention = compose.invent(wishes, seed, number, knowledge=known)
    melody = compose.as_melody(invention, wishes, seed, number, 1 if request.get('openings') else None)
    if request.get('openings'):
        layout = read_chorale(melody_source(melody), [], melody.text, melody.repeats)
        return {'state': melody_to_state(melody), 'notes': [], 'layout': score_view(layout)}
    head = f"Erfunden als „{TYPES[wishes.kind].title}“ mit Seed {seed}, Nr. {number}: "
    answer = {'state': melody_to_state(melody), 'notes': [head + '; '.join(compose.report(invention, wishes)) + '.']}
    return answer | ({'kept': sum(map(len, wishes.opening.rows))} if wishes.opening else {})


_renewals = {}      # die letzte Folge neuer Fassungen einer Zeile: {Angaben: (new_line.renewals, die schon gefundenen)}


def renewed_melody(request):
    """Die Melodie aus dem Editor mit einer neu erfundenen Zeile (new_line.py) -> {'state', 'notes'} wie import_melody und
    'first', die Nummer ihres ersten Tons ab 0.

    request: 'begin', der Zustand des Editors, 'line' ab 1, 'rhythm', ob ihr Rhythmus bleiben soll; 'type', 'seed',
    'number', 'wishes', 'range' und 'model' wie bei invented_melody. Mit einem Text oder Strophenmaß ('text', 'lines')
    zählen die Wünsche Verse. Die so vielte Fassung derselben Zeile ist schnell da, wenn die davor eben gefragt war."""
    from compose import new_line_author
    from melody_plan import sung_order
    from new_line import Task, renewals
    known, (seed, number), limits = knowledge(request.get('model')), seed_and_number(request), wished_limits(request)
    melody = melody_from_state(request.get('begin') or {})
    with config_values():
        kind = one_line(request.get('type')) or C.MELODY_TYPE
        if kind not in TYPES:
            raise MelodyError(f"Den Typ „{kind}“ gibt es nicht.")
        line = int(request.get('line') or 1)
        task = Task(melody, line - 1, kind, bool(request.get('rhythm')))
        task.check()
        verses = '.' in one_line(request.get('lines')) or poem_in(request.get('text'))[0][1]
        order = sung_order(task.form) if verses else range(len(task.tune.lines))
        task = dataclasses.replace(task, limits=limits.only(line - 1, order))
        asked = json.dumps([request.get('begin'), line, kind, task.keep_rhythm, seed, repr(task.limits),
                            request.get('model')], sort_keys=True)
        if asked not in _renewals:
            _renewals.clear()
            _renewals[asked] = renewals(task, seed, known), []
        more, found = _renewals[asked]
        try:
            while len(found) < number:
                found.append(next(more))
        except MelodyError:
            _renewals.clear()       # Nach einem Fehler gibt die Folge nichts mehr
            raise
    renewed = found[number - 1].melody()
    renewed.author = new_line_author(melody.author, line)
    head = f"Zeile {line} neu als „{TYPES[kind].title}“ mit Seed {seed}, Nr. {number}: "
    return {'state': melody_to_state(renewed), 'notes': [head + '; '.join(found[number - 1].report()[1:]) + '.'],
            'first': task.notes[0]}


def make_sheet(request):
    """Die Melodie aus dem Editor als Liedblatt (song_sheet.py) in einem eigenen Verzeichnis unter output/gui/ ->
    {'files': {Art: Pfad unter output/}, 'says': was darauf steht, 'refused': Fehlt eine Strophe nur wegen ihrer
    Betonungen?}

    request: 'state', der Zustand des Editors; 'text', das Textfeld: Das Gedicht darin gilt, wenn der Text unter den Noten
    daraus ist oder dort keiner steht, sonst eines aus dem Projekt; 'all': auch Strophen, deren Betonungen zu oft verkehrt
    liegen."""
    from song_sheet import Poem, Underlay, poem_below, poems_here, report, sheet_stanzas, write_sheet
    melody, ((title, stanzas), reading) = melody_from_state(request.get('state') or {}), poem_in(request.get('text'))
    own, everything = [Poem(stanzas, reading)] if stanzas else [], bool(request.get('all'))
    with config_values():
        if melody.text:
            under, here = Underlay(melody), poems_here()
            poem, known = poem_below(under, own + here), poem_below(under, here)
            if poem in own and known:       # aus dem Projekt ins Textfeld geholt: Dort steht nicht, von wem es ist
                poem = dataclasses.replace(poem, source=known.source)
        else:
            poem = own[0] if own else None
        found = sheet_stanzas(melody, poem, everything)
        melody.title = melody.title or title
        directory = Path(new_run_dir(melody.title or 'melodie', '-liedblatt'))
        directory.mkdir(parents=True)
        files = write_sheet(melody, found, directory / file_stem(melody.title or 'liedblatt'), poem)
    return {'files': {path.suffix[1:]: path.relative_to(C.OUTPUT_DIR).as_posix() for path in files},
            'says': report(found), 'refused': any('Betonungen' in (stanza.reason or '') for stanza in found)}


# ====== NOTENBILD FÜR DEN BROWSER ======

def flat_rows(rows):
    """Abschnitte je Takt (Länge, Eintrag oder None) -> [[Rasterstelle, Länge, Eintrag]] der Einträge."""
    out, step = [], 0
    for segments in rows:
        for length, item in segments:
            if item is not None:
                out.append([step, length, item])
            step += length
    return out


def score_view(layout, events=()):
    """Notenbild aus notation.read_chorale -> was der Browser zum Zeichnen braucht:

      meter, meters, signature, bars, key (in Worten)
      voices:   je Stimme und Takt die Stücke [Tonname oder None, Länge, übergebunden, Fermate]
      chords, degrees, cadences: [[Rasterstelle, Länge, Text]]; eine Stufe als [Stufe, Zeichen, Ziffern]
      onsets, lyrics, repeats {'start', 'end'}
      played:   die Stücke, die mit Wiederholungen nacheinander klingen (notation.played_parts)
      lines:    Beginn und Ende jeder Zeile
      events:   [[Rasterstelle, Regelname]] (rules.rule_violation_events)"""
    signature = layout['signature'] or 0
    return {
        'meter': layout['meter'], 'meters': layout['meters'], 'signature': signature, 'bars': layout['bars'],
        'key': key_text(layout) if layout['tonic'] is not None else '',
        'voices': [[[[None if midi is None else spell_midi(midi, signature), length, tied, fermata]
                     for midi, length, tied, fermata in bar] for bar in voice] for voice in layout['voices']],
        'chords': [[step, length, chord_text(chord, signature)] for step, length, chord in flat_rows(layout['chords'])],
        'degrees': flat_rows(degree_rows(layout)),
        'cadences': flat_rows(cadence_rows(layout)),
        'onsets': layout['onsets'], 'lyrics': layout['lyrics'],
        'repeats': {name: sorted(steps) for name, steps in layout['repeats'].items()}, 'played': played_parts(layout),
        'lines': line_spans(layout),
        'events': [list(event) for event in events],
    }


# ====== FERTIGE SÄTZE ======

def run_dirs():
    """Verzeichnisse unter output/ mit einer saetze.json, die jüngsten Läufe
    der Oberfläche zuerst, dann die übrigen nach Namen."""
    root = Path(C.OUTPUT_DIR)
    names = [path.parent.relative_to(root).as_posix() for path in root.glob('**/saetze.json')]
    own = sorted((name for name in names if name.startswith(RUN_DIR + '/')), reverse=True)
    return own + sorted(name for name in names if not name.startswith(RUN_DIR + '/'))


def read_run(name):
    """saetze.json eines Verzeichnisses aus run_dirs; KeyError, wenn es keines ist."""
    if name not in run_dirs():
        raise KeyError(name)
    data = json.loads((Path(C.OUTPUT_DIR) / name / 'saetze.json').read_text(encoding='utf-8'))
    return data.get('meta', {}), data['chorales']


def entry_info(entry, meta):
    """Was über einen gespeicherten Choral bekannt ist: sein Eintrag im
    Verzeichnis der Choräle (Titel, BWV-Nummer, Text, Wiederholungen); eine
    eigene Melodie bringt ihre Angaben selbst mit. Ein Lauf, der
    weder Titel noch Datendatei nennt, gehört zu LEGACY_DATA_FILE."""
    if entry.get('bach') is None and 'title' in entry:
        return entry
    with config_values(RAW_DATA_FILE=meta.get('data_file', C.LEGACY_DATA_FILE)):
        return {**(find_chorale(entry['src'], entry.get('bach')) or {}), **entry}


def list_runs():
    """Die Verzeichnisse mit ihren Chorälen, für die Auswahl. Ein Verzeichnis,
    dessen saetze.json sich nicht lesen lässt, erscheint mit der Meldung."""
    out = []
    for name in run_dirs():
        try:
            meta, chorales = read_run(name)
            items = []
            for entry in chorales:
                info = entry_info(entry, meta)
                items.append({'name': entry.get('name', str(entry['index'])),
                              'title': info.get('title') or ' '.join(entry['src'].split()[:2]), 'bwv': info.get('bwv'),
                              'key': key_name(*parse_mode(entry['src']))})
            out.append({'dir': name, 'model': meta.get('model_dir'), 'seed': meta.get('seed'), 'chorales': items})
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            out.append({'dir': name, 'error': f'saetze.json ist nicht lesbar: {error!r}', 'chorales': []})
    return out


def version_files(directory, stem):
    """{'pdf': 'eigene-melodien/morgenlied-....pdf', ...}: die vorhandenen Dateien einer Fassung."""
    root = Path(C.OUTPUT_DIR)
    return {kind: f'{directory}/{stem}.{kind}' if directory != '.' else f'{stem}.{kind}' for kind in FILE_KINDS
            if (root / directory / f'{stem}.{kind}').is_file()}


def run_times(directory):
    """zeiten.json eines Verzeichnisses (generation.write_test_outputs); ein leeres Ergebnis, wenn es keine gibt."""
    path = Path(C.OUTPUT_DIR) / directory / 'zeiten.json'
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {'chorales': {}}


def stored(directory, name):
    """Ein Choral eines Verzeichnisses -> (Angaben zum Lauf, Eintrag in saetze.json, was über ihn bekannt ist)."""
    meta, chorales = read_run(directory)
    entry = next((e for e in chorales if e.get('name', str(e['index'])) == name), None)
    if entry is None:
        raise KeyError(name)
    return meta, entry, entry_info(entry, meta)


def change_view(source, layout, root, version):
    """Was eine geänderte Fassung von der unterscheidet, aus der sie entstanden ist ('root'): 'places', die Stellen als
    [Beginn, Ende, Name], 'notes', ihre anderen Töne wie in workbench.compared, 'new' und 'gone', die Regelereignisse, die
    dazugekommen und die weggefallen sind, als [Rasterstelle, Regel, Name der Stelle, ernst (GRAVE)?]."""
    new, gone = rule_change(root['layout']['events'], version['layout']['events'])
    last = len(source_steps(source)) - 1
    named = [[[step, rule, place_name(layout, min(step, last), min(step, last) + 1), rule in GRAVE] for step, rule in events]
             for events in (new, gone)]
    found = compared(source, version['setting'], root['setting'])
    return {'root': root['label'], 'places': [[place['start'], place['stop'], place['where']] for place in found['places']],
            'notes': found['notes'][0], 'new': named[0], 'gone': named[1]}


def setting_view(directory, name, extras=()):
    """Ein Choral eines Verzeichnisses mit allen Fassungen, Bachs Satz zuerst.

    'seconds' einer Fassung: was der Satz und was Noten und Klang gebraucht haben, soweit der Lauf es aufgeschrieben hat;
    'change': bei einer geänderten change_view. 'endings' stellt die Zeilenschlüsse nebeneinander wie analysis.comparison;
    'same' heißt dabei: Schlussklang auf derselben Stufe wie in der ersten Fassung. 'summary' sind die Sätze unter ihrer
    Tabelle. 'beats': die Rasterstellen, von denen und bis zu denen sich eine Stelle markieren lässt.

    extras: Fassungen, die noch nicht gesichert sind, {'label', 'setting', 'root': aus welcher sie entstanden sind}. Sie
    stehen hinter den übrigen und haben 'unsaved'."""
    meta, entry, info = stored(directory, name)
    source, closes = entry['src'], info.get('closes') or []
    if entry.get('bach'):
        settings = [('Bach', version_stem(name, 'Bach'), entry['bach'])]
    else:                                # eigene Melodie oder Choral aus dem Editor: Der Lauf kennt Bachs Satz nicht
        found = bach_settings(source, meta.get('data_file', C.LEGACY_DATA_FILE))
        settings = [('Bach' if len(found) == 1 else f"Bach, BWV {origin['bwv']}", None, setting)
                    for setting, origin in found]
    bachs, times = len(settings), run_times(directory)['chorales'].get(name, [])
    for preset, out in zip(meta.get('presets') or [None], entry['outs']):
        settings.append((preset or 'ChoraleHarmonizer', version_stem(name, preset), out))
    kept, roots = len(settings), dict(entry.get('changed') or {})
    for extra in extras:
        settings.append((one_line(extra['label']), None, checked(source, extra['setting'])))
        roots[settings[-1][0]] = extra['root']

    versions, layouts, columns = [], [], []
    for label, stem, setting in settings:
        layout = read_chorale(source, lower_voices(setting), info.get('text'), info.get('repeats'))
        layouts.append((label, layout))
        endings = line_endings(layout)
        columns.append([(ending_text(ending, layout), ending['final'][0] if ending['final'] else None)
                        for ending in endings])
        own = len(versions) >= bachs
        version = {'label': label, 'setting': setting, 'bach': not own, 'unsaved': len(versions) >= kept,
                   'layout': score_view(layout, rule_events(source, setting, closes if own else None)),
                   'seconds': dict(enumerate(times, bachs)).get(len(versions)),
                   'files': version_files(directory, stem) if stem else {}}
        root = next((other for other in versions if other['label'] == roots.get(label)), None)
        versions.append({**version, 'change': change_view(source, layout, root, version) if root else None})
    texts, first = line_texts(layouts[0][1]), columns[0]
    rows = [{'text': texts[number] if texts else '',
             'cells': [{'text': column[number][0], 'same': root is not None and column[number][1] == root}
                       for column in columns if number < len(column)]}
            for number, (_, root) in enumerate(first)]
    table = comparison(layouts[:kept], degrees=False)
    analysis = Path(C.OUTPUT_DIR) / directory / 'analyse.txt'
    return {'dir': directory, 'name': name, 'title': info.get('title') or key_name(*parse_mode(source)),
            'bwv': info.get('bwv'), 'riemenschneider': info.get('riemenschneider'), 'subtitle': info.get('subtitle'),
            'model': meta.get('model_dir'), 'seed': meta.get('seed'), 'versions': versions, 'endings': rows,
            'options': ['mit harmonischer Analyse'] * bool(meta.get('overrides', {}).get('ANALYSIS_DECIDES'))
                       + ['MIDI und MP3 mit Wiederholungen'] * bool(
                           meta.get('overrides', {}).get('PLAY_REPEATS') and info.get('repeats'))
                       + ([f"Schlussklänge gewählt: {chosen_text(closes, layouts[0][1]['signature'])}"] if closes else []),
            'training': seen_in_training(source, meta.get('model_dir')),
            'summary': [line.strip() for line in table[2 + len(rows):]],
            'beats': sorted(beat_steps(analyze_source(source))
                            & {step + length for step, length, _ in beats(layouts[0][1])} | {0}),
            'analysis': (Path(directory) / 'analyse.txt').as_posix() if analysis.is_file() else None,
            'state': source_state(source, info)}


def source_state(source, info):
    """Eine Quelle mit ihren Angaben (Titel, Text, Wiederholungen) -> Zustand der Oberfläche."""
    return melody_to_state(Melody(
        steps=source_steps(source), bars=source_bars(source), meter=source.split()[0], key=parse_mode(source),
        text=list(info.get('text') or []), repeats=[list(span) for span in info.get('repeats') or []],
        closes=[list(close) for close in info.get('closes') or []], title=info.get('title')))


def source_bars(source):
    """Rasterstellen der Taktstriche einer Quelle."""
    bars, step = set(), 0
    for token in source.split():
        if token == '|':
            bars.add(step)
        elif '/' not in token and ':' not in token:
            step += 1
    return bars


# ====== LÄUFE ======

@dataclasses.dataclass(frozen=True)
class Pace:
    """Wie lange ein Modell auf diesem Rechner braucht, in Sekunden."""
    start: float            # bis es geladen und angelaufen ist; None, wenn das noch niemand gemessen hat
    step: float             # je Sechzehntel einer Fassung
    export: float           # je Fassung für Noten und Klang

    def versions(self, lengths):
        """Zu Längen in Sechzehnteln: Sekunden je Fassung."""
        return [self.step * length + self.export for length in lengths]


def pace(model, runs=10):
    """Pace nach den letzten Läufen der Oberfläche mit diesem Modell, so vielen mit frisch geladenem und so vielen mit
    schon geladenem; None, wenn es noch keinen gibt. Der erste Satz nach dem Laden dauert länger: Was er mehr braucht
    als die übrigen, zählt zum Anfang."""
    first, settled, exports, found = [], [], [], {True: 0, False: 0}
    for name in run_dirs():
        if not name.startswith(RUN_DIR + '/') or min(found.values()) >= runs:
            break
        with contextlib.suppress(KeyError, TypeError, ValueError):
            (meta, chorales), times = read_run(name), run_times(name)
            warm = bool(times.get('warm'))
            if os.path.normpath(meta['model_dir']) != os.path.normpath(model) or found[warm] == runs:
                continue
            rows = [(setting, len(source_steps(entry['src'])), export) for entry in chorales
                    for setting, export in times['chorales'][entry['name']]]
            if rows:
                found[warm] += 1
                exports += [export for *_, export in rows]
                settled += rows if warm else rows[1:]
                if not warm:
                    first.append((times['start'], *rows[0][:2]))
    if not exports:
        return None
    rows = settled or [(setting, length, None) for _, setting, length in first]
    step = sum(row[0] for row in rows) / sum(row[1] for row in rows)
    start = statistics.median(begin + max(0, setting - step * length) for begin, setting, length in first) if first \
        else None
    return Pace(start, step, statistics.mean(exports))


@functools.lru_cache(maxsize=4)
def test_lengths(model):
    """Die Längen der zurückgehaltenen Choräle in der Reihenfolge, in der chorale_harmonizer.py sie setzt."""
    with config_values():
        load_model_format(model)
        raw = load_raw_dataset()
        split = split_chorales(raw)
        return [len(source_steps(raw[12 * number + ORIGINAL_KEY][0])) for number in split['test'] + split['val']]


def version_lengths(request):
    """Die Längen aller Fassungen, die eine Anfrage an run_arguments verlangt, in Sechzehnteln."""
    if request.get('kind') == 'chorales':
        chorales = test_lengths(request['model'])[:int(request.get('count') or 0)]
    else:
        chorales = [sum(int(note['len']) for note in (request.get('state') or {}).get('notes') or [])]
    return [length for length in chorales if length for _ in request.get('presets') or []]


def forecast(request):
    """{'seconds': wie lange ein Lauf dauern wird, oder None}: was die Seite vor dem Setzen sagt."""
    known = expected_pace(request['model']) if request.get('model') in model_dirs() else None
    try:
        lengths = version_lengths(request) if known else []
    except (KeyError, TypeError, ValueError):
        lengths = []
    return {'seconds': known.start + sum(known.versions(lengths)) if lengths and known.start is not None else None}


class Job:
    """Ein Auftrag an den Prozess, der das Modell geladen hält (model_service.Service): ein Lauf von chorale_harmonizer.py
    in das Verzeichnis output_dir oder, ohne Verzeichnis, neue Fassungen einer Stelle (result). Seine Ausgabe wird Zeile
    für Zeile mitgelesen; eine Fortschrittsanzeige (Zeilen, die mit '\\r' überschrieben werden) belegt dabei nur eine
    Zeile.

    versions: wie viele Fassungen verlangt sind; lengths: je Fassung ihre Länge in Sechzehnteln; known: das Modell als
    Pace, wenn schon ein Lauf damit aufgeschrieben ist. Beides braucht nur rest. about: was die Seite über den Auftrag
    wissen muss, um sein Ergebnis unterzubringen."""

    numbers = itertools.count(1)

    def __init__(self, service, request, output_dir, versions, lengths=(), known=None, about=None):
        self.service, self.output_dir, self.versions = service, output_dir, versions
        self.number, self.about, self.result = next(self.numbers), about, None
        self.lines, self.state = [], 'running'
        self.begun, self.marks, self.ended = time.monotonic(), [], None     # Uhrzeiten; marks: je Fassung ihr Beginn
        self.start, self.shares = (known.start, known.versions(lengths)) if known else (None, list(lengths))
        self._replace, self._lock = False, threading.Lock()
        service.ask(request)
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _add(self, line, end):
        with self._lock:
            if self._replace and self.lines:
                self.lines[-1] = line
            elif line or end == b'\n':
                self.lines.append(line)
            self._replace = end == b'\r'
            if line.strip().startswith(('[Preset:', '[Fassung')):
                self.marks.append(time.monotonic())

    def _read(self):
        rest, code = b'', None
        for chunk in self.service.read():
            if isinstance(chunk, dict):
                code, self.result = chunk['code'], chunk.get('result')
                break
            *parts, rest = re.split(rb'(\r\n|\n|\r)', rest + chunk)
            for line, end in zip(parts[::2], parts[1::2]):
                self._add(line.decode('utf-8', 'replace'), end[-1:])
        if rest:
            self._add(rest.decode('utf-8', 'replace'), b'\n')
        with self._lock:
            self.ended = time.monotonic()
            if self.state == 'running':
                # Ein Fehler beim Export hält das Programm nicht auf; ob es Sätze gibt, zeigt erst die Datei.
                done = code == 0 and (not self.output_dir or (PROJECT / self.output_dir / 'saetze.json').exists())
                self.state = 'done' if done else 'failed'
                if code:
                    self.lines.append(f'(beendet mit Code {code})')

    def rest(self):
        """Wie viele Sekunden es voraussichtlich noch dauert, None, solange sich das nicht sagen lässt: nach dem Tempo
        der Fassungen, die schon fertig sind, vor der ersten nach dem früherer Läufe."""
        now, done = time.monotonic(), len(self.marks) - 1
        if self.ended or len(self.shares) != self.versions or (done < 1 and self.start is None):
            return None
        if done < 0:
            left = self.start + sum(self.shares) - (now - self.begun)
        else:
            pace = (self.marks[-1] - self.marks[0]) / sum(self.shares[:done]) if done else 1
            left = pace * sum(self.shares[done:]) - (now - self.marks[-1])
        return max(0, left)

    def view(self, since=0):
        with self._lock:
            # Die letzte Zeile kann sich noch ändern: Sie kommt beim nächsten Mal wieder.
            return {'number': self.number, 'state': self.state, 'lines': self.lines[since:], 'since': since,
                    'next': max(since, len(self.lines) - 1), 'started': len(self.marks), 'versions': self.versions,
                    'seconds': (self.ended or time.monotonic()) - self.begun, 'rest': self.rest(),
                    'dir': Path(self.output_dir).relative_to(C.OUTPUT_DIR).as_posix() if self.output_dir else None,
                    'about': self.about, 'result': self.result}

    def cancel(self, attempts=5, patience=1.0):
        """Bricht den Auftrag ab. Das Modell bleibt geladen, außer der Prozess hört auch nach so vielen Versuchen nicht
        darauf: Ein einzelnes SIGINT geht verloren, wenn es ankommt, bevor der Auftrag begonnen hat."""
        with self._lock:
            if self.state != 'running':
                return
            self.state = 'cancelled'
        for _ in range(attempts):
            self.service.interrupt()
            self._reader.join(patience)
            if not self._reader.is_alive():
                return
        self.service.close()

    def wait(self):
        """Wartet, bis der Prozess mit dem Auftrag fertig ist, auch mit einem abgebrochenen."""
        self._reader.join()


_job, _service, _job_lock = None, None, threading.Lock()


def loaded_model():
    """Das Modell, das gerade geladen ist oder geladen wird, oder None."""
    return _service.model if _service is not None and _service.alive() else None


def model_service(model):
    """Der Prozess, der dieses Modell geladen hält; er beginnt, wenn es ihn noch nicht gibt. Ein anderes Modell macht
    ihm Platz."""
    global _service
    if loaded_model() != model:
        unload()
        _service = Service([sys.executable, 'model_service.py', '--model-dir', model], PROJECT,
                           {**SHELL, 'PYTHONUNBUFFERED': '1', 'PYTHONIOENCODING': 'utf-8'}, model)
    return _service


def unload():
    """Gibt den Speicher frei, den ein geladenes Modell belegt."""
    global _service
    if _service is not None:
        _service.close()
        _service = None


def expected_pace(model):
    """pace; ist das Modell schon geladen und angelaufen, dann ohne Anfang."""
    known = pace(model)
    ready = loaded_model() == model and _service.warm
    return dataclasses.replace(known, start=0) if known and ready else known


class RunError(ValueError):
    """Ein Lauf lässt sich so nicht starten."""


def file_stem(title):
    """Dateiname aus dem Titel: 'Der Tag bricht an' -> 'der-tag-bricht-an'."""
    text = title.lower()
    for umlaut, plain in (('ä', 'ae'), ('ö', 'oe'), ('ü', 'ue'), ('ß', 'ss')):
        text = text.replace(umlaut, plain)
    return re.sub(r'[^a-z0-9]+', '-', text).strip('-')[:40].strip('-') or 'melodie'


def run_arguments(request, output_dir):
    """Die Argumente für chorale_harmonizer.py zu einer Anfrage der Oberfläche.
    Returns: (Argumente, Zahl der Fassungen, Melodie-Text oder None).

    request: {'kind': 'melody', 'state'} oder {'kind': 'chorales', 'count'}, dazu
    'model', 'presets' und 'seed'; 'analysis': Entscheidet die harmonische Analyse mit? 'play_repeats': Klingen
    Wiederholungen in MIDI und MP3?"""
    model, wanted = request.get('model'), request.get('presets') or []
    if model not in model_dirs():
        raise RunError("Es liegt kein fertig trainiertes Modell vor. Trainiert wird mit chorale_harmonizer.py oder "
                       "train_model.py auf der Kommandozeile.")
    if not wanted or any(preset not in presets() for preset in wanted):
        raise RunError("Wähl mindestens ein Preset aus.")
    try:
        seed = int(request.get('seed') or 0)
        count = int(request.get('count') or 0)
    except (TypeError, ValueError) as error:
        raise RunError("Der Seed und die Zahl der Choräle sind ganze Zahlen.") from error
    arguments, text = [], None
    if request.get('kind') == 'melody':
        state = request.get('state') or {}
        problem = check_melody(state, model)['error']
        if problem:
            raise RunError(problem)
        melody = melody_from_state(state)
        text = melody_text(melody)
        arguments.append(f'{output_dir}/{file_stem(melody.title or "")}.txt')
        if melody.key:                   # als Option: Eine gewählte Tonart gilt auch gegen den Schlusston
            arguments += ['--key', key_token(*melody.key)]
        versions = len(wanted)
    elif request.get('kind') == 'chorales' and 1 <= count <= 60:
        arguments += ['--num-chorales', str(count)]
        versions = count * len(wanted)
    else:
        raise RunError("Erwartet wird eine Melodie oder eine Zahl von 1 bis 60 Chorälen.")
    repeated = text is None or bool(melody.repeats)
    arguments += ['--analysis'] * bool(request.get('analysis'))
    arguments += ['--play-repeats'] * bool(repeated and request.get('play_repeats'))
    return arguments + ['--presets', ','.join(wanted), '--seed', str(seed), '--model-dir', model,
                        '--output-dir', output_dir], versions, text


def new_run_dir(title, kind=''):
    """Ein Verzeichnis unter output/gui/, das es noch nicht gibt: <Zeit>-<Titel><kind>, in derselben Sekunde mit
    Nummer."""
    stamp = datetime.datetime.now().strftime('%Y-%m-%d_%H%M%S')
    path = f"{C.OUTPUT_DIR}/{RUN_DIR}/{stamp}-{file_stem(one_line(title))}{kind}"
    return next(name for name in (path, *(f'{path}-{number}' for number in range(2, 1000))) if not Path(name).exists())


def ready_for_job():
    """RunError, wenn schon ein Auftrag läuft oder keiner laufen kann. Nur mit _job_lock."""
    if _job is not None and _job.state == 'running':
        raise RunError("Es läuft schon ein Lauf.")
    if missing_packages():
        raise RunError(f"Zum Setzen fehlen Pakete: {', '.join(missing_packages())} (requirements.txt).")


def start_job(request):
    """Startet einen Lauf in einem neuen Verzeichnis; RunError, wenn schon einer läuft."""
    global _job
    with _job_lock:
        ready_for_job()
        if C.FORCE_RETRAIN:
            raise RunError("config.FORCE_RETRAIN steht auf True: Der Lauf würde das Modell neu trainieren.")
        title = (request.get('state') or {}).get('title') if request.get('kind') == 'melody' else 'testchoraele'
        output_dir = new_run_dir(title)
        arguments, versions, text = run_arguments(request, output_dir)
        Path(output_dir).mkdir(parents=True)
        if text is not None:
            Path(arguments[0]).write_text(text, encoding='utf-8')
        if _job:
            _job.wait()
        known, service = expected_pace(request['model']), model_service(request['model'])
        _job = Job(service, {'do': 'harmonize', 'argv': arguments}, output_dir, versions, version_lengths(request), known)
        return _job.view()


def start_rewriting(request):
    """Lässt eine Stelle eines Satzes neu schreiben (rewriting.py), mit dem Modell, dem Preset und den Schaltern des Laufs,
    aus dem er stammt; RunError, wenn schon ein Auftrag läuft.

    request: 'dir' und 'name' des Satzes, 'setting', 'root': aus welcher Fassung er entstanden ist, 'start' und 'stop' der
    Stelle; 'first' und 'known' für weitere Fassungen. Fehlt das Modell des Laufs hier, schreibt das aus config.py."""
    global _job
    meta, entry, info = stored(request['dir'], request['name'])
    own = os.path.normpath(meta.get('model_dir') or '')
    model = own if own in model_dirs() else next(iter(model_dirs()), None)
    if model is None:
        raise RunError("Es liegt kein fertig trainiertes Modell vor. Verschieben lassen sich die Töne auch ohne.")
    root, start, stop = str(request.get('root')), int(request['start']), int(request['stop'])
    preset = origin(root) if origin(root) in presets() else 'ausgewogen'
    overrides = {key: value for key, value in (meta.get('overrides') or {}).items() if key.isupper() and hasattr(C, key)}
    order = {'do': 'rewrite', 'source': entry['src'], 'setting': checked(entry['src'], request['setting']),
             'start': start, 'stop': stop, 'repeats': info.get('repeats'),
             'closes': None if origin(root) == 'Bach' else info.get('closes'), 'count': REWRITTEN,
             'seed': meta.get('seed') or 0, 'first': int(request.get('first') or 1),
             'known': [str(text) for text in request.get('known') or []], 'preset': preset,
             'overrides': overrides if model == own else {}}
    with _job_lock:
        ready_for_job()
        if _job:
            _job.wait()
        known, service = expected_pace(model), model_service(model)
        about = {key: request.get(key) for key in ('dir', 'name', 'root', 'from', 'start', 'stop')} \
            | {'model': model, 'warm': service.warm}
        _job = Job(service, order, None, REWRITTEN, [stop - start] * REWRITTEN,
                   known and dataclasses.replace(known, export=0), about)
        return _job.view()


def save_setting(request):
    """Sichert eine geänderte Fassung als neuen Lauf (workbench.save) -> {'dir', 'name', 'label'}."""
    meta, entry, info = stored(request['dir'], request['name'])
    output_dir = new_run_dir(info.get('title') or key_name(*parse_mode(entry['src'])))
    label = save(Path(C.OUTPUT_DIR) / request['dir'], output_dir, meta, entry, info, str(request['root']), request['setting'])
    return {'dir': Path(output_dir).relative_to(C.OUTPUT_DIR).as_posix(), 'name': request['name'], 'label': label}


def move_note(request):
    """Verschiebt einen Ton (workbench.moved) -> {'setting', 'step': die Rasterstelle, an der er beginnt}."""
    _, entry, _ = stored(request['dir'], request['name'])
    setting, step = moved(entry['src'], checked(entry['src'], request['setting']),
                          *(int(request[key]) for key in ('voice', 'step', 'by')), bool(request.get('chromatic')))
    return {'setting': setting, 'step': step}


def compare_settings(request):
    """Die Stellen, an denen zwei Fassungen auseinandergehen (workbench.compared)."""
    _, entry, _ = stored(request['dir'], request['name'])
    return compared(entry['src'], *(checked(entry['src'], request[key]) for key in ('setting', 'other')),
                    bool(request.get('chords')))


def current_job():
    return _job


# ====== SERVER ======

def app_info():
    """Was die Seite beim Start wissen muss."""
    known = knowledge()
    return {'models': model_dirs(), 'default_model': C.MODEL_DIR, 'missing': missing_packages(), 'presets': presets(),
            'meters': sorted(known['known']['meters'], key=lambda meter: -known['known']['meters'][meter]),
            'keys': [{'mode': mode, 'keys': [[key_token(final, mode), key_name(final, mode)] for final in range(12)]}
                     for mode in MODES],
            'melody_types': [[kind.name, kind.title, kind.says] for kind in TYPES.values()],
            'melody_type': C.MELODY_TYPE, 'tones': tones(), 'keep_minutes': C.KEEP_MODEL_MINUTES,
            'examples': [[name, title] for name, title in example_titles().items()]}


def example_titles():
    """Die Textdateien in examples/ -> {Dateiname: Titel}, nach Titeln geordnet."""
    titles = {path.name: read_token_text(path).title or path.stem for path in Path('examples').glob('*.txt')}
    return dict(sorted(titles.items(), key=lambda item: item[1]))


def example_file(name):
    """Eine Datei aus examples/ -> wie import_melody."""
    if name not in example_titles():
        raise KeyError(name)
    return import_melody(name, (Path('examples') / name).read_bytes())


def output_file(name):
    """Pfad einer Datei unter output/, die ausgeliefert werden darf, oder None."""
    root = Path(C.OUTPUT_DIR).resolve()
    path = (root / name).resolve()
    return path if path.is_relative_to(root) and path.suffix in SERVED and path.is_file() else None


def same_site(host, origin):
    """Kommt die Anfrage von der eigenen Seite? Der Name im Host-Kopf muss dieser
    Rechner sein (sonst könnte eine fremde Seite ihren Namen auf 127.0.0.1
    umlenken), und nennt der Browser eine Herkunft, dann dieselbe."""
    name = re.sub(r':\d+$', '', host or '')
    return name in ('localhost', '127.0.0.1', '[::1]') and origin in (None, f'http://{host}')


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # Der Browser bricht Klangdateien ab, sobald er genug hat; das ist kein Fehler.
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, format, *args):
        pass

    def reply(self, status, body, kind, **headers):
        self.send_response(status)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; frame-ancestors 'none'")
        for name, value in headers.items():
            self.send_header(name.replace('_', '-'), value)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def reply_json(self, value, status=HTTPStatus.OK):
        self.reply(status, json.dumps(value, ensure_ascii=False).encode('utf-8'), 'application/json; charset=utf-8')

    def reply_file(self, path):
        """Eine Datei; mit Range, damit sich in einer MP3-Datei springen lässt."""
        data = path.read_bytes()
        kind = {'.js': 'text/javascript', '.ly': 'text/plain', '.mid': 'audio/midi',
                '.mxl': 'application/vnd.recordare.musicxml'}.get(path.suffix) \
            or mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
        if kind.startswith('text/'):
            kind += '; charset=utf-8'
        span = re.fullmatch(r'bytes=(\d+)-(\d*)', self.headers.get('Range') or '')
        if span and int(span[1]) < len(data):
            first = int(span[1])
            last = min(int(span[2]) if span[2] else len(data) - 1, len(data) - 1)
            if first <= last:
                return self.reply(HTTPStatus.PARTIAL_CONTENT, data[first:last + 1], kind, Accept_Ranges='bytes',
                                  Content_Range=f'bytes {first}-{last}/{len(data)}')
        return self.reply(HTTPStatus.OK, data, kind, Accept_Ranges='bytes')

    def dispatch(self, action):
        """Führt eine Anfrage aus; was an ihr nicht stimmt, geht als Meldung an die Seite."""
        if not same_site(self.headers.get('Host'), self.headers.get('Origin')):
            self.close_connection = True         # der Inhalt der Anfrage bleibt ungelesen
            return self.reply_json({'error': 'Anfrage von einer fremden Seite'}, HTTPStatus.FORBIDDEN)
        try:
            return action()
        except (MelodyError, RunError, SettingError) as error:
            text = str(error)
            return self.reply_json({'error': gui_words(text), 'part': '--part' in text}, HTTPStatus.BAD_REQUEST)
        except KeyError as error:
            return self.reply_json({'error': f'Nicht gefunden: {error}'}, HTTPStatus.NOT_FOUND)
        except ConnectionError:
            self.close_connection = True
        except Exception as error:
            print(f"{self.path}: {error!r}", file=sys.stderr)
            return self.reply_json({'error': f'Fehler im Programm: {error!r}'}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_GET(self):
        self.dispatch(self.get)

    do_HEAD = do_GET

    def get(self):
        url = urllib.parse.urlsplit(self.path)
        path = urllib.parse.unquote(url.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        if path == '/api/info':
            return self.reply_json(app_info())
        if path == '/api/runs':
            return self.reply_json(list_runs())
        if path == '/api/setting':
            return self.reply_json(setting_view(query['dir'], query['name']))
        if path == '/api/chorales':
            return self.reply_json(list_chorales(query.get('model')))
        if path == '/api/chorale':
            number = int(query['number']) if query['number'].isdigit() else -1
            return self.reply_json(load_chorale(number, query.get('model')))
        if path == '/api/songs':
            return self.reply_json(list_songs())
        if path == '/api/song':
            return self.reply_json(load_song(int(query['number']) if query['number'].isdigit() else -1))
        if path == '/api/example':
            return self.reply_json(example_file(query['name']))
        if path == '/api/job':
            job = current_job()
            since = int(query['since']) if query.get('since', '').isdigit() else 0
            return self.reply_json({**(job.view(since) if job else {'state': 'none'}), 'loaded': loaded_model()})
        if path.startswith('/output/'):
            found = output_file(path.removeprefix('/output/'))
        else:
            name = 'index.html' if path == '/' else path.lstrip('/')
            found = WEB_DIR / name if name in {file.name for file in WEB_DIR.iterdir()} else None
        if found is None:
            return self.reply_json({'error': 'Nicht gefunden'}, HTTPStatus.NOT_FOUND)
        return self.reply_file(found)

    def do_POST(self):
        self.dispatch(self.post)

    def post(self):
        length = self.headers.get('Content-Length') or ''
        if not length.isdigit() or int(length) > MAX_BODY:
            self.close_connection = True
            return self.reply_json({'error': 'Die Datei ist zu groß.'}, HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        body = self.rfile.read(int(length))
        # Ein Formular einer fremden Seite kann diesen Typ nicht ohne Rückfrage des Browsers schicken.
        if self.headers.get_content_type() != 'application/json':
            return self.reply_json({'error': 'Erwartet wird JSON'}, HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
        try:
            request = json.loads(body)
            if not isinstance(request, dict):
                raise ValueError('kein Objekt')
        except ValueError as error:
            return self.reply_json({'error': f'Anfrage nicht lesbar: {error}'}, HTTPStatus.BAD_REQUEST)
        if self.path == '/api/check':
            return self.reply_json(check_melody(request.get('state') or {}, request.get('model')))
        if self.path == '/api/harmony':
            return self.reply_json(harmony_view(request.get('state') or {}, request.get('model')))
        if self.path == '/api/text':
            melody = melody_from_state(request.get('state') or {})
            return self.reply_json({'name': file_stem(melody.title or '') + '.txt', 'text': melody_text(melody)})
        if self.path == '/api/import':
            try:
                data = base64.b64decode(request.get('data') or '', validate=True)
            except binascii.Error as error:
                raise MelodyError(f"Die Datei ist nicht angekommen: {error}") from error
            return self.reply_json(import_melody(str(request.get('name') or ''), data, request.get('part')))
        if self.path == '/api/verses':
            text, how = str(request.get('text') or ''), (one_line(request.get('type')), bool(request.get('double')))
            if request.get('stress'):
                text = stressed_text(text, *(int(number) for number in request['stress']), *how)
            return self.reply_json(verses_view(text, *how))
        if self.path == '/api/compose':
            return self.reply_json(invented_melody(request))
        if self.path == '/api/sheet':
            return self.reply_json(make_sheet(request))
        if self.path == '/api/renew':
            return self.reply_json(renewed_melody(request))
        if self.path == '/api/forecast':
            return self.reply_json(forecast(request))
        if self.path == '/api/run':
            return self.reply_json(start_job(request))
        if self.path == '/api/setting':
            return self.reply_json(setting_view(request['dir'], request['name'], request.get('extras') or []))
        if self.path == '/api/compare':
            return self.reply_json(compare_settings(request))
        if self.path == '/api/move':
            return self.reply_json(move_note(request))
        if self.path == '/api/rewrite':
            return self.reply_json(start_rewriting(request))
        if self.path == '/api/save':
            return self.reply_json(save_setting(request))
        if self.path == '/api/cancel':
            if current_job():
                current_job().cancel()
            return self.reply_json({'ok': True})
        if self.path == '/api/unload':
            with _job_lock:
                if current_job() is None or current_job().state != 'running':
                    unload()
            return self.reply_json({'loaded': loaded_model()})
        return self.reply_json({'error': 'Nicht gefunden'}, HTTPStatus.NOT_FOUND)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Grafische Oberfläche des ChoraleHarmonizers im Browser")
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--no-browser', action='store_true', help="nur den Server starten, keinen Browser öffnen")
    args = parser.parse_args(argv)
    os.chdir(PROJECT)                    # die Pfade in config.py gelten ab hier
    try:
        server = Server(('127.0.0.1', args.port), Handler)
    except OSError as error:
        sys.exit(f"Port {args.port} ist nicht frei ({error.strerror}). --port nennt einen anderen.")
    address = f'http://localhost:{server.server_port}/'
    print(f"ChoraleHarmonizer: {address}  (beenden mit Strg+C)", flush=True)
    if not args.no_browser:
        threading.Timer(0.3, webbrowser.open, [address]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        unload()
        server.server_close()


if __name__ == '__main__':
    main()
