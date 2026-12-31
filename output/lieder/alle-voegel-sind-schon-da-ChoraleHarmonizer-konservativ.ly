\version "2.24.0"
\language "deutsch"

\header {
  title = "Alle Vögel sind schon da"
  subtitle = "Melodie: Volksweise, Text: August Heinrich Hoffmann von Fallersleben"
  composer = "Satz: ChoraleHarmonizer (konservativ)"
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
  a4 d'4 d'8 e'8 d'4 |
  d'8 cis'8 d'4 d'2 |
  h4 a2 h4 |
  h4 a8 g8 fis2 |
  e'8 cis'8 d'4 h4 e'4 |
  e'4 dis'4 h2 |
  e'4 d'4 d'4 h4 |
  cis'8 a8 h8 a8 g2 |
  h4. a8 a4 a4 |
  a'8 g'16 fis'16 g'4 fis'2 |
  e'4 fis'8 e'8 d'8 e'8 d'8 cis'8 |
  h4 cis'4 a2 \bar "|."
}

tenor = {
  fis8 g8 a4 a4 a4 |
  g4 g4 fis2 |
  g8 fis8 e4 d4 fis4 |
  g4 cis4 d2 |
  e8 g8 fis8 e8 d4 h4 |
  c'8 a8 fis8 h16 a16 g2 |
  a8 g8 fis4 d4 e4~ |
  e4 d4 e2 |
  fis4. e8 fis8 g8 a4 |
  h8 cis'8 d'4 d'2 |
  h8 cis'8 d'8 a8 a4 fis4 |
  g4 e4 fis2 \bar "|."
}

bass = {
  d8 e8 fis8 g8 fis8 e8 fis8 d8 |
  g8 a8 h8 cis'8 d'2_\fermata |
  e8 d8 cis4 d8 cis8 h,8 a,8 |
  g,8 e,8 a,4 d,2_\fermata |
  cis8 a,8 d8 cis8 h,8 a,8 g,8 e,8 |
  a,8 fis,8 h,4 e,2_\fermata |
  cis8 a,8 d8 cis8 h,8 a,8 g,8 e,8 |
  a,8 fis,8 h,4 e,2_\fermata |
  h,8 cis8 d4 d8 e8 fis8 d8 |
  g8 a8 h8 g8 d2_\fermata |
  e4 h,8 cis8 d8 cis8 h,8 a,8 |
  g,8 e,8 a,4 d,2_\fermata \bar "|."
}

akkorde = \chordmode {
  d4 d4/fis s4 s4
  g4 s4 d4/fis s4
  e4:m a4:7/cis d4 h4:m
  e4:m/g a4 d4 s4
  a4/cis d4 g4/h e4:m/g
  fis4:m7.5-/a h4:7 e4:m s4
  a4/cis d4 g4/h e4:m/g
  fis4:m7/a h4:m7 e4:m s4
  h4:m h4:m/d d4 d4/fis
  s4 g4/h d4 s4
  e4:m g4:maj7/h d4 h4:m
  e4:m/g a4 d4 s4
}

textA = \lyricmode {
  "Al" -- "le" "Vö" -- "gel" "sind" "schon" __ _ "da," "al" -- "le" "Vö" -- "gel," "al" -- "le." "Welch" "ein" "Sin" -- "gen," "Mu" -- "si" -- _ "ziern," "Pfei" -- "fen," "Zwit" -- "schern," "Ti" -- "ri" -- _ "liern!" "Früh" -- "ling" "will" "nun" "ein" -- "mar" -- _ "schiern," "kommt" "mit" "Sang" "und" "Schal" -- "le."
}

stufen = \lyricmode {
  "I"4 \markup \concat { "I" \super "6" }4 \skip 4 \skip 4
  "IV"4 \skip 4 \markup \concat { "I" \super "6" }4 \skip 4
  "ii"4 \markup \concat { "V" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "I"4 "vi"4
  \markup \concat { "ii" \super "6" }4 "V"4 "I"4 \skip 4
  \markup \concat { "V" \super "6" }4 "I"4 \markup \concat { "IV" \super "6" }4 \markup \concat { "ii" \super "6" }4
  \markup \concat { "iii" \super "ø" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 \markup \concat { "VI" \super "7" }4 "ii"4 \skip 4
  \markup \concat { "V" \super "6" }4 "I"4 \markup \concat { "IV" \super "6" }4 \markup \concat { "ii" \super "6" }4
  \markup \concat { "iii" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 \markup \concat { "vi" \super "7" }4 "ii"4 \skip 4
  "vi"4 \markup \concat { "vi" \super "6" }4 "I"4 \markup \concat { "I" \super "6" }4
  \skip 4 \markup \concat { "IV" \super "6" }4 "I"4 \skip 4
  "ii"4 \markup \concat { "IV" \super "maj" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "I"4 "vi"4
  \markup \concat { "ii" \super "6" }4 "V"4 "I"4 \skip 4
}

schluesse = \lyricmode {
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "GS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "GS (ii)"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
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

\markup \small \wordwrap-string "Stufen in D-Dur: Kleinbuchstaben heißen Mollterz, die Ziffern sind die des Generalbasses. GS Ganzschluss (in Klammern die Stufe, auf der er steht)."
