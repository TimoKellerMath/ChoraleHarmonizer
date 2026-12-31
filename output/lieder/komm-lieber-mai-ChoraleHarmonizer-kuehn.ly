\version "2.24.0"
\language "deutsch"

\header {
  title = "Komm, lieber Mai, und mache"
  subtitle = "Melodie: Wolfgang Amadeus Mozart (KV 596), Text: Christian Adolph Overbeck"
  composer = "Satz: ChoraleHarmonizer (kuehn)"
  tagline = ##f
}

global = { \key f \major \time 3/4 }

sopran = {
  \partial 16*4 f'4 |
  f'2 a'4 |
  c''2 f''4 |
  c''2. |
  c''4 a'4 f'4 |
  b'2 b'4 |
  b'4 c''4 b'4 |
  a'2^\fermata f'4 |
  f'2 a'4 |
  c''2 f''4 |
  c''2. |
  c''4 a'4 f'4 |
  g'2 g'4 |
  g'4 a'4 g'4 |
  f'2^\fermata a'4 |
  b'2 fis'4 |
  g'4 a'4 b'4 |
  c''2 a'4 |
  f''2 f''4 |
  f''4 e''4 d''4 |
  d''4 c''4 h'4 |
  c''2^\fermata f'4 |
  f'2 a'4 |
  c''2 f''4 |
  f''4 d''4 b'4 |
  g'2 d''4 |
  c''4 a'4 c''4 |
  b'4 a'4 g'4 |
  f'2^\fermata \bar "|."
}

alt = {
  \partial 16*4 c'4 |
  d'8 c'8 d'4 f'4 |
  f'8 g'8 a'8 b'8 c''4 |
  a'4 g'2 |
  a'4 f'4 f'8 e'8 |
  d'4 g'4 f'4 |
  g'4 e'4 c'4 |
  c'2 c'4 |
  d'4 c'4 f'4 |
  g'4 e'4 f'4 |
  g'4 e'2 |
  g'4 f'4 f'4 |
  e'2 f'4~ |
  f'4 e'8 d'8 e'4 |
  c'2 f'4 |
  f'4 e'4 d'4 |
  d'8 e'8 f'4 g'8 f'8 |
  e'8 d'8 e'8 d'8 f'4 |
  f'2 f'4 |
  g'2 g'8 f'8 |
  g'4 a'4 g'4 |
  e'2 d'4 |
  d'4 c'4 f'4 |
  f'2 f'4 |
  d'8 e'8 d'8 e'8 d'4 |
  e'2 f'4 |
  g'4 f'8 g'8 a'4 |
  f'4 e'2 |
  c'2 \bar "|."
}

tenor = {
  \partial 16*4 a4 |
  a2 c'4 |
  c'2. |
  f'2 e'4 |
  c'2 a4 |
  b4 d'4 es'4 |
  c'2 g4 |
  f2 a4 |
  b4 a4 d'4 |
  c'2 a4 |
  g4 c'4 b4 |
  c'2 b4 |
  b2 c'4 |
  d'4 c'4 b8 a8 |
  a2 c'4 |
  b2 c'4 |
  b4 c'4 d'4 |
  c'4 b4 a4 |
  c'2 c'4 |
  d'8 a8 g8 a8 h4 |
  h4 a4 d'4 |
  c'2 a4 |
  b4 c'4 c'4 |
  a2 c'4 |
  b4 a4 b4 |
  c'2 b4 |
  g4 a8 b8 a4 |
  b4 c'4 b4 |
  a2 \bar "|."
}

bass = {
  \partial 16*4 f8 e8 |
  d4 g,4 f,4 |
  a,4 f,8 g,8 a,4 |
  f4 e4 c4 |
  f4 e4 d4 |
  g2 es4 |
  e4 c4 c4 |
  f2_\fermata f,4 |
  b,4 c4 d4 |
  e4 c4 d4 |
  e4 c2 |
  e4 f4 d4 |
  c4 b,4 a,4 |
  b,4 c4 c,4 |
  f,2_\fermata f4 |
  g,2 a,4 |
  b,4 a,4 g,4 |
  a,4 g,4 f,4 |
  a,4 b,4 a,4 |
  g,4 c4 g4 |
  f8 e8 f4 g4 |
  c2_\fermata d4 |
  b,4 a,4 g,4 |
  f,4 g,4 a,4 |
  b,2 g,4 |
  c4 b,4 a,4 |
  e4 f8 e8 d4 |
  g4 c2 |
  f,2_\fermata \bar "|."
}

akkorde = \chordmode {
  \partial 16*4 f4
  d4:m s4 f4
  f4/a f4 f4/a
  f4 s4 c4
  f4 f4:maj7/e d4:m
  g4:m s4 s4
  c4:7/e c4 s4
  f4 s4 s4
  b4 f4/c d4:m
  c4/e c4 d4:m
  c4/e c4 c4:7
  c4/e f4 b4/d
  c4:7 e4:dim/b s4
  g4:m7/b a4:m/c c4:7
  f4 s4 s4
  g4:m7 e4:dim/g d4:7/a
  g4:m/b f4/a g4:m
  a4:m c4:7/g f4
  f4/a s4 s4
  s4 c4 g4
  g4:7/f f4 g4
  c4 s4 d4:m
  b4 f4/a s4
  f4 s4 f4/a
  b4 b4:maj7 g4:m
  c4 c4:7/b b4:maj7/a
  c4/e f4 s4
  g4:m7 a4:m/c c4:7
  f4 s4
}

textA = \lyricmode {
  "Komm," "lie" -- "ber" "Mai," "und" "ma" -- _ "che" "die" "Bäu" -- "me" "wie" -- _ "der" "grün," "und" "lass" "mir" "an" "dem" "Ba" -- _ "che" "die" "klei" -- "nen" "Veil" -- _ "chen" "blühn!" "Wie" "möcht" "ich" "doch" __ _ "so" "ger" -- _ "ne" "ein" "Veil" -- _ "chen" "wie" -- _ "der" "sehn," "ach," "lie" -- "ber" "Mai," "wie" "ger" -- _ _ "ne" "ein" -- "mal" __ _ "spa" -- "zie" -- _ "ren" "gehn!"
}

stufen = \lyricmode {
  "I"4
  "vi"4 \skip 4 "I"4
  \markup \concat { "I" \super "6" }4 "I"4 \markup \concat { "I" \super "6" }4
  "I"4 \skip 4 "V"4
  "I"4 \markup \concat { "I" \super "maj2" }4 "vi"4
  "ii"4 \skip 4 \skip 4
  \markup \concat { "V" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "V"4 \skip 4
  "I"4 \skip 4 \skip 4
  "IV"4 \markup \concat { "I" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "4" } }4 "vi"4
  \markup \concat { "V" \super "6" }4 "V"4 "vi"4
  \markup \concat { "V" \super "6" }4 "V"4 \markup \concat { "V" \super "7" }4
  \markup \concat { "V" \super "6" }4 "I"4 \markup \concat { "IV" \super "6" }4
  \markup \concat { "V" \super "7" }4 \markup \concat { "vii" \super "°" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "4" } }4 \skip 4
  \markup \concat { "ii" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 \markup \concat { "iii" \super "6" }4 \markup \concat { "V" \super "7" }4
  "I"4 \skip 4 \skip 4
  \markup \concat { "ii" \super "7" }4 \markup \concat { "vii" \super "°6" }4 \markup \concat { "VI" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "4" "3" } }4
  \markup \concat { "ii" \super "6" }4 \markup \concat { "I" \super "6" }4 "ii"4
  "iii"4 \markup \concat { "V" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "4" "3" } }4 "I"4
  \markup \concat { "I" \super "6" }4 \skip 4 \skip 4
  \skip 4 "V"4 "II"4
  \markup \concat { "II" \super "2" }4 "I"4 "II"4
  "V"4 \skip 4 "vi"4
  "IV"4 \markup \concat { "I" \super "6" }4 \skip 4
  "I"4 \skip 4 \markup \concat { "I" \super "6" }4
  "IV"4 \markup \concat { "IV" \super "maj7" }4 "ii"4
  "V"4 \markup \concat { "V" \super "2" }4 \markup \concat { "IV" \super "maj2" }4
  \markup \concat { "V" \super "6" }4 "I"4 \skip 4
  \markup \concat { "ii" \super "7" }4 \markup \concat { "iii" \super "6" }4 \markup \concat { "V" \super "7" }4
  "I"4 \skip 4
}

schluesse = \lyricmode {
  \skip 4
  \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4
  \markup \italic "GS"4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4
  \markup \italic "GS"4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4
  \markup \italic "GS (V)"4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4
  \markup \italic "GS"4 \skip 4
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
    \new Lyrics \with { \consists "Instrument_name_engraver" instrumentName = "F-Dur:" \override LyricText.self-alignment-X = #LEFT } \stufen
    \new Lyrics \with { \override LyricText.self-alignment-X = #LEFT } \schluesse
  >>
  >>
  \layout { indent = 18\mm }
}

\markup \small \wordwrap-string "Stufen in F-Dur: Kleinbuchstaben heißen Mollterz, die Ziffern sind die des Generalbasses. GS Ganzschluss (in Klammern die Stufe, auf der er steht)."
