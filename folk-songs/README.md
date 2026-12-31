# Folk songs

7,238 European folk songs in ABC notation, most of them German, one line of
music per line of verse. They are melodies with titles; the collection has no
lyrics. `folk_songs.py` reads them, and `train_melody_model.py` pre-trains the
model that invents chorale melodies on them.

`texts.txt` holds the words of 23 German songs from another source (below),
107 stanzas in all. They are texts to choose from for a new melody
(`python compose.py --texts Volkslieder`); nothing is trained on them.

## The melodies

**Origin.** The Essen folk song collection, encoded under the supervision of
Helmut Schaffrath and continued by Ewa Dahlig-Turek
(<https://www.esac-data.org>); the ABC files are by Seymour Schlien. The 25
files here are unchanged copies from the corpus of music21 10.5.2
(`corpus/essenFolksong`). Left out are the Chinese songs (`han1.abc`,
`han2.abc`) and four test files (`test*.abc`).

**License.** These files are not covered by the MIT License of this
repository. Their legal status is unclear, and the permission that music21
has received is for non-commercial distribution and use: see
[license.txt](license.txt), the note that music21 ships with them.

## The words

**Origin.** Articles of the German Wikipedia. The comment above each song in
`texts.txt` names its author or its age, the article and the revision, which is
at `https://de.wikipedia.org/w/index.php?oldid=REVISION`; the authors of an
article are in its version history. The songs themselves are old: most were
printed before 1900, and the latest addition, the second stanza of "Es geht ein
dunkle Wolk herein", is of 1908.

**Changes.** Footnotes, numbers of the stanzas and marks for repeated lines are
left out. Of three songs only the stanza under the notes of the article is
used, or used as the first one. The two long lines of "All mein Gedanken, die
ich hab" are divided, three dashes are commas, and where the article offers two
wordings of a line one is chosen. "Im schönsten Wiesengrunde" has two of its 13
stanzas, and "Komm, lieber Mai, und mache" the version set by Mozart.

**License.** [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/),
the license of Wikipedia, not the MIT License of this repository.
