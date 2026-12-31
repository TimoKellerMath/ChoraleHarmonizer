"""Typen von Melodien: wonach compose.py unter den Kandidaten wählt.

Beim Typ 'typisch' liegt jeder Kennwert der Auswahl im Mittel, wo er bei den Chorälen liegt. Für die anderen gilt, was config.py unter MELODY_... einschaltet; ist alles aus, geben auch sie die Melodien von 'typisch'.

'herausragend' heißt so, weil es die Voreinstellung für die besten Melodien sein soll, ist aber nur dieselbe Auswahl
ohne Extreme und Seltenheiten: Was Melodien auszeichnet, die Bach oft gesetzt hat oder die heute noch gesungen werden,
ließ sich an keinem Kennwert messen (docs/results.md).

Die übrigen Typen haben einen Index, das Mittel weniger Kennwerte in Streuungen der Choräle. Ihre Melodien liegen darauf
im Mittel um `strictness` Streuungen über den Chorälen, alles andere bleibt, wie es ohne den Index wäre
(melody_selection.py --calibrate-types). Einen Teil davon bringt schon das Gerüst mit: `pull` zieht zu Formen, in denen
Zeilen wiederkehren, `reach` zu Anfangs- und Schlusstönen, die weit oder eng liegen. Unter den Kandidaten auf einem
gewöhnlichen Gerüst wäre so viel nicht zu finden.

  eingaengig     Zeilen und Motive kehren wieder, und die Melodie überrascht das Modell wenig. Gemessen an den Varianten
                 von 1.697 Volksliedern: Solche Zeilen verändern sich beim Weitersingen am seltensten
                 (docs/results.md). Kleine Schritte und seltene Sprünge fielen dort auch auf, sagen
                 neben den Bits aber nichts Eigenes, und mit ihnen läge „Alle Vögel sind schon da" in der Mitte der
                 Choräle.
  schlicht,      zwei Enden derselben Achse: Umfang im Ganzen und in der Zeile, Größe der Schritte, Halbtöne. Woraus sie
  ausdrucksvoll  besteht, folgt aus den Wörtern, nicht aus einer Messung.
"""

import dataclasses

import config as C

CANDIDATES = 256        # Kandidaten je Bauplan bei 'typisch'
MORE_CANDIDATES = 512   # und wo Kandidaten ausscheiden
REACH = 1 / 3           # verschiebt den Umfang der festen Töne um rund eine Streuung (drei Halbtöne)

EXPRESSIVE = ('Umfang in Halbtönen', 'Umfang einer Zeile', 'mittlere Schrittgröße', 'Halbtöne unter den Sekunden')
# Kennwerte der Auswahl, die sich mit der Größe der Schritte bewegen
STEP_SIZES = ('Terzen', 'Sprünge ab einer Quarte', 'Sprünge ab einer Quarte an Achteln',
              'Terz oder Sprung in den Schlusston')


@dataclasses.dataclass(frozen=True)
class MelodyType:
    name: str               # wie ihn --type und die Dateien nennen
    title: str              # und wie er geschrieben wird
    says: str               # was gemeint ist, in einem Satz
    plain: bool = False     # Gelten die Schalter in config.py nicht?
    rarities: bool = False  # Darf eine Melodie Seltenes enthalten?
    index: tuple = ()       # (Kennwert, Richtung) je Bestandteil des Index, alle gleich schwer
    strictness: float = 0.0     # um so viele Streuungen der Choräle liegt er im Mittel höher als bei ihnen
    free: tuple = ()        # Kennwerte der Auswahl, die dem Index folgen dürfen
    pull: float = 0.0       # Zug zu Formen mit wiederkehrenden Zeilen (melody_plan.composed_plan)
    reach: float = 0.0      # Zug zu weit (negativ: eng) liegenden festen Tönen (melody_plan.PlanBook.draw_fixed)


TYPES = {kind.name: kind for kind in (
    MelodyType('herausragend', 'herausragend',
               "wie ein Choral ohne Extreme und Seltenheiten; was Melodien herausragend macht, ließ sich nicht messen"),
    MelodyType('eingaengig', 'eingängig', "bleibt hängen: Zeilen und Motive kehren wieder, wenig überrascht",
               index=(('gesungene Zeile mit einer gleichen', 1), ('gesungenes Motiv kehrt wieder', 1),
                      ('Bits je Ton', -1)),
               strictness=1.0, free=('Motiv aus vier Tönen kehrt wieder',), pull=3.0),
    MelodyType('schlicht', 'schlicht', "enger Umfang, kleine Schritte, wenige Halbtöne",
               index=tuple((name, -1) for name in EXPRESSIVE), strictness=1.0, free=STEP_SIZES, reach=-REACH),
    MelodyType('ausdrucksvoll', 'ausdrucksvoll',
               "weiter Umfang, größere Schritte, mehr Halbtöne, und auch Seltenes kommt vor", rarities=True,
               index=tuple((name, 1) for name in EXPRESSIVE), strictness=1.0, free=STEP_SIZES, reach=REACH),
    MelodyType('typisch', 'typisch', "wie der durchschnittliche Choral", plain=True),
)}


TEXT_RULES = ('end_syllables', 'readings', 'own_frames')    # Was nur Melodien zu einem Gedicht angeht


@dataclasses.dataclass(frozen=True)
class Rules:
    """Was für einen Typ gilt, nach dem Stand von config.py."""
    extremes: bool = False      # Scheiden Kandidaten mit einem Extrem aus,
    rarities: bool = False      # solche mit etwas Seltenem?
    balanced_ends: bool = False
    own_keys: bool = False
    modal_tones: bool = False   # Hat jede dorische und mixolydische Melodie den Ton ihres Modus?
    index: tuple = ()           # die übrigen wie bei MelodyType
    strictness: float = 0.0
    free: tuple = ()
    pull: float = 0.0
    reach: float = 0.0
    end_syllables: bool = False     # Kein Sprung aufwärts auf eine unbetonte Endsilbe (sung_text.py)?
    readings: bool = False          # Gelten Lesarten (poem_readings.py)?
    own_frames: bool = False        # Hat jeder Vorschlag zu einem Gedicht sein eigenes Gerüst?

    @property
    def candidates(self):
        return MORE_CANDIDATES if self.extremes or self.rarities or self.index else CANDIDATES


def rules(name):
    kind = TYPES[name]
    if kind.plain:
        return Rules()
    index = {name: getattr(kind, name) for name in ('index', 'strictness', 'free', 'pull', 'reach')}
    return Rules(C.MELODY_DROP_EXTREMES, C.MELODY_DROP_RARITIES and not kind.rarities, C.MELODY_BALANCED_ENDS,
                 C.MELODY_OWN_KEYS, C.MELODY_MODAL_TONES, **(index if C.MELODY_TYPE_INDEX else {}),
                 end_syllables=C.MELODY_END_SYLLABLES, readings=C.MELODY_READINGS, own_frames=C.MELODY_OWN_FRAMES)
