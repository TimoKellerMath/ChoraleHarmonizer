"""Die Tonart einer Choralmelodie nach ihren eigenen Tönen.

Das Verzeichnis der Choräle nennt die Tonart von Bachs Satz (bach_chorales.measured_key), und die braucht das Modell,
das setzt. Eine Melodie kann eine andere haben: „O Haupt voll Blut und Wunden" ist phrygisch, steht im Verzeichnis aber
dreimal in Dur, weil Bach den Schlusston dort als Terz deutet. Für das Melodiemodell gehört die Tonart der Melodie: Ihr
Schlusston ist der Grundton, und die Tonleiter darüber entscheidet über den Modus (scale_mode).

Neu bestimmt wird sie nur, wo Verzeichnis und Melodie sich widersprechen (in_own_keys): wenn die Melodie nicht auf dem
Grundton des Verzeichnisses schließt oder die Fassungen einer Familie dort verschiedene Tonarten haben. Für alle Choräle
taugt die Zählung nicht, denn die erhöhte Sexte der melodischen Molltonleiter machte „Jesu, meine Freude" dorisch.

Eine Ausnahme: Hat die Melodie ihren Schlusston sonst nirgends, ist er die erhöhte Terz des Schlussklangs, und es bleibt
beim Verzeichnis. So schließen „Das alte Jahr vergangen ist" (gis über E) und „Für Freuden laßt uns springen" (h über
G).
"""

import collections
import dataclasses


def scale_mode(tunes):
    """Der Modus über dem Schlusston, gezählt an allen Tönen der Fassungen einer Melodie: erst die Terz, dann der Ton,
    der die Kirchentonart ausmacht."""
    count = collections.Counter((pitch - tune.pitches[-1]) % 12 for tune in tunes for pitch in tune.pitches)
    if count[4] > count[3]:
        return 'mixolydian' if count[10] > count[11] else 'major'
    if count[1] > count[2]:
        return 'phrygian'
    return 'dorian' if count[9] > count[8] else 'minor'


def rooted(tune, mode):
    """Die Melodie mit ihrem Schlusston als Grundton."""
    final = tune.pitches[-1]
    slots = tuple(dataclasses.replace(slot, end=slot.end - final) for slot in tune.slots)
    return dataclasses.replace(tune, slots=slots, pitches=tuple(pitch - final for pitch in tune.pitches), mode=mode,
                               tonic=tune.tonic + final)


def raises_the_third(tune):
    """Schließt die Melodie abseits des Grundtons auf einer Tonklasse, die sie sonst nicht hat?"""
    final = tune.pitches[-1] % 12
    return final != 0 and [pitch % 12 for pitch in tune.pitches].count(final) == 1


def in_own_keys(tunes, families):
    """Die Melodien mit ihren eigenen Tonarten; alle Fassungen einer Familie haben dieselbe."""
    out = list(tunes)
    for family in families:
        own = [number for number in family if not raises_the_third(tunes[number])]
        keys = {(tunes[number].mode, tunes[number].pitches[-1] % 12) for number in own}
        if len(keys) > 1 or any(final for _, final in keys):
            mode = scale_mode([tunes[number] for number in own])
            for number in own:
                out[number] = rooted(tunes[number], mode)
    return tuple(out)
