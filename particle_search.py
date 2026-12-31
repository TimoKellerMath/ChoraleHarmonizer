"""Die Partikel-Suche: Kandidaten, die nebeneinander wachsen.

Search hält zu einer Melodie n Kandidaten mit ihren Gewichten. ChoraleHarmonizer.sample (generation.py) führt sie
Schritt für Schritt durch den Satz und beschreibt, was die Gewichte bedeuten: schreiben (write), nach den Satzregeln
abrechnen (account), am Ende jedes Schlags umgewichten (weigh) und neu ziehen (resample).

Soll nur ein Stück eines fertigen Satzes neu entstehen (rewriting.py), übernehmen die Kandidaten seinen Anfang (adopt)
und werden zuletzt daran gemessen, wie der Rest zu ihnen passt (follow).

Frame ist die Decoder-Eingabe eines ganzen Satzes. Auch revision.py schreibt damit einzelne Stellen neu.
"""

import math

import torch

import config as C
from harmony import classify_pcs
from rules import TEXTURE_WEIGHTS, RuleState, ending_weight, group_score, rule_key
from token_format import analyze_source, beat_steps, token_to_midi

REST_STEPS = 8      # so viele Sechzehntel des stehenden Rests entscheiden über ein neu geschriebenes Stück mit


# ====== HILFSFUNKTIONEN ======

def systematic_resample(weights):
    """Systematisches Resampling: zieht len(weights) Indizes proportional zu
    den Gewichten, mit minimaler Varianz (jeder Index i erscheint
    floor(n*w_i)- oder ceil(n*w_i)-mal)."""
    n = weights.numel()
    positions = (torch.rand(1, device=weights.device) + torch.arange(n, device=weights.device)) / n
    cumulative = torch.cumsum(weights / weights.sum(), dim=0)
    return torch.searchsorted(cumulative, positions).clamp_(max=n - 1)


def chord_label(pitches):
    """Harmonische Kurzform eines Klangs für den Konsens der Partikel:
    (Grundton-Tonklasse, Terz 'M'/'m'/'-'). Die Umkehrung bleibt frei; nicht
    terzgeschichtete Klänge (Vorhalte, Durchgänge) haben keine Kurzform (None).

    Erprobt und verworfen: Mit dem Basston in der Kurzform bevorzugt die
    Suche Grundstellungen — der Bass springt mehr, Achtelbewegung und
    Schlag-Dissonanzen gehen verloren. Nur der Grundton (ohne Terz) lässt den
    Schluss wieder häufiger in Moll enden."""
    pcs = {p % 12 for p in pitches if p >= 0}
    if not pcs:
        return None
    _, root = classify_pcs(pcs)
    if root is None:
        return None
    return root, 'M' if (root + 4) % 12 in pcs else 'm' if (root + 3) % 12 in pcs else '-'


def active_style():
    """Die Stil-Terme (style_model.py), wenn das gewählte Preset welche hat; sonst None."""
    try:
        from style_model import get_style_scorer
        style = get_style_scorer()
        return style if style.active else None
    except (FileNotFoundError, KeyError):
        return None     # kein Datensatz / keine Statistik


# ====== DIE EINGABE DES DECODERS ======

class Frame:
    """Die Decoder-Eingabe eines ganzen Satzes zu einer Melodie, mit freien Plätzen für die Unterstimmen.

    tokens:  die Token-Ids, None an den Plätzen der Unterstimmen
    at_step: je Token der Schritt, an dem der Decoder nach ihm schreibt (aligned_model.py): Eine Gruppe ist erst mit
             ihrem letzten Trennzeichen abgeschlossen
    begin:   je Schritt sein erstes Token
    voices:  je Schritt der Platz seiner ersten Unterstimme

    Ein Satz steht überall als je Schritt [Alt, Tenor, Bass] in Token-Ids."""

    def __init__(self, harmonizer, sequence, layout):
        tok, steps = harmonizer.tokenizer, layout['step_tokens']
        self.harmonizer = harmonizer
        self.order = ['SATB'.index(name) for name in C.VOICE_ORDER[1:]]      # Stimme je Platz
        self.tokens, self.at_step, self.begin, self.voices = [tok.cls_token_id], [0], [], []
        separators = harmonizer._separator_ids(sequence, len(steps))
        for s, token in enumerate(steps):
            closing = separators[s] if s else []
            opening = [harmonizer.bar_id] * bool(layout['bar_before'][s]) + [tok.convert_tokens_to_ids(token)]
            self.begin.append(len(self.tokens))
            self.tokens += closing + opening
            self.at_step += [s - 1] * (len(closing) - 1) + [s] * (len(opening) + bool(closing))
            self.voices.append(len(self.tokens))
            self.tokens += [None] * 3
            self.at_step += [s] * 3

    def forced(self, step, pending, encoded, cache):
        """Füttert, was vor den Unterstimmen dieses Schritts feststeht (Trennzeichen, Taktstrich, Sopran), nach dem
        letzten geschriebenen Token pending [n, 1]. Returns (Logits für die erste Unterstimme, Cache)."""
        lo, hi = self.begin[step], self.voices[step]
        given = torch.tensor(self.tokens[lo:hi], dtype=torch.long, device=pending.device).expand(pending.size(0), -1)
        return self.harmonizer._decode(encoded, torch.cat([pending, given], dim=1), cache, self.at_step[lo - 1:hi])

    def filled(self, rows, device):
        """Die ganze Eingabe mit einem Satz darin."""
        ids = list(self.tokens)
        for row, at in zip(rows, self.voices):
            ids[at:at + 3] = [row[v - 1] for v in self.order]
        return torch.tensor(ids, device=device)

    def opening(self, ids, start, encoded, n):
        """Liest von einem Satz (filled) alles vor dem Schritt start, für n Kandidaten auf einmal. Returns (letztes Token
        davor [n, 1], Cache oder None)."""
        cache, last = None, self.begin[start] - 1
        if last:
            _, cache = self.harmonizer._decode(encoded, ids[:last].unsqueeze(0), None, self.at_step[:last])
            cache.reorder_cache(torch.zeros(n, dtype=torch.long, device=ids.device))
        return ids[last].expand(n, 1), cache

    def rest(self, ids, stop, pending, encoded, cache):
        """Wie wahrscheinlich das Modell die nächsten REST_STEPS Schritte eines Satzes (filled) ab dem Schritt stop nach
        dem findet, was jeder Kandidat davor geschrieben hat: log-Wahrscheinlichkeit [n]."""
        n, until = pending.size(0), min(stop + REST_STEPS, len(self.begin))
        if until <= stop:
            return torch.zeros(n, device=ids.device)
        lo, hi = self.begin[stop] - 1, self.voices[until - 1] + 2        # bis vor das letzte Token des Rests
        logits, _ = self.harmonizer._decode(encoded, torch.cat([pending, ids[lo + 1:hi].expand(n, -1)], dim=1), cache,
                                            self.at_step[lo:hi], every=True)
        at = torch.tensor([self.voices[s] + k for s in range(stop, until) for k in range(3)], device=ids.device)
        logs = torch.log_softmax(logits[:, at - 1 - lo], dim=-1)
        return logs.gather(2, ids[at].view(1, -1, 1).expand(n, -1, 1)).sum(dim=(1, 2))


# ====== DIE KANDIDATEN ======

class Search:
    """n Kandidaten zu einer Melodie, die nebeneinander wachsen.

    harmonizer: das Modell und wie aus ihm gezogen wird (generation.ChoraleHarmonizer). search=False: n unabhängige
    Rohproben, ohne Gewichte. repeats, closes: wie bei ChoraleHarmonizer.sample.

    Zu jedem Kandidaten gehören die bisher geschriebenen Tokens, was gerade klingt, der Zustand der Satzregeln und die
    Posten seines Gewichts. Die Posten zählen über das ganze Stück; ihr Stand beim letzten Neuziehen (…_ref) geht ab."""

    def __init__(self, harmonizer, sequence, n, search=True, repeats=None, closes=None):
        self.harmonizer, self.sequence, self.n, self.search = harmonizer, sequence, n, search
        self.device = dev = harmonizer.model.device
        self.layout = analyze_source(sequence)
        self.steps = self.layout['step_tokens']
        self.length = len(self.steps)
        self.measure_pos = self.layout['measure_pos']
        self.beats = beat_steps(self.layout)
        self.tables = harmonizer._tables(dev)
        self.frame = Frame(harmonizer, sequence, self.layout)
        self.encoded = harmonizer._encode(sequence, n, repeats)
        self.soprano = [token_to_midi(t) for t in self.steps]
        self.last_onset = max((i for i, t in enumerate(self.steps) if t != '_'), default=self.length - 1)
        key, final = rule_key(sequence)
        self.endings, self.watch, self.steer = (
            harmonizer._ending_plan(sequence, self.layout, self.last_onset, final, repeats, closes)
            if search else ({}, {}, {}))
        if self.last_onset in self.endings:
            final = self.endings[self.last_onset].final(final)
        self.phrase_ends = {b - 1 for b in self.layout['phrase_start_steps'][1:]} | {self.length - 1}
        self.style = active_style() if search else None

        self.cache = None
        self.pending = torch.full((n, 1), harmonizer.tokenizer.cls_token_id, dtype=torch.long, device=dev)
        self.cur = torch.full((n, 4), -1, dtype=torch.long, device=dev)                # klingende Tonhöhen
        self.chosen = torch.empty((n, self.length, 3), dtype=torch.long, device=dev)   # A, T, B je Schritt
        self.states = [RuleState(key, final) for _ in range(n)] if search else None
        self.rule_total, self.rule_ref = [0.0] * n, [0.0] * n           # Regel-Score
        self.texture_total, self.texture_ref = [0.0] * n, [0.0] * n     # gewichtete Textur-Merkmale
        self.style_seen, self.style_ref = [0.0] * n, [0.0] * n          # Stil-Abweichung beim letzten Phrasenende
        self.twist, self.twist_ref = torch.zeros(n, device=dev), torch.zeros(n, device=dev)    # Ausgleich für gelenkte
        self.closing_seen = [0.0] * n   # Malus für den Schlussklang, wie er gerade liegt      # Vorschläge (log)
        self.ahead_seen = [0.0] * n     # Vorausschau auf den Zeilenschluss, die gerade angerechnet ist
        self.consensus = torch.zeros(n, device=dev)
        self.texture_weights = TEXTURE_WEIGHTS if any(TEXTURE_WEIGHTS.values()) else None
        self.resamplings = 0

        self.expected = {}              # je Schlag, was die Analyse der Melodie erwartet
        if search and n > 1 and C.ANALYSIS_DECIDES:
            from implied_harmony import expected_labels
            self.expected = expected_labels(sequence, repeats, closes)
        self.w_consensus = C.CONSENSUS_WEIGHT * (C.ANALYSIS_CONSENSUS if self.expected else 1.0)
        self.use_labels = search and n > 1 and (self.w_consensus > 0.0 or bool(self.expected))
        self.beat_sound = self.eighth_sound = self.beat_step = None     # Klänge des laufenden Schlags

    # ------------------------------------------------------------------
    # Ein Schritt
    # ------------------------------------------------------------------

    def write(self, s):
        """Alle Kandidaten schreiben den Schritt s."""
        h, tb = self.harmonizer, self.tables
        logits, self.cache = self.frame.forced(s, self.pending, self.encoded, self.cache)
        before = self.cur.clone()
        if self.soprano[s] != '_':
            self.cur[:, 0] = self.soprano[s] if isinstance(self.soprano[s], int) else -1
        no_hold, decided = s in self.layout['fermata_steps'] and C.FERMATA_FORCE_ONSET, [0]
        for k, v in enumerate(self.frame.order):
            if s in self.steer:
                # ein Schlag an einem Zeilenschluss: Modell mal Faktor der Schluss-Merkmale
                factor = h._steer_factor(h._steer_costs(self.steer[s], self.states, self.cur.tolist(), v, decided),
                                         before[:, v], tb)
                wished = any(ending is not None and ending.wish is not None for _, ending, _ in self.steer[s])
                token, balance = h._pick(h._proposal(logits, v, before, self.cur, decided, no_hold, tb, wished),
                                         tb, factor)
                self.twist += balance
            else:
                token = h._draw(logits, v, before, self.cur, decided, no_hold, tb)
            self.chosen[:, s, v - 1] = token
            self.cur[:, v] = torch.where(token == h.underscore_id, self.cur[:, v], tb['midi'][token])
            decided.append(v)
            self.pending = token.unsqueeze(1)
            if k < 2:
                logits, self.cache = h._decode(self.encoded, self.pending, self.cache, [s])
        if self.use_labels and self.measure_pos[s] % 4 == 0:
            self.beat_sound, self.eighth_sound, self.beat_step = self.cur.tolist(), None, s
        elif self.use_labels and self.measure_pos[s] % 4 == 2 and self.beat_sound is not None:
            self.eighth_sound = self.cur.tolist()

    def account(self, s):
        """Rechnet jedem Kandidaten an, was sein Schritt s an Regeln verletzt und an Merkmalen hat."""
        names_of, is_beat = self.tables['tokens'], self.measure_pos[s] % 4 == 0
        is_eighth, has_fermata = self.measure_pos[s] % 4 == 2, s in self.layout['fermata_steps']
        for i, (state, (a, t, b)) in enumerate(zip(self.states, self.chosen[:, s].tolist())):
            names = state.advance((self.steps[s], names_of[a], names_of[t], names_of[b]), is_beat, has_fermata,
                                  s == self.last_onset, is_eighth, self.endings.get(s))
            if names:
                self.rule_total[i] += group_score(names)
            if self.texture_weights and state.tex:
                self.texture_total[i] += sum(self.texture_weights[name] for name in state.tex)
            self._settle_endings(i)
            if s >= self.last_onset:
                # Schlussklang: der Malus gilt dem Klang, der gerade liegt, und
                # wird ersetzt, wenn sich danach noch eine Stimme bewegt
                closing = state.closing_events()
                malus = group_score(closing) if closing else 0.0
                self.rule_total[i] += malus - self.closing_seen[i]
                self.closing_seen[i] = malus

    def _settle_endings(self, i):
        """Rechnet dem Kandidaten i an, was sein letzter Schritt an den Merkmalen der Zeilenschlüsse geändert hat."""
        for name, amount in self.states[i].amounts:
            self.texture_total[i] += ending_weight(name) * amount

    # ------------------------------------------------------------------
    # Am Ende eines Schlags
    # ------------------------------------------------------------------

    def _look_ahead(self, phase, ending, ending_weights):
        """Vorausschau auf einen Zeilenschluss (ChoraleHarmonizer._ending_plan, watch):
        ersetzt bei jedem Kandidaten, was zuletzt vorausgerechnet war.
        Vor der Fermate ist das der erwartete Preis des Schlusses. Unter
        ihr, solange dort noch ein Schlag folgt, die Differenz zwischen
        dem erwarteten Preis und dem, was für den Klang, der gerade liegt,
        schon angerechnet ist (Merkmale und, am Schluss des Chorals, die
        Schlussregeln)."""
        last = ending_weights[2] is not None
        for i, state in enumerate(self.states):
            if phase == 'fertig':
                value = 0.0
            elif state.ending_values is None:   # der Schlussklang steht noch aus
                value = ending.ahead(state.heard, state.heard_before, ending_weights)
            else:
                stay = state.ending_charge(TEXTURE_WEIGHTS) + (self.closing_seen[i] if last else 0.0)
                value = ending.under(stay, state.heard, state.heard_before, ending_weights) - stay
            self.texture_total[i] += value - self.ahead_seen[i]
            self.ahead_seen[i] = value

    def log_weights(self):
        rules = torch.tensor([a - b + c - d for a, b, c, d in
                              zip(self.rule_total, self.rule_ref, self.texture_total, self.texture_ref)],
                             device=self.device)
        style = torch.tensor([a - b for a, b in zip(self.style_seen, self.style_ref)], device=self.device)
        return self.consensus - C.RULE_PENALTY_WEIGHT * rules - style + self.twist - self.twist_ref

    def _agree(self):
        """Konsens: Welcher Akkord steht bei den Kandidaten auf diesem Schlag?

        Steht auf dem Schlag ein Vorhalt oder Durchgang, zählt der Klang der
        zweiten Achtel (die Auflösung). Kandidaten ohne benennbaren Klang
        bekommen den mittleren Wert: weder Vor- noch Nachteil."""
        labels = [chord_label(row) for row in self.beat_sound]
        if self.eighth_sound is not None:
            labels = [label if label is not None else chord_label(row)
                      for label, row in zip(labels, self.eighth_sound)]
        weights = torch.softmax(self.log_weights(), dim=0).tolist()
        share = {}
        for label, w in zip(labels, weights):
            if label is not None:
                share[label] = share.get(label, 0.0) + w
        if not share:
            return
        known, wanted = sum(share.values()), self.expected.get(self.beat_step)
        logs = {label: self.w_consensus * math.log(max(w / known, 1e-9)) for label, w in share.items()}
        if wanted:
            logs = {label: value + C.ANALYSIS_WEIGHT * wanted[label] for label, value in logs.items()}
        neutral = sum(share[label] / known * logs[label] for label in share)
        self.consensus += torch.tensor([logs[label] if label is not None else neutral for label in labels],
                                       device=self.device)

    def weigh(self, s):
        """Am Ende eines Schlags, nach dem Schritt s: Vorausschau, Konsens und Stil kommen zum Gewicht."""
        if s in self.watch:
            self._look_ahead(*self.watch[s])
        if self.beat_sound is not None:
            self._agree()
            self.beat_sound = None
        if self.style is not None and s in self.phrase_ends:
            for i in range(self.n):
                self.style_seen[i] = self.style.penalty(self.render(i, s + 1), self.sequence)

    def resample(self):
        """Zieht die Kandidaten proportional zu ihren Gewichten neu, sobald die ungleich genug sind."""
        weights = torch.softmax(self.log_weights(), dim=0)
        if 1.0 / float((weights ** 2).sum()) < C.RESAMPLE_ESS * self.n:
            self.take(systematic_resample(weights))
            self._start_weights()
            self.resamplings += 1

    def take(self, index):
        """Behält diese Kandidaten, mehrfach genannte als Kopien."""
        picks = index.tolist()
        self.n = len(picks)
        self.cache.reorder_cache(index)
        for name in ('pending', 'cur', 'chosen', 'twist', 'twist_ref', 'consensus'):
            setattr(self, name, getattr(self, name)[index])
        for name in ('rule_total', 'rule_ref', 'texture_total', 'texture_ref', 'style_seen', 'style_ref',
                     'closing_seen', 'ahead_seen'):
            values = getattr(self, name)
            setattr(self, name, [values[i] for i in picks])
        seen, states = set(), []
        for i in picks:
            states.append(self.states[i].copy() if i in seen else self.states[i])
            seen.add(i)
        self.states = states

    def _start_weights(self):
        """Ab jetzt wiegen alle Kandidaten gleich viel."""
        self.rule_ref, self.texture_ref, self.style_ref = self.rule_total[:], self.texture_total[:], self.style_seen[:]
        self.twist_ref = self.twist.clone()
        self.consensus = torch.zeros(self.n, device=self.device)

    # ------------------------------------------------------------------
    # Ein Stück eines stehenden Satzes
    # ------------------------------------------------------------------

    def adopt(self, rows, start):
        """Alle Kandidaten übernehmen den Anfang eines Satzes bis vor den Schritt start. Was die Regeln dazu sagen, zählt
        bei allen gleich und fällt aus den Gewichten heraus."""
        self.chosen[:] = torch.tensor(rows, device=self.device)
        self.pending, self.cache = self.frame.opening(self.frame.filled(rows, self.device), start, self.encoded, self.n)
        midi, hold = self.tables['midi'].tolist(), self.harmonizer.underscore_id
        now = [-1] * 4
        for s in range(start):
            soprano = self.soprano[s]
            now = [now[0] if soprano == '_' else soprano if isinstance(soprano, int) else -1,
                   *(old if token == hold else midi[token] for old, token in zip(now[1:], rows[s]))]
        self.cur = torch.tensor(now, device=self.device).expand(self.n, 4).clone()
        if self.search and start:
            states, self.states = self.states, self.states[:1]
            for s in range(start):
                self.account(s)
            self.states = [self.states[0].copy() for _ in states]
            for name in ('rule_total', 'texture_total', 'closing_seen'):
                setattr(self, name, getattr(self, name)[:1] * self.n)
            self._start_weights()

    def follow(self, rows, stop):
        """Behält jeden verschiedenen Kandidaten einmal und misst ihn an dem Satz, der ab dem Schritt stop feststeht."""
        if not self.search:
            return
        first = {}
        for i, row in enumerate(self.chosen[:, :stop].tolist()):
            first.setdefault(str(row), i)
        self.take(torch.tensor(list(first.values()), device=self.device))
        ids = self.frame.filled(rows, self.device)
        self.consensus += self.frame.rest(ids, stop, self.pending, self.encoded, self.cache)
        for s in range(stop, self.length):
            self.account(s)
            if s in self.watch:
                self._look_ahead(*self.watch[s])
            if self.style is not None and s in self.phrase_ends:
                for i in range(self.n):
                    self.style_seen[i] = self.style.penalty(self.render(i, s + 1), self.sequence)

    # ------------------------------------------------------------------
    # Das Ergebnis
    # ------------------------------------------------------------------

    def render(self, i, upto):
        """Die ersten Schritte des Kandidaten i als Token-Liste, mit den Taktstrichen der Melodie."""
        names, out = self.tables['tokens'], []
        for s, row in enumerate(self.chosen[i, :upto].tolist()):
            if self.layout['bar_before'][s]:
                out.append('|')
            out.extend((self.steps[s], *(names[token] for token in row), ';'))
        return out

    def results(self):
        """Wie ChoraleHarmonizer.sample."""
        ranking = list(range(self.n))
        if self.search:
            for i, state in enumerate(self.states):     # der Schlussklang ist in closing_seen schon gezählt
                rest = state.finish()
                if rest:
                    self.rule_total[i] += group_score(rest)
                self._settle_endings(i)
            ranking = torch.argsort(self.log_weights(), descending=True).tolist()
        return [' '.join(self.render(i, self.length)) for i in ranking], {
            'rule_scores': [self.rule_total[i] for i in ranking],
            'texture_scores': [self.texture_total[i] for i in ranking], 'resamplings': self.resamplings}
