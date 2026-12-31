\version "2.24.0"
\language "deutsch"

\header {
  title = "Kommt her zu mir, spricht Gottes Sohn"
  subtitle = "BWV 74.8"
  composer = "Satz: ChoraleHarmonizer (ausgewogen)"
  tagline = ##f
}

global = { \key a \minor \time 4/4 }

sopran = {
  \partial 16*4 a'4 |
  a'4 a'4 e''4 d''4 |
  e''4 c''4 h'4^\fermata a'8 h'8 |
  c''4 h'4 c''8 d''8 e''4 |
  d''4 c''4 h'4^\fermata c''8 h'8 |
  a'4 a'4 d''8 c''8 h'8 c''8 |
  a'2 g'4^\fermata g'4 |
  c''4 h'4 c''8 d''8 e''4 |
  d''4 c''4 h'4^\fermata a'8 h'8 |
  c''4 h'4 c''8 d''8 e''4 |
  d''4 c''4 h'4^\fermata e''4 |
  e''4 e''4 d''8 c''8 h'8 c''8 |
  h'8 gis'8 a'8 h'8 h'2 |
  a'2.^\fermata \bar "|."
}

alt = {
  \partial 16*4 e'4 |
  f'4 f'4 g'8 a'8 gis'4 |
  a'8 gis'8 a'4 gis'4 a'8 g'8 |
  f'4. e'8 e'4 e'8 fis'8 |
  gis'4 a'4 gis'4 a'8 g'8 |
  f'8 e'8 d'8 c'8 a'4. g'8~ |
  g'8 fis'16 e'16 fis'4 d'4 e'4 |
  a'4. gis'8 a'4 h'4 |
  a'8 h'4 a'8 gis'4 a'8 gis'8 |
  a'4 gis'4 a'8 g'8 f'8 g'8 |
  a'8 h'4 a'8 gis'4 h'4 |
  a'4 a'8 g'8 a'4 e'4 |
  e'4 c'8 d'8 e'4. d'8 |
  cis'2. \bar "|."
}

tenor = {
  \partial 16*4 c'4 |
  c'4 c'4 c'4 d'4 |
  c'8 d'8 e'4 e'4 c'4 |
  c'8 d'8 e'8 d'8 c'8 h8 a4 |
  h4 c'8 d'8 e'4 e'8 d'8 |
  c'8 h8 a4 a8 h8 d'8 e'8 |
  e'8 a8 d'8 c'8 h4 c'8 d'8 |
  e'4 e'4 e'8 f'8 g'4 |
  d'4 e'8. dis'16 e'4 c'8 d'8 |
  e'4 e'4 e'8 d'8 c'4~ |
  c'8 h8 a4 h4 h4 |
  c'8 d'8 e'8 c'8~ c'8 d'4 c'8 |
  gis4 a4. gis16 fis16 gis4 |
  e2. \bar "|."
}

bass = {
  \partial 16*4 a8 g8 |
  f4 e8 d8 c4 h,4 |
  c8 h,8 a,4 e4_\fermata f8 g8 |
  a4 gis4 a8 h8 c'4 |
  h4 a4 e4_\fermata a,4 |
  d8 e8 f4 fis4 g8 e8 |
  c4 d4 g,4_\fermata c8 h,8 |
  a,4 e4 a4 g4 |
  fis8 gis8 a4 e4_\fermata f4 |
  e8 d8 c8 h,8 a,8 h,8 c8 e8 |
  fis8 gis8 a4 e4_\fermata gis4 |
  a8 h8 c'8 a8 fis4 gis8 a8 |
  e4 f4 e4 e,4 |
  a,2._\fermata \bar "|."
}

akkorde = \chordmode {
  \partial 16*4 a4:m
  f4 f4:maj7/e c4 gis4:dim/h
  a4:m/c a4:m e4 f4
  f4/a e4:7/gis a4:m s4
  gis4:dim/h a4:m e4 a4:m
  d4:m7 d4:m/f d4/fis c4/e
  a4:m7/c d4 g4 c4
  a4:m e4 a4:m e4:m/g
  d4/fis a4:m e4 f4
  a4:m/e e4/h a4:m c4/e
  d4:7/fis a4:m e4 e4/gis
  a4:m a4:m/c d4:7/fis e4:7/gis
  e4 f4 e4 s4
  a4 s4 s4
}

textA = \lyricmode {
  "Kommt" "her" "zu" "mir," "spricht" "Got" -- "tes" "Sohn," "all" __ _ "die" "ihr" "seid" __ _ "be" -- "schwe" -- "ret" "nun," "mit" __ _ "Sün" -- "den" "hart" __ _ "be" -- _ "la" -- "den," "ihr" "Jung" -- "en," "Alt" -- _ "en," "Frau" "und" "Mann," "ich" __ _ "will" "euch" "ge" -- _ "ben," "was" "ich" "han," "will" "hei" -- "len" "eu" -- _ "ren" __ _ "Scha" -- _ _ _ _ "den."
}

stufen = \lyricmode {
  "i"4
  "VI"4 \markup \concat { "VI" \super "maj2" }4 "III"4 \markup \concat { \raise #0.6 \fontsize #-3 \sharp "vii" \super "°6" }4
  \markup \concat { "i" \super "6" }4 "i"4 "V"4 "VI"4
  \markup \concat { "VI" \super "6" }4 \markup \concat { "V" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "i"4 \skip 4
  \markup \concat { \raise #0.6 \fontsize #-3 \sharp "vii" \super "°6" }4 "i"4 "V"4 "i"4
  \markup \concat { "iv" \super "7" }4 \markup \concat { "iv" \super "6" }4 \markup \concat { "IV" \super "6" }4 \markup \concat { "III" \super "6" }4
  \markup \concat { "i" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "IV"4 "VII"4 "III"4
  "i"4 "V"4 "i"4 \markup \concat { "v" \super "6" }4
  \markup \concat { "IV" \super "6" }4 "i"4 "V"4 "VI"4
  \markup \concat { "i" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "4" } }4 \markup \concat { "V" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "4" } }4 "i"4 \markup \concat { "III" \super "6" }4
  \markup \concat { "IV" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "i"4 "V"4 \markup \concat { "V" \super "6" }4
  "i"4 \markup \concat { "i" \super "6" }4 \markup \concat { "IV" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 \markup \concat { "V" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4
  "V"4 "VI"4 "V"4 \skip 4
  "I"4 \skip 4 \skip 4
}

schluesse = \lyricmode {
  \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "HS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "HS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "GS (VII)"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "HS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "HS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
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
    \new Staff \with { instrumentName = \markup \center-column { "Tenor" "Bass" } } <<
      \clef bass \global
      \new Voice { \voiceOne \tenor }
      \new Voice { \voiceTwo \bass }
    >>
    \new Lyrics \with { \consists "Instrument_name_engraver" instrumentName = "a-Moll:" \override LyricText.self-alignment-X = #LEFT } \stufen
    \new Lyrics \with { \override LyricText.self-alignment-X = #LEFT } \schluesse
  >>
  >>
  \layout { indent = 18\mm }
}

\markup \small \wordwrap-string "Stufen in a-Moll: Kleinbuchstaben heißen Mollterz, die Ziffern sind die des Generalbasses. GS Ganzschluss (in Klammern die Stufe, auf der er steht), HS Halbschluss."
