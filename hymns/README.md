# Hymns that Bach did not set

167 hymn melodies, Protestant and Catholic, from the 15th to the 19th century,
in the token format of this project (see `melody_input.py`): one token per
sixteenth, `^` for the fermata at the end of a line, `[:` and `:]` for repeats.

- `books/`: 129 melodies from four chorale books of 1755 to 1803, several to a
  file, without text. Each new melody begins with its line `Titel:`.
- `songs/`: 38 hymns with the first stanza under the notes, one to a file. The
  program harmonizes them directly:
  `python chorale_harmonizer.py hymns/songs/o-heiland-reiss-die-himmel-auf.txt --seed 0`
- `texts.txt`: the stanzas of 30 of these hymns and of "Der Mond ist
  aufgegangen", whose melody is in `examples/`.

`hymns.py` reads them, and `train_melody_model.py` mixes them, with a small
weight, into the chorales from which the model for new melodies learns.

## What is left out

Every melody that Bach set. The 366 settings in `bach-chorales/` were compared
by the notes: no melody in `books/` shares 70 % of its notes in the same order,
or 20 % of its sequences of eight intervals, with one of them. Among the songs,
three come close by that measure ("Maria zu lieben", "Morgenstern der finstern
Nacht", "Wie soll ich dich empfangen"); by the measure that this project uses
for versions of the same tune (`data_prep.related_chorales`) none of the 38 is
related to a chorale. Bach's sacred songs and organ chorales outside these 366 settings (BWV 439 to 507,
517, 599 to 771 and 1085 to 1120) were compared by title only. That list was
compiled from memory and not checked against the catalogue.

## Origin and changes

**books/** comes from the [Chorale Corpus](https://github.com/Chorale-Corpus),
transcribed there from the printed books. When you use these files, cite the
data report: Gerhardt, K., Hentschel, J., Phan, V. D., Kirsch, M., Kirsch, K.,
& Gotham, M. R. H. (2026). Beyond Ba(t)ch: A Multimodal Meta-Corpus of Digital
Chorale Transcriptions and Related Data. *Transactions of the International
Society for Music Information Retrieval*, 9(1), 440–455.
<https://doi.org/10.5334/tismir.226>

| File | Book | Melodies | Source |
|---|---|---|---|
| `rein.txt` | Johann Balthasar Rein, *Vierstimmig Choralbuch*, 1755 | 54 | [10.5281/zenodo.21798095](https://doi.org/10.5281/zenodo.21798095) |
| `schiorring.txt` | Niels Schiørring, *Choral-Bog*, 1783 | 16 | [10.5281/zenodo.21796999](https://doi.org/10.5281/zenodo.21796999) |
| `zinck.txt` | Bendix Friedrich Zinck, *Vollständige Sammlung der Melodien*, 1785 | 34 | [10.5281/zenodo.21798059](https://doi.org/10.5281/zenodo.21798059) |
| `kittel.txt` | Johann Christian Kittel, *Vierstimmige Choräle*, 1803 | 25 | [10.5281/zenodo.21797367](https://doi.org/10.5281/zenodo.21797367) |

Changed here: only the top voice is kept, and of several versions of a tune only
the one in the oldest book. (Georg Christian Apel's book of 1832,
[10.5281/zenodo.21798363](https://doi.org/10.5281/zenodo.21798363), was read as
well and added no new tune.) Note values are doubled or halved so that the usual
note is a quarter; the last note of a line is lengthened or shortened where the
bar of the source is incomplete; key and mode are measured on the melody. Titles
have s for the long s, and some misread letters are corrected. The comment line
above each melody is the name of the piece in the source.

**songs/** and **texts.txt** come from the scores and texts in articles of the
German Wikipedia. Each file names the article and its revision, which is at
`https://de.wikipedia.org/w/index.php?oldid=REVISION`; the authors are in the
version history of the article. The hymns themselves are in the public domain.

Changed here: only the melody is kept, with a fermata at the end of each line;
rests are added to the note before them; bars in 2/4, 6/4 and 6/8 are written as
4/4 or 3/4, because Bach's chorales have no others. The comment in each file
says which of this applies.

## License

These files are not covered by the MIT License of this repository.

- `books/`: [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/),
  the license of the source.
- `songs/` and `texts.txt`: [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/),
  the license of Wikipedia.
