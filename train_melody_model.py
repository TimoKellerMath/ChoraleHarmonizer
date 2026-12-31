"""Trainiert die Netze des Melodiemodells (melody_model.py) und misst, wie gut es Tonhöhen vorhersagt.

Aufruf:
    python train_melody_model.py --evaluate      Kreuzprobe: Bits je Ton auf Melodiefamilien, die das
                                                 Modell nicht kennt, und die Epochenzahl der Netze
    python train_melody_model.py                 Modell für den Gebrauch, mit allen Chorälen
    dazu --mixture-only                          Netze behalten, nur die Mischung neu bestimmen
    dazu --set WIDTH=192 --set FOLK_EPOCHS=32    andere Größe oder anderes Training (SETTINGS), in eigene
         --folds-dir models/melody-folds-192     Verzeichnisse

Die Kreuzprobe teilt wie melody_notes.folds. Je Teilung lernen die Netze an den Trainingsfamilien, und die
Abstimmungsfamilien bestimmen, wann das Training endet; das Zählmodell zählt beide. Die Gewichte der
Mischung (melody_model.PitchModel) werden an den Vorhersagen für die Testfamilien angepasst, für jede
Teilung an denen der anderen vier: So hat keine Zutat die Melodie gesehen, an der sie gemessen wird. Die
Modelle der Teilungen liegen danach in FOLDS_DIR; melody_selection.py misst mit ihnen die erfundenen
Melodien.

Das Modell für den Gebrauch lernt so viele Epochen, wie die Netze der Kreuzprobe im Mittel gebraucht
haben; seine Mischung ist an den Testfamilien aller fünf Teilungen angepasst.

Woran die Netze lernen (--data): erst an Volksliedern (folk_songs.py), dann an den Chorälen, unter die mit
kleinem Gewicht Kirchenlieder gemischt sind, die Bach nicht gesetzt hat (hymns.py). Das Zählmodell und die
Mischung kennen nur die Choräle. In der Kreuzprobe fehlen alle Lieder, die einer zurückgehaltenen Melodie
ähneln. Für beide Sammlungen gilt die MIT-Lizenz nicht, und für das damit trainierte Modell auch nicht:
melody-model/README.md.

Gerechnet wird auf der Grafikkarte, wenn es eine gibt, sonst auf den Kernen des Prozessors, ein Netz je Prozess.
Das Netz besteht aus den fertigen Schichten von torch.nn. torch braucht nur dieses Modul.
"""

import os

if __name__ == '__main__':      # ein Thread je Prozess, sonst bremsen sich die parallelen Läufe aus
    os.environ.update(dict.fromkeys(('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'), '1'))

import argparse
import copy
import json
import math
import multiprocessing
import random
import statistics
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

import config as C
from melody_model import (LINES, PLACES, REACH, START, TERMS, VOICES, CountModel, Encoder, Habits, Networks,
                          PitchModel, fit_weights, mode_factors, pitch_range, place_number, relations)
from melody_notes import FOLDS, corpus, folds, members

NETWORKS = 5                                # so viele Netze mitteln sich
WIDTH, HEADS, WIDE = 96, 4, 4               # Breite, Köpfe, Verbreiterung innerhalb einer Schicht
AHEAD, ALONG = 2, 2                         # Schichten, die das Gerüst lesen, und solche, die die Töne lesen
DROPOUT, LAYER_DROPOUT = 0.4, 0.25          # vor der ersten und nach der letzten Schicht; in den Schichten
BATCH, RATE, DECAY = 32, 4e-4, 0.05         # Lernen an den Chorälen
EPOCHS, PATIENCE, MIN_GAIN = 70, 8, 1e-3    # Kreuzprobe: Ende nach so vielen Epochen ohne diesen Gewinn (Nats)
FOLK_EPOCHS, FOLK_BATCH, FOLK_RATE = 16, 64, 1.5e-3                         # Vortraining an den Volksliedern
FOLK_DROPOUT, FOLK_LAYER_DROPOUT = 0.1, 0.1
ON_CARD = 5                                 # so viele Netze lernen zugleich auf einer Grafikkarte
PART = 12                                   # so viele Melodien rechnet der Prozessor auf einmal (parted)
HYMN_WEIGHT = 0.3                           # so viel zählt ein Kirchenlied neben einer Melodiefamilie Bachs
SETTINGS = ('NETWORKS', 'WIDTH', 'HEADS', 'WIDE', 'AHEAD', 'ALONG', 'DROPOUT', 'LAYER_DROPOUT', 'BATCH', 'RATE',
            'DECAY', 'EPOCHS', 'PATIENCE', 'MIN_GAIN', 'FOLK_EPOCHS', 'FOLK_BATCH', 'FOLK_RATE', 'FOLK_DROPOUT',
            'FOLK_LAYER_DROPOUT', 'HYMN_WEIGHT')      # was --set ändern darf; mit seinem Wert steht es in model.json
MIXTURE_RIDGE, TERM_RIDGE = 3e-3, 3e-4      # Zug der Mischung zu gleichen Exponenten und, schwächer, zu Termen 0:
                                            # Manche gelten seltenen Ereignissen und haben wenige Belege
DATA = {'all': '', 'folk': '-folk', 'chorales': '-chorales'}      # --data und der Zusatz zum Verzeichnis
FOLDS_DIR = 'models/melody-folds'


# ====== NETZ ======

def device():
    """Die Grafikkarte, wenn es eine gibt, sonst der Prozessor."""
    import torch
    return torch.device('cuda' if torch.cuda.is_available() else 'cpu')


def settings():
    return {name: globals()[name] for name in SETTINGS}


def change(values):
    globals().update(values)


def workers(processes, training=False):
    """Ein Pool frisch gestarteter Prozesse, die dieselben SETTINGS haben; ein abgespaltener könnte die Grafikkarte
    nicht benutzen. Beim Training teilen sich höchstens ON_CARD Netze eine Karte."""
    if training and device().type == 'cuda':
        processes = min(processes, ON_CARD)
    return ProcessPoolExecutor(processes, mp_context=multiprocessing.get_context('spawn'), initializer=change,
                               initargs=(settings(),))


def make_network(encoder):
    """Das Netz von melody_model.Networks in torch."""
    import torch
    from torch import nn
    from torch.nn import functional as F
    # Der abgekürzte Rechenweg der fertigen Schicht liefert mit einer Maske je Kopf NaN (torch 2.16)
    torch.backends.mha.set_fastpath_enabled(False)

    class Tables(nn.Module):
        """Einbettungen mehrerer Nummern, zusammengeführt auf WIDTH."""

        def __init__(self, names):
            super().__init__()
            sizes = [encoder.sizes[name] for name in names]
            widths = [min(32, 2 + size) for size in sizes]
            self.tables = nn.ModuleList(nn.Embedding(size, width) for size, width in zip(sizes, widths))
            self.join = nn.Linear(sum(widths), WIDTH)

        def forward(self, x):
            return self.join(torch.cat([table(x[..., column]) for column, table in enumerate(self.tables)], -1))

    class Layer(nn.TransformerEncoderLayer):
        """Die fertige Schicht mit Zuschlägen je Kopf nach Abstand und Verhältnis zweier Töne (relations)."""

        def __init__(self):
            super().__init__(WIDTH, HEADS, WIDE * WIDTH, LAYER_DROPOUT, 'relu', batch_first=True, norm_first=True)
            self.distance = nn.Embedding(2 * REACH + 1, HEADS)
            self.relation = nn.Embedding(8 * LINES + 1, HEADS)
            nn.init.zeros_(self.distance.weight)
            nn.init.zeros_(self.relation.weight)

        def forward(self, y, distance, relation, hidden):
            bias = (self.distance(distance) + self.relation(relation)).movedim(-1, 1)
            return super().forward(y, src_mask=bias.masked_fill(hidden[:, None], -math.inf).flatten(0, 1))

    class Network(nn.Module):
        def __init__(self):
            super().__init__()
            self.moving, self.frame = Tables(Encoder.MOVING), Tables(Encoder.FIXED)
            self.ahead = nn.ModuleList(Layer() for _ in range(AHEAD))
            self.along = nn.ModuleList(Layer() for _ in range(ALONG))
            self.before, self.drop = nn.Linear(WIDTH, WIDTH), nn.Dropout(DROPOUT)
            self.norm, self.out = nn.LayerNorm(WIDTH), nn.Linear(WIDTH, 5 * encoder.size - 2)

        def forward(self, x):
            moving, fixed, places = x.split([len(Encoder.MOVING), len(Encoder.FIXED), len(Encoder.PLACES)], -1)
            number = torch.arange(x.shape[1], device=x.device)
            distance = (number[:, None] - number).clip(-REACH, REACH) + REACH
            relation = relations(places)
            filled = (places[..., 0] == 0)[:, None].expand_as(relation)         # Plätze hinter dem Ende
            frame = self.drop(self.frame(fixed))
            for layer in self.ahead:
                frame = layer(frame, distance, relation, filled)
            # Der Platz des vorigen Tons gehört zum vorigen Ton: Stelle j der Schlüssel steht für Ton j - 1
            y = self.moving(moving) + frame + F.pad(self.before(frame[:, :-1]), (0, 0, 1, 0))
            relation, later = F.pad(relation[..., :-1], (1, 0)), (number > number[:, None]).expand_as(relation)
            for layer in self.along:
                y = layer(y, distance, relation, later)
            size, before, end = encoder.size, moving[..., :1], fixed[..., :1]
            total, by_step, by_distance = self.out(self.drop(self.norm(y))).split(
                [size, 2 * size - 1, 2 * size - 1], -1)
            heights = torch.arange(size, device=x.device)
            total = total + by_step.gather(-1, (heights - before + size).clip(0, 2 * size - 2)) * (before > 0)
            return total + by_distance.gather(-1, heights - end + size - 1)

    return Network()


def network_arrays(networks):
    """Die Gewichte fertiger Netze für melody_model.Networks, unter ihren Namen in torch."""
    states = [network.state_dict() for network in networks]
    return {name: np.stack([state[name].cpu().numpy() for state in states]) for name in states[0]}


# ====== TRAINING ======

def examples(encoder, tunes, weights):
    """Je Melodie (Eingaben, richtige Höhen, Gewichte je Ton) als Felder. Schlusstöne zählen nicht."""
    out = []
    for tune, weight in zip(tunes, weights):
        past = np.array((START, START) + tune.pitches)
        pitches = past[2:] - encoder.low
        inside = (pitches >= 0) & (pitches < encoder.size)          # Volkslieder reichen weiter als Choräle
        past = np.where(past == START, START, np.clip(past, encoder.low, encoder.low + encoder.size - 1))
        moving = np.concatenate([encoder.moving(slot, past[number + 1:number + 2], past[number:number + 1])
                                 for number, slot in enumerate(tune.slots)])
        fixed = encoder.fixed(tune.slots, tune.mode, tune.meter)
        fixed[:, 0] = np.clip(fixed[:, 0], 0, encoder.size - 1)
        asked = np.array([slot.left > 0 for slot in tune.slots]) & inside
        out.append((np.hstack([moving, fixed, encoder.places(tune.slots)]), np.clip(pitches, 0, encoder.size - 1),
                    (weight * asked).astype(np.float32)))
    return out


def stacked(rows):
    """Ein Stapel von Melodien: ihre Felder, mit Nullen auf die längste aufgefüllt."""
    import torch
    from torch.nn.utils.rnn import pad_sequence
    return [pad_sequence([torch.from_numpy(row[part]) for row in rows], batch_first=True) for part in range(3)]


def parted(rows):
    """Ein Stapel von Melodien als [(Felder, Anteil am Gewicht)]. Die Grafikkarte rechnet ihn am Stück, der
    Prozessor in Teilen aus ähnlich langen Melodien: Die Gradienten der Teile summieren sich zu dem des Stapels, es
    ist aber weniger aufzufüllen, und ein Teil passt in den Zwischenspeicher (halbe Rechenzeit)."""
    size = len(rows) if device().type == 'cuda' else PART
    rows = sorted(rows, key=lambda row: len(row[1]))
    parts = [rows[start:start + size] for start in range(0, len(rows), size)]
    weights = [sum(float(row[2].sum()) for row in part) for part in parts]
    return [(stacked(part), weight / sum(weights)) for part, weight in zip(parts, weights)]


def loss(network, batch):
    """Mittlere Nats je gefragtem Ton über einen Stapel (stacked), gerechnet auf dem Gerät des Netzes."""
    from torch.nn import functional as F
    place = next(network.parameters()).device
    x, y, w = (part.to(place, non_blocking=True) for part in batch)
    return (F.cross_entropy(network(x).transpose(1, 2), y, reduction='none') * w).sum() / w.sum()


def descend(network, optimizer, parts):
    """Ein Schritt an einem Stapel (parted)."""
    import torch
    optimizer.zero_grad()
    for batch, share in parts:
        (share * loss(network, batch)).backward()
    torch.nn.utils.clip_grad_norm_(network.parameters(), 1.0)
    optimizer.step()


def set_dropout(network, outside, inside):
    """Ausdünnung vor der ersten und nach der letzten Schicht und in den Schichten."""
    network.drop.p = outside
    for layer in (*network.ahead, *network.along):
        layer.self_attn.dropout = layer.dropout.p = layer.dropout1.p = layer.dropout2.p = inside


def pretrain(network, songs, shuffler):
    """Lernt an den Volksliedern: Stapel aus ähnlich langen Liedern, Lernrate nach einem Cosinus-Zeitplan."""
    import torch
    set_dropout(network, FOLK_DROPOUT, FOLK_LAYER_DROPOUT)
    order = sorted(songs, key=lambda row: len(row[1]))
    batches = [parted(order[start:start + FOLK_BATCH]) for start in range(0, len(order), FOLK_BATCH)]
    optimizer = torch.optim.AdamW(network.parameters(), FOLK_RATE, weight_decay=0.01)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, FOLK_EPOCHS * len(batches), FOLK_RATE / 30)
    network.train()
    for _ in range(FOLK_EPOCHS):
        shuffler.shuffle(batches)
        for batch in batches:
            descend(network, optimizer, batch)
            schedule.step()
    set_dropout(network, DROPOUT, LAYER_DROPOUT)


def train_network(encoder, train, tuning=None, epochs=EPOCHS, seed=0, songs=None):
    """Ein Netz. Mit Abstimmungsmelodien endet das Training, wenn sie nichts mehr gewinnen, und es gilt
    der beste Stand; ohne sie läuft es `epochs` Epochen. Returns (Netz, Epochen)."""
    import torch
    torch.manual_seed(seed)
    network, shuffler = make_network(encoder).to(device()), random.Random(seed)
    if songs:
        pretrain(network, songs, shuffler)
    optimizer = torch.optim.AdamW(network.parameters(), RATE if songs else FOLK_RATE, weight_decay=DECAY)
    order, best, state, used, waited = list(train), math.inf, None, 0, 0
    tuning = None if tuning is None else parted(tuning)
    for epoch in range(1, epochs + 1):
        network.train()
        shuffler.shuffle(order)
        for start in range(0, len(order), BATCH):
            descend(network, optimizer, parted(order[start:start + BATCH]))
        network.eval()
        if tuning is None:
            continue
        with torch.no_grad():
            value = sum(share * float(loss(network, batch)) for batch, share in tuning)
        if value < best - MIN_GAIN:
            best, state, used, waited = value, copy.deepcopy(network.state_dict()), epoch, 0
        elif (waited := waited + 1) == PATIENCE:
            break
    if tuning is not None:
        network.load_state_dict(state)
    network.eval()
    return network, used or epochs


# ====== KREUZPROBE ======

def pick(chorales, numbers):
    return [chorales.tunes[number] for number in numbers], [chorales.weights[number] for number in numbers]


def song_examples(encoder, related, held_out=()):
    """Die Volkslieder ohne Verwandte unter den Chorälen `held_out`."""
    from folk_songs import unrelated_songs
    tunes = unrelated_songs(related, held_out)
    return examples(encoder, tunes, [1.0] * len(tunes))


def hymn_examples(encoder, related, held_out=()):
    """Ebenso die Kirchenlieder."""
    from hymns import tunes
    held_out = set(held_out)
    kept = [tune for tune, numbers in zip(tunes(), related) if held_out.isdisjoint(numbers)]
    return examples(encoder, kept, [HYMN_WEIGHT] * len(kept))


def lessons(encoder, related, chorales, numbers, held_out=()):
    """Woran ein Netz lernt: (Volkslieder für das Vortraining oder None, Choräle `numbers` und Kirchenlieder).
    related: 'folk' und 'hymns' -> folk_songs.relatives je Lied (relatives_of); was fehlt, bleibt weg."""
    songs = song_examples(encoder, related['folk'], held_out) if 'folk' in related else None
    hymns = hymn_examples(encoder, related['hymns'], held_out) if 'hymns' in related else []
    return songs, examples(encoder, *pick(chorales, numbers)) + hymns


def fold_network(fold, number, related):
    """Ein Netz einer Teilung. Returns (Gewichte, Epochen)."""
    chorales, encoder = corpus(), Encoder.for_corpus()
    test, tuning, train = folds(chorales.families)[fold]
    songs, rows = lessons(encoder, related, chorales, members(train), members(test + tuning))
    network, epochs = train_network(encoder, rows, examples(encoder, *pick(chorales, members(tuning))),
                                    seed=100 * fold + number, songs=songs)
    return network_arrays([network]), epochs


def relatives_of(pool, data):
    """Die Verwandten unter den Chorälen je Lied der Sammlungen, die `data` verlangt."""
    from folk_songs import relatives, songs
    from hymns import tunes
    related = {}
    for name, collection, label in (('folk', songs, 'Volkslieder'), ('hymns', tunes, 'Kirchenlieder')):
        if data == 'all' or data == name:
            related[name] = list(pool.map(relatives, collection(), chunksize=20))
            print(f"{len(related[name])} {label}, {sum(map(bool, related[name]))} davon ähneln einer Choralmelodie")
    return related


def write_model(directory, arrays, info):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(directory / 'network.npz', **arrays)
    (directory / 'model.json').write_text(json.dumps(info, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')


def base_info(encoder):
    return {'pitches': [encoder.low, encoder.low + encoder.size - 1], 'meters': encoder.meters,
            'lengths': encoder.lengths[1:].tolist(), 'settings': settings()}


def fold_model(fold, directory, own_keys=False):
    """Das Modell einer Teilung: Netze ohne ihre Test- und Abstimmungsfamilien, Zählung ohne ihre
    Testfamilien, Mischung an den Testfamilien der anderen Teilungen (None, solange sie fehlt). own_keys: wie bei
    melody_model.load_model."""
    chorales, encoder = corpus(own_keys), Encoder.for_corpus()
    _, tuning, train = folds(chorales.families)[fold]
    info = json.loads((Path(directory) / str(fold) / 'model.json').read_text(encoding='utf-8'))
    with np.load(Path(directory) / str(fold) / 'network.npz') as arrays:
        networks = Networks(arrays, encoder)
    known = pick(chorales, members(train + tuning))
    return PitchModel(networks, CountModel(*known, pitch_range()), Habits(*known), info.get('mixture'),
                      mode_factors(*known, pitch_range()))


def fold_evidence(fold, directory):
    """{Choral: was das Modell der Teilung über ihn weiß} für ihre Testfamilien."""
    model, tunes = fold_model(fold, directory), corpus().tunes
    return {number: model.evidence(tunes[number]) for number in members(folds(corpus().families)[fold][0])}


def fit_mixture(evidence, held_out=()):
    """Gewichte der Mischung (PLACES, VOICES und TERMS) an den Chorälen aus `evidence`, ohne die in
    `held_out`. Die Exponenten der Stimmen gelten je Stelle, die Terme überall."""
    chorales, held_out = corpus(), set(held_out)
    voices, size = len(VOICES), len(PLACES) * len(VOICES)
    rows, target, weights = [], [], []
    for number, known in evidence.items():
        if number in held_out:
            continue
        tune = chorales.tunes[number]
        for slot, pitch, values in zip(tune.slots, tune.pitches, known):
            if slot.left:
                row, place = np.zeros((size + len(TERMS), values.shape[1])), place_number(slot)
                row[place * voices:(place + 1) * voices], row[size:] = values[:voices], values[voices:]
                rows.append(row)
                target.append(row[:, pitch - pitch_range()[0]])
                weights.append(chorales.weights[number])
    start = np.concatenate([np.full(size, 1 / voices), np.zeros(len(TERMS))])
    ridge = np.concatenate([np.full(size, MIXTURE_RIDGE), np.full(len(TERMS), TERM_RIDGE)])
    e = fit_weights(np.array(rows), np.array(target), weights, start, ridge)
    return np.hstack([e[:size].reshape(len(PLACES), voices), np.tile(e[size:], (len(PLACES), 1))])


def measure_fold(fold, directory, evidence):
    """Passt die Mischung einer Teilung an und misst sie. Returns je Testfamilie (Bits, Töne), gewichtet."""
    chorales, path = corpus(), Path(directory) / str(fold) / 'model.json'
    test = folds(chorales.families)[fold][0]
    info = json.loads(path.read_text(encoding='utf-8'))
    info['mixture'] = fit_mixture(evidence, members(test)).tolist()
    path.write_text(json.dumps(info, indent=1) + '\n', encoding='utf-8')
    model, rows = fold_model(fold, directory), []
    for family in test:
        bits = [(chorales.weights[number], model.bits(chorales.tunes[number], evidence[number])) for number in family]
        rows.append((sum(weight * row.sum() for weight, row in bits), sum(weight * len(row) for weight, row in bits)))
    return rows


def difference_range(a, b, notes, samples=4000):
    """5- bis 95-%-Bereich von a - b (Bits je Ton) über gezogene Melodiefamilien."""
    a, b, notes = map(np.asarray, (a, b, notes))
    draws = np.random.default_rng(0).integers(0, len(notes), (samples, len(notes)))
    return np.percentile((a - b)[draws].sum(1) / notes[draws].sum(1), (5, 95))


def cross_validate(directory, processes, data='all'):
    """Trainiert die Netze aller Teilungen und misst sie (measure_folds)."""
    encoder = Encoder.for_corpus()
    with workers(processes) as pool:
        related = relatives_of(pool, data)
    print(f"{FOLDS * NETWORKS} Netze lernen auf: {device()}", flush=True)
    with workers(processes, training=True) as pool:
        jobs = {fold: [pool.submit(fold_network, fold, number, related) for number in range(NETWORKS)]
                for fold in range(FOLDS)}
        for fold, parts in jobs.items():
            arrays, epochs = zip(*(job.result() for job in parts))
            write_model(Path(directory) / str(fold), {name: np.concatenate([part[name] for part in arrays])
                                                      for name in arrays[0]}, {**base_info(encoder), 'epochs': epochs})
    return measure_folds(directory)


def measure_folds(directory):
    """Passt die Mischungen an und misst alle Teilungen. Schreibt measured.json nach `directory`: Bits je
    Familie, mittlere Epochenzahl und die Mischung für das Modell für den Gebrauch."""
    with workers(FOLDS) as pool:
        evidence = {}
        for part in pool.map(fold_evidence, range(FOLDS), [directory] * FOLDS):
            evidence.update(part)
        final = pool.submit(fit_mixture, evidence)
        rows = [row for part in pool.map(measure_fold, range(FOLDS), [directory] * FOLDS, [evidence] * FOLDS)
                for row in part]
        mixture = final.result()
    epochs = [number for fold in range(FOLDS) for number in
              json.loads((Path(directory) / str(fold) / 'model.json').read_text(encoding='utf-8'))['epochs']]
    measured = {'bits': sum(bits for bits, _ in rows) / sum(notes for _, notes in rows), 'families': rows,
                'epochs': statistics.mean(epochs), 'mixture': mixture.tolist()}
    (Path(directory) / 'measured.json').write_text(json.dumps(measured, indent=1) + '\n', encoding='utf-8')
    print(f"{len(rows)} Melodiefamilien, jede ohne sie gelernt: {measured['bits']:.3f} Bits je Ton")
    print(f"Epochen je Netz: {min(epochs)} bis {max(epochs)}, Mittel {measured['epochs']:.1f}")
    print(f"{'Exponenten':20}" + ''.join(f"{name:>12}" for name in VOICES))
    for place, row in zip(PLACES, mixture):
        print(f"  {place:18}" + ''.join(f"{value:12.2f}" for value in row[:len(VOICES)]))
    print("Terme: " + ', '.join(f"{name} {value:+.2f}" for name, value in zip(TERMS, mixture[0, len(VOICES):])))
    return measured


# ====== MODELL FÜR DEN GEBRAUCH ======

def final_network(number, epochs, related):
    chorales, encoder = corpus(), Encoder.for_corpus()
    songs, rows = lessons(encoder, related, chorales, range(len(chorales.tunes)))
    network, _ = train_network(encoder, rows, epochs=epochs, seed=1000 + number, songs=songs)
    return network_arrays([network])


def renew_mixture(out, folds_dir):
    """Schreibt die Mischung der Kreuzprobe in ein fertiges Modell. Die Gewichte der Auswahl gelten danach nicht
    mehr und fallen weg (melody_selection.py --calibrate)."""
    measured = json.loads((Path(folds_dir) / 'measured.json').read_text(encoding='utf-8'))
    path = Path(out) / 'model.json'
    info = json.loads(path.read_text(encoding='utf-8'))
    info.pop('selection', None)
    info |= {'mixture': np.round(measured['mixture'], 6).tolist(), 'cross_validated_bits': round(measured['bits'], 4)}
    path.write_text(json.dumps(info, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(f"Mischung übernommen: {path}")


def train_final(out, folds_dir, processes, data='all'):
    measured = json.loads((Path(folds_dir) / 'measured.json').read_text(encoding='utf-8'))
    epochs = round(measured['epochs'])
    with workers(processes) as pool:
        related = relatives_of(pool, data)
    print(f"{NETWORKS} Netze lernen auf: {device()}", flush=True)
    with workers(processes, training=True) as pool:
        parts = [job.result() for job in [pool.submit(final_network, number, epochs, related)
                                          for number in range(NETWORKS)]]
    write_model(out, {name: np.concatenate([part[name] for part in parts]) for name in parts[0]}, {
        **base_info(Encoder.for_corpus()), 'mixture': np.round(measured['mixture'], 6).tolist(), 'epochs': epochs,
        'trained_on': data, 'data_file': C.RAW_DATA_FILE, 'cross_validated_bits': round(measured['bits'], 4)})
    print(f"{NETWORKS} Netze, je {epochs} Epochen an {len(corpus().tunes)} Chorälen: {out}/")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Trainiert und misst das Melodiemodell")
    parser.add_argument('--evaluate', action='store_true', help="Kreuzprobe über Melodiefamilien")
    parser.add_argument('--mixture-only', action='store_true',
                        help="vorhandene Netze behalten und nur die Mischung bestimmen (mit --evaluate) oder "
                             "aus der Kreuzprobe übernehmen")
    parser.add_argument('--data', choices=DATA, default='all',
                        help="woran die Netze lernen: all (Volkslieder, Choräle und Kirchenlieder), folk (ohne "
                             "Kirchenlieder), chorales (nur Bachs Choräle); Standard: %(default)s")
    parser.add_argument('--folds-dir', help=f"Modelle der Teilungen (Standard: {FOLDS_DIR}, mit --data folk oder "
                                            f"chorales mit diesem Zusatz)")
    parser.add_argument('--out', default=C.MELODY_MODEL_DIR, help="Verzeichnis des Modells (Standard: %(default)s)")
    parser.add_argument('--processes', type=int, default=os.cpu_count(), help="Prozesse (Standard: %(default)s)")
    parser.add_argument('--set', action='append', default=[], metavar='NAME=WERT',
                        help="Größe des Netzes oder Training ändern: " + ', '.join(SETTINGS))
    args = parser.parse_args(argv)
    if args.set and not (args.folds_dir and (args.evaluate or args.out != C.MELODY_MODEL_DIR)):
        parser.error("Mit --set brauchen die Ergebnisse eigene Verzeichnisse: --folds-dir und, ohne --evaluate, --out")
    change(C.parse_overrides(args.set, SETTINGS))
    folds_dir = args.folds_dir or FOLDS_DIR + DATA[args.data]
    if args.evaluate:
        if args.mixture_only:
            measure_folds(folds_dir)
        else:
            cross_validate(folds_dir, args.processes, args.data)
        return
    if not (Path(folds_dir) / 'measured.json').exists():
        parser.error(f"In {folds_dir}/ fehlt die Kreuzprobe; sie bestimmt Epochen und Exponenten: erst --evaluate")
    if args.mixture_only:
        renew_mixture(args.out, folds_dir)
        return
    train_final(args.out, folds_dir, args.processes, args.data)


if __name__ == '__main__':
    main()
