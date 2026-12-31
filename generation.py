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
import time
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
from particle_search import Search  # noqa: E402
from rules import RULE_WEIGHTS, TEXTURE_WEIGHTS, WISHED_ROUTE, beat_sound, search_option  # noqa: E402
from ties import bach_with_ties, tie_over  # noqa: E402
from token_format import source_steps, token_to_midi  # noqa: E402


# ====== ZUFALL ======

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

        self.warm = False       # Hat es schon einen Satz geschrieben? Der erste dauert einige Sekunden länger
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

    def _encode(self, sequence, n, repeats=None):
        """Liest die Quelle und stellt sie für n Kandidaten bereit. Returns:
        Encoder-Ausgabe; bei Modellen mit der Stellung in Takt und Zeile steht
        ihre Zuordnung danach in self._alignment."""
        model = self.model
        source_ids = torch.tensor([self.tokenizer.encode_source(sequence)], device=model.device)
        if self._aligned:
            info = None
            if getattr(model, 'align_repeat', False):
                # ein Modell mit ALIGN_REPEAT erfährt, welche Zeilen vor einem Wiederholungszeichen enden
                from data_prep import repeat_marks
                info = torch.tensor([repeat_marks(sequence, repeats)], device=model.device)
            alignment = model.source_alignment(source_ids, info)
            encoder_outputs = model.encode(source_ids, alignment=alignment)
            self._alignment = {name: value.expand(n, *value.shape[1:]) for name, value in alignment.items()}
        else:
            encoder_outputs = model.get_encoder()(input_ids=source_ids)
        encoder_outputs.last_hidden_state = encoder_outputs.last_hidden_state.expand(n, -1, -1)
        return encoder_outputs

    def _separator_ids(self, sequence, num_steps):
        """Trennzeichen vor jedem Schritt: ';' oder, im Vorschau-Format, der
        Sopranton LOOKAHEAD_STEPS Sechzehntel weiter (ein Token je Vorschau-Weite)."""
        if C.LOOKAHEAD_STEPS:
            from data_prep import soprano_preview
            return [self.tokenizer.convert_tokens_to_ids(list(group)) for group in soprano_preview(sequence)]
        return [[self.semicolon_id]] * (num_steps + 1)

    def _decode(self, encoder_outputs, tokens, cache, steps=None, every=False):
        """Ein Decoder-Schritt mit KV-Cache; tokens [n, k] sind die k neuen
        Tokens; n darf kleiner sein als bei _encode (ein Anfang, den alle
        Kandidaten teilen). steps: je neuem Token der Sechzehntel-Schritt, an
        dem der Decoder danach schreibt (nur für Modelle mit der Stellung in
        Takt und Zeile, aligned_model.py).
        Returns (Logits für das nächste Token [n, V], mit every für das
        Token nach jedem der k [n, k, V]; Cache)."""
        n, extra = tokens.size(0), {}
        if n < encoder_outputs.last_hidden_state.size(0):
            encoder_outputs = type(encoder_outputs)(last_hidden_state=encoder_outputs.last_hidden_state[:n])
        if self._aligned:
            query = torch.tensor(steps, dtype=torch.long, device=tokens.device)
            extra['alignment'] = {**{name: value[:n] for name, value in self._alignment.items()},
                                  'query_steps': query.unsqueeze(0).expand(n, -1)}
        out = self.model(encoder_outputs=encoder_outputs, decoder_input_ids=tokens,
                         use_cache=True, **{self._cache_kwarg: cache}, **extra)
        return (out.logits if every else out.logits[:, -1]).float(), getattr(out, self._cache_kwarg)

    def _draw(self, logits, v, before, cur, decided, no_hold, tb):
        """Zieht für alle Partikel das Token der Stimme v (1 = Alt, 2 = Tenor,
        3 = Bass) in der aktuellen Gruppe: aus der Verteilung des Modells
        (_proposal), Rhythmus und Tonhöhe getrennt (_pick).

        before/cur: klingende Tonhöhen [n, 4] vor der Gruppe bzw. mit den
        schon entschiedenen Stimmen (decided) der Gruppe.

        Returns: Token [n]."""
        return self._pick(self._proposal(logits, v, before, cur, decided, no_hold, tb), tb)

    def _proposal(self, logits, v, before, cur, decided, no_hold, tb, wished=False):
        """Verteilung des Modells über die Tokens der Stimme v [n, V]: auf
        die erlaubten Tokens der Stimme beschränkt, ohne den Boden des
        Label-Smoothings und mit den Strafen für Tokens, die sofort einen
        Satzfehler ergäben.

        wished: Hier ist ein Schlussklang vorgegeben. Dann behält jeder Ton,
        den der Boden wegnähme, ein Hundertstel seiner Wahrscheinlichkeit:
        Er kommt nur zum Zug, wenn kein anderer in den Klang passt."""
        midi_row = tb['midi'].unsqueeze(0)          # [1, V], -1 = kein Ton
        pitch_row = tb['is_pitch'].unsqueeze(0)
        pv = before[:, v]
        pv_col = pv.unsqueeze(1)
        has_prev = pv >= 0

        p = torch.softmax(logits, dim=-1)
        if C.SAMPLING_FLOOR > 0.0:
            # Boden des Label-Smoothings abziehen (siehe config.SAMPLING_FLOOR)
            clear = (p - C.SAMPLING_FLOOR).clamp_(min=0.0)
            p = torch.maximum(clear, 0.01 * p) if wished else clear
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
    def _ending_plan(sequence, layout, last_onset, final, repeats, closes=None):
        """Was die Suche an den Zeilenschlüssen dieser Melodie tut.

        Returns (endings, watch, steer):
          endings: {Schritt des Fermatentons: rules.Ending mit Bachs Tabelle};
                   leer, solange die Merkmale zeilenschluss_stufe,
                   zeilenschluss_weg, zeilenschluss_weg_selten,
                   teilschluss_weg_selten und zeilenschluss_septakkord kein
                   Gewicht haben und weder ENDING_LOOKAHEAD noch
                   ENDING_PROPOSAL gesetzt ist, noch ein Schlussklang
                   vorgegeben (closes, wie bei phrase_endings.ending_context)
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
        übrigen (zeilenschluss_weg_selten).

        In einer Zeile mit vorgegebenem Schlussklang schaut die Suche immer
        voraus und lenkt immer. Dass sie ihn trifft, wiegt dort 1 (Ending
        nennt die Kosten), und der Weg WISHED_ROUTE: Das Modell weiß nichts
        von der Vorgabe, also sagt Bachs Tabelle, von wo aus er dorthin geht."""
        w_chord, w_route = TEXTURE_WEIGHTS['zeilenschluss_stufe'], TEXTURE_WEIGHTS['zeilenschluss_weg']
        w_rare = {False: TEXTURE_WEIGHTS['zeilenschluss_weg_selten'], True: TEXTURE_WEIGHTS['teilschluss_weg_selten']}
        w_home = RULE_WEIGHTS['schluss_nicht_grundton'] if final is not None else 0.0
        look_ahead, propose = search_option('ENDING_LOOKAHEAD'), search_option('ENDING_PROPOSAL')
        endings, later, watch, steer = {}, {}, {}, {}
        if (w_chord or w_route or any(w_rare.values()) or TEXTURE_WEIGHTS['zeilenschluss_septakkord']
                or look_ahead or propose or closes):
            from phrase_endings import beats_under, ending_context
            endings = ending_context(sequence, repeats, closes=closes)
            later = beats_under(sequence)
        measure_pos, starts = layout['measure_pos'], layout['phrase_start_steps']
        last_step = len(measure_pos) - 1
        for step, ending in endings.items():
            wished = ending.wish is not None
            ahead, steered = look_ahead or wished, propose or wished
            weights = (*((1.0, WISHED_ROUTE) if wished else (w_chord, w_route)),
                       *((ending.final(final), w_home) if step == last_onset else (None, 0.0)), w_rare[ending.closing])
            beats = later.get(step, ())
            if steered:
                # ohne Vorausschau trägt die Suche keinen Klangwechsel unter der Fermate: dann nur ihr erster Schlag
                under = (step,) + beats if ahead else (step,)
                for number, beat in enumerate(under):
                    steer.setdefault(beat, []).append(('offen' if number < len(under) - 1 else 'schluss',
                                                       ending, weights))
            if not ahead:
                continue
            # das letzte Umgewichten vor der Fermate (das Ende des Schlags davor) und dieser Schlag selbst
            line_start = max(start for start in starts if start <= step)
            before = next((e for e in range(step - 1, line_start - 1, -1) if measure_pos[e + 1] % 4 == 0), None)
            if before is not None:
                watch[before] = ('vor', ending, weights)
                beat = next((b for b in range(before, line_start - 1, -1) if measure_pos[b] % 4 == 0), None)
                if steered and beat is not None:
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
        für die dritte der Klang selbst (rules.RuleState.ending_price). Ist
        der Klang gewählt, zählt für jede Stimme nur, ob ihr Ton
        hineinpasst (rules.Ending.tone_price).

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
                    if ending is not None and ending.wish is not None and kind != 'davor':
                        others = {pitches[u] % 12 for u in decided if pitches[u] >= 0}
                        for pc in range(12):
                            row[pc] += ending.tone_price(pc, others, 3 - len(decided), bass=v == 3)
                    elif kind == 'grundton':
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
    def sample(self, sequence, n=None, search=True, repeats=None, closes=None, keep=None):
        """Erzeugt n Sätze zur Sopranstimme.

        search=False: n unabhängige Rohproben (misst Modell und Sampling).
        search=True:  Partikel-Suche. Die n Kandidaten laufen parallel; am
          Ende jedes Schlags bekommt jeder ein Gewicht
              exp(− RULE_PENALTY_WEIGHT × (neue Regelverstöße + Textur-Merkmale)
                  + CONSENSUS_WEIGHT × log Anteil der Partikel mit demselben Schlag-Akkord
                  + ANALYSIS_WEIGHT × log Anteil, den die Analyse der Melodie diesem Akkord gibt
                    (nur mit ANALYSIS_DECIDES)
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
        closes: vorgegebene Schlussklänge [(Zeile ab 0, Tonklasse des
          Grundtons, Terz 'M' | 'm'), ...] oder None; nur mit search.
        keep: (stehender Satz, Beginn, Ende): Geschrieben werden nur die
          Schritte von Beginn bis vor Ende, das sind ganze Schläge. Der Satz
          davor und dahinter steht fest: je Schritt [Alt, Tenor, Bass] als
          Token-Ids. Zum Gewicht kommt dann, wie wahrscheinlich das Modell
          seine nächsten REST_STEPS Schritte nach dem neuen Stück noch
          findet, und was die Regeln bis zum Schluss dazu sagen. Jeder Satz
          kommt nur einmal zurück.

        Returns: (Sätze als 'S A T B ;'-Strings, bester zuerst; Info-dict mit
        'rule_scores', 'texture_scores' (je Satz die Summe Gewicht mal
        Merkmal, wie die Suche sie angerechnet hat) und 'resamplings')."""
        n = n or max(1, C.GEN_CANDIDATES)
        if not source_steps(sequence):
            return [''] * n, {}
        particles = Search(self, sequence, n, search, repeats, closes)
        rows, start, stop = keep or (None, 0, particles.length)
        if keep:
            particles.adopt(rows, start)
        for s in range(start, stop):
            particles.write(s)
            if search:
                particles.account(s)
                if s + 1 == stop or s + 1 in particles.beats:
                    particles.weigh(s)
                    if s + 1 < stop:
                        particles.resample()
        if keep:
            particles.follow(rows, stop)
        return particles.results()

    @torch.no_grad()
    def transform(self, sequence: str, repeats=None, closes=None) -> str:
        """Harmonisiert eine Sopranstimme und gibt den besten Satz zurück
        ('S A T B ;' je Sechzehntel, Taktstriche '|'), nachgebessert, wo er
        gegen eine der Regeln in config.REVISION_RULES verstößt (revision.py).
        repeats: Wiederholungen der Melodie; closes: vorgegebene
        Schlussklänge (beides wie bei sample)."""
        n = max(1, C.GEN_CANDIDATES)
        outputs, info = self.sample(sequence, n, search=n > 1 or bool(closes), repeats=repeats, closes=closes)
        self.warm = True
        if n == 1:
            return outputs[0]
        from revision import revise
        best, report = revise(self, sequence, outputs[0], repeats=repeats, closes=closes)
        mended = sum(result is not None for *_, result in report)
        print(f"  Regel-Score {info['rule_scores'][0]:.1f} ({info['resamplings']} Neuziehungen"
              f"{f', {mended} von {len(report)} Stellen nachgebessert' if report else ''})")
        return best


def load_harmonizer(model_dir, overrides=None):
    """Ein fertiges Modell mit seinem Format (data_prep.load_model_format) -> (ChoraleHarmonizer, Datensatz).
    overrides: Werte für config.py, die dem vorgehen, was das Modell mitbringt."""
    from aligned_model import load_model
    from data_prep import build_voice_token_sets, load_model_format, load_raw_dataset
    from music_tokenizer import MusicTokenizer
    load_model_format(model_dir)
    for key, value in (overrides or {}).items():
        setattr(C, key, value)
    raw = load_raw_dataset()
    tokenizer = MusicTokenizer()
    tokenizer.build_vocab(raw)
    model = load_model(model_dir)
    model.to('cuda' if torch.cuda.is_available() else 'cpu').eval()
    return ChoraleHarmonizer(model, tokenizer, build_voice_token_sets(raw, tokenizer)), raw


def write_test_outputs(harmonizer, pairs, output_dir=None, presets=None, infos=None, names=None, seed=None,
                       overrides=None, begun=None):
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
             BWV-Nummer eine Zeile 'subtitle', für den Zufall 'seed_id' und
             unter 'closes' die gewählten Schlussklänge.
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
    begun:   time.perf_counter() vom Beginn des Programms

    Zuletzt bindet das Programm Töne über den Taktstrich, wie Bach es in der
    Choralsammlung tut (ties.py, config.TIES_LIKE_BWV); Bachs Satz bekommt seine
    eigenen Bindungen.

    Die Sätze stehen zusätzlich als Token-Folgen in <output_dir>/saetze.json,
    zum Lesen im Sechzehntel-Raster mit Stufen und Regelereignissen:
        python bach_likeness.py show output/saetze.json 1 --out 0
    (1 = Nummer des Beispiels, --out = Position des Presets in der Liste).
    Mit config.EXPORT_ANALYSIS stellt <output_dir>/analyse.txt die Fassungen
    jedes Chorals harmonisch nebeneinander (analysis.py): die Schlüsse der
    Zeilen und die Stufen aller Schläge; die Schlüsse stehen auch in der Ausgabe.
    Wie lange alles gedauert hat, steht in <output_dir>/zeiten.json, für sich,
    damit derselbe Aufruf dieselbe saetze.json gibt: {'start': Sekunden bis zum
    ersten Choral, 'warm': Hat das geladene Modell schon vorher gesetzt?,
    'chorales': {Name: je Fassung [Satz, Noten und Klang]}}.
    Returns: die Einträge von saetze.json."""
    import json
    from pathlib import Path

    from data_prep import chorale_label
    from run_files import (analysis_rows, export_setting, exported_kinds, version_stem, write_analysis, write_settings)

    print(f"\n{'#' * 80}")
    print("TESTMATERIAL")
    print(f"{'#' * 80}\n")

    output_dir = output_dir or C.OUTPUT_DIR
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    preset_list = list(presets) if presets else [None]
    infos = list(infos) if infos else [None] * len(pairs)
    names = list(names) if names else [str(i) for i in range(1, len(pairs) + 1)]
    written, analysis = [], []
    ready = time.perf_counter()
    times = {'start': round(ready - (begun or ready), 2), 'warm': getattr(harmonizer, 'warm', False),
             'chorales': {name: [] for name in names}}

    for i, ((src, tgt), info, name) in enumerate(zip(pairs, infos, names), 1):
        label = chorale_label(info)
        print(f"─── BEISPIEL {name}{': ' + label if label else ''} ───")
        print(f"Input:          {src}")
        if tgt is not None:
            tgt = bach_with_ties(tgt) if C.TIES_LIKE_BWV else tgt
            export_setting(src, tgt, f"{output_dir}/{version_stem(name, 'Bach')}", info, 'Johann Sebastian Bach')

        outs, files = [], [version_stem(name, 'Bach')] if tgt is not None else []
        for preset in preset_list:
            if preset is not None:
                from style_model import set_preset
                set_preset(preset)
                print(f"  [Preset: {preset}]")
            if seed is not None:
                number = info.get('riemenschneider', info.get('seed_id', i)) if info else i
                reseed(setting_seed(seed, number, preset_number(preset)))
            before = time.perf_counter()
            repeats, closes = (info.get('repeats'), info.get('closes')) if info else (None, None)
            new_output = tie_over(src, harmonizer.transform(src, repeats, closes), repeats)
            found = time.perf_counter()
            outs.append(new_output)
            files.append(version_stem(name, preset))
            export_setting(src, new_output, f'{output_dir}/{files[-1]}', info,
                           'ChoraleHarmonizer' + (f' ({preset})' if preset else ''))
            times['chorales'][name].append([round(found - before, 2), round(time.perf_counter() - found, 2)])
        if C.EXPORT_ANALYSIS:
            versions = [('Bach', tgt)] if tgt is not None else []
            versions += [(preset or 'ChoraleHarmonizer', out) for preset, out in zip(preset_list, outs)]
            closes, rows = analysis_rows(src, versions, info.get('text') if info else None)
            print('\n'.join(closes))
            analysis.append((f"{name}  {label or ' '.join(src.split()[:2])}", rows))
        entry = {'index': i, 'name': name, 'src': src, 'bach': tgt, 'outs': outs, 'files': files}
        if info:
            # Was eine eigene Melodie mitbringt, steht in keinem Verzeichnis: Es kommt mit in die Datei.
            keys = ('title', 'bwv', 'riemenschneider') if 'bwv' in info \
                else ('title', 'subtitle', 'text', 'repeats', 'closes')
            entry.update({key: info[key] for key in keys if key in info})
        written.append(entry)
        print()

    write_settings(output_dir, {'model_dir': C.MODEL_DIR, 'data_file': C.RAW_DATA_FILE, 'presets': preset_list,
                                'seed': seed, 'overrides': overrides or {}}, written)
    (Path(output_dir) / 'zeiten.json').write_text(json.dumps(times, ensure_ascii=False), encoding='utf-8')
    if analysis:
        write_analysis(output_dir, analysis, C.MODEL_DIR)

    print(f"ÜBERSICHT (Dateien in {output_dir}/, je Fassung {exported_kinds()})")
    for entry in written:
        label = f"{entry['title']} (BWV {entry['bwv']}, Riemenschneider {entry['riemenschneider']})" \
            if 'bwv' in entry else entry['title'] if 'title' in entry else ' '.join(entry['src'].split()[:2])
        print(f"  {entry['name']:<5} {label}")
        print(f"        {', '.join(entry['files'])}")
    if analysis:
        print(f"  Harmonische Analyse aller Fassungen: {output_dir}/analyse.txt")
    setting, export = (sum(pair[part] for own in times['chorales'].values() for pair in own) for part in (0, 1))
    print(f"  Gebraucht: {times['start']:.0f} s bis zum ersten Choral, {setting:.0f} s für die Sätze, "
          f"{export:.0f} s für ihre Noten und Klänge")
    return written
