"""Erfindet Choralmelodien, auf Wunsch zu einem Text. Nötig ist nur die Tonart, alles andere ist freiwillig; zu einem
Gedicht mit einer Lesart, die den Modus nennt, ist auch die Tonart es.

Aufruf:
    python compose.py --key G:minor --count 5 --seed 0                 fünf Vorschläge
    python compose.py --key D:major --meter 3/4 --lines 4 --repeat     mit Vorgaben zur Form
    python compose.py --key D:major --lines 8.7.8.7                    mit einem Strophenmaß (Silben je Vers)
    python compose.py --texts                                          die Texte im Projekt; --texts müllerin sucht darin
    python compose.py --poem "Gute Nacht"                              zu einem davon (text_library.py)
    python compose.py --poem Rast --double                             je zwei Strophen zusammen
    python compose.py --text GEDICHTE.txt --poem "Titel"               zu einem Gedicht aus einer eigenen Datei
    python compose.py --key G:minor --type typisch                     ein anderer Typ (melody_types.py)
    python compose.py --key G:minor --openings                         zum Aussuchen: nur die ersten Zeilen
    python compose.py --continue ANFANG.txt                            Melodien, die mit dieser Datei beginnen
    python compose.py --continue MELODIE.musicxml --keep 2             zwei Zeilen behalten, den Rest neu erfinden
    python compose.py --key G:minor --end 1=G4 --top 3=D5              Wünsche an einzelne Zeilen
    python compose.py --key G:minor --range D4-D5                      und an den Umfang (line_wishes.py)
    python compose.py --renew MELODIE.txt --line 3                     nur Zeile 3 neu erfinden (new_line.py)

So entsteht eine Melodie (invent):

  1. ein Bauplan: alles außer den Tonhöhen, ohne Text aus melody_plan.composed_plan, zu Versen oder einem
     Strophenmaß aus text_plan.text_plan; mit Wünschen an Zeilen sind es WISHED_PLANS, auf denen sie sich erfüllen
     lassen;
  2. einige hundert Melodien darauf, gezogen vom Tonhöhenmodell (melody_model.py), mehr, wenn zu wenige zählen;
  3. eine davon, gezogen mit den Gewichten der Auswahl (melody_selection.py), die zum Typ gehören;
  4. die Probe (melody_check.objection): Verworfen wird, was mit einem Choral verwandt ist, was einen Sprung macht,
     den kein Choral macht (etwa über die Oktave), oder was melody_input nicht ohne Einwand annimmt. Dann geht es
     mit einem neuen Bauplan von vorn los.

Seed und Nummer legen das Ergebnis fest: Derselbe Aufruf gibt auf jedem Rechner dieselbe Datei. Geschrieben wird
je Melodie eine Textdatei im Token-Format (melody_input.py), die chorale_harmonizer.py ohne weitere Angaben setzt.
Welche Harmonien die Melodie nahelegt, sagt implied_harmony.py; die Schlüsse der Zeilen stehen in der Ausgabe.

Vertont wird die erste Strophe, mit --double die ersten beiden zusammen. Eignet sie sich nicht für einen Choral
(text_plan.unsuitable), sagt eine Meldung weshalb; --force vertont sie trotzdem, soweit es Choralzeilen mit so vielen
Silben gibt. Welche weiteren Strophen auf dieselbe Melodie passen, steht in der Ausgabe. Zu einem Gedicht entstehen
SUGGESTIONS Vorschläge, jeder auf einem eigenen Gerüst.

Steht neben der Datei mit dem Gedicht eine mit seiner Lesart (poem_readings.py), gelten ihre Betonungen, und ihre
Schlüsselwörter bekommen, soweit es geht, den höchsten oder den längsten Ton ihrer Zeile oder die Eins (sung_text.py).
Der Typ 'typisch' sieht von alledem ab: Für ihn gelten die Schalter MELODY_... in config.py nicht.

Der Anfang kann vorgegeben sein (--continue): eine oder mehrere ganze Zeilen in einer Datei, die melody_input.py lesen
kann, von diesem Programm oder von Hand. Taktart und Tonart stehen darin. Der Bauplan beginnt dann mit diesen Zeilen
(melody_plan.Opening), das Tonhöhenmodell liest sie mit und zieht nur, was folgt, und in der Form kehren sie wieder, wo
die Vorlage ihre ersten Zeilen wiederholt. Was der Typ meidet, gilt nur für die neuen Zeilen. --openings schreibt
Anfänge zum Aussuchen: die ersten Zeilen der Melodien, die derselbe Aufruf ohne --openings gibt.
"""

import os

if __name__ == '__main__':      # Mehr Threads machen das Ziehen kaum schneller, bremsen aber alles andere am Rechner
    os.environ.update(dict.fromkeys(('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'), '1'))

import argparse
import dataclasses
import difflib
import functools
import itertools
import re
import shlex
import sys
from pathlib import Path

import config as C
from harmony import MODES, key_name, key_token
from implied_harmony import analyse, closing_report
from line_wishes import Limits, limit_options, limit_words, read_limits
from melody_check import (Excuses, check_given, chorale_knowledge, chorale_name, demanded_extremes, foreign_leap,
                          objection)
from melody_input import (MelodyError, MelodyOptions, melody_source, melody_text, midi_to_token, read_key,
                          read_melody)
from melody_model import Dice, load_model
from melody_notes import Tune, first_lines, line_bounds, read_tune
from melody_plan import (Opening, Plan, Unmet, composed_plan, meter_name, plan_book, sung_order, tune_melody,
                         wished_plans)
from melody_selection import pooled, type_selection
from melody_types import TYPES, rules
from poem_readings import PoemReading, apart, reading_of
from sung_text import SungText
from syllables import letters, plain, read_verse
from text_library import find, listing
from text_plan import (Fitting, named, other_stanzas, read_poems, text_book, text_plan, text_rows, unsuitable,
                       wished_text_plans, with_refrain)

ATTEMPTS = 30
WISHED_PLANS = 4        # Mit Wünschen an Zeilen verteilen sich die Kandidaten auf so viele Baupläne
SUGGESTIONS = 3         # so viele zu einem Gedicht oder einem Anfang, wenn --count fehlt,
OPENINGS = 8            # und so viele Anfänge zum Aussuchen
USUAL_FINALS = {'major': 7, 'minor': 7, 'dorian': 2, 'phrygian': 4, 'mixolydian': 7}    # der häufigste Grundton der
                        # Choräle in jedem Modus, für Gedichte ohne --key
DIRECTORY = f'{C.OUTPUT_DIR}/erfundene-melodien'
AUTHOR, INVENTED, CUT = 'ChoraleHarmonizer', 'Erfundene Melodie', ' (Anfang)'


# ====== EINE MELODIE ======

@dataclasses.dataclass(frozen=True)
class Wishes:
    """Was die Melodie erfüllen soll; None lässt die Wahl."""
    key: tuple              # (Tonklasse des Grundtons, Modus)
    meter: tuple = None
    lines: int = None       # ein wiederholter Teil zählt einmal
    repeat: bool = None
    scheme: tuple = None    # Strophenmaß: Silben je Vers, ein wiederholter Teil zählt zweimal
    stanzas: tuple = ()     # der Text: je Strophe ihre Verse, wie text_plan.read_poems sie liest
    title: str = None       # Name des Gedichts
    kind: str = C.MELODY_TYPE   # melody_types.TYPES
    reading: PoemReading = None     # die Lesart, wenn es eine gibt und der Typ sich danach richtet
    double: bool = False    # Sind je zwei Strophen des Gedichts zu einer zusammengefasst?
    opening: Opening = None     # die ersten Zeilen, wenn sie schon feststehen
    begun: tuple = (None, None)     # Titel und Verfasser der Melodie, aus der sie stammen, soweit genannt
    limits: Limits = Limits()   # was einzelne Zeilen und der Umfang erfüllen sollen

    @functools.cached_property
    def words(self):
        """Je Strophe ihre Verse als Wörter (syllables.Word)."""
        return [[read_verse(verse) for verse in stanza] for stanza in self.stanzas]

    @functools.cached_property
    def keywords(self):
        """Was die Lesart von der Melodie zur ersten Strophe verlangt (poem_readings.Wish)."""
        return self.reading.wishes(self.words[0]) if self.reading else ()

    def sung(self, plan, fitting):
        """Was der Text den Tonhöhen vorgibt (SungText); None, wenn es keinen gibt oder der Typ davon absieht."""
        wanted = rules(self.kind)
        if not self.words or not (wanted.end_syllables or self.keywords):
            return None
        stanzas = {1: self.words[0]} | {number: self.words[number - 1] for number, reason in
                                        other_stanzas(fitting, self.words[1:]) if reason is None}
        return SungText(plan, fitting, stanzas if wanted.end_syllables else {}, self.keywords)

    def plans(self, dice, turn=None):
        """[(Plan, Fitting der ersten Strophe oder None)]: einer, mit Wünschen an Zeilen WISHED_PLANS. turn: wie bei
        text_plan.fittings"""
        wanted, limited = rules(self.kind), (self.limits, WISHED_PLANS)
        form = {'meter': self.meter, 'repeat': self.repeat, 'balanced': wanted.balanced_ends, 'pull': wanted.pull,
                'reach': wanted.reach, 'opening': self.opening}
        if not (self.words or self.scheme):
            book, form['lines'] = plan_book(wanted.own_keys), self.lines
            found = wished_plans(book, *self.key, dice, *limited, **form) if self.limits else \
                [composed_plan(book, *self.key, dice, **form)]
            return [(plan, None) for plan in found]
        verses = self.words[0] if self.words else []
        counts = [sum(len(word.syllables) for word in words) for words in verses] or self.scheme
        text = text_book(wanted.own_keys), counts, verses, *self.key, dice
        form |= {'wishes': self.keywords, 'turn': turn if wanted.own_frames else None}
        return wished_text_plans(*text, *limited, **form) if self.limits else [text_plan(*text, **form)]


@dataclasses.dataclass(frozen=True)
class Invention:
    tune: Tune
    plan: Plan
    rejected: tuple         # was davor verworfen wurde: je Versuch der Grund
    fitting: Fitting = None     # wie der Text oder das Strophenmaß auf dem Gerüst liegt
    text: tuple = ()        # die Zeilen 'Text:'
    sung: SungText = None   # was der Text den Tonhöhen vorgab


def excuses(wishes):
    """Was einer Melodie zu diesen Wünschen nicht vorzuwerfen ist (melody_check.Excuses)."""
    return Excuses(tuple(range(len(wishes.opening.rows))) if wishes.opening else (), demanded_extremes(wishes.limits))


def invent(wishes, seed=0, number=1, knowledge=None, directory=None):
    """Die Melodie mit dieser Nummer zu einem Seed. knowledge: was das setzende Modell kennt
    (melody_input.model_knowledge); directory: das Modell, das erfindet."""
    wanted, opening = rules(wishes.kind), wishes.opening
    model, info = load_model(directory, wanted.own_keys, wanted.modal_tones)
    selection, rejected = type_selection(wishes.kind, info, directory), []
    dice = Dice(seed, number, *(opening.heights(0) if opening else ()))
    for attempt in range(ATTEMPTS):
        try:
            plans = wishes.plans(dice, (Dice(seed, 0), number - 1 + 10 * attempt))
            texts = [wishes.sung(plan, fitting) for plan, fitting in plans]
            melodies, _, p = pooled(model, selection, [plan for plan, _ in plans], dice, wanted, texts)
        except Unmet as error:
            rejected.append(str(error).rstrip('.'))
            continue
        chosen, pitches = melodies[dice.pick(p)]
        (plan, fitting), sung = plans[chosen], texts[chosen]
        tune = plan.tune(pitches)
        reason = objection(tune, knowledge or chorale_knowledge(), wanted, excuses(wishes))
        if reason is None:
            return Invention(tune, plan, tuple(rejected), fitting,
                             tuple(text_rows(fitting, wishes.words[0])) if wishes.words else (), sung)
        rejected.append(reason)
    raise MelodyError(f"In {ATTEMPTS} Versuchen ist keine Melodie entstanden, die besteht. Zuletzt: {rejected[-1]}")


# ====== WÜNSCHE UND TEXT ======

def paired(stanzas):
    """Je zwei Strophen eines Gedichts als eine."""
    if len(stanzas) % 2:
        raise MelodyError(f"Je zwei Strophen zusammen gehen nicht auf: Das Gedicht hat {len(stanzas)}.")
    return tuple(first + second for first, second in zip(stanzas[::2], stanzas[1::2]))


def sung_stanzas(stanzas, reading=None, double=False):
    """Die Strophen eines Gedichts, wie sie gesungen werden: mit dem Kehrvers, wo er nur bei der ersten steht, und den
    Betonungen der Lesart; mit double je zwei zu einer."""
    stanzas = with_refrain(stanzas)
    stanzas = reading.stressed(stanzas) if reading else stanzas
    return paired(stanzas) if double else stanzas


def read_wishes(key, meter=None, lines=None, repeat=None, poem=(None, ()), kind=None, reading=None, double=False,
                opening=None, begun=(None, None), limits=Limits()):
    """Wishes aus den Angaben der Kommandozeile oder der Oberfläche. key: 'G:minor', leer nur mit einer Lesart, die den
    Modus nennt; lines: '4' oder ein Strophenmaß wie '8.7.8.7'; poem: (Titel, Strophen); kind: Typ, sonst
    config.MELODY_TYPE; reading: PoemReading; double: je zwei Strophen zusammen; opening, begun, limits: wie in Wishes.
    MelodyError, wenn etwas davon nicht lesbar ist."""
    (title, stanzas), kind = poem, kind or C.MELODY_TYPE
    if kind not in TYPES:
        raise MelodyError(f"Den Typ „{kind}“ gibt es nicht. Es gibt {', '.join(TYPES)}.")
    if not key and not (reading and reading.mode):
        raise MelodyError("Es fehlt eine Tonart: --key, etwa G:minor, oder zu einem Gedicht eine Zeile 'Tonart:' in "
                          "seiner Lesart.")
    if double and not stanzas:
        raise MelodyError("Doppelstrophen gibt es nur mit einem Text.")
    if meter and not re.fullmatch(r'\d+/\d+', meter):
        raise MelodyError(f"„{meter}“ ist keine Taktart; erwartet wird etwa 3/4.")
    if lines and not re.fullmatch(r'\d+(\.\d+)*', lines):
        raise MelodyError(f"„{lines}“ ist weder eine Zahl von Zeilen noch ein Strophenmaß wie 8.7.8.7.")
    if lines and stanzas:
        raise MelodyError("Mit einem Text stehen die Zeilen fest: Lass --lines weg.")
    counts = tuple(map(int, lines.split('.'))) if lines else ()
    if opening and meter and meter != meter_name(opening.meter):
        raise MelodyError(f"Der Anfang steht im {meter_name(opening.meter)}-Takt: Lass --meter weg.")
    if opening and len(counts) == 1 and counts[0] <= len(opening.rows):
        raise MelodyError(f"--lines {lines}: So viele Zeilen hat schon der Anfang.")
    key, reading = (read_key(key) if key else (USUAL_FINALS[reading.mode], reading.mode),
                    reading if rules(kind).readings else None)
    wishes = Wishes(key, tuple(map(int, meter.split('/'))) if meter else None, counts[0] if len(counts) == 1 else None,
                    repeat, counts if len(counts) > 1 else None, sung_stanzas(stanzas, reading, double), title, kind,
                    reading, double, opening, begun, limits)
    check_limits(wishes)
    return wishes


def check_limits(wishes):
    """MelodyError, wenn ein Wunsch an eine Zeile geht, die es nicht gibt oder die schon feststeht."""
    limits, opening, name = wishes.limits, wishes.opening, line_name(wishes)
    count = len(wishes.stanzas[0]) if wishes.stanzas else len(wishes.scheme or ()) or wishes.lines
    if count and limits.last > count:
        raise MelodyError(f"{name} {limits.last}: Die Melodie hat nur {count} {name}{'n' if name == 'Zeile' else 'e'}.")
    if not opening:
        return
    given = len(sung_order(opening)) if name == 'Vers' else len(opening.rows)
    standing = next((line for line, _ in limits.lines if line <= given), None)
    if standing:
        raise MelodyError(f"{name} {standing} steht mit dem Anfang schon fest; wünschen lässt sich etwas ab {name} "
                          f"{given + 1}.")
    tones, (low, high) = list(itertools.chain(*opening.pitches)), limits.span
    if min(tones) < low or max(tones) > high:
        raise MelodyError(f"Der Anfang reicht von {midi_to_token(min(tones))} bis {midi_to_token(max(tones))}, der "
                          f"gewünschte Umfang nur von {midi_to_token(low)} bis {midi_to_token(high)}.")


def line_name(wishes):
    """Was die Nummern in Wishes.limits zählen (line_wishes.py): geschriebene Zeilen oder Verse."""
    return 'Vers' if wishes.stanzas or wishes.scheme else 'Zeile'


def opening_of(melody, lines=None):
    """Die ersten Zeilen einer Melodie (melody_input.Melody), Standard alle, als Anfang für Wishes. MelodyError, wenn
    keine erfundene Melodie so beginnen kann."""
    if melody.key is None:
        raise MelodyError("Es fehlt die Tonart: --key, etwa G:minor.")
    whole = read_tune(melody_source(melody), melody.repeats)
    if lines is not None and not 1 <= lines <= len(whole.lines):
        raise MelodyError(f"--keep {lines}: Die Melodie hat {counted(len(whole.lines), 'Zeile')}; jede endet mit einer "
                          f"Fermate.")
    tune = first_lines(whole, lines or len(whole.lines))
    check_given(melody, tune, "Der Anfang")
    if foreign_leap(tune):
        raise MelodyError(f"Im Anfang steht {foreign_leap(tune)}.")
    return Opening.of(tune, first_words(melody.text, tune), [close for close in melody.closes
                                                             if close[0] < len(tune.lines)])


def counted(number, word):
    """'eine Zeile', '3 Zeilen'"""
    return f"eine {word}" if number == 1 else f"{number} {word}n"


def pick_poem(poems, wanted=None):
    """Das verlangte unter den gelesenen Gedichten (text_plan.read_poems); Groß- und Kleinschreibung und Satzzeichen
    im Titel sind gleichgültig."""
    if not poems:
        raise MelodyError("Der Text enthält keinen Vers.")
    titles = [title for title, _ in poems if title]
    if wanted is None:
        if len(poems) > 1:
            raise MelodyError(f"Der Text enthält {len(poems)} Gedichte; --poem nennt eines: {', '.join(titles)}.")
        return poems[0]
    found = next((poem for poem in poems if poem[0] and letters(poem[0]) == letters(wanted)), None)
    if found is None:
        near = difflib.get_close_matches(wanted, titles, 3, 0.5) or titles
        raise MelodyError(f"Ein Gedicht „{wanted}“ gibt es darin nicht. "
                          + (f"Gemeint ist vielleicht {' oder '.join(f'„{title}“' for title in near)}."
                             if len(near) <= 3 else f"Es gibt: {', '.join(near)}."))
    return found


def text_objections(wishes):
    """Weshalb sich der Text nicht für einen Choral eignet; leer, wenn er sich eignet oder es keinen gibt."""
    return unsuitable(wishes.words[0], text_book(rules(wishes.kind).own_keys)) if wishes.words else []


# ====== AUSGABE ======

def slug(*parts):
    """Dateiname aus Wörtern: 'Es-Dur', '3/4' -> 'es-dur-3-4'."""
    text = ' '.join(parts).lower()
    for letter, spelled in (('ä', 'ae'), ('ö', 'oe'), ('ü', 'ue'), ('ß', 'ss')):
        text = text.replace(letter, spelled)
    return re.sub(r'[^a-z0-9]+', '-', text).strip('-')


def wish_words(wishes):
    """Die Wünsche in Worten: ['g-Moll', '3/4-Takt', '4 Zeilen', 'mit Wiederholung']."""
    words = [key_name(*wishes.key)]
    if wishes.stanzas:
        words += [song_title(wishes), *(['doppelt'] if wishes.double else [])]
    if wishes.scheme:
        words.append('.'.join(map(str, wishes.scheme)))
    if wishes.meter:
        words.append(f"{meter_name(wishes.meter)}-Takt")
    if wishes.lines:
        words.append(f"{wishes.lines} Zeilen")
    if wishes.repeat is not None:
        words.append(f"{'mit' if wishes.repeat else 'ohne'} Wiederholung")
    return words + limit_words(wishes.limits, line_name(wishes))


def song_title(wishes):
    """Der Titel des Gedichts, sonst sein erster Vers."""
    return wishes.title or plain(wishes.stanzas[0][0]).strip(' ,;:.')


def wish_options(wishes):
    """Die Wünsche als Optionen der Kommandozeile, ohne den Text."""
    options = ['--key', key_token(*wishes.key), '--type', wishes.kind]
    if wishes.scheme:
        options += ['--lines', '.'.join(map(str, wishes.scheme))]
    if wishes.meter:
        options += ['--meter', meter_name(wishes.meter)]
    if wishes.lines:
        options += ['--lines', str(wishes.lines)]
    if wishes.repeat is not None:
        options.append('--repeat' if wishes.repeat else '--no-repeat')
    return options + limit_options(wishes.limits)


def first_words(rows, tune):
    """Textzeilen einer Melodie, soweit sie unter ihren ersten Zeilen (tune) stehen. Eine zweite gehört zu einem
    wiederholten Teil."""
    cut = [' '.join(row.split()[:len(tune.pitches)]) for row in rows[:None if tune.repeats else 1]]
    return [row for row in cut if set(row.split()) - {'_'}]


def as_melody(invention, wishes, seed, number, lines=None):
    """Die erfundene Melodie mit Titel, Verfasser und Text als melody_input.Melody. lines: nur so viele erste Zeilen.
    Ein vorgegebener Anfang behält seinen Titel, den Namen seines Verfassers, die gewählten Schlussklänge und, wenn sonst
    keiner da ist, den Text."""
    tune, text, (title, author) = invention.tune, list(invention.text), wishes.begun
    title = (title or '').removesuffix(CUT)
    if wishes.stanzas:
        title = song_title(wishes)
    elif not title or title.startswith(INVENTED):
        title = f"{INVENTED} in {key_name(*wishes.key)}, Seed {seed}, Nr. {number}" \
            + (", mit vorgegebenem Anfang" if wishes.opening else '')
    if not author:
        author = AUTHOR
    elif AUTHOR not in author:
        author = f"{author} (Anfang), {AUTHOR}"
    if wishes.opening and not text:
        text = list(wishes.opening.text)
    if lines:
        tune, title = first_lines(tune, lines), title + CUT
        text = first_words(text, tune)
    return tune_melody(tune, title=title, author=author, text=text,
                       closes=list(map(list, wishes.opening.closes)) if wishes.opening else [])


def call_of(wishes, seed, number, source=()):
    """Der Aufruf, der eine Melodie noch einmal schreibt. source: die Optionen, die Text und Anfang nennen; mit ihnen
    entstünden sonst mehrere (SUGGESTIONS)."""
    return shlex.join(['python', 'compose.py', *wish_options(wishes), *source, '--seed', str(seed),
                       '--number', str(number), *(['--count', '1'] if source else [])])


def file_text(invention, wishes, seed, number, source=()):
    """Inhalt der Textdatei: Kommentarzeilen und die Melodie im Token-Format. source: wie bei call_of."""
    return (f"# Erfunden von compose.py, im Token-Format des Datensatzes (melody_input.py). Dieselbe Melodie noch "
            f"einmal:\n#     {call_of(wishes, seed, number, source)}\n"
            + melody_text(as_melody(invention, wishes, seed, number)))


def opening_text(invention, wishes, seed, number, lines, path, source=()):
    """Inhalt einer Datei mit den ersten Zeilen einer Melodie. path: ihr Name; source: wie bei call_of."""
    onward = shlex.join(['python', 'compose.py', '--continue', str(path), '--type', wishes.kind, *source])
    return (f"# Anfang einer Melodie von compose.py, im Token-Format des Datensatzes (melody_input.py). Neue Melodien, "
            f"die so beginnen:\n#     {onward}\n# Die Melodie, aus der er stammt:\n"
            f"#     {call_of(wishes, seed, number, source)}\n"
            + melody_text(as_melody(invention, wishes, seed, number, lines)))


def write_once(path, text, overwrite=False):
    """Schreibt eine Textdatei. Eine vorhandene mit anderem Inhalt bleibt stehen, außer mit overwrite.
    Returns: Steht der Text jetzt in der Datei?"""
    if path.exists() and not overwrite and path.read_text(encoding='utf-8') != text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    return True


def listed(numbers):
    """[2, 3, 5] -> '2, 3 und 5'"""
    *most, last = map(str, numbers)
    return f"{', '.join(most)} und {last}" if most else last


def sung_report(invention):
    """Wie Endsilben und Schlüsselwörter auf der Melodie liegen, in Zeilen."""
    out, (leaps, missed) = [], invention.sung.missed(invention.tune.pitches)
    if leaps:
        out.append("nicht zu vermeiden: ein Sprung aufwärts auf die Endsilbe von "
                   + ', '.join(f"„{''.join(word.syllables).strip(' ,;:.!?')}“ in Strophe {number}, Vers {verse + 1}"
                               for number, verse, word in leaps))
    for arc in (False, True):
        wanted = [wish for wish in invention.sung.wishes if wish.arc == arc]
        if not wanted:
            continue
        lacking = [wish for wish in wanted if wish in missed]
        what = "Gipfel eines Bogens auf dem Wort aus der Lesart" if arc else \
            "Schlüsselwörter mit dem höchsten oder längsten Ton oder auf der Eins"
        out.append(f"{what}: {len(wanted) - len(lacking)} von {len(wanted)}"
                   + (f"; nicht {', '.join(f'„{wish.word}“' for wish in lacking)}" if lacking else ''))
    return out


def report(invention, wishes):
    """Was entstanden ist, in Zeilen für die Kommandozeile."""
    tune, plan, fitting = invention.tune, invention.plan, invention.fitting
    bounds = line_bounds(tune.slots)
    text = f"{key_name(tune.tonic % 12, tune.mode)}, {meter_name(tune.meter)}-Takt, {len(bounds)} Zeilen, " \
           f"{len(tune.pitches)} Töne"
    for first, last in tune.repeats:
        text += f", Zeilen {tune.slots[first].line + 1} bis {tune.slots[last].line + 1} wiederholt"
    form, *lines = plan.origins
    out = [text, f"{'Gerüst' if fitting and fitting.whole else 'Form'} nach {chorale_name(form)}"]
    if wishes.opening:
        given = len(wishes.opening.rows)
        out.append("Zeile 1 war vorgegeben" if given == 1 else f"Zeilen 1 bis {given} waren vorgegeben")
    if wishes.limits:
        out.append(f"gewünscht waren {', '.join(limit_words(wishes.limits, line_name(wishes)))}")
    if fitting and not fitting.whole:
        out.append("Zeilen aus " + ', '.join(chorale_name(line).split(' „')[0] for line in lines if line is not None))
    if wishes.words:
        wrong = fitting.misplaced(wishes.words[0])
        out.append(f"verkehrt betont: {named(wishes.words[0], wrong)}" if wrong else "alle Betonungen liegen richtig")
        out += sung_report(invention) if invention.sung else []
        others = other_stanzas(fitting, wishes.words[1:])
        suited = [number for number, reason in others if reason is None]
        if suited:
            out.append(f"auf dieselbe Melodie pass{'en die Strophen' if len(suited) > 1 else 't Strophe'} "
                       f"{listed(suited)}")
        out += [f"Strophe {number} passt nicht: {reason}" for number, reason in others if reason]
    return out + [f"verworfen: {reason}" for reason in invention.rejected]


# ====== CLI ======

def read_text(path, poem=None):
    """Ein Gedicht aus einer Textdatei, ohne sie (None) aus den Texten im Projekt: ((Titel, Strophen), seine Lesart oder
    None)."""
    if path is None:
        song = find(poem)
        return (song.title, song.stanzas), song.reading
    try:
        text, readings = apart(Path(path).read_text(encoding='utf-8'))
        found = pick_poem(read_poems(text), poem)
        return found, readings.get(letters(found[0] or '')) or reading_of(path, found[0])
    except (OSError, UnicodeDecodeError) as error:
        raise MelodyError(f"Der Text {path} ist nicht lesbar: {error}") from error


def read_opening(path, lines=None, key=None):
    """(Anfang für Wishes, die Melodie, aus der er stammt) aus einer Datei, die melody_input.py lesen kann. lines: So
    viele Zeilen gelten, sonst alle; key: die Tonart, wenn nicht die der Datei gelten soll."""
    try:
        melody = read_melody(path, MelodyOptions(key=key, one_line=True))
        return opening_of(melody, lines), melody
    except MelodyError as error:
        raise MelodyError(f"{path}: {error}") from error


def natural(text):
    """Eine ganze Zahl ab 0 als Typ einer Option."""
    if not text.isdecimal():
        raise argparse.ArgumentTypeError(f"„{text}“ ist keine ganze Zahl ab 0")
    return int(text)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Erfindet Choralmelodien, auf Wunsch zu einem Text")
    parser.add_argument('--key', help="Tonart als Grundton:Modus, etwa G:minor oder F#:phrygian (Modi: "
                                      + ', '.join(MODES) + "); entbehrlich zu einem Gedicht mit Lesart und zu einem "
                                      "Anfang, dessen Datei sie nennt")
    parser.add_argument('--type', choices=TYPES, default=C.MELODY_TYPE,
                        help='; '.join(f"{name}: {kind.says}" for name, kind in TYPES.items())
                             + " (Standard: %(default)s)")
    parser.add_argument('--meter', help="Taktart, etwa 3/4")
    parser.add_argument('--lines', help="Zahl der Zeilen (ein wiederholter Teil zählt einmal) oder Strophenmaß, "
                                        "etwa 8.7.8.7")
    parser.add_argument('--repeat', action=argparse.BooleanOptionalAction, default=None,
                        help="mit oder ohne Wiederholungszeichen")
    parser.add_argument('--end', metavar='ZEILE=TON', help="Schlusston einzelner Zeilen, etwa 1=A4,3=G4; mit einem "
                                                           "Text oder Strophenmaß zählen die Verse")
    parser.add_argument('--top', metavar='ZEILE=TON', help="höchster Ton einzelner Zeilen, etwa 2=D5")
    parser.add_argument('--bottom', metavar='ZEILE=TON', help="tiefster Ton einzelner Zeilen")
    parser.add_argument('--range', metavar='TON-TON', help="tiefster und höchster Ton, den die Melodie haben darf, "
                                                           "etwa D4-D5")
    parser.add_argument('--texts', nargs='?', const='', metavar='WÖRTER',
                        help="nur die Texte zeigen, die im Projekt liegen, mit Strophenmaß; WÖRTER suchen in Titel, "
                             "Sammlung, erstem Vers und BWV-Nummer")
    parser.add_argument('--poem', metavar='TITEL', help="zu diesem Text aus dem Projekt; mit --text: zu diesem Gedicht "
                                                        "daraus, bei nur einem unnötig")
    parser.add_argument('--text', metavar='DATEI', help="eigene Gedichte, ein Vers je Zeile, Leerzeilen zwischen den "
                                                        "Strophen, vor jedem Gedicht eine Zeile 'Titel:'")
    parser.add_argument('--double', action='store_true', help="je zwei Strophen auf eine doppelt so lange Melodie")
    parser.add_argument('--no-reading', action='store_true', help="die Lesart neben dem Gedicht nicht beachten")
    parser.add_argument('--force', action='store_true', help="auch einen Text vertonen, der sich nicht eignet")
    begin = parser.add_mutually_exclusive_group()
    begin.add_argument('--openings', action='store_true', help="nur die erste Zeile jedes Vorschlags, zum Aussuchen")
    begin.add_argument('--continue', dest='begin', metavar='DATEI',
                       help="die Melodie beginnt wie diese Datei (Token-Format oder MusicXML, melody_input.py)")
    parser.add_argument('--keep', type=natural, metavar='ZEILEN',
                        help="so viele erste Zeilen: mit --continue die, die bleiben (Standard: alle), mit --openings "
                             "die Länge der Anfänge (Standard: 1)")
    begin.add_argument('--renew', metavar='DATEI',
                       help="in der Melodie aus dieser Datei nur eine Zeile neu erfinden; alles andere bleibt")
    parser.add_argument('--line', type=natural, metavar='NUMMER', help="mit --renew: die neue Zeile, gezählt ab 1")
    parser.add_argument('--same-rhythm', action='store_true',
                        help="mit --renew: ihren Rhythmus behalten; mit einem Text unter den Noten bleibt er ohnehin")
    parser.add_argument('--count', type=natural,
                        help=f"so viele Vorschläge (Standard: einer; zu einem Gedicht, einem Anfang oder einer Zeile "
                             f"{SUGGESTIONS}; mit --openings {OPENINGS})")
    parser.add_argument('--seed', type=natural, default=0, help="Zufall (Standard: %(default)s)")
    parser.add_argument('--number', type=natural, default=1,
                        help="Nummer des ersten Vorschlags (Standard: %(default)s)")
    parser.add_argument('--output-dir', default=DIRECTORY, help="Zielverzeichnis (Standard: %(default)s)")
    parser.add_argument('--scores', action='store_true',
                        help="dazu Noten und Klang (MIDI, MusicXML und was config.py sonst einschaltet)")
    parser.add_argument('--play-repeats', action='store_true',
                        help="mit --scores: ein Teil mit Wiederholungszeichen klingt in MIDI und MP3 zweimal")
    parser.add_argument('--overwrite', action='store_true', help="vorhandene Dateien mit anderem Inhalt ersetzen")
    parser.add_argument('--model', default=None, metavar='VERZEICHNIS',
                        help=f"Melodiemodell (Standard: {C.MELODY_MODEL_DIR})")
    args = parser.parse_args(argv)
    if args.texts is not None:
        print('\n'.join(listing(args.texts)))
        return
    try:
        if args.play_repeats and not args.scores:
            raise MelodyError("--play-repeats gehört zu --scores.")
        (write_renewed if args.renew else write_suggestions)(args)
    except (MelodyError, FileNotFoundError) as error:
        sys.exit(str(error))


def write_suggestions(args):
    """Erfindet, was die Kommandozeile verlangt, schreibt es und sagt dazu, was entstanden ist."""
    flags = {'--double': args.double, '--no-reading': args.no_reading, '--force': args.force}
    if not (args.text or args.poem) and any(flags.values()):
        raise MelodyError(f"{', '.join(flags)} gehören zu --poem oder --text.")
    if args.keep is not None and not (args.begin or args.openings):
        raise MelodyError("--keep gehört zu --continue oder --openings.")
    if args.line is not None or args.same_rhythm:
        raise MelodyError("--line und --same-rhythm gehören zu --renew.")
    if args.keep == 0:
        raise MelodyError("--keep 0: Mindestens eine Zeile gehört zum Anfang.")
    poem, reading = read_text(args.text, args.poem) if args.text or args.poem else ((None, ()), None)
    song = (*(('--text', args.text) if args.text else ()), *(('--poem', poem[0]) if args.poem else ()),
            *(flag for flag, given in flags.items() if given))
    key, names, source, begun = args.key, [], song, {}
    if args.begin:
        opening, melody = read_opening(args.begin, args.keep, args.key)
        title = None if melody.title == Path(args.begin).stem else melody.title     # ohne Titel gilt der Dateiname
        key, begun = key_token(*melody.key), {'opening': opening, 'begun': (title, melody.author)}
        keep = ('--keep', str(args.keep)) if args.keep else ()
        names = [Path(args.begin).stem, 'weiter', *([f'ab Zeile {args.keep + 1}'] if args.keep else [])]
        source = ('--continue', args.begin, *keep, *song)
        for note in melody.notes:
            print(note)
    wishes = read_wishes(key, args.meter, args.lines, args.repeat, poem, args.type,
                         None if args.no_reading else reading, args.double, **begun,
                         limits=read_limits(args.end, args.top, args.bottom, args.range))
    reasons = text_objections(wishes)
    if reasons:
        print(f"„{song_title(wishes)}“ eignet sich nicht für einen Choral. {' '.join(reasons)}", file=sys.stderr)
        if not args.force:
            sys.exit("Mit --force wird der Text trotzdem vertont.")
    count = args.count if args.count is not None else OPENINGS if args.openings else \
        SUGGESTIONS if poem[1] or args.begin else 1
    for number in range(args.number, args.number + count):
        invention, lines = invent(wishes, args.seed, number, directory=args.model), args.keep or 1
        path = Path(args.output_dir) / (slug(*names, *wish_words(wishes), wishes.kind, f'seed{args.seed}', str(number),
                                             *(['anfang'] if args.openings else [])) + '.txt')
        if args.openings:
            text = opening_text(invention, wishes, args.seed, number, lines, path, song)
            says = [opening_report(invention, lines)]
        else:
            text = file_text(invention, wishes, args.seed, number, source)
            says = [*report(invention, wishes), harmony_report(tune_melody(invention.tune))]
        hand_over(args, path, text, says)


def hand_over(args, path, text, says):
    """Schreibt eine Melodie, auf Wunsch mit Noten und Klang, und sagt dazu, was zu sagen ist (Zeilen)."""
    if not write_once(path, text, args.overwrite):
        sys.exit(f"{path} gibt es schon, mit anderem Inhalt. --overwrite ersetzt die Datei, --output-dir nennt ein "
                 f"anderes Verzeichnis.")
    print(path)
    print('\n'.join(f"  {line}" for line in says))
    if args.scores:
        write_scores(path, args.type, args.play_repeats or None)


def write_renewed(args):
    """Erfindet in einer gegebenen Melodie eine Zeile neu und schreibt jede Fassung in eine eigene Datei."""
    from new_line import Task, new_lines
    other = [name for name, given in (
        ('--meter', args.meter), ('--lines', args.lines), ('--repeat', args.repeat is not None), ('--text', args.text),
        ('--poem', args.poem), ('--double', args.double), ('--keep', args.keep is not None)) if given]
    if other:
        raise MelodyError(f"--renew lässt alles außer einer Zeile, wie es ist: Lass {' und '.join(other)} weg.")
    if args.line is None:
        raise MelodyError("--renew braucht --line, die Nummer der Zeile, die neu werden soll, gezählt ab 1.")
    path, limits = Path(args.renew), read_limits(args.end, args.top, args.bottom, args.range)
    try:
        melody = read_melody(path, MelodyOptions(key=args.key))
    except MelodyError as error:
        raise MelodyError(f"{path}: {error}") from error
    task = Task(melody, args.line - 1, args.type, args.same_rhythm, limits)
    options = ['--renew', str(path), '--line', str(args.line), '--type', args.type,
               *(['--key', args.key] if args.key else []), *(['--same-rhythm'] if args.same_rhythm else []),
               *limit_options(limits), '--seed', str(args.seed)]
    count = args.count if args.count is not None else SUGGESTIONS
    for number, found in enumerate(new_lines(task, args.seed, args.number, count, directory=args.model), args.number):
        name = slug(path.stem, f"zeile {args.line} neu", *limit_words(limits), args.type, f"seed{args.seed}", str(number))
        renewed = found.melody()
        renewed.title = None if melody.title == path.stem else melody.title     # ohne Titel gilt der Dateiname
        renewed.author = new_line_author(melody.author, args.line)
        call = shlex.join(['python', 'compose.py', *options, '--number', str(number), '--count', '1'])
        hand_over(args, Path(args.output_dir) / f"{name}.txt",
                  f"# Eine Zeile neu von compose.py, alles andere wie in der Vorlage, im Token-Format des Datensatzes\n"
                  f"# (melody_input.py). Dieselbe Fassung noch einmal:\n#     {call}\n" + melody_text(renewed),
                  [*found.report(), harmony_report(renewed)])


def new_line_author(author, line):
    """Der Verfasser einer Melodie, in der eine Zeile (ab 1) vom Programm stammt."""
    return author if author and AUTHOR in author else ', '.join(filter(None, [author, f"Zeile {line}: {AUTHOR}"]))


def harmony_report(melody):
    """Welche Harmonien eine Melodie nahelegt, in einer Zeile; ausführlich sagt es implied_harmony.py."""
    return closing_report(analyse(melody_source(melody), repeats=melody.repeats))


def opening_report(invention, lines):
    """Ein Anfang in einer Zeile: Tonart, Taktart und Töne."""
    tune = first_lines(invention.tune, lines)
    notes = ' | '.join(' '.join(midi_to_token(tune.tonic + pitch) for pitch in line) for line in tune.lines)
    return f"{key_name(tune.tonic % 12, tune.mode)}, {meter_name(tune.meter)}-Takt: {notes}"


def write_scores(path, kind, play_repeats=None):
    """Noten und Klang neben die Textdatei. play_repeats: wie bei notation.export_chorale"""
    from melody_input import read_melody
    from notation import export_chorale
    melody = read_melody(path)
    export_chorale(melody_source(melody), [], str(path.with_suffix('')), title=melody.title, text=melody.text,
                   subtitle=f"Melodie: {melody.author}, Typ {TYPES[kind].title}", repeats=melody.repeats,
                   play_repeats=play_repeats)


if __name__ == '__main__':
    main()
