"""Lesarten: was zu einem Gedicht sagt, wer es vertonen will.

Eine Lesart ist keine Regel, sondern eine Angabe zum Text wie die Betonung. Sie steht in einer eigenen Datei neben den
Gedichten, zu winterreise.txt in winterreise.lesarten (beside), und jeder kann sie ändern. Was ihre Zeilen bedeuten,
steht am Anfang von examples/gedichte/winterreise.lesarten. Das Programm nimmt daraus:

  Tonart             den Modus, wenn keine Tonart verlangt ist
  Betonung           Verse in der Schreibweise von Hand (syllables.py), die an die Stelle der geschriebenen treten
  Schlüsselwörter    Wörter, die den höchsten oder den längsten Ton ihrer Zeile tragen oder auf der Eins stehen sollen
  Bögen              davon nur „steigend bis …“: ein Wort, das den höchsten Ton mehrerer Zeilen tragen soll

Alles andere darin ist für den Leser. Ohne Datei, ohne einen Eintrag zum Gedicht und wo eine Zeile fehlt, läuft alles
wie ohne Lesart. Dieselben Zeilen dürfen auch zwischen dem Titel und den Versen stehen (apart), so im Textfeld der
Oberfläche; sie gehen denen aus der Datei vor.
"""

import dataclasses
import re
from pathlib import Path

from melody_input import MODE_ALIASES, MelodyError
from syllables import UNDERTIE, letters, plain

SUFFIX = '.lesarten'
FIELDS = ('Titel', 'Lage', 'Tonart', 'Schlüsselwörter', 'Bögen', 'Betonung')
ROW = re.compile(rf"\s*({'|'.join(FIELDS[1:])}):")
KEYWORD = re.compile(r'\s*([^(),]+?)\s*\(([\d,\s]+)\)\s*(?:,|$)')
ARC = re.compile(r'\s*(\d+)(?:\s*-\s*(\d+))?\s*(.*?)\s*$')
PEAK = re.compile(r'steigend bis [„“"»]?([^„“”"»«]+?)[“”"«]?$')


@dataclasses.dataclass(frozen=True)
class PoemReading:
    title: str
    situation: str = ''
    mode: str = None        # harmony.MODES
    keywords: tuple = ()    # je Stelle (Nummer des Verses, Wort), die Verse ab 1 gezählt
    arcs: tuple = ()        # je Bogen (erster Vers, letzter Vers, Wort mit dem höchsten Ton oder None)
    verses: tuple = ()      # Verse in der Schreibweise von Hand

    def stressed(self, stanzas):
        """Die Strophen mit den Versen aus der Lesart statt der geschriebenen, wo die Buchstaben gleich sind. Ein Vers, in
        dem schon jemand Betonungen festgelegt hat, bleibt."""
        own = {letters(plain(verse)): verse for verse in self.verses}
        return tuple(tuple(own.get(letters(verse), verse) if plain(verse) == verse else verse for verse in stanza)
                     for stanza in stanzas)

    def wishes(self, verses):
        """Was von der Melodie zu einer Strophe verlangt ist, als Wish. verses: ihre Verse als Wörter
        (syllables.read_verse). Angaben zu Versen, die sie nicht hat, gehören zu einer Doppelstrophe und fehlen."""
        out = [Wish(verse - 1, verse - 1, places(verses, verse, verse, word), word)
               for verse, word in self.keywords if verse <= len(verses)]
        return tuple(out + [Wish(first - 1, last - 1, places(verses, first, last, word), word, arc=True)
                            for first, last, word in self.arcs if word and last <= len(verses)])


@dataclasses.dataclass(frozen=True)
class Wish:
    """Ein Wort, das etwas tragen soll: als Schlüsselwort den höchsten oder den längsten Ton seiner Zeile oder die Eins,
    in einem Bogen (arc) den höchsten Ton aller seiner Verse."""
    first: int              # die Verse, um die es geht, ab 0
    last: int
    places: tuple           # wo das Wort steht: (Vers, Nummer der Silbe darin) seiner betonten Silbe
    word: str
    arc: bool = False


def places(verses, first, last, word):
    """Wo ein Wort in den Versen `first` bis `last` (ab 1) steht: je Fundstelle (Vers ab 0, Nummer seiner betonten
    Silbe im Vers)."""
    out = []
    for number in range(first - 1, last):
        syllable = 0
        for found in verses[number]:
            if letters(word) in map(letters, ''.join(found.syllables).split(UNDERTIE)):
                out.append((number, syllable + (found.marks.index(2) if 2 in found.marks else 0)))
            syllable += len(found.syllables)
    if not out:
        where = f"Vers {first}" if first == last else f"den Versen {first} bis {last}"
        raise MelodyError(f"Die Lesart nennt „{word}“, aber in {where} steht das Wort nicht.")
    return tuple(out)


# ====== DATEIEN ======

def read_keywords(text):
    found, end = [], 0
    for match in KEYWORD.finditer(text):
        if match.start() != end:
            break
        end = match.end()
        found += [(int(verse), match[1]) for verse in re.findall(r'\d+', match[2])]
    if end != len(text) or any(verse < 1 for verse, _ in found):
        raise MelodyError(f"In den Schlüsselwörtern ist „{text[end:].strip() or text}“ nicht lesbar; erwartet wird "
                          f"etwa: Mai (3), Schnee (2, 8).")
    return tuple(sorted(found))


def read_arcs(text):
    out = []
    for part in text.split(','):
        match = ARC.match(part)
        first, last = (int(match[1]), int(match[2] or match[1])) if match else (0, 0)
        if not 1 <= first <= last:
            raise MelodyError(f"In den Bögen ist „{part.strip()}“ nicht lesbar; erwartet wird etwa: 1-2, 3-4 steigend "
                              f"bis „Mai“.")
        peak = PEAK.search(match[3])
        out.append((first, last, peak and peak[1].strip()))
    return tuple(out)


def read_mode(text):
    mode = MODE_ALIASES.get(text.lower())
    if mode is None:
        raise MelodyError(f"„{text}“ ist kein Modus einer Lesart. Es gibt Dur, Moll, Dorisch, Phrygisch und "
                          f"Mixolydisch.")
    return mode


def joined_rows(text):
    """Die Zeilen einer Datei mit Lesarten: Eine eingerückte setzt die vorige fort, '#' beginnt einen Kommentar."""
    rows = []
    for line in text.splitlines():
        if not line.strip() or line.startswith('#'):
            continue
        if line[0].isspace() and rows:
            rows[-1] = f"{rows[-1]} {line.strip()}"
        else:
            rows.append(line.strip())
    return rows


def read_readings(text):
    """Der Inhalt einer Datei mit Lesarten -> {Buchstaben des Titels: PoemReading}."""
    entries = []
    for row in joined_rows(text):
        name, colon, value = row.partition(':')
        if not colon or name not in FIELDS:
            raise MelodyError(f"„{row}“ ist keine Zeile einer Lesart. Es gibt {', '.join(FIELDS)}, je mit "
                              f"Doppelpunkt.")
        if name == 'Titel':
            entries.append({'title': value.strip()})
            continue
        if not entries:
            raise MelodyError("Eine Lesart beginnt mit einer Zeile 'Titel:'.")
        entry, value = entries[-1], value.strip()
        if name == 'Lage':
            entry['situation'] = value
        elif name == 'Tonart' and value:
            entry['mode'] = read_mode(value)
        elif name == 'Schlüsselwörter' and value:
            entry['keywords'] = read_keywords(value)
        elif name == 'Bögen' and value:
            entry['arcs'] = read_arcs(value)
        elif name == 'Betonung' and value:
            entry['verses'] = (*entry.get('verses', ()), value)
    return {letters(entry['title']): PoemReading(**entry) for entry in entries}


def reading_rows(rows):
    """Die Nummern der Zeilen eines Textes, die zu einer Lesart gehören, mit den eingerückten, die sie fortsetzen."""
    out = []
    for number, row in enumerate(rows):
        if ROW.match(row) or (out and out[-1] == number - 1 and row.strip() and row[0].isspace()):
            out.append(number)
    return out


def apart(text):
    """Ein Text mit Gedichten -> (der Text ohne die Zeilen einer Lesart, {Buchstaben des Titels: PoemReading}); ohne
    Titel ist der Schlüssel leer."""
    rows = text.split('\n')
    inside, title, found = set(reading_rows(rows)), '', []
    for number, row in enumerate(rows):
        if row.strip().startswith('Titel:'):
            title = row.strip().removeprefix('Titel:').strip()
        elif number in inside:
            if not found or found[-1][0] != title:
                found.append((title, [f"Titel: {title}"]))
            found[-1][1].append(row.strip() if ROW.match(row) else row)
    return ('\n'.join('' if number in inside else row for number, row in enumerate(rows)),
            read_readings('\n'.join(row for _, part in found for row in part)))


def beside(path):
    """Die Datei mit den Lesarten zu einer Datei mit Gedichten."""
    return Path(path).with_suffix(SUFFIX)


def reading_lines(path, title):
    """Die Zeilen der Lesart eines Gedichts aus der Datei neben `path`, wie sie zwischen Titel und Versen stehen dürfen."""
    path, out, own = beside(path), [], False
    for row in joined_rows(path.read_text(encoding='utf-8')) if path.exists() else ():
        if row.startswith('Titel:'):
            own = letters(row.removeprefix('Titel:')) == letters(title)
        elif own:
            out.append(row)
    return out


def reading_of(path, title):
    """Die Lesart eines Gedichts aus der Datei neben `path`; None, wenn es keine gibt."""
    path = beside(path)
    if not title or not path.exists():
        return None
    return read_readings(path.read_text(encoding='utf-8')).get(letters(title))
