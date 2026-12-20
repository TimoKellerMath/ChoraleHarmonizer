"""Trainieren: Modell bauen/laden, Loss/Metriken, Trainer-Konfiguration.

Das Modell ist ein kleines, von Grund auf trainiertes T5 (Encoder liest den
Sopran, Decoder erzeugt die Zielsequenz "S A T B ;" pro 16tel). Der Loss ist
eine positionsgewichtete Cross-Entropy, die das Gradientensignal auf die
eigentlichen A/T/B-Entscheidungen konzentriert.
"""

import random
from pathlib import Path

import numpy as np
import torch
from torch.nn import CrossEntropyLoss
from transformers import (
    T5Config,
    T5ForConditionalGeneration,
    GenerationConfig,
    Seq2SeqTrainingArguments,
    Seq2SeqTrainer,
    DataCollatorForSeq2Seq,
    TrainerCallback,
)

import config as C
from music_tokenizer import is_separator
from token_format import REPEAT_UNKNOWN


def has_final_model(path):
    """Fertig trainiertes Modell (nicht nur Checkpoints) vorhanden?"""
    return (Path(path) / 'model.safetensors').exists() \
        or (Path(path) / 'pytorch_model.bin').exists()


def has_checkpoints(path):
    """Zwischenstände eines (abgebrochenen) Trainings vorhanden?"""
    return Path(path).exists() and any(Path(path).glob('checkpoint-*'))


def build_model(music_tokenizer):
    """Lädt ein fertig trainiertes Modell oder erstellt ein neues.

    Ein abgebrochenes Training (Checkpoints ohne finales Modell) führt zu
    need_to_train=True; train_and_save setzt dann am letzten Checkpoint fort.

    Returns: (model, need_to_train)
    """
    vocab_size = len(music_tokenizer)
    aligned = bool(C.ALIGN_METRIC)
    if has_final_model(C.MODEL_DIR) and not C.FORCE_RETRAIN:
        print(f"✓ Lade existierendes Modell aus {C.MODEL_DIR}")
        from aligned_model import load_model
        model = load_model(C.MODEL_DIR)
        need_to_train = False
    elif C.TRAIN_FROM_SCRATCH:
        print("⏳ Erstelle neues Modell (from scratch, musik-dimensioniert)...")
        # Die Startgewichte hängen sonst vom Zufall des Prozesses ab: Zwei Läufe
        # mit derselben Einstellung begännen verschieden und wären nicht vergleichbar.
        torch.manual_seed(C.SEED)
        # Stellung in Takt und Zeile (aligned_model.py): steht in der
        # Modell-Konfiguration, damit load_model die richtige Klasse wählt
        align = {'align_metric': True, 'align_repeat': bool(C.ALIGN_REPEAT)} if aligned else {}
        model_config = T5Config(
            vocab_size=vocab_size,
            d_model=C.SCRATCH_D_MODEL,
            d_ff=C.SCRATCH_D_FF,
            d_kv=C.SCRATCH_D_MODEL // C.SCRATCH_HEADS,
            num_layers=C.SCRATCH_LAYERS,
            num_decoder_layers=C.SCRATCH_LAYERS,
            num_heads=C.SCRATCH_HEADS,
            dropout_rate=C.SCRATCH_DROPOUT,
            relative_attention_num_buckets=C.REL_ATTN_NUM_BUCKETS,
            relative_attention_max_distance=C.REL_ATTN_MAX_DISTANCE,
            decoder_start_token_id=music_tokenizer.cls_token_id,
            pad_token_id=music_tokenizer.pad_token_id,
            eos_token_id=music_tokenizer.sep_token_id,
            **align,
        )
        if aligned:
            from aligned_model import AlignedT5, configure_alignment
            from data_prep import lookahead_horizons
            model = configure_alignment(AlignedT5(model_config), music_tokenizer,
                                        separators_per_step=max(1, len(lookahead_horizons())))
        else:
            model = T5ForConditionalGeneration(model_config)
        need_to_train = True
    else:
        print("⏳ Erstelle neues Modell (t5-small vortrainiert)...")
        model = T5ForConditionalGeneration.from_pretrained("t5-small")
        need_to_train = True

    # ====== EMBEDDINGS an MusicTokenizer anpassen ======
    if model.config.vocab_size != vocab_size:
        print(f"\n✓ Resize embeddings to vocab_size={vocab_size}")
        model.resize_token_embeddings(vocab_size)  # joint resize: Encoder, Decoder und LM-Head synchron
        model.config.vocab_size = vocab_size

    model.config.decoder_start_token_id = music_tokenizer.cls_token_id
    model.config.pad_token_id = music_tokenizer.pad_token_id
    model.config.eos_token_id = music_tokenizer.sep_token_id

    model.generation_config = GenerationConfig(
        decoder_start_token_id=music_tokenizer.cls_token_id,
        eos_token_id=music_tokenizer.sep_token_id,
        pad_token_id=music_tokenizer.pad_token_id,
        # Bewusst KEINE repetition_penalty / num_beams hier: die eigentlichen
        # Sampling-Parameter stehen in config.py (GEN_*, PITCH_*) und wirken in generation.py.
    )

    return model, need_to_train


class TokenBudgetBatchSampler(torch.utils.data.Sampler):
    """Batches aus ähnlich langen Sequenzen mit festem Token-Budget.

    Warum: Der Trainingssatz mischt ganze Choräle (~1000-2600 Ziel-Tokens) mit
    Phrasen (~160). In Zufalls-Batches wird alles auf die längste Sequenz
    gepaddet — die Hälfte der Tokens ist Padding, und die Decoder-Attention
    kostet quadratisch in der Länge. Längen-Buckets beseitigen das Padding
    fast vollständig (Auslastung 50% -> 94%).

    Jeder Batch fasst so viele Samples, dass Länge x Anzahl <= max_tokens
    bleibt (kurze Phrasen: viele Samples, lange Choräle: wenige). Damit trägt
    jeder Optimizer-Schritt etwa gleich viele Tokens, und der batchweise
    gemittelte Loss gewichtet alle Tokens weiterhin etwa gleich.

    groups (optional): Gruppen-ID je Sample; Samples derselben Gruppe sind
    die Transpositionen EINES Chorals. Sie sind exakt gleich lang und würden
    beim Sortieren nach Länge im selben Batch landen (gemessen: 19% aller
    Samples) — das macht die Batches einseitig und das Lernen pro Epoche
    langsamer. Deshalb werden die Mitglieder einer Gruppe reihum auf
    verschiedene Mega-Batches verteilt; sortiert und gebündelt wird nur
    innerhalb eines Mega-Batches.

    Die Batch-Zusammensetzung wird einmal gebildet (wie in fairseq) und pro
    Epoche nur die Reihenfolge neu gemischt — die Batch-Zahl ist konstant
    (der Trainer leitet daraus den LR-Zeitplan ab), und die Reihenfolge hängt
    nur von (seed, Epoche) ab, sodass ein Resume exakt weiterläuft.
    """

    def __init__(self, lengths, max_tokens, max_batch_size, groups=None, seed=42, num_mega=24):
        self.seed = seed
        self.epoch = 0
        rng = random.Random(seed)
        indices = list(range(len(lengths)))
        rng.shuffle(indices)
        by_group = {}
        for i in indices:
            by_group.setdefault(groups[i] if groups is not None else i, []).append(i)
        megas = [[] for _ in range(num_mega)]
        for members in by_group.values():
            start = rng.randrange(num_mega)
            for k, i in enumerate(members):
                megas[(start + k) % num_mega].append(i)
        self.batches = []
        for mega in megas:
            batch = []
            for i in sorted(mega, key=lambda i: lengths[i]):
                # aufsteigend sortiert: lengths[i] ist die (gepaddete) Batch-Länge
                if batch and ((len(batch) + 1) * lengths[i] > max_tokens
                              or len(batch) >= max_batch_size):
                    self.batches.append(batch)
                    batch = []
                batch.append(i)
            if batch:
                self.batches.append(batch)

    def set_epoch(self, epoch):
        self.epoch = int(epoch)

    def __len__(self):
        return len(self.batches)

    def __iter__(self):
        order = list(range(len(self.batches)))
        random.Random(self.seed * 100003 + self.epoch).shuffle(order)
        self.epoch += 1  # falls der Aufrufer set_epoch nicht benutzt
        return iter([self.batches[i] for i in order])


class _EpochAwareDataLoader(torch.utils.data.DataLoader):
    """Reicht set_epoch des Trainers an den Batch-Sampler durch."""

    def set_epoch(self, epoch):
        self.batch_sampler.set_epoch(epoch)


class MelodyInfoCollator:
    """Stapelt Beispiele wie der Collator, den er umhüllt, und dazu das
    Wissen über die Melodie je Sechzehntel (Spalte 'melody_info',
    config.ALIGN_REPEAT): aufgefüllt mit REPEAT_UNKNOWN."""

    def __init__(self, base):
        self.base = base

    def __call__(self, features):
        infos = [feature['melody_info'] for feature in features]
        batch = self.base([{key: value for key, value in feature.items() if key != 'melody_info'}
                           for feature in features])
        width = max(len(info) for info in infos)
        batch['melody_info'] = torch.tensor([list(info) + [REPEAT_UNKNOWN] * (width - len(info)) for info in infos])
        return batch


class ChoraleTrainer(Seq2SeqTrainer):
    """Seq2SeqTrainer mit längen-gebuckten Trainings-Batches (LENGTH_BUCKETING)."""

    structure_token_ids = ()  # IDs von '_', ';', '|', 'R' — setzt make_trainer

    def get_train_dataloader(self):
        if not C.LENGTH_BUCKETING:
            return super().get_train_dataloader()
        labels = self.train_dataset['labels']
        lengths = [len(seq) for seq in labels]
        # Transpositionen eines Chorals erkennen: sie unterscheiden sich nur in
        # den Tonhöhen — das Muster aus Haltungen, Struktur und Einsätzen ist gleich
        structure = {tid: k for k, tid in enumerate(self.structure_token_ids)}
        groups = [hash(tuple(structure.get(t, -1) for t in seq)) for seq in labels]
        sampler = TokenBudgetBatchSampler(
            lengths, C.BUCKET_MAX_TOKENS, C.BUCKET_MAX_BATCH, groups=groups, seed=self.args.seed)
        return _EpochAwareDataLoader(
            self.train_dataset,
            batch_sampler=sampler,
            collate_fn=self.data_collator,
            num_workers=self.args.dataloader_num_workers,
            pin_memory=self.args.dataloader_pin_memory,
        )


def epochs_without_gain(curve, min_delta):
    """Wie viele Epochen am Ende der Lernkurve keinen wesentlichen Gewinn mehr
    gebracht haben: Gezählt wird, seit die Kurve zuletzt um mindestens
    min_delta über ihren Bestwert davor gestiegen ist. Ein langsamer Anstieg
    ist deshalb kein Stillstand: Er zählt, sobald er sich auf min_delta summiert."""
    best, stale = None, 0
    for value in curve:
        if best is None or value > best + min_delta:
            best, stale = value, 0
        else:
            stale += 1
    return stale


class PlateauStop(TrainerCallback):
    """Beendet das Training, wenn die Note-Accuracy der Validierung seit
    patience Epochen nicht mehr wesentlich gestiegen ist (epochs_without_gain).
    Ein fortgesetztes Training (SAVE_CHECKPOINTS) zählt mit der Lernkurve aus
    dem Checkpoint weiter."""

    metric = 'eval_note_accuracy'

    def __init__(self, patience, min_delta):
        self.patience = patience
        self.min_delta = min_delta
        self.curve = []
        self.running = False    # nur Evaluationen während des Trainings zählen

    def on_train_begin(self, args, state, control, **kwargs):
        self.curve = [row[self.metric] for row in state.log_history if self.metric in row]
        self.running = True

    def on_train_end(self, args, state, control, **kwargs):
        self.running = False

    def on_evaluate(self, args, state, control, metrics=None, **kwargs):
        if not self.running or not metrics or self.metric not in metrics:
            return
        self.curve.append(metrics[self.metric])
        if epochs_without_gain(self.curve, self.min_delta) >= self.patience:
            print(f"\n✓ Training endet nach Epoche {len(self.curve)}: seit {self.patience} Epochen kein Gewinn "
                  f"von {self.min_delta} mehr (Note-Accuracy {self.curve[-1]:.4f}, beste {max(self.curve):.4f})")
            control.should_training_stop = True


def make_trainer(model, music_tokenizer, tokenized_train, tokenized_val):
    """Baut den Seq2SeqTrainer mit gewichtetem Loss und Musik-Metriken."""
    # Mit Längen-Buckets ist jeder Batch bereits ein voller Optimizer-Schritt
    # (Token-Budget statt Batchgröße x Akkumulation)
    grad_accum_steps = 1 if C.LENGTH_BUCKETING else C.GRAD_ACCUM_STEPS
    underscore_id = music_tokenizer.convert_tokens_to_ids("_")
    bar_id = music_tokenizer.convert_tokens_to_ids("|")
    semicolon_id = music_tokenizer.convert_tokens_to_ids(";")
    # Trennzeichen der Sechzehntel-Gruppen: ';' oder, im Vorschau-Format
    # (LOOKAHEAD_STEPS), die Vorschau-Tokens an seiner Stelle
    separator_ids = music_tokenizer.separator_ids()
    separator_table = torch.zeros(len(music_tokenizer), dtype=torch.bool)
    separator_table[separator_ids] = True
    separator_numpy = separator_table.numpy()

    def slots(labels):
        """(Trennzeichen, Sopran-Slot) je Label-Position. Der Sopran-Slot ist
        das erste Token jeder Gruppe: nach einem Trennzeichen oder Taktstrich
        bzw. an Position 0."""
        if isinstance(labels, np.ndarray):
            sep = separator_numpy[np.clip(labels, 0, None)] & (labels != -100)
            after = np.ones_like(sep)
        else:
            sep = separator_table.to(labels.device)[labels.clamp(min=0)] & (labels != -100)
            after = torch.ones_like(sep)
        after[:, 1:] = sep[:, :-1] | (labels[:, :-1] == bar_id)
        return sep, after & (labels != bar_id) & ~sep

    # ====== CE-GEWICHTE (pro Token-ID) ======
    # Strukturtoken (|, ;) bekommen Gewicht 0: ihre Positionen sind durch die
    # Sopran-Eingabe vollständig festgelegt. Alle anderen Token (Noten und _)
    # bekommen Gewicht 1.0: bei nur ~53% _ ist das Class-Imbalance-Problem
    # mild genug, dass eine Umgewichtung mehr schadet als nützt (führt zu
    # zu vielen Note-Onsets statt Haltungen).
    ce_weight = torch.ones(len(music_tokenizer))
    ce_weight[bar_id] = 0.0
    ce_weight[separator_ids] = 0.0

    # Noten-Tokens (inkl. '_' und 'R') für das Decoder-Input-Dropout:
    # keine Specials, keine Struktur, keine Taktart-/Tonart-Token
    note_ids = torch.tensor([
        i for i, t in music_tokenizer.inverse_dict.items()
        if t not in music_tokenizer.special_tokens
        and t != '|' and not is_separator(t) and '/' not in t and ':' not in t
    ])

    def compute_metrics(eval_preds):
        predictions, labels = eval_preds
        predictions = np.array(predictions)
        labels = np.array(labels)

        min_len = min(predictions.shape[1], labels.shape[1])
        predictions = predictions[:, :min_len]
        labels = labels[:, :min_len]

        valid_mask = labels != -100

        # Gesamt-Token-Accuracy
        correct = int(((predictions == labels) & valid_mask).sum())
        total = int(valid_mask.sum())
        token_acc = correct / total if total > 0 else 0.0

        # Note-Accuracy: nur echte Noten — keine Haltungen (_) und keine
        # Strukturtoken (;, |), da deren Positionen vorgegeben sind und
        # ihre Vorhersage nicht zur eigentlichen Harmonisierungsaufgabe gehört.
        separator, soprano_slot = slots(labels)
        structural = (labels == underscore_id) | separator | (labels == bar_id)
        note_mask = (~structural) & valid_mask
        # Sopran-Slots (erstes Token jeder Beat-Gruppe, d.h. nach ';' oder '|'
        # bzw. an Position 0) sind bloße Kopien der Eingabe und werden bei der
        # Generierung forciert — nicht in die Note-Accuracy einrechnen.
        note_mask &= ~soprano_slot
        note_correct = int(((predictions == labels) & note_mask).sum())
        note_total = int(note_mask.sum())
        note_acc = note_correct / note_total if note_total > 0 else 0.0

        return {"token_accuracy": token_acc, "note_accuracy": note_acc}

    def preprocess_logits_for_metrics(logits, labels):  # noqa: ARG001
        """Logits -> argmax-IDs, bevor compute_metrics sie bekommt
        (nötig bei predict_with_generate=False)."""
        if isinstance(logits, tuple):
            logits = logits[0]
        return logits.argmax(dim=-1)

    def compute_loss(model, inputs, return_outputs=False, num_items_in_batch=None):
        labels = inputs.get("labels")

        # Wissen über die Melodie (ALIGN_REPEAT): in einem Teil der Trainingsbeispiele ausgeblendet,
        # damit das Modell auch setzt, wenn die Angabe fehlt
        info = inputs.get('melody_info')
        if model.training and info is not None and C.REPEAT_INFO_DROPOUT > 0.0:
            hidden = torch.rand(info.size(0), device=info.device) < C.REPEAT_INFO_DROPOUT
            inputs = {**inputs, 'melody_info': torch.where(hidden[:, None], torch.full_like(info, REPEAT_UNKNOWN),
                                                           info)}

        # Decoder-Input-Dropout (nur Training): ein Teil der A/T/B-Tokens in
        # der Teacher-Forcing-Vergangenheit wird durch Zufallsnoten ersetzt.
        # Das Modell lernt, sich von eigenen Fehlern zu erholen, statt sie zu
        # verketten (Exposure Bias: beim freien Generieren sieht es die eigene,
        # teils falsche Vergangenheit). Labels bleiben unverändert.
        # Training/Evaluation wird über model.training unterschieden: der
        # Trainer übergibt num_items_in_batch inzwischen AUCH in der Evaluation,
        # die Störung lief dort also mit (note_accuracy verrauscht und zu niedrig).
        if model.training and C.DECODER_INPUT_DROPOUT > 0.0:
            dec = inputs.get('decoder_input_ids')
            if dec is not None:
                separator, soprano_slot = slots(labels)
                atb = (labels != -100) & (labels != bar_id) & ~separator & ~soprano_slot
                # Decoder-Input-Position t entspricht Label-Position t-1
                drop = atb[:, :-1] & (torch.rand(labels[:, :-1].shape, device=labels.device)
                                      < C.DECODER_INPUT_DROPOUT)
                if drop.any():
                    dec = dec.clone()
                    if C.DECODER_INPUT_CORRUPTION == 'modell':
                        # Zweistufiges Scheduled Sampling: Ein erster Durchgang ohne
                        # Gradient sagt jedes Token aus der echten Vergangenheit
                        # vorher; an den gewählten Stellen ersetzt eine daraus
                        # gezogene Vorhersage das echte Token. Das Modell sieht so
                        # seine eigenen, plausiblen Abweichungen statt Zufallsnoten.
                        with torch.no_grad():
                            first = model(**inputs).logits[:, :-1][drop].float()
                        probs = torch.softmax(first, dim=-1)
                        probs[:, separator_ids + [bar_id]] = 0.0
                        dec[:, 1:][drop] = torch.multinomial(probs, 1).squeeze(1)
                    else:
                        pool = note_ids.to(dec.device)
                        rand = pool[torch.randint(len(pool), (int(drop.sum()),), device=dec.device)]
                        dec[:, 1:][drop] = rand
                    inputs = {**inputs, 'decoder_input_ids': dec}

        outputs = model(**inputs)
        logits = outputs.logits

        # Per-Token-CE, Gewichtung danach: Token-ID-Gewichte (| und ; = 0) mal
        # Positionsgewichte (Sopran-Kopien klein). Ohne diese Umgewichtung machen
        # Haltungen + Sopran-Kopien + Struktur ~2/3 des Targets aus und die
        # eigentlichen A/T/B-Entscheidungen bekommen nur einen Bruchteil des
        # Gradienten (Symptom: eval_loss sinkt, note_accuracy stagniert/fällt).
        loss_fct = CrossEntropyLoss(ignore_index=-100, reduction='none', label_smoothing=C.LABEL_SMOOTHING)
        per_token = loss_fct(
            logits.view(-1, logits.size(-1)),
            labels.view(-1)
        ).view(labels.shape)

        valid = labels != -100
        weights = ce_weight.to(logits.device)[labels.clamp(min=0)]
        # Sopran-Slot = erstes Token jeder Beat-Gruppe (nach ';' oder '|', bzw. Position 0)
        soprano_slot = slots(labels)[1]
        weights = torch.where(soprano_slot, weights * C.SOPRANO_SLOT_WEIGHT, weights)
        weights = weights * valid
        loss = (per_token * weights).sum() / weights.sum().clamp(min=1e-8)

        # Neuere transformers-Versionen teilen bei Modellen mit loss-kwargs (T5)
        # NICHT mehr durch gradient_accumulation_steps — bei unserem Mittelwert-
        # Loss müssen wir das selbst tun, sonst sind geloggter Loss und
        # Gradienten um den Faktor GRAD_ACCUM_STEPS zu groß.
        # Nur im Training: eval_loss bleibt der unskalierte Mittelwert (durch
        # GRAD_ACCUM_STEPS geteilt wäre er halbiert).
        if model.training:
            loss = loss / grad_accum_steps

        return (loss, outputs) if return_outputs else loss

    training_args = Seq2SeqTrainingArguments(
        output_dir=C.MODEL_DIR,
        # predict_with_generate=False: eval uses teacher-forced forward pass (fast),
        # metrics are computed from argmax of logits (overoptimistic vs. free generation
        # but fine for checkpoint selection by note_accuracy).
        predict_with_generate=False,
        per_device_train_batch_size=C.TRAIN_BATCH_SIZE,
        per_device_eval_batch_size=C.VAL_BATCH_SIZE,
        num_train_epochs=C.NUM_EPOCHS,
        learning_rate=C.LEARNING_RATE,
        warmup_steps=C.WARMUP_STEPS,
        weight_decay=0.01,
        seed=C.SEED,
        # label smoothing passiert im gepatchten compute_loss (LABEL_SMOOTHING)
        lr_scheduler_type="cosine",
        logging_steps=5,
        eval_strategy="epoch",
        # Zwischenstände nur auf Wunsch (SAVE_CHECKPOINTS); sonst zählt die letzte Epoche
        save_strategy="epoch" if C.SAVE_CHECKPOINTS else "no",
        save_total_limit=C.SAVE_TOTAL_LIMIT,
        load_best_model_at_end=C.SAVE_CHECKPOINTS,
        # Checkpoint-Auswahl nach note_accuracy statt eval_loss: eval_loss kann
        # weiter sinken (bessere Kalibrierung der leichten Tokens), während die
        # eigentlichen Notenentscheidungen schon wieder schlechter werden.
        metric_for_best_model="note_accuracy" if C.SAVE_CHECKPOINTS else None,
        greater_is_better=True if C.SAVE_CHECKPOINTS else None,
        gradient_accumulation_steps=grad_accum_steps,
        fp16=torch.cuda.is_available(),
        fp16_full_eval=False,  # avoid NaN with fp16 + gradient_checkpointing on T5
        gradient_checkpointing=C.GRADIENT_CHECKPOINTING,
        dataloader_num_workers=0,
        dataloader_pin_memory=False,
        remove_unused_columns=False,
        report_to=[],
        # AdamW statt Adafactor: konvergiert bei dieser Modellgröße (~10M Param.)
        # meist schneller; Speicher ist hier kein Engpass.
        optim="adamw_torch",
    )

    data_collator = DataCollatorForSeq2Seq(
        tokenizer=music_tokenizer,
        model=model,
        padding='longest',
        pad_to_multiple_of=None,
        label_pad_token_id=-100,
    )
    if 'melody_info' in tokenized_train.column_names:
        data_collator = MelodyInfoCollator(data_collator)

    trainer = ChoraleTrainer(
        model=model,
        args=training_args,
        train_dataset=tokenized_train,
        eval_dataset=tokenized_val,
        data_collator=data_collator,
        processing_class=music_tokenizer,
        compute_metrics=compute_metrics,
        preprocess_logits_for_metrics=preprocess_logits_for_metrics,
        callbacks=([PlateauStop(C.EARLY_STOP_PATIENCE, C.EARLY_STOP_MIN_DELTA)]
                   if C.EARLY_STOP_PATIENCE > 0 else None),
    )
    trainer.compute_loss = compute_loss
    trainer.structure_token_ids = (underscore_id, semicolon_id, bar_id,
                                   music_tokenizer.convert_tokens_to_ids("R"))
    return trainer


def train_and_save(trainer, music_tokenizer):
    print("\n" + "=" * 80)
    print("STARTE TRAINING")
    print("=" * 80)
    # Abgebrochenes Training am letzten Checkpoint fortsetzen (Modell-,
    # Optimizer- und Scheduler-Zustand; übersprungene Batches der
    # angebrochenen Epoche werden dank seed-fixiertem Shuffle korrekt
    # ausgelassen). FORCE_RETRAIN=True startet bewusst bei null.
    resume = has_checkpoints(C.MODEL_DIR) and not C.FORCE_RETRAIN
    if resume:
        print("↻ Setze abgebrochenes Training am letzten Checkpoint fort")
    trainer.train(resume_from_checkpoint=True if resume else None)

    print(f"\n✓ Speichere Modell in {C.MODEL_DIR}")
    trainer.save_model(C.MODEL_DIR)

    # Split, Stimmreihenfolge und Label-Smoothing gehören zum Modell: Die
    # Werkzeuge lesen sie über data_prep.load_model_format wieder ein
    # (train_model.py überschreibt die Datei mit dem vollständigen Protokoll).
    info_file = Path(C.MODEL_DIR) / 'run_info.json'
    if not info_file.exists():
        import json
        keys = ('SPLIT', 'VOICE_ORDER', 'LOOKAHEAD_STEPS', 'RAW_DATA_FILE', 'MELODY_SIMILARITY',
                'MELODY_ALIGNMENT', 'LABEL_SMOOTHING')
        with open(info_file, 'w', encoding='utf-8') as f:
            json.dump({'config': {key: getattr(C, key) for key in keys}}, f, indent=2)
