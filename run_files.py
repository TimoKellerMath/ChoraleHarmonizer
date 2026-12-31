"""Die Dateien eines Laufs.

Ein Verzeichnis unter output/ enthält je Fassung eines Satzes Noten und Klang (export_setting), dazu

    saetze.json   die Sätze als Token-Folgen, aus denen sich alles andere wieder berechnen lässt (write_settings)
    analyse.txt   dieselben Sätze harmonisch nebeneinander (write_analysis)

Geschrieben werden sie von chorale_harmonizer.py (generation.write_test_outputs) und von der Oberfläche, wenn sie einen
geänderten Satz sichert (workbench.py). Das geht ohne torch.
"""

import json
from pathlib import Path

import config as C
from analysis import LEGEND
from notation import compare_versions, export_chorale
from token_format import lower_voices

FILE_KINDS = ('pdf', 'mp3', 'mid', 'mxl', 'ly')     # was es zu einer Fassung geben kann


def version_stem(name, label):
    """Anfang der Dateinamen einer Fassung: '1-Bach', '1-ChoraleHarmonizer-ausgewogen'. name: der Choral im Lauf; label:
    'Bach', das Preset oder None."""
    return f'{name}-Bach' if label == 'Bach' else f'{name}-ChoraleHarmonizer' + (f'-{label}' if label else '')


def export_setting(source, setting, path, info=None, by='ChoraleHarmonizer', play_repeats=None):
    """Schreibt eine Fassung als MIDI, MusicXML, LilyPond, PDF und MP3 nach path.*; ein Fehler dabei kommt nur in die
    Ausgabe und hält den Lauf nicht auf.

    info: der Eintrag des Chorals (data_prep.chorale_infos) oder einer eigenen Melodie (melody_input.melody_entry) oder
    None; by: von wem der Satz ist; play_repeats: wie bei notation.export_chorale."""
    heading = {'title': info['title'], 'composer': f'Satz: {by}', 'text': info.get('text'),
               'subtitle': f"BWV {info['bwv']}" if 'bwv' in info else info.get('subtitle'),
               'repeats': info.get('repeats')} if info else {}
    try:
        export_chorale(source, lower_voices(setting), str(path), **heading, play_repeats=play_repeats)
    except Exception as error:
        print(error)


def analysis_rows(source, versions, text=None):
    """Die Fassungen eines Chorals harmonisch nebeneinander -> (nur die Schlüsse der Zeilen, alles); beides leer, wenn sie
    sich nicht vergleichen lassen. versions: [(Name, Satz)], Bachs Satz zuerst; text: der Liedtext."""
    try:
        return compare_versions(source, versions, text, degrees=False), compare_versions(source, versions, text)
    except Exception as error:
        print(error)
        return [], []


def write_analysis(directory, chorales, model_dir):
    """Schreibt analyse.txt. chorales: [(Überschrift, Zeilen aus analysis_rows)]"""
    rows = [f'Harmonische Analyse der Sätze in diesem Verzeichnis (Modell {model_dir})', '', *LEGEND, '', '']
    for heading, own in chorales:
        rows += [heading, '', *own, '', '']
    (Path(directory) / 'analyse.txt').write_text('\n'.join(rows).rstrip('\n') + '\n', encoding='utf-8')


def write_settings(directory, meta, chorales):
    """Schreibt saetze.json. meta: 'model_dir', 'data_file', 'presets', 'seed' und 'overrides' des Laufs; chorales: je
    Choral 'index', 'name', 'src', 'bach', 'outs', 'files' und was sonst über ihn bekannt ist."""
    with open(Path(directory) / 'saetze.json', 'w', encoding='utf-8') as handle:
        json.dump({'meta': meta, 'chorales': chorales}, handle, ensure_ascii=False, indent=1)


def exported_kinds():
    """Welche Arten von Dateien eine Fassung nach config.py bekommt, zum Vorlesen: '.mid, .mxl, .pdf'."""
    from audio import musescore_binary
    return ', '.join(['.mid', '.mxl'] + ['.ly'] * bool(C.EXPORT_LILYPOND or C.EXPORT_PDF) + ['.pdf'] * bool(C.EXPORT_PDF)
                     + ['.mp3'] * bool(C.EXPORT_MP3 and musescore_binary()))
