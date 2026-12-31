\version "2.24.0"
\language "deutsch"

\header {
  title = "Der Tag bricht an"
  subtitle = "Melodie: Beispiel zu ChoraleHarmonizer"
  composer = "Satz: ChoraleHarmonizer"
  tagline = ##f
}

global = { \key g \major \time 4/4 }

sopran = {
  \partial 16*4 d'4 |
  g'4 a'4 h'4 g'4 |
  c''4 h'4 a'4^\fermata a'4 |
  h'4 c''4 d''4 c''4 |
  h'8 a'8 g'2^\fermata \bar ":|." h'4 |
  d''4 d''4 e''4 d''4 |
  c''4 h'4 a'4^\fermata a'4 |
  h'4 g'4 e'4 a'4 |
  g'4 fis'4 g'4^\fermata d''4 |
  e''4 d''4 c''4 h'4 |
  a'4 g'2^\fermata \bar "|."
}

alt = {
  \partial 16*4 h4 |
  d'4 d'4 d'4 e'8 fis'8 |
  g'8 fis'8 g'4 fis'4 fis'4 |
  g'4 g'4 g'4 g'4~ |
  g'8 fis'8 d'2 g'4 |
  a'4 g'4 g'4 fis'4 |
  e'4 d'8 e'8 fis'4 fis'4 |
  g'4 d'4 c'8 h8 a8 d'8 |
  e'4 d'4 d'4 g'4 |
  g'4 fis'4 e'4 d'4 |
  g'8 fis'8 d'2 \bar "|."
}

tenor = {
  \partial 16*4 g4 |
  h4 a4 g8 a8 h4 |
  e'8 d'8 h8 cis'8 d'4 d'4 |
  d'4 e'4 d'4 e'4 |
  d'4 h2 d'4 |
  d'8 c'8 h4 c'8 h8 a8 h8 |
  g8 a8 h8 c'8 d'4 d'4 |
  d'4 g4 g4 d'4 |
  h8 cis'8 a4 h4 h4 |
  c'8 h8 a8 gis8 g8 a8 h8 c'8 |
  d'4 h2 \bar "|."
}

bass = {
  \partial 16*4 g,4 |
  g4 fis4 g8 fis8 e8 d8 |
  c8 d8 e4 fis4_\fermata d4 |
  g4 e4 h,4 c4 |
  d8 d,8 g,2_\fermata g4 |
  fis4 g4 c4 d4 |
  e8 fis8 g4 d4_\fermata d4 |
  g8 a8 h8 g8 c'4 fis4 |
  e4 d4 g,4_\fermata g,4 |
  c4 d4 e8 fis8 g4 |
  d4 g,2_\fermata \bar "|."
}

akkorde = \chordmode {
  \partial 16*4 g4
  s4 d4/fis g4 e4:m
  c4 e4:m d4/fis d4
  g4 c4/e g4/h c4
  g4/d g4 s4 s4
  d4/fis g4 c4 d4
  c4/e g4 d4 s4
  g4 s4 c4/g d4/fis
  e4:m d4 g4 s4
  c4 d4 c4/e g4
  d4 g4 s4
}

textA = \lyricmode {
  "Der" "Tag" "bricht" "an," "die" "Nacht" "ver" -- "geht," "das" "Licht" "steigt" "aus" "den" "Wäl" -- _ "dern;" "Nun" "sing," "mein" "Herz," "und" "fang" "es" "an," "was" "die" -- "ser" "Tag" "dir" "brin" -- "gen" "kann," "mit" "Dank" "und" "fro" -- "hem" "Mu" -- "te."
}

textB = \lyricmode {
  "der" "Tau" "noch" "auf" "den" "Wie" -- "sen" "steht" "und" "Ne" -- "bel" "auf" "den" "Fel" -- _ "dern."
}

stufen = \lyricmode {
  "I"4
  \skip 4 \markup \concat { "V" \super "6" }4 "I"4 "vi"4
  "IV"4 "vi"4 \markup \concat { "V" \super "6" }4 "V"4
  "I"4 \markup \concat { "IV" \super "6" }4 \markup \concat { "I" \super "6" }4 "IV"4
  \markup \concat { "I" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "4" } }4 "I"4 \skip 4 \skip 4
  \markup \concat { "V" \super "6" }4 "I"4 "IV"4 "V"4
  \markup \concat { "IV" \super "6" }4 "I"4 "V"4 \skip 4
  "I"4 \skip 4 \markup \concat { "IV" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "4" } }4 \markup \concat { "V" \super "6" }4
  "vi"4 "V"4 "I"4 \skip 4
  "IV"4 "V"4 \markup \concat { "IV" \super "6" }4 "I"4
  "V"4 "I"4 \skip 4
}

schluesse = \lyricmode {
  \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "HS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "GS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \markup \italic "GS"4 \skip 4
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
    \new Lyrics \with { \consists "Instrument_name_engraver" instrumentName = "G-Dur:" \override LyricText.self-alignment-X = #LEFT } \stufen
    \new Lyrics \with { \override LyricText.self-alignment-X = #LEFT } \schluesse
  >>
  >>
  \layout { indent = 18\mm }
}

\markup \small \wordwrap-string "Stufen in G-Dur: Kleinbuchstaben heißen Mollterz, die Ziffern sind die des Generalbasses. GS Ganzschluss, HS Halbschluss."
