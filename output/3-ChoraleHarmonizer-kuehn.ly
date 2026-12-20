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
  b'8 a'8 b'4. a'8 b'4 |
  b'8 a'8 b'4. a'8 f'4 |
  b'4 b'4 b'8 a'8 b'4 |
  ges'4 f'4 f'2 |
  a'4 b'8 as'8 g'4 a'4 |
  c''8 b'4 a'8 f'4 f'4 |
  f'8 b'8 as'8 ges'8 f'4 b'4 |
  b'4 as'4 ges'4 f'4 |
  es'4 as'4 as'4 as'4 |
  b'8 c''4 b'8 a'2 |
  b'4 b'8 a'8 b'4 b'4 |
  b'8 a'16 g'16 a'4 f'2 \bar "|."
}

tenor = {
  des'8 es'8 f'4 f'4 f'4 |
  es'4 f'8 ges'8 f'4 des'4 |
  f'4 ges'8 f'8 ges'8 f'16 es'16 des'8 es'8 |
  es'8 c'8 b4 a2 |
  f'4 f'4 es'4 ges'4 |
  f'4 f'8. es'16 des'4 c'4 |
  des'4 es'4 des'8 es'8 f'4 |
  des'4 des'8 ces'16 b16 b8 c'8 as4 |
  c'4 as8 des'8 c'4 des'4 |
  b8 f'8 f'4 f'2 |
  des'4 ges'4 f'4 ges'8 f'8 |
  ges'8 f'8 es'4 d'2 \bar "|."
}

bass = {
  b,8 c8 des4 f4 b,8 des8 |
  c4 des8 es8 f4 b,4_\fermata |
  b8 as8 ges4 es8 f8 ges4 |
  c4 des4 f2_\fermata |
  f4 b,4 c4. a,8 |
  b,4 f4 b,4 f4_\fermata |
  b4 c'4 des'8 c'8 b8 as8 |
  ges8 f8 es8 des8 ges8 as8 des4_\fermata |
  as8 ges8 f4 as4 des'4 |
  g8 a8 b4 f2_\fermata |
  ges8 f8 es4 des8 c8 b,4 |
  f4 f,4 b,2_\fermata \bar "|."
}

akkorde = \chordmode {
  b4:m b4:m/des f4 b4:m
  c4:m7 b4:m/des f4 b4:m
  s4 ges4 c4:m7.5-/es ges4
  c4:dim7 b4:m/des f4 s4
  s4 b4:m c4:m ges4:dim/c
  b4:m s4 s4 f4:m
  b4:m as4/c des4 b4:m
  ges4 des4:7 es4:m/ges des4
  as4 des4/f as4 des4
  es4/g b4:m f4 s4
  ges4 c4:m7.5-/es b4:m/des es4:m/b
  f4 f4:7 b4 s4
}

textA = \lyricmode {
  "Je" -- "su," "der" "du" "mei" -- "ne" __ _ "See" -- "le" "hast" "durch" "dei" -- "nen" "bit" -- "tern" "Tod" "kräf" -- "tig" -- "lich" __ _ "her" -- "aus" -- "ge" -- _ "ris" -- "sen" "und" "mich" "Sol" -- _ "ches" "las" -- "sen" "wis" -- "sen" "durch" "dein" "an" -- "ge" -- "neh" -- "mes" "Wort:" "sei" "doch" "itzt," "o" __ _ "Gott," "mein" "Hort."
}

textB = \lyricmode {
  "aus" "des" "Teu" -- "fels" "fin" -- "strer" __ _ "Höh" -- "le" "und" "der" "schwe" -- "ren" "Sün" -- "den" -- "noth"
}

stufen = \lyricmode {
  "i"4 \markup \concat { "i" \super "6" }4 "V"4 "i"4
  \markup \concat { "ii" \super "7" }4 \markup \concat { "i" \super "6" }4 "V"4 "i"4
  \skip 4 "VI"4 \markup \concat { "ii" \super "ø" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 "VI"4
  \markup \concat { "ii" \super "°7" }4 \markup \concat { "i" \super "6" }4 "V"4 \skip 4
  \skip 4 "i"4 "ii"4 \markup \concat { "vi" \super "°" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "4" } }4
  "i"4 \skip 4 \skip 4 "v"4
  "i"4 \markup \concat { "VII" \super "6" }4 "III"4 "i"4
  "VI"4 \markup \concat { "III" \super "7" }4 \markup \concat { "iv" \super "6" }4 "III"4
  "VII"4 \markup \concat { "III" \super "6" }4 "VII"4 "III"4
  \markup \concat { "IV" \super "6" }4 "i"4 "V"4 \skip 4
  "VI"4 \markup \concat { "ii" \super "ø" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "5" } }4 \markup \concat { "i" \super "6" }4 \markup \concat { "iv" \raise #1.7 \fontsize #-4 \override #'(baseline-skip . 1.5) \column { "6" "4" } }4
  "V"4 \markup \concat { "V" \super "7" }4 "I"4 \skip 4
}

schluesse = \lyricmode {
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \markup \italic "GS"4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \markup \italic "HS"4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
  \skip 4 \skip 4 \skip 4 \skip 4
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

\markup \small \wordwrap-string "Stufen in b-Moll: Kleinbuchstaben heißen Mollterz, die Ziffern sind die des Generalbasses. GS Ganzschluss, HS Halbschluss."
