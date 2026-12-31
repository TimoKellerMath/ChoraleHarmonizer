"""Ein Liedblatt: eine Melodie, darunter alle Strophen, die auf sie passen, als PDF, LilyPond und MusicXML.

    python song_sheet.py output/erfundene-melodien/lied.txt             das Gedicht liegt im Projekt,
    python song_sheet.py lied.txt --poem "Der Mond ist aufgegangen"     wird genannt (compose.py --texts zeigt alle)
    python song_sheet.py lied.txt --text gedicht.txt                    oder steht in einer eigenen Datei

Ohne Angabe sucht das Programm unter den Texten im Projekt (text_library.py) das Gedicht, aus dem die Strophe unter den
Noten ist. Findet es keines, steht auf dem Blatt nur diese Strophe.

Sie bleibt, wie sie ist, und an ihr ist abzulesen, welche Töne eine Silbe tragen und welcher Vers auf welche Zeile der
Melodie kommt: Zwei Verse können auf einer Zeile stehen, und wiederholt die Melodie einen Vers, dann in jeder Strophe.
Steht noch nichts unter den Noten, gehört zu jeder Zeile ein Vers. Ein Kehrvers, den das Gedicht nur in der ersten
Strophe hat, gehört zu allen (text_plan.with_refrain).

Eine andere Strophe passt, wenn ihre Verse ebenso viele Silben haben und nicht zu viele ihrer Betonungen gegen den Takt
liegen, höchstens MOST_PER_VERSE je Vers. Es zählen nur Stellen, an denen die Strophe unter den Noten richtig liegt: Was
bei ihr gegen den Takt steht, gehört zur Melodie. --all setzt auch Strophen mit mehr davon unter die Noten; die übrigen
stehen als Text unter der Melodie. Geschrieben wird neben die Melodie oder nach --output-dir, ohne --overwrite nur, was
es noch nicht gibt.
"""

import argparse
import dataclasses
import difflib
import itertools
import re
import sys
from pathlib import Path

from compose import read_text, write_once
from melody_input import MelodyError, MelodyOptions, melody_source, read_melody
from melody_notes import line_bounds, read_tune
from melody_plan import rhythm, sung_order, tune_form
from notation import lilypond_sheet, read_chorale, render_pdf, to_music21
from syllables import letters, plain, read_verse
from text_library import find, first_verse, rows_below, songs, verse_of
from text_plan import (MOST_PER_VERSE, clashes, folded, line_with, named, syllable_count, text_book, tokens_on, unlike,
                       with_refrain)

CLOSE = 0.7         # So weit gleichen sich zwei Fassungen desselben Texts mindestens (resemblance)
NUMBER = re.compile(r'^\d+\._')     # die Nummer einer Strophe vor ihrem ersten Wort


@dataclasses.dataclass(frozen=True)
class Poem:
    stanzas: tuple          # je Strophe ihre Verse
    reading: object = None  # poem_readings.PoemReading
    source: str = None      # von wem es ist


@dataclasses.dataclass(frozen=True)
class Stanza:
    """Eine Strophe auf dem Liedblatt."""
    number: str             # '3'; reicht die Melodie über zwei Strophen des Gedichts, '3–4'
    verses: tuple
    rows: tuple = ()        # ihre Textzeilen unter den Noten: ein Wort je Ton, je Durchgang eine
    reason: str = None      # weshalb sie dort nicht steht


# ====== WELCHES GEDICHT ======

def resemblance(text, other):
    """Wie weit sich zwei Texte gleichen, von 0 bis 1; Satzzeichen, Trennung und Großschreibung zählen nicht."""
    return difflib.SequenceMatcher(None, letters(text), letters(other), False).ratio()


def arranged(stanzas):
    """Ein Gedicht, wie es auf einer Melodie stehen kann, als [(Nummer, Verse)]: Strophe für Strophe oder je zwei auf
    einmal, jede mit dem Kehrvers (text_plan.with_refrain)."""
    single = [(str(number), stanza) for number, stanza in enumerate(with_refrain(stanzas), 1)]
    pairs = [(f'{a}–{b}', first + second) for (a, first), (b, second) in zip(single[::2], single[1::2])]
    return [single] + ([pairs + single[2 * len(pairs):]] if pairs else [])


def standing(poem, under):
    """(Strophen wie von arranged, welche davon jede unter den Noten ist); None, wenn dort etwas anderes als dieses
    Gedicht steht. under: Underlay. Je zwei sind es nur, wenn es auch so viele Silben sind; sonst hielte das Programm
    eine Strophe dafür, in der die Melodie Verse wiederholt."""
    single, *pairs = arranged(poem.stanzas)
    for option in (*pairs, single):
        texts = [''.join(map(plain, verses)) for _, verses in option]
        best = [max((resemblance(own, text), -number) for number, text in enumerate(texts)) for own in under.below]
        if best and min(best)[0] >= CLOSE:
            name, verses = option[-best[0][1]]
            if option is single or '–' in name and sum(map(sum, under.marks)) == sum(
                    syllable_count(read_verse(verse)) for verse in verses):
                return option, [-number for _, number in best]
    return None


def poem_below(under, poems):
    """Das erste Gedicht (Poem), das unter den Noten steht (Underlay); None, wenn es keines ist."""
    return next((poem for poem in poems if standing(poem, under)), None)


def poems_here():
    """Die Texte im Projekt als Poem."""
    return [Poem(song.stanzas, song.reading, song.credit) for song in songs()]


# ====== STROPHEN AUF EINER MELODIE ======

class Underlay:
    """Wie Text unter einer Melodie liegt (melody_input.Melody)."""

    def __init__(self, melody):
        if not melody.onsets():
            raise MelodyError("Die Melodie enthält keinen Ton.")
        if melody.key is None:
            raise MelodyError("Es fehlt die Tonart: --key, etwa G:minor.")
        tune = read_tune(melody_source(melody), melody.repeats)
        self.form = tune_form(tune)
        self.order = sung_order(self.form)
        self.rhythms = [rhythm(tune.slots[first:last + 1]) for first, last in line_bounds(tune.slots)]
        passes, below = 2 if self.form.repeats else 1, rows_below(melody.text, tune)
        self.rows = [tuple(melody.text[number:number + passes]) for number in range(0, len(melody.text), passes)]
        self.lines = [[verse_of(tokens) for tokens in stanza] for stanza in below]
        # Je gesungener Zeile, welche ihrer Töne in der ersten Strophe eine Silbe tragen; None ohne Text
        self.marks = [tuple(token != '_' for token in tokens + ['_'] * (len(self.rhythms[line]) - len(tokens)))
                      for line, tokens in zip(self.order, below[0])] if below else None

    @property
    def below(self):
        """Die Strophen unter den Noten, jede als ein Text."""
        return [' '.join(lines) for lines in self.lines]

    def spans(self, words, stands):
        """Welche Silben einer Strophe auf jeder gesungenen Zeile stehen, als (erste, nach der letzten); None, wenn das
        nicht zu erkennen ist. words: ihre Verse als syllables.Word; stands: Ist es die erste unter den Noten?"""
        counts, sung = [syllable_count(verse) for verse in words], [sum(marks) for marks in self.marks or ()]
        verses = list(itertools.pairwise(itertools.accumulate(counts, initial=0)))
        if stands and all(self.lines[0]) and (found := self._spans_read(words, verses)):
            return found
        if sum(sung) == sum(counts):
            return list(itertools.pairwise(itertools.accumulate(sung, initial=0)))
        return verses if len(verses) == len(self.order) else None

    def _spans_read(self, words, verses):
        """Dasselbe, abgelesen an den Buchstaben. Wo sie nicht übereinstimmen, gilt der ähnlichste Vers."""
        parts = [letters(part) for verse in words for word in verse for part in word.syllables]
        starts = {at: number for number, at in enumerate(itertools.accumulate(map(len, parts), initial=0))}
        text, at, out = ''.join(parts), 0, []
        for line in map(letters, self.lines[0]):
            begin = at if text.startswith(line, at) else text.find(line)
            if begin in starts and begin + len(line) in starts:
                out.append((starts[begin], starts[begin + len(line)]))
            else:
                ratio, number = max((resemblance(line, ''.join(parts[first:stop])), -number)
                                    for number, (first, stop) in enumerate(verses))
                if ratio < CLOSE:
                    return None
                out.append(verses[-number])
            at = len(''.join(parts[:out[-1][1]]))
        return out

    def sung_lines(self, spans):
        """Die gesungenen Zeilen (text_plan.SungLine) mit so vielen Silben, wie auf jeder stehen sollen."""
        marks = self.marks or [()] * len(self.order)
        return [line_with(text_book(), self.form.meter, self.rhythms[line], stop - first, own if any(own) else None)
                for line, (first, stop), own in zip(self.order, spans, marks)]


class Placed:
    """Eine Strophe auf den gesungenen Zeilen einer Melodie."""

    def __init__(self, words, spans, lines):
        """words: ihre Verse als syllables.Word; spans, lines: wie von Underlay"""
        self.words, self.lines = words, lines
        numbers = [(verse, word) for verse, own in enumerate(words) for word in range(len(own))]
        starts = list(itertools.accumulate((len(words[verse][word].syllables) for verse, word in numbers), initial=0))
        # Je Zeile ihre Wörter als (Vers, Wort); None, wenn eine Zeile mitten in einem Wort beginnt oder endet
        self.places = None if any(at not in starts for span in spans for at in span) else \
            [numbers[starts.index(first):starts.index(stop)] for first, stop in spans]

    def sung(self, line):
        """Die Wörter einer Zeile."""
        return [self.words[verse][word] for verse, word in self.places[line]]

    def clashes(self):
        """{(Zeile, Stelle): (Vers, Wort)} der Betonungen, die verkehrt liegen (text_plan.clashes)."""
        return {(number, *at): self.places[number][word] for number, line in enumerate(self.lines)
                for word, *at in clashes(self.sung(number), line.places)}

    def objection(self, usual, every=False):
        """Weshalb die Strophe nicht passt, oder None. usual: Stellen, an denen auch die unter den Noten gegen den Takt
        steht; every: Betonungen sind gleichgültig."""
        if self.places is None:
            return "Eine Zeile der Melodie endet mitten in einem Wort"
        for number, line in enumerate(self.lines):
            if sum(line.sung) != (count := syllable_count(self.sung(number))):
                return f"Zeile {number + 1} der Melodie trägt {sum(line.sung)} statt {count} Silben"
        wrong = [word for at, word in self.clashes().items() if at not in usual]
        return f"{len(wrong)} Betonungen lägen verkehrt: {named(self.words, wrong)}" \
            if len(wrong) > MOST_PER_VERSE * len(self.words) and not every else None

    def rows(self, order):
        """Ihre Textzeilen unter den Noten."""
        return tuple(folded(order, [tokens_on(self.sung(number), line.sung) for number, line in enumerate(self.lines)]))


def sheet_stanzas(melody, poem=None, every=False):
    """Die Strophen des Liedblatts (Stanza) nach ihrer Nummer. poem: das Gedicht (Poem); ohne es nur, was unter den Noten
    steht. Ist das etwas anderes, tritt das Gedicht an seine Stelle. every: auch Strophen, deren Betonungen zu oft
    verkehrt liegen. MelodyError, wenn keine passt."""
    under = Underlay(melody)
    if poem is None:
        if not under.rows:
            raise MelodyError("Unter den Noten steht kein Text, und ein Gedicht ist nicht angegeben.")
        return [Stanza(str(number), tuple(filter(None, lines)), rows)
                for number, (lines, rows) in enumerate(zip(under.lines, under.rows), 1)]
    options = arranged(poem.stanzas)
    stanzas, own = standing(poem, under) or (
        next((option for option in options if len(option[0][1]) == len(under.order)), options[0]), [])
    texts = [verses for _, verses in stanzas]
    words = [[read_verse(verse) for verse in verses] for verses in
             (poem.reading.stressed(texts) if poem.reading else texts)]
    model = words[own[0] if own else 0]
    spans, scheme = under.spans(model, bool(own)), tuple(syllable_count(verse) for verse in model)
    lines = under.sung_lines(spans) if spans else ()
    usual, out = Placed(model, spans, lines).clashes() if own and spans else (), []
    for number, (name, verses) in enumerate(stanzas):
        rows, reason = under.rows[own.index(number)] if number in own else (), None
        if not rows:
            reason = unlike(words[number], scheme)
            if not reason and not spans:
                reason = "Wie sich ihre Verse auf die Zeilen der Melodie verteilen, ist nicht zu erkennen"
        if not (rows or reason):
            placed = Placed(words[number], spans, lines)
            reason = placed.objection(usual, every)
            rows = () if reason else placed.rows(under.order)
        out.append(Stanza(name, tuple(map(plain, verses)), rows, reason))
    if not any(stanza.rows for stanza in out):
        raise MelodyError("Keine Strophe passt auf die Melodie. " + ' '.join(
            f"Strophe {stanza.number}: {stanza.reason}." for stanza in out[:3]))
    return out


# ====== AUSGABE ======

def credits_of(melody, poem=None):
    """(Text: …, Melodie: …), soweit bekannt."""
    tune_by, _, text_by = (melody.author or '').partition('Text: ')
    tune_by, text_by = tune_by.strip(' ,;'), text_by or (poem.source if poem else None)
    return f"Text: {text_by}" if text_by else None, f"Melodie: {tune_by}" if tune_by else None


def write_sheet(melody, stanzas, stem, poem=None, overwrite=False):
    """Schreibt <stem>.ly, .mxl und, wenn LilyPond da ist, .pdf. Returns: die geschriebenen Dateien; None, wenn eine
    davon mit anderem Inhalt schon da ist."""
    sung = [stanza for stanza in stanzas if stanza.rows]
    rows = [(stanza.number if not number and len(stanzas) > 1 else None, NUMBER.sub('', row))
            for stanza in sung for number, row in enumerate(stanza.rows)]
    chorale = read_chorale(melody_source(melody), [], [row for _, row in rows], melody.repeats)
    text_by, tune_by = credits_of(melody, poem)
    path, title = Path(f'{stem}.ly'), melody.title or first_verse(sung[0].verses)
    text = lilypond_sheet(chorale, [number for number, _ in rows], title, tune_by, text_by,
                          [(stanza.number, stanza.verses) for stanza in stanzas if not stanza.rows])
    if not write_once(path, text, overwrite):
        return None
    for (number, _), row in zip(rows, chorale['lyrics']):
        if number:
            place = next(place for place, token in enumerate(row) if token != '_')
            row[place] = f'{number}._{row[place]}'
    score = to_music21(chorale, title, composer=tune_by, annotations=True)
    if text_by:
        score.metadata.lyricist = text_by
    score.write('musicxml', fp=f'{stem}.mxl')
    return [file for file in (render_pdf(path), path, Path(f'{stem}.mxl')) if file]


def report(stanzas):
    """Welche Strophen unter den Noten stehen, in Zeilen."""
    sung = [stanza.number for stanza in stanzas if stanza.rows]
    if len(stanzas) == 1:
        return ["auf dem Blatt steht eine Strophe"]
    return [f"unter den Noten steh{'en' if len(sung) > 1 else 't'} {len(sung)} von {len(stanzas)} Strophen"] + [
        f"Strophe {stanza.number} steht als Text darunter: {stanza.reason}" for stanza in stanzas if stanza.reason]


def main(argv=None):
    parser = argparse.ArgumentParser(description="Setzt eine Melodie mit allen Strophen, die auf sie passen")
    parser.add_argument('melody', help="Melodie, wie sie melody_input.py liest (.txt, .musicxml, .mxl)")
    parser.add_argument('--poem', metavar='TITEL', help="ein Text, der im Projekt liegt (compose.py --texts); mit --text "
                                                        "eines der Gedichte der Datei")
    parser.add_argument('--text', metavar='DATEI', help="Gedicht aus einer Textdatei: ein Vers je Zeile, Leerzeilen "
                                                        "zwischen den Strophen")
    parser.add_argument('--all', action='store_true', help="auch Strophen unter die Noten setzen, deren Betonungen zu oft "
                                                           "verkehrt liegen; so viele Silben wie nötig müssen sie haben")
    parser.add_argument('--key', help="Tonart, wenn die Datei keine nennt, etwa G:minor")
    parser.add_argument('--output-dir', metavar='VERZEICHNIS', help="Zielverzeichnis (Standard: neben der Melodie)")
    parser.add_argument('--overwrite', action='store_true', help="ein vorhandenes Blatt mit anderem Inhalt ersetzen")
    args = parser.parse_args(argv)
    path = Path(args.melody)
    try:
        melody = read_melody(path, MelodyOptions(key=args.key))
        if melody.title == path.stem:       # Ohne Titel gilt sonst der Dateiname
            melody.title = None
        if args.poem or args.text:
            (title, stanzas), reading = read_text(args.text, args.poem)
            poem = Poem(stanzas, reading, None if args.text else find(title).credit)
        else:
            poem = poem_below(Underlay(melody), poems_here()) if melody.text else None
        stanzas = sheet_stanzas(melody, poem, args.all)
    except (MelodyError, FileNotFoundError) as error:
        sys.exit(str(error))
    stem = Path(args.output_dir or path.parent) / f'{path.stem}-liedblatt'
    written = write_sheet(melody, stanzas, stem, poem, args.overwrite)
    if written is None:
        sys.exit(f"{stem}.ly gibt es schon, mit anderem Inhalt. --overwrite ersetzt das Blatt, --output-dir nennt ein "
                 f"anderes Verzeichnis.")
    print(*written, sep='\n')
    print('\n'.join(f"  {line}" for line in report(stanzas)))


if __name__ == '__main__':
    main()
