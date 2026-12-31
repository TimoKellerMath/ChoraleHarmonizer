\version "2.24.0"
\language "deutsch"

\header {
  title = "O Welt, sieh’ hier dein Leben"
  subtitle = "BWV 394"
  composer = "Satz: ChoraleHarmonizer (kuehn)"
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
  e'8 fis'8 gis'4 a'4 gis'4 |
  a'4 e'4 e'4 e'8 fis'8 |
  e'8 fis'8 gis'8 a'8 h'4 gis'4 |
  a'4 fis'4 e'4 cis'4 |
  fis'4 gis'4 a'4 e'8 fis'8 |
  gis'2 r4 gis'4~ |
  gis'8 fis'8 gis'8 fis'8 e'4 fis'4 |
  fis'2 e'4 a'4 |
  h'8 a'8 gis'4 gis'4 a'8 gis'8 |
  a'8 g'8 fis'4 e'4 e'8 d'8 |
  e'4 e'4 e'4 e'4 |
  e'4. d'8 cis'4 \bar "|."
}

tenor = {
  \partial 16*4 a8 h8 |
  cis'4 e'4 a8 h8 cis'4~ |
  cis'8 a8 h4 a4 a4 |
  h4 e'4 e'4 e'4 |
  e'8 d'16 cis'16 h4 h4 a8 h8 |
  cis'4 h4 e'8 d'8 e'8 a8 |
  h2 r4 cis'4 |
  cis'4 d'4 e'8 d'8 cis'4~ |
  cis'8 h8 a8 gis8 a4 e'4 |
  e'4 h4 e'4. d'8 |
  e'4 d'8 cis'8 h4 a4 |
  a4 gis4 a4 a4 |
  a4 gis4 e4 \bar "|."
}

bass = {
  \partial 16*4 a,4 |
  a4 gis4 fis4 cis4 |
  fis4 gis4 a4_\fermata a4 |
  gis4 e8 fis8 gis8 fis8 e8 d8 |
  cis4 dis4 e4_\fermata a8 gis8 |
  fis8 e8 d8 h,8 a,4 cis8 a,8 |
  e2_\fermata r4 eis4 |
  fis8 e8 d4 cis8 h,8 ais,4 |
  h,8 cis8 d8 e8 a,4_\fermata a4 |
  gis8 fis8 e8 d8 cis8 h,8 a,4 |
  cis8 a,8 d4 e4_\fermata cis8 h,8 |
  cis8 a,8 e4 a,8 h,8 cis8 d8 |
  e4 e,4 a,4_\fermata \bar "|."
}

akkorde = \chordmode {
  \partial 16*4 a4
  s4 e4/gis fis4:m cis4:m
  d4:maj7/fis e4:7/gis a4 s4
  e4/gis e4 e4/gis cis4:m/e
  a4/cis h4:7/dis e4 a4
  fis4:m gis4:dim/d a4 cis4:m
  e4 s4 s4 cis4/eis
  fis4:m7/e gis4:dim/d cis4:m fis4:7/ais
  s4 d4 a4 s4
  e4/gis e4 cis4:m7 a4
  a4/cis d4 e4 a4/cis
  s4 e4 a4 a4/cis
  a4/e e4 a4
}

textA = \lyricmode {
  "O" __ _ "Welt," "sieh'" "hier" __ _ "dein" "Le" -- "ben" "am" __ _ "Stamm" "des" "Kreu" -- "zes" __ _ "schwe" -- "ben," "dein" "Heil" "sinkt" "in" __ _ "den" __ _ "Tod," "der" __ _ "gro" -- "sse" "Fürst" __ _ "der" "Eh" -- "ren" "lässt" __ _ "wil" -- "lig" "sich" "be" -- _ "schwe" -- "ren" "mit" "Schlä" -- "gen," "Hohn" __ _ "und" __ _ "gro" -- "ssem" "Spott."
}

stufen = \lyricmode {
  "I"4
  \skip 4 \markup \concat { "V" \super "6" }4 "vi"4 "iii"4
  \markup \concat { "IV" \super "maj" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 \markup \concat { "V" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "I"4 \skip 4
  \markup \concat { "V" \super "6" }4 "V"4 \markup \concat { "V" \super "6" }4 \markup \concat { "iii" \super "6" }4
  \markup \concat { "I" \super "6" }4 \markup \concat { "II" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "V"4 "I"4
  "vi"4 \markup \concat { "vii" \super "°" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "4" } }4 "I"4 "iii"4
  "V"4 \skip 4 \skip 4 \markup \concat { "III" \super "6" }4
  \markup \concat { "vi" \super "2" }4 \markup \concat { "vii" \super "°" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "4" } }4 "iii"4 \markup \concat { "VI" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4
  \skip 4 "IV"4 "I"4 \skip 4
  \markup \concat { "V" \super "6" }4 "V"4 \markup \concat { "iii" \super "7" }4 "I"4
  \markup \concat { "I" \super "6" }4 "IV"4 "V"4 \markup \concat { "I" \super "6" }4
  \skip 4 "V"4 "I"4 \markup \concat { "I" \super "6" }4
  \markup \concat { "I" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "4" } }4 "V"4 "I"4
}

schluesse = \lyricmode {
  \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "HS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \markup \italic "HS"4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "PS"4 \skip 4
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

\markup \small \wordwrap-string "Stufen in A-Dur: Kleinbuchstaben heißen Mollterz, die Ziffern sind die des Generalbasses. GS Ganzschluss, HS Halbschluss, PS Plagalschluss."
