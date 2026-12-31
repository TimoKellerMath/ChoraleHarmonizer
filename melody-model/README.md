# The model that invents chorale melodies

`compose.py` and the graphical interface load it from here. How a melody is
made is described in the [README](../README.md#inventing-melodies) of the
project, what was measured in [docs/results.md](../docs/results.md).

| File | Content |
|---|---|
| `network.npz` | the weights of five transformers with 501,519 parameters each, in single precision, under the names they have in PyTorch; the first axis counts the networks |
| `model.json` | the weights with which networks, tables and correction terms are combined (`mixture`), the weights of the choice among the candidates (`selection`: weight, middle and spread of each figure), the settings of the training, and the result of the cross-validation in bits per note |
| `types.json` | for each of the types `eingaengig`, `schlicht` and `ausdrucksvoll`: the index it shifts (`index`), its own weights of the choice (`selection`), and what they were determined for (`valid_for`: the rules of the type, and `model.json` by its SHA-256). They are refused if either has changed |

The tables counted on the chorales are not stored: the program counts them
when it loads the model, from the data file named in `config.py`.

**Trained on** 6,969 of the folk songs in `folk-songs/`, then on the 366
chorales in `bach-chorales/` and, with a small weight, on 166 of the hymns in
`hymns/`. To train it again:

```bash
python train_melody_model.py --evaluate     # cross-validation; fixes the number of epochs and the mixture
python train_melody_model.py                # writes this directory
python melody_selection.py --calibrate      # the weights of the choice
python melody_selection.py --calibrate-types --folds DIRECTORY    # those of the three types (types.json)
```

`DIRECTORY` holds the models of the cross-validation. They say how many bits
per note the chorales take, which is part of the index of `eingaengig`; no
folk song goes into these weights. The training runs on the GPU if there is
one. Other weights give other melodies for the same call. Tests in `tests.py`
hold eight melodies of this model. They are skipped with another model, and
those of the types fail with a new `types.json` until it is entered there.

**License.** The MIT License of this repository does not cover these
files. They were trained on hymns under
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) and on
folk songs whose legal status is unclear and which music21 may distribute for
non-commercial use only (see [hymns/README.md](../hymns/README.md) and
[folk-songs/README.md](../folk-songs/README.md)). They are therefore under
CC BY-NC-SA 4.0 as well. `python train_melody_model.py --data chorales` trains
a model without either collection.
