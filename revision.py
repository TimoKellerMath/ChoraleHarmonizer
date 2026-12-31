"""
Nachbessern: einzelne Stellen eines fertigen Satzes neu schreiben
=================================================================
Die Suche (generation.py) schreibt einen Satz von links nach rechts. Laufen Sopran
und Bass in Quinten oder Oktaven auf den nächsten Schlag, dann steht der Klang davor
schon fest, und das Modell bietet dort fast nie einen anderen Basston an: An 64 von
69 solchen Stellen hat der falsche Ton mehr als 99 % der Wahrscheinlichkeit. Ein
Gewicht gegen solche Parallelen kann nur Kandidaten bevorzugen, die einen Schlag
vorher eine andere Harmonie gewählt haben; gemessen kostet das Übereinstimmung mit
Bachs Satz (docs/results.md).

Nachbessern geht den Weg eines Schreibers, der den Satz noch einmal durchsieht. Um
jede Stelle mit einem Verstoß gegen eine der gewählten Regeln wird ein Fenster von
wenigen Schlägen geöffnet, der Satz davor und dahinter bleibt stehen. Das Modell
schreibt das Fenster mehrmals neu; ein Vorschlag wiegt so viel, wie der stehende
Rest nach ihm noch wahrscheinlich ist, mal exp(−Kosten) mit denselben Gewichten wie
in der Suche. In Frage kommen nur Vorschläge, nach denen der Satz weniger solche
Verstöße hat als vorher und nicht mehr gegen die übrigen Regeln, die Bach fast nie
verletzt (GUARDED). Es gilt das kleinste Fenster, in dem einer davon mindestens so
viel wiegt wie die Fassung, die dasteht; gibt es keines, der beste aus allen
Fenstern. Findet sich auch der nicht, bleibt die Stelle, wie sie ist.

Nachgebessert wird die Stimmführung, nicht die Harmonie: Den Klang eines Schlags hat
die Suche unter allen Kandidaten ausgewählt, und das Fenster sieht davon nichts mehr.
Ein Schlag, der einen anderen Klang bekommt, kostet deshalb, was in der Suche ein
Kandidat zahlt, der mit seinem Klang allein gegen alle anderen steht:
CONSENSUS_WEIGHT × log(Zahl der Kandidaten). Ohne diesen Preis bekam fast jeder dritte
Schlag im Fenster eine neue Harmonie, mit ihm einer von vierzig, und die Verstöße
verschwinden ebenso.

Welche Regeln nachgebessert werden, steht in config.REVISION_RULES; Sätze ohne einen
solchen Verstoß bleiben Ton für Ton, wie die Suche sie geschrieben hat.
"""
import math

import torch

import config as C
from particle_search import Frame, active_style, chord_label
from rules import RULE_NAMES, missed_wishes, rule_key, rule_violation_events, search_cost
from token_format import analyze_source, target_groups

# Fenster der Größe nach: (Schläge vor dem Schlag der Stelle, Schläge ab ihm)
WINDOWS = (((1, 0), (0, 1)), ((1, 1), (2, 0), (0, 2)), ((2, 1), (1, 2)), ((2, 2),), ((3, 3),))
# Was Bach fast nie tut: Kein Vorschlag darf davon mehr enthalten als die alte Fassung, auch wenn die Regel nicht
# gewählt ist. Sonst tauscht das Fenster hin und wieder eine Parallele gegen eine andere.
GUARDED = ('parallelen_aussenstimmen', 'parallelen_tenor_bass', 'umfang')


class Reviser:
    """Ein Satz, dessen Schritte das Modell neu schreiben kann.

    setting: der Satz als 'S A T B ;'-String. repeats: Wiederholungen der
    Melodie, closes: vorgegebene Schlussklänge (beides wie bei
    ChoraleHarmonizer.sample). n: so viele Fassungen je Fenster, die stehende
    mitgezählt."""

    def __init__(self, harmonizer, sequence, setting, kinds, repeats=None, n=None, closes=None):
        tok = harmonizer.tokenizer
        self.sequence, self.style = sequence, active_style()
        self.harmonizer, self.kinds = harmonizer, frozenset(kinds)
        self.device = harmonizer.model.device
        self.n = n or max(2, C.GEN_CANDIDATES)
        self.tables = harmonizer._tables(self.device)
        self.layout = analyze_source(sequence)
        self.steps = self.layout['step_tokens']
        self.beats = sorted({0} | {s for s, pos in enumerate(self.layout['measure_pos']) if pos % 4 == 0})
        self.key, self.final = rule_key(sequence)
        last_onset = max((s for s, token in enumerate(self.steps) if token != '_'), default=0)
        self.endings = harmonizer._ending_plan(sequence, self.layout, last_onset, self.final, repeats, closes)[0]
        if last_onset in self.endings:
            self.final = self.endings[last_onset].final(self.final)
        self.encoded = harmonizer._encode(sequence, self.n, repeats)
        self.rows = [tok.convert_tokens_to_ids(group[1:]) for group in target_groups(setting)]     # A, T, B je Schritt
        if len(self.rows) != len(self.steps):
            raise ValueError(f"Der Satz hat {len(self.rows)} Schritte, die Melodie {len(self.steps)}")
        self.frame = Frame(harmonizer, sequence, self.layout)

    def render(self, rows=None):
        """Der Satz als Token-Liste, mit den Taktstrichen der Melodie."""
        names, out = self.tables['tokens'], []
        for s, row in enumerate(rows or self.rows):
            if self.layout['bar_before'][s]:
                out.append('|')
            out.extend((self.steps[s], *(names[i] for i in row), ';'))
        return out

    def judge(self, rows=None):
        """(was die Suche dem Satz als log-Gewicht abzieht, Stellen der
        gewählten Regeln [(Schritt, Regel)], Zahl der Verstöße gegen die
        übrigen Regeln aus GUARDED und der verfehlten Schlussklänge)."""
        tokens = self.render(rows)
        cost, events = search_cost(tokens, self.key, self.final, self.endings)
        malus = C.RULE_PENALTY_WEIGHT * cost + (self.style.penalty(tokens, self.sequence) if self.style else 0.0)
        others = sum(name in GUARDED and name not in self.kinds for _, name in events) \
            + missed_wishes(tokens, self.key, self.final, self.endings)
        return malus, [(s, name) for s, name in events if name in self.kinds], others

    def _sounding(self, step):
        """Klingende Tonhöhen [S, A, T, B] vor dem Schritt (-1: keine)."""
        midi, hold = self.tables['midi'].tolist(), self.harmonizer.underscore_id
        soprano = self.harmonizer.tokenizer.convert_tokens_to_ids(self.steps)
        now = [-1] * 4
        for s in range(step):
            now = [old if token == hold else midi[token] for old, token in zip(now, (soprano[s], *self.rows[s]))]
        return now

    @torch.no_grad()
    def rewrite(self, start, stop):
        """Schreibt die Schritte start bis stop − 1 neu, n-mal nebeneinander;
        Fassung 0 ist der stehende Satz. Gezogen wird wie in der Suche
        (_draw), der Satz davor und dahinter steht fest.

        Returns (Tokens [n, stop − start, 3] in der Folge A, T, B; klingende
        Tonhöhen [n, stop − start, 4]; log-Wahrscheinlichkeit der nächsten
        Schritte des stehenden Satzes [n], particle_search.REST_STEPS)."""
        h, n, tb = self.harmonizer, self.n, self.tables
        ids = self.frame.filled(self.rows, self.device)
        pending, cache = self.frame.opening(ids, start, self.encoded, n)
        cur = torch.tensor(self._sounding(start), device=self.device).expand(n, 4).clone()
        chosen, sounds = [], []
        for s in range(start, stop):
            logits, cache = self.frame.forced(s, pending, self.encoded, cache)
            before, group = cur.clone(), torch.empty((n, 3), dtype=torch.long, device=self.device)
            soprano = ids[self.frame.voices[s] - 1]
            if int(soprano) != h.underscore_id:
                cur[:, 0] = tb['midi'][soprano]
            decided, no_hold = [0], s in self.layout['fermata_steps'] and C.FERMATA_FORCE_ONSET
            for k, v in enumerate(self.frame.order):
                token = h._draw(logits, v, before, cur, decided, no_hold, tb)
                token[0] = self.rows[s][v - 1]
                group[:, v - 1] = token
                cur[:, v] = torch.where(token == h.underscore_id, cur[:, v], tb['midi'][token])
                decided.append(v)
                pending = token.unsqueeze(1)
                if k < 2:
                    logits, cache = h._decode(self.encoded, pending, cache, [s])
            chosen.append(group)
            sounds.append(cur.clone())
        return (torch.stack(chosen, dim=1), torch.stack(sounds, dim=1),
                self.frame.rest(ids, stop, pending, self.encoded, cache))

    def _chords(self, sounds, start, stop):
        """Der Klang jedes Schlags im Fenster (chord_label); steht dort ein
        Vorhalt oder Durchgang, der seiner zweiten Achtel, wie in der Suche."""
        chords = []
        for beat in (b for b in self.beats if start <= b < stop):
            later = beat + 2 if beat + 2 < stop and self.layout['measure_pos'][beat + 2] % 4 == 2 else beat
            chords.append(chord_label(sounds[beat - start]) or chord_label(sounds[later - start]))
        return chords

    def propose(self, start, stop, judged):
        """Der beste gültige Vorschlag für ein Fenster: einer, nach dem der Satz
        weniger Stellen der gewählten Regeln hat und nicht mehr Verstöße gegen
        die übrigen aus GUARDED. judged: das Urteil über den Satz, wie er
        dasteht (judge). Returns (Abstand zur stehenden Fassung als
        log-Gewicht, neue Schritte) oder None."""
        malus, places, others = judged
        rows, sounds, rest = self.rewrite(start, stop)
        rows, sounds, rest = rows.tolist(), sounds.tolist(), (rest - rest[0]).tolist()
        standing, dissent = self._chords(sounds[0], start, stop), C.CONSENSUS_WEIGHT * math.log(self.n)
        best, seen = None, set()
        for new, sound, follows in zip(rows, sounds, rest):
            if str(new) in seen:
                continue
            seen.add(str(new))
            new_malus, new_places, new_others = self.judge(self.rows[:start] + new + self.rows[stop:])
            if len(new_places) >= len(places) or new_others > others:
                continue
            changed = sum(old not in (None, chord) for old, chord in zip(standing, self._chords(sound, start, stop)))
            gain = follows - (new_malus - malus) - dissent * changed
            if best is None or gain > best[0]:
                best = gain, new
        return best

    def mend(self, step):
        """Bessert eine Stelle nach. Returns (Abstand, erster Schritt des
        Fensters, erster Schritt dahinter) oder None, wenn sie bleibt."""
        judged = self.judge()
        at = max(i for i, beat in enumerate(self.beats) if beat <= step)
        best = None
        for level in WINDOWS:
            for back, ahead in level:
                start = self.beats[max(0, at - back)]
                stop = self.beats[at + ahead] if at + ahead < len(self.beats) else len(self.steps)
                found = self.propose(start, stop, judged) if start < stop else None
                if found and (best is None or found[0] > best[0]):
                    best = (*found, start, stop)
            if best and best[0] >= 0.0:
                break
        if best is None:
            return None
        gain, new, start, stop = best
        self.rows[start:stop] = new
        return gain, start, stop


def revise(harmonizer, sequence, setting, kinds=None, repeats=None, closes=None):
    """Bessert einen Satz nach, von links nach rechts, jede Stelle höchstens
    einmal. kinds: die Regeln (None: config.REVISION_RULES).

    Returns (Satz als 'S A T B ;'-String, [(Schritt, Regel, Ergebnis von
    Reviser.mend), ...])."""
    kinds = C.REVISION_RULES if kinds is None else kinds
    unknown = sorted(set((kinds,) if isinstance(kinds, str) else kinds) - set(RULE_NAMES))
    if unknown or isinstance(kinds, str):
        raise ValueError(f"REVISION_RULES erwartet ein Tupel von Regelnamen (rules.RULE_NAMES), nicht {kinds!r}")
    report = []
    if not any(name in kinds for _, name in rule_violation_events(setting.split(), *rule_key(sequence))):
        return setting, report
    reviser, seen = Reviser(harmonizer, sequence, setting, kinds, repeats, closes=closes), set()
    while True:
        place = next((place for place in reviser.judge()[1] if place not in seen), None)
        if place is None:
            return ' '.join(reviser.render()), report
        seen.add(place)
        report.append((*place, reviser.mend(place[0])))
