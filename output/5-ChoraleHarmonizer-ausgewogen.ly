\version "2.24.0"
\language "deutsch"

\header {
  title = "Christ lag in Todesbanden"
  subtitle = "BWV 278"
  composer = "Satz: ChoraleHarmonizer (ausgewogen)"
  tagline = ##f
}

global = { \key e \minor \time 4/4 }

sopran = {
  \partial 16*4 h'4 |
  ais'4 h'8 cis''8 d''4 e''4 |
  d''4 cis''4 h'4^\fermata h'8 a'8 |
  g'4 a'4 h'8 a'8 g'4 |
  fis'8 e'8 fis'4 e'4^\fermata \bar ":|." r4 |
  e'8 fis'8 g'4 a'4 e'8 fis'8 |
  g'4 a'4 h'4^\fermata h'4 |
  e''4 d''4 e''4 fis''8 e''8 |
  d''4 cis''4 h'4^\fermata cis''4 |
  d''8 c''8 h'8 c''8 d''4 a'4 |
  g'4 fis'4 e'2^\fermata |
  h'4 a'4 g'4 fis'4 |
  e'2.^\fermata \bar "|."
}

alt = {
  \partial 16*4 g'8 a'8 |
  g'4 fis'4 fis'4 g'4 |
  fis'4 fis'8 e'8 dis'4 fis'4 |
  e'4 d'8 cis'8 h4 e'4 |
  e'4 dis'4 h4 r4 |
  e'4 h4 e'4 c'4 |
  h4 e'4 dis'4 e'4 |
  g'4 fis'4 e'8 fis'8 ais'4 |
  fis'2 fis'4 g'4 |
  a'4 g'4 a'8 g'8 fis'4~ |
  fis'8 e'4 dis'8 h2 |
  fis'4 dis'4 e'4 dis'4 |
  h2. \bar "|."
}

tenor = {
  \partial 16*4 e'4 |
  e'4 d'8 cis'8 h4 h8 cis'8 |
  d'8 e'8 ais4 fis4 h4 |
  h4 a8 g8 fis4 h4 |
  a4. a8 g4 r4 |
  g8 a8 h4 a8 h8 a4 |
  g8 fis8 e8 fis8 fis4 g4 |
  c'8 h8 a8 h8 cis'2~ |
  cis'8 h4 ais8 d'4 e'4 |
  d'4 d'8 c'8 a8 h8 c'4 |
  h4. a8 g2 |
  fis4 h4 h4. a8 |
  gis2. \bar "|."
}

bass = {
  \partial 16*4 e8 fis8 |
  g8 a8 h8 ais8 h8 a8 g8 a8 |
  h8 e8 fis4 h,4_\fermata dis4 |
  e4 fis8 e8 dis4 e8 d8 |
  c4 h,4 e,4_\fermata r4 |
  e4. d8 c4. d8 |
  e8 d8 c4 h,4_\fermata e8 d8 |
  c4 d4 cis4 fis4 |
  h4 fis4 h,4_\fermata e4 |
  fis4 g4 fis4 d4 |
  dis4 h,4 e2_\fermata |
  dis4 h,8 a,8 e4 h,4 |
  e2._\fermata \bar "|."
}

akkorde = \chordmode {
  \partial 16*4 e4:m
  e4:dim/g h4:m s4 e4:m/g
  h4:m fis4 h4 h4/dis
  e4:m d4/fis h4/dis e4:m
  fis4:m7.5-/c h4:7 e4:m s4
  s4 s4 a4:m/c s4
  e4:m a4:m/c h4 e4:m
  c4 d4 cis4:m fis4
  h4:m fis4 h4:m cis4:dim/e
  d4/fis g4 d4/fis d4:7
  e4:m7+/dis h4:7 e4:m s4
  h4/dis h4:7 e4:m h4
  e4 s4 s4
}

textA = \lyricmode {
  "Christ" "lag" "in" __ _ "To" -- "des" -- "ban" -- _ "den" "für" __ _ "un" -- "ser" "Sünd'" __ _ "ge" -- "ge" -- _ _ "ben," "Dess" __ _ "wir" "sol" -- "len" __ _ "fröh" -- "lich" "sein," "Gott" "lo" -- "ben" "und" "ihm" __ _ "dank" -- "bar" "sein," "und" "sin" -- _ "gen" __ _ "Hal" -- "le" -- "lu" -- _ "ja," "Hal" -- "le" -- "lu" -- _ "ja!"
}

textB = \lyricmode {
  "der" "ist" "wie" -- _ "der" "er" -- "stan" -- _ "den" "und" __ _ "hat" "uns" "bracht" __ _ "das" "Le" -- _ _ "ben"
}

stufen = \lyricmode {
  "i"4
  \markup \concat { "i" \super "°6" }4 "v"4 \skip 4 \markup \concat { "i" \super "6" }4
  "v"4 "II"4 "V"4 \markup \concat { "V" \super "6" }4
  "i"4 \markup \concat { "VII" \super "6" }4 \markup \concat { "V" \super "6" }4 "i"4
  \markup \concat { "ii" \super "ø" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "4" "3" } }4 \markup \concat { "V" \super "7" }4 "i"4 \skip 4
  \skip 4 \skip 4 \markup \concat { "iv" \super "6" }4 \skip 4
  "i"4 \markup \concat { "iv" \super "6" }4 "V"4 "i"4
  "VI"4 "VII"4 \markup \concat { \raise #0.6 \fontsize #-3 \sharp "vi" }4 "II"4
  "v"4 "II"4 "v"4 \markup \concat { \raise #0.6 \fontsize #-3 \sharp "vi" \super "°6" }4
  \markup \concat { "VII" \super "6" }4 "III"4 \markup \concat { "VII" \super "6" }4 \markup \concat { "VII" \super "7" }4
  \markup \concat { "i" \super "maj2" }4 \markup \concat { "V" \super "7" }4 "i"4 \skip 4
  \markup \concat { "V" \super "6" }4 \markup \concat { "V" \super "7" }4 "i"4 "V"4
  "I"4 \skip 4 \skip 4
}

schluesse = \lyricmode {
  \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "GS (V)"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "GS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "HS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "GS (v)"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "GS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \markup \italic "GS"4 \skip 4 \skip 4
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
    \new Lyrics \with { \consists "Instrument_name_engraver" instrumentName = "e-Moll:" \override LyricText.self-alignment-X = #LEFT } \stufen
    \new Lyrics \with { \override LyricText.self-alignment-X = #LEFT } \schluesse
  >>
  >>
  \layout { indent = 18\mm }
}

\markup \small \wordwrap-string "Der Choral steht in e-dorisch: Die Stufen sind in e-Moll gelesen, die sechste Stufe ist hier meist die große. Stufen in e-Moll: Kleinbuchstaben heißen Mollterz, die Ziffern sind die des Generalbasses. GS Ganzschluss (in Klammern die Stufe, auf der er steht), HS Halbschluss."
