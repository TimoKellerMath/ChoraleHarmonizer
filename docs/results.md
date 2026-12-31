# Results

The measurements behind the [README](../README.md): the settings beside Bach's,
what the search and the steps after it add, the variants of the model, what was
measured without gain, the melodies that `compose.py` invents with their types
and poems, the harmony a melody suggests, and what the options for single lines,
single beats and all stanzas do. How the yardstick works is described there under
"Measuring Bach-likeness"; paths are relative to the root of the repository.

**Two sets of held-out chorales.** *Set 1* are the 52 chorales that the default
model holds out, *set 2* are 51 chorales of 17 other melody families, held out by
a second model of the same recipe (the README names both). "The default model"
below means figures on set 1, "the second model" figures on set 2.

**Ranges.** Unless something else is said, a difference is followed by its 5 to
95% range over melody families (paired bootstrap), and a figure of Bach's by his
spread, the 5 to 95% range over random groups of as many of his chorales. An arrow
marks a figure outside that spread. A difference counts when its range excludes
zero.

**Contents.** [The settings](#the-settings-beside-bachs) ·
[Mending, the first phrase, ties](#mending-single-places-in-a-finished-setting) ·
[The model](#the-model) · [Measured without gain](#measured-without-gain) ·
[The harmony a melody suggests](#the-harmony-a-melody-suggests) ·
[Inventing melodies](#inventing-melodies) · [Types](#types-of-melodies) ·
[Poems](#poems) · [Known limitations](#known-limitations)

## The settings beside Bach's

Full program with the preset `ausgewogen`, eight runs per chorale from two seeds
(`bach_likeness.py generate --seed-each`), each model with its own calibrated
weights. Bach's figure is that of his own settings of the same chorales.

| Figure | Set 1: Bach (spread) | Set 1 | Set 2: Bach (spread) | Set 2 |
|---|---|---|---|---|
| Eighth-note motion (beats with an onset on the second eighth) | 49.9% (45.8–54.1) | 51.7% | 46.6% (45.5–54.5) | 49.3% |
| Onsets in A+T+B per 16 sixteenths | 13.61 (13.20–14.17) | 13.70 | 13.07 (13.11–14.22) | 14.02 |
| Dissonant sonority on the beat | 6.5% (7.6–10.4) | 8.7% | 6.7% (7.6–10.3) | 9.2% |
| Dissonant sonority on the off-beat eighth | 24.7% (20.6–25.1) | 23.7% | 23.1% (20.7–25.2) | 22.7% |
| Beat before a fermata without a tertian chord | 0.3% (0.0–1.6) | 0.7% | 0.3% (0.0–1.3) | 0.6% |
| Dissonance not resolved by step, weak position (per 100 sixteenths) | 0.50 (0.36–0.67) | 0.51 | 0.49 (0.35–0.67) | 0.51 |
| Dissonance not resolved by step, on the beat | 0.35 (0.22–0.41) | 0.32 | 0.25 (0.22–0.42) | 0.28 |
| Leap into a dissonance, weak position | 1.00 (0.83–1.29) | 1.06 | 0.80 (0.83–1.29) | 1.15 |
| Leap into a dissonance, on the beat | 0.32 (0.41–0.74) | 0.58 | 0.34 (0.39–0.75) | 0.56 |
| Final chord is the major tonic, major-key chorales | 94.1% (90.0–98.1) | 99.5% ↑ | 100.0% (90.0–98.0) | 100.0% ↑ |
| Rule score per 100 sixteenths (median) | 4.22 (3.67–4.37) | 3.70 | 3.52 (3.67–4.36) | 3.77 |
| Bass moves by step | 62.3% (61.5–65.0) | 63.2% | 65.1% (61.6–65.0) | 64.1% |
| Repeated notes in the bass | 4.2% (2.9–4.1) | 3.1% | 3.2% (2.9–4.1) | 3.1% |
| Tonic triad in major-key chorales (share of beats) | 28.3% (27.7–32.5) | 30.0% | 26.5% (27.6–32.4) | 28.9% |
| Dominant triad in major-key chorales | 17.8% (16.8–20.4) | 20.5% ↑ | 17.3% (16.7–20.3) | 21.0% ↑ |
| Major triads in major-key chorales (all degrees) | 60.8% (59.5–66.3) | 65.8% | 60.3% (60.1–66.7) | 64.6% |
| Seventh chords on the beat | 15.7% (13.1–15.6) | 12.0% ↓ | 15.0% (13.1–15.6) | 11.5% ↓ |
| Chord change from beat to beat | 81.2% (79.7–83.5) | 82.0% | 83.3% (79.8–83.4) | 82.0% |
| Root falls a fifth into the fermata | 61.2% (45.6–57.1) | 55.9% | 53.6% (46.1–57.8) | 53.5% |
| Phrase endings on the third degree, major | 2.9% (1.8–7.9) | 7.2% | 10.4% (1.6–8.0) | 3.3% |
| Phrase endings on the third degree, minor | 14.1% (13.8–23.9) | 15.5% | 24.4% (14.2–23.4) | 32.1% ↑ |
| Settings with two or more such endings, major | 4.5% (0–13.8) | 10.8% | 26.3% (0–13.8) | 2.6% |
| Settings with two or more such endings, minor | 13.0% (11.8–38.1) | 20.1% | 28.6% (11.8–38.5) | 53.0% ↑ |
| Phrygian chorales: close in root position on the final | 100% (75–100) | 95.8% | 100% (80–100) | 100% |
| Phrygian chorales: this close, reached as Bach reaches it | 83.3% (50–100) | 43.8% ↓ | 75.0% (50–100) | 67.2% |
| Motion of the lower voices in the first phrase | 43.8% (41.3–53.0) | 49.5% | 41.0% (41.0–53.2) | 49.1% |
| Bass onset on the second eighth in the first two beats | 27.9% (21.2–36.5) | 35.2% | 20.6% (20.6–36.3) | 35.3% |
| **Control:** same root / pitch-class set / bass as Bach's setting, per beat | – | 61.6% / 43.0% / 50.9% | – | 58.2% / 41.2% / 48.5% |
| **Control:** phrase ending on Bach's chord | – | 73.9% | – | 72.0% |

"Minor" includes the Dorian and Phrygian chorales, which are read as minor. "As
Bach reaches it" means from the first or second degree of the tonal reading or
from the secondary dominant, which covers 24 of his 29 Phrygian settings. Bach's
own figures can lie outside his spread: tunes that he set several times are not a
random group of chorales.

- *Texture, dissonance and voice leading* lie inside Bach's spread on both sets.
  Where Bach's own figure on these melodies lies outside it (fewer dissonant
  beats, fewer leaps into a dissonance), the settings stay at his corpus-wide
  rate, as the calibration intends.
- *Three rows lie outside on both sets.* The final chord is the major tonic
  slightly more reliably than in Bach (the closing rule), dominant triads in major
  are a little too frequent, and seventh chords on the beat are rarer. A weight can
  raise their share, but not put them where Bach puts them.
- *Phrase endings on the third degree* depend on the melodies. In minor they are
  inside Bach's spread on set 1 and too frequent on set 2, where the search
  amplifies what the single samples already overdo.
- *The control figures* stay below what Bach agrees with himself: two of his
  settings of the same melody agree on 68.7% of the roots, 51.5% of the pitch-class
  sets and 59.5% of the bass notes (`bach_likeness.py bach-vs-bach`, 228 pairs). The
  figures of the two sets are not comparable with each other, because Bach agrees
  with himself to a different degree on different melodies.

**What the search adds.** Single samples of the same models without the search
(`--mode raw`, four per chorale), against the full program:

| | Set 1: single samples | Set 1: program | Set 2: single samples | Set 2: program |
|---|---|---|---|---|
| Same root / pitch-class set / bass as Bach | 58.5% / 40.1% / 48.6% | 61.6% / 43.0% / 50.9% | 54.8% / 37.4% / 44.9% | 58.2% / 41.2% / 48.5% |
| Phrase ending on Bach's chord | 67.5% | 73.9% | 67.2% | 72.0% |
| Phrygian chorales: close in root position on the final | 6.2% | 95.8% | 60.9% | 100% |

### Phrase endings

The search knows Bach's table of phrase endings (README, "How it works") and acts
on an ending before it is written. Look-ahead, steered proposal and the features of
the endings together, on top of the calibrated search with the closing rule, change
the control figures by +0.7 / +0.7 / +0.2 / +0.5 points on set 1 and by +0.7 / +0.6 /
+0.4 / +1.4 on set 2 (root, pitch-class set, bass, phrase ending; only the last one
excludes zero, +0.1 to +2.8). One beat before the fermata the default model agrees
with Bach on 73.5 instead of 70.7% of the roots, which is where the look-ahead acts.

The clear result is the Phrygian close. All six Phrygian settings of set 1 belong to
one tune, of which the training set holds no Phrygian setting (48 runs each):

| | closes in root position on the final | reached as Bach reaches it | no particle offers the close |
|---|---|---|---|
| neither | 29 | 3 | 19 |
| steered proposal alone | 41 | 2 | 3 |
| look-ahead alone | 27 | 5 | 21 |
| both | 39 | 11 | 5 |
| both, with the calibrated features | 43 | 20 | – |

The proposal makes the particles offer the chord, but at the last moment. The
look-ahead alone only weighs what the particles happen to offer. Together they steer
the beat before the fermata as well, and Bach's formula appears. On set 2 (three
other Phrygian tunes) the close is there with and without the two.

*Each model keeps its own calibration.* With the phrase-ending weights of the second
model, the default model agrees less often with Bach's bass (−0.7 points, −1.4 to
−0.1), and rare routes return where a part of the chorale closes (8.3 instead of
3.4%).

### Presets

Eight runs per preset and set, in pairs against `ausgewogen`, measured before the
finished setting is mended (points):

| | Set 1 `konservativ` | Set 1 `kuehn` | Set 2 `konservativ` | Set 2 `kuehn` |
|---|---|---|---|---|
| Same root | +0.6 (+0.2 to +1.1) | −1.8 (−2.9 to −0.8) | +0.8 (+0.2 to +1.3) | −1.7 (−2.2 to −1.1) |
| Same pitch-class set | +0.8 (+0.3 to +1.5) | −2.0 (−2.9 to −1.1) | +0.8 (+0.3 to +1.3) | −2.3 (−3.0 to −1.7) |
| Same bass | +0.7 (−0.1 to +1.4) | −1.3 (−2.2 to −0.6) | +0.6 (0.0 to +1.1) | −1.7 (−2.3 to −1.0) |
| Phrase ending on Bach's chord | +0.1 (−1.1 to +1.7) | −0.2 (−2.5 to +2.0) | +0.2 (−1.0 to +1.3) | −1.9 (−3.3 to −0.6) |
| Phrygian settings closing on the final (`ausgewogen`: 43 of 48 and 64 of 64) | 32 of 48 | 48 of 48 | 62 of 64 | 63 of 64 |
| Major triads in major-key chorales (`ausgewogen`: 64.9% and 65.0%; Bach 60.8% and 60.3%) | 66.9% ↑ | 62.2% | 65.8% | 62.7% |
| Motion of the lower voices in the first phrase (`ausgewogen`: 54.1% ↑ and 48.8%; Bach 43.8% and 41.0%) | 52.2% | 60.9% ↑ | 47.6% | 54.9% ↑ |

`konservativ` gains 0.6 to 0.8 points, but on each set one of the two seeds shows
nothing on its own, its harmony is plainer, and it loses part of the Phrygian close
on set 1, because the phrase-ending weights are calibrated for `ausgewogen`. `kuehn`
costs about two points and moves more than Bach on both sets. The default is
`ausgewogen`.

## Mending single places in a finished setting

Three things happen in the settings that Bach hardly ever does: soprano and bass, or
tenor and bass, move in parallel fifths or octaves inside a phrase, and a lower voice
leaves the range Bach uses in the 366 chorales (alto f to d'', tenor c to a', bass C to
e'). The rule engine counts each of them by itself (`parallelen_aussenstimmen`,
`parallelen_tenor_bass`, `umfang`).

**A weight for the outer voices does not work.** Calibrated on set 1 like the others
(1.86) it brings the settings with such a parallel from 15.4 to 2.9%, but the root then
agrees with Bach less often (−0.60 points, −1.18 to −0.03), and pitch-class set, bass and
phrase endings lean the same way. The reason lies in the order of writing. When the
parallel happens, the chord before it stands already, and the model puts more than 99%
on the wrong bass note at 64 of 69 such places. The search can only prefer particles
that chose another harmony a beat earlier, often another cadence.

**So the finished setting is mended instead** (`revision.py`). Around each place a window
of one to six beats opens, everything before and after it stays. The model writes the
window 31 times anew; only versions count that leave the setting with fewer such places,
and with no more of the other two kinds than before. A version is weighed by how probable
the next two beats of the standing setting are after it, by the weights of the search,
and by a price for every beat whose chord changes: what a particle pays in the search
when no other particle shares its chord. Without this price every third beat in a window
changed its harmony, and with it went 0.09 points of root agreement. The smallest window
with a version at least as good as the standing one is taken. A setting without such a
place is not touched.

Measured on the same settings before and after, eight per chorale (points):

| Rule | Set | Settings with such a place (Bach) | Chord root | Pitch-class set | Bass note |
|---|---|---|---|---|---|
| Tenor and bass | 1 | 9.1 → 0.2% (2.2) | 0.00 (−0.02 to +0.02) | +0.01 (0.00 to +0.03) | 0.00 (−0.01 to 0.00) |
| | 2 | 9.6 → 0.0% | 0.00 (−0.02 to +0.01) | 0.00 (−0.02 to +0.01) | 0.00 (−0.01 to +0.01) |
| Soprano and bass | 1 | 15.4 → 0.0% (1.6) | −0.03 (−0.05 to −0.02) | −0.07 (−0.12 to −0.02) | +0.01 (−0.03 to +0.07) |
| | 2 | 10.5 → 0.0% | −0.02 (−0.05 to 0.00) | 0.00 (−0.05 to +0.04) | 0.00 (−0.06 to +0.03) |
| Range | 1 | 6.5 → 1.0% (0) | 0.00 (−0.01 to +0.02) | 0.00 (−0.03 to +0.03) | +0.01 (−0.01 to +0.04) |
| | 2 | 8.1 → 0.5% | −0.01 (−0.03 to +0.02) | −0.03 (−0.07 to 0.00) | −0.02 (−0.06 to +0.02) |
| All three | 1 | 15.4, 9.1, 6.5 → 0.0, 0.2, 1.0% | −0.03 (−0.06 to −0.01) | −0.05 (−0.11 to 0.00) | +0.02 (−0.03 to +0.08) |
| | 2 | 10.5, 9.6, 8.1 → 0.0, 0.0, 0.5% | −0.03 (−0.07 to +0.01) | −0.02 (−0.10 to +0.04) | −0.02 (−0.09 to +0.03) |

The agreement of the phrase endings does not change anywhere, and no figure of the
yardstick leaves Bach's spread. Because all other settings stay the same, this comparison
sees hundredths of a point: 0.07 points are 15 of 21,600 beats. The settings then have
fewer parallels than Bach allows himself between these voices, not his rate: a place is
mended wherever it is found. Settings of invented melodies are mended just as well.

### A calmer first phrase

Bach begins calmly and grows livelier: in the 366 chorales a lower voice moves on the
second eighth of 47.0% of the beats of the first phrase, then of 50.5, 52.7 and 55.7% in
the second, third and fourth. Single samples of the default model begin as he does
(48.3%). The search rewards movement in the whole chorale alike and lifts the first
phrase to 54.9%. The feature `einsatz_achtel_zeile1` counts these onsets in the first
phrase once more by themselves; its target is what Bach's first phrases in the training
chorales let one expect for the melodies at hand. Calibrated alone, on top of the other
weights, it gets 0.06 on set 1 and −0.02 on set 2, where nothing was wrong.

| Beats of the first phrase with movement | Bach (spread) | Without | With the feature | Difference |
|---|---|---|---|---|
| Set 1 | 43.8% (41.3–53.0) | 54.1% ↑ | 49.5% | −4.6 (−7.5 to −2.3) |
| Set 2 | 41.0% (41.0–53.2) | 48.8% | 49.1% | +0.3 (−1.7 to +2.6) |

| Agreement with Bach, points | Chord root | Pitch-class set | Bass note | Phrase ending |
|---|---|---|---|---|
| Set 1 | +0.1 (−0.5 to +0.6) | +0.2 (−0.3 to +0.7) | +0.1 (−0.4 to +0.6) | +0.7 (−0.3 to +1.7) |
| Set 2 | −0.1 (−0.7 to +0.4) | 0.0 (−0.5 to +0.4) | +0.2 (−0.2 to +0.8) | 0.0 (−0.8 to +0.8) |

On set 1 the bass in the first two beats comes inside Bach's spread as well. A third seed
confirms the effect there (−5.7 points, −7.9 to −3.7). One side effect: with the calmer
first phrase more settings of the default model leave Bach's range (6.4 to 8.8%); the
mending takes it away.

### Both together

The finished program with both, against the same program without them, on both sets:

| | Set 1, without | Set 1, default | Set 2, without | Set 2, default | Bach |
|---|---|---|---|---|---|
| Settings with parallels between soprano and bass | 15.4% | 0.0% | 10.5% | 0.5% | 1.6% |
| Settings with parallels between tenor and bass | 9.1% | 0.0% | 9.6% | 0.0% | 2.2% |
| Settings with a tone outside Bach's range | 6.5% | 1.0% | 8.1% | 0.2% | 0% |
| Beats of the first phrase with movement | 54.1% | 49.5% | 48.8% | 49.1% | 43.8 and 41.0% |
| Same chord root as Bach | 61.5% | 61.6% (−0.5 to +0.6) | 58.4% | 58.2% (−0.7 to +0.4) | |
| Same pitch-class set | 42.8% | 43.0% (−0.4 to +0.7) | 41.3% | 41.2% (−0.5 to +0.4) | |
| Same bass note | 50.7% | 50.9% (−0.3 to +0.6) | 48.3% | 48.5% (−0.2 to +0.8) | |
| Phrase ending on Bach's chord | 73.2% | 73.9% (−0.4 to +1.6) | 72.1% | 72.0% (−0.8 to +0.8) | |

In parentheses the range of the difference, in points. Six rows of the yardstick return
into Bach's spread on set 1 and one on set 2; one leaves it on set 1 by a tenth of a point
(dominant triads in major). The Phrygian close of set 1 succeeds in 46 instead of 43 of 48
runs.

### Tones outside the scale

The settings hold fewer tones outside the scale of the tonal reading than Bach's: on set 1
10.4% of the beats against 13.8%, on set 2 9.5 against 13.6%. What is missing are secondary
dominants, mostly in major and early in long lines. In beats per hundred, on set 1 (a count
of its own, 10.6 against 13.4% in all):

| | Bach | Settings | Bach minus settings |
|---|---|---|---|
| Raised first degree (C sharp in C major) | 1.9 | 0.6 | +1.3 (+0.3 to +2.3) |
| Raised fourth degree (F sharp in C major) | 2.2 | 1.3 | +0.9 (+0.4 to +1.5) |
| Raised sixth degree in minor | 4.3 | 3.5 | +0.8 (−0.1 to +1.6) |
| Five and more beats before the last sound of the line | 9.9 | 7.0 | +1.3 (+0.6 to +1.9) |
| Under the major third of the key in the soprano | 25.7 | 11.4 | +1.0 (+0.2 to +2.2) |
| Major | 13.1 | 8.6 | +1.6 (+0.4 to +2.9) |
| Minor | 13.4 | 11.9 | +0.9 (−0.1 to +1.9) |

It is not the search: without it the share is no higher. Most of it goes when the pitches
are sharpened (`PITCH_TEMPERATURE = 0.75`, `PITCH_TOP_P = 0.92`), because a tone outside the
scale is seldom the most likely one. Four ways to win them back were measured, none is
used:

- *Drawing the pitches at temperature 1* brings 0.5 points more such beats and costs 1.5
  points of the pitch-class set (−2.3 to −0.9) and 1.7 of the bass (−2.8 to −0.6).
- *Letting the model's own probability decide whether a tone lies outside the scale*, and
  sharpening only within the two kinds, brings 0.6 points and leans downwards at the root
  (−0.6, −1.2 to +0.1).
- *A search feature for such beats*, calibrated on Bach's rate, reaches the rate (12.9%),
  and the tones stand where Bach has them more often than before. But it also rewards
  phrases that end on the third degree of a major key, E major in C major: 10.2% of the
  endings, outside Bach's spread (1.8 to 7.9%).
- *The same feature, except under fermatas*, reaches the rate as well (13.1%), but still too
  many phrases in major end on the third degree (9.0%), and all four control figures lean
  down.

The next attempt would have to start at the model.

### Ties across the barline

In the main data file no voice is ever held across a barline, so the models cannot learn
it; inside a bar they hold notes themselves. `ties.py` ties notes after the search and the
mending (`TIES_LIKE_BWV`). No pitch changes.

**Bach has two habits.** How often he ties depends on the source more than on the voice or
the key:

| Source | Chorales | Ties per 100 bars | Suspensions across the barline that are tied |
|---|---|---|---|
| Cantatas, Passions and other works | 172 | 4.5 | 17% of 398 |
| The collection of chorales (BWV 253 to 438) | 194 | 18.4 | 53% of 654 |

A suspension here is a repeated note that is dissonant on the first beat and then steps
down. In the cantatas the repeated note carries a syllable, which would explain why it is
sung again; the collection has no words in the lower voices. That is a reading, the numbers
do not prove it. The settings of the program have no words in the lower voices either, so
the collection is their model. `TIES_LIKE_BWV = (1, 252)` follows the cantatas instead.

**Which notes.** A logistic regression on seven traits (dissonant on the first beat, steps
down afterwards, bass, short after the barline, long after it, long before it, reached by
step) gives the chance of a tie. It is counted on the training chorales of the collection.
A setting gets as many ties as these chances add up to, the likeliest first; tying every
note that Bach ties more often than not would be too many. No voice is tied into a new
phrase or across a repeat sign. Cross-validated over melody families, 59% of the notes it
ties in Bach's settings are tied there; by chance it would be 26%. Time signature, the
movement of the other voices, major or minor and ten further traits add nothing that can be
shown.

**In the settings** (per 100 bars; the spread is that of as many chorales drawn from the
collection):

| | Set 1, two seeds | Set 2, two seeds | Collection | Bach in set 1 | in set 2 |
|---|---|---|---|---|---|
| Ties | 14.9, 15.4 | 13.0, 13.9 | 15.2–21.6 | 5.8 | 6.0 |
| in the alto | 10.7, 11.7 | 8.3, 8.9 | 8.3–12.3 | 3.0 | 2.5 |
| in the tenor | 3.4, 2.8 | 3.7, 4.0 | 3.8–6.5 | 2.1 | 1.8 |
| in the bass | 0.7, 0.9 | 0.9, 1.1 | 1.9–4.1 | 0.7 | 1.7 |
| Suspensions among them | 92%, 88% | 83%, 82% | 63–77% | 64% | 70% |

There are fewer ties in tenor and bass than in the collection, because the settings repeat
fewer notes there. Bach himself ties less in the held-out chorales, since most of them come
from cantatas. The rules and the yardstick read a setting as the models know it, with every
note struck again at the barline: a held dissonance would otherwise count as one reached by
leap.

## The model

Every variant on the 343 chorales with estimated keys and the split by melodies,
validated on 46 chorales. Validation note accuracy counts alto, tenor and bass only,
since the soprano is given. Agreement is the share of beats with Bach's chord root on
51 held-out chorales, in single samples and in the search with one fixed set of
weights, so the last column compares models and not calibrations:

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
| S B A T, preview one beat ahead, position in bar and phrase | 0.697 | 55.7% | 59.2% |
| S B A T, previews one and two beats ahead, position in bar and phrase | 0.700 | 58.6% | 60.3% |
| **S B A T, previews one, two and four beats ahead, position in bar and phrase** | **0.708** | **59.7%** | **62.9%** |

The bass before the inner voices cuts parallels with the bass from 0.49 to 0.10 per
100 sixteenths in single samples. The position in bar and phrase adds about 1.5 points
of bass agreement at every preview length. The step to three previews does not come
from the longer sequences: the one-beat format with as many optimizer steps predicts
Bach's notes better (0.697) and writes no closer to Bach (57.9% in the search). The
default model is this architecture on the 366 chorales with measured keys (note
accuracy 0.707).

**What a leak in the split is worth.** The default model was split with the n-gram
measure alone: six of its training chorales are versions of a melody in set 1, which
touches 16 of the 52 chorales. A model trained with the current configuration (both
measures of relatedness) agrees with Bach as often on the 51 chorales both hold out
(+0.1 / +0.6 / 0.0 points for root, pitch-class set and bass, +0.7 for the phrase
endings, all within the noise). On the 16 affected chorales the default model is
ahead by 2.2 / 1.6 / 1.8 points, on the other 35 behind by 1.1 / 1.6 / 0.8. So the leak
is worth about three points there (0.2 to 6.4 for the root) and about one over the
whole set.

**Training.** One run of 60 epochs takes 35 to 40 minutes on a 16 GB consumer GPU with
the 366 chorales. It stops early once the validation note accuracy has not risen by
0.001 above its best value for eight epochs (`EARLY_STOP_PATIENCE`,
`EARLY_STOP_MIN_DELTA`); replayed on seven learning curves this ends between epoch 52
and 60, at most 0.001 below the accuracy of the last epoch. The learning rate follows a
cosine schedule over 60 epochs, and the curve only flattens when the rate is close to
zero; a patience of three to five epochs would stop as early as epoch 35 and lose up to
0.9 points. Batches are built by token budget. A larger one fills the memory and takes
the same time, because whole chorales of up to 5450 tokens dominate and attention costs
the square of the length, and with fewer steps the model learns less per epoch:

| Token budget per optimizer step | Steps per epoch | Seconds | Memory allocated / reserved | Note accuracy after epoch 1 |
|---|---|---|---|---|
| 12000 (`BUCKET_MAX_TOKENS`) | 602 | 35.0 | 4.7 GB / 6.6 GB | 0.271 |
| 24000 | 310 | 32.8 | 6.3 GB / 10.2 GB | 0.258 |
| 48000 | 178 | 35.7 | 9.2 GB / 13.1 GB | 0.233 |

## Measured without gain

*In the model.*

- Training without label smoothing: better teacher-forced, worse in free generation
  (47 instead of 50% of the roots).
- Corrupting the decoder input with the model's own predictions instead of random
  notes: three points more agreement in single samples, but worse voice leading (the
  bass moves by step in 59 instead of 65%).
- A learned cross-attention bias by distance to the melody position; the encoder state
  of the current melody position, or the sounding note of every voice with its age,
  added to the decoder input (`aligned_model.py`). These models predict Bach's notes
  better and write no closer to him.
- A harmony token per beat, predicted before the voices: no more agreement, bass −1.3
  points.
- Eight attention heads instead of four; more optimizer steps.
- An embedding that marks the phrase before a repeat sign (`ALIGN_REPEAT`): Bach's chord
  there in 217 instead of 213 of 264 runs, all control figures slightly lower.

*In the data.*

- The 23 rescued chorales: −0.6 / −0.3 / −1.0 points against the 343 alone, within the
  noise of two trainings (two runs on the same data differ by up to one point).
- Measured instead of estimated keys bring no more agreement per beat (−0.8 / 0.0 /
  −0.4) but the right close: on the tonic in every major and minor run, and with the
  closing rule on the final of the Phrygian settings.
- Tied notes held in the data (`chorales-366-ties`): the model then sets the suspensions
  Bach prepares with a tie, but holds notes across the barline far too often, 14.7 per
  100 bars against 6.2 in Bach's settings of the same chorales, and closes the Phrygian
  settings on the final in 19 instead of 34 of 48 runs. Ties are added to the finished
  setting instead.

*In the search.*

- A likelihood term (rewards held notes and thins out the texture); the harmonic-bigram
  and texture style terms of `style_model.py`; voting on the bass note in addition to the
  chord; 64 instead of 32 particles.
- A weight for seventh chords (Bach's share, but less agreement on the bass), and one for
  tones outside the scale (see "Tones outside the scale").
- No consensus under the fermatas: the Phrygian close succeeds in 47 of 48 runs, but the
  phrase endings match Bach's chord 1.3 to 1.5 points less often, and the third degree
  becomes more frequent. No consensus under the final note alone changes little.
- Self-distillation, fine-tuning the model on its own search results: +0.2 / +0.8 / −0.2
  points, within the noise.
- A phrase-wise best-of-N selection with a repair loop instead of the particle search. On
  the 15 chorales at the core of set 1 and with the same split, the particle search with
  the previews agrees with Bach on 9.6, 5.0 and 10.0 points more roots, pitch-class sets
  and bass notes, and the figures of texture and dissonance moved inside his spread.

## The harmony a melody suggests

A melody by itself has no chords, but it narrows down what Bach would put
under it. `implied_harmony.py` counts this on his settings: on every beat the
root (as a degree) and the third of the chord, by the tones of the melody
before, on and after the beat, by the place in the phrase (inside, two beats
or one before the closing note, on it, after it), and by the chord before.
Rare contexts inherit from coarser ones, as in the table of phrase endings.
Forward and backward over the whole melody this gives a probability for every
chord on every beat; the analysis names the most probable one.

Ten-fold cross-validation over melody families, on the 366 chorales:

| | The analysis | Two settings by Bach of one melody (116) |
|---|---|---|
| Same root on the beat | 62.3% | 68.6% |
| Same chord at the end of a phrase (root and third) | 74.7% | 82.8% |
| Same cadence formula | 68.1% | 76.9% |

- *What contributes.* The tone on the beat alone finds the root in 52.5%, with
  the place in the phrase in 57.0%. Finer contexts add nothing: the second
  eighth of the beat, or strong and weak beats, 62.0 to 62.6%.
- *By mode* the root is found in 62% in major, 64% in minor, 60% in Dorian,
  57% in Phrygian and 53% in Mixolydian chorales.
- *Its probabilities hold.* At the phrase endings it promises 76% and is
  right in 75%; to get there they are flattened (power 0.75), because the raw
  ones are too sure. Over all beats it promises a little too little (56%,
  right in 60%). The interface shows a chord pale below one half: the 54% of
  beats at or above it have Bach's root in 77% of the cases, the others in
  46%.
- *It is plainer than Bach*, because it names the most probable chord every
  time. In major the tonic stands on 39% of the beats (Bach 31%) and the
  dominant on 28% (23%), in minor the tonic on 30% (22%). The chords change
  nearly as often (76% of the beats, Bach 78%).

### The analysis in the search

On held-out chorales the analysis finds Bach's root more often than the settings do:
63.3 against 60.0% on set 1 (+1.6 to +4.5), 60.9 against 57.7% on set 2 (+1.2 to +5.3; means
over chorales; settings of the same tune or a related one never count for the analysis).
Part of this is that it always names the most probable chord, while the search draws its
chords and has to lead four voices through them. At the phrase endings the two are level.

With `ANALYSIS_DECIDES` (`--analysis`) it takes part in the search: on every beat a particle
also counts `ANALYSIS_WEIGHT` times the logarithm of the share the analysis gives its chord,
and the consensus counts `ANALYSIS_CONSENSUS` times as much as usual. The analysis is counted
on the training chorales of the model. The weight cannot be calibrated like the others,
because by the measure of the analysis the settings are already more probable than Bach's
(1.06 against 1.15 nats per beat on set 1, 1.07 against 1.26 on set 2). It was chosen from a
grid, with a limit on how plain the settings may become, and then tried on other seeds and on
the second set:

| | Set 1 | Set 2 |
|---|---|---|
| Same root as Bach | 61.9 → 63.5%, +1.7 (+0.9 to +2.6) | 58.2 → 60.4%, +2.2 (+1.3 to +3.1) |
| Same pitch-class set | +1.5 (+0.9 to +2.1) | +1.9 (+1.2 to +2.7) |
| Same bass | +0.7 (−0.3 to +1.8) | +1.5 (+0.8 to +2.2) |
| Phrase ending on Bach's chord | +2.3 (+1.0 to +3.4) | +0.4 (−1.2 to +2.1) |
| Major triads in major (Bach's spread) | 65.0 → 68.3% (59.5–66.3) | 64.6 → 67.1% (60.1–66.7) |

The settings agree with Bach more often and become plainer than he is, on both sets. The
option is therefore off by default.

## Options for a setting

### Closing chords of one's own choice

`--closes 2=G:major` names the chord a line is to close on. The search then treats this line
ending differently (`rules.Ending.wish`): the chosen chord in root position costs nothing,
anything else 40 (`MISSED_WISH`), the voices under the fermata are drawn only from notes that
fit, and Bach's table says from where the line should reach the chord. An inversion or a
doubled major third is not offered; Bach has the latter in 27 of 1,570 endings on a major
triad. Three tasks on the held-out chorales, one setting per chorale, compared with the
settings without a choice:

- *usual*: in every second line a chord drawn from those Bach uses there in at least 5%,
  without his most frequent one;
- *any*: in every second line one of all six triads that contain the last note (Bach uses 190
  of the 331 drawn ones there in less than 5%);
- *Bach*: in every line his own closing chord.

| | usual, set 1 | usual, set 2 | any, set 1 | any, set 2 | Bach, set 1 | Bach, set 2 |
|---|---|---|---|---|---|---|
| Chosen chords reached | 136 of 136 | 151 of 151 | 158 of 158 | 173 of 173 | 316 of 316 | 344 of 344 |
| there without a choice | 14% | 12% | 21% | 21% | 74% | 72% |
| Broken rules per setting | −0.6 (−2.4 to +1.2) | −1.7 (−3.6 to +0.4) | **+1.4 (+0.2 to +2.8)** | +0.8 (−0.6 to +2.0) | −0.5 (−2.2 to +1.9) | +0.8 (−0.5 to +2.2) |
| Bach's root on the beat before the close | | | | | +12.8 (+7.4 to +17.4) | +11.1 (+7.1 to +15.3) |
| Bach's root in the lines left free, from the fourth beat after a chosen close | −1.9 (−3.6 to 0.0) | +1.0 (−1.2 to +3.0) | −1.8 (−3.7 to +0.2) | 0.0 (−1.8 to +1.9) | | |
| the same, first three beats after a chosen close | −13.8 (−25.6 to −3.7) | −6.5 (−11.4 to −1.8) | −10.8 (−17.6 to −5.7) | −9.7 (−14.4 to −4.6) | | |

Without a choice a setting breaks 31 to 33 rules on set 1 and 37 to 39 on set 2. A chord that
Bach hardly uses at such a place costs a little more. In the first three beats after a chosen
close the free lines agree less often with Bach's roots. That is not a fault of the search: in
the settings without any choice these beats have Bach's root in 68% where the line before
closes like his and in 33% where it does not. A line that closes elsewhere is continued from
elsewhere.

### A few beats of a finished setting written anew

`rewriting.py` lets the search write marked beats again and nothing else. What stands before
them is given. Behind them a particle counts the log-probability of the next eight sixteenths
of the standing setting and all rules up to the end. Each version comes from a search with its
own random numbers. Taken is the best particle that differs from the standing setting and from
every version so far in at least a sixth of the notes in alto, tenor and bass, counted in
eighths, and that has no more parallels and notes out of range than before. The sixth is a
decision, not a measurement: with less, comparing is hardly worth the trouble.

Three places per chorale (two, four and eight beats), four versions for each:

| | Set 1 (156 places) | Set 2 (153 places) |
|---|---|---|
| Versions that changed anything outside the place | 0 | 0 |
| Four versions came about, 2 / 4 / 8 beats | 88 / 96 / 100% | 88 / 98 / 98% |
| Other notes than before in the place, 2 / 4 / 8 beats | 36 / 38 / 43% | 34 / 40 / 41% |
| Other notes among the versions | 39% | 38% |
| Another root than before | 27% of the beats | 29% |
| Broken rules per setting, against the standing one | +0.30 (−0.26 to +0.74) | +0.29 (−0.01 to +0.53) |
| Bach's root in the place, points | +0.4 (−1.5 to +2.9) | −1.8 (−3.9 to +0.3) |

Four versions of eight beats take 1.6 seconds on an RTX 5080 with the model loaded, at most 4.4
(24 places). Where two beats give fewer than four versions, the place on set 1 always lies at a
closing chord under a fermata, on it or right beside it, where hardly anything else fits; the
interface then says that there are no more. With two beats the settings break slightly more
rules than before (+0.6, +0.2 to +0.9 on set 1; +0.5, +0.2 to +0.7 on set 2). The standing
setting is the first choice of the search, and the versions have to be different.

## Inventing melodies

How `compose.py` works is described in the README under "Inventing melodies".
Everything here is measured on melody families that the model has not seen:
the 366 chorales fall into 201 families of related tunes, the families into
five parts, and for each part networks, tables and weights are fitted without
it. Every family counts once; ± stands for the standard error over the
families. The melodies of this section are those of the type `typisch`; the other
types follow in the next one.

### Predicting the next note

Bits per note; the closing note of a line is given, not predicted.

| Step | Bits per note | Change |
|---|---|---|
| One recurrent network, tables, memory of the melody so far | 1.740 | |
| Weights by position in the line, five networks, correction terms, note lengths, scale of the church modes | 1.680 | |
| Pre-training on 6,969 folk songs | 1.638 | −0.042 (−0.048 to −0.036) |
| 166 hymns mixed into the chorales, at weight 0.3 | 1.616 | −0.022 (−0.027 to −0.018) |
| Terms for notes outside the scale | 1.614 | −0.002 (−0.003 to −0.001) |
| Three transformers instead of the recurrent networks, terms for habits and for leaps at eighths | 1.473 | −0.140 (−0.156 to −0.124) |
| Term for chromatic semitones narrowed, terms for the first note of a line dropped | 1.471 | −0.003 (−0.004 to −0.001) |
| Pre-training over 16 epochs instead of 8, stronger dropout while fine-tuning | 1.442 | −0.028 (−0.033 to −0.024) |
| Term for how often a note repeats, by beat and note values | 1.439 | −0.003 (−0.005 to −0.001) |
| Table of the distance to the closing note counted by beat and note values | 1.432 | −0.007 (−0.010 to −0.004) |
| Five transformers instead of three | 1.427 | −0.006 (−0.008 to −0.004) |
| Term for the upper neighbour note in eighths | **1.425** | −0.002 (−0.003 to −0.001) |

*The transformer.* Two layers read the frame in both directions, two more read
the notes so far. Each head has learned biases for the distance between two
notes and for what they have in common (same place in the line, same distance
from its end, same place in the bar, how many lines apart). The layers are
PyTorch's own. The variants were compared on 80 tuning families that take no
part in the figures above, with one network per fold, in nats per note. The
same recipe with other random numbers differs by 0.002, so differences below
about 0.008 mean nothing:

| Network | Nats | Difference |
|---|---|---|
| Three layers that only look back | 1.031 | |
| Two layers over the frame, two over the notes, biases for common places | 1.011 | −0.021 (−0.037 to −0.004) |
| The same in hand-written layers with a key for "nothing yet" | 1.005 | −0.026 (−0.043 to −0.008) |

| Training, against the second row above | Difference |
|---|---|
| Average of the weights over the last steps | +0.002 (−0.003 to +0.007) |
| Folk songs mixed into the fine-tuning | +0.001 |
| Number of the line as an input | +0.002 |
| Pull towards the pre-trained weights | +0.010 (+0.003 to +0.018) |
| Excerpts of whole lines | 0.000 |
| Notes thinned out by dropout | 0.000 |
| Half the learning rate | 0.000 |
| Batches of 16 instead of 32 | −0.003 (−0.012 to +0.005) |
| Dropout in the layers 0.25 instead of 0.1 | −0.004 (−0.011 to +0.004) |
| Dropout in the layers 0.4 | +0.006 (−0.003 to +0.016) |
| **Pre-training of 16 instead of 8 epochs,** dropout 0.25 | **−0.033 (−0.043 to −0.024)** |

The two that helped, together (first row: mean of three runs):

| Epochs of pre-training | Dropout in the layers while fine-tuning | Nats | Difference |
|---|---|---|---|
| 8 | 0.1 | 1.005 | |
| 16 | 0.1 | 0.988 | −0.018 (−0.028 to −0.008) |
| **16** | **0.25** | **0.978** | **−0.027 (−0.036 to −0.019)** |
| 32 | 0.1 | 0.984 | −0.021 (−0.035 to −0.008) |
| 32 | 0.25 | 0.981 | −0.024 (−0.036 to −0.011) |

At 16 epochs the stronger dropout helps by 0.010 (0.001 to 0.018); doubling
the epochs again changes nothing (+0.003, −0.006 to +0.013).

*What each part of the mixture is worth,* measured by leaving it out and
fitting the others again (1.425 bits per note with everything):

| Left out | Bits per note |
|---|---|
| Transformers | +0.272 (+0.254 to +0.290) |
| Tables and memory | +0.019 (+0.014 to +0.024) |
| Tables: interval, beat, distance | +0.015 (+0.010 to +0.019) |
| Table by interval | +0.006 (+0.003 to +0.009) |
| Table by scale degree and beat | +0.001 (−0.000 to +0.003) |
| Table by distance from the closing note | +0.008 (+0.005 to +0.011) |
| Memory of the melody so far | +0.004 (+0.002 to +0.007) |
| All thirteen terms | +0.019 (+0.014 to +0.024) |
| The three terms for habits | +0.006 (+0.003 to +0.009) |
| Everything but the transformers | +0.036 (+0.030 to +0.043) |

*How many networks.* One alone needs 1.449 bits, two 1.434, three 1.429, four
1.426 and five 1.425 (averages over all choices from the five). More than five
were not tried; each one costs the same time in use.

*Note values.* The chorales have two eighths of the same pitch within one beat
in 3 of 1,633 such pairs, and an eighth before the closing note anticipates it in
two thirds of the cases when a half note closes. Networks and tables alone miss
both (3.5% and a quarter). The counted term for repeated notes and the contexts of
the table "distance to the closing note", which asks for beat and note values first
and for the notes before them afterwards, take care of it. About sixty variants were
compared on the same five folds, so the gain was checked by nesting: with the best
variant picked on four folds and measured on the fifth, −0.0094 (−0.0130 to −0.0058)
of the −0.0103 remain.

*Calibration.* On the chorales' own notes, 2,499 comparisons of what was
counted with what the model expected (steps by note values, beat, scale
degree, distance from the closing note and the steps before) leave 5 that
differ by more than three standard errors, where chance alone gives 7. At the
top stood the upper neighbour note in eighths (c d c, the d between the
beats): it follows at 3 of 668 places in the chorales, where the model
expects 5.0% without the term that is for it and 1.9% with it. The neighbour note
below (c b c) does occur in the chorales.

*Habits.* A melody that has repeated many notes so far goes on doing so, more
than the network expects. Three terms compare the melody so far with all
chorales: the kinds of its steps, the steps into its closing notes, and its
notes outside the scale.

*What did not help,* because the range includes zero: the form of the melody
or its mode as an input of the network, a table by the distance to the highest
note, one that begins with the degree on which the line closes, terms for
turning back, for the approach to the last note, for the edges of the range
and for the peak of a line, terms for a third whole tone in the same direction
(−0.0008, −0.0016 to +0.0001) and for a third equal note inside a line
(−0.0002, −0.0011 to +0.0010), finer contexts in the tables, habits for all
pitch classes and for the beginnings of the lines, and hymns at full weight.
Nor do note values in the table by scale degree and beat (−0.0007, −0.0021 to
+0.0007; in the table by interval they do harm, +0.001 to +0.006), a table of
the step by note values (0.0000), tables that measure from another note (the
last one on a strong beat, the closing note of the line before, the highest or
lowest of the line, the same place in the line before: −0.0006 to +0.0006),
and counts that include the hymns (−0.0006, −0.0016 to +0.0005); with the folk
songs they get worse (+0.0005 to +0.006). The stress of the syllable does not
help either (355 chorales with text): without it the model already puts 48.5%
of the peaks of a line on a stressed syllable, as many as there are.

### Frames

- *Closing notes of inner lines.* The table alone needs 2.149 nats per closing
  note. Three terms for the distance to the previous closing note (the same, a
  sixth or more, an octave or more) save 0.053 (0.024 to 0.083). Notes outside
  the scale get no more weight than they have in all chorales together, 0.3%:
  this saves another 0.013 (0.005 to 0.021), and 0.022 (0.015 to 0.030) for
  the first note. Without this limit 5.8% of the inner lines of Phrygian melodies
  close outside the scale, with it 1.1% (Bach 0.8%).
- *Punctuation* does not enter. After a full stop, 26% of the inner lines
  close on the first degree, after a comma 15%; before the repeat sign 63 and
  64%. A term for it changes the prediction by −0.001 (−0.005 to +0.004).
- *The first line* has no table of its own. In major it closes higher than the
  other inner lines (on average 3.5 semitones above the last note, new frames
  2.2), but neither a place of its own in the table (−0.004, −0.011 to +0.004)
  nor a term for the height (−0.006, −0.012 to +0.001) predicts unseen
  families reliably better.
- *Rhythm.* Each line takes the rhythm of a line of another family that starts
  at the same place in the bar, is as long, has as many notes, and like it has
  notes between the beats or none. For 11% of the lines there is no such line;
  they keep the rhythm of the form they come from. Without the last condition,
  lines of plain quarters came out too rarely (45.0% instead of 51.5% of the
  lines).
- *The result.* 4,000 new frames beside the chorales that can serve as a
  template (280 of 366: no rests, regular bars, at least four lines): each of
  14 figures lies within two standard errors, among them the number of lines
  (5.79, chorales 5.83 ± 0.13), notes per line (8.30, 8.26 ± 0.10), notes
  between the beats (9.7%, 9.6 ± 0.6) and inner lines that close on the first
  (22.1%, 24.1 ± 1.5) and on the fifth degree (22.0%, 23.6 ± 1.6). Beside all
  chorales the lines are fewer (5.8 instead of 6.2): of those with nine lines
  and more, 68 to 100% have rests or irregular bars.

### Invented melodies beside the chorales

*Predicting is not drawing.* On the chorales' own notes the predictions are
calibrated, but a melody drawn note by note runs into situations that the
chorales do not have, and rare events come out too often there. Nor does it
plan the arc of a whole melody. Thirteen such things are figures of the choice, beside ten
basic ones (percent, on new frames; the second column is without any choice, the
third with the basic figures and those above the row):

| Figure | Chorales | Drawn freely | Chosen without it | Chosen with it |
|---|---|---|---|---|
| Notes outside the scale not left by a semitone (of the steps) | 0.08 ± 0.03 | 0.67 | | 0.08 |
| Leaps of a fourth and more at eighths (of the steps at eighths) | 0.92 ± 0.26 | 1.61 | 2.31 | 0.96 |
| Lines of seven notes and more on at most three pitches | 5.11 ± 0.92 | 9.41 | 8.23 | 4.61 |
| Steps into the closing note that fewer than 3% of the lines on the same degree take, such as f g in C major (of the lines) | 3.30 ± 0.57 | 8.13 | 5.68 | 3.11 |
| Raised sixth in minor falling by a whole tone (of the steps) | 0.66 ± 0.14 | 1.10 | 1.34 | 0.72 |
| Chromatic semitones, f f sharp (of the steps) | 0.05 ± 0.03 | 0.17 | 0.22 | 0.04 |
| Run in seconds across a tritone, such as f g a b (of the lines) | 6.4 ± 1.0 | 8.3 | 9.2 | 7.1 |
| Highest note already in the first line (of the melodies) | 24.9 ± 3.1 | 32.2 | 34.1 | 24.3 |
| Lowest note in the last line (of the melodies) | 54.7 ± 3.5 | 39.7 | 41.8 | 56.0 |
| Highest or lowest note as in the line before (of the lines that repeat no earlier one) | 37.7 ± 1.9 | 42.0 | 44.9 | 37.9 |
| Repeated note where fewer than 3% of the notes on that beat with these note values repeat, such as two eighths within a beat (of the steps) | 0.24 ± 0.07 | 0.78 | 0.78 | 0.25 |
| Steps that fewer than 1% of the notes take on that beat, with these note values, after the same kind of step (of the steps) | 1.27 ± 0.17 | 3.26 | 2.58 | 1.33 |
| Return to the note before the last, counted alike, such as c d c in eighths (of the steps after a step) | 0.04 ± 0.03 | 0.49 | 0.50 | 0.05 |

The control figures below, those without a star, are used by no step of the
program.

| Figure (shares in %) | Bach | ± s.e. | Cross-validation, Bach's frames | New frames | Distance |
|---|---|---|---|---|---|
| Range in semitones * | 11.73 | 0.17 | 11.67 | 11.77 | +0.3 |
| Range of a line * | 6.64 | 0.10 | 6.58 | 6.68 | +0.4 |
| Thirds * | 6.47 | 0.36 | 6.72 | 6.54 | +0.2 |
| Leaps of a fourth or more * | 5.38 | 0.35 | 5.12 | 5.40 | +0.1 |
| Leaps of a fourth or more at eighths * | 0.92 | 0.26 | 0.93 | 0.96 | +0.1 |
| Tritone, seventh, more than an octave * | 0.07 | 0.05 | 0.08 | 0.05 | −0.3 |
| Lines with four notes in scale steps * | 62.13 | 1.71 | 61.45 | 63.32 | +0.7 |
| Lines with a run across a tritone * | 6.44 | 0.98 | 6.08 | 7.12 | +0.7 |
| Third or leap into the closing note * | 6.57 | 0.87 | 6.50 | 6.93 | +0.4 |
| Rare step into the closing note * | 3.30 | 0.57 | 3.06 | 3.11 | −0.3 |
| Rare repeated note * | 0.24 | 0.07 | 0.24 | 0.25 | 0.0 |
| Rare step after the one before * | 1.27 | 0.17 | 1.27 | 1.33 | +0.4 |
| Rare return to the note before the last * | 0.04 | 0.03 | 0.03 | 0.05 | +0.4 |
| Notes outside the scale * | 2.20 | 0.21 | 2.04 | 2.17 | −0.1 |
| Such a note not left by a semitone * | 0.08 | 0.03 | 0.08 | 0.08 | +0.1 |
| Raised sixth in minor falling by a whole tone * | 0.66 | 0.14 | 0.51 | 0.72 | +0.4 |
| Chromatic semitone * | 0.05 | 0.03 | 0.05 | 0.04 | −0.2 |
| Lines of seven notes or more on at most three pitches * | 5.11 | 0.92 | 5.56 | 4.61 | −0.5 |
| Highest note in one line only * | 47.76 | 3.53 | 48.51 | 47.13 | −0.2 |
| Highest note already in the first line * | 24.88 | 3.06 | 24.13 | 24.32 | −0.2 |
| Lowest note in the last line * | 54.73 | 3.52 | 54.85 | 56.01 | +0.4 |
| Highest or lowest note as in the line before * | 37.72 | 1.85 | 36.56 | 37.86 | +0.1 |
| Motif of four notes returns * | 45.78 | 1.64 | 46.32 | 47.14 | +0.8 |
| Repeated notes | 14.57 | 0.68 | 13.91 | 14.39 | −0.3 |
| Steps | 73.58 | 0.77 | 74.26 | 73.66 | +0.1 |
| Turning back after a leap | 56.12 | 3.07 | 56.21 | 55.91 | −0.1 |
| Changes of direction | 28.92 | 0.69 | 30.11 | 29.73 | +1.2 |
| Closing note repeats the note before | 11.81 | 1.51 | 9.76 | 11.32 | −0.3 |
| Third or leap between two lines | 46.29 | 1.90 | 46.70 | 45.40 | −0.5 |
| Beginning on first, third or fifth degree | 96.02 | 1.38 | 96.02 | 95.17 | −0.6 |
| Line like an earlier one | 10.44 | 1.15 | 9.87 | 10.54 | +0.1 |
| Melodies with such a line | 34.83 | 3.37 | 37.06 | 37.58 | +0.8 |
| Semitones between the averages of successive lines | 2.36 | 0.07 | 2.31 | 2.30 | −0.8 |
| Range of the last line against the average line | 0.59 | 0.15 | 0.50 | 0.41 | −1.2 |
| Sequences of eight intervals known from other chorales | 15.15 | 0.85 | 10.77 | 12.35 | **−3.3** |

A star marks the figures of the choice: they agree because
the program chooses by them. The distance (new frames against the chorales) is
in standard errors of the chorales. Of the twelve control figures, eleven lie
within 1.2 standard errors on new frames and within 1.7 on the chorales' own;
the melodies hold fewer sequences known from other chorales. Of the figures
that the frame fixes, three lie outside two standard errors: the number of
lines (5.8 instead of 6.2), and the lowest and the highest note, both 0.4
semitones higher, because the smoothed table for the register of the final
puts D, for example, in the upper octave in 38% of the frames instead of 29%.

*Spread.* An average can agree while every melody is equally middling. The
standard deviation between melodies is 0.88 to 1.16 times that of the chorales
for the twelve control figures, and no range (95%, drawn over melodies)
excludes 1. Of the figures of the choice, which are steered in the average
only, the range of the melody varies a little more (1.10), the range of a line
(0.83) and the return of motifs (0.88) a little less. The effective number of
candidates is 56 of 256 in the median and 24 in the worst 5% of the frames.

*A check of the last two rows of the first table.* Without them 59% of the
melodies hold a step that the chorales hardly ever take after the step before,
on that beat and with these note values (chorales 30%). Counted by scale
degree instead, which nothing chooses for (four ways of counting, limits of
0.5 to 3%), rare steps are as frequent as in the chorales: all sixteen shares
lie between −1.7 and +0.8 standard errors, drawn freely between +2.1 and +5.5.
With a limit of 2 or 3% instead of 1% the rarest steps stay too frequent (+3.0
and +4.6 standard errors), without the note values +6.2.

*Leaps that no chorale takes.* The check that follows the choice discards a
melody with a step that occurs in none of the 366 chorales, counting the steps
between two lines and back to the repeat sign: more than an octave, a major
seventh, or a minor seventh downwards. Of 1,920 invented melodies 60 held one,
36 of them at the repeat sign and 18 between two lines; 1.0% of the chorales
take a leap that no other family has. A rule of its own for the step into the
closing note is not needed: there 0.8% of the invented melodies take a step
that no chorale takes, and 1.8% of the chorales one that no other family has.
The rule moves none of the control figures by more than 0.4 standard errors.
The figures on new frames are measured after it, the cross-validation, the
spread and the blind test before it.

*Counted and left as it is.* A degree with another accidental three notes
earlier (b flat g c b natural in C minor) comes in 10% of the melodies instead
of 5%, the upper neighbour note in eighths at 3.4 instead of 0.7% of the
places where it could stand, leaps of a fourth and more at sixteenths in 1.2
instead of 0.2% of the steps there, about once in 110 melodies.

*A blind test.* A classifier gets pairs of melodies on the same frame, one from
the corpus and one drawn by the model of the fold that does not know its
family, and learns on four fifths of the families which one is genuine
(conditional logistic regression on some 900 features, among them all sequences of up to three steps, scale degrees and
transitions by beat, the shape of the lines and the figures above). Then it
guesses for the families of the last fifth. Guessing blindly gives 50%:

| Melodies | Genuine one recognized |
|---|---|
| Drawn freely | 68.8 ± 1.9% |
| With the choice | **51.5 ± 2.2%** |

With the choice the classifier does no better than guessing. What still
differs most is a semitone up followed by the same note (b c c in C major),
1.07 per 100 notes in the chorales and 0.66 in the invented melodies: mainly
before a close (a b c c b c) and after a raised fourth degree (f# g g: 61% of
the f# g in the chorales go on like this, 31% in the invented melodies). On
the chorales' own notes the model expects both as often as they come; the
melodies drawn note by note reach them more rarely. No term for it lowers the
bits.

A second classifier that sees whole melodies on new frames, not pairs on the
same frame, separates them with an area under the curve of 52.1 ± 2.2% (50% is
chance).

### Text

The rules for syllables and stresses (`syllables.py`), measured on the words
under the melodies:

| | Chorales (10,757 words) | 38 hymns (1,054 words) |
|---|---|---|
| Number of syllables right | 99.8% | 100% |
| Division right | 97.7% | 99.1% |
| Stressed syllable on the stronger of two beats | 91.4% | 94.2% |

- *Where the stress falls.* Beat one counts more than beat three: where a
  stressed and an unstressed syllable share these two beats (402 pairs), 73%
  have the stressed one on beat one. A verb particle cut off from its verb
  ("und seh's ihm an") is stressed: before a punctuation mark such words stand
  on a strong beat in 69% of the cases, elsewhere in 25%.
- *How strictly a poem has to fit.* On the best lines of other melodies, 57%
  of the chorale texts themselves come out without a misplaced stress, 81%
  with at most one, 91% with at most two. A poem is accepted with at most one.
- *The poems.* 31 of the 50 in `examples/gedichte/` fit, 27 of them without a
  misplaced stress. On the frames that come out, where the lines also have to
  join in the bar, 24 are without one and seven have one misplaced word. Three
  poems take the frame of a whole chorale, the others go verse by verse. Over
  16 melodies for each poem, all words have the stressed syllable on the
  stronger of two beats (chorales 91.4%), it lies higher than the next one in
  61.6 ± 1.7% of the cases (chorales 63.4 ± 1.9), the peak of a line falls on
  a stressed syllable in 45.9 ± 1.5% (46.0 ± 1.4), and 12.2 ± 1.0% of the
  notes carry no syllable of their own (11.7 ± 0.7). None of this enters the
  choice.
- *Declined.* 19 poems, among them the Erlkönig: for its first and third verse
  no chorale line puts all stresses in the right place. The program names the
  verses; `--force` sets the poem anyway.

### How the lines close

Invented melodies and Bach's, both read by the analysis of "The harmony a melody
suggests", Bach's in the cross-validation over melody families (type `herausragend`,
major and minor). In major the ranges overlap throughout. In minor the first phrase of
an invented melody comes home a little less often:

| First line closes on the tonic chord, minor | |
|---|---|
| Invented melodies (135) | 24% (18 to 30) |
| Bach's settings | 37% (26 to 47) |
| the same, each melody family counted once | 32% (23 to 40) |

The table that the closing notes are drawn from makes no difference between the first
line and a later one inside the melody. In minor it expects the tonic note in 17.6% of
the first closes, and the chorales have it in 25.8%. Two ways to make up for this were
tried in cross-validation, a factor for every degree and a single one for the tonic, each
with six strengths. None predicts the first closes of unknown families better, so none is
used.

### Melodies that go on from a given opening

No feature tells an outstanding melody from an ordinary one, so the choice can be
left to the ear, and early: `compose.py --openings` writes first lines, and
`--continue` makes whole melodies from those worth hearing on.

- *The frame* is drawn as if it had happened to begin like this. Only chorales
  whose first lines have the same length and the same place in the bar lend
  their form. Those whose first lines also agree with the given ones in the
  number of notes, in having notes between the beats and in which of them
  return count in full; all the others together weigh as much as 0.3 melody
  families, so that a rare opening does not always go on in the same way. Each
  form counts by how probable the tables make the given first note and closing
  notes in it.
- *The pitch model* reads the given notes and draws what follows.

If the frame is drawn correctly, melodies that go on from the first lines of
others have the same averages as melodies made in one go. Compared in pairs with
the same first lines: 4,000 pairs of frames with 14 figures of the lines that follow, and 100
pairs of whole melodies (200 for one given line) with 54 figures.

| Given lines | Families that fit (median) | Frames: figures beyond two standard errors | Melodies: the same (chance gives 3) |
|---|---|---|---|
| 1 | 76 | none | 1 of 54 |
| 2 | 35 | one: 0.08 lines fewer (of 5.78) | 1 of 54 |
| 3 | 17 | three: 0.07 more notes per line (of 8.31), 1.6 points fewer lines without notes between the beats (of 47.2%), 1.0 point more lines in the rhythm of the first (of 16.9%) | 3 of 54 |

What remains in the frames is real but small. With five given lines the median is three
families, with six it is one: the rest then follows the form of a single
chorale.

### One line of a melody anew

`new_line.py` replaces a single line and leaves every other note as it is. The
new line has as many notes as the old one and is as long. Its closing note comes
from the table that the frames use, with regard to the closes before and after
it, and without a text it gets a rhythm of its own. Its candidates are weighed as
usual, and each one also by the probability that the pitch model gives to
everything that stands after the line.

Measured on 480 invented melodies of the type `herausragend`, with one line drawn
in each:

- Outside the line nothing changed in any of them, and 120 lines out of 120 gave
  three different new ones.
- None of the 23 figures of the choice moves out of the range of the chorales. Two
  move towards them: the highest note comes in the first line
  already in 24.4 instead of 21.0% (chorales 24.9), and a motif of four notes
  returns in 45.8 instead of 48.8% (45.8).
- One figure outside the choice gets worse, and it cannot be otherwise: 7.8
  instead of 10.6% of the lines are like an earlier one (chorales 10.4). A line
  that returned elsewhere loses its return, because that other line stays. The
  program says so when it happens.
- The weight for what follows is worth having. For the notes after the line the
  pitch model needs 1.224 bits each, without the weight 1.314 (difference −0.090,
  range −0.103 to −0.078), and 1.186 in the melody as it was.

### Wishes for single lines

`line_wishes.py` takes a closing, a highest and a lowest note for single lines,
and a range for the whole melody. The frame draws only first and closing notes
that fit, the pitch model only notes inside the limits, and every candidate
counts as much as it was likely to keep to them without being made to. So the
result should be the melodies that exist without the wish, given that they meet
it. Four frames are drawn instead of one, with 128 candidates each.

Measured on 480 calls for the type `herausragend`, each without wishes and with
wishes as the chorales suggest them. Every
call gave a melody, and every wish was met. The table counts the figures that lie
more than two standard errors off and do not without wishes:

| Wish | beside all chorales | beside chorales of the same range |
|---|---|---|
| the closing note of one of the first three lines | none | |
| the highest note of one of them | none | |
| the range d' to d'' | nine | two |
| all three at once | fourteen | one |

- **A narrow range changes a melody in many ways,** as it does in chorales. None
  of the nine figures is off beside chorales of the same range. Two others are: in
  minor 0.78 instead of 0.27% of all steps lead from the raised sixth down a whole
  tone, and the range of the last line exceeds the average line by 0.36 instead of
  0.71 semitones. With all three wishes the highest note stands in only one line
  in 26 instead of 40% of the melodies. Most of that is the range again (31% with
  it alone), since several lines touch its upper end.
- **A highest note from another register** leaves too few usable notes in some lines,
  and too many long lines then move on two or three heights (7.3%, chorales 5.1; with
  notes from the right register 4.8%).
- **The melodies are drawn as they should be.** Weighed over all candidates, 6.1%
  of the long lines with a wished highest note are that monotonous, and 5.5% of
  those that have the same highest note above the same tonic without a wish
  (difference +0.6, range −0.3 to +1.6).
- A melody takes 3.0 seconds with all three wishes and 2.1 without (one process).

### A melody with every stanza that fits it

`song_sheet.py` prints one melody with all stanzas of its poem that can be sung
to it. The stanza that already stands below the notes stays as it is. It shows
which notes carry a syllable and which verse belongs to which line, and the other
stanzas are laid below the notes in the same way.

Counted on the 41 melodies of the project that carry a poem of the project:

| Stanzas | |
|---|---|
| all | 200 |
| below the notes | 166 |
| printed as text, because the metre differs | 21 |
| printed as text, because too many stresses fall against the beat | 13 |

- **The limit for stresses is relative.** An invented melody may have 0.7
  misplaced stresses per verse. In 9 of the 41 songs the stanza below the notes
  already has more. So only those stresses count that fall against the beat where
  that stanza is in step with it. With this rule 125 of the 138 further stanzas in
  the same metre pass, with the plain one 110.
- **A refrain that is written once belongs to every stanza.** The program sees it
  when a stanza breaks off with an ellipsis at words of the first stanza, or when
  all further stanzas lack the same number of verses and otherwise share the metre
  of the first. Among the 331 texts of the project this holds for two, and both
  are songs with a refrain.
- **Lines and verses need not match.** In 8 of the 41 songs the melody spreads the
  verses over its lines in another way than the poem does, and in 4 it repeats a
  verse. Both are read from the stanza below the notes.

### Speed

On a laptop (Ryzen 7 PRO 6850U, no GPU) a melody of 48 notes of the type `typisch` takes
1.6 seconds: 1.3 for the 256 candidates, 0.1 for their figures, 0.3 for the check. The
first one takes 2.9 seconds with loading. The other types draw 512 candidates and take
about twice as long. Training all of it, five folds and the final model with five networks
each, takes just under two hours on the same machine. On an RTX 5080 the five folds take
four minutes and give 1.428 bits per note instead of 1.425.

## Types of melodies

`herausragend` is the default; `eingaengig`, `schlicht` and `ausdrucksvoll` shift an index
each, and `typisch` is the average chorale of the section before.

### What sets outstanding chorale melodies apart

*Nothing that these figures hold.* Seven melodies were taken as examples of
outstanding ones: O Haupt voll Blut und Wunden, Herzliebster Jesu, O Traurigkeit, Nun
ruhen alle Wälder, Maria durch ein Dornwald ging, Es kommt ein Schiff geladen and Komm,
o Tod, du Schlafes Bruder; and one as a counterexample, Alle Vögel sind schon da. Ten
figures were written down from reading them beside six chorales drawn by lot, and only
then counted, against two labels: tunes that Bach set at least three times (39 of
201), and tunes that stand in the current Protestant or Catholic hymnal (99, nine
unclear; assigned by melody, not by title). The table gives the difference of
the means, with the label minus without; a figure counts if both labels point
the same way and both ranges exclude zero.

| Figure (shares in %) | Often set | Sung today |
|---|---|---|
| Line returns, also with another pickup | +1.4 (−3.8 to +6.7) | +2.4 (−1.6 to +6.3) |
| Line returns changed | +1.7 (−1.7 to +5.4) | **+3.6 (+0.7 to +6.5)** |
| Semitones among the steps | −1.6 (−4.3 to +1.1) | **−7.3 (−9.6 to −5.0)** |
| Falling semitone into the closing note | +3.3 (−2.0 to +9.2) | −2.8 (−7.0 to +1.7) |
| Range of the first line against the whole | +3.1 (−2.3 to +8.9) | −1.4 (−6.0 to +3.1) |
| Peak in the second half, but not in the last line | **+12.8 (+0.1 to +25.1)** | +5.2 (−3.3 to +13.8) |
| New line closes on a new note | −4.1 (−10.6 to +2.5) | **−11.6 (−16.7 to −6.5)** |
| New line begins on a new note | −3.7 (−11.5 to +4.4) | +2.0 (−3.8 to +7.9) |
| Leap that steps fill | +8.5 (−3.0 to +20.1) | −8.6 (−18.0 to +1.1) |
| Lines in one sweep | −0.7 (−9.5 to +8.1) | −4.0 (−11.2 to +3.1) |

None of the ten counts, and none of 35 further figures. With shuffled labels
0.13 of the ten would get through on average. The classifier of the blind
test (some 900 features) does not find the tunes that were often set (area
under the curve 0.555; every fourth run with shuffled labels does as well). It
finds the ones sung today to some degree (0.687; none of the shuffled runs),
also within the modes (0.674), but what it learns there does not carry over to
the other label (0.46 to 0.53). An index of what the hymnals favour puts O
Haupt at rank 62 of 100, Nun ruhen at 69, Herzliebster Jesu at 65, O
Traurigkeit at 14, Es kommt ein Schiff at 63, Maria at 73, Komm, o Tod at 11,
and the counterexample at 21. The type `herausragend` therefore only leaves
things out.

### Which lines of a folk song stay the same

The assumption: what sticks in the mind is changed less when it is sung on. Of
6,969 folk songs 1,697 have at least two relatives (by the measures of the
melody families, direct relatives only; the variants of Alle Vögel sind schon
da are left out). A line counts as kept in a variant if it is 90% alike there.
Lines are compared within their song only, and the songs fall into two halves
without relatives on both sides: a figure is taken if it lies two standard
errors from zero in the first (1,086 songs) and its range excludes zero in the
second (596). Percentage points by which a line is kept more often, for one
standard deviation of the figure:

| Figure of the line | First half (distance in s.e.) | Second half (range) | |
|---|---|---|---|
| Bits per note, by a model that knows neither the song nor its relatives | −6.0 (−10.2) | −4.6 (−6.3 to −3.1) | taken |
| Line returns in the song | +2.7 (+3.3) | +3.7 (+2.0 to +5.5) | taken |
| Motifs of four notes return | +2.9 (+3.8) | +3.7 (+1.8 to +5.5) | taken |
| Average size of a step | −3.9 (−5.5) | −2.3 (−4.4 to −0.5) | adds nothing beside the bits |
| Leaps of a fourth or more | −2.4 (−3.0) | −2.2 (−4.2 to −0.5) | adds nothing beside the bits |
| Changes of direction | −3.3 (−4.2) | −1.7 (−3.5 to +0.2) | not taken |
| Number of notes | −1.3 (−1.9) | −0.9 (−2.5 to +0.7) | not taken |
| Repeated notes, range, sequences, semitones | within 2 s.e. | zero inside | not taken |

The index of `eingaengig` is the sum of the first three, each in standard
deviations of the chorales. On it Alle Vögel lies above 92% of the chorales,
the first six examples at 50, 92 (Nun ruhen), 32, 6, 3 and 27: catchy and outstanding are two
things. With step size and leaps in the index Alle Vögel would only reach 60;
leaving them out rests on the joint fit and on this touchstone, and the
touchstone is a condition, not evidence.

The axis from `schlicht` to `ausdrucksvoll` (range, range of a line, size of
the steps, semitones) comes from the words and not from a measurement. Tunes
sung today do not lie towards the simple end: −0.08 standard
deviations (−0.23 to +0.07).

### Extremes, rare turns, and how they are left out

- *Extremes.* Five equal notes in a line, a run upwards over seven seconds, a
  line of 14 semitones or more: 6.5 ± 1.7% of the chorales hold one, 6.8 ± 1.2%
  of the melodies of `typisch`. The three limits are set by ear, not measured.
- *Rare turns.* 42% of the chorales are free of the eight rarities (see the
  table of the figures above), 34% of the melodies of `typisch`. Chorales often set
  or sung are not free of them more often than others. Leaving them out is a decision
  by ear against the count.
- *How.* A guard bars, note by note, what surely leads to something unwanted,
  and keeps account of how much probability it barred on each path. With these
  weights the candidates are a sample from the model given that nothing
  unwanted occurs. Discarding afterwards gives the same averages (at most 1.5
  standard errors apart) but leaves 13 effective candidates of 256 in the
  median and 2 in the worst 5% of the frames. If fewer than half of the paths
  remain effective, all of them continue the good ones in proportion to their
  weight. Of 512 candidates 125 different ones are effective in the median, 58
  in the worst 5%.
- *What moves along.* Fewer lines leap into their closing note (4.8 instead of
  7.2%, chorales 6.6) and fewer leaps fall on eighths (0.37 instead of 0.95%,
  chorales 0.92). The 84 chorales that are themselves free of extremes and
  rarities lie at 5.6 and 0.47%.
- *Closes on the fourth degree in minor.* Without a correction 10.5% of the inner lines
  close there (chorales 7.3 ± 1.4). The exponent that lets closing notes suit each other
  also flattens the overall shares; a factor for each degree makes up for it:
  9.3%, and the final in major rises from 23.8 to 26.6% (chorales 27.1). Known
  sequences of closing notes are predicted no worse (−0.0043 nats per close,
  −0.0119 to +0.0036).
- *Counted in 500 melodies of each type:* none of
  the four new types holds an extreme (`typisch`: 44), and
  `melody_input.prepare_melodies` accepts all 2,500 without an objection. Runs
  downwards over seven seconds, which no type rules out as such, occur in 12 melodies
  of `ausdrucksvoll`, 6 of `typisch` and 2 of the 201 chorales; the other types
  have none, because a run of eight notes spans a tritone and such runs are
  among the rare turns.

### The types beside each other

A type with an index raises the mean of its index by one standard deviation of
the chorales and leaves every other control value where it would lie without
the index. Part of that comes with the frame: `eingaengig` favours forms in
which lines return, `schlicht` and `ausdrucksvoll` first and closing notes that
lie close together or far apart. The weights are in `melody-model/types.json`.
On 200 frames that all types share (so without the part of the frame), four
melodies each, every index is highest for its own type, and every range
excludes zero (the closest pair, `eingaengig` over `schlicht`: +0.28 to +0.36):

| | `herausragend` | `eingaengig` | `schlicht` | `ausdrucksvoll` | `typisch` |
|---|---|---|---|---|---|
| Index of `eingaengig`, in standard deviations of the chorales | +0.22 | **+0.59** | +0.27 | +0.06 | +0.13 |
| Index of `schlicht` | +0.15 | +0.17 | **+0.67** | −0.63 | +0.03 |
| Index of `ausdrucksvoll` | −0.15 | −0.17 | −0.67 | **+0.63** | −0.03 |
| Bits per note | 1.28 | 1.15 | 1.23 | 1.42 | 1.35 |
| Sung lines that equal another one | 38.0% | 44.6% | 38.2% | 38.5% | 37.9% |
| Motifs of four notes that return, as sung | 61.7% | 70.2% | 61.7% | 61.1% | 61.3% |
| Average step in semitones | 1.73 | 1.72 | 1.64 | 1.90 | 1.75 |
| Leaps of a fourth or more | 5.0% | 4.7% | 2.6% | 8.5% | 5.3% |
| Semitones among the steps | 32.6% | 32.7% | 29.9% | 36.5% | 33.3% |
| Range in semitones | 11.6 | 11.6 | 10.7 | 12.8 | 11.7 |
| Spread between melodies, against that of the chorales (median) | 0.96 | 0.99 | 0.88 | 1.02 | 1.00 |

`schlicht` is the most uniform: its leaps spread 0.62 times and the ranges of
its lines 0.67 times as far as those of the chorales. Two melodies of one type
on the same frame share 40 to 46% of their notes.

Counted in 200 melodies of each type as `compose.py` gives them: leaps of
an octave inside a line occur in 5.5 ± 1.6% of the melodies of `ausdrucksvoll`,
in 1.5 ± 0.9% of the chorales and in at most 1% of the other types. The same
degree with two accidentals within three notes (C and C sharp in D major)
occurs in 12 ± 2% of the chorales, 12% of `typisch` and `eingaengig`, 17% of
`herausragend`, 20% of `schlicht` and 21% of `ausdrucksvoll` (± 3 each), on the
same degrees as in the chorales. On a common frame two types may choose nearly
the same melody (2 of 80 pairs share 85 and 94% of their notes), because they
choose from the same candidates; with the same key, seed and number no pair of
60 calls reaches 90%, and the averages lie between 18 and 39%.

*Control values.* Nothing pulls on these twelve figures; they show what a type
moves unasked. 1,920 new frames per type, four melodies each
(`melody_selection.py --type`). Each cell holds the mean, its distance from the
chorales in their standard errors, and the spread between the melodies divided
by that of the chorales (from 200 melodies per type as `compose.py` gives them).
Bold: more than two standard errors away.

| Percent; the two ranges in semitones | Chorales | `herausragend` | `eingaengig` | `schlicht` | `ausdrucksvoll` |
|---|---|---|---|---|---|
| Repeated notes | 14.6 ± 0.7 | 14.4 (−0.3); 0.92 | 14.5 (−0.1); 1.07 | 14.4 (−0.2); 0.83 | 13.6 (−1.5); 0.98 |
| Steps of a second | 73.6 ± 0.8 | 74.6 (+1.3); 0.99 | 74.2 (+0.8); 1.06 | **78.4 (+6.2); 0.81** | **70.1 (−4.4); 1.10** |
| Turn back after a leap | 56.1 ± 3.1 | 54.6 (−0.5); 1.03 | 52.0 (−1.3); 1.10 | 61.7 (+1.8); 1.11 | 52.0 (−1.3); 0.88 |
| Changes of direction | 28.9 ± 0.7 | 30.2 (+1.9); 1.08 | 29.4 (+0.7); 1.07 | **30.8 (+2.7); 0.90** | 30.0 (+1.5); 1.03 |
| Closing note repeated | 11.8 ± 1.5 | 10.8 (−0.6); 0.73 | 10.3 (−1.0); 0.86 | 11.3 (−0.4); 0.71 | 11.4 (−0.2); 0.68 |
| Third or leap between two lines | 46.3 ± 1.9 | 45.4 (−0.5); 1.03 | 46.5 (+0.1); 0.97 | **39.7 (−3.5); 0.94** | **50.7 (+2.3); 1.04** |
| Start on the final, third or fifth | 96.0 ± 1.4 | 94.4 (−1.2); 1.06 | 94.9 (−0.8); 0.72 | 95.7 (−0.2); 1.00 | **92.7 (−2.4); 0.80** |
| Line equals an earlier one | 10.4 ± 1.1 | 11.2 (+0.7); 0.90 | **21.1 (+9.2); 1.23** | 12.6 (+1.9); 0.91 | 10.1 (−0.3); 0.82 |
| Melodies with such a line | 34.8 ± 3.4 | 39.6 (+1.4); 1.02 | **62.4 (+8.2); 0.99** | **42.7 (+2.3); 1.02** | 36.5 (+0.5); 0.99 |
| Semitones between the middles of lines | 2.36 ± 0.07 | 2.35 (−0.2); 1.07 | 2.26 (−1.4); 0.99 | **1.86 (−6.9); 0.93** | **2.70 (+4.8); 1.00** |
| Range of the last line against the average one | 0.59 ± 0.15 | 0.35 (−1.6); 0.76 | 0.43 (−1.0); 0.73 | 0.35 (−1.6); 0.62 | 0.35 (−1.6); 1.01 |
| Known turns of eight intervals | 15.2 ± 0.8 | 13.6 (−1.8); 1.05 | 14.6 (−0.6); 1.00 | **16.9 (+2.1); 1.09** | **9.4 (−6.8); 0.87** |

`herausragend` moves none of them, `eingaengig` only the equal lines, which is
what the type is about. `schlicht` brings more seconds, lines that lie closer
together and fewer leaps between them, with them a few more changes of
direction, known turns and melodies with an equal line. `ausdrucksvoll` does the
opposite, knows fewer turns, and starts a little more often on a degree other
than the first, third and fifth.

Beyond these twelve, more than two standard errors away:

- *Intended.* Extremes are missing in all four types (those that the frame
  forces are only rejected by `compose.py`) and the eight rarities in the first
  three. With them go leaps on eighths (0.2 to 0.4 instead of 0.9%) and thirds
  or leaps into the closing note (3.8 to 4.5 instead of 6.6%). Each type also
  moves what it is made of: `eingaengig` the motifs that return (61 instead of
  46%), `schlicht` and `ausdrucksvoll` the range (9.5 and 14.1 instead of 11.7
  semitones), the range of a line (5.7 and 7.7 instead of 6.6) and the leaps
  (2.4 and 9.1 instead of 5.4%).
- *From the frame of the type.* Lines close more often on the note of the line
  before (`eingaengig` 17, `schlicht` 19 instead of 13%), and the closing notes
  lie closer together in `schlicht` and further apart in `ausdrucksvoll` (3.0
  and 4.5 instead of 3.7 semitones).
- *Not from the types.* Semitones are rarer among the steps (33% in
  `herausragend` and `typisch`, 35% in the chorales); the melodies have fewer
  lines (see "Frames") and lie half a semitone higher.

### The key belongs to the tune

The index of chorales names the key of Bach's setting. For the melody model the
closing note is the final, and the scale above it decides the mode where
index and melody contradict each other: ten chorales change, O Haupt voll Blut
und Wunden is Phrygian in all nine settings, and no family has two
keys (92 major, 82 minor, 17 Phrygian, 5 Dorian, 5 Mixolydian). The bits per
note in the cross-validation go from 1.428 to 1.430 (0.000 to +0.004), all of
it from the chorales whose key changed. The scale alone would make 15 minor
families Dorian, because minor tunes of the time often take the major sixth.

Every Dorian and Mixolydian melody holds the note that makes the mode, as all
chorales in these modes do. Without a term for it (64 melodies each, the first figure
without, the second with it):

| | Note missing | Major against minor sixth | Minor against major seventh |
|---|---|---|---|
| Dorian | 9 → 0 | 82 → 89% (chorales 91) | |
| Mixolydian | 29 → 0 | | 60 → 77% (chorales 72) |

One number does it: the share of the mode's own notes enters the mixture with
an exponent of 0.75 instead of 0.5. It rests on five families each.

### Accidentals

Does a little chromaticism make a melody better? The notes outside the seven of the
mode, counted in the 201 melody families; the labels are those of "What sets
outstanding chorale melodies apart":

| Accidentals in the melody | Families | Often set | Sung today |
|---|---|---|---|
| none | 84 | 21 ± 4% | 63 ± 5% |
| 1 or 2 | 65 | 23 ± 5% | 52 ± 6% |
| 3 or 4 | 30 | 13 ± 6% | 46 ± 9% |
| 5 and more | 22 | 9 ± 6% | 14 ± 7% |

- *A few make no clear difference, many are rare among the melodies that
  lasted.* The share of notes with an accidental is the first of 52 figures to
  exclude zero at both labels: −1.4 points (−2.4 to −0.3) for melodies often
  set, −2.5 (−3.7 to −1.4) for those sung today; within major, minor and
  Phrygian −1.2 (−2.2 to −0.2) and −1.9 (−3.0 to −0.8). By chance a figure does
  that in 0.07% of the cases, so one of 52 does in just under 4%.
- *It is no index all the same.* Of the seven examples of outstanding
  melodies, three have no accidental and four have more than two thirds of
  the chorales do (4.5 to 12.5% of the notes).
- *The types have their share.* 3.8 to 4.1% of the notes on 200 common
  frames, chorales 3.6 ± 0.3%.

### The settings of invented melodies

200 invented melodies set by the default model, beside the 52 chorales of set 1 (percent):

| | Settings of invented melodies | Settings of the chorales | Bach, the same chorales | Bach, all 366 |
|---|---|---|---|---|
| Seventh chords on beats | 12.1 (11.5 to 12.7) | 12.6 | 15.5 | 14.4 |
| Sounds that are no stack of thirds | 7.8 (7.3 to 8.3) | 9.0 | 6.6 | 10.4 |
| Beats with a note outside the scale | 11.6 (10.7 to 12.6) | 11.6 | 14.3 | 13.3 |
| Six-four chords | 1.7 (1.5 to 1.9) | 1.7 | 1.8 | 1.5 |
| Seventh chord at the end of an inner close | 0.2 (0.0 to 0.5) | 1.4 | 0.0 | 0.8 |

What the settings lack against Bach they lack over real and invented melodies alike.

## Poems

All 31 suitable poems and ten of them with two stanzas to one melody, three
melodies each: 123 per column. A keyword is in its place if it has the highest
or the longest note of its verse or stands on the downbeat.

| Percent (± over poems) | `typisch` (no reading) | `herausragend`, no reading | With a reading | `eingaengig` | `schlicht` | `ausdrucksvoll` |
|---|---|---|---|---|---|---|
| Keywords in their place | 73 ± 3 | 73 ± 4 | 98.7 ± 0.6 | 98.4 ± 0.7 | 98.5 ± 0.5 | 99.4 ± 0.3 |
| Keywords on the highest note of the verse | 14 ± 1 | 10 ± 1 | 35 ± 3 | 40 ± 3 | 34 ± 3 | 37 ± 3 |
| Peak of an arc on the word that the reading names | 12 ± 4 | 3 ± 2 | 79 ± 5 | 77 ± 5 | 72 ± 6 | 82 ± 5 |
| Other stressed syllables in such a place | 72 ± 3 | 73 ± 3 | 81 ± 3 | 76 ± 3 | 81 ± 3 | 81 ± 3 |
| Unstressed final syllables reached by a leap upwards, third or more | 3.7 | 0 | 0 | 0 | 0 | 0 |

Stressed syllables mostly stand on the downbeat anyway, so the first row says
little; the peaks say more. The final syllables are those of every stanza that
fits the melody. With a reading, leaps of a fourth or more become more frequent
(5.2 instead of 4.1%, range of the difference 0.0 to 2.3 points; chorales 5.4%);
the range, thirds, returning lines and motifs and repeated notes do not move
measurably.

The first note and the closing notes are drawn before the rest of the melody, and
they can stand in the way of a word. So up to 48 proposals are drawn for them, and only
those count that stand in the way of the fewest words. Of 675 keywords 9 miss their
place, of 78 arcs 16 their word (14 and 23 with a single proposal).

Melodies for two stanzas stand beside 34 chorales with eight sung lines: 70%
have a repeat sign (chorales 71), 49% of the lines equal another one (55 ± 5),
72% of the motifs return (69 ± 3). Two of nine figures differ measurably: the
range is wider (13.5 against 11.8 semitones), and repeated notes are rarer (11
against 14%).

The three suggestions for a poem always differ in their frame.

*Schubert as a second yardstick.* He set 28 of the 31 poems. The readings were
written without looking at the songs; the scores come from the
[OpenScore Lieder Corpus](https://github.com/OpenScore/Lieder) (CC0) and are
only counted. The same 28 poems:

| Percent (± over poems) | Schubert | `typisch` | `herausragend` with a reading |
|---|---|---|---|
| Keywords on the highest note of the verse | 20 ± 4 | 12 ± 1 | 36 ± 3 |
| Other stressed syllables on it | 13 ± 2 | 10 ± 1 | 9 ± 1 |
| Peak of an arc on the word that the reading names | 19 ± 8 | 8 ± 3 | 81 ± 4 |
| Unstressed final syllables reached by a leap upwards, third or more | 9.5 ± 2.4 | 3.9 ± 0.6 | 0 |

He raises the keywords hardly more than other stressed syllables (+6.8 points,
−1.9 to +15.6) and puts the peak on the word of the reading in 4 of 21 arcs. So
he neither confirms nor refutes the readings, but the invented melodies take
them more literally than he takes the words. Leaps up to a final syllable are
three times as common in his songs as in the chorales (2.8%).

## Known limitations

- *The Phrygian close of the Passion melody.* The default model has seen no Phrygian setting of
  "Herzlich tut mich verlangen" ("O Haupt voll Blut und Wunden"). Its six settings in set 1
  close on the final in 46 of 48 runs, by one of Bach's cadences in 21 (Bach: five of his six).
  The three other Phrygian tunes of set 2 close on the final in all runs. With `konservativ` it
  fails more often.
- *The third degree after the leading note in major.* Where a phrase of a major-key melody ends
  on the leading note, the default model closes on the dominant of the relative minor in about
  every second case. Bach does so in a third of such endings in the 366 chorales, but in 2 of 21
  in set 1 and in 44% in set 2. Measured against the training chorales the model is right, so no
  weight can be calibrated for it.
- *The third degree in minor on set 2* is too frequent (32.1% of the endings against Bach's
  24.4%; half of the settings have two or more such endings).
- *Before a repeat sign* the Passion melody is led into the repeat on the fourth degree of its
  tonal reading (the second degree in its two major-key settings) in about every fifth run; Bach
  never does.
- *Seventh chords on the beat and tones outside the scale*, and with them secondary dominants,
  are rarer than in Bach.
- *The beginning* still has more movement than Bach's settings of the same chorales (49.5% on
  set 1 and 49.1% on set 2, Bach 43.8 and 41.0%), inside his spread on both.
- *Agreement with Bach* stays below what he agrees with himself. The figures of the default
  model on set 1 are about one point too good (see "What a leak in the split is worth").
- *Doubled leading notes, voice crossings and leaps of a seventh*, which a harmony teacher marks,
  are about as frequent as in Bach or rarer: the leading note in two voices of a dominant chord in
  2.8% of such chords on set 1 and 4.0% on set 2 (Bach 3.1%), crossings 0.49 and 0.48 per 100
  sixteenths (0.84), sevenths 0.105 and 0.091 (0.105).
- *Invented melodies.* What sets outstanding chorale melodies apart could not be measured, so
  the type `herausragend` promises a melody like those of the chorales without extremes and rare
  turns, and no more than that. The melodies hold fewer sequences of notes known from other
  chorales. 19 of the 50 poems set by Schubert, among them the Erlkönig, do not suit a chorale.
