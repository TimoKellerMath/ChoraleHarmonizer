\version "2.24.0"
\language "deutsch"

\header {
  title = "Der Mond ist aufgegangen"
  subtitle = "Melodie: Johann Abraham Peter Schulz (1790), Text: Matthias Claudius"
  composer = "Satz: ChoraleHarmonizer (kuehn)"
  tagline = ##f
}

global = { \key f \major \time 4/4 }

sopran = {
  \partial 16*4 f'4 |
  g'4 f'4 b'4 a'4 |
  g'2 f'4^\fermata a'4 |
  a'4 a'4 d''4 c''4 |
  b'2 a'4^\fermata a'4 |
  a'4 a'4 b'4 a'4 |
  g'2.^\fermata f'4 |
  g'4 f'4 b'4 a'4 |
  g'2 f'4^\fermata a'4 |
  a'4 a'4 d''4 c''4 |
  b'2 a'4^\fermata a'4 |
  a'4 a'4 b'4 a'4 |
  g'4 g'4 f'4^\fermata \bar "|."
}

alt = {
  \partial 16*4 c'8 d'8 |
  e'8 d'16 e'16 f'8 e'8 f'4. f'8 |
  f'4 e'4 c'4 f'4 |
  f'4 f'4 b'4. a'8~ |
  a'8 g'16 f'16 e'4 f'4 f'4 |
  f'4 g'4. e'8 f'4 |
  e'2. d'4 |
  c'4 c'4 d'8 e'8 f'4 |
  f'4 e'4 c'4 f'4 |
  f'4 fis'4 f'8 g'8 a'4~ |
  a'8 g'4 e'8 fis'4 g'4 |
  f'8 g'8 a'8 f'8~ f'8 e'8 fis'4 |
  g'8 f'8 e'4 c'4 \bar "|."
}

tenor = {
  \partial 16*4 a4 |
  b4 a4 d'8 c'8 c'4 |
  d'4 c'8 b8 a4 c'4 |
  c'4 d'4 f'4 c'8 d'8 |
  d'4 c'4 c'4 c'4 |
  d'4 d'4 d'8 b8 c'4 |
  c'2. a4 |
  g4 a8 g8 f8 g8 a4 |
  d'8 b8 g8 c'16 b16 a4 c'4 |
  d'4 d'4 b4 es'4 |
  d'4. c'8 a4 e'4 |
  d'4. d'8 d'8 cis'8 d'4 |
  d'8 h8 c'8 b8 a4 \bar "|."
}

bass = {
  \partial 16*4 f4 |
  e4 d4 d8 e8 f4 |
  b,4 c4 f,4_\fermata f4~ |
  f8 e8 d8 c8 b,8 d8 e8 fis8 |
  g4 c4 f4_\fermata f8 e8 |
  d8 c8 b,8 a,8 g,4 a,8 b,8 |
  c2._\fermata d4 |
  e4 f8 es8 d8 c8 b,8 a,8 |
  b,8 g,8 c4 f,4_\fermata f8 e8 |
  d8 c8 b,8 a,8 b,8 a,8 g,8 fis,8 |
  g,8 a,8 b,8 c8 d4_\fermata cis4 |
  d8 e8 f8 d8 g,8 a,8 b,8 a,8 |
  b,8 g,8 c4 f,4_\fermata \bar "|."
}

akkorde = \chordmode {
  \partial 16*4 f4
  e4:dim d4:m b4/d f4
  g4:m7/b c4 f4 s4
  s4 d4:m b4 c4:7/e
  g4:m c4:7 f4 s4
  d4:m s4 g4:m f4/a
  c4 s4 s4 d4:m
  c4/e f4 b4/d f4/a
  g4:m7/b c4 f4 s4
  d4:m d4/a b4 a4:m7.5-/g
  s4 g4:m/b d4 a4:7/cis
  d4:m d4:m/f g4:m7 d4/a
  g4:m/b c4 f4
}

textA = \lyricmode {
  "Der" "Mond" "ist" "auf" -- "ge" -- "gan" -- "gen," "die" "gold" -- "nen" "Stern" -- "lein" "pran" -- "gen" "am" "Him" -- "mel" "hell" "und" "klar." "Der" "Wald" "steht" "schwarz" "und" "schwei" -- "get," "und" "aus" "den" "Wie" -- "sen" "stei" -- "get" "der" "wei" -- "ße" "Ne" -- "bel" "wun" -- "der" -- "bar."
}

stufen = \lyricmode {
  "I"4
  \markup \concat { "vii" \super "°" }4 "vi"4 \markup \concat { "IV" \super "6" }4 "I"4
  \markup \concat { "ii" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "V"4 "I"4 \skip 4
  \skip 4 "vi"4 "IV"4 \markup \concat { "V" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4
  "ii"4 \markup \concat { "V" \super "7" }4 "I"4 \skip 4
  "vi"4 \skip 4 "ii"4 \markup \concat { "I" \super "6" }4
  "V"4 \skip 4 \skip 4 "vi"4
  \markup \concat { "V" \super "6" }4 "I"4 \markup \concat { "IV" \super "6" }4 \markup \concat { "I" \super "6" }4
  \markup \concat { "ii" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "V"4 "I"4 \skip 4
  "vi"4 \markup \concat { "VI" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "4" } }4 "IV"4 \markup \concat { "iii" \super "ø2" }4
  \skip 4 \markup \concat { "ii" \super "6" }4 "VI"4 \markup \concat { "III" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4
  "vi"4 \markup \concat { "vi" \super "6" }4 \markup \concat { "ii" \super "7" }4 \markup \concat { "VI" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "4" } }4
  \markup \concat { "ii" \super "6" }4 "V"4 "I"4
}

schluesse = \lyricmode {
  \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "GS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "GS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \markup \italic "HS"4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "GS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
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
    \new Lyrics \with { \consists "Instrument_name_engraver" instrumentName = "F-Dur:" \override LyricText.self-alignment-X = #LEFT } \stufen
    \new Lyrics \with { \override LyricText.self-alignment-X = #LEFT } \schluesse
  >>
  >>
  \layout { indent = 18\mm }
}

\markup \small \wordwrap-string "Stufen in F-Dur: Kleinbuchstaben heißen Mollterz, die Ziffern sind die des Generalbasses. GS Ganzschluss, HS Halbschluss."
