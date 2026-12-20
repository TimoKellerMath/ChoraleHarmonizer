"""Selbst-Destillation: die Suche ins Modell zurücktrainieren.

Idee (RAFT/Best-of-N-Destillation statt vollem RL): Die kalibrierte
Partikel-Suche liefert Sätze, die näher an Bach liegen, als das Modell in
einer einzelnen Probe schreibt. Diese Sätze werden als zusätzliche
Trainingsziele verwendet: Das Modell soll von sich aus dorthin samplen,
wohin die Suche es sonst tragen muss. Das optimiert direkt die freie
Generierung, die die teacher-forced Note-Accuracy nicht misst.

Gemessen (292 Trainingschoräle neu gesetzt, fünf Epochen nachtrainiert):
kein Gewinn, in der Suche +0,2 / +0,8 / −0,2 Punkte Übereinstimmung mit
Bachs Satz (Grundton, Tonklassenmenge, Bass), alles im Rauschen. Das
Werkzeug bleibt zum Nachmessen.

Zwei Schritte:

  python self_distill.py generate [N]   # Pipeline-Outputs für N (default alle)
                                        # Train-Choräle erzeugen; resumefähig,
                                        # Qualitätsfilter DISTILL_MAX_RULE_SCORE
  python self_distill.py train [--dry]  # Feintuning MODEL_DIR -> DISTILL_MODEL_DIR
                                        # auf Mischung aus destillierten Paaren
                                        # (x DISTILL_REPEAT) und Bach-Originalen
                                        # derselben Choräle; wenige Epochen,
                                        # kleine Lernrate, Val unverändert

  --set KEY=VALUE   überschreibt einen Wert aus config.py, z.B. für ein anderes
                    Modell und eigene Ausgabepfade:
                    --set MODEL_DIR=models/NAME --set DISTILL_FILE=models/NAME-distill.json
                    --set DISTILL_MODEL_DIR=models/NAME-sd

Danach auswerten (bach_likeness.py: Sätze beider Modelle erzeugen, dann gepaart vergleichen):
  python bach_likeness.py generate --mode pipeline --model-dir models/NAME --out benchmarks/NAME.json
  python bach_likeness.py generate --mode pipeline --model-dir models/NAME-sd --out benchmarks/NAME-sd.json
  python bach_likeness.py diff benchmarks/NAME.json benchmarks/NAME-sd.json

Risiken und Gegenmittel: Drift in Eigenheiten des Modells (-> Mischung mit
Bach-Originalen, kleine Lernrate, wenige Epochen), Reward-Hacking auf den
Regel-Score (-> Ziele sind komplette Pipeline-Outputs inkl. Likelihood,
nicht nur regelminimale), Qualitätsausreißer (-> Filter).
"""

import json
import sys
from pathlib import Path

import torch
from datasets import Dataset
from aligned_model import load_model

import config as C
from data_prep import (build_voice_token_sets, chorale_pairs, load_model_format,
                       load_or_compute_dataset, load_raw_dataset, split_chorales, to_model_view)
from generation import ChoraleHarmonizer
from music_tokenizer import MusicTokenizer
from rules import load_search_weights, rule_key, rule_violation_score
from token_format import num_steps
from training import make_trainer, train_and_save


def train_sources(raw):
    """Train-Choräle in Originaltonart, nach dem Split des Modells."""
    return chorale_pairs(raw, split_chorales(raw)['train'])


def generate_phase(limit=0):
    load_model_format(C.MODEL_DIR)   # Split und Stimmreihenfolge des Basismodells
    load_search_weights(C.MODEL_DIR)
    raw = load_raw_dataset()
    tokenizer = MusicTokenizer()
    tokenizer.build_vocab(raw)

    print(f"Lade Modell aus {C.MODEL_DIR} ...")
    model = load_model(C.MODEL_DIR)
    model.to('cuda' if torch.cuda.is_available() else 'cpu').eval()
    harmonizer = ChoraleHarmonizer(model, tokenizer, build_voice_token_sets(raw, tokenizer))

    sources = train_sources(raw)
    if limit:
        sources = sources[:limit]

    # Resume: bereits destillierte Quellen überspringen
    entries = []
    if Path(C.DISTILL_FILE).exists():
        entries = json.loads(Path(C.DISTILL_FILE).read_text(encoding='utf-8'))
        print(f"↻ {len(entries)} vorhandene Einträge geladen (Resume)")
    done = {e['src'] for e in entries}

    kept = sum(1 for e in entries if e['score'] <= C.DISTILL_MAX_RULE_SCORE)
    with torch.no_grad():
        for i, (src, _bach) in enumerate(sources, 1):
            if src in done:
                continue
            out = harmonizer.transform(src)
            score = 100 * rule_violation_score(out.split(), *rule_key(src)) / num_steps(src)
            entries.append({'src': src, 'out': out, 'score': round(score, 2)})
            if score <= C.DISTILL_MAX_RULE_SCORE:
                kept += 1
            print(f"[{i}/{len(sources)}] Regel-Score {score:.1f} "
                  f"{'✓' if score <= C.DISTILL_MAX_RULE_SCORE else '✗ (wird beim Training gefiltert)'}")
            Path(C.DISTILL_FILE).write_text(json.dumps(entries), encoding='utf-8')
    print(f"\n{len(entries)} Outputs in {C.DISTILL_FILE}, "
          f"davon {kept} unter der Qualitätsschwelle {C.DISTILL_MAX_RULE_SCORE}")


def tokenize_pairs(pairs, tokenizer):
    return Dataset.from_dict({
        'input_ids': [tokenizer.encode_source(src) for src, _ in pairs],
        'labels': [tokenizer.encode(to_model_view(src, tgt))[1:] for src, tgt in pairs],
    })


def train_phase(dry=False):
    if not Path(C.DISTILL_FILE).exists():
        raise FileNotFoundError(f"{C.DISTILL_FILE} fehlt — erst: python self_distill.py generate")
    entries = json.loads(Path(C.DISTILL_FILE).read_text(encoding='utf-8'))
    distilled = [(e['src'], e['out']) for e in entries
                 if e['score'] <= C.DISTILL_MAX_RULE_SCORE]

    # Val-Split, Stimmreihenfolge und Tokenizer exakt wie beim Basismodell
    load_model_format(C.MODEL_DIR)
    _, tokenized_val, raw, _, tokenizer = load_or_compute_dataset()

    # Bach-Originale derselben Choräle als Anker gegen Drift
    bach_by_src = {src: tgt for src, tgt in train_sources(raw)}
    anchors = [(src, bach_by_src[src]) for src, _ in distilled if src in bach_by_src]

    mixture = distilled * C.DISTILL_REPEAT + anchors
    print(f"Feintuning-Daten: {len(distilled)} destilliert x{C.DISTILL_REPEAT} "
          f"+ {len(anchors)} Bach-Anker = {len(mixture)}")
    tokenized_mix = tokenize_pairs(mixture, tokenizer).shuffle(seed=42)

    print(f"Lade Basis-Modell aus {C.MODEL_DIR} ...")
    model = load_model(C.MODEL_DIR)

    # Trainer-Konfiguration über config umbiegen: kleines LR, wenige Epochen,
    # eigenes Ausgabeverzeichnis — das Basis-Modell bleibt unangetastet
    saved = (C.MODEL_DIR, C.NUM_EPOCHS, C.LEARNING_RATE, C.WARMUP_STEPS)
    C.MODEL_DIR = C.DISTILL_MODEL_DIR
    C.NUM_EPOCHS = C.DISTILL_EPOCHS
    C.LEARNING_RATE = C.DISTILL_LR
    C.WARMUP_STEPS = C.DISTILL_WARMUP
    try:
        trainer = make_trainer(model, tokenizer, tokenized_mix, tokenized_val)
        if dry:
            print("--dry: Trainer gebaut, kein Training gestartet")
            return
        train_and_save(trainer, tokenizer)
        print(f"\n✓ Destilliertes Modell in {C.DISTILL_MODEL_DIR}")
        print("Auswerten: bach_likeness.py generate für beide Modelle, dann bach_likeness.py diff "
              "(siehe Kopf dieser Datei)")
    finally:
        C.MODEL_DIR, C.NUM_EPOCHS, C.LEARNING_RATE, C.WARMUP_STEPS = saved


def main():
    args = sys.argv[1:]
    while '--set' in args:                     # Konfigurations-Overrides wie bei train_model.py
        at = args.index('--set')
        if at + 1 >= len(args):
            sys.exit("--set braucht KEY=VALUE")
        for key, value in C.parse_overrides([args[at + 1]]).items():
            setattr(C, key, value)
        del args[at:at + 2]
    if not args or args[0] not in ('generate', 'train'):
        print(__doc__)
        sys.exit(1)
    if args[0] == 'generate':
        limit = int(args[1]) if len(args) > 1 else 0
        generate_phase(limit)
    else:
        train_phase(dry='--dry' in args)


if __name__ == '__main__':
    main()