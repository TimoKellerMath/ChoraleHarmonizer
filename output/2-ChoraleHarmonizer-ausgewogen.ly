\version "2.24.0"
\language "deutsch"

\header {
  title = "Befiehl du deine Wege"
  subtitle = "BWV 271"
  composer = "Satz: ChoraleHarmonizer (ausgewogen)"
  tagline = ##f
}

global = { \key h \minor \time 4/4 }

sopran = {
  \partial 16*4 fis'4 |
  h'4 a'4 g'4 fis'4 |
  e'2 fis'4^\fermata cis''4 |
  d''4 d''4 cis''8 h'8 cis''4 |
  h'2.^\fermata \bar ":|." d''4 |
  cis''8 h'8 a'4 h'4 cis''4 |
  d''2 d''4^\fermata a'4 |
  h'4 a'4 g'4 g'4 |
  fis'2.^\fermata d''4 |
  cis''8 d''8 e''4 d''4 cis''4 |
  h'2 cis''4^\fermata fis'4 |
  g'4 fis'4 e'4 a'8 g'8 |
  fis'2.^\fermata \bar "|."
}

alt = {
  \partial 16*4 d'4 |
  g'4 fis'8 e'8 d'8 e'4 d'8 |
  d'8 cis'16 h16 cis'4 d'4 e'4 |
  fis'4 fis'4 g'4 fis'4 |
  fis'2. fis'4 |
  fis'4 fis'4 g'4 g'4 |
  fis'8 e'8 fis'8 g'8 a'4 fis'4 |
  g'4 fis'2~ fis'8 e'8 |
  d'2. a'4 |
  a'4 h'8 a'8 fis'2 |
  a'4 gis'4 a'4 fis'4 |
  fis'8 e'4 d'16 cis'16~ cis'8 cis'16 d'16 e'4 |
  dis'4 cis'8 h8 cis'4 \bar "|."
}

tenor = {
  \partial 16*4 h4 |
  d'4 cis'4 h8 a8 a4 |
  h4 a4 a4 a4 |
  a4. gis8 ais8 h4 ais8 |
  d'2. h4 |
  a4 d'4 d'8 e'8 e'4 |
  a2 d'4 d'4 |
  d'4 c'4 d'4 e'8 a8 |
  a2. fis'4 |
  e'4 g'8 fis'8 d'8 e'8 fis'4 |
  fis'8 e'16 d'16 h4 e'4 h4 |
  h4. a8 h4 a4 |
  h4 ais2 \bar "|."
}

bass = {
  \partial 16*4 h,4 |
  g,4 a,4 h,8 cis8 d4 |
  g,4 a,4 d,4_\fermata a8 g8 |
  fis4 h4 e4 fis4 |
  h,2._\fermata h4 |
  fis8 g8 a4 g8 fis8 e4 |
  d8 cis8 d8 e8 fis4_\fermata d4 |
  g,4 a,4 h,4 cis4 |
  d2._\fermata d4 |
  a4 g8 a8 h4 fis8 e8 |
  d4 e4 a,4_\fermata dis4 |
  e4 fis4 g4 fis8 e8 |
  h2 fis4_\fermata \bar "|."
}

akkorde = \chordmode {
  \partial 16*4 h4:m
  g4 fis4:m/a g4/h d4
  e4:m7/g a4 d4 a4
  d4/fis h4:m7/a e4:dim7 fis4
  h4:m s4 s4 s4
  fis4:m d4/a g4 cis4:dim/e
  d4 s4 d4/fis d4
  g4 fis4:dim/a g4:maj7/h a4:7/cis
  d4 s4 s4 s4
  a4 e4:m/g h4:m s4
  h4:m7/d e4 a4 h4/dis
  e4:m d4/fis cis4:m7.5-/g fis4:m7
  h4 s4 fis4
}

textA = \lyricmode {
  "Be" -- "fiehl" "du" "dei" -- "ne" "We" -- "ge," "und" "was" "dein" "Her" -- _ "ze" "kränkt," "Der" "Wol" -- _ "ken," "Luft" "und" "Win" -- "den" "gibt" "We" -- "ge," "Lauf" "und" "Bahn," "der" "wird" __ _ "auch" "We" -- "ge" "fin" -- "den," "da" "dein" "Fuss" "ge" -- "hen" __ _ "kann."
}

textB = \lyricmode {
  "der" "al" -- "ler" -- "treu" -- "sten" "Pfle" -- "ge" "des," "der" "den" "Him" -- _ "mel" "lenkt."
}

stufen = \lyricmode {
  "i"4
  "VI"4 \markup \concat { "v" \super "6" }4 \markup \concat { "VI" \super "6" }4 "III"4
  \markup \concat { "iv" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "VII"4 "III"4 "VII"4
  \markup \concat { "III" \super "6" }4 \markup \concat { "i" \super "2" }4 \markup \concat { "iv" \super "°7" }4 "V"4
  "i"4 \skip 4 \skip 4 \skip 4
  "v"4 \markup \concat { "III" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "4" } }4 "VI"4 \markup \concat { "ii" \super "°6" }4
  "III"4 \skip 4 \markup \concat { "III" \super "6" }4 "III"4
  "VI"4 \markup \concat { "v" \super "°6" }4 \markup \concat { "VI" \super "maj" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 \markup \concat { "VII" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4
  "III"4 \skip 4 \skip 4 \skip 4
  "VII"4 \markup \concat { "iv" \super "6" }4 "i"4 \skip 4
  \markup \concat { "i" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "IV"4 "VII"4 \markup \concat { "I" \super "6" }4
  "iv"4 \markup \concat { "III" \super "6" }4 \markup \concat { "ii" \super "ø" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "4" "3" } }4 \markup \concat { "v" \super "7" }4
  "I"4 \skip 4 "V"4
}

schluesse = \lyricmode {
  \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "GS (III)"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \markup \italic "GS"4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "GS (VII)"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "HS"4
}

\score {
  <<
  \new ChordNames { \germanChords \akkorde }
  \new ChoirStaff <<
    \new Staff \with { instrumentName = \markup \center-column { "Sopran" "Alt" } } <<
      \clef treble \global
      \new Voice = "sopran" { \voiceOne \sopran }
      \new Voice { \voiceTwo \alt }
    >>
    \new Lyrics \lyricsto "sopran" \textA
    \new Lyrics \lyricsto "sopran" \textB
    \new Staff \with { instrumentName = \markup \center-column { "Tenor" "Bass" } } <<
      \clef bass \global
      \new Voice { \voiceOne \tenor }
      \new Voice { \voiceTwo \bass }
    >>
    \new Lyrics \with { \consists "Instrument_name_engraver" instrumentName = "h-Moll:" \override LyricText.self-alignment-X = #LEFT } \stufen
    \new Lyrics \with { \override LyricText.self-alignment-X = #LEFT } \schluesse
  >>
  >>
  \layout { indent = 18\mm }
}

\markup \small \wordwrap-string "Der Choral steht in fis-phrygisch: Die Stufen sind in h-Moll gelesen, sein Grundton fis ist dort die V. Stufe. Stufen in h-Moll: Kleinbuchstaben heißen Mollterz, die Ziffern sind die des Generalbasses. GS Ganzschluss (in Klammern die Stufe, auf der er steht), HS Halbschluss."
