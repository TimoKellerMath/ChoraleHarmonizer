"""ChoraleHarmonizer — Einstiegspunkt.

Harmonisiert Sopranstimmen im Stil von Bach-Chorälen (Alt, Tenor, Bass).

Ablauf:
  1. Daten einlesen und tokenisieren        (data_prep.py, music_tokenizer.py)
  2. Modell laden oder trainieren           (training.py)
  3. Choräle harmonisieren + exportieren    (generation.py, rules.py, notation.py)

Aufruf:
  python chorale_harmonizer.py                          # 5 Testchoräle, Standard-Stil
  python chorale_harmonizer.py --num-chorales 10        # mehr Choräle (Test + Val)
  python chorale_harmonizer.py --presets konservativ,kuehn
                                                        # je Choral eine Fassung pro Stil-Preset
  python chorale_harmonizer.py --extra                  # dazu die Melodien der Choräle, die nicht in der
                                                        # Datendatei des Modells stehen (Dateien R<Nummer>-...)
  python chorale_harmonizer.py --model-dir models/NAME --output-dir output/NAME
                                                        # anderes Modell, eigenes Zielverzeichnis
  python chorale_harmonizer.py --seed 0                 # jede Fassung mit eigenem Zufall: Sie fällt gleich aus,
                                                        # egal welche Choräle und Presets sonst verlangt sind
  python chorale_harmonizer.py --seed 0 --set SEARCH_WEIGHTS_FILE=models/NAME/andere-gewichte.json
                                                        # config.py für diesen Lauf überschreiben (wie bei den
                                                        # Messwerkzeugen), hier: andere Gewichte der Suche. Was
                                                        # überschrieben ist, steht in saetze.json
  python chorale_harmonizer.py MELODIE.musicxml --presets konservativ,ausgewogen,kuehn --seed 0
                                                        # eigene Melodien setzen statt der Testchoräle: MusicXML aus
                                                        # MuseScore oder Token-Text, eine oder mehrere Dateien. Was
                                                        # gelesen und geprüft wird und was sich mit --key, --meter,
                                                        # --upbeat, --fermatas, --repeats, --text, --title, --author,
                                                        # --part und --transpose überschreiben lässt: melody_input.py.
                                                        # Ausgabe nach output/eigene-melodien/ (oder --output-dir)

Die Testchoräle sind über ihre Riemenschneider-Nummern festgelegt
(config.TEST_RIEMENSCHNEIDER): Beispiel 1 bis 5 sind bei jedem Modell und
jeder Datendatei dieselben Melodien. Titel und BWV-Nummer stehen in der
Ausgabe, über den Noten und am Ende in einer Übersicht.

Vorher einmalig den Datensatz erzeugen: python bach_chorales.py
Alle Stellschrauben: config.py und style_config.json
"""

import argparse
import os
import sys
import warnings

import torch
from datasets import Dataset

print("CUDA is available:", torch.cuda.is_available())

warnings.filterwarnings("ignore", category=UserWarning, message=".*pin_memory.*")
warnings.filterwarnings("ignore", category=FutureWarning, message=".*encoder-decoder.*")

if "HF_TOKEN" not in os.environ:
    os.environ["HF_TOKEN"] = ""

torch.serialization.add_safe_globals([Dataset])

import config as C
from data_prep import (build_voice_token_sets, chorale_infos, chorale_label, chorale_pairs, extra_chorales,
                       load_model_format, load_or_compute_dataset, related_chorales, split_chorales)
from generation import ChoraleHarmonizer, write_test_outputs
from melody_input import (MelodyError, add_melody_arguments, melody_options, model_knowledge, prepare_melodies,
                          print_reports, read_melody)
from rules import load_search_weights
from training import build_model, has_final_model, make_trainer, train_and_save


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Bach-Choral-Harmonisierung")
    parser.add_argument("melodies", nargs='*', metavar='MELODIE',
                        help="eigene Melodien setzen statt der Testchoräle: MusicXML (.musicxml, .mxl) oder "
                             "Token-Text (melody_input.py)")
    parser.add_argument("--num-chorales", type=int, default=C.TEST_CHORALES,
                        help="Anzahl zu harmonisierender Choräle (erst die Test-, dann "
                             "die Val-Choräle; 0 mit --extra: nur die zusätzlichen Melodien)")
    parser.add_argument("--extra", action="store_true",
                        help="zusätzlich die Melodien der Choräle harmonisieren, die nicht in der "
                             "Datendatei des Modells stehen (das Verzeichnis der Choräle nennt sie)")
    parser.add_argument("--model-dir", default=None,
                        help="Modellverzeichnis (Standard: config.MODEL_DIR); fehlt das Modell, wird es dort trainiert")
    parser.add_argument("--output-dir", default=None, help="Zielverzeichnis (Standard: config.OUTPUT_DIR)")
    parser.add_argument("--presets", type=str, default="",
                        help="Kommagetrennte Stil-Presets aus style_config.json "
                             "(z.B. konservativ,ausgewogen,kuehn); je Choral "
                             "entsteht eine Fassung pro Preset")
    parser.add_argument("--seed", type=int, default=None,
                        help="jede Fassung mit eigenem Zufall erzeugen (aus dieser Zahl, dem Choral und dem "
                             "Preset): Sie fällt dann gleich aus, egal was vor ihr erzeugt wurde, und zwei "
                             "Ausgaben unterscheiden sich nur dort, wo sich an Modell oder Suche etwas "
                             "geändert hat. Ohne die Option läuft ein Zufallsstrom durch alle Fassungen")
    parser.add_argument("--set", action='append', default=[], metavar='KEY=VALUE',
                        help="config.py für diesen Lauf überschreiben, etwa SEARCH_WEIGHTS_FILE=DATEI für andere "
                             "Gewichte der Suche; gilt nach dem, was das Modell mitbringt")
    add_melody_arguments(parser)
    return parser.parse_args(argv)


def own_melodies(args, raw_dataset, split, music_tokenizer):
    """Liest und prüft die Melodie-Dateien der Kommandozeile für das geladene
    Modell und sagt zu jeder, was gelesen ist. Was die Suche dabei über Bachs
    Sätze erfährt (der Tonart-Vorschlag), ist aus den Trainingschorälen des
    Modells gezählt. Returns: (pairs, infos, names) für write_test_outputs."""
    entries, reports = prepare_melodies(args.melodies, melody_options(args), model_knowledge(raw_dataset),
                                        music_tokenizer)
    print("\nEigene Melodien:")
    print_reports(entries, reports)
    trained = set(split['train'])
    for entry in entries:
        known = len(trained & set(related_chorales(entry['source'], raw_dataset, repeats=entry.get('repeats'))))
        print(f"  {entry['name']}: " + (f"Melodie aus {known} Sätzen des Trainings bekannt" if known
                                        else "Melodie dem Modell neu"))
    return [(entry['source'], None) for entry in entries], entries, [entry['name'] for entry in entries]


def main(argv=None):
    args = parse_args(argv)
    presets = [p.strip() for p in args.presets.split(',') if p.strip()] or None
    if args.model_dir:
        C.MODEL_DIR = args.model_dir
    if args.melodies:
        if args.extra:
            sys.exit("Entweder eigene Melodien oder --extra: Ruf das Programm für beides einzeln auf.")
        # Was an einer Datei selbst nicht stimmt, zeigt sich sofort und nicht erst, wenn Daten und Modell geladen sind.
        try:
            for path in args.melodies:
                read_melody(path, melody_options(args))
        except MelodyError as error:
            sys.exit(f"{path}: {error}")

    # Ein fertiges Modell bringt seinen Split und seine Stimmreihenfolge mit
    # (run_info.json); config.py gilt nur für ein neues Training.
    if has_final_model(C.MODEL_DIR) and not C.FORCE_RETRAIN:
        load_model_format(C.MODEL_DIR)
    # Erst danach: Was der Aufruf nennt, geht dem vor, was das Modell mitbringt.
    overrides = C.parse_overrides(args.set)
    for key, value in overrides.items():
        setattr(C, key, value)

    # ====== 1. DATEN ======
    tokenized_train, tokenized_val, raw_dataset, _, music_tokenizer = load_or_compute_dataset()
    print(f"Train: {len(tokenized_train)}, Val: {len(tokenized_val)}")

    # ====== 2. MODELL / TRAINING ======
    model, need_to_train = build_model(music_tokenizer)
    # Trainer auch ohne Training bauen: er übernimmt die Geräteplatzierung
    trainer = make_trainer(model, music_tokenizer, tokenized_train, tokenized_val)
    if need_to_train:
        train_and_save(trainer, music_tokenizer)

    # ====== 3. GENERIERUNG ======
    print("\n" + "=" * 80)
    print("TESTE")
    print("=" * 80)

    # Kandidaten-Pool in Originaltonart: erst Test-, dann Val-Choräle
    split = split_chorales(raw_dataset)
    if args.melodies:
        try:
            pairs, infos, names = own_melodies(args, raw_dataset, split, music_tokenizer)
        except MelodyError as error:
            sys.exit(str(error))
        args.output_dir = args.output_dir or os.path.join(C.OUTPUT_DIR, 'eigene-melodien')
    else:
        indices = (split['test'] + split['val'])[:max(0, args.num_chorales)]
        pairs = chorale_pairs(raw_dataset, indices)
        infos = chorale_infos(indices)
        names = [str(number) for number in range(1, len(pairs) + 1)]

    if args.extra:
        # Was nicht in der Datendatei steht, hat das Modell nie gesehen; die
        # Melodie kann es trotzdem kennen, aus einem anderen Satz Bachs.
        extras = extra_chorales(music_tokenizer)
        unreadable = len(extra_chorales()) - len(extras)
        print(f"\nZusätzliche Melodien (nicht in {C.RAW_DATA_FILE}): {len(extras)}"
              + (f"; {unreadable} weitere enthalten Tokens, die das Modell nicht kennt" if unreadable else ""))
        trained = set(split['train'])
        for entry in extras:
            known = len(trained & set(related_chorales(entry['source'], raw_dataset)))
            print(f"  R{entry['riemenschneider']:<3} {chorale_label(entry)}: "
                  + (f"Melodie aus {known} Sätzen des Trainings bekannt" if known else "Melodie dem Modell neu")
                  + ("" if 'bach' in entry else "; ohne Bachs Satz"))
            pairs.append((entry['source'], entry.get('bach')))
            infos.append(entry)
            names.append(f"R{entry['riemenschneider']}")
    if not pairs:
        print("Nichts zu harmonisieren (--num-chorales 0 ohne --extra).")
        return

    harmonizer = ChoraleHarmonizer(model, music_tokenizer, build_voice_token_sets(raw_dataset, music_tokenizer))
    weights_file = load_search_weights(C.MODEL_DIR)
    print(f"Gewichte der Suche: {weights_file or 'eingebaute Werte (rules.py)'}")
    write_test_outputs(harmonizer, pairs, output_dir=args.output_dir, presets=presets, infos=infos, names=names,
                       seed=args.seed, overrides=overrides)


if __name__ == "__main__":
    main()