\version "2.24.0"
\language "deutsch"

\header {
  title = "O Welt, sieh’ hier dein Leben"
  subtitle = "BWV 394"
  composer = "Satz: ChoraleHarmonizer (ausgewogen)"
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
  \partial 16*4 e'4 |
  fis'4 gis'4 a'4 h'4 |
  a'8 gis'16 fis'16 gis'4 a'4 a'4 |
  h'8 a'8 gis'4 e'8 fis'8 gis'8 fis'8 |
  e'8 fis'16 e'16 fis'4 e'4 e'8 d'8 |
  cis'4 fis'4 e'8 fis'8 gis'8 fis'8 |
  e'2 r4 gis'4 |
  gis'8 fis'8 e'4 e'8 fis'8 gis'8 ais'8 |
  h'4 gis'4 e'4 a'4 |
  h'8 a'8 gis'8 fis'8 gis'8 fis'8 e'4 |
  cis'8 d'4 h8 h4 cis'4 |
  cis'8 fis'8 e'8 d'8 cis'8 fis'8 e'4 |
  e'8 fis'8 gis'4 e'4 \bar "|."
}

tenor = {
  \partial 16*4 a4 |
  a4 d'4 e'4 e'4 |
  h2 a4 e'8 fis'8 |
  h8 cis'8 d'8 cis'8 h8 d'8 cis'8 d'8 |
  e'8 cis'8 a8 d'8 h4 a8 h8 |
  a4. gis8 a4 gis8 a8 |
  h2 r4 cis'4 |
  cis'8 d'8 cis'8 h8 a4 gis4 |
  a4 gis4 a4 e'8 fis'8 |
  h8 cis'8 h8 a8 h4. gis8 |
  a8 gis8 fis4 e4 gis4 |
  a8 d'8 cis'8 h8 a4 h4 |
  a4 h4 cis'4 \bar "|."
}

bass = {
  \partial 16*4 a,4 |
  d8 cis8 h,4 a,4 gis,8 a,8 |
  h,4 e4 a,4_\fermata a4 |
  gis8 fis8 e8 fis8 gis8 fis8 e8 d8 |
  cis8 a,8 d4 e4_\fermata cis4 |
  fis8 e8 d4 cis8 d8 e8 fis8 |
  gis2_\fermata r4 eis4 |
  fis4 gis4 a4 cis4 |
  h,4 e4 a,4_\fermata a4 |
  gis4 e4 e8 d8 cis4 |
  fis8 e8 dis8 h,8 e4_\fermata cis4 |
  fis4 gis4 a4 gis4 |
  a4 e4 a,4_\fermata \bar "|."
}

akkorde = \chordmode {
  \partial 16*4 a4
  d4 gis4:dim/h a4 e4/gis
  h4:m7 e4:7 a4 s4
  e4/gis e4:7 e4/gis cis4:m/e
  a4/cis d4 e4 a4/cis
  fis4:m h4:m7/d a4/cis cis4:m/e
  e4/gis s4 s4 cis4/eis
  d4/fis cis4:m7/gis a4 cis4:m
  h4:m7 e4:7 a4 s4
  e4/gis e4 s4 cis4:m7
  fis4:m s4 e4 cis4:m
  fis4:m cis4:m7/gis a4 e4/gis
  a4 e4 a4
}

textA = \lyricmode {
  "O" __ _ "Welt," "sieh'" "hier" __ _ "dein" "Le" -- "ben" "am" __ _ "Stamm" "des" "Kreu" -- "zes" __ _ "schwe" -- "ben," "dein" "Heil" "sinkt" "in" __ _ "den" __ _ "Tod," "der" __ _ "gro" -- "sse" "Fürst" __ _ "der" "Eh" -- "ren" "lässt" __ _ "wil" -- "lig" "sich" "be" -- _ "schwe" -- "ren" "mit" "Schlä" -- "gen," "Hohn" __ _ "und" __ _ "gro" -- "ssem" "Spott."
}

stufen = \lyricmode {
  "I"4
  "IV"4 \markup \concat { "vii" \super "°6" }4 "I"4 \markup \concat { "V" \super "6" }4
  \markup \concat { "ii" \super "7" }4 \markup \concat { "V" \super "7" }4 "I"4 \skip 4
  \markup \concat { "V" \super "6" }4 \markup \concat { "V" \super "7" }4 \markup \concat { "V" \super "6" }4 \markup \concat { "iii" \super "6" }4
  \markup \concat { "I" \super "6" }4 "IV"4 "V"4 \markup \concat { "I" \super "6" }4
  "vi"4 \markup \concat { "ii" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 \markup \concat { "I" \super "6" }4 \markup \concat { "iii" \super "6" }4
  \markup \concat { "V" \super "6" }4 \skip 4 \skip 4 \markup \concat { "III" \super "6" }4
  \markup \concat { "IV" \super "6" }4 \markup \concat { "iii" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "4" "3" } }4 "I"4 "iii"4
  \markup \concat { "ii" \super "7" }4 \markup \concat { "V" \super "7" }4 "I"4 \skip 4
  \markup \concat { "V" \super "6" }4 "V"4 \skip 4 \markup \concat { "iii" \super "7" }4
  "vi"4 \skip 4 "V"4 "iii"4
  "vi"4 \markup \concat { "iii" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "4" "3" } }4 "I"4 \markup \concat { "V" \super "6" }4
  "I"4 "V"4 "I"4
}

schluesse = \lyricmode {
  \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "GS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "HS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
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
