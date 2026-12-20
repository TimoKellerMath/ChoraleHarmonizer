\version "2.24.0"
\language "deutsch"

\header {
  title = "O Welt, sieh’ hier dein Leben"
  subtitle = "BWV 394"
  composer = "Satz: ChoraleHarmonizer (konservativ)"
  tagline = ##f
}

global = { \key a \major \time 4/4 }

sopran = {
  \partial 16*4 cis''8 h'8 |
  a'4 h'4 cis''8 d''8 e''4 |
  d''2 cis''4^\fermata cis''8 d''8 |
  e''4 e''4 h'4 cis''8 h'8 |
  a'2 gis'4^\fermata e'4 |
  a'4 h'4 cis''8 h'8 cis''8 d''8 |
  h'2^\fermata r4 cis''8 h'8 |
  a'4 h'4 cis''8 d''8 e''4 |
  d''2 cis''4^\fermata cis''8 d''8 |
  e''4 e''4 h'4 cis''8 h'8 |
  a'2 gis'4^\fermata e'4 |
  a'4 h'4 cis''8 d''8 e''8 d''8 |
  cis''4 h'4 a'4^\fermata \bar "|."
}

alt = {
  \partial 16*4 a'8 gis'8 |
  fis'4 gis'4 a'4 h'8 a'8 |
  a'8 gis'16 fis'16 gis'4 a'4 a'4 |
  h'4 a'4 gis'8 fis'8 eis'8 gis'8 |
  gis'8 fis'16 eis'16 fis'8 dis'8 eis'4 cis'8 d'8 |
  cis'8 fis'8 gis'4 a'8 gis'8 a'4 |
  gis'2 r4 gis'4 |
  fis'4 gis'4 a'8 gis'8 a'8 gis'8 |
  fis'8 gis'16 fis'16 gis'4 a'4 a'4 |
  h'4 gis'8 a'8 h'4 a'8 gis'8 |
  gis'8 fis'16 eis'16 fis'4 e'4 e'4 |
  cis'8 fis'8 e'8 d'8 cis'4 gis'4 |
  e'8 fis'4 e'8 e'4 \bar "|."
}

tenor = {
  \partial 16*4 e'8 d'8 |
  cis'4 e'4 e'4 e'4 |
  e'4 e'4 e'4 e'4 |
  e'8 d'4 cis'8 e'4 cis'4 |
  cis'4 dis'4 cis'4 gis4 |
  a8 d'8~ d'4 e'4 e'4 |
  e'2 r4 cis'4 |
  cis'4 e'4 e'4 cis'8 h8 |
  a8 gis16 a16 h16 cis'16 h8 cis'4 e'8 fis'8 |
  h4 e'4 e'4 e'4 |
  a4 h4 h4 a4 |
  a8 d'8 cis'8 h8 a2 |
  a4. gis8 cis'4 \bar "|."
}

bass = {
  \partial 16*4 a,4 |
  d4. cis8 a,4 gis,8 a,8 |
  h,4 e4 a,4_\fermata a4 |
  gis4 a4 d4 cis4 |
  fis4 h,4 cis4_\fermata cis4 |
  fis4 e8 d8 cis4 a,4 |
  e2_\fermata r4 eis4 |
  fis4 e8 d8 cis8 h,8 a,4 |
  h,4 e4 a,4_\fermata a4 |
  gis8 fis8 e8 fis8 gis8 e8 a4 |
  fis8 e8 dis4 e4_\fermata cis4 |
  fis4 gis4 a4 e4 |
  a8 a,8 e4 a,4_\fermata \bar "|."
}

akkorde = \chordmode {
  \partial 16*4 a4
  d4:maj7 e4:7/d a4 e4/gis
  e4:7/h e4:7 a4 s4
  e4/gis a4 e4:7/d cis4
  fis4:m h4:7 cis4 cis4:m
  fis4:m e4:7 a4/cis a4
  e4 s4 s4 cis4/eis
  fis4:m e4 a4/cis a4
  h4:m7 e4:7 a4 s4
  e4/gis e4 e4/gis a4
  fis4:m7/e h4:7/dis e4 a4/cis
  fis4:m cis4:m7/gis a4 s4
  s4 e4 a4
}

textA = \lyricmode {
  "O" __ _ "Welt," "sieh'" "hier" __ _ "dein" "Le" -- "ben" "am" __ _ "Stamm" "des" "Kreu" -- "zes" __ _ "schwe" -- "ben," "dein" "Heil" "sinkt" "in" __ _ "den" __ _ "Tod," "der" __ _ "gro" -- "sse" "Fürst" __ _ "der" "Eh" -- "ren" "lässt" __ _ "wil" -- "lig" "sich" "be" -- _ "schwe" -- "ren" "mit" "Schlä" -- "gen," "Hohn" __ _ "und" __ _ "gro" -- "ssem" "Spott."
}

stufen = \lyricmode {
  "I"4
  \markup \concat { "IV" \super "maj7" }4 \markup \concat { "V" \super "2" }4 "I"4 \markup \concat { "V" \super "6" }4
  \markup \concat { "V" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "4" "3" } }4 \markup \concat { "V" \super "7" }4 "I"4 \skip 4
  \markup \concat { "V" \super "6" }4 "I"4 \markup \concat { "V" \super "2" }4 "III"4
  "vi"4 \markup \concat { "II" \super "7" }4 "III"4 "iii"4
  "vi"4 \markup \concat { "V" \super "7" }4 \markup \concat { "I" \super "6" }4 "I"4
  "V"4 \skip 4 \skip 4 \markup \concat { "III" \super "6" }4
  "vi"4 "V"4 \markup \concat { "I" \super "6" }4 "I"4
  \markup \concat { "ii" \super "7" }4 \markup \concat { "V" \super "7" }4 "I"4 \skip 4
  \markup \concat { "V" \super "6" }4 "V"4 \markup \concat { "V" \super "6" }4 "I"4
  \markup \concat { "vi" \super "2" }4 \markup \concat { "II" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "V"4 \markup \concat { "I" \super "6" }4
  "vi"4 \markup \concat { "iii" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "4" "3" } }4 "I"4 \skip 4
  \skip 4 "V"4 "I"4
}

schluesse = \lyricmode {
  \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "GS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \markup \italic "HS"4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "GS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "HS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "GS"4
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
    \new Staff \with { instrumentName = \markup \center-column { "Tenor" "Bass" } } <<
      \clef bass \global
      \new Voice { \voiceOne \tenor }
      \new Voice { \voiceTwo \bass }
    >>
    \new Lyrics \with { \consists "Instrument_name_engraver" instrumentName = "A-Dur:" \override LyricText.self-alignment-X = #LEFT } \stufen
    \new Lyrics \with { \override LyricText.self-alignment-X = #LEFT } \schluesse
  >>
  >>
  \layout { indent = 18\mm }
}

\markup \small \wordwrap-string "Stufen in A-Dur: Kleinbuchstaben heißen Mollterz, die Ziffern sind die des Generalbasses. GS Ganzschluss, HS Halbschluss."
