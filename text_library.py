"""Die Texte, die im Projekt liegen, zur Auswahl für eine Melodie (compose.py --texts und --poem, Oberfläche).

  Schubertlieder    die Winterreise, Die schöne Müllerin und Erlkönig, mit ihren Lesarten (examples/gedichte/)
  Volkslieder       Strophen zu deutschen Liedern aus der Sammlung in folk-songs/ (texts.txt dort)
  Kirchenlieder     Lieder, die Bach nicht gesetzt hat (hymns/texts.txt), und die ersten Strophen unter den Noten in
                    hymns/songs/, wo es keine weiteren gibt
  Choräle Bachs     die Texte unter den Noten seiner Sätze, soweit das Verzeichnis der Choräle sie nennt; je
                    Fermate ein Vers

Ein Text steht nur einmal darin, auch wenn Bach ihn mehrmals gesetzt hat: Maßgeblich ist der erste Vers. Beginnt eine
Strophe anders, als der Choral heißt, trägt sie ihren ersten Vers als Titel (auf die Melodie „Herzlich tut mich
verlangen“ singt man bei Bach mehrere Texte). Druckfehler der Datenquelle in Bachs Texten sind hier berichtigt
(MISPRINTS), die alte Rechtschreibung bleibt.

Zu den Schubertliedern nennt die Lesart den Modus. Wer unter den Noten eines Satzes von Bach oder einer Melodie steht,
hat statt einer Lesart die Zeile 'Tonart:' mit deren Modus, die Volkslieder haben keine.
Ob sich die erste Strophe für einen Choral eignet, sagt text_plan.unsuitable.
"""

import collections
import dataclasses
import difflib
import functools
import re
from pathlib import Path

import config as C
from data_prep import load_chorale_index
from harmony import key_name
from melody_input import MelodyError, melody_source, parse_token_text
from melody_notes import corpus, line_bounds, read_tune
from melody_plan import sung_order
from poem_readings import read_readings, reading_lines
from syllables import letters, read_verse
from text_plan import SYLLABLES, read_poems, syllable_count, text_book, unsuitable

GROUPS = ('Schubertlieder', 'Volkslieder', 'Kirchenlieder', 'Choräle Bachs')
POEMS = Path('examples/gedichte')
SCHUBERT = {'winterreise.txt': 'Winterreise', 'schoene-muellerin.txt': 'Die schöne Müllerin',
            'erlkoenig.txt': 'Johann Wolfgang Goethe'}
CYCLES = 'Winterreise', 'Die schöne Müllerin'     # Gedichte von Wilhelm Müller
MISPRINTS = dict(pair.split('=') for pair in (
    "al ler=aller|alermeist=allermeist|beHüt't=behüt't|beSchüttet=beschüttet|beswang=bezwang|bevahret=bewahret|"
    "Bewissen=Gewissen|bieden=beiden|Bring'=bring'|But=Gut|cem=dem|Chritum=Christum|Chritus=Christus|dei ne=deine|"
    "diener=deiner|do=du|elei son=eleison|er säufen=ersäufen|etleben=erleben|Evigkeit=Ewigkeit|fich=mich|genub=genug|"
    "gotlose=gottlose|gutte=gute|hälten=hätten|Herlichkeit=Herrlichkeit|Herrren=Herren|Herzzensgrund=Herzensgrund|"
    "hjeer=Heer|Ihr'Keiner=ihr' keiner|jeztund=jetztund|jeztz=jetzt|lasssen=lassen|lieKinderlein=lieben Kinderlein|"
    "lobben=loben|Mari en=Marien|rhäten=thäten|riechem=reichem|Scheinbarliche=scheinbarliche|"
    "schein barliche=scheinbarliche|Scheiden=scheiden|Schier=schier|se tzen=setzen|Seelle=Seele|sienes=seines|"
    "sol che=solche|Stade=Stadt|Theuren=theuren|Traurig=traurig|usserm=unserm|Veilleicht=Vielleicht|"
    "verlanben=verlangen|versorgedich=versorge dich|widenstreben=widerstreben|zuerlösen=zu erlösen").split('|'))
MISPRINT = re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, MISPRINTS))})(?!\w)")
HEADED = re.compile(r'(?:^# *([^;\n]*).*\n)?^Titel: *(.*)$', re.M)      # die Kommentarzeile über einem Titel


@dataclasses.dataclass(frozen=True)
class Song:
    group: str              # GROUPS
    title: str
    source: str             # Verfasser, Sammlung oder BWV-Nummer
    stanzas: tuple          # je Strophe ihre Verse
    lines: tuple = ()       # die Zeilen seiner Lesart (poem_readings.py) oder nur die mit dem Modus (mode_line)

    @functools.cached_property
    def reading(self):
        """poem_readings.PoemReading; None, wenn es keine gibt."""
        return read_readings('\n'.join((f'Titel: {self.title}', *self.lines)))[letters(self.title)] if self.lines \
            else None

    @functools.cached_property
    def words(self):
        """Die erste Strophe, je Vers ihre Wörter (syllables.Word), mit den Betonungen der Lesart."""
        stanzas = self.reading.stressed(self.stanzas) if self.reading else self.stanzas
        return [read_verse(verse) for verse in stanzas[0]]

    @functools.cached_property
    def scheme(self):
        """Das Strophenmaß der ersten Strophe: '8.7.8.7'."""
        return '.'.join(str(syllable_count(words)) for words in self.words)

    @functools.cached_property
    def reasons(self):
        """Weshalb sich die erste Strophe nicht für einen Choral eignet; leer, wenn sie sich eignet."""
        return unsuitable(self.words, text_book())

    @property
    def credit(self):
        """Von wem der Text ist, wie es auf einem Liedblatt steht."""
        return f"Wilhelm Müller, {self.source}" if self.source in CYCLES else \
            f"nach {self.source}" if self.source.startswith('BWV') else self.source

    @property
    def mode(self):
        """Der Modus aus der Lesart (harmony.MODES); None, wenn sie keinen nennt."""
        return self.reading.mode if self.reading else None

    @property
    def text(self):
        """Titel, Lesart und Strophen, wie compose.py und das Textfeld der Oberfläche sie lesen."""
        return '\n\n'.join(('\n'.join((f'Titel: {self.title}', *self.lines)), *map('\n'.join, self.stanzas)))


# ====== SAMMLUNGEN ======

def poem_file(group, path, source=None):
    """Die Gedichte einer Datei (text_plan.read_poems) mit ihren Lesarten. source: woher sie sind; ohne Angabe sagt es
    der Kommentar über dem Titel, bis zum ersten Strichpunkt."""
    text = path.read_text(encoding='utf-8')
    comments = {title.strip(): comment.strip() for comment, title in HEADED.findall(text)}
    return [Song(group, title, source or comments[title], stanzas, tuple(reading_lines(path, title)))
            for title, stanzas in read_poems(text)]


def mode_name(mode):
    """'phrygian' -> 'Phrygisch', wie eine Lesart es schreibt."""
    return key_name(0, mode).split('-')[1].capitalize()


def mode_line(mode):
    """Die Zeile einer Lesart mit dem Modus einer Melodie, als einzige."""
    return (f"Tonart: {mode_name(mode)}",)


def rows_below(rows, tune):
    """Der Text unter einer Melodie: je Strophe und gesungener Zeile ihre Wörter, eines je Ton. rows: wie in
    melody_input.Melody; hat die Melodie einen wiederholten Teil, gehört jede zweite Zeile zu dessen zweitem Durchgang.
    Was dort fehlt, steht wie im ersten."""
    bounds = line_bounds(tune.slots)
    spans = tuple((tune.slots[first].line, tune.slots[last].line) for first, last in tune.repeats)
    order, passes = sung_order(Lines(bounds, spans)), 2 if spans else 1
    out = []
    for number in range(0, len(rows), passes):
        cut = [[row.split()[first:last + 1] for first, last in bounds] for row in rows[number:number + passes]]
        seen, lines = collections.Counter(), []
        for line in order:
            sung = cut[min(seen[line], len(cut) - 1)][line]
            lines.append(sung if set(sung) - {'_'} else cut[0][line])
            seen[line] += 1
        out.append(lines)
    return out


def verses_below(rows, tune):
    """Dasselbe als Strophen, je Zeile der Melodie ein Vers."""
    return tuple(tuple(filter(None, map(verse_of, lines))) for lines in rows_below(rows, tune))


@dataclasses.dataclass(frozen=True)
class Lines:
    """Was melody_plan.sung_order von einer Form braucht."""
    lines: list
    repeats: tuple


def verse_of(tokens):
    """['Aus', 'mei-', 'nes', '_'] -> 'Aus meines', ohne die Nummer einer Strophe davor."""
    text = ''.join(token.removesuffix('-') + ('' if token.endswith('-') else ' ') for token in tokens if token != '_')
    text = re.sub(r'^\d+\.\s*', '', text.replace('_', ' ')).strip()
    return MISPRINT.sub(lambda found: MISPRINTS[found[0]], text)


def first_verse(stanza):
    return stanza[0].strip(' ,;:.!?')


def by_title(found):
    return sorted(found, key=lambda song: letters(song.title).translate(str.maketrans('äöüß', 'aous')))


def hymns():
    """Kirchenlieder, die Bach nicht gesetzt hat."""
    root = Path(C.HYMN_DIR)
    out = {letters(song.title): song for song in poem_file('Kirchenlieder', root / 'texts.txt')}
    for path in sorted((root / 'songs').glob('*.txt')):
        melody = parse_token_text(path.read_text(encoding='utf-8'))
        own, mode = letters(melody.title), mode_line(melody.key[1])
        if own in out:
            out[own] = dataclasses.replace(out[own], lines=mode)
        elif melody.text:
            stanzas = verses_below(melody.text, read_tune(melody_source(melody), melody.repeats))
            out[own] = Song('Kirchenlieder', melody.title, melody.author.split('Text: ')[-1], stanzas, mode)
    return by_title(out.values())


def chorale_texts():
    """Die Texte in Bachs Sätzen. Von mehreren mit demselben Anfang bleibt der mit den meisten Strophen, aber keiner, in
    dem ein Vers fehlt, weil die Fermate fehlt."""
    index, found = load_chorale_index(), collections.defaultdict(list)
    for tune, entry in zip(corpus().tunes, index['chorales'] if index else ()):
        stanzas = verses_below(entry['text'], tune) if 'text' in entry else ()
        if stanzas:
            begin, title = letters(first_verse(stanzas[0])), letters(entry['title'])
            name = entry['title'] if begin.startswith(title) or title.startswith(begin) else first_verse(stanzas[0])
            found[letters(name)].append(Song('Choräle Bachs', name, f"BWV {entry['bwv']}", stanzas,
                                             mode_line(tune.mode)))
    return by_title(max(same, key=lambda song: (max(map(syllable_count, song.words)) <= SYLLABLES[1],
                                                len(song.stanzas))) for same in found.values())


@functools.lru_cache(1)
def songs():
    """Alle Texte, nach GROUPS geordnet."""
    return tuple([song for name, source in SCHUBERT.items() for song in poem_file(GROUPS[0], POEMS / name, source)]
                 + poem_file(GROUPS[1], Path(C.FOLK_SONG_DIR) / 'texts.txt') + hymns() + chorale_texts())


# ====== SUCHE ======

def matching(words):
    """Die Texte, in deren Sammlung, Titel, Herkunft oder erstem Vers alle Wörter vorkommen."""
    return [song for song in songs()
            if all(word in f'{song.group} {song.title} {song.stanzas[0][0]} {song.source}'.lower().replace('’', "'")
                   for word in words.lower().replace('’', "'").split())]


def find(title):
    """Der Text mit diesem Titel; Groß- und Kleinschreibung und Satzzeichen sind gleichgültig."""
    found = next((song for song in songs() if letters(song.title) == letters(title)), None)
    if found is None:
        near = difflib.get_close_matches(title, [song.title for song in songs()], 3, 0.5)
        raise MelodyError(f"Einen Text „{title}“ gibt es im Projekt nicht. "
                          + (f"Gemeint ist vielleicht {' oder '.join(f'„{name}“' for name in near)}. " if near else '')
                          + "--texts zeigt alle, --text liest eine eigene Datei.")
    return found


def listing(words=''):
    """Die Texte zu Wörtern (matching, ohne Wörter alle) in Zeilen für die Kommandozeile. Ein Minus steht vor denen, die
    sich nicht eignen."""
    found, out = matching(words), []
    for group in GROUPS:
        own = [song for song in found if song.group == group]
        if own:
            suited = sum(not song.reasons for song in own)
            out += ['', f"{group}: {len(own)} Text{'' if len(own) == 1 else 'e'}, {suited} geeignet"]
            out += [f"{'-' if song.reasons else ' '} {song.title:<52} {song.scheme:<23} {len(song.stanzas):>2} Str.  "
                    + ', '.join([song.source, *([mode_name(song.mode)] if song.mode else [])]) for song in own]
    return out[1:] or ["Kein Text im Projekt passt dazu."]
