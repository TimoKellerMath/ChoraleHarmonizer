"""Trainingslauf in ein eigenes Modellverzeichnis, mit Konfigurations-Overrides.

Für Experimente: jeder Lauf bekommt sein eigenes Verzeichnis, config.py bleibt
unverändert, und was den Lauf von der Konfiguration unterscheidet, steht
nachvollziehbar in <Modellverzeichnis>/run_info.json.

Aufruf:
    python train_model.py --model-dir models/A-fast
    python train_model.py --model-dir models/NAME --set NUM_EPOCHS=80 --set LABEL_SMOOTHING=0.0

  --set KEY=VALUE   überschreibt einen Wert aus config.py (nur bekannte Schlüssel)
  --dry             Daten und Trainer bauen, nicht trainieren

Verhalten:
  - Ein Verzeichnis mit fertigem Modell wird nicht überschrieben (Abbruch).
  - Liegen nur Checkpoints darin (SAVE_CHECKPOINTS=True), wird das abgebrochene
    Training fortgesetzt.
  - Das Training endet vor NUM_EPOCHS, wenn die Note-Accuracy der Validierung
    nicht mehr steigt (config.EARLY_STOP_PATIENCE; 0 schaltet das aus).
  - Nach dem Training: Evaluation des gespeicherten Modells, Lernkurve nach
    train_log.json, Zusammenfassung nach run_info.json.
"""

import argparse
import json
import os
import subprocess
import sys
import time
import warnings
from pathlib import Path

import torch
from datasets import Dataset

import config as C


def config_snapshot():
    snap = {}
    for key in dir(C):
        if key.isupper():
            value = getattr(C, key)
            if isinstance(value, (int, float, str, bool, type(None), list, tuple)):
                snap[key] = value
    return snap


def git_commit():
    try:
        return subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--model-dir', required=True)
    parser.add_argument('--set', action='append', default=[], metavar='KEY=VALUE')
    parser.add_argument('--dry', action='store_true')
    args = parser.parse_args(argv)

    overrides = C.parse_overrides(args.set)
    for key, value in overrides.items():
        setattr(C, key, value)
    C.MODEL_DIR = args.model_dir
    C.FORCE_RETRAIN = False

    # erst nach den Overrides importieren: die Module lesen config beim Aufruf
    from data_prep import load_or_compute_dataset
    from training import build_model, has_checkpoints, has_final_model, make_trainer, train_and_save

    if has_final_model(C.MODEL_DIR):
        sys.exit(f"{C.MODEL_DIR} enthält bereits ein fertiges Modell — nichts überschrieben. "
                 f"Neues Verzeichnis wählen.")

    warnings.filterwarnings("ignore", category=UserWarning, message=".*pin_memory.*")
    warnings.filterwarnings("ignore", category=FutureWarning)
    os.environ.setdefault("HF_TOKEN", "")
    torch.serialization.add_safe_globals([Dataset])

    tokenized_train, tokenized_val, _raw, _test, tokenizer = load_or_compute_dataset()
    print(f"Train: {len(tokenized_train)}, Val: {len(tokenized_val)}")
    model, _ = build_model(tokenizer)
    trainer = make_trainer(model, tokenizer, tokenized_train, tokenized_val)
    if args.dry:
        print("--dry: Trainer gebaut, kein Training gestartet")
        return

    resumed = has_checkpoints(C.MODEL_DIR)
    start = time.time()
    train_and_save(trainer, tokenizer)
    seconds = time.time() - start

    metrics = trainer.evaluate()  # das gespeicherte Modell (letzte Epoche bzw. bester Checkpoint)
    curve = [e['eval_note_accuracy'] for e in trainer.state.log_history if 'eval_note_accuracy' in e]
    info = {
        'model_dir': C.MODEL_DIR,
        'overrides': overrides,
        'git_commit': git_commit(),
        'resumed': resumed,
        'train_seconds': round(seconds, 1),
        'epochs': round(trainer.state.epoch or 0),   # weniger als NUM_EPOCHS: vorzeitig beendet
        'train_examples': len(tokenized_train),
        'val_examples': len(tokenized_val),
        'best_checkpoint': trainer.state.best_model_checkpoint,
        'note_accuracy_best_epoch': max(curve) if curve else None,
        'note_accuracy_last_epoch': curve[-2] if len(curve) > 1 else None,  # [-1] ist die Schluss-Evaluation
        'eval': {k: round(v, 5) if isinstance(v, float) else v for k, v in metrics.items()},
        'config': config_snapshot(),
    }
    out = Path(C.MODEL_DIR)
    (out / 'run_info.json').write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding='utf-8')
    (out / 'train_log.json').write_text(json.dumps(trainer.state.log_history), encoding='utf-8')
    print(f"\n✓ {C.MODEL_DIR}: note_accuracy {metrics.get('eval_note_accuracy'):.4f}, "
          f"eval_loss {metrics.get('eval_loss'):.4f}, {seconds / 60:.1f} min")


if __name__ == "__main__":
    main()
