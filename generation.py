"""Erzeugen: Constrained Sampling und Partikel-Suche.

Kernstück ist die Klasse ChoraleHarmonizer: sie erzeugt zu einer
Sopranstimme (Format: token_format.py) die Unterstimmen. Sopran-Slots, ';'
und '|' sind vorgegeben, A/T/B-Slots auf ihr Register beschränkt.
GEN_CANDIDATES Kandidaten laufen parallel als Partikel; nach jedem Schlag
werden sie nach den an Bach kalibrierten Satzregeln (rules.py) und nach
ihrer harmonischen Übereinstimmung umgewichtet und neu gezogen.
"""

import inspect
import math
import os
import random
import zlib

# Der Cache des Decoders wächst beim Erzeugen mit jedem Token um ein Stück. Der
# Speicherverwalter von PyTorch legt dafür immer neue Blöcke an und gibt die
# alten nicht zurück: Die Suche belegt 0,9 GB, reserviert aber alles, was frei
# ist (gemessen 7,8 GB). Mit erweiterbaren Segmenten bleibt es bei 1,1 GB, bei
# gleicher Geschwindigkeit. Muss vor der ersten Benutzung der Grafikkarte
# gesetzt sein; eine eigene Einstellung in der Umgebung hat Vorrang.
os.environ.setdefault('PYTORCH_CUDA_ALLOC_CONF', 'expandable_segments:True')

import torch  # noqa: E402

import config as C  # noqa: E402
from audio import musescore_binary  # noqa: E402
from harmony import classify_pcs  # noqa: E402
from notation import compare_versions, export_chorale  # noqa: E402
from rules import (RULE_WEIGHTS, TEXTURE_WEIGHTS, RuleState, beat_sound, group_score, rule_key,  # noqa: E402
                   search_option)
from token_format import analyze_source, lower_voices, token_to_midi  # noqa: E402


# ====== PARTIKEL-SUCHE: HILFSFUNKTIONEN ======

def systematic_resample(weights):
    """Systematisches Resampling: zieht len(weights) Indizes proportional zu
    den Gewichten, mit minimaler Varianz (jeder Index i erscheint
    floor(n*w_i)- oder ceil(n*w_i)-mal)."""
    n = weights.numel()
    positions = (torch.rand(1, device=weights.device) + torch.arange(n, device=weights.device)) / n
    cumulative = torch.cumsum(weights / weights.sum(), dim=0)
    return torch.searchsorted(cumulative, positions).clamp_(max=n - 1)


def setting_seed(seed, chorale, run):
    """Startwert des Zufalls für einen einzelnen Satz: aus einem Seed, der
    Nummer des Chorals und der Nummer des Laufs (oder der Kennzahl des
    Presets, preset_number)."""
    return (seed * 1_000_003 + chorale * 1_009 + run) % 2 ** 31


def preset_number(preset):
    """Feste Kennzahl eines Presets unter 1000, für setting_seed: Sie hängt
    nur am Namen und nicht daran, welche Presets sonst verlangt sind."""
    return zlib.crc32((preset or '').encode('utf-8')) % 1000


def reseed(value):
    """Setzt den Zufall neu, aus dem die Suche würfelt."""
    torch.manual_seed(value)
    random.seed(value)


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


# ====== HARMONISIERER ======

class ChoraleHarmonizer:
    """Harmonisiert eine Sopranstimme mit Alt, Tenor und Bass."""

    def __init__(self, model, music_tokenizer, voice_allowed_ids):
        self.model = model
        self.tokenizer = music_tokenizer
        self.voice_allowed_ids = voice_allowed_ids
        trained = getattr(getattr(model, 'config', None), 'vocab_size', None)
        if trained is not None and trained != len(music_tokenizer):
            raise ValueError(
                f"Das Modell kennt {trained} Tokens, das Vokabular hat {len(music_tokenizer)}: Format des "
                f"Modells (Vorschau, config.LOOKAHEAD_STEPS) und Vokabular passen nicht zusammen. Vor dem "
                f"Aufbau des Vokabulars data_prep.load_model_format(Modellverzeichnis) aufrufen.")

        self.underscore_id = music_tokenizer.convert_tokens_to_ids('_')
        self.bar_id = music_tokenizer.convert_tokens_to_ids('|')
        self.semicolon_id = music_tokenizer.convert_tokens_to_ids(';')
        # neuere transformers-Versionen nennen den Decoder-Cache 'cache'
        self._cache_kwarg = ('cache' if 'cache' in inspect.signature(model.forward).parameters
                             else 'past_key_values')
        self._tables_cache = None
        # Modelle mit der Stellung in Takt und Zeile (aligned_model.py) brauchen bei
        # jedem Decoder-Schritt den Sechzehntel-Schritt, an dem geschrieben wird
        self._aligned = bool(getattr(model, 'align_metric', False))
        self._alignment = None

    # ------------------------------------------------------------------
    # Partikel-Suche
    # ------------------------------------------------------------------

    def _tables(self, device):
        """Vokabular-Tabellen als Tensoren auf dem Gerät des Modells."""
        if self._tables_cache is None or self._tables_cache['device'] != device:
            size = len(self.tokenizer)
            tokens = [self.tokenizer.convert_ids_to_tokens(i) for i in range(size)]
            midi = [token_to_midi(t) for t in tokens]
            midi = torch.tensor([m if isinstance(m, int) else -1 for m in midi], device=device)
            allowed = torch.zeros((4, size), dtype=torch.bool, device=device)
            for k, ids in enumerate(self.voice_allowed_ids):
                allowed[k + 1, ids] = True
            no_hold = allowed.clone()
            no_hold[:, self.underscore_id] = False
            only_hold = torch.zeros(size, device=device)
            only_hold[self.underscore_id] = 1.0
            self._tables_cache = {
                'device': device, 'tokens': tokens, 'midi': midi, 'is_pitch': midi >= 0,
                'allowed': allowed, 'no_hold': no_hold, 'only_hold': only_hold,
            }
        return self._tables_cache

    def _decode(self, encoder_outputs, tokens, cache, steps=None):
        """Ein Decoder-Schritt mit KV-Cache; tokens [n, k] sind die k neuen
        Tokens. steps: je neuem Token der Sechzehntel-Schritt, an dem der
        Decoder danach schreibt (nur für Modelle mit der Stellung in Takt
        und Zeile, aligned_model.py).
        Returns (Logits für das nächste Token [n, V], Cache)."""
        extra = {}
        if self._aligned:
            query = torch.tensor(steps, dtype=torch.long, device=tokens.device)
            extra['alignment'] = {**self._alignment, 'query_steps': query.unsqueeze(0).expand(tokens.size(0), -1)}
        out = self.model(encoder_outputs=encoder_outputs, decoder_input_ids=tokens,
                         use_cache=True, **{self._cache_kwarg: cache}, **extra)
        return out.logits[:, -1].float(), getattr(out, self._cache_kwarg)

    def _draw(self, logits, v, before, cur, decided, no_hold, tb):
        """Zieht für alle Partikel das Token der Stimme v (1 = Alt, 2 = Tenor,
        3 = Bass) in der aktuellen Gruppe: aus der Verteilung des Modells
        (_proposal), Rhythmus und Tonhöhe getrennt (_pick).

        before/cur: klingende Tonhöhen [n, 4] vor der Gruppe bzw. mit den
        schon entschiedenen Stimmen (decided) der Gruppe.

        Returns: Token [n]."""
        return self._pick(self._proposal(logits, v, before, cur, decided, no_hold, tb), tb)

    def _proposal(self, logits, v, before, cur, decided, no_hold, tb):
        """Verteilung des Modells über die Tokens der Stimme v [n, V]: auf
        die erlaubten Tokens der Stimme beschränkt, ohne den Boden des
        Label-Smoothings und mit den Strafen für Tokens, die sofort einen
        Satzfehler ergäben."""
        midi_row = tb['midi'].unsqueeze(0)          # [1, V], -1 = kein Ton
        pitch_row = tb['is_pitch'].unsqueeze(0)
        pv = before[:, v]
        pv_col = pv.unsqueeze(1)
        has_prev = pv >= 0

        p = torch.softmax(logits, dim=-1)
        if C.SAMPLING_FLOOR > 0.0:
            # Boden des Label-Smoothings abziehen (siehe config.SAMPLING_FLOOR)
            p = (p - C.SAMPLING_FLOOR).clamp_(min=0.0)
        mask = tb['no_hold'][v] if no_hold else tb['allowed'][v]
        p = p * mask

        # ---- Strafen für Tokens, die sofort einen Satzfehler ergäben ----
        penalty = torch.zeros_like(p)
        if C.REPEAT_NOTE_PENALTY > 0.0 and v in (1, 2):
            # denselben, noch klingenden Ton erneut anschlagen statt zu halten
            penalty += ((midi_row == pv_col) & has_prev.unsqueeze(1)) * C.REPEAT_NOTE_PENALTY
        for u in decided:
            pu, nu = before[:, u], cur[:, u]
            if C.PARALLEL_PENALTY > 0.0:
                # Quint-/Oktavparallele mit einer Stimme, die sich in dieser
                # Gruppe schon bewegt hat (Intervallklasse oben minus unten)
                moved_u = has_prev & (pu >= 0) & (nu >= 0) & (pu != nu)
                if bool(moved_u.any()):
                    if u < v:
                        d0 = (pu - pv) % 12
                        same = (nu.unsqueeze(1) - midi_row) % 12 == d0.unsqueeze(1)
                    else:
                        d0 = (pv - pu) % 12
                        same = (midi_row - nu.unsqueeze(1)) % 12 == d0.unsqueeze(1)
                    perfect = (moved_u & ((d0 == 0) | (d0 == 7))).unsqueeze(1)
                    penalty += (same & perfect & pitch_row & (midi_row != pv_col)) * C.PARALLEL_PENALTY
        p = p * torch.exp(-penalty)

        total = p.sum(-1, keepdim=True)
        empty = total.squeeze(1) <= 0.0
        if bool(empty.any()):  # nichts übrig (praktisch nie): ungefilterte Modellverteilung
            p = torch.where(empty.unsqueeze(1), torch.softmax(logits, dim=-1) * mask, p)
            total = p.sum(-1, keepdim=True)
        return p / total

    def _pick(self, p, tb, factor=None):
        """Zieht je Partikel ein Token aus der Verteilung p [n, V].

        Rhythmus und Tonhöhe sind entkoppelt: Ob die Stimme hält oder
        einsetzt, entscheidet die unveränderte Wahrscheinlichkeit
        (Temperatur 1). PITCH_TEMPERATURE und PITCH_TOP_P schärfen nur die
        Tonhöhenwahl bei gegebenem Einsatz. Würde man Temperatur und Top-p
        auf die ganze Verteilung anwenden, wandert Wahrscheinlichkeit von
        den seltenen Einsätzen zu den Haltungen und der Satz erstarrt.

        factor [n, V] lenkt den Vorschlag: Gezogen wird aus der so geformten
        Verteilung mal diesem Faktor je Token (der Nucleus schneidet erst
        danach, damit auch ein Ton erreichbar wird, den er sonst wegschnitte).
        Returns dann (Token, Ausgleich): Ausgleich [n] = log der Summe der
        gewichteten Verteilung minus log des Faktors des gezogenen Tokens.
        Im Partikelgewicht hebt er den Faktor wieder auf: Das Ziel der Suche
        bleibt die geformte Verteilung des Modells mal ihren Merkmalen."""
        n = p.size(0)
        hold_id = self.underscore_id

        # ---- Rhythmus: halten oder einsetzen (Temperatur 1) ----
        p_hold = p[:, hold_id].clone()
        if C.HOLD_BIAS != 0.0:
            odds = p_hold / (1.0 - p_hold).clamp(min=1e-9) * math.exp(C.HOLD_BIAS)
            p_hold = torch.where((p_hold > 0) & (p_hold < 1), odds / (1.0 + odds), p_hold)

        # ---- Tonhöhe bei Einsatz: Temperatur und Nucleus ----
        q = p.clone()
        q[:, hold_id] = 0.0
        q_total = q.sum(-1, keepdim=True)
        can_move = q_total.squeeze(1) > 0.0
        q = q / q_total.clamp(min=1e-30)              # Modellverteilung der Tonhöhe
        sharp = q
        if C.PITCH_TEMPERATURE != 1.0:
            sharp = q.pow(1.0 / C.PITCH_TEMPERATURE)
            sharp = sharp / sharp.sum(-1, keepdim=True).clamp(min=1e-30)
        mass = None
        if factor is not None:
            # gelenkt: Halten und jede Tonhöhe mal ihrem Faktor, dann neu normiert
            p_hold = torch.where(can_move, p_hold, torch.ones_like(p_hold))
            stay = p_hold * factor[:, hold_id]
            sharp = sharp * factor
            move = (1.0 - p_hold) * sharp.sum(-1)
            mass = (stay + move).clamp(min=1e-30)
            p_hold = stay / mass
            sharp = sharp / sharp.sum(-1, keepdim=True).clamp(min=1e-30)
        if C.PITCH_TOP_P < 1.0:
            ordered, index = sharp.sort(dim=-1, descending=True)
            mass_before = ordered.cumsum(-1) - ordered
            ordered = ordered.masked_fill(mass_before > C.PITCH_TOP_P, 0.0)
            sharp = torch.zeros_like(sharp).scatter(1, index, ordered)
            sharp = sharp / sharp.sum(-1, keepdim=True).clamp(min=1e-30)

        hold = (torch.rand(n, device=p.device) < p_hold) | ~can_move
        pitch = torch.multinomial(torch.where(can_move.unsqueeze(1), sharp, tb['only_hold']), 1).squeeze(1)
        token = torch.where(hold, torch.full_like(pitch, hold_id), pitch)
        if factor is None:
            return token
        return token, torch.log(mass) - torch.log(factor.gather(1, token.unsqueeze(1)).squeeze(1))

    # ------------------------------------------------------------------
    # Zeilenschlüsse: Vorausschau und gelenkter Vorschlag
    # ------------------------------------------------------------------

    @staticmethod
    def _ending_plan(sequence, layout, last_onset, final, repeats):
        """Was die Suche an den Zeilenschlüssen dieser Melodie tut.

        Returns (endings, watch, steer):
          endings: {Schritt des Fermatentons: rules.Ending mit Bachs Tabelle};
                   leer, solange die Merkmale zeilenschluss_stufe,
                   zeilenschluss_weg, zeilenschluss_weg_selten und
                   teilschluss_weg_selten kein Gewicht haben und weder
                   ENDING_LOOKAHEAD noch ENDING_PROPOSAL gesetzt ist
          watch:   {Schritt, an dem umgewichtet wird: (Phase, Ending,
                   Gewichte)}: Dort zählt, was der Schluss voraussichtlich
                   kostet (ENDING_LOOKAHEAD). Phase 'vor': der Schlag vor der
                   Fermate ist gesetzt; 'unter': Der Fermatenton liegt, und
                   unter ihm beginnt noch ein Schlag (der Klang darf noch
                   wechseln); 'fertig': Es folgt keiner mehr, die Vorausschau
                   endet.
          steer:   {Schritt: [(Art, Ending, Gewichte)]}: An diesem Schritt
                   werden die Töne aus der Verteilung des Modells mal dem
                   Faktor der Schluss-Merkmale gezogen (ENDING_PROPOSAL).
                   Art: 'davor' (der Schlag vor der Fermate), 'offen' (ein
                   Schlag unter dem Fermatenton, dem dort noch einer folgt),
                   'schluss' (der letzte Schlag unter dem Fermatenton),
                   'grundton' (der letzte Soprantoneinsatz einer Melodie ohne
                   Fermate dort: nur die Regel schluss_nicht_grundton)
        Gewichte: (Gewicht der Stufe, Gewicht des Wegs, Grundton, auf dem der
        Satz schließen soll, Gewicht dieser Regel, Gewicht eines seltenen
        Wegs); Grundton und Regel nur am Schluss des Chorals, sonst (None, 0).
        Der seltene Weg hat zwei Gewichte: eines für die Zeilen, die einen
        Teil des Chorals beschließen (teilschluss_weg_selten), eines für die
        übrigen (zeilenschluss_weg_selten)."""
        w_chord, w_route = TEXTURE_WEIGHTS['zeilenschluss_stufe'], TEXTURE_WEIGHTS['zeilenschluss_weg']
        w_rare = {False: TEXTURE_WEIGHTS['zeilenschluss_weg_selten'], True: TEXTURE_WEIGHTS['teilschluss_weg_selten']}
        w_home = RULE_WEIGHTS['schluss_nicht_grundton'] if final is not None else 0.0
        look_ahead, propose = search_option('ENDING_LOOKAHEAD'), search_option('ENDING_PROPOSAL')
        endings, later, watch, steer = {}, {}, {}, {}
        if w_chord or w_route or any(w_rare.values()) or look_ahead or propose:
            from phrase_endings import beats_under, ending_context
            endings = ending_context(sequence, repeats)
            later = beats_under(sequence)
        measure_pos, starts = layout['measure_pos'], layout['phrase_start_steps']
        last_step = len(measure_pos) - 1
        for step, ending in endings.items():
            weights = (w_chord, w_route, *((final, w_home) if step == last_onset else (None, 0.0)),
                       w_rare[ending.closing])
            beats = later.get(step, ())
            if propose:
                # ohne Vorausschau trägt die Suche keinen Klangwechsel unter der Fermate: dann nur ihr erster Schlag
                under = (step,) + beats if look_ahead else (step,)
                for number, beat in enumerate(under):
                    steer.setdefault(beat, []).append(('offen' if number < len(under) - 1 else 'schluss',
                                                       ending, weights))
            if not look_ahead:
                continue
            # das letzte Umgewichten vor der Fermate (das Ende des Schlags davor) und dieser Schlag selbst
            line_start = max(start for start in starts if start <= step)
            before = next((e for e in range(step - 1, line_start - 1, -1) if measure_pos[e + 1] % 4 == 0), None)
            if before is not None:
                watch[before] = ('vor', ending, weights)
                beat = next((b for b in range(before, line_start - 1, -1) if measure_pos[b] % 4 == 0), None)
                if propose and beat is not None:
                    steer.setdefault(beat, []).append(('davor', ending, weights))
            for s in range(step, last_step + 1):
                if s < last_step and measure_pos[s + 1] % 4 != 0:
                    continue
                still_open = any(beat > s for beat in beats)
                watch[s] = ('unter' if still_open else 'fertig', ending, weights)
                if not still_open:
                    break
        if propose and w_home and last_onset not in endings:
            steer.setdefault(last_onset, []).append(('grundton', None, (0.0, 0.0, final, w_home, 0.0)))
        return endings, watch, steer

    @staticmethod
    def _steer_costs(entries, states, sounding, v, decided):
        """Was jede Tonklasse der Stimme v einen Kandidaten an den Merkmalen
        der Zeilenschlüsse voraussichtlich kostet: je Partikel zwölf Werte.

        Der Bass wird als erste Stimme gezogen; über ihm ist noch alles
        offen, und gerechnet wird über die Stellungen, in denen Bach solche
        Klänge setzt (rules.Ending.bass_final und Verwandte). Für die zweite
        Stimme zählt der günstigste Klang, den die dritte noch ergänzen kann,
        für die dritte der Klang selbst (rules.RuleState.ending_price).

        entries:  der Eintrag aus steer (_ending_plan)
        sounding: klingende Tonhöhen je Partikel [S, A, T, B] mit den schon
                  entschiedenen Stimmen der Gruppe (decided); -1: kein Ton"""
        rows, known = [], {}
        for state, pitches in zip(states, sounding):
            # Partikel im selben Zustand kosten dasselbe (nach dem Neuziehen sind viele gleich)
            key = (state.heard, state.heard_before, state.heard_position, state.ending_values is None,
                   state.third_endings > 0, tuple(pitches[u] % 12 if pitches[u] >= 0 else -1 for u in decided))
            row = known.get(key)
            if row is None:
                row = known[key] = [0.0] * 12
                for kind, ending, weights in entries:
                    if kind == 'grundton':
                        if v == 3:
                            for pc in range(12):
                                if pc != weights[2]:
                                    row[pc] += weights[3]
                    elif v == 3:
                        if len(decided) > 1:    # nur als erste Stimme lässt sich der Bass so schätzen
                            continue
                        cost = {'davor': ending.bass_ahead, 'offen': ending.bass_under,
                                'schluss': ending.bass_final}[kind]
                        for pc in range(12):
                            row[pc] += cost(pc, state.heard, state.heard_before, weights)
                    elif 3 in decided and pitches[0] >= 0 and pitches[3] >= 0:
                        bass = pitches[3] % 12
                        mask = 1 << pitches[0] % 12 | 1 << bass
                        other = 3 - v           # die andere Mittelstimme
                        if other in decided:
                            if pitches[other] < 0:
                                continue
                            mask |= 1 << pitches[other] % 12
                            for pc in range(12):
                                row[pc] += state.ending_price(ending, weights, TEXTURE_WEIGHTS,
                                                              beat_sound(mask | 1 << pc, bass), kind)
                        else:
                            for pc in range(12):
                                row[pc] += min(state.ending_price(ending, weights, TEXTURE_WEIGHTS,
                                                                  beat_sound(mask | 1 << pc | 1 << rest, bass), kind)
                                               for rest in range(12))
            rows.append(row)
        return rows

    def _steer_factor(self, rows, now, tb):
        """Faktor je Token [n, V] aus den Kosten je Tonklasse (rows,
        _steer_costs): exp(−RULE_PENALTY_WEIGHT × Kosten), je Partikel auf
        höchstens 1 normiert. Halten zählt wie der Ton, der schon klingt
        (now [n], −1: keiner), eine Pause wie der teuerste Ton."""
        costs = torch.tensor(rows, dtype=torch.float, device=now.device)        # [n, 12]
        worst = costs.max(dim=1, keepdim=True).values
        per_token = torch.where(tb['is_pitch'].unsqueeze(0), costs[:, tb['midi'].clamp(min=0) % 12], worst)
        held = torch.where(now >= 0, costs.gather(1, (now.clamp(min=0) % 12).unsqueeze(1)).squeeze(1),
                           worst.squeeze(1))
        per_token[:, self.underscore_id] = held
        per_token = per_token - per_token.min(dim=1, keepdim=True).values
        return torch.exp(-C.RULE_PENALTY_WEIGHT * per_token).clamp_(min=1e-30)

    @torch.no_grad()
    def sample(self, sequence, n=None, search=True, repeats=None):
        """Erzeugt n Sätze zur Sopranstimme.

        search=False: n unabhängige Rohproben (misst Modell und Sampling).
        search=True:  Partikel-Suche. Die n Kandidaten laufen parallel; am
          Ende jedes Schlags bekommt jeder ein Gewicht
              exp(− RULE_PENALTY_WEIGHT × (neue Regelverstöße + Textur-Merkmale)
                  + CONSENSUS_WEIGHT × log Anteil der Partikel mit demselben Schlag-Akkord
                  − Stil-Abweichung am Phrasenende),
          und sobald die Gewichte ungleich genug sind (RESAMPLE_ESS), werden
          die Partikel proportional dazu neu gezogen. Regel- und
          Textur-Gewichte sind an Bach kalibriert (measure_rule_weights.py):
          Die Raten der fertigen Sätze landen bei Bach und nicht bei null,
          und die Textur-Gewichte gleichen aus, dass jede Auswahl nach Regeln
          Kandidaten mit wenigen Einsätzen bevorzugt.

          An den Zeilenschlüssen wählt die Suche nicht nur aus, was die
          Partikel anbieten (_ending_plan). Mit ENDING_LOOKAHEAD zählt schon
          am Schlag vor der Fermate, was der Schluss von dort aus nach Bachs
          Tabelle voraussichtlich kostet; und solange unter dem Fermatenton
          noch ein Schlag folgt, gilt ein Klang nicht als endgültig (Bach
          setzt die Kadenz manchmal erst unter dem liegenden Schlusston). Mit
          ENDING_PROPOSAL werden die Töne an diesen Stellen aus der
          Verteilung des Modells mal dem Faktor der Schluss-Merkmale gezogen.
          Das Partikelgewicht gleicht den Faktor aus (_pick): Das Ziel der
          Suche bleibt dasselbe, nur bieten die Partikel dann an, was sonst
          keiner gezogen hätte.

        repeats: Wiederholungen der Melodie als Paare (erster Ton, letzter
          Ton); None: wie das Verzeichnis der Choräle sie nennt.

        Returns: (Sätze als 'S A T B ;'-Strings, bester zuerst; Info-dict mit
        'rule_scores', 'texture_scores' (je Satz die Summe Gewicht mal
        Merkmal, wie die Suche sie angerechnet hat) und 'resamplings')."""
        model, tok = self.model, self.tokenizer
        dev = model.device
        layout = analyze_source(sequence)
        steps = layout['step_tokens']
        num_steps = len(steps)
        n = n or max(1, C.GEN_CANDIDATES)
        if num_steps == 0:
            return [''] * n, {}
        tb = self._tables(dev)
        id_to_token = tb['tokens']
        hold_id = self.underscore_id
        order = ['SATB'.index(name) for name in C.VOICE_ORDER[1:]]  # Stimme je Slot
        key, final = rule_key(sequence)

        source_ids = torch.tensor([tok.encode_source(sequence)], device=dev)
        if self._aligned:
            info = None
            if getattr(model, 'align_repeat', False):
                # ein Modell mit ALIGN_REPEAT erfährt, welche Zeilen vor einem Wiederholungszeichen enden
                from data_prep import repeat_marks
                info = torch.tensor([repeat_marks(sequence, repeats)], device=dev)
            alignment = model.source_alignment(source_ids, info)
            encoder_outputs = model.encode(source_ids, alignment=alignment)
            self._alignment = {name: value.expand(n, *value.shape[1:]) for name, value in alignment.items()}
        else:
            encoder_outputs = model.get_encoder()(input_ids=source_ids)
        encoder_outputs.last_hidden_state = encoder_outputs.last_hidden_state.expand(n, -1, -1)
        cache = None

        soprano_id = [tok.convert_tokens_to_ids(t) for t in steps]
        soprano_midi = [token_to_midi(t) for t in steps]
        last_onset = max((i for i, t in enumerate(steps) if t != '_'), default=num_steps - 1)
        endings, watch, steer = (self._ending_plan(sequence, layout, last_onset, final, repeats)
                                 if search else ({}, {}, {}))
        phrase_ends = {b - 1 for b in layout['phrase_start_steps'][1:]} | {num_steps - 1}
        measure_pos = layout['measure_pos']

        style = None
        if search:
            try:
                from style_model import get_style_scorer
                style = get_style_scorer()
                if not style.active:
                    style = None
            except (FileNotFoundError, KeyError):
                style = None  # kein Datensatz / keine Statistik: Stil-Terme aus

        cur = torch.full((n, 4), -1, dtype=torch.long, device=dev)   # klingende Tonhöhen
        chosen = torch.empty((n, num_steps, 3), dtype=torch.long, device=dev)  # A, T, B je Schritt
        pending = torch.full((n, 1), tok.cls_token_id, dtype=torch.long, device=dev)
        states = [RuleState(key, final) for _ in range(n)] if search else None
        rule_total = [0.0] * n                      # Regel-Score je Partikel (ganzes Stück)
        rule_ref = [0.0] * n                        # Stand beim letzten Neuziehen
        texture_total = [0.0] * n                   # gewichtete Textur-Merkmale
        texture_ref = [0.0] * n
        texture_weights = TEXTURE_WEIGHTS if any(TEXTURE_WEIGHTS.values()) else None
        closing_seen = [0.0] * n                    # Malus für den Schlussklang, wie er gerade liegt
        ahead_seen = [0.0] * n                      # Vorausschau auf den Zeilenschluss, die gerade angerechnet ist
        twist = torch.zeros(n, device=dev)          # Ausgleich für gelenkte Vorschläge (log)
        twist_ref = torch.zeros(n, device=dev)
        consensus = torch.zeros(n, device=dev)
        style_seen = [0.0] * n                      # Stil-Abweichung beim letzten Phrasenende
        style_ref = [0.0] * n
        resamplings = 0
        beat_sound = eighth_sound = None            # Klänge des laufenden Schlags (für den Konsens)

        def settle_endings(i):
            """Rechnet Partikel i an, was sein letzter Schritt an den
            Merkmalen der Zeilenschlüsse geändert hat."""
            if texture_weights:
                for name, amount in states[i].amounts:
                    texture_total[i] += texture_weights[name] * amount

        def look_ahead(phase, ending, ending_weights):
            """Vorausschau auf einen Zeilenschluss (_ending_plan, watch):
            ersetzt bei jedem Partikel, was zuletzt vorausgerechnet war.
            Vor der Fermate ist das der erwartete Preis des Schlusses. Unter
            ihr, solange dort noch ein Schlag folgt, die Differenz zwischen
            dem erwarteten Preis und dem, was für den Klang, der gerade liegt,
            schon angerechnet ist (Merkmale und, am Schluss des Chorals, die
            Schlussregeln)."""
            last = ending_weights[2] is not None
            for i, state in enumerate(states):
                if phase == 'fertig':
                    value = 0.0
                elif state.ending_values is None:   # der Schlussklang steht noch aus
                    value = ending.ahead(state.heard, state.heard_before, ending_weights)
                else:
                    stay = state.ending_charge(TEXTURE_WEIGHTS) + (closing_seen[i] if last else 0.0)
                    value = ending.under(stay, state.heard, state.heard_before, ending_weights) - stay
                texture_total[i] += value - ahead_seen[i]
                ahead_seen[i] = value

        def log_weights():
            rules = torch.tensor([a - b + c - d for a, b, c, d in
                                  zip(rule_total, rule_ref, texture_total, texture_ref)], device=dev)
            stil = torch.tensor([a - b for a, b in zip(style_seen, style_ref)], device=dev)
            return consensus - C.RULE_PENALTY_WEIGHT * rules - stil + twist - twist_ref

        def render(i, upto):
            rows = chosen[i, :upto].tolist()
            out = []
            for s_idx, (a, t_, b) in enumerate(rows):
                if layout['bar_before'][s_idx]:
                    out.append('|')
                out.extend((steps[s_idx], id_to_token[a], id_to_token[t_], id_to_token[b], ';'))
            return out

        # Trennzeichen vor jedem Schritt: ';' oder, im Vorschau-Format, der
        # Sopranton LOOKAHEAD_STEPS Sechzehntel weiter (ein Token je Vorschau-Weite)
        if C.LOOKAHEAD_STEPS:
            from data_prep import soprano_preview
            separator_ids = [tok.convert_tokens_to_ids(list(group)) for group in soprano_preview(sequence)]
        else:
            separator_ids = [[self.semicolon_id]] * (num_steps + 1)

        for s in range(num_steps):
            # vorgegebene Tokens füttern: Trennzeichen der vorigen Gruppe, Taktstrich, Sopran
            forced = ([] if s == 0 else separator_ids[s]) \
                + ([self.bar_id] if layout['bar_before'][s] else []) + [soprano_id[s]]
            # Schritt, an dem der Decoder nach jedem dieser Tokens schreibt: Die
            # Gruppe s-1 ist erst mit ihrem letzten Trennzeichen abgeschlossen
            closing = 0 if s == 0 else len(separator_ids[s])
            at_step = [max(0, s - 1)] * closing + [s] * (1 + len(forced) - closing)
            forced = torch.tensor(forced, dtype=torch.long, device=dev).unsqueeze(0).expand(n, -1)
            logits, cache = self._decode(encoder_outputs, torch.cat([pending, forced], dim=1), cache, at_step)

            is_beat = measure_pos[s] % 4 == 0
            is_eighth = measure_pos[s] % 4 == 2

            before = cur.clone()
            if soprano_midi[s] != '_':
                cur[:, 0] = soprano_midi[s] if isinstance(soprano_midi[s], int) else -1
            has_fermata = s in layout['fermata_steps']
            decided = [0]
            for k, v in enumerate(order):
                no_hold = has_fermata and C.FERMATA_FORCE_ONSET
                if s in steer:
                    # ein Schlag an einem Zeilenschluss: Modell mal Faktor der Schluss-Merkmale
                    factor = self._steer_factor(self._steer_costs(steer[s], states, cur.tolist(), v, decided),
                                                before[:, v], tb)
                    token, balance = self._pick(self._proposal(logits, v, before, cur, decided, no_hold, tb),
                                                tb, factor)
                    twist += balance
                else:
                    token = self._draw(logits, v, before, cur, decided, no_hold, tb)
                chosen[:, s, v - 1] = token
                is_hold = token == hold_id
                cur[:, v] = torch.where(is_hold, cur[:, v], tb['midi'][token])
                decided.append(v)
                if k < 2:
                    logits, cache = self._decode(encoder_outputs, token.unsqueeze(1), cache, [s])
                else:
                    pending = token.unsqueeze(1)
            if not search:
                continue

            # ---- Satzregeln dieser Gruppe ----
            for i, (a, t_, b) in enumerate(chosen[:, s].tolist()):
                state = states[i]
                names = state.advance((steps[s], id_to_token[a], id_to_token[t_], id_to_token[b]),
                                      is_beat, has_fermata, s == last_onset, is_eighth, endings.get(s))
                if names:
                    rule_total[i] += group_score(names)
                if texture_weights and state.tex:
                    texture_total[i] += sum(texture_weights[name] for name in state.tex)
                settle_endings(i)
                if s >= last_onset:
                    # Schlussklang: der Malus gilt dem Klang, der gerade liegt, und
                    # wird ersetzt, wenn sich danach noch eine Stimme bewegt
                    closing = states[i].closing_events()
                    malus = group_score(closing) if closing else 0.0
                    rule_total[i] += malus - closing_seen[i]
                    closing_seen[i] = malus

            # ---- Konsens: welcher Akkord steht bei den Partikeln auf diesem Schlag? ----
            use_consensus = C.CONSENSUS_WEIGHT > 0.0 and n > 1
            if use_consensus and is_beat:
                beat_sound, eighth_sound = cur.tolist(), None
            elif use_consensus and measure_pos[s] % 4 == 2 and beat_sound is not None:
                eighth_sound = cur.tolist()

            # ---- am Schlagende: umgewichten und bei Bedarf neu ziehen ----
            if s < num_steps - 1 and measure_pos[s + 1] % 4 != 0:
                continue
            if s in watch:
                look_ahead(*watch[s])
            if use_consensus and beat_sound is not None:
                # Steht auf dem Schlag ein Vorhalt oder Durchgang, zählt der Klang
                # der zweiten Achtel (die Auflösung). Partikel ohne benennbaren
                # Klang bekommen den mittleren Wert: weder Vor- noch Nachteil.
                labels = [chord_label(row) for row in beat_sound]
                if eighth_sound is not None:
                    labels = [label if label is not None else chord_label(row)
                              for label, row in zip(labels, eighth_sound)]
                weights = torch.softmax(log_weights(), dim=0).tolist()
                share = {}
                for label, w in zip(labels, weights):
                    if label is not None:
                        share[label] = share.get(label, 0.0) + w
                if share:
                    known = sum(share.values())
                    logs = {label: math.log(max(w / known, 1e-9)) for label, w in share.items()}
                    neutral = sum(share[label] / known * logs[label] for label in share)
                    consensus += C.CONSENSUS_WEIGHT * torch.tensor(
                        [logs[label] if label is not None else neutral for label in labels], device=dev)
                beat_sound = None
            if style is not None and s in phrase_ends:
                for i in range(n):
                    style_seen[i] = style.penalty(render(i, s + 1), sequence)
            if s == num_steps - 1:
                break
            weights = torch.softmax(log_weights(), dim=0)
            if 1.0 / float((weights ** 2).sum()) < C.RESAMPLE_ESS * n:
                index = systematic_resample(weights)
                picks = index.tolist()
                cache.reorder_cache(index)
                pending, cur, chosen = pending[index], cur[index], chosen[index]
                seen = set()
                new_states = []
                for i in picks:
                    new_states.append(states[i].copy() if i in seen else states[i])
                    seen.add(i)
                states = new_states
                rule_total = [rule_total[i] for i in picks]
                closing_seen = [closing_seen[i] for i in picks]
                ahead_seen = [ahead_seen[i] for i in picks]
                texture_total = [texture_total[i] for i in picks]
                style_seen = [style_seen[i] for i in picks]
                rule_ref, texture_ref, style_ref = rule_total[:], texture_total[:], style_seen[:]
                twist = twist[index]
                twist_ref = twist.clone()
                consensus = torch.zeros(n, device=dev)
                resamplings += 1

        if search:
            for i in range(n):  # der Schlussklang ist in closing_seen schon gezählt
                rest = states[i].finish()
                if rest:
                    rule_total[i] += group_score(rest)
                settle_endings(i)
            ranking = torch.argsort(log_weights(), descending=True).tolist()
        else:
            ranking = list(range(n))
        outputs = [' '.join(render(i, num_steps)) for i in ranking]
        return outputs, {'rule_scores': [rule_total[i] for i in ranking],
                         'texture_scores': [texture_total[i] for i in ranking], 'resamplings': resamplings}

    @torch.no_grad()
    def transform(self, sequence: str, repeats=None) -> str:
        """Harmonisiert eine Sopranstimme und gibt den besten Satz zurück
        ('S A T B ;' je Sechzehntel, Taktstriche '|'). repeats: Wiederholungen
        der Melodie (sample)."""
        n = max(1, C.GEN_CANDIDATES)
        outputs, info = self.sample(sequence, n, search=n > 1, repeats=repeats)
        if n > 1:
            print(f"  Regel-Score {info['rule_scores'][0]:.1f} ({info['resamplings']} Neuziehungen)")
        return outputs[0]


def write_test_outputs(harmonizer, pairs, output_dir=None, presets=None, infos=None, names=None, seed=None,
                       overrides=None):
    """Harmonisiert Choräle und exportiert Bachs Satz und die Fassung(en) des
    ChoraleHarmonizers als MIDI, MusicXML, LilyPond, PDF und MP3.

    pairs:   je Choral (Quelle, Bachs Satz) in der Originaltonart; Bachs Satz
             darf fehlen (None), dann gibt es nur die eigenen Fassungen
    presets: Liste von Stil-Preset-Namen aus style_config.json (z.B.
             ['konservativ', 'kuehn']) — je Choral entsteht eine Fassung pro
             Preset, mit Preset-Suffix im Dateinamen. None/[] = eine Fassung
             ohne Preset.
    infos:   je Choral sein Eintrag im Verzeichnis der Choräle
             (data_prep.chorale_infos) oder None. Mit Eintrag stehen Titel und
             BWV-Nummer in der Ausgabe und über den Noten, der Liedtext unter
             dem Sopran und die Wiederholungszeichen im Notenbild. Der Eintrag
             einer eigenen Melodie (melody_input.melody_entry) hat statt der
             BWV-Nummer eine Zeile 'subtitle' und für den Zufall 'seed_id'.
    names:   je Choral der Anfang der Dateinamen (Standard: 1, 2, 3, ...)
    seed:    None: ein einziger Zufallsstrom läuft durch alle Fassungen; was
             eine Fassung würfelt, hängt dann von allen Fassungen vor ihr ab.
             Mit einer Zahl bekommt jede Fassung ihren eigenen Zufall, aus der
             Zahl, der Riemenschneider-Nummer des Chorals (eigene Melodie:
             'seed_id'; ohne Eintrag: seiner Stelle in pairs) und dem Preset. Sie fällt
             dann gleich aus, egal welche Choräle und Presets sonst verlangt
             sind, und zwei Ausgaben mit verschiedenen Suchgewichten
             unterscheiden sich nur in den Chorälen, in denen die Gewichte
             etwas ändern.
    overrides: was der Aufruf an config.py überschrieben hat (--set). Es
             steht in saetze.json, damit die Ausgabe sagt, wie sie entstand.

    Die Sätze stehen zusätzlich als Token-Folgen in <output_dir>/saetze.json,
    zum Lesen im Sechzehntel-Raster mit Stufen und Regelereignissen:
        python bach_likeness.py show output/saetze.json 1 --out 0
    (1 = Nummer des Beispiels, --out = Position des Presets in der Liste).
    Mit config.EXPORT_ANALYSIS stellt <output_dir>/analyse.txt die Fassungen
    jedes Chorals harmonisch nebeneinander (analysis.py): die Schlüsse der
    Zeilen und die Stufen aller Schläge; die Schlüsse stehen auch in der Ausgabe.
    Returns: die Einträge von saetze.json."""
    import json
    from pathlib import Path

    from data_prep import chorale_label

    print(f"\n{'#' * 80}")
    print("TESTMATERIAL")
    print(f"{'#' * 80}\n")

    output_dir = output_dir or C.OUTPUT_DIR
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    preset_list = list(presets) if presets else [None]
    infos = list(infos) if infos else [None] * len(pairs)
    names = list(names) if names else [str(i) for i in range(1, len(pairs) + 1)]
    written, analysis = [], []

    def export(src, setting, name, info, by):
        """Schreibt eine Fassung; ein Fehler beim Notensatz hält den Lauf nicht auf."""
        heading = {'title': info['title'], 'composer': f'Satz: {by}', 'text': info.get('text'),
                   'subtitle': f"BWV {info['bwv']}" if 'bwv' in info else info.get('subtitle'),
                   'repeats': info.get('repeats')} if info else {}
        try:
            export_chorale(src, lower_voices(setting), f'{output_dir}/{name}', **heading)
        except Exception as e:
            print(e)

    def analyse(src, versions, name, label, info):
        """Stellt die Fassungen eines Chorals harmonisch nebeneinander: die
        Schlüsse der Zeilen in die Ausgabe, alles nach analyse.txt."""
        try:
            text = info.get('text') if info else None
            print('\n'.join(compare_versions(src, versions, text, degrees=False)))
            analysis.extend([f"{name}  {label or ' '.join(src.split()[:2])}", '',
                             *compare_versions(src, versions, text), '', ''])
        except Exception as e:
            print(e)

    for i, ((src, tgt), info, name) in enumerate(zip(pairs, infos, names), 1):
        label = chorale_label(info)
        print(f"─── BEISPIEL {name}{': ' + label if label else ''} ───")
        print(f"Input:          {src}")
        if tgt is not None:
            export(src, tgt, f'{name}-Bach', info, 'Johann Sebastian Bach')

        outs, files = [], [f'{name}-Bach'] if tgt is not None else []
        for preset in preset_list:
            suffix = ''
            if preset is not None:
                from style_model import set_preset
                set_preset(preset)
                suffix = '-' + preset
                print(f"  [Preset: {preset}]")
            if seed is not None:
                number = info.get('riemenschneider', info.get('seed_id', i)) if info else i
                reseed(setting_seed(seed, number, preset_number(preset)))
            new_output = harmonizer.transform(src, info.get('repeats') if info else None)
            outs.append(new_output)
            export(src, new_output, f'{name}-ChoraleHarmonizer{suffix}', info,
                   'ChoraleHarmonizer' + (f' ({preset})' if preset else ''))
            files.append(f'{name}-ChoraleHarmonizer{suffix}')
        if C.EXPORT_ANALYSIS:
            versions = [('Bach', tgt)] if tgt is not None else []
            analyse(src, versions + [(preset or 'ChoraleHarmonizer', out) for preset, out in zip(preset_list, outs)],
                    name, label, info)
        entry = {'index': i, 'name': name, 'src': src, 'bach': tgt, 'outs': outs, 'files': files}
        if info:
            # Was eine eigene Melodie mitbringt, steht in keinem Verzeichnis: Es kommt mit in die Datei.
            keys = ('title', 'bwv', 'riemenschneider') if 'bwv' in info else ('title', 'subtitle', 'text', 'repeats')
            entry.update({key: info[key] for key in keys if key in info})
        written.append(entry)
        print()

    with open(Path(output_dir) / 'saetze.json', 'w', encoding='utf-8') as f:
        json.dump({'meta': {'model_dir': C.MODEL_DIR, 'data_file': C.RAW_DATA_FILE, 'presets': preset_list,
                            'seed': seed, 'overrides': overrides or {}},
                   'chorales': written}, f, ensure_ascii=False, indent=1)

    if analysis:
        from analysis import LEGEND
        head = [f'Harmonische Analyse der Sätze in diesem Verzeichnis (Modell {C.MODEL_DIR})', '', *LEGEND, '', '']
        (Path(output_dir) / 'analyse.txt').write_text('\n'.join(head + analysis).rstrip('\n') + '\n', encoding='utf-8')

    print(f"ÜBERSICHT (Dateien in {output_dir}/, je Fassung .mid, .mxl"
          + (', .ly' if C.EXPORT_LILYPOND or C.EXPORT_PDF else '') + (', .pdf' if C.EXPORT_PDF else '')
          + (', .mp3' if C.EXPORT_MP3 and musescore_binary() else '') + ")")
    for entry in written:
        label = f"{entry['title']} (BWV {entry['bwv']}, Riemenschneider {entry['riemenschneider']})" \
            if 'bwv' in entry else entry['title'] if 'title' in entry else ' '.join(entry['src'].split()[:2])
        print(f"  {entry['name']:<5} {label}")
        print(f"        {', '.join(entry['files'])}")
    if analysis:
        print(f"  Harmonische Analyse aller Fassungen: {output_dir}/analyse.txt")
    return written
