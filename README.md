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
harmonized the same way (see Your own melodies).

## Quickstart

```bash
pip install -r requirements.txt     # plus LilyPond on the PATH for the PDF scores
                                    # and MuseScore 3 (mscore3) for the MP3 files

# Harmonize the five test chorales with the trained model of the repository
# (models/default, with its calibrated search weights; under a minute on a GPU)
python chorale_harmonizer.py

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

# More chorales, several stylistic variants per chorale
python chorale_harmonizer.py --num-chorales 10 --presets konservativ,ausgewogen,kuehn

# Another model, its own target directory; --extra adds the melodies of the
# chorales that are not in the model's data file
python chorale_harmonizer.py --model-dir models/NAME --output-dir output/NAME --extra

# Every setting with a random seed of its own: it comes out the same whatever
# else is generated in the same call
python chorale_harmonizer.py --seed 0

# A melody of your own, written in MuseScore (MusicXML) or as a text file
python chorale_harmonizer.py examples/morgenlied.musicxml --seed 0
```

Results land in `output/`: for each chorale `<n>-Bach.*` (original) and
`<n>-ChoraleHarmonizer.*` (generated), each as `.mid`, `.mp3`, `.mxl`, `.ly`
and `.pdf`. The MP3 is the MIDI played by MuseScore (`audio.py`; every file
is checked to be as long as its MIDI, and without MuseScore the export goes
on and says that the MP3 is missing). The scores carry the title and BWV
number of the chorale, key signature, pickup bar, voice names, the hymn text
under the soprano, repeat signs where Bach's score has them, chord symbols
above the staves and a harmonic analysis below them: the scale degree of
every beat with figured-bass numerals, and the cadence formula at the end of
each phrase (perfect, half, deceptive, plagal). A legend under the score
explains the signs and names the key; for a chorale in a church mode it says
how the degrees are read. `analyse.txt` in the output directory compares all
versions of a chorale line by line: the chord before each phrase ending,
the closing chord and the cadence formula, how many phrases close on the
same degree as Bach's setting, and the degrees of every beat. The console
names every chorale and closes with an overview of the chorales and their
files.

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
architecture described under Results, trained on the 366 chorales with
measured keys, with its calibrated search weights), and what it writes:
`output/` holds the five examples at `--seed 0` in the three presets, and
`output/eigene-melodien/` the example melody. With the versions named in
`requirements.txt`, `python chorale_harmonizer.py --presets
konservativ,ausgewogen,kuehn --seed 0` and `python chorale_harmonizer.py
examples/morgenlied.musicxml --seed 0` write them again note for note.

Run the test suite (no GPU and no model needed):

```bash
python tests.py
```

## Your own melodies

`chorale_harmonizer.py` also sets melodies that are not among Bach's
chorales: name one or more files, and it harmonizes them instead of the
test chorales. It reads two formats: MusicXML as MuseScore exports it
(`.musicxml`, `.mxl`) and a text file in the token format of the data set.
`examples/morgenlied.musicxml` and `examples/morgenlied.txt` hold the same
example melody in both formats, and `output/eigene-melodien/` holds what
the program makes of it.

From MuseScore to the PDF:

1. **Write the melody** as a single staff, or as the top staff of a score:
   time signature, pickup bar and key signature as usual. The grid is the
   sixteenth: no shorter note values, no triplets, no grace notes.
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
| `--repeats 1-14` | repeated section as notes from–to, counted from 1; `keine` drops the repeats of the file |
| `--text "Der Tag bricht an, ..."` | lyrics: one word per note, `-` after a syllable that continues, `_` for a note without a syllable; a second `--text` is the second pass of a repeat |
| `--title`, `--author` | header of the score |
| `--part N` | number or name of the part that carries the melody |
| `--transpose N` | shift melody and key by N semitones (upwards positive) |

The text format has one token per sixteenth, as in the data set: `C4` is
middle C, `B` the German h and `B-` the German b; `^` after a note is a
fermata, `_` holds the note, `R` is a rest, `|` a barline, `[:` and `:]`
enclose a repeated section. Lines `Titel:`, `Verfasser:` and `Text:` in
front are optional:

```
Titel: Der Tag bricht an
Text: Der Tag bricht an, die Nacht ver- geht, das Licht steigt aus den Wäl- _ dern; ...
Text: der Tau noch auf den Wie- sen steht und Ne- bel auf den Fel- _ dern.

4/4 G:major
[: D4 _ _ _ | G4 _ _ _ A4 _ _ _ B4 _ _ _ G4 _ _ _ | C5 _ _ _ B4 _ _ _ A4^ _ _ _ A4 _ _ _
 | B4 _ _ _ C5 _ _ _ D5 _ _ _ C5 _ _ _ | B4 _ A4 _ G4^ _ _ _ _ _ _ _ :] B4 _ _ _ | ...
```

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
| `bach-chorales/chorales-366-ties` (`config.TIES_DATA_FILE`) | as the main file, but a tied note in alto, tenor or bass is held instead of struck again |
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
  reach up to four beats and ends there (see Results). With the four-beat
  preview the decoder sees the end of the piece when the last note begins,
  and a single sample ends on the right chord by itself: on the major tonic
  in 83% of the major-key chorales (57% with a one-beat preview, Bach 80%).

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
length over the sum of both lengths. Two chorales are related when either
measure says so. From 0.80 upwards exactly the versions with the same title
or known as the same tune are joined; down to 0.76 two more pairs of one
tune follow and three pairs of hymns that share whole lines; below that,
different hymns grow together. Calling two tunes related in doubt costs a
few training chorales, while a leak distorts the measurement. The 366
chorales form 201 families; the split holds out 58 chorales and trains on
308.

The 15 chorales at the core of the held-out set are fixed by their
Riemenschneider numbers (`config.VAL_RIEMENSCHNEIDER`,
`config.TEST_RIEMENSCHNEIDER`), so they are the same in every data file.
Both copies of a chorale that the corpus contains twice always end up on
the same side, and `diff` and `spread` of the measuring tool count such a
chorale once. A model stores its split settings in `run_info.json` and keeps
the split it was trained with; `data_prep.split_leaks` lists the training
chorales whose melody is held out, and a test checks every pair of a
training and a held-out chorale on the data file.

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
   in root position on the final of the key) and so on, 31 rules in all.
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
the held-out chorales that are not among the fixed 15, compares the rate of
every event in the finished settings with Bach's rate, and adjusts each
weight until the two agree. Rule weights stay at or above zero; texture
weights may turn negative, which rewards a feature the search would
otherwise thin out (for example movement on the second eighth, or the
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
chord in the data). Like the other two rules about the final chord it is
calibrated per chorale with Bach's rate as an upper bound. It belongs to
models whose key token is measured: for a model with estimated keys the
weight stays zero, because the estimate names another final for 57
chorales. On the six Phrygian settings among the held-out chorales of the
default model the close in root position on the final rises from 4% of the
runs without the rule to 60% with it, and to 90% together with the search at
the phrase endings described next.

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

Seven features count what happens at the fermatas (`rules.ENDING_FEATURES`).
Like all weights of the search theirs are calibrated, and the target is
what the table lets one expect for the melodies of the calibration
chorales, not Bach's settings of them. The weights of the two models
measured under Results:

| Feature | Counts | Weight, default model | second model |
|---|---|---|---|
| `zeilenschluss_stufe`, `zeilenschluss_weg` | how improbable the ending chord and the route into it are by the table, in nats | 0, 0 | 0, 0 |
| `zeilenschluss_III_dur` | a phrase ending on the third degree in a major reading | 0 | 0 |
| `zeilenschluss_III_moll` | the same in a minor reading (the relative major) | 0.57 | 0.19 |
| `zeilenschluss_III_wiederholt` | the second and every further such ending in one setting; the target is the count for independent phrases times the factor by which Bach's settings differ from it | 0.00 | 0.19 |
| `zeilenschluss_weg_selten` | an ending inside the chorale that is reached by a route Bach takes in fewer than 2% of the endings of this kind | 0.28 | 0.13 |
| `teilschluss_weg_selten` | the same where a part of the chorale closes: in the last phrase and before a repeat sign | 1.51 | 0.02 |

None of them is a ban: what Bach does rarely becomes rare, not impossible.
The two features for rare routes have separate targets because Bach treats
the two kinds of place differently. Counted on the 314 training chorales of
the default model, each melody family against the table of all the others:
inside a chorale he reaches 123 of 1467 phrase endings (8.4%) by a route
the other melodies hardly show, but only 10 of 313 final chords (3.2%) and
none of the 152 endings before a repeat sign. Where a part closes he takes
the usual road.

Three weights stay at zero on both models. On average the search already
ends its phrases on more common chords and by more common routes than
Bach (on the calibration chorales of the default model 2.01 against 2.35
nats per ending for the chord and 2.97 against 3.25 for the route), and in a
major reading it ends on the third degree less often there than the table
expects; a weight above zero would make the endings plainer still. What
the settings lack sits at the ends of the distribution, so the table acts
through the two features for rare routes and through the targets of all
seven. The weights differ between the models because each one makes up
for what its model does differently from Bach: the default model needs a
strong weight where a part closes (without it 8.0% of these endings come by
a rare route where the table expects 2.3%; with it 3.5%), the second model
hardly any.

**Presets.** `--presets konservativ,ausgewogen,kuehn` shift the consensus
weight (`style_config.json`): from close to the harmonic majority to more
independent settings; `kuehn` also raises the pitch temperature. The search
weights are calibrated for `ausgewogen`, the default. The figures are under
Results.

## Measuring Bach-likeness

`bach_likeness.py` is the yardstick for every change. It harmonizes held-out
chorales and places each figure next to Bach's value on the same chorales
and next to Bach's own spread (5th to 95th percentile over random groups of
chorales of the same size). Rule score and texture features are part of the
search and therefore prove nothing; the control is the agreement with
Bach's own setting of the same melody, beat by beat (same chord root, same
pitch-class set, same bass note), and phrase by phrase (the chord a phrase
ends on).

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
  a tune in triple time. Its model trains on 315 chorales, among them the
  whole of set 1:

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
  draw from a single random stream. When a change makes the search resample
  once more in one chorale, the stream shifts and every later chorale comes
  out differently, although the change does not touch it. A rule that acts
  on the final chord alone seemed to cost 0.9 points of bass agreement that
  way; broken down by position, the agreement under the final note had
  risen and the loss sat in passages that were merely redrawn.
  `generate --seed-each` reseeds before every setting (from seed,
  Riemenschneider number and run), so two measurements differ only in the
  chorales where the change acts. Measurements with and without the option
  are not paired with each other.
- *Teacher-forced figures do not predict free generation.* Several model
  variants predict Bach's notes clearly better when they are shown Bach's
  setting up to that point, and their own settings are no closer to Bach,
  in one case further away. Models are judged by generated settings only.

## Results

All figures: full search with the preset `ausgewogen`, eight runs per
chorale from two seeds (`generate --seed-each`), each model with its own
calibrated weights. Bach's figure is that of his own settings of the same
chorales, in brackets his spread over random groups of the same size; an
arrow marks a figure outside it.

| Figure | Set 1: Bach (spread) | Set 1 | Set 2: Bach (spread) | Set 2 |
|---|---|---|---|---|
| Eighth-note motion (beats with an onset on the second eighth) | 49.9% (45.8–54.1) | 52.3% | 46.6% (45.5–54.5) | 49.4% |
| Onsets in A+T+B per 16 sixteenths | 13.61 (13.20–14.17) | 13.94 | 13.07 (13.11–14.22) | 13.90 |
| Dissonant sonority on the beat | 6.5% (7.6–10.4) | 9.2% | 6.7% (7.6–10.3) | 9.1% |
| Dissonant sonority on the off-beat eighth | 24.7% (20.6–25.1) | 23.3% | 23.1% (20.7–25.2) | 21.7% |
| Beat before a fermata without a tertian chord | 0.3% (0.0–1.6) | 0.6% | 0.3% (0.0–1.3) | 0.5% |
| Dissonance not resolved by step, weak position (per 100 sixteenths) | 0.50 (0.36–0.67) | 0.52 | 0.49 (0.35–0.67) | 0.51 |
| Dissonance not resolved by step, on the beat | 0.35 (0.22–0.41) | 0.33 | 0.25 (0.22–0.42) | 0.34 |
| Leap into a dissonance, weak position | 1.00 (0.83–1.29) | 1.13 | 0.80 (0.83–1.29) | 1.10 |
| Leap into a dissonance, on the beat | 0.32 (0.41–0.74) | 0.62 | 0.34 (0.39–0.75) | 0.56 |
| Final chord is the major tonic | 94.1% (90.0–98.1) | 98.8% ↑ | 100.0% (90.0–98.0) | 100.0% ↑ |
| Rule score per 100 sixteenths (median) | 4.22 (3.67–4.37) | 3.86 | 3.52 (3.67–4.36) | 3.82 |
| Bass moves by step | 62.3% (61.5–65.0) | 64.1% | 65.1% (61.6–65.0) | 64.3% |
| Repeated notes in the bass | 4.2% (2.9–4.1) | 3.1% | 3.2% (2.9–4.1) | 3.0% |
| Tonic triad in major-key chorales (share of beats) | 28.3% (27.7–32.5) | 29.1% | 26.5% (27.6–32.4) | 29.4% |
| Dominant triad in major-key chorales | 17.8% (16.8–20.4) | 20.3% | 17.3% (16.7–20.3) | 20.3% ↑ |
| Major triads in major-key chorales (all degrees) | 60.8% (59.5–66.3) | 64.9% | 60.3% (60.1–66.7) | 65.0% |
| Seventh chords on the beat | 15.7% (13.1–15.6) | 12.2% ↓ | 15.0% (13.1–15.6) | 11.3% ↓ |
| Chord change from beat to beat | 81.2% (79.7–83.5) | 82.3% | 83.3% (79.8–83.4) | 82.1% |
| Root falls a fifth into the fermata | 61.2% (45.6–57.1) | 53.8% | 53.6% (46.1–57.8) | 54.4% |
| Phrase endings on the third degree, major | 2.9% (1.8–7.9) | 8.0% ↑ | 10.4% (1.6–8.0) | 3.7% |
| Phrase endings on the third degree, minor | 14.1% (13.8–23.9) | 16.0% | 24.4% (14.2–23.4) | 31.7% ↑ |
| Settings with two or more such endings, major | 4.5% (0–13.8) | 18.8% ↑ | 26.3% (0–13.8) | 4.6% |
| Settings with two or more such endings, minor | 13.0% (11.8–38.1) | 22.8% | 28.6% (11.8–38.5) | 49.4% ↑ |
| Phrygian chorales: close in root position on the final | 100% (75–100) | 89.6% | 100% (80–100) | 100% |
| Phrygian chorales: this close, reached as Bach reaches it | 83.3% (50–100) | 41.7% ↓ | 75.0% (50–100) | 73.4% |
| Motion of the lower voices in the first phrase | 43.8% (41.3–53.0) | 54.1% ↑ | 41.0% (41.0–53.2) | 48.8% |
| Bass onset on the second eighth in the first two beats | 27.9% (21.2–36.5) | 38.5% ↑ | 20.6% (20.6–36.3) | 34.6% |
| **Control:** same root / pitch-class set / bass as Bach's setting, per beat | – | 61.5% / 42.8% / 50.7% | – | 58.4% / 41.3% / 48.3% |
| **Control:** phrase ending on Bach's chord | – | 73.2% | – | 72.1% |

"Minor" includes the Dorian and Phrygian chorales, which are read as minor.
"As Bach reaches it" means from the first or second degree of the tonal
reading or from the secondary dominant, which covers 24 of his 29 Phrygian
settings. Bach's own figures can lie outside his spread: tunes that Bach
set several times are not a random group of chorales.

- *Texture, dissonance and voice leading* lie inside Bach's spread on both
  sets. Where Bach's own figure on these melodies lies outside his spread
  (fewer dissonant beats, fewer leaps into a dissonance), the settings stay
  at his corpus-wide rate, as the calibration intends.
- *No row lies outside Bach's spread on both sets* except two: the final
  chord is the major tonic slightly more reliably than in Bach (the closing
  rule), and seventh chords on the beat are rarer (a search weight can raise
  their share, but not put them where Bach puts them).
- *Phrase endings on the third degree* depend on the melodies. In major
  they are too frequent on set 1, where Bach rarely uses them, and below
  Bach on set 2, where he uses them often; measured against what Bach does
  at such places in the training chorales the model is right, so no weight
  is calibrated for it. In minor they are inside Bach's spread on set 1 and
  too frequent on set 2, where the search amplifies what the single samples
  already overdo.
- *The control figures* stay below what Bach agrees with himself: two Bach
  settings of the same melody agree on 68.7% of the roots, 51.5% of the
  pitch-class sets and 59.5% of the bass notes (`bach_likeness.py
  bach-vs-bach`, 228 pairs). The figures of the two sets are not comparable
  with each other, because Bach agrees with himself to a different degree
  on different melodies.

The default model was split with the n-gram measure alone: six of its
training chorales are versions of a melody in set 1. A model trained with
the current configuration (both measures) agrees with Bach on the 51
chorales both hold out as often (+0.1 / +0.6 / 0.0 points for root, pitch-class set and
bass, +0.7 for the phrase endings, all within the noise); on the 16
affected chorales the leak is worth about three points, over the whole set
about one.

**What the search adds.** Single samples of the same models without the
search (`--mode raw`, four per chorale), against the full search:

| | Set 1: single samples | Set 1: search | Set 2: single samples | Set 2: search |
|---|---|---|---|---|
| Same root / pitch-class set / bass as Bach | 58.5% / 40.1% / 48.6% | 61.5% / 42.8% / 50.7% | 54.8% / 37.4% / 44.9% | 58.4% / 41.3% / 48.3% |
| Phrase ending on Bach's chord | 67.5% | 73.2% | 67.2% | 72.1% |
| Phrygian chorales: close in root position on the final | 6.2% | 89.6% | 60.9% | 100% |

The look-ahead, the steered proposal and the phrase-ending features, on
top of the calibrated search with the closing rule, raise the control
figures by +0.7 / +0.7 / +0.2 / +0.5 points on set 1 and +0.7 / +0.6 / +0.4 /
+1.4 on set 2 (root, pitch-class set, bass, phrase ending); the Phrygian
settings of set 1 close on their final in 43 instead of 29 of 48 runs and
reach it by one of Bach's routes in 20 instead of 3.

**The model.** Every variant on the 343 chorales with estimated keys and
the melody split, validated on 46 chorales; agreement is the share of beats
with Bach's chord root on 51 held-out chorales, in single samples and in
the search with one fixed set of weights (so the last column compares
models, not calibrations):

| Variant | Note accuracy | Same root, single samples | Same root, search |
|---|---|---|---|
| Voices in the order S A T B, no preview | 0.642 | 49.0% | – |
| Bass before the inner voices (S B A T) | 0.662 | 50.1% | – |
| S B A T, preview one beat ahead | 0.682 | 55.3% | 58.5% |
| S B A T, preview two beats ahead | 0.680 | 56.9% | – |
| S B A T, preview one bar ahead | 0.664 | 56.1% | – |
| S B A T, previews one and two beats ahead | 0.691 | 56.6% | 59.8% |
| S B A T, previews one, two and four beats ahead | 0.701 | 59.8% | 62.4% |
| S B A T, previews one, two, four and eight beats ahead | 0.701 | 59.0% | – |
| **S B A T, previews one, two and four beats ahead, position in bar and phrase** | **0.708** | **59.7%** | **62.9%** |

The bass before the inner voices cuts parallels with the bass from 0.49 to
0.10 per 100 sixteenths in single samples. The position in bar and phrase
adds about 1.5 points of bass agreement at every preview length. The step
to three previews does not come from the longer sequences: the one-beat
format with as many optimizer steps predicts Bach's notes better (0.697)
and writes no closer to Bach (57.9% in the search). The default model is
this architecture on the 366 chorales with measured keys (note accuracy
0.707).

Measured without gain, and therefore not used:

- in the model: training without label smoothing (better teacher-forced,
  worse in free generation: 47% instead of 50% of the roots); corrupting the
  decoder input with the model's own predictions instead of random notes
  (three points more agreement in single samples, worse voice leading: the
  bass moves by step in 59% instead of 65%); a learned cross-attention bias
  by distance to the melody position, the encoder state of the current
  melody position or the sounding note of every voice with its age added to
  the decoder input (`aligned_model.py`); a harmony token per beat,
  predicted before the voices (no more agreement, bass −1.3 points); eight
  attention heads instead of four; more optimizer steps;
- in the data: the 23 rescued chorales (−0.6 / −0.3 / −1.0 points against
  the 343 alone, within the noise of two trainings); measured instead of
  estimated keys bring no more agreement per beat (−0.8 / 0.0 / −0.4) but the
  right close: on the tonic in every major and minor run, and with the
  closing rule on the final of the Phrygian settings; tied notes held in the
  data (`chorales-366-ties`: the model then sets the suspensions Bach
  prepares with a tie, but holds notes across the barline far too often,
  14.7 per 100 bars against 6.2 in Bach's settings of the same chorales, the
  alto alone 9.4 against 3.4, and closes the Phrygian settings on the final
  in 19 instead of 34 of 48 runs); an embedding that marks the phrase before
  a repeat sign (`ALIGN_REPEAT`: Bach's chord there in 217 instead of 213 of
  264 runs, all control figures slightly lower);
- in the search: a likelihood term (rewards held notes and thins out the
  texture); the harmonic-bigram and texture style terms of `style_model.py`;
  voting on the bass note in addition to the chord; 64 instead of 32
  particles; a weight for seventh chords (Bach's share, but less agreement
  on the bass); no consensus under the fermatas (the Phrygian close succeeds
  in 47 of 48 runs, but the phrase endings match Bach's chord 1.3 to 1.5
  points less often and the third degree becomes more frequent); no
  consensus under the final note alone; self-distillation, fine-tuning the
  model on its own search results (+0.2 / +0.8 / −0.2 points, within the
  noise); a phrase-wise best-of-N selection with a repair loop instead of
  the particle search;
- for the beginning, which every model sets with more movement than Bach:
  a feature for the opening or for the weight of the beat in the bar. No row
  about the beginning or the beat lies outside Bach's spread on both sets,
  and two training runs that differ only in the split differ there by six
  to ten points.

**Presets.** Against `ausgewogen`, eight runs per preset and set, in pairs
(points, in brackets the range over melody families):

| | Set 1 `konservativ` | Set 1 `kuehn` | Set 2 `konservativ` | Set 2 `kuehn` |
|---|---|---|---|---|
| Same root | +0.6 (+0.2 to +1.1) | −1.8 (−2.9 to −0.8) | +0.8 (+0.2 to +1.3) | −1.7 (−2.2 to −1.1) |
| Same pitch-class set | +0.8 (+0.3 to +1.5) | −2.0 (−2.9 to −1.1) | +0.8 (+0.3 to +1.3) | −2.3 (−3.0 to −1.7) |
| Same bass | +0.7 (−0.1 to +1.4) | −1.3 (−2.2 to −0.6) | +0.6 (0.0 to +1.1) | −1.7 (−2.3 to −1.0) |
| Phrase ending on Bach's chord | +0.1 (−1.1 to +1.7) | −0.2 (−2.5 to +2.0) | +0.2 (−1.0 to +1.3) | −1.9 (−3.3 to −0.6) |
| Phrygian settings closing on the final (`ausgewogen`: 43 of 48 on set 1, 64 of 64 on set 2) | 32 of 48 | 48 of 48 | 62 of 64 | 63 of 64 |
| This close, reached as Bach reaches it (`ausgewogen`: 20 and 47) | 14 | 28 | 44 | 46 |
| Major triads in major-key chorales (`ausgewogen`: 64.9% and 65.0%; Bach 60.8% and 60.3%) | 66.9% ↑ | 62.2% | 65.8% | 62.7% |
| Motion of the lower voices in the first phrase (`ausgewogen`: 54.1% ↑ and 48.8%; Bach 43.8% and 41.0%) | 52.2% | 60.9% ↑ | 47.6% | 54.9% ↑ |

`konservativ` gains 0.6 to 0.8 points, but on each set one of the two seeds
shows nothing on its own, its harmony is plainer, and it loses part of the
Phrygian close on set 1, because the phrase-ending weights are calibrated
for `ausgewogen`. `kuehn` costs about two points and moves more than Bach on
both sets. The default is `ausgewogen`.

**Known limitations.**

- *Parallel fifths and octaves between soprano and bass.* The search weighs
  parallels with one weight for all pairs of voices. In sum the settings
  have Bach's rate (0.20 per 100 sixteenths on set 1 and 0.14 on set 2
  against 0.19 in the 366 chorales), so that weight is zero. They stand in
  other voices, though: Bach's mostly between soprano and tenor, alto and
  tenor or alto and bass, those of the settings between soprano and bass
  and between tenor and bass. Inside a phrase Bach writes a parallel
  between the outer voices eight times in 366 chorales; one setting in six
  or seven on set 1 contains one, one in ten on set 2. The sampling penalty
  (`config.PARALLEL_PENALTY`) leaves those of which the model is nearly
  certain. A feature for the outer voices alone, calibrated like the
  others, would be the next step. What else a harmony teacher marks in the
  settings, Bach allows himself as often: the leading note doubled in a
  dominant chord, voice crossings, leaps of a seventh.
- *The Phrygian close of the Passion melody.* The model has seen no
  Phrygian setting of this tune. Its six settings in set 1 close on the
  final in 43 of 48 runs, by one of Bach's cadences in 20 (Bach: five of his
  six). Set 2's three other Phrygian tunes close on the final in all runs.
  With `konservativ` it is 32 of 48.
- *The third degree after the leading note in major.* Where a phrase of a
  major-key melody ends on the leading note, the default model closes on
  the dominant of the relative minor in about every second case. Bach does
  so in a third of such endings in the 366 chorales, but in 2 of 21 in set 1
  and in 44% in set 2. Measured against the training chorales the model is
  right, so no weight can be calibrated for it.
- *The third degree in minor on set 2* is too frequent (31.7% of the
  endings against Bach's 24.4%; half of the settings have two or more such
  endings). The search amplifies what the single samples already overdo.
- *Before a repeat sign* the Passion melody is led into the repeat on the
  fourth degree of its tonal reading (the second degree in its two
  major-key settings) in 11 of 56 runs; Bach never does.
- *The beginning* has more movement than Bach's settings of the same
  chorales (motion of the lower voices in the first phrase 54.1% on set 1
  and 48.8% on set 2, Bach 43.8% and 41.0%).
- *No note is held across a barline.* In the main data file a note that
  Bach ties is struck again (810 notes in alto, tenor and bass, 603 of them
  across a barline), and the model writes what it has seen. A suspension
  that Bach prepares with a tie is therefore struck again where it sounds,
  and so is Bach's own version in `output/`. `excerpts.py --bach-file
  bach-chorales/chorales-366-ties` takes Bach's version with his ties.
- *No rule on voice ranges.* In 6.5% of the runs on set 1 and 8.1% on set 2
  a lower voice leaves the range Bach uses in the 366 chorales (alto f to
  d'', tenor c to a', bass C to e'), by up to three semitones and mostly
  the tenor at the top. On average the ranges match Bach's.

**Training.** One run of 60 epochs takes 35 to 40 minutes on a 16 GB
consumer GPU with the 366 chorales. Training stops early once the
validation note accuracy has not risen by 0.001 above its best value for
eight epochs (`EARLY_STOP_PATIENCE`, `EARLY_STOP_MIN_DELTA`); replayed on
seven learning curves this ends between epoch 52 and 60, at most 0.001 below
the accuracy of the last epoch. The learning rate follows a cosine schedule
over 60 epochs, and the curve only flattens when the rate is close to zero;
a patience of three to five epochs would stop as early as epoch 35 and lose
up to 0.9 points. Batches are built by token budget (`BUCKET_MAX_TOKENS =
12000`, 602 steps and 35 s per epoch, 4.7 GB allocated). Larger budgets fill
the memory and take the same time, because whole chorales of up to 5450
tokens dominate and attention costs the square of the length, and with
fewer steps the model learns less per epoch.

## Tools

| Command | Purpose |
|---|---|
| `python train_model.py --model-dir models/NAME --set KEY=VALUE` | one training run into its own directory, with configuration overrides recorded in `run_info.json`; never overwrites a finished model |
| `python measure_rule_weights.py --model-dir models/NAME --write` | calibrate the search weights of a model against Bach; rerun after every retraining (`--warm` starts from the current weights and needs fewer rounds; `--only NAME,...` adjusts the named features and leaves the other weights as stored) |
| `python bach_chorales.py --out FILE [--estimated-keys] [--without-rescued] [--hold-ties] [--max-chorales N] [--index-only] [--overwrite]` | build a data file and its index of chorales from the music21 corpus; an existing file is only replaced with `--overwrite`. `--estimated-keys` writes music21's key estimate instead of the measured key, `--without-rescued` the 343 chorales that fit as they stand; both together give the content of `config.LEGACY_DATA_FILE`. `--hold-ties` holds a tied note of alto, tenor or bass instead of striking it again |
| `python melody_input.py FILE [--key G:dorian] [...]` | read and check a melody of your own without harmonizing it (see Your own melodies) |
| `python key_suggestion.py` | how often the key proposed for a melody without a setting is the key measured on Bach's setting, by mode (each melody family predicted from the others) |
| `python excerpts.py OUT --chorale N --phrases A-B NAME=FILE:PRESET ...` | listening excerpts: cuts the same phrases out of stored settings (`saetze.json`) and writes one score with Bach's setting and the named versions underneath each other, beat under beat and with the bar numbers of the full score, one MIDI with the versions in sequence and one MIDI per version, each with its MP3. `--blind SEED` labels the versions A, B in drawn order and keeps the key in `aufloesung/`; `--bach-file bach-chorales/chorales-366-ties` takes Bach's setting from the data file with ties, so that his version holds the notes he ties |
| `python audio.py FILE.mid ...` | render MIDI files to MP3 with MuseScore and check that each MP3 is as long as its MIDI |
| `python self_distill.py generate` / `train` | self-distillation: fine-tune a model on its own search results, with Bach's settings as anchors (`--set MODEL_DIR=... --set DISTILL_FILE=... --set DISTILL_MODEL_DIR=...`); measured without gain (see Results) |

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
| `config.py` | every path and hyperparameter |
| `token_format.py` | the token format of source and setting, and its readers |
| `music_tokenizer.py` | token strings ↔ ids, preview tokens |
| `data_prep.py` | dataset loading, index of chorales, melody families and splits, voice order, preview format, tokenization, phrase augmentation |
| `aligned_model.py` | T5 with the position in bar and phrase (`ALIGN_METRIC`); loads either model class |
| `training.py` | model construction, weighted loss, length-bucketed batches, metrics |
| `train_model.py` | experiment runner (own directory per run, overrides, run log) |
| `rules.py` | rule engine (`RuleState`), rule and texture weights, features of the phrase endings; no torch |
| `phrase_endings.py` | Bach's table of phrase endings (closing chord and the route into it), counted on the training chorales of a model |
| `generation.py` | particle search, `ChoraleHarmonizer`, output of the examples |
| `harmony.py` | keys and modes, spelling, chord classification, dissonance, Roman numerals, cadence formulas |
| `analysis.py` | harmonic analysis of a setting: degrees per beat, phrase endings, comparison of several versions (`analyse.txt`) |
| `notation.py` | score layout and export: MusicXML, MIDI, LilyPond, PDF, chord symbols, hymn text, repeats, analysis under the staves |
| `audio.py` | MP3 from MIDI with MuseScore; reads the length of both files to check them |
| `bach_likeness.py` | measurement against Bach's spread and Bach's own settings |
| `measure_rule_weights.py` | calibration of the search weights |
| `style_model.py`, `style_config.json` | presets; harmonic-bigram and texture terms (switched off: no gain with the particle search) |
| `self_distill.py` | self-distillation |
| `excerpts.py` | listening excerpts: the same phrases of a chorale in several versions, as score, MIDI and MP3 |
| `examples/` | an example melody for the input of your own melodies, as MusicXML and as text |
| `tests.py` | 189 tests: dataset builder (also against the real corpus), keys and modes, tied notes and repeat signs, rules, calibration against Bach, the tables of the phrase endings (counted from training chorales only) and their features in the search, search on a stub model, model formats, splits and melody families, measuring tool, harmonic analysis, export and MP3, own melodies, listening excerpts |

## Relation to the reference projects

| | DeepBach (Hadjeres et al.) | constraint-transformer-bach | ChoraleHarmonizer |
|---|---|---|---|
| Generation | iterative pseudo-Gibbs resampling | causal transformer with constraints | one left-to-right pass of 32 particles, reweighted and resampled every beat |
| Melody context | local windows around each time step | past context of the interleaved stream | full melody in a bidirectional encoder, plus explicit previews of the soprano one, two and four beats ahead and the position in bar and phrase in the decoder |
| Voice leading | learned only | learned only | learned, then steered by 31 rules and 17 features of texture and phrase endings whose weights are calibrated to Bach's own rates |
| Evaluation | listening | loss and accuracy | distribution of musical features against Bach's spread, and agreement with Bach's own setting as control |
