\version "2.24.0"
\language "deutsch"

\header {
  title = "Jesu, der du meine Seele"
  subtitle = "BWV 354"
  composer = "Satz: ChoraleHarmonizer (kuehn)"
  tagline = ##f
}

global = { \key b \minor \time 4/4 }

sopran = {
  f''4 f''4 c''4 des''4 |
  es''4 des''8 c''8 c''4 b'4^\fermata |
  des''4 des''4 c''4 b'4 |
  a'4 b'4 c''2^\fermata |
  \bar ":|." c''4 des''4 es''8 des''8 c''4 |
  des''4 c''8 b'8 b'4 as'4^\fermata |
  des''4 es''4 f''8 es''8 des''4 |
  ges''4 f''4 es''4 des''4^\fermata |
  c''4 des''4 es''4 f''4 |
  es''4 des''4 c''2^\fermata |
  b'4 c''4 des''4 es''8 des''8 |
  c''4. c''8 b'2^\fermata \bar "|."
}

alt = {
  as'4 as'4 as'4 as'8 g'8 |
  ges'8 es'8 f'4 f'8 es'8 des'4 |
  f'4 es'4 es'4 g'4 |
  f'4 f'4 f'2 |
  a'4 b'4 b'4 c''4~ |
  c''8 b'8 b'8 as'8 f'8 g'8 f'4 |
  f'4 as'4 as'4 b'4 |
  b'4 des''8 c''16 b'16 c''4 as'4 |
  as'4 as'4 ges'4 as'4 |
  b'8 a'8 b'4 a'2 |
  b'4 a'4 b'4 c''8 b'8 |
  b'4 a'4 f'2 \bar "|."
}

tenor = {
  des'4 des'4 es'4 des'4 |
  c'4 b4. a8 b4 |
  as4 b4 as8 c'8 des'4 |
  c'8 es'8 des'4 a2 |
  f'4 f'4 es'4 ges'4 |
  f'4 f'4 des'4 c'4 |
  b4 c'4 des'8 es'8 f'4 |
  es'8 des'8 ces'4 es'8 ges'8 f'4 |
  es'4 as8 b8 c'4 des'4~ |
  des'8 es'8 f'4 c'2 |
  es'4 ges'4 f'4 ges'8 f'8 |
  f'8 es'16 des'16 c'8 es'8 d'2 \bar "|."
}

bass = {
  des4 des4 as4 b4 |
  a4 b4 f4 b,4_\fermata |
  f4 g4 as4 es4 |
  f4 b,4 f,2_\fermata |
  f4 b4 g4 a4 |
  b4 f4 b,4 f4_\fermata |
  b4 as4 des'8 c'8 b8 as8 |
  ges8 f8 es4 as4 des4_\fermata |
  as8 ges8 f4 es4 des4 |
  ges4 f8 es8 f2_\fermata |
  ges4 f8 es8 des8 c8 b,4 |
  f4 f,4 b,2_\fermata \bar "|."
}

akkorde = \chordmode {
  des4 s4 as4 b4:m7
  a4:dim7 b4:m f4:7 b4:m
  des4/f es4:7/g as4 es4:7
  f4 b4:m f4 s4
  s4 b4:m es4/g ges4:dim/a
  b4:m s4 s4 f4:m
  b4:m as4 des4 b4:m
  es4:m/ges s4 as4 des4
  as4 des4/f c4:dim/es des4
  es4:m7/ges b4:m/f f4 s4
  es4:m/ges es4:dim7 b4:m/des c4:m7.5-/b
  s4 f4 b4 s4
}

textA = \lyricmode {
  "Je" -- "su," "der" "du" "mei" -- "ne" __ _ "See" -- "le" "hast" "durch" "dei" -- "nen" "bit" -- "tern" "Tod" "kräf" -- "tig" -- "lich" __ _ "her" -- "aus" -- "ge" -- _ "ris" -- "sen" "und" "mich" "Sol" -- _ "ches" "las" -- "sen" "wis" -- "sen" "durch" "dein" "an" -- "ge" -- "neh" -- "mes" "Wort:" "sei" "doch" "itzt," "o" __ _ "Gott," "mein" "Hort."
}

textB = \lyricmode {
  "aus" "des" "Teu" -- "fels" "fin" -- "strer" __ _ "Höh" -- "le" "und" "der" "schwe" -- "ren" "Sün" -- "den" -- "noth"
}

stufen = \lyricmode {
  "III"4 \skip 4 "VII"4 \markup \concat { "i" \super "7" }4
  \markup \concat { \raise #0.6 \fontsize #-3 \sharp "vii" \super "°7" }4 "i"4 \markup \concat { "V" \super "7" }4 "i"4
  \markup \concat { "III" \super "6" }4 \markup \concat { "IV" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "VII"4 \markup \concat { "IV" \super "7" }4
  "V"4 "i"4 "V"4 \skip 4
  \skip 4 "i"4 \markup \concat { "IV" \super "6" }4 \markup \concat { "vi" \super "°6" }4
  "i"4 \skip 4 \skip 4 "v"4
  "i"4 "VII"4 "III"4 "i"4
  \markup \concat { "iv" \super "6" }4 \skip 4 "VII"4 "III"4
  "VII"4 \markup \concat { "III" \super "6" }4 \markup \concat { "ii" \super "°6" }4 "III"4
  \markup \concat { "iv" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 \markup \concat { "i" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "4" } }4 "V"4 \skip 4
  \markup \concat { "iv" \super "6" }4 \markup \concat { "iv" \super "°7" }4 \markup \concat { "i" \super "6" }4 \markup \concat { "ii" \super "ø2" }4
  \skip 4 "V"4 "I"4 \skip 4
}

schluesse = \lyricmode {
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \markup \italic "GS"4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "HS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \markup \italic "GS (III)"4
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
    \new Lyrics \lyricsto "sopran" \textB
    \new Staff \with { instrumentName = \markup \center-column { "Tenor" "Bass" } } <<
      \clef bass \global
      \new Voice { \voiceOne \tenor }
      \new Voice { \voiceTwo \bass }
    >>
    \new Lyrics \with { \consists "Instrument_name_engraver" instrumentName = "b-Moll:" \override LyricText.self-alignment-X = #LEFT } \stufen
    \new Lyrics \with { \override LyricText.self-alignment-X = #LEFT } \schluesse
  >>
  >>
  \layout { indent = 18\mm }
}

\markup \small \wordwrap-string "Stufen in b-Moll: Kleinbuchstaben heißen Mollterz, die Ziffern sind die des Generalbasses. GS Ganzschluss (in Klammern die Stufe, auf der er steht), HS Halbschluss."
