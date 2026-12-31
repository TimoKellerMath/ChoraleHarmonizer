\version "2.24.0"
\language "deutsch"

\header {
  title = "Alle Vögel sind schon da"
  subtitle = "Melodie: Volksweise, Text: August Heinrich Hoffmann von Fallersleben"
  composer = "Satz: ChoraleHarmonizer (kuehn)"
  tagline = ##f
}

global = { \key d \major \time 4/4 }

sopran = {
  d'4. fis'8 a'4 d''4 |
  h'4 d''8 h'8 a'2^\fermata |
  g'4. a'8 fis'4 d'4 |
  e'2 d'2^\fermata |
  a'4 a'4 g'4 g'4 |
  fis'4 a'8 fis'8 e'2^\fermata |
  a'4 a'4 g'4 g'4 |
  fis'4 a'8 fis'8 e'2^\fermata |
  d'4. fis'8 a'4 d''4 |
  h'4 d''8 h'8 a'2^\fermata |
  g'4. a'8 fis'4 d'4 |
  e'2 d'2^\fermata \bar "|."
}

alt = {
  a4 d'4 d'8 e'8 d'8 fis'8 |
  d'4 d'8 e'16 d'16 fis'2 |
  d'8 cis'8 d'8 e'8~ e'8 d'16 cis'16 d'4~ |
  d'8 cis'16 h16 cis'4 a2 |
  d'4 d'4 d'4 e'4~ |
  e'8 d'16 cis'16 d'4 cis'2 |
  fis'4 fis'4. e'16 d'16 e'4~ |
  e'8 d'16 cis'16 d'4 cis'2 |
  d'2 d'4 d'8 e'8 |
  fis'4 e'4 e'2 |
  d'4 e'4. d'16 cis'16 d'4 |
  d'8 cis'16 h16 cis'4 a2 \bar "|."
}

tenor = {
  fis8 g8 a8 h8 a4 a4 |
  g8 fis8 g4 fis2 |
  h4 a4 a4. g8 |
  h8 g8 e8 a16 g16 fis2 |
  fis8 g8 a4 h4. a8 |
  a4 a8 h8 cis'2 |
  cis'4 d'4 d'8 cis'16 h16 a4 |
  a2 a2 |
  a8 g8 fis8 e8 fis8 g8 fis4 |
  h8 a8 h16 cis'16 d'8 cis'2 |
  h4 a4 a4 a4 |
  h8 g8 e8 a16 g16 fis2 \bar "|."
}

bass = {
  d8 e8 fis8 g8 fis8 e8 fis8 d8 |
  g8 a8 h8 g8 d2_\fermata |
  d4. cis8 d8 cis8 h,8 a,8 |
  g,8 e,8 a,4 d,2_\fermata |
  d,8 e,8 fis,4 g,8 a,8 h,8 cis8 |
  d8 e8 fis8 g8 a2_\fermata |
  fis8 e8 d8 c8 h,4 cis4 |
  d8 e8 fis8 g8 a2_\fermata |
  fis8 e8 d8 cis8 h,8 a,8 h,8 a,8 |
  g,4 gis,4 a,2_\fermata |
  h,8 cis8 d8 cis8 d8 e16 fis16 fis8 d8 |
  g,8 e,8 a,4 d,2_\fermata \bar "|."
}

akkorde = \chordmode {
  d4 d4/fis s4 s4
  g4 s4 d4 s4
  g4/d a4/cis d4:maj7/cis h4:m7
  e4:m7/g a4 d4 s4
  s4 d4/fis g4 e4:m/h
  s4 d4/fis a4 s4
  fis4:m d4 g4:maj7/h a4:7/cis
  s4 d4/fis a4 s4
  d4/fis d4 h4:m7 h4:m
  g4:maj7 e4:7/gis a4 s4
  g4/h a4/cis s4 d4/fis
  e4:m7/g a4 d4 s4
}

textA = \lyricmode {
  "Al" -- "le" "Vö" -- "gel" "sind" "schon" __ _ "da," "al" -- "le" "Vö" -- "gel," "al" -- "le." "Welch" "ein" "Sin" -- "gen," "Mu" -- "si" -- _ "ziern," "Pfei" -- "fen," "Zwit" -- "schern," "Ti" -- "ri" -- _ "liern!" "Früh" -- "ling" "will" "nun" "ein" -- "mar" -- _ "schiern," "kommt" "mit" "Sang" "und" "Schal" -- "le."
}

stufen = \lyricmode {
  "I"4 \markup \concat { "I" \super "6" }4 \skip 4 \skip 4
  "IV"4 \skip 4 "I"4 \skip 4
  \markup \concat { "IV" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "4" } }4 \markup \concat { "V" \super "6" }4 \markup \concat { "I" \super "maj2" }4 \markup \concat { "vi" \super "7" }4
  \markup \concat { "ii" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "V"4 "I"4 \skip 4
  \skip 4 \markup \concat { "I" \super "6" }4 "IV"4 \markup \concat { "ii" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "4" } }4
  \skip 4 \markup \concat { "I" \super "6" }4 "V"4 \skip 4
  "iii"4 "I"4 \markup \concat { "IV" \super "maj" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 \markup \concat { "V" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4
  \skip 4 \markup \concat { "I" \super "6" }4 "V"4 \skip 4
  \markup \concat { "I" \super "6" }4 "I"4 \markup \concat { "vi" \super "7" }4 "vi"4
  \markup \concat { "IV" \super "maj7" }4 \markup \concat { "II" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "V"4 \skip 4
  \markup \concat { "IV" \super "6" }4 \markup \concat { "V" \super "6" }4 \skip 4 \markup \concat { "I" \super "6" }4
  \markup \concat { "ii" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "V"4 "I"4 \skip 4
}

schluesse = \lyricmode {
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "PS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "GS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "HS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "HS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "HS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "GS"4 \skip 4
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
    \new Lyrics \with { \consists "Instrument_name_engraver" instrumentName = "D-Dur:" \override LyricText.self-alignment-X = #LEFT } \stufen
    \new Lyrics \with { \override LyricText.self-alignment-X = #LEFT } \schluesse
  >>
  >>
  \layout { indent = 18\mm }
}

\markup \small \wordwrap-string "Stufen in D-Dur: Kleinbuchstaben heißen Mollterz, die Ziffern sind die des Generalbasses. GS Ganzschluss, HS Halbschluss, PS Plagalschluss."
