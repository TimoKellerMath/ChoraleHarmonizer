\version "2.24.0"
\language "deutsch"

\header {
  title = "Befiehl du deine Wege"
  subtitle = "BWV 271"
  composer = "Satz: Johann Sebastian Bach"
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
  d'4 d'4 e'4 a4 |
  h4 a4 a4 fis'4 |
  fis'4 fis'4 fis'4 fis'8 e'8 |
  d'2. fis'4 |
  g'4 fis'8 e'8 d'4 g'4 |
  g'4 fis'8 e'8 fis'4 fis'4 |
  g'4 fis'4 fis'4 e'4 |
  dis'2. e'4 |
  e'4 a'8 gis'8 fis'8 gis'8 a'4 |
  a'4 gis'4 a'4 a4 |
  e'4 a8 h8 cis'8 d'8 e'4~ |
  e'8 cis'8 d'4 cis'4 \bar "|."
}

tenor = {
  \partial 16*4 a4 |
  g4 a4 h8 cis'8 d'4 |
  d'4 cis'4 d'4 cis'4~ |
  cis'4 h4 h4 ais4 |
  h2. h8 a8 |
  g4 d'8 cis'8 h8 a8 g8 a8 |
  h4 a8 g8 a4 d'4 |
  d'4 c'4 h4 h4 |
  h2. h4 |
  a8 h8 cis'4 d'4 e'4 |
  fis'4 e'4 e'4 d'8 cis'8 |
  h8 cis'8 d'4 a8 h8 cis'4~ |
  cis'8 fis8 h4 ais4 \bar "|."
}

bass = {
  \partial 16*4 d4 |
  g4 fis4 e4 d4 |
  g,4 a,4 d4_\fermata ais,4 |
  h,8 cis8 d8 e8 fis4 fis,4 |
  h,2._\fermata h4 |
  e4 fis4 g8 fis8 e4 |
  d2 d4_\fermata d4 |
  g8 fis8 e8 dis8 e8 fis8 g8 e8 |
  h2._\fermata gis4 |
  a4 a,4 h,4 cis4 |
  d4 e4 a,4_\fermata d4 |
  e4 fis8 g8 a8 g8 fis8 e8 |
  d4 cis8 h,8 fis4_\fermata \bar "|."
}

akkorde = \chordmode {
  \partial 16*4 d4
  g4 d4/fis e4:m d4
  e4:m7/g a4 d4 fis4/ais
  d4:maj7/cis h4:m/d s4 fis4
  h4:m s4 s4 s4
  cis4:dim/e d4/fis g4 cis4:dim/e
  g4/d d4 s4 s4
  g4 fis4:m7.5-/e g4:maj7/fis e4:m/g
  h4 s4 s4 e4:7/gis
  a4 s4 h4:m a4/cis
  h4:m7/d e4 a4 d4
  e4:m d4/fis a4 fis4:m7
  d4:maj7 h4:m fis4
}

textA = \lyricmode {
  "Be" -- "fiehl" "du" "dei" -- "ne" "We" -- "ge," "und" "was" "dein" "Her" -- _ "ze" "kränkt," "Der" "Wol" -- _ "ken," "Luft" "und" "Win" -- "den" "gibt" "We" -- "ge," "Lauf" "und" "Bahn," "der" "wird" __ _ "auch" "We" -- "ge" "fin" -- "den," "da" "dein" "Fuss" "ge" -- "hen" __ _ "kann."
}

textB = \lyricmode {
  "der" "al" -- "ler" -- "treu" -- "sten" "Pfle" -- "ge" "des," "der" "den" "Him" -- _ "mel" "lenkt."
}

stufen = \lyricmode {
  "III"4
  "VI"4 \markup \concat { "III" \super "6" }4 "iv"4 "III"4
  \markup \concat { "iv" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "VII"4 "III"4 \markup \concat { "V" \super "6" }4
  \markup \concat { "III" \super "maj2" }4 \markup \concat { "i" \super "6" }4 \skip 4 "V"4
  "i"4 \skip 4 \skip 4 \skip 4
  \markup \concat { "ii" \super "°6" }4 \markup \concat { "III" \super "6" }4 "VI"4 \markup \concat { "ii" \super "°6" }4
  \markup \concat { "VI" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "4" } }4 "III"4 \skip 4 \skip 4
  "VI"4 \markup \concat { "v" \super "ø2" }4 \markup \concat { "VI" \super "maj2" }4 \markup \concat { "iv" \super "6" }4
  "I"4 \skip 4 \skip 4 \markup \concat { "IV" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4
  "VII"4 \skip 4 "i"4 \markup \concat { "VII" \super "6" }4
  \markup \concat { "i" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "IV"4 "VII"4 "III"4
  "iv"4 \markup \concat { "III" \super "6" }4 "VII"4 \markup \concat { "v" \super "7" }4
  \markup \concat { "III" \super "maj7" }4 "i"4 "V"4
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
