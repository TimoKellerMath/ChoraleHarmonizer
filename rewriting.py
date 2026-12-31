"""Takte neu schreiben: mehrere Fassungen einer Stelle in einem fertigen Satz.

Markiert sind ganze Schläge. Nur sie entstehen neu, davor und dahinter klingt der Satz wie vorher. Geschrieben werden sie
von derselben Suche wie ein ganzer Satz (ChoraleHarmonizer.sample mit keep): Sie kennt den Anfang, und zum Gewicht eines
Kandidaten gehört, wie der stehende Rest zu ihm passt.

Jede Fassung kommt aus einer eigenen Suche mit eigenem Zufall. Genommen wird aus ihrer Rangliste die beste, die
  - anders klingt als der stehende Satz und als jede Fassung, die es schon gibt: Mindestens DIFFERENT der Töne von Alt,
    Tenor und Bass, in Achteln gezählt, sind andere. Das ist eine Setzung, damit sich das Vergleichen lohnt, und nicht
    gemessen;
  - nicht öfter gegen die Regeln verstößt, die ein fertiger Satz einhalten soll (config.REVISION_RULES, revision.GUARDED);
  - jeden gewählten Schlussklang behält.
Nachgebessert wird nicht: revision.py könnte Töne außerhalb der Stelle ändern.

Ein Ton, der über das Ende der Stelle hinaus liegt, setzt dort neu ein, wenn er davor jetzt ein anderer ist. Über
Taktstriche bindet ties.py innerhalb der Stelle, außerhalb bleiben die Bindungen, wie sie sind.
"""

import config as C
from generation import reseed, setting_seed
from phrase_endings import ending_context
from revision import GUARDED
from rules import missed_wishes, rule_key, rule_violation_events
from ties import strike_again, tie_over
from token_format import analyze_source, beat_steps, joined_groups, sounding_tokens, target_groups

DIFFERENT = 1 / 6
SEARCHES = 3        # so viele Suchen je verlangter Fassung, dann ist Schluss


def share_changed(before, after, start, stop):
    """Welcher Anteil der Töne von Alt, Tenor und Bass auf den Achteln von Schritt start bis vor stop in zwei Sätzen
    verschieden ist."""
    pairs = [(old, new) for own, other in zip(sounding_tokens(before)[start:stop:2], sounding_tokens(after)[start:stop:2])
             for old, new in zip(own[1:], other[1:])]
    return sum(old != new for old, new in pairs) / max(1, len(pairs))


class Place:
    """Eine Stelle in einem fertigen Satz: die Schritte start bis vor stop, ganze Schläge.

    setting: der Satz als 'S A T B ;'-String, auch mit Überbindungen. repeats, closes: Wiederholungen der Melodie und
    gewählte Schlussklänge, wie bei ChoraleHarmonizer.sample."""

    def __init__(self, harmonizer, source, setting, start, stop, repeats=None, closes=None):
        layout = analyze_source(source)
        length = len(layout['step_tokens'])
        if not (start < stop and {start, stop} <= beat_steps(layout)):
            raise ValueError(f"Von Schritt {start} bis vor Schritt {stop} liegen keine ganzen Schläge der Melodie")
        self.harmonizer, self.source, self.setting = harmonizer, source, setting
        self.start, self.stop, self.repeats, self.closes = start, stop, repeats, closes
        self.key, self.final = rule_key(source)
        self.endings = ending_context(source, repeats, closes=closes) if closes else {}
        standing = strike_again(source, setting)
        groups, self.heard = target_groups(standing), sounding_tokens(standing)
        if len(groups) != length:
            raise ValueError(f"Der Satz hat {len(groups)} Schritte, die Melodie {length}")
        if stop < length:       # die Suche braucht dort für jede Stimme einen Einsatz: Was davor liegt, ist noch offen
            groups[stop] = [groups[stop][0], *self.heard[stop][1:]]
        tok = harmonizer.tokenizer
        unknown = sorted({name for group in groups for name in group[1:]} - set(tok.dict))
        if unknown:
            raise ValueError(f"Diese Töne kennt das Modell nicht: {', '.join(unknown)}")
        self.rows = [tok.convert_tokens_to_ids(group[1:]) for group in groups]
        self.faults = self._faults(standing)

    def _faults(self, setting):
        """Verstöße gegen die Regeln, die ein fertiger Satz einhalten soll, und verfehlte Schlussklänge."""
        tokens, kinds = setting.split(), {*C.REVISION_RULES, *GUARDED}
        return sum(name in kinds for _, name in rule_violation_events(tokens, self.key, self.final)) \
            + missed_wishes(tokens, self.key, self.final, self.endings)

    def search(self, seed):
        """Eine Suche über die Stelle mit diesem Startwert -> ihre Sätze, bester zuerst."""
        n = max(1, C.GEN_CANDIDATES)
        reseed(seed)
        found, _ = self.harmonizer.sample(self.source, n, search=n > 1 or bool(self.closes), repeats=self.repeats,
                                          closes=self.closes, keep=(self.rows, self.start, self.stop))
        self.harmonizer.warm = True
        return found

    def fitted(self, found):
        """Ein Satz aus der Suche im stehenden: mit dessen Bindungen und Haltetönen außerhalb der Stelle."""
        old, new, heard = target_groups(self.setting), target_groups(tie_over(self.source, found, self.repeats)), \
            sounding_tokens(found)
        groups = old[:self.start] + new[self.start:self.stop] + old[self.stop:]
        if self.stop < len(groups):
            groups[self.stop] = [old[self.stop][0], *(
                token if token != '_' or before == now else now
                for token, before, now in zip(old[self.stop][1:], heard[self.stop - 1][1:], self.heard[self.stop][1:]))]
        return joined_groups(self.source, groups)

    def versions(self, count, seed=0, first=1, known=()):
        """Neue Fassungen, höchstens count: liefert (Nummer der Suche, Satz). Mit demselben seed und derselben first
        kommen dieselben. known: Sätze, von denen sie sich ebenfalls unterscheiden sollen."""
        taken = [self.setting, *known]
        for number in range(first, first + SEARCHES * count):
            if len(taken) == 1 + len(known) + count:
                return
            for found in self.search(setting_seed(seed, 0, number)):
                if self._faults(found) <= self.faults and all(
                        share_changed(other, found, self.start, self.stop) >= DIFFERENT for other in taken):
                    taken.append(self.fitted(found))
                    yield number, taken[-1]
                    break
