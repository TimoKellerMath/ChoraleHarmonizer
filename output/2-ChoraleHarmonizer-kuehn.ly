\version "2.24.0"
\language "deutsch"

\header {
  title = "Befiehl du deine Wege"
  subtitle = "BWV 271"
  composer = "Satz: ChoraleHarmonizer (kuehn)"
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
  \partial 16*4 d'8 e'8 |
  fis'4 e'8 fis'8~ fis'8 e'4 d'8~ |
  d'8 cis'16 h16 cis'16 d'16 e'8 cis'4 fis'4 |
  fis'4 fis'4 g'4. e'8 |
  d'2. fis'4 |
  e'4 fis'4 d'4 e'4 |
  fis'2 g'4 dis'4 |
  d'8 g'4 fis'8~ fis'8 e'16 dis'16 e'4~ |
  e'8 d'16 cis'16 d'2 fis'8 gis'16 a'16 |
  ais'8 h'8 cis''4. h'4 ais'8 |
  h'8 a'8 g'8 fis'8 gis'4 fis'4 |
  e'4 d'4. cis'16 h16 cis'8 e'8 |
  d'4 cis'8 h8 cis'4 \bar "|."
}

tenor = {
  \partial 16*4 h4 |
  h8 d'8 e'8 h8 h4. a8 |
  h8 g8 a8 h8 ais4 ais4 |
  h2~ h8 ais16 gis16 ais4 |
  fis2. h4 |
  h4 d'4 g4 g4 |
  a2 h4 c'4 |
  h8 e'8 fis'8 dis'8 d'8 cis'16 h16 h4 |
  h2. h4 |
  e'8 fis'8 g'4 fis'4. fis'16 e'16 |
  d'8 fis'8 h4 e'4 h4 |
  h8 cis'8 d'8 cis'8 h8 g4 h8 |
  h4 ais8 gis8 ais4 \bar "|."
}

bass = {
  \partial 16*4 h,8 cis8 |
  d4 cis8 dis8 e4 fis4 |
  g8 e8 a8 g8 fis4_\fermata fis4 |
  h,8 cis8 d8 h,8 e8 g8 fis8 fis,8 |
  h,2._\fermata h8 a8 |
  g4 fis4 g8 fis8 e4 |
  d8 cis8 d4 g,4_\fermata fis4 |
  g4 a4 h4 e4 |
  h2._\fermata h,4 |
  cis8 h,8 ais,4 h,8 d8 fis4 |
  g8 fis8 e8 d8 cis4_\fermata dis4 |
  e4 h,8 a,8 g,4 fis,8 e,8 |
  fis,2._\fermata \bar "|."
}

akkorde = \chordmode {
  \partial 16*4 h4:m
  h4:m/d a4/cis e4:m d4/fis
  e4:m7/g a4 fis4 s4
  h4:m h4:m/d cis4:m7.5-/e fis4:7
  h4:m s4 s4 s4
  cis4:m7.5-/g d4/fis g4 cis4:dim/e
  d4 s4 g4 fis4:dim7
  g4 dis4:dim/a g4:maj7/h e4:m
  h4:m s4 s4 s4
  ais4:dim/cis ais4:dim7 h4:m/d fis4
  g4 e4:m cis4:m h4/dis
  e4:m h4:m e4:m7/g e4:m
  h4:m/fis fis4 s4
}

textA = \lyricmode {
  "Be" -- "fiehl" "du" "dei" -- "ne" "We" -- "ge," "und" "was" "dein" "Her" -- _ "ze" "kränkt," "Der" "Wol" -- _ "ken," "Luft" "und" "Win" -- "den" "gibt" "We" -- "ge," "Lauf" "und" "Bahn," "der" "wird" __ _ "auch" "We" -- "ge" "fin" -- "den," "da" "dein" "Fuss" "ge" -- "hen" __ _ "kann."
}

textB = \lyricmode {
  "der" "al" -- "ler" -- "treu" -- "sten" "Pfle" -- "ge" "des," "der" "den" "Him" -- _ "mel" "lenkt."
}

stufen = \lyricmode {
  "i"4
  \markup \concat { "i" \super "6" }4 \markup \concat { "VII" \super "6" }4 "iv"4 \markup \concat { "III" \super "6" }4
  \markup \concat { "iv" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "VII"4 "V"4 \skip 4
  "i"4 \markup \concat { "i" \super "6" }4 \markup \concat { "ii" \super "ø" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 \markup \concat { "V" \super "7" }4
  "i"4 \skip 4 \skip 4 \skip 4
  \markup \concat { "ii" \super "ø" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "4" "3" } }4 \markup \concat { "III" \super "6" }4 "VI"4 \markup \concat { "ii" \super "°6" }4
  "III"4 \skip 4 "VI"4 \markup \concat { "v" \super "°7" }4
  "VI"4 \markup \concat { \raise #0.6 \fontsize #-3 \sharp "iii" \super "°" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "4" } }4 \markup \concat { "VI" \super "maj" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "iv"4
  "i"4 \skip 4 \skip 4 \skip 4
  \markup \concat { \raise #0.6 \fontsize #-3 \sharp "vii" \super "°6" }4 \markup \concat { \raise #0.6 \fontsize #-3 \sharp "vii" \super "°7" }4 \markup \concat { "i" \super "6" }4 "V"4
  "VI"4 "iv"4 "ii"4 \markup \concat { "I" \super "6" }4
  "iv"4 "i"4 \markup \concat { "iv" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "iv"4
  \markup \concat { "i" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "4" } }4 "V"4 \skip 4
}

schluesse = \lyricmode {
  \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "HS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \markup \italic "GS"4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "GS (VI)"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \markup \italic "PS"4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \markup \italic "HS"4 \skip 4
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

\markup \small \wordwrap-string "Der Choral steht in fis-phrygisch: Die Stufen sind in h-Moll gelesen, sein Grundton fis ist dort die V. Stufe. Stufen in h-Moll: Kleinbuchstaben heißen Mollterz, die Ziffern sind die des Generalbasses. GS Ganzschluss (in Klammern die Stufe, auf der er steht), HS Halbschluss, PS Plagalschluss."
