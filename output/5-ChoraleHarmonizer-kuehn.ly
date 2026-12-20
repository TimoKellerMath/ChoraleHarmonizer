\version "2.24.0"
\language "deutsch"

\header {
  title = "Christ lag in Todesbanden"
  subtitle = "BWV 278"
  composer = "Satz: ChoraleHarmonizer (kuehn)"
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
  \partial 16*4 fis'4 |
  fis'4 e'4 d'8 fis'8 g'4 |
  a'8 g'8 a'8 fis'8 g'4 fis'4 |
  e'4 e'4 dis'4 e'4 |
  e'8 cis'8 dis'4 h4 r4 |
  h4 e'8 d'8 e'8 d'8 e'8 d'16 c'16 |
  h8 g'4 fis'8 g'4 g'4 |
  g'4 g'8 a'8 h'8 ais'8 h'4 |
  fis'8 g'8 a'8 fis'8 g'4 g'4 |
  a'4 g'4 a'8 g'8 a'4 |
  d'4 dis'4 h2 |
  fis'8 dis'8 e'8 fis'8 e'4 dis'4 |
  h2. \bar "|."
}

tenor = {
  \partial 16*4 h4 |
  e'4 h4 h4 cis'4 |
  a8 h8 a8 d'8 d'4 h4 |
  h4 a4 fis4 h4 |
  c'8 a16 g16 fis8 h8 g4 r4 |
  g8 fis8 c'4 c'8 h8 a4 |
  g8 h8 c'4 d'4 d'4 |
  c'8 h8 d'8 c'8 h8 cis'8 d'8 cis'8 |
  h4 a8 d'8 d'4 e'4 |
  d'4 d'8 e'8 d'4 d'8 c'8 |
  h8 cis'8 h8 a8 g2 |
  h4 e4 h4 h8 a8 |
  gis2. \bar "|."
}

bass = {
  \partial 16*4 dis8 e8 |
  fis4 g8 a8 h4 a8 g8 |
  fis8 e8 fis8 d8 g4_\fermata dis4 |
  e8 d8 c8 h,8 a,4 e4 |
  a,4 h,4 e,4_\fermata r4 |
  e8 d8 c8 h,8 a,8 h,8 c8 d8 |
  e8 d8 c8 d8 g4_\fermata g4 |
  c'4 h8 a8 g8 fis8 e4 |
  fis8 e8 fis8 d8 g4_\fermata e4 |
  fis4 g4 fis8 e8 fis4 |
  g8 a8 h8 h,8 e2_\fermata |
  dis8 h,8 cis8 dis8 e4 h,4 |
  e2._\fermata \bar "|."
}

akkorde = \chordmode {
  \partial 16*4 h4/dis
  fis4:7 e4:m/g h4:m a4:7
  d4/fis fis4:m g4 h4/dis
  e4:m a4:m/c h4:7/a e4:m
  fis4:m7.5-/a h4 e4:m s4
  s4 c4 a4:m a4:m/c
  e4:m a4:m7/c g4 s4
  c4 g4/h e4:m/g cis4:m7/e
  h4:m/fis fis4:m g4 cis4:dim/e
  d4/fis g4 d4/fis s4
  g4 h4 e4:m s4
  h4/dis a4/cis e4:m h4
  e4 s4 s4
}

textA = \lyricmode {
  "Christ" "lag" "in" __ _ "To" -- "des" -- "ban" -- _ "den" "für" __ _ "un" -- "ser" "Sünd'" __ _ "ge" -- "ge" -- _ _ "ben," "Dess" __ _ "wir" "sol" -- "len" __ _ "fröh" -- "lich" "sein," "Gott" "lo" -- "ben" "und" "ihm" __ _ "dank" -- "bar" "sein," "und" "sin" -- _ "gen" __ _ "Hal" -- "le" -- "lu" -- _ "ja," "Hal" -- "le" -- "lu" -- _ "ja!"
}

textB = \lyricmode {
  "der" "ist" "wie" -- _ "der" "er" -- "stan" -- _ "den" "und" __ _ "hat" "uns" "bracht" __ _ "das" "Le" -- _ _ "ben"
}

stufen = \lyricmode {
  \markup \concat { "V" \super "6" }4
  \markup \concat { "II" \super "7" }4 \markup \concat { "i" \super "6" }4 "v"4 \markup \concat { "IV" \super "7" }4
  \markup \concat { "VII" \super "6" }4 "ii"4 "III"4 \markup \concat { "V" \super "6" }4
  "i"4 \markup \concat { "iv" \super "6" }4 \markup \concat { "V" \super "2" }4 "i"4
  \markup \concat { "ii" \super "ø" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "V"4 "i"4 \skip 4
  \skip 4 "VI"4 "iv"4 \markup \concat { "iv" \super "6" }4
  "i"4 \markup \concat { "iv" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "III"4 \skip 4
  "VI"4 \markup \concat { "III" \super "6" }4 \markup \concat { "i" \super "6" }4 \markup \concat { \raise #0.6 \fontsize #-3 \sharp "vi" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4
  \markup \concat { "v" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "4" } }4 "ii"4 "III"4 \markup \concat { \raise #0.6 \fontsize #-3 \sharp "vi" \super "°6" }4
  \markup \concat { "VII" \super "6" }4 "III"4 \markup \concat { "VII" \super "6" }4 \skip 4
  "III"4 "V"4 "i"4 \skip 4
  \markup \concat { "V" \super "6" }4 \markup \concat { "IV" \super "6" }4 "i"4 "V"4
  "I"4 \skip 4 \skip 4
}

schluesse = \lyricmode {
  \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "GS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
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

\markup \small \wordwrap-string "Der Choral steht in e-dorisch: Die Stufen sind in e-Moll gelesen, die sechste Stufe ist hier meist die große. Stufen in e-Moll: Kleinbuchstaben heißen Mollterz, die Ziffern sind die des Generalbasses. GS Ganzschluss."
