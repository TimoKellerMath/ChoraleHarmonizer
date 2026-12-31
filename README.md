# ChoraleHarmonizer

Four-part chorale harmonization in the style of J. S. Bach: given a soprano
melody, the system writes alto, tenor and bass. A small sequence-to-sequence
transformer, trained from scratch on Bach's chorales from the music21
corpus, proposes many settings in parallel; a particle search keeps the ones
that behave like Bach. "Like Bach" is measured, not assumed: every
rule weight is calibrated until the finished settings show Bach's own rates
of each event, including the ones textbooks forbid and Bach allows himself.

Each setting is written as MIDI, MP3, MusicXML, LilyPond source and PDF,
next to Bach's own setting of the same melody. A melody of your own is
harmonized the same way (see Your own melodies), and a second, much smaller
model invents chorale melodies, on request to a poem (see Inventing
melodies).

## Quickstart

```bash
pip install -r requirements.txt     # plus LilyPond on the PATH for the PDF scores
                                    # and MuseScore 3 or 4 for the MP3 files

# Harmonize the five test chorales with the trained model of the repository
# (models/default, with its calibrated search weights; one to two minutes on a GPU)
python chorale_harmonizer.py

# More chorales, several stylistic variants per chorale
python chorale_harmonizer.py --num-chorales 10 --presets konservativ,ausgewogen,kuehn

# The melodies of the chorales that are not in the model's data file as well
python chorale_harmonizer.py --extra

# Every setting with a random seed of its own: it comes out the same whatever
# else is generated in the same call
python chorale_harmonizer.py --seed 0

# A melody of your own, written in MuseScore (MusicXML) or as a text file
python chorale_harmonizer.py examples/morgenlied.musicxml --seed 0

# Invent a chorale melody in G minor, then harmonize it like one of your own
python compose.py --key G:minor --seed 0

# Or to a text that comes with the project: poems set by Schubert, folk songs, hymns
python compose.py --texts lindenbaum
python compose.py --poem "Der Lindenbaum"

# Or listen to eight first lines and turn one of them into whole melodies
python compose.py --key G:minor --openings --scores
python compose.py --continue output/erfundene-melodien/g-moll-herausragend-seed0-2-anfang.txt --scores

# A song sheet: the melody with every stanza of its poem that fits
python song_sheet.py examples/der-mond-ist-aufgegangen.txt --output-dir output/liedblaetter

# All of this in the browser: enter, pick or invent a melody, harmonize, read, listen
python gui.py

# A model of your own: train it (about 35 min on a consumer GPU), calibrate its
# search against Bach (about 12 min) and harmonize with it. Until it is calibrated
# the search runs on built-in weights, without the closing rule and without what
# it knows about phrase endings
python train_model.py --model-dir models/NAME
python measure_rule_weights.py --model-dir models/NAME --iterations 4 --runs 2 --write
python chorale_harmonizer.py --model-dir models/NAME --output-dir output/NAME

# The dataset is part of the repository (bach-chorales/chorales-366-modes). If the
# file is missing, this builds it from the music21 Bach corpus (about 3 min CPU)
python bach_chorales.py
```

Results land in `output/`: for each chorale `<n>-Bach.*` (original) and
`<n>-ChoraleHarmonizer.*` (generated), each as `.mid`, `.mp3`, `.mxl`, `.ly`
and `.pdf`. The MP3 is the MIDI played by MuseScore (`audio.py`; every file
is checked to be as long as its MIDI, and without MuseScore the export goes
on and says that the MP3 is missing). MIDI and MP3 play the note values as
they are written, also under a fermata; with `FERMATA_HOLD = 2` in `config.py`
a quarter under a fermata takes twice its time: it is held for half a quarter
more, then the voices breathe for half a quarter. A section in repeat signs
sounds once, or twice with `--play-repeats` (`PLAY_REPEATS` in `config.py`).
The score is the same either way.
The scores carry the title and BWV number of the chorale, key
signature, pickup bar, changes of meter (read off the lengths of the bars,
since a source names one time signature only: Riemenschneider 11, 252 and
280), voice names, the hymn text under the soprano, repeat signs where
Bach's score has them, chord symbols above the staves and a
harmonic analysis below them: the scale degree of every beat with
figured-bass numerals, and the cadence formula at the end of each phrase
(perfect, half, deceptive, plagal). A legend under the score explains the
signs and names the key; for a chorale in a church mode it says how the
degrees are read. `analyse.txt` in the output directory compares all
versions of a chorale line by line: the chord before each phrase ending,
the closing chord and the cadence formula, how many phrases close on the
same degree as Bach's setting, and the degrees of every beat. The console
names every chorale and closes with an overview of the chorales, their files
and the time it took; `zeiten.json` keeps the seconds of every setting.
The five test chorales are fixed by their numbers in Riemenschneider's
collection, so examples 1 to 5 are the same melodies for every model. The
settings are also kept as token sequences in `output/saetze.json`;
`python bach_likeness.py show output/saetze.json 1` prints example 1 on a
sixteenth grid with the scale degree of every chord and the rule events in
place. If a trained model already exists in `MODEL_DIR`, training is skipped
and the script only generates; a model brings its own data file, data format
and search weights with it (`run_info.json`, `search_weights.json`). All
knobs live in `config.py`.

The repository contains the default model, `models/default` (45 MB: the
architecture described under "How it works", trained on the 366 chorales with
measured keys, with its calibrated search weights), the model that invents
melodies (`melody-model/`), the data both were trained on, and what the program
writes: `output/` holds the five examples at `--seed 0` in the three presets,
`output/eigene-melodien/` the example melody and `output/lieder/` three songs
(see Your own melodies). With the versions named in `requirements.txt`, these
calls write them again note for note:

```bash
python chorale_harmonizer.py --presets konservativ,ausgewogen,kuehn --seed 0
python chorale_harmonizer.py examples/morgenlied.musicxml --seed 0
python chorale_harmonizer.py examples/der-mond-ist-aufgegangen.txt examples/alle-voegel-sind-schon-da.txt \
    examples/komm-lieber-mai.txt --presets konservativ,ausgewogen,kuehn --seed 0 --output-dir output/lieder
```

Run the test suite (no GPU and no model needed):

```bash
python tests.py                 # all tests, in four processes
python tests.py gui melody      # only tests with one of these words in the name
```

A test that lacks a package, LilyPond, MuseScore or the data file is
reported as skipped; a failing one does not stop the others.

## Your own melodies

`chorale_harmonizer.py` also sets melodies that are not among Bach's
chorales: name one or more files, and it harmonizes them instead of the
test chorales. It reads two formats: MusicXML as MuseScore exports it
(`.musicxml`, `.mxl`) and a text file in the token format of the data set.
`examples/morgenlied.musicxml` and `examples/morgenlied.txt` hold the same
example melody in both formats, and `output/eigene-melodien/` holds what
the program made of it. Three well-known German songs stand next to it as text
files, with settings in the three presets in `output/lieder/`. None of them is related to a chorale
of the data set, so they show the model on melodies that it has not seen in
training:

| File | Song | Adapted |
|---|---|---|
| `der-mond-ist-aufgegangen.txt` | Der Mond ist aufgegangen (J. A. P. Schulz, 1790) | the repeat with its two endings is written out |
| `alle-voegel-sind-schon-da.txt` | Alle Vögel sind schon da (traditional) | the last note of lines 2 and 6 is held through the rest after it |
| `komm-lieber-mai.txt` | Komm, lieber Mai, und mache (W. A. Mozart, K. 596) | 6/8 becomes 3/4 with doubled values, since the data hold no 6/8; fermatas replace the rests between the lines; without the grace note |

From MuseScore to the PDF:

1. **Write the melody** as a single staff, or as the top staff of a score:
   time signature, pickup bar and key signature as usual. The grid is the
   sixteenth: no shorter note values, no triplets, no grace notes. Chord
   symbols above the staff are ignored.
2. **Put a fermata on the last note of every line.** The model and the
   search know phrases only by their fermatas. Without them the program
   stops and lists the notes by number, so that `--fermatas 7,14,21` can
   name the line ends instead.
3. *If you like:* repeat barlines around a repeated section, and the text
   of the first stanza as lyrics (the second pass of a repeat as verse 2).
   Both are printed in the score. The repeat also reaches the search: a
   line that ends before a repeat sign is counted separately in the table
   of Bach's line endings, and like the last line it is a place where a
   part of the chorale closes and where Bach hardly ever takes an unusual
   route into the closing chord (see How it works).
4. **Export as MusicXML** (File → Export, compressed `.mxl` or uncompressed
   `.musicxml`).
5. **Check what the program reads**, without harmonizing:

   ```bash
   python melody_input.py my-melody.musicxml
   ```

   It prints the melody as tokens with its key, text and repeats, or says
   what does not fit and what to do about it: a note value outside the
   sixteenth grid, several notes at once, several parts (`--part` names the
   melody), volta brackets, a time signature the model does not know, or
   notes outside the range the model knows from Bach's sopranos (with the
   transposition that fits, for `--transpose`).
6. **Harmonize:**

   ```bash
   python chorale_harmonizer.py my-melody.musicxml --presets konservativ,ausgewogen,kuehn --seed 0
   ```

   The settings land in `output/eigene-melodien/` (or in `--output-dir`):
   for every preset `my-melody-ChoraleHarmonizer-<preset>.pdf`, `.mid`,
   `.mp3`, `.mxl` and `.ly`, next to them `analyse.txt` with the scale
   degrees and cadence formulas line by line and `saetze.json` with the
   settings as tokens. With `--seed` the result is repeatable. There is no
   comparison with Bach here.

**The key.** The key token says on which note the setting closes and in
which mode: `G:major`, `B-:minor`, `F#:phrygian`, `D:dorian`,
`G:mixolydian`. A key signature does not say that, and MuseScore 3 saves
nothing else. Unless `--key` names the key, the program proposes it from
the melody, from its last note and its pitches, counted on the training
chorales of the model (`key_suggestion.py`), and the output says so.
Predicting each melody family from the others, such a proposal names the
key measured on Bach's setting for 349 of the 366 chorales (95%): 181 of
184 in major, 141 of 142 in minor and 25 of 29 Phrygian ones, but only 1
of 6 Dorian and 1 of 5 Mixolydian ones. For a modal melody, name the key
yourself.

Everything read from the file can be overridden on the command line:

| Option | Meaning |
|---|---|
| `--key G:dorian` | final and mode |
| `--meter 3/4`, `--upbeat 1` | time signature, and the length of the pickup in quarters (0: none); the barlines are set anew |
| `--fermatas 7,14,21` | the notes that end a line, counted from 1 |
| `--closes 2=G:major,4=E:minor` | the chord a line is to close on, lines counted from 1: a major or minor triad that contains the last note of the line (see How it works); `keine` drops those of the file |
| `--repeats 1-14` | repeated section as notes from–to, counted from 1; `keine` drops the repeats of the file |
| `--text "Der Tag bricht an, ..."` | lyrics: one word per note, `-` after a syllable that continues, `_` for a note without a syllable; a second `--text` is the second pass of a repeat |
| `--title`, `--author` | header of the score |
| `--part N` | number or name of the part that carries the melody |
| `--transpose N` | shift melody and key by N semitones (upwards positive) |

The text format has one token per sixteenth, as in the data set: `C4` is
middle C, `B` the German h and `B-` the German b; `^` after a note is a
fermata, `_` holds the note, `R` is a rest, `|` a barline, `[:` and `:]`
enclose a repeated section. Lines `Titel:`, `Verfasser:`, `Text:` and
`Schlussklänge:` (written like `--closes`) in front are optional:

```
Titel: Der Tag bricht an
Text: Der Tag bricht an, die Nacht ver- geht, das Licht steigt aus den Wäl- _ dern; ...
Text: der Tau noch auf den Wie- sen steht und Ne- bel auf den Fel- _ dern.

4/4 G:major
[: D4 _ _ _ | G4 _ _ _ A4 _ _ _ B4 _ _ _ G4 _ _ _ | C5 _ _ _ B4 _ _ _ A4^ _ _ _ A4 _ _ _
 | B4 _ _ _ C5 _ _ _ D5 _ _ _ C5 _ _ _ | B4 _ A4 _ G4^ _ _ _ _ _ _ _ :] B4 _ _ _ | ...
```

## Inventing melodies

`compose.py` invents chorale melodies. It needs a key; the type of melody, the
time signature, the number of lines or a stanza pattern, a repeat sign and a
text are up to you:

```bash
python compose.py --key G:minor --count 5 --seed 0                 # five melodies
python compose.py --key G:minor --type eingaengig                  # a catchy one
python compose.py --key D:major --meter 3/4 --lines 4 --repeat     # wishes about the form
python compose.py --key D:major --lines 8.7.8.7                    # a stanza pattern (syllables per line)
python compose.py --texts                                          # the texts that come with the project
python compose.py --poem "Gute Nacht"                              # to one of them
python compose.py --text POEMS.txt --poem "Title"                  # to a poem from a file of your own
python compose.py --key G:minor --openings                         # eight first lines to choose from
python compose.py --continue OPENING.txt                           # melodies that begin like this file
python compose.py --continue MELODY.musicxml --keep 2              # keep two lines, invent the rest anew
python compose.py --key G:minor --end 1=G4 --top 3=D5              # wishes for single lines
python compose.py --renew MELODY.txt --line 3                      # invent line 3 anew, keep everything else
```

Each melody becomes a text file in `output/erfundene-melodien/`, in the
format described above, and `chorale_harmonizer.py` harmonizes it like any
melody of your own. `--scores` adds the score, MIDI and MP3. The same call
writes the same file on every computer; the call stands in the first lines
of the file. Neither torch nor a trained harmonizer is needed.

**Types.** `--type` chooses among five kinds of melody:

| `--type` | What it does | What it rests on |
|---|---|---|
| `herausragend` (default) | like a chorale, but without extremes (five equal notes in a row, a run upwards over seven seconds, a line that spans a ninth) and without turns that hardly any chorale takes | the ear. What sets outstanding chorale melodies apart could not be measured |
| `eingaengig` | catchy: lines and motifs return, and little comes as a surprise | which lines of a folk song stay the same in its variants |
| `schlicht` | simple: a narrow range, small steps, few semitones | the meaning of the word; no measurement |
| `ausdrucksvoll` | expressive: the opposite, and rare turns may occur | the same |
| `typisch` | like the average chorale | the averages of the chorales |

A melody is made in four steps:

1. **The frame** (`melody_plan.py`): everything except the pitches. The form
   comes from one chorale, the rhythm of each line from lines of other
   melodies that fit in the bar. The first note and the closing notes of the
   lines are drawn from tables counted on the chorales.
2. **The pitches** (`melody_model.py`): several hundred candidates, drawn note
   by note. The model is a weighted product of five small transformers and of
   tables counted on the chorales. The transformers were pre-trained on 6,969
   folk songs and then trained on Bach's chorales and 166 other hymns. On
   melodies it has never seen, the model needs 1.42 bits per note. What a type
   rules out is barred while drawing (`melody_guard.py`), and every candidate
   carries a weight that makes up for it.
3. **The choice** (`melody_selection.py`): one of the candidates, drawn with
   weights under which 23 figures (range, leaps, steps into the closing notes,
   notes outside the scale, steps that chorales rarely take, where the highest
   note lies, motifs that return and others) have the same average as in the
   chorales. The types `eingaengig`, `schlicht` and `ausdrucksvoll` shift the
   figures they stand for by one standard deviation of the chorales and leave
   the others alone. Taking the candidate with the best score instead would
   give nothing but average melodies.
4. **The check**: a melody that is related to a chorale of the data set is
   discarded, and so is one that takes a leap no chorale takes (a tenth
   between two lines, for example) or that the harmonizer would not accept as
   it is. Then a new frame is drawn.

**Openings.** `--openings` writes eight first lines instead of whole melodies,
to listen to and choose from (`--scores` adds the sound), and `--continue`
turns the one you like into three melodies that begin with it. It reads any
melody that `chorale_harmonizer.py` reads. The opening may therefore be your
own, or the first lines of a melody whose end does not convince you: `--keep`
says how many lines stay. Key and time signature come from the file. The form
is drawn from chorales whose first lines fit the given ones, and where such a
chorale repeats its first lines, the given ones return. What the type leaves
out is left out of the new lines only. With `--text` the given lines carry the
first verses of the poem. With five or more given lines only a few chorales
fit, and the rest often follows the form of a single one.

**Wishes for single lines.** `--end 2=A4` names the note that line 2 closes on,
`--top 3=D5` and `--bottom 1=D4` the highest and the lowest note of a line, and
`--range D4-D5` the range of the whole melody. Every wish is met, and a highest
or lowest note that you ask for does occur. Lines count as they are written, a
repeated section once. With a text or a stanza pattern the numbers count
verses, since the frame decides then where lines are repeated. If no frame can
meet the wishes, the program names the line that stands in the way.

**One line anew.** `--renew` replaces a single line of a melody, yours or an
invented one, and leaves every other note alone. The new line has as many notes
as the old one and is as long; under a text, or with `--same-rhythm`, it also
keeps the rhythm. How well the rest of the melody goes on from it counts in the
choice. You get three versions unless `--count` says otherwise, and `--end`,
`--top` and `--bottom` work here, too. If the old line returned elsewhere in the
melody, that line stays, and the program points it out.

**A text.** 331 texts come with the project (`text_library.py`), and
`--poem` with a title sets one of them:

| Collection | Texts | Suitable | Where they are |
|---|---|---|---|
| Poems set by Schubert: Winterreise, Die schöne Müllerin, Erlkönig | 50 | 31 | `examples/gedichte/` |
| Folk songs | 23 | 16 | `folk-songs/texts.txt` |
| Hymns that Bach did not set | 39 | 24 | `hymns/` |
| The texts of Bach's chorales | 219 | 139 | next to the data file |

`--texts` lists them with their stanza patterns, and `--texts BWV` or any
other words search in titles, collections, first verses and BWV numbers. The
texts of Bach's chorales are those of the music21 corpus; misprints are
corrected when they are read, not in the data file.

A file of your own (`--text`) holds poems, one verse per line, with an empty
line between stanzas and a line `Titel:` before each poem. The first stanza is
set. If a chorale with the same stanza pattern puts the stresses in the right
place, the melody takes its frame; otherwise each verse gets a line from a
chorale on which its stresses are right. The program says which other stanzas
fit the melody; a refrain that is written out with the first stanza only counts
for all of them. Not every poem suits a chorale: the stanza needs 4 to 10 verses
of 4 to 10 syllables, and at most one word in it may be stressed wrongly on the
best lines there are. For any other poem the program names the verses that do
not fit, and `--force` sets it anyway. A poem gets three melodies on different
frames unless `--count` says otherwise. `--double` sets two stanzas to one
melody of twice the length. An unstressed final syllable is never reached by a
leap upwards if it can be avoided.

**A reading.** What a poem is about, the program cannot see. A file with the
ending `.lesarten` next to the poems can say it, in the words of someone who
wants to set them to music:

```
Titel: Der greise Kopf
Lage: Reif im Haar lässt ihn für einen Augenblick alt aussehen, und er freut sich darüber.
Tonart: Moll
Schlüsselwörter: Reif (1), Haar (2), Greis (3), gefreuet (4)
Bögen: 1-2, 3-4 steigend bis „Greis“
Betonung: Der *Reif ~hatt’ *ei|nen *wei|ßen *Schein
```

The mode makes `--key` unnecessary. A keyword gets the highest or the longest
note of its verse or stands on the downbeat, and the word that an arc rises to
gets its highest note; the first note and the closing notes are drawn so that
they leave room for that. A line `Betonung:` stresses a verse differently from
the rules. The program reports which words did not get their place. All lines
but the title are optional, and `--no-reading` ignores the file. The 31
suitable poems set by Schubert have a reading each; they are suggestions, not
measurements. Texts of hymns and of Bach's chorales take the mode of the tune
they belong to, and folk songs need `--key`. The type `typisch` takes no
notice of readings.

Syllables and stresses come from rules for German. Where they are wrong, mark
the word in the poem: `|` divides it, `*` stands before the stressed syllable
(`wi|der|*fah|ren`), and `~` before a word that carries no stress.

**A song sheet.** `song_sheet.py` sets a melody as a single staff with all
stanzas of its poem that fit, as PDF, LilyPond and MusicXML:

```bash
python song_sheet.py MELODY.txt                             # finds the poem under the notes among the project's texts
python song_sheet.py MELODY.txt --poem "Der Lindenbaum"     # one of them by its title
python song_sheet.py MELODY.txt --text POEM.txt             # a poem of your own
```

The stanza under the notes stays as it is. It tells which notes carry a syllable
and which verse belongs to which line, also where a line holds two verses or
the melody repeats one. Another stanza fits if its verses have as many
syllables and at most 0.7 stresses per verse fall against the beat where those
of the first stanza do not. `--all` lets the stresses pass; the syllables have
to be right. What does not fit is printed as text below the melody, and the
program says why. For the hymns and songs of the project, 166 of 200 stanzas
get below the notes, 21 have other numbers of syllables or verses, and 13 run
against the beat too often.

**The harmony it suggests.** A melody has no harmony, but it suggests one.
`implied_harmony.py` counts on Bach's settings which chord he puts under
which notes of the melody, at which place in the phrase and after which
chord, and reads the likely chords of a melody from that, with their degrees
and cadence formulas:

```bash
python implied_harmony.py MELODY.txt      # beat by beat, and how each line would close
```

`compose.py` prints the closes of the lines under each melody. It is a
proposal: on melodies it has not seen, it names the root of Bach's chord on
62% of the beats and his closing chord in 75% of the phrases. Two settings by
Bach of one melody agree in 69 and 83%. It says how sure it is of every chord,
and nothing about inversions and sevenths. Because it always names the most
probable chord, it is plainer than Bach. If the melody is one of Bach's, his
settings of it are not counted.

**In the browser.** The panel *Melodie erfinden* above the editor offers the
same (see Graphical interface).

**Training.** The model is part of the repository (`melody-model/`, 9 MB). To
train it again, on the GPU if there is one:

```bash
python train_melody_model.py --evaluate     # five-fold cross-validation over melody families
python train_melody_model.py                # the model for use, with all chorales
python melody_selection.py --calibrate      # the weights of the choice; compares the result with the chorales
python melody_selection.py --calibrate-types    # the weights of the three types with shifted figures
```

`--set WIDTH=192 --folds-dir models/melody-folds-192` tries another size.

## Graphical interface

```bash
python gui.py                 # opens http://localhost:8765/ in the browser
```

The program is a small web server on the local machine and needs no packages
beyond those of the project. The interface is in German. It has two views.

**Melodie** is the editor. A melody comes from the keyboard (note names, and the
digits of MuseScore for note values), from the piano keys on the screen, from a
MusicXML or text file, from the melodies in `examples/`, or from the data file:
*Choral Bachs* finds each of the 366 chorales by title, BWV or Riemenschneider
number and loads its melody with text and repeats. Chorales that were not used
for training carry the mark *nicht im Training*, and a checkbox shows only
those. The mark follows the split of the selected model. Without a model it
means that the chorale is held out by the split in `config.py` and also without its
second measure of relatedness (`MELODY_ALIGNMENT`).

*Melodie erfinden*, a panel that opens at a click, invents a melody with
`compose.py`: key, type, time signature, number of lines or stanza pattern, a
text and a seed. The text is your own or one of those that come with the
project: a click on *Text aus dem Projekt* lists them, a collection at a time if
you like, typing finds them by title, first verse or BWV number, and those that
do not suit a chorale are marked. The panel shows the first
stanza, or two of them as one, as the program reads it, divided into syllables
with the stressed ones marked, and a click on a syllable moves the stress of its
word. The lines of a reading may stand in the text field with the poem.
*Erfinden* puts the melody into the editor, *Noch eine* the next one for the
same wishes, and undo brings the one before back. *Anfänge vorschlagen* offers
six first lines to listen to, and *Weiterführen* makes a whole melody from one
of them.

*Zeile 1 behalten, Rest erfinden* keeps the lines in the editor up to the
selected note, your own ones too, and invents what follows. *Zeile 2 neu
erfinden* replaces only the line with the selected note, and pressed again it
gives another version of it. *Wünsche an einzelne Zeilen und an den Umfang*
takes the closing, highest and lowest note of a line and the range of the
melody. *Liedblatt* makes a song sheet of the melody with all stanzas of its
poem that fit.

Every change is checked at once in the way `melody_input.py` does it.
*Harmonische Analyse der Melodie* writes the chords that the melody suggests,
their degrees and the cadence formulas into the score (see Inventing melodies),
pale where they are uncertain, and lists how Bach would probably close each line
and what else he might do. There you can also choose the chord a line is to
close on. The chords in the score then lead to it, and so does the setting.
*Vorgeschlagene Klänge*, next to the playback button, lets these chords sound
with the melody, softly and without a model: plain triads close below the
melody, not a setting. *Wiederholungen* plays a section in repeat signs twice,
here and in the view *Sätze*; the sound files of a run do so with
*Wiederholungen ausspielen*.

*Setzen* runs `chorale_harmonizer.py` with the chosen presets, model and seed,
and with *Die harmonische Analyse entscheidet mit* also with `--analysis`. Every
run gets a directory of its own, `output/gui/<time>-<title>/`, which also holds
the melody as a text file.

The first run loads the model, and it stays loaded for the next one
(`model_service.py`): one version then takes 9 seconds instead of 15 on an
RTX 5080. Twenty minutes after the last run (`KEEP_MODEL_MINUTES` in
`config.py`), or at a click on *Entladen*, it leaves the 1.2 GB it holds on the
card. *Abbrechen* stops the run and keeps the model.

The page says how long things take: the seconds while a melody is invented,
an estimate before *Setzen* (from the last runs with the same model on this
machine, so not before the first one), the time passed and left during a run,
and under every version what its notes and its files took.

**Sätze** shows everything under `output/` that has a `saetze.json`: the
score with chord symbols, degrees and cadence formulas, the phrase endings of
all versions side by side, and the rule events of a version next to the
number in Bach's setting, with their places above the staves on request. The
playback in the browser can mute single voices, and changing the version
(keys 1 to 9) keeps the place. If the melody of a run is in the data file,
Bach's setting appears next to the generated ones. For 11 chorales it is cut
like the melody, which loses the rests at its ends (and one bass note in a
single chorale).

*Vergleichen* sets the version on show beside another one and lists the places
where the two differ. Between two whole versions these are only the places with
another chord, because some note is different on almost every beat. A click on a
place plays it in both versions in turn until you stop. The text says what to
listen for and which version is sounding, the notes that differ are violet, and
the arrow keys left and right go on to the next place.

*Ändern* changes a setting, Bach's as well, in two ways:

- *Neu schreiben:* drag across the beats that are to be written anew; a double
  click takes the whole line. The model writes four versions of them, and more
  if you like, while everything around them stays (see How it works). *Abwechselnd
  hören* plays the place as it was and as it is now, *Behalten* goes on with the
  version on show.
- By hand, which needs no model: click a note of alto, tenor or bass, or choose
  it with the keys A, T and B. The arrow keys up and down move it by a step, with
  Shift by a semitone, and left and right go to the next note. Ctrl+Z takes back
  one change after the other.

After every change the page names the rule events that are new and those that are
gone. New parallels and notes outside a voice's range are red and marked above
the staves. *Sichern* writes the changed version with its score and sound to a
new run, together with the versions that were there before; it is then called
`ausgewogen-2`, for example. The old run stays as it is. What has not been saved
stays in the browser, also after the page is closed.

Inventing, reading, listening and checking work without a trained
harmonizer, without torch and without a GPU. Harmonizing needs a trained
harmonizer: the interface never starts a training. If it is on another
machine, run the program there and forward the port:

```bash
ssh -L 8765:localhost:8765 MACHINE    # there: python gui.py --no-browser
```

The server listens on 127.0.0.1 only and has no login: anyone with an account
on that machine can reach it while it runs.

## How it works

**Data.** Chorales are flattened onto a sixteenth-note grid. The source is
the soprano with a time-signature and a key token in front; the target
interleaves all four voices per sixteenth step:

```
source:  4/4 G:major F4 _ _ _ | A4 _ _ _ G4 _ _ _ ... A4^ _ _ _ ...
target:  F4 C4 A3 F2 ; _ _ _ _ ; ... | A4 F4 C4 F3 ; ...
```

`_` holds the previous note, `|` marks a barline, `^` a fermata, `R` a rest.
Each chorale is used in 12 transpositions, and every phrase between two
fermatas is an additional training sample.

**Key and mode.** The key token names the note on which the chorale closes
and its mode: `G:major`, `B-:minor`, or one of the three church modes in
which Bach sets chorales, `E:phrygian`, `D:dorian`, `G:mixolydian`. It is
measured on Bach's setting (`bach_chorales.measured_key`): the tonic is the
root of the final chord, and the mode is the one whose pitch set covers the
largest share of the sounding duration of all four voices. A church mode
only counts where it fits clearly better than major or minor on the same
final (two percentage points), so a minor chorale with many raised sixths
does not become Dorian. Of the 366 chorales 184 are in major, 142 in minor,
29 Phrygian, 6 Dorian and 5 Mixolydian.

music21's key estimate (Krumhansl) knows only major and minor and follows
the pitch content alone. For 62 chorales it differs from the measured key:
35 are in a church mode, and 27 close in another key than the estimate
names, mostly the relative major or minor or the key a fifth away. Checked
against the hand-made harmonic analyses of the "When in Rome" corpus (all
371 chorales): the estimate agrees with the key in which the analyst reads
the close for 332 of the 366 chorales, the measured key for 358, and
nowhere is the estimate right where the measured key is not.

Rules, scale degrees and statistics keep reading a major or minor key, the
tonal reading of the mode (`harmony.parse_key`): Dorian as minor on the same
final, Phrygian as the minor key a fourth above (the chorale closes on its
dominant), Mixolydian as the major key a fourth above. The encoder sees the
same: a church mode becomes the token of its tonal reading followed by a
marker (`F#:phrygian` → `B:minor :phrygian`, `token_format.model_source`),
so the model keeps one of the 24 tokens it knows from all chorales and has
to learn only three markers. Sources in major and minor are unchanged. For
a melody of your own, write the key you want the setting to close in.

The corpus holds 371 chorales, counted as in Riemenschneider's collection.
343 fit the grid as they stand: four parts, no note value below a sixteenth.
From the other 28, `bach_chorales.py` rescues what contains a four-part
setting by Bach: the four vocal parts of 17 cantata movements without the
instruments (in three of them the instrumental interludes are cut, whole
bars in which all voices rest), four chorales without the one or two
ornament notes below the grid, and two long ones. The data file holds the
343 followed by these 23. Five stay out: a setting with five vocal parts,
one in 12/8, and three that repeat an included chorale note for note. Next
to the data file, `<file>.chorales.json` lists title, BWV number,
Riemenschneider number and key of every chorale, its hymn text and repeats
(they are printed in the scores and are not part of the model's data), what
was changed in a rescued one, and the chorales left out with the reason and
their melody (`--extra` harmonizes those).

There are four data files, and a model records its own in `run_info.json`;
every tool follows the model, so models trained on different files can be
used side by side:

| File | Content |
|---|---|
| `bach-chorales/chorales-366-modes` (`config.RAW_DATA_FILE`) | 366 chorales, measured keys with church modes: the main file, which new models train on |
| `bach-chorales/chorales-366` (`config.ESTIMATED_KEYS_DATA_FILE`) | the same 366 chorales and settings, keys as estimated by music21 |
| `bach-chorales/chorales-366-ties` (`config.TIES_DATA_FILE`) | as the main file, but a tied note in alto, tenor or bass is held instead of struck again; `ties.py` learns from it |
| `bach-chorales/data-3-voices-False-satb-ts-key` (`config.LEGACY_DATA_FILE`) | the 343 chorales that fit as they stand, estimated keys |

Two properties of the data are documented in `bach_chorales.py`. 20 of the
343 chorales are in the files twice (the collection lists the same setting
under two numbers); that is left as it is. And a tied note is written as a
new onset, because music21 delivers a tie as two notes (787 notes in the
343 chorales). Only `chorales-366-ties` differs: `bach_chorales.py
--hold-ties` writes it, and there the second note of a tie in alto, tenor
or bass is a hold: 810 onsets in 219 of the 366 chorales (alto 388, tenor
234, bass 188; 603 of them across a barline). The soprano stays as it is,
because it is the input, and text and repeats are counted over its onsets;
the sources of this file and of the main file are identical.

The model does not see the target exactly as it is stored. Two settings
change its view, and both are saved with the model:

- `VOICE_ORDER = 'SBAT'`: within each step the bass is decided before the
  inner voices (outer voices first). With `S A T B` the bass comes last,
  after alto and tenor have committed themselves, and the remaining
  parallel fifths and octaves all involve the bass.
- `LOOKAHEAD_STEPS = (4, 8, 16)`: the separator `;` of each step is replaced
  by three forced preview tokens naming the soprano notes that sound one,
  two and four beats later (`>D5`, with fermata `>D5^`, rest `>R`, past the
  end `>E`). T5 has no positional term in its cross-attention, so the
  decoder can barely tell where the melody is heading; the previews put
  that information where the decision is made. The first preview takes the
  place of the separator, each further one lengthens the target by a fifth
  (seven tokens per sixteenth instead of five). The gain grows with the
  reach up to four beats and ends there (see "The model" in
  `docs/results.md`). With the four-beat preview the decoder sees the end of
  the piece when the last note begins, and a single sample ends on the right
  chord by itself: on the major tonic in 83% of the major-key chorales (57%
  with a one-beat preview, Bach 80%).

**Split.** Bach set many hymn tunes several times. A split by chorale number
leaves most held-out melodies in the training set with another setting, and
the measured quality is then several points too good. `SPLIT = 'melody'`
keeps every chorale whose melody is related to a held-out one out of
training (`data_prep.melody_families`). Two measures decide together. The
first compares the opening and the share of common interval n-grams. It
misses a version of a tune as soon as passing notes are scattered over it:
one inserted note destroys every n-gram it is part of. The second
(`data_prep.melody_alignment`, threshold `config.MELODY_ALIGNMENT = 0.76`)
takes the longest common sequence of notes of two melodies as they are sung
(repeats written out), in the most favourable transposition, as twice its
length over the sum of both lengths. From 0.80 upwards exactly the versions
with the same title or known as the same tune are joined; down to 0.76 two
more pairs of one tune follow and three pairs of hymns that share whole
lines; below that, different hymns grow together. Calling two tunes related
in doubt costs a few training chorales, while a leak distorts the
measurement. The 366 chorales form 201 families; the split holds out 58
chorales and trains on 308.

The 15 chorales at the core of the held-out set are fixed by their
Riemenschneider numbers (`config.VAL_RIEMENSCHNEIDER`,
`config.TEST_RIEMENSCHNEIDER`), so they are the same in every data file.
Both copies of a chorale that the corpus contains twice always end up on
the same side, and `diff` and `spread` of the measuring tool count such a
chorale once. A model stores its split settings in `run_info.json` and keeps
the split it was trained with; `data_prep.split_leaks` lists the training
chorales whose melody is held out, and a test checks every pair of a
training and a held-out chorale on the data file. The default model was split
with the n-gram measure alone: it holds out 52 chorales, and six of its 314
training chorales are versions of a held-out melody (see "What a leak in the
split is worth" in `docs/results.md`).

**Model.** A deliberately small from-scratch T5 (d_model 256, 6+6 layers,
relative attention, about 11 M parameters). T5 knows positions only as
distances within one sequence. `ALIGN_METRIC = True` (`aligned_model.py`)
adds what the music counts in: learned embeddings of the position in the
bar and in the phrase (sixteenths since the last barline and until the
next, since the last fermata and until the next), added to the inputs of
encoder and decoder. The loss is a position-weighted cross-entropy:
structure tokens count 0, the forced soprano copies 0.1, so the gradient
concentrates on the actual alto, tenor and bass decisions. Batches are
built from sequences of similar length with a fixed token budget.

**Generation: a particle search.** `GEN_CANDIDATES` settings (32 by default)
are written in parallel, one sixteenth at a time, in a sampling loop of its
own with a key-value cache:

1. *Forced and restricted tokens.* Soprano, barlines and previews are given;
   alto, tenor and bass are restricted to the pitches each voice uses in the
   corpus; at a fermata every voice strikes the cadence chord.
2. *Rhythm stays calibrated.* Whether a voice holds or moves is decided by
   the model's own probability at temperature 1, after removing the floor
   that label smoothing leaves on every token (`SAMPLING_FLOOR`; without
   this, about four random notes per chorale). Temperature and nucleus
   sampling act only on the choice of pitch once a voice moves.
3. *Rules and texture.* An incremental rule engine (`RuleState`) reports
   voice-leading events for every particle: parallels, hidden fifths,
   unresolved or leapt-to dissonances, suspensions that do not step down,
   tritone and seventh leaps, repeated bass notes, two beats in a row
   without a clear chord, the final chord (complete, with a major third,
   in root position on the final of the key) and so on, 34 rules in all.
   Texture features count onsets by metric position, dissonant sonorities
   on and off the beat, steps and leaps of the bass, tonic and dominant
   chords on the beat, and cadences whose root falls a fifth into the
   fermata.
4. *Consensus.* Particles whose chord on the beat (root and third) is shared
   by many other particles are preferred. This sharpens the harmony without
   rewarding plain rhythm, which a likelihood term would do.
5. *Reweighting and resampling.* After every beat each particle gets the
   weight `exp(consensus − Σ weight × count)`; when the weights become too
   uneven, particles are redrawn in proportion. The best surviving particle
   is the result.

**Calibration instead of a rule book.** The weights of step 3 are not
penalties for mistakes. `measure_rule_weights.py` runs the whole search on
the held-out chorales that are not among the fixed 15, compares the rate of every event in the finished settings
with Bach's rate, and adjusts each weight until the two agree. Rule weights stay at or above
zero; texture weights may turn negative, which rewards a feature the search
would otherwise thin out (for example movement on the second eighth, or the
falling fifth into a cadence). The features of the phrase endings (below)
are the exception among them: their weights never fall below zero, because
a negative one would reward the rarest ending most. What Bach allows
himself stays as frequent as in Bach. The resulting weights belong to the
model and are stored next to it. A weight is only kept if the agreement
with Bach's own settings does not suffer: a weight that brought the share
of seventh chords up to Bach's is not used, because the bass then matched
Bach's less often.

Bach's rates are counted on the training chorales of the model. Of the
calibration chorales only the melodies enter: the search runs on them, and
nothing of Bach's settings of them is used. Four targets depend on the
melody (onsets on the beat, the falling fifth into the fermata, tonic and
dominant triads on the beat); they are predicted for the melodies at hand
from the training chorales, per beat by key reading, scale degree of the
soprano and kind of melodic step, per fermata by reading and soprano
degree. A test fails when a held-out chorale gets into the counts.

Pair idioms are respected as well: combinations of events that occur
together in Bach far more often than chance (hidden fifth with similar
motion in all voices, for instance) count as one incident.

**The close on the final.** The key token says where the chorale closes,
and the search holds the setting to it: `schluss_nicht_grundton` counts a
final chord that is not in root position on the final the token names.
Bach's settings break it once in 366 (Riemenschneider 14 ends on a six-four
chord in the data). Like the other two rules about the final chord it is calibrated per
chorale with Bach's rate as an upper bound. It belongs to models whose key
token is measured: for a model with estimated keys the weight stays zero,
because the estimate names another final for 57 chorales. On the six Phrygian
settings among the held-out chorales of the default model the close in root
position on the final rises from 4% of the runs without the rule to 60% with
it, and to 96% with the rest of the search described below.

**Phrase endings.** At a fermata the search knows what Bach does at such
a place. `phrase_endings.py` counts a table on the training chorales of the
model: the chord a phrase ends on (root and third) and the route into it
(the step of the root from the last different chord on a beat, with that
chord's third), by key reading, by the melody note under the fermata, by
the place in the chorale (the last phrase, a phrase before a repeat sign,
any other) and by the step of the melody into its last note. Rare contexts
inherit from coarser ones; how much was measured by predicting the endings
of one melody family from all the others. Of a held-out melody only the
melody, its key token and its repeat signs enter, and a test fails when a
held-out chorale gets into the table.

Two switches let the search act on a phrase ending before it is written.
They are stored with the weights, because a weight is only right for the
search it was calibrated with (`search_weights.json`, section `search`):

- *Look-ahead* (`ENDING_LOOKAHEAD`). At the beat before a fermata the
  particles are already weighted by what the ending will probably cost
  from where they stand. And as long as another beat follows under the
  fermata note, a chord there does not count as the ending: Bach sometimes
  sets the cadence under the held last note, in Phrygian closes often.
- *Steered proposal* (`ENDING_PROPOSAL`). At these beats the notes are
  drawn from the model's distribution times the factor that the ending
  features give each candidate, and the particle weight divides the factor
  out again. The search aims at the same distribution, but the particles
  now offer what none of them would have drawn. Without it the rule for
  the close on the final can only choose among what the particles happen
  to propose, and in 19 of 48 runs on Phrygian settings none proposes it.

Eight features count what happens at the fermatas (`rules.ENDING_FEATURES`).
Like all weights of the search theirs are calibrated, and the target is
what the table lets one expect for the melodies of the calibration
chorales, not Bach's settings of them. The weights of the two models
described under "Measuring Bach-likeness":

| Feature | Counts | Weight, default model | second model |
|---|---|---|---|
| `zeilenschluss_stufe`, `zeilenschluss_weg` | how improbable the ending chord and the route into it are by the table, in nats | 0, 0 | 0, 0 |
| `zeilenschluss_III_dur` | a phrase ending on the third degree in a major reading | 0 | 0 |
| `zeilenschluss_III_moll` | the same in a minor reading (the relative major) | 0.57 | 0.19 |
| `zeilenschluss_III_wiederholt` | the second and every further such ending in one setting; the target is the count for independent phrases times the factor by which Bach's settings differ from it | 0.00 | 0.19 |
| `zeilenschluss_weg_selten` | an ending inside the chorale that is reached by a route Bach takes in fewer than 2% of the endings of this kind | 0.28 | 0.13 |
| `teilschluss_weg_selten` | the same where a part of the chorale closes: in the last phrase and before a repeat sign | 1.51 | 0.02 |
| `zeilenschluss_septakkord` | a phrase before the last that ends on a seventh chord | 0 | not calibrated |

None of them is a ban: what Bach does rarely becomes rare, not impossible.
The two features for rare routes have separate targets because Bach treats
the two kinds of place differently. Counted on the training chorales of the
default model, each melody family against the table of all the others: inside a chorale
he reaches 123 of 1467 phrase endings (8.4%) by a route the other melodies
hardly show, but only 10 of 313 final chords (3.2%) and none of the 152
endings before a repeat sign. Where a part closes he takes the usual road.

The first three weights stay at zero on both models, the last one on the
default model. On average the search already ends its phrases on more common
chords and by more common routes than Bach (on the calibration chorales of the
default model 2.01 against 2.35 nats per ending for the chord and 2.97 against
3.25 for the route), and in a major reading it ends on the third degree less
often there than the table expects; a weight above zero would make the endings
plainer still. What the settings lack sits at the ends of the distribution, so
the table acts through the two features for rare routes and through the targets
of all eight. The weights differ between the models because each one makes up
for what its model does differently from Bach: the default model needs a strong
weight where a part closes (without it 8.0% of these endings come by a rare
route where the table expects 2.3%; with it 3.5%), the second model hardly any.

**Mending.** Some faults the search sees too late, because it writes from
left to right. When two voices move in parallel fifths or octaves into a
beat, the chord before is already written, and the model offers hardly
anything but the wrong note. So the finished setting is read once more
(`revision.py`). Around each place that breaks one of the rules in
`config.REVISION_RULES` a window of one to six beats opens, and the model
writes only this window anew, 31 times. What counts is how well the
standing setting goes on after it, the weights of the search, and a price
for every beat that gets another chord: the voice leading is to change, not
the harmony. No version may trade the fault for another of the three kinds
that are mended:

| Settings (default model) with | Before | Mended | Bach |
|---|---|---|---|
| parallels between soprano and bass inside a phrase (`parallelen_aussenstimmen`) | 15.4% | 0.0% | 1.6% |
| parallels between tenor and bass inside a phrase (`parallelen_tenor_bass`) | 9.1% | 0.0% | 2.2% |
| a lower voice outside the range Bach uses (`umfang`) | 6.5% | 1.0% | 0% |

A setting without such a place stays as the search wrote it, note for note.
What the mending costs in agreement with Bach's settings is five hundredths of
a point at most. `--set "REVISION_RULES=()"` switches it off.

**A calmer beginning.** Bach's chorales begin calmly and grow livelier. The
search rewards movement everywhere alike and would make the first phrase too
busy: with the default model a lower voice would move on the second eighth of
54.1% of its beats, against 43.8% in Bach's settings of the same chorales. A
feature that counts these onsets in the first phrase by themselves
(`einsatz_achtel_zeile1`) brings it to 49.5%, inside Bach's spread.

**Ties.** In the data the models learned from, every voice strikes again at a
barline, also where Bach ties the note. So a suspension on the first beat would
sound twice. The last step (`ties.py`) ties what Bach would tie: seven traits of
a repeated note, such as a dissonance on the first beat that then steps down,
give the chance of a tie, and a setting gets as many ties as these chances add
up to. No pitch changes. Bach has two habits here: in the chorale collection
(BWV 253 to 438), which has no words in the lower voices, he ties 53% of the
suspensions across a barline, in the cantatas 17%. The program follows the
collection (`TIES_LIKE_BWV`, `None` switches it off). Bach's own settings appear
with the ties he wrote.

**The analysis of the melody, if you ask for it.** With `--analysis` (in the
interface a checkbox) the harmony the melody suggests (see Inventing melodies)
takes part in the search: on every beat a particle also counts half the
logarithm of the share the analysis gives its chord. The analysis is counted on
the training chorales of the model only. On two sets of held-out chorales the
settings then have Bach's root on 63.5 instead of 61.9% and on 60.4 instead of
58.2% of the beats. They also become plainer: in major, 68 and 67% of the beats
carry a major triad, more than Bach's spread allows on either set (up to 66 and
67%). It is therefore off by default.

**Closing chords of your choice.** For every line you can name the chord it is
to close on (`--closes`, in the interface a list for each line), one of the six
major and minor triads that contain its last note. Bach closes 98% of his lines
on one of them in root position, and that is what the program aims at: any other
ending costs more than a setting can gain elsewhere, the lower voices are offered
only notes that fit the chord, and Bach's table of routes says where the line
should come from. On the held-out chorales every chosen chord was reached, usual
or not. A chord Bach hardly uses at such a place has its price: with every second
line closing on one drawn from all six, the settings of the default model break
1.4 more rules each (of about 32; +0.2 to +2.8). And whoever
closes a line differently from Bach also begins the next one differently.
Without a choice nothing changes.

**A few beats anew.** In the interface you can mark some beats of a finished
setting and have them written again (`rewriting.py`). The same search does it. It
knows what stands before the place, and a particle also counts how well the
setting that stands goes on behind it: the probability of the next eight
sixteenths, and the rules up to the end. Every version comes from a search of its
own, and the program takes its best result that is different from all versions so
far (in at least a sixth of the notes in alto, tenor and bass), has no more
parallels and notes out of range than before, and keeps the closing chords you
chose. On the held-out chorales four versions came about at 96 to 100% of the
places of four and eight beats, but only at 88% of those of two beats: on a
closing chord hardly anything else fits. They break about as many rules as the
setting that stood there; for two beats it is half a rule more. The version that
stands is the first choice of the search, and the others have to be different.

**Presets.** `--presets konservativ,ausgewogen,kuehn` shift the consensus
weight (`style_config.json`): from close to the harmonic majority to more
independent settings; `kuehn` also raises the pitch temperature. The search
weights are calibrated for `ausgewogen`. With the phrase-ending features
`konservativ` agrees with Bach's own setting 0.6 to 0.8 points more often
than `ausgewogen` on both measurement sets (on each, one of the two seeds
does not show it), has a plainer harmony and loses part of the Phrygian
close on the default model; `kuehn` agrees about two points less often and
moves more than Bach.
The figures are in `docs/results.md`.

## Measuring Bach-likeness

`bach_likeness.py` is the yardstick for every change. It harmonizes held-out
chorales and places each figure next to Bach's value on the same chorales
and next to Bach's own spread (5th to 95th percentile over random groups of
chorales of the same size). Rule score and texture features are part of the
search and therefore prove nothing; the control is the agreement with
Bach's own setting of the same melody, beat by beat (same chord root, same
pitch-class set, same bass note).

| Command | Purpose |
|---|---|
| `python bach_likeness.py generate --mode pipeline --model-dir DIR --chorales heldout --runs 4 --out FILE.json` | harmonize a held-out set with the full search and print the table (`--mode raw`: single samples without search, which measures the model itself; `--chorales old15`: the 15 fixed chorales; `--chorales extra`: Bach's settings that are not in the model's data file; `--seed-each`: reseed before every setting, for paired comparisons, see below) |
| `python bach_likeness.py report A.json B.json` | compare stored runs side by side. Several runs of the same setting are pooled with commas: `report A1.json,A2.json B.json`. `--keys DATAFILE` reads the settings with the keys of another data file, so that a model trained with estimated keys is measured in the keys measured on Bach's settings |
| `python bach_likeness.py endings A.json [--keys DATAFILE] [--chorale R367,R286]` | the phrase endings in detail, first for Bach (all chorales, then those of the measurement) and then for every file: the chord a phrase ends on by mode and by the melody note at its end, how many phrases of a setting end on the third degree, the final chord, the endings by place (last phrase, before a repeat sign, elsewhere), the way into a Phrygian close. `--chorale` lists the phrases of single chorales over all runs, next to Bach's chord |
| `python bach_likeness.py diff A.json B.json` | agreement with Bach's own setting, B minus A, with the 5–95% range of a paired bootstrap: tells a real difference from noise. Two ranges are printed, drawn over chorales and over melody families; the second decides, because settings of one melody are not independent. Pools with commas like `report` |
| `python bach_likeness.py spread A1.json A2.json` | the control figures of every single run and their standard deviation: how much two measurements of the same setting differ |
| `python bach_likeness.py where FILE.json [--onsets]` | where the settings leave Bach's: agreement on the chord root by distance to the next fermata, by beat of the bar and by the scale degree of Bach's chord, with the most frequent replacements |
| `python bach_likeness.py tf --model-dir DIR` | teacher-forced note accuracy and negative log-likelihood per sixteenth |
| `python bach_likeness.py show FILE.json CHORALE` | read a stored setting in the sixteenth grid, with the scale degree of every sonority and the rule events in place |
| `python bach_likeness.py bach-vs-bach` | how often two Bach settings of the same melody agree: the ceiling for the control figures, with the same breakdown as `where --onsets` |
| `python phrase_endings.py --model-dir DIR [--evaluate] [--measure A.json ...]` | Bach's table of phrase endings, counted on the training chorales of the model: the chord a phrase ends on and the route into it, by key reading, melody note, place in the chorale and step of the melody. `--evaluate` checks the table on the melody families it has not seen; `--measure` counts in stored settings the endings on the third degree and those reached by a route Bach hardly ever takes, next to what the table expects for these melodies and to Bach's own settings |

**Two measurement sets.** One set of held-out melodies can mislead: Bach
sets some tunes more plainly than his average and others less so, and
everything Phrygian in a set may be one tune. Results are therefore read on
two sets, each held out by its own model of the same recipe:

- *Set 1*: the held-out chorales of the default model, the 15 fixed
  chorales and every chorale whose melody is related to one of them: 52
  chorales in 13 melody families (with both measures of relatedness, as a
  new training run splits, 58). All six of its Phrygian chorales are
  settings of one tune, "Herzlich tut mich verlangen" ("O Haupt voll Blut
  und Wunden").
- *Set 2*: 17 other melody families with 51 chorales, none of them in set 1,
  chosen to contain what set 1 lacks: eight Phrygian chorales of three other
  tunes, a Mixolydian and two Dorian chorales, major-key tunes with phrase
  endings on the leading note, minor-key tunes with endings on the fifth and
  a tune in triple time. The second model trains on 315 chorales, among them
  the whole of set 1:

  ```bash
  python train_model.py --model-dir models/set2 \
      --set "VAL_RIEMENSCHNEIDER=(10, 81, 49, 61, 211, 93, 338, 7, 25, 91, 62, 59)" \
      --set "TEST_RIEMENSCHNEIDER=(3, 58, 47, 187, 85)"
  python measure_rule_weights.py --model-dir models/set2 --iterations 4 --runs 2 --write
  ```

A figure counts as a finding only if it lies outside Bach's spread on both
sets; otherwise it belongs to the melodies, to taste and to the preset.

Three things about the yardstick itself were measured and decide how results
are read here:

- *Noise.* On some 50 held-out chorales one run of the search scatters by
  0.6 to 0.9 points in the control figures; on the 15 test chorales by
  about two. Two training runs on the same data differ by up to one point.
  Decisions are therefore taken on the whole held-out set with eight runs
  from two seeds, a difference counts only when the range of `diff` over
  melody families excludes zero, and the second seed has to confirm it.
  More than once a first seed showed an effect of almost one point that
  mostly vanished with the second.
- *One random stream.* Without `--seed-each` all settings of a measurement
  draw from a single random stream. When a change makes the search resample once more in one
  chorale, the stream shifts and every later chorale comes out differently,
  although the change does not touch it. A rule that acts on the final
  chord alone seemed to cost 0.9 points of bass agreement that way; broken
  down by position, the agreement under the final note had risen and the
  loss sat in passages that were merely redrawn. `generate --seed-each`
  reseeds before every setting (from seed, Riemenschneider number and run),
  so two measurements differ only in the chorales where the change acts.
  Measurements with and without the option are not paired with each other.
- *Teacher-forced figures do not predict free generation.* Several model
  variants predict Bach's notes clearly better when they are shown Bach's
  setting up to that point, and their own settings are no closer to Bach,
  in one case further away. Models are judged by generated settings only.

## Results

Agreement with Bach's own setting of the same melody, beat by beat, on
chorales the model has not seen (full program, eight runs per chorale):

| | Chord root | Pitch-class set | Bass note | Phrase ending on Bach's chord |
|---|---|---|---|---|
| The default model on set 1 | 61.6% | 43.0% | 50.9% | 73.9% |
| The second model on set 2 | 58.2% | 41.2% | 48.5% | 72.0% |
| Two Bach settings of one melody, for comparison | 68.7% | 51.5% | 59.5% | – |

The figures on set 1 are about one point too good, because six training
chorales of the default model are versions of a held-out melody. Texture,
dissonance and voice leading lie inside Bach's spread on both sets.

What is still missing, in brief:

- The Phrygian close on the Passion melody fails in 2 of 48 runs, more
  often with the `konservativ` preset.
- In minor-key chorales phrases end on the third degree more often than in
  Bach's settings of the same melodies on set 2.
- Seventh chords on the beat and secondary dominants are rarer than in Bach.
- No note is held across a barline by the models themselves: their data strike
  a tied note again. Ties are added to the finished setting (see Ties above).

The invented melodies (`compose.py`) are measured against the melodies of the
chorales. On melody families it has not seen, the model needs 1.42 bits per
note. Of the twelve figures that the program does not choose by, eleven lie
within two standard errors of the chorales; the twelfth says that the melodies
hold fewer sequences of notes known from other chorales. A classifier that is
given a genuine melody and an invented one on the same rhythm and closing
notes finds the genuine one in 51.5 ± 2.2% of the cases, where guessing gives
50%. That makes them typical, not outstanding: what sets an outstanding chorale
melody apart could not be measured.

[docs/results.md](docs/results.md) holds all measurements: every figure beside
Bach's on both sets, what the search and the steps after it add, the presets,
the variants of the model, what was measured without gain, the known
limitations in detail, and the invented melodies.

## Tools

| Command | Purpose |
|---|---|
| `python train_model.py --model-dir models/NAME --set KEY=VALUE` | one training run into its own directory, with configuration overrides recorded in `run_info.json`; never overwrites a finished model |
| `python measure_rule_weights.py --model-dir models/NAME --write` | calibrate the search weights of a model against Bach; rerun after every retraining (`--warm` starts from the current weights and needs fewer rounds; `--only NAME,...` adjusts the named features and leaves the other weights as stored) |
| `python bach_chorales.py --out FILE [--estimated-keys] [--without-rescued] [--hold-ties] [--max-chorales N] [--index-only] [--overwrite]` | build a data file and its index of chorales from the music21 corpus; an existing file is only replaced with `--overwrite`. `--estimated-keys` writes music21's key estimate instead of the measured key, `--without-rescued` the 343 chorales that fit as they stand; both together give the content of `config.LEGACY_DATA_FILE`. `--hold-ties` holds a tied note of alto, tenor or bass instead of striking it again |
| `python melody_input.py FILE [--key G:dorian] [...]` | read and check a melody of your own without harmonizing it (see Your own melodies) |
| `python implied_harmony.py FILE ...` | the chords a melody suggests, beat by beat, with the closes of its lines; `--measure` recounts how often they are Bach's |
| `python key_suggestion.py` | how often the key proposed for a melody without a setting is the key measured on Bach's setting, by mode (each melody family predicted from the others) |
| `python excerpts.py OUT --chorale N --phrases A-B NAME=FILE:PRESET ...` | listening excerpts: cuts the same phrases out of stored settings (`saetze.json`) and writes one score with Bach's setting and the named versions underneath each other, beat under beat and with the bar numbers of the full score, one MIDI with the versions in sequence and one MIDI per version, each with its MP3. `--blind SEED` labels the versions A, B in drawn order and keeps the key in `aufloesung/`; `--bach-file bach-chorales/chorales-366-ties` takes Bach's setting from the data file with ties, so that his version holds the notes he ties |
| `python melody_features.py FILE ...` | sets the figures of a group of melodies beside those of the chorales, with the distance in standard errors |
| `python melody_selection.py [--type NAME] [--folds]` | draws melodies of a type (`typisch` unless named) with the model in `melody-model/` and compares them with the chorales; `--folds` uses the chorales' own frames and the models of the cross-validation, which do not know them |
| `python audio.py FILE.mid ...` | render MIDI files to MP3 with MuseScore and check that each MP3 is as long as its MIDI |
| `python self_distill.py generate` / `train` | self-distillation: fine-tune a model on its own search results, with Bach's settings as anchors (`--set MODEL_DIR=... --set DISTILL_FILE=... --set DISTILL_MODEL_DIR=...`); measured without gain (see `docs/results.md`) |

## Tuning

The most useful knobs in `config.py`:

- `GEN_CANDIDATES`: number of particles (quality against generation time;
  64 measured no better than 32)
- `CONSENSUS_WEIGHT`: 0 leaves every particle to itself, 0.5 is calibrated,
  1.0 (the `konservativ` preset) follows the harmonic majority: more
  agreement with Bach's own setting, more tonic and dominant, and fewer
  Phrygian closes on the final, because the phrase-ending weights are
  calibrated for 0.5
- `PITCH_TEMPERATURE`, `PITCH_TOP_P`: stricter or more adventurous pitches
- `HOLD_BIAS`: below zero gives more movement, above zero a plainer texture
- `RULE_PENALTY_WEIGHT`: scales all calibrated weights (1 = Bach's rates)
- `ANALYSIS_DECIDES` (`--analysis`), `ANALYSIS_WEIGHT`: the harmony the melody
  suggests takes part in the search; more of Bach's roots, plainer chords
- `REVISION_RULES`: the rules whose places are mended after the search; `()`
  leaves every setting as the search wrote it
- `TIES_LIKE_BWV`: the chorales whose habit decides which notes are tied across
  a barline; `(1, 252)` ties seldom, like the cantatas, `None` never
- `EXPORT_LILYPOND`, `EXPORT_PDF`, `LILYPOND_STAVES`, `EXPORT_CHORD_SYMBOLS`:
  score output

After changing a sampling knob, the calibration no longer holds exactly;
rerun `measure_rule_weights.py` if the rates matter.

## Project structure

| File | Role |
|---|---|
| `bach_chorales.py` | music21 corpus → token dataset and index of chorales; key and mode measured on the setting; rescue of the vocal parts from larger scores; hymn text and repeats |
| `chorale_harmonizer.py` | entry point: data → training → generation; melodies of your own |
| `melody_input.py` | reads a melody of your own from MusicXML or token text, checks it and says what does not fit |
| `key_suggestion.py` | proposes final and mode for a melody without a setting, counted on the training chorales |
| `compose.py` | invents chorale melodies, with a text if you like (see Inventing melodies) |
| `melody_notes.py` | melodies as notes over a frame (line, place in the bar, length, closing note); the 366 chorale melodies, their families and the folds of the cross-validation |
| `melody_features.py` | figures of a melody, and a tool that sets a group of melodies beside the chorales |
| `melody_plan.py` | the frame of a new melody: form, rhythm, closing notes, first note |
| `melody_model.py` | the pitches: transformers in NumPy, tables, mixture, reproducible random numbers |
| `line_wishes.py` | wishes for the closing, highest and lowest note of single lines and for the range |
| `melody_check.py` | the last check of a finished melody: related to a chorale, a leap no chorale takes, not readable |
| `new_line.py` | invents one line of a melody anew and leaves the rest as it is |
| `melody_guard.py` | bars notes that lead to something a type or a text rules out, and keeps the weights that make up for it |
| `melody_selection.py` | the choice among the candidates: its weights, and the comparison with the chorales |
| `melody_types.py` | the types of melodies: what each one rules out or shifts |
| `melody_keys.py` | final and mode of a chorale melody, read from the melody instead of Bach's setting |
| `train_melody_model.py` | trains and cross-validates the melody model (torch; GPU if there is one) |
| `implied_harmony.py` | the harmony a melody suggests, counted on Bach's settings, with its cross-validation |
| `syllables.py`, `text_plan.py` | syllables and stresses of German verses; frames on which they fall right |
| `text_library.py` | the texts that come with the project, to choose from |
| `song_sheet.py` | a melody with all stanzas of a poem that fit it, on one sheet |
| `poem_readings.py`, `sung_text.py` | readings of poems: their file format, and what they and the final syllables ask of the melody |
| `folk_songs.py`, `folk-songs/` | 7,238 folk songs, for the pre-training of the melody model, and the words of 23 German ones |
| `hymns.py`, `hymns/` | 167 hymns that Bach did not set, 38 of them with text |
| `models/default/` | the trained default model with its calibrated search weights |
| `melody-model/` | the trained melody model; its README says what it learned from and under which license it stands |
| `gui.py`, `gui_web/` | graphical interface in the browser: melody editor, runs, stored settings with playback, comparing and changing them (see Graphical interface) |
| `model_service.py` | a process of its own that keeps a model loaded between the jobs of the interface |
| `workbench.py` | compares two versions of a setting, moves single notes, says what that does to the rule events, saves the result as a new run; no torch |
| `config.py` | every path and hyperparameter |
| `token_format.py` | the token format of source and setting, and its readers |
| `music_tokenizer.py` | token strings ↔ ids, preview tokens |
| `data_prep.py` | dataset loading, index of chorales, melody families and splits, voice order, preview format, tokenization, phrase augmentation |
| `aligned_model.py` | T5 with the position in bar and phrase (`ALIGN_METRIC`); loads either model class |
| `training.py` | model construction, weighted loss, length-bucketed batches, metrics |
| `train_model.py` | experiment runner (own directory per run, overrides, run log) |
| `rules.py` | rule engine (`RuleState`), rule and texture weights, features of the phrase endings; no torch |
| `phrase_endings.py` | Bach's table of phrase endings (closing chord and the route into it), counted on the training chorales of a model |
| `particle_search.py` | the particle search: weights of the particles, look-ahead, steered proposal, resampling |
| `generation.py` | `ChoraleHarmonizer`: loads a model and writes settings with the search; output of the examples |
| `rewriting.py` | several versions of a few beats in a finished setting |
| `run_files.py` | the files of a run: scores, sound, `saetze.json`, `analyse.txt`; no torch |
| `revision.py` | mends single places of a finished setting (`REVISION_RULES`) |
| `ties.py` | ties across barlines in a finished setting, learned from Bach's |
| `harmony.py` | keys and modes, spelling, chord classification, dissonance, Roman numerals, cadence formulas |
| `analysis.py` | harmonic analysis of a setting: degrees per beat, phrase endings, comparison of several versions (`analyse.txt`) |
| `notation.py` | score layout and export: MusicXML, MIDI, LilyPond, PDF, chord symbols, hymn text, repeats, analysis under the staves |
| `audio.py` | MP3 from MIDI with MuseScore; reads the length of both files to check them |
| `bach_likeness.py` | measurement against Bach's spread and Bach's own settings |
| `measure_rule_weights.py` | calibration of the search weights |
| `style_model.py`, `style_config.json` | presets; harmonic-bigram and texture terms (switched off: no gain with the particle search) |
| `self_distill.py` | self-distillation |
| `excerpts.py` | listening excerpts: the same phrases of a chorale in several versions, as score, MIDI and MP3 |
| `docs/results.md` | all measurements, and the known limitations |
| `examples/` | melodies for the input of your own melodies: an example as MusicXML and as text, and three songs; `examples/gedichte/` holds 50 poems to set |
| `tests.py` | 359 tests: dataset builder (also against the real corpus), keys and modes, tied notes and repeat signs, rules, calibration against Bach, the tables of the phrase endings (counted from training chorales only) and their features in the search, search on a stub model, chosen closing chords, mending of single places, writing a few beats anew, ties across the barline, model formats, splits and melody families, measuring tool, harmonic analysis, export and MP3, own melodies, listening excerpts, graphical interface, comparing and changing settings, invented melodies (figures checked by hand, networks in NumPy against PyTorch, training that keeps the melody families apart, keys of the tunes, frames, the guard, types, syllables, texts and readings, melodies that go on from a given opening, wishes for single lines, one line anew, eight melodies that must come out the same on every computer), song sheets, folk songs and hymns |

## Relation to the reference projects

| | DeepBach (Hadjeres et al.) | constraint-transformer-bach | ChoraleHarmonizer |
|---|---|---|---|
| Generation | iterative pseudo-Gibbs resampling | causal transformer with constraints | one left-to-right pass of 32 particles, reweighted and resampled every beat |
| Melody context | local windows around each time step | past context of the interleaved stream | full melody in a bidirectional encoder, plus explicit previews of the soprano one, two and four beats ahead and the position in bar and phrase in the decoder |
| Voice leading | learned only | learned only | learned, then steered by 34 rules and 19 features of texture and phrase endings whose weights are calibrated to Bach's own rates |
| Evaluation | listening | loss and accuracy | distribution of musical features against Bach's spread, and agreement with Bach's own setting as control |

## License

This repository is under the MIT License ([LICENSE](LICENSE)): the code, the
documentation, the default model, the generated settings, and what the data
files add to their source (measured keys, melody families, text, repeats).
The license does not extend to these things by others:

- The musical symbols of the graphical interface (`gui_web/glyphs.js`) are
  outlines of LilyPond's font Emmentaler and stay under the SIL Open Font
  License 1.1 ([gui_web/OFL.txt](gui_web/OFL.txt)).
- Bach's settings in `bach-chorales/` and `output/` come from the corpus of
  music21. The music is in the public domain; the encodings
  are distributed there with the permission of the encoders, some of the
  corpus with restrictions on commercial use. The Bach files carry no
  license note of their own.
- The folk songs in `folk-songs/` come from the Essen folk song collection by
  way of music21. Their legal status is unclear; the permission given to
  music21 is for non-commercial distribution and use
  ([folk-songs/license.txt](folk-songs/license.txt)).
- The words of folk songs in `folk-songs/texts.txt` come from the German
  Wikipedia (CC BY-SA 4.0); [folk-songs/README.md](folk-songs/README.md) names
  the changes.
- The hymns in `hymns/` come from the Chorale Corpus (CC BY-NC-SA 4.0) and
  from the German Wikipedia (CC BY-SA 4.0); [hymns/README.md](hymns/README.md)
  names the sources and the changes.
- The model that invents melodies (`melody-model/`) was trained on both
  collections and is therefore under CC BY-NC-SA 4.0
  ([melody-model/README.md](melody-model/README.md)). The code that trains
  and uses it stays under the MIT License.
