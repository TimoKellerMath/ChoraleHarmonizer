"""T5, das weiß, wo im Takt und in der Zeile es gerade schreibt.

T5 kennt Positionen nur als Abstände innerhalb EINER Folge (relative
Attention im Encoder und im Decoder). Wo im Takt ein Schritt steht und wie
weit es bis zur nächsten Fermate ist, muss das Modell aus diesen Abständen
erschließen, und jenseits weniger Tokens löst T5 sie nur grob auf. Gemessen:
Am weitesten von Bach entfernt sind die Sätze zwei bis vier Schläge vor der
Fermate.

Beide Folgen laufen im selben Sechzehntel-Raster: Jedes Token der Quelle
belegt einen Schritt der Melodie, jede Gruppe des Ziels gehört zu einem
Schritt. Darauf baut der Zusatz:

  config.ALIGN_METRIC
      Die Stellung im Takt und in der Zeile als gelernte Einbettung: wie
      viele Sechzehntel seit dem letzten Taktstrich vergangen sind und wie
      viele bis zum nächsten bleiben, ebenso seit der letzten und bis zur
      nächsten Fermate. Addiert auf die Eingabe des Encoders (je Melodieton)
      und des Decoders (je Position die Stelle, an der er schreibt).

  config.ALIGN_REPEAT
      Was zur Melodie gehört und nicht in der Quelle steht: ob die Zeile,
      in der ein Sechzehntel liegt, vor einem Wiederholungszeichen endet
      (token_format.REPEAT_AHEAD), nicht (REPEAT_NONE) oder ob das nicht
      bekannt ist (REPEAT_UNKNOWN). Die Angabe kommt je Schritt der Melodie
      als eigene Eingabe (melody_info) und liegt wie die Stellung im Takt
      als gelernte Einbettung auf den Eingaben von Encoder und Decoder. Sie
      verlängert keine Folge und ändert das Vokabular nicht.

Welche Tokens einen Schritt belegen und welche eine Gruppe abschließen,
steht als Tabelle im Modell (configure_alignment); gespeichert und geladen
wird alles mit dem Modell. load_model wählt die Klasse nach config.json.

Drei weitere Zusätze auf derselben Grundlage sind gemessen und nicht
enthalten: ein gelernter Bias der
Kreuz-Attention nach dem Abstand zwischen Melodiestelle und Decoder-Schritt
(ALIGN_CROSS_ATTENTION: in keiner Zahl vom Modell ohne ihn zu unterscheiden),
der Encoder-Zustand der Melodiestelle auf der Decoder-Eingabe (ALIGN_CONTEXT)
und der klingende Ton jeder Stimme samt seinem Alter (ALIGN_STATE). Die
beiden letzten sagen Bachs Noten besser vorher, ihre eigenen Sätze liegen
aber nicht näher an Bach, mit ALIGN_STATE sogar weiter weg. Geholfen hat nur,
was dem Modell mehr über die Melodie sagt (Vorschau, Stellung in Takt und
Zeile), nicht, was ihm den eigenen bisherigen Satz genauer zeigt.
"""

import json
from pathlib import Path

import torch
from torch import nn
from transformers import T5ForConditionalGeneration

from token_format import INFO_VALUES

# Klassen der Quell-Tokens (Tabelle source_token_class)
GLOBAL, STEP, BAR, END = 0, 1, 2, 3

# Stellung im Takt: Sechzehntel seit dem Taktstrich bzw. bis zum nächsten, je
# 0..METRIC_STEPS-1 (ein 3/2-Takt hat 24); Eintrag METRIC_STEPS: kein Melodieton.
# Stellung in der Zeile: ebenso seit der letzten bzw. bis zur nächsten Fermate,
# 0..PHRASE_STEPS-1 (vier Takte; weiter weg oder keine mehr: letzter Eintrag davor)
METRIC_STEPS = 32
PHRASE_STEPS = 64
METRIC_TABLES = (('key_since_bar', METRIC_STEPS), ('key_until_bar', METRIC_STEPS),
                 ('key_since_fermata', PHRASE_STEPS), ('key_until_fermata', PHRASE_STEPS))

# Nicht enthaltene Zusätze (siehe Modul-Docstring): ihre Schlüssel in der config.json eines Modells
REMOVED_FLAGS = ('align_cross_attention', 'align_context', 'align_state')


class AlignedT5(T5ForConditionalGeneration):
    """T5ForConditionalGeneration mit der Stellung in Takt und Zeile und, auf
    Wunsch, dem Wiederholungszeichen (siehe Modul-Docstring)."""

    # 'target_note' ist eine Tabelle des nicht enthaltenen Zusatzes ALIGN_STATE; steht sie
    # in einer Gewichtsdatei, wird sie beim Laden überlesen
    _keys_to_ignore_on_load_unexpected = (list(T5ForConditionalGeneration._keys_to_ignore_on_load_unexpected or [])
                                          + [r'target_note'])

    def __init__(self, config):
        super().__init__(config)
        self.align_metric = bool(getattr(config, 'align_metric', False))
        # Der Zusatz beginnt bei null: Ein neues Modell rechnet anfangs exakt wie
        # das gewöhnliche T5 mit demselben Seed und lernt den Bezug von dort aus.
        # (Die Initialisierung von transformers erreicht nachträglich eingehängte
        # Module nicht richtig: Sie blieben bei Streuung 1 statt 0,06, und das
        # Modell lernte damit gar nicht.)
        if self.align_metric:
            # je Größe in METRIC_TABLES eine Tabelle für den Encoder und eine für den Decoder
            self.metric_encoder = nn.ModuleList(nn.Embedding(size + 1, config.d_model) for _, size in METRIC_TABLES)
            self.metric_decoder = nn.ModuleList(nn.Embedding(size + 1, config.d_model) for _, size in METRIC_TABLES)
            for table in list(self.metric_encoder) + list(self.metric_decoder):
                nn.init.zeros_(table.weight)
        # eigene Tabellen und nicht weitere in METRIC_TABLES: Modelle ohne den Zusatz behalten ihre Gewichtsdatei
        self.align_repeat = self.align_metric and bool(getattr(config, 'align_repeat', False))
        if self.align_repeat:
            self.info_encoder = nn.Embedding(INFO_VALUES, config.d_model)
            self.info_decoder = nn.Embedding(INFO_VALUES, config.d_model)
            nn.init.zeros_(self.info_encoder.weight)
            nn.init.zeros_(self.info_decoder.weight)
        self.register_buffer('source_token_class', torch.zeros(config.vocab_size, dtype=torch.long))
        self.register_buffer('source_fermata', torch.zeros(config.vocab_size, dtype=torch.bool))
        self.register_buffer('target_separator', torch.zeros(config.vocab_size, dtype=torch.bool))

    # ---- Zuordnung ----

    def source_alignment(self, input_ids, melody_info=None):
        """Aus den Quell-IDs [B, k]: wo die Schritt-Tokens der Melodie stehen
        und wo jeder von ihnen im Takt und in der Zeile steht.

        melody_info [B, s]: mit ALIGN_REPEAT das Wissen über die Melodie je
        Sechzehntel-Schritt (REPEAT_...; kürzere Melodien mit REPEAT_UNKNOWN
        aufgefüllt). None: nichts bekannt."""
        klass = self.source_token_class[input_ids]
        is_step = klass == STEP
        count = is_step.long().cumsum(1)
        # Stellung im Takt: Schritte seit dem letzten Taktstrich (bzw. dem Anfang)
        # und bis zum nächsten (bzw. dem Ende), je Schritt-Token
        # (fest und nicht aus der Länge des Stapels: "keine Grenze mehr" muss für
        # dieselbe Melodie bei jeder Auffüllung denselben Wert geben)
        far = torch.full_like(count, 1 << 30)
        boundary = (klass == BAR) | (klass == END)
        since = (count - 1) - torch.where(boundary, count, torch.zeros_like(count)).cummax(1).values
        until = torch.where(boundary, count, far).flip(1).cummin(1).values.flip(1) - count
        # Stellung in der Zeile: Schritte seit dem Einsatz des letzten Fermatentons
        # (am Anfang: seit dem Beginn) und bis zum nächsten (0: der Fermatenton selbst)
        fermata = is_step & self.source_fermata[input_ids]
        index = count - 1
        since_fermata = index - torch.where(fermata, index, torch.full_like(count, -1)).cummax(1).values
        until_fermata = torch.where(fermata, index, far).flip(1).cummin(1).values.flip(1) - index

        def metric(value, size):
            return torch.where(is_step, value.clamp(0, size - 1), torch.full_like(count, size))

        alignment = {
            # Encoder-Position je Schritt: die Positionen der Schritt-Tokens, nach vorn sortiert
            'step_positions': torch.argsort((~is_step).long(), dim=1, stable=True),
            'num_steps': count[:, -1],
            'key_since_bar': metric(since, METRIC_STEPS),
            'key_until_bar': metric(until, METRIC_STEPS),
            'key_since_fermata': metric(since_fermata, PHRASE_STEPS),
            'key_until_fermata': metric(until_fermata, PHRASE_STEPS),
        }
        if self.align_repeat:
            info = torch.zeros_like(count)
            if melody_info is not None and melody_info.size(1):
                known = melody_info.to(count.device).gather(1, index.clamp(0, melody_info.size(1) - 1))
                # Schritte hinter dem Ende der Angabe (eine kürzere Melodie im Stapel): nichts bekannt
                info = torch.where(is_step & (index < melody_info.size(1)), known, info)
            alignment['key_info'] = info
        return alignment

    def encode(self, input_ids, attention_mask=None, alignment=None):
        """Encoder-Durchgang; mit ALIGN_METRIC liegt auf jedem Melodieton seine
        Stellung im Takt und in der Zeile. Beim Erzeugen statt get_encoder()
        aufrufen."""
        if not self.align_metric:
            return self.encoder(input_ids=input_ids, attention_mask=attention_mask)
        alignment = alignment or self.source_alignment(input_ids)
        embeds = self.shared(input_ids)
        for table, (name, _) in zip(self.metric_encoder, METRIC_TABLES):
            embeds = embeds + table(alignment[name])
        if self.align_repeat:
            embeds = embeds + self.info_encoder(alignment['key_info'])
        return self.encoder(inputs_embeds=embeds, attention_mask=attention_mask)

    def decoder_alignment(self, decoder_input_ids):
        """Schritt, an dem jede Decoder-Position schreibt: so viele Gruppen
        sind bis einschließlich ihres Eingabe-Tokens abgeschlossen."""
        closed = self.target_separator[decoder_input_ids].long().cumsum(1)
        return closed // max(1, int(getattr(self.config, 'align_separators_per_step', 1)))

    def forward(self, input_ids=None, attention_mask=None, decoder_input_ids=None, decoder_attention_mask=None,
                encoder_outputs=None, cache=None, inputs_embeds=None, decoder_inputs_embeds=None, labels=None,
                use_cache=None, alignment=None, melody_info=None, **kwargs):
        """Wie T5. alignment: nur für Aufrufe mit Cache (Erzeugen), bei denen
        decoder_input_ids nur die neuen Tokens enthält: das dict von
        source_alignment, ergänzt um 'query_steps' [B, q] für diese Tokens.
        Ohne alignment wird alles aus input_ids und der ganzen
        Decoder-Eingabe berechnet (Training, Teacher-Forcing); melody_info
        ist dann das Wissen über die Melodie (source_alignment)."""
        if decoder_input_ids is None and decoder_inputs_embeds is None and labels is not None:
            decoder_input_ids = self._shift_right(labels)
        if self.align_metric:
            if alignment is None:
                if input_ids is None or decoder_input_ids is None:
                    raise ValueError("AlignedT5 braucht entweder input_ids und decoder_input_ids (ganze Folgen) "
                                     "oder die Zuordnung 'alignment' für die neuen Tokens.")
                alignment = self.source_alignment(input_ids, melody_info)
                alignment['query_steps'] = self.decoder_alignment(decoder_input_ids)
            if encoder_outputs is None:
                encoder_outputs = self.encode(input_ids, attention_mask, alignment)
            # Encoder-Position der Melodiestelle, an der jede Decoder-Position schreibt
            last = (alignment['num_steps'] - 1).clamp(min=0)[:, None]
            positions = alignment['step_positions'].gather(1, torch.minimum(alignment['query_steps'], last))
            decoder_inputs_embeds = self.shared(decoder_input_ids)
            for table, (name, _) in zip(self.metric_decoder, METRIC_TABLES):
                decoder_inputs_embeds = decoder_inputs_embeds + table(alignment[name].gather(1, positions))
            if self.align_repeat:
                decoder_inputs_embeds = decoder_inputs_embeds + self.info_decoder(
                    alignment['key_info'].gather(1, positions))
            decoder_input_ids = None
        return super().forward(
            input_ids=input_ids, attention_mask=attention_mask, decoder_input_ids=decoder_input_ids,
            decoder_attention_mask=decoder_attention_mask, encoder_outputs=encoder_outputs, cache=cache,
            inputs_embeds=inputs_embeds, decoder_inputs_embeds=decoder_inputs_embeds, labels=labels,
            use_cache=use_cache, **kwargs)


def configure_alignment(model, music_tokenizer, separators_per_step=1):
    """Trägt die Token-Tabellen des Vokabulars ins Modell ein: welche Tokens
    der Quelle einen Sechzehntel-Schritt belegen (Noten, '_', 'R'), welche
    davon eine Fermate tragen, welches der Taktstrich und welches das Ende
    ist, und welche Tokens des Ziels eine Gruppe abschließen (';' bzw. die
    Vorschau-Tokens)."""
    from music_tokenizer import is_separator
    klass = torch.zeros(len(music_tokenizer), dtype=torch.long)
    separator = torch.zeros(len(music_tokenizer), dtype=torch.bool)
    fermata = torch.zeros(len(music_tokenizer), dtype=torch.bool)
    for token, index in music_tokenizer.dict.items():
        if token == '[SEP]':
            klass[index] = END
        elif token == '|':
            klass[index] = BAR
        elif is_separator(token):
            separator[index] = True
        elif token not in music_tokenizer.special_tokens and '/' not in token and ':' not in token:
            klass[index] = STEP
            fermata[index] = token.endswith('^')
    model.source_token_class.copy_(klass.to(model.source_token_class.device))
    model.source_fermata.copy_(fermata.to(model.source_fermata.device))
    model.target_separator.copy_(separator.to(model.target_separator.device))
    model.config.align_separators_per_step = int(separators_per_step)
    return model


def load_model(model_dir):
    """Lädt ein trainiertes Modell; die Klasse steht in config.json
    (align_metric: AlignedT5, sonst gewöhnliches T5)."""
    config_file = Path(model_dir) / 'config.json'
    saved = json.loads(config_file.read_text(encoding='utf-8')) if config_file.exists() else {}
    removed = [key for key in REMOVED_FLAGS if saved.get(key)]
    if removed:
        raise ValueError(f"{model_dir} braucht {', '.join(removed)}: Diesen Zusatz kennt aligned_model.py "
                         f"nicht (siehe dort).")
    if saved.get('align_metric'):
        return AlignedT5.from_pretrained(model_dir)
    return T5ForConditionalGeneration.from_pretrained(model_dir)
