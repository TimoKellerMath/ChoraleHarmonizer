"""Harmonische Analyse eines Satzes: Stufen je Schlag und die Schlüsse der Zeilen.

Grundlage ist das Notenbild aus notation.read_chorale: der Klang jedes
Schlags ('harmony': Grundton, Klangklasse, Basston) und die Fermaten des
Soprans. Daraus entstehen

  - die Stufen unter dem Bass im Notenbild (degree_rows),
  - die Schlussformeln an den Fermaten (line_endings),
  - die Übersicht analyse.txt, die Bachs Satz und die eigenen Fassungen Zeile
    für Zeile nebeneinanderstellt (comparison).

Es ist eine Stufenanalyse in der Tonart des Tonart-Tokens, mit den Ziffern
des Generalbasses (harmony.roman_numeral). Sie liest jeden Schlag für sich
und kennt keine Ausweichungen: Die Dominante der Dominante heißt 'II', nicht
'V/V'. Was sie nicht sicher benennen kann, lässt sie leer: einen Schlag ohne
Terzklang und einen Zeilenschluss, der in keine der vier Schlussformeln passt
(harmony.cadence_type).

Reines Python ohne torch und ohne music21.
"""

from harmony import CHURCH_MODES, cadence_type, key_name, note_name, roman_numeral

NO_CHORD = '·'     # Schlag ohne Terzklang (Vorhalt, Durchgang, weniger als drei Stimmen)
LOOK_BACK = 2      # so viele Schläge vor dem Schlussklang wird der Klang davor gesucht


# ====== STUFEN ======

def numeral(chord, layout):
    """Klang (Grundton, Klangklasse, Basston) -> (Stufe, Zeichen, Ziffern) in
    der Tonart des Satzes."""
    root, name, bass = chord
    return roman_numeral(name, root, bass, layout['tonic'], layout['mode'])


def numeral_text(chord, layout):
    """Klang -> 'V65', 'viio6', 'iiø65'; NO_CHORD für None."""
    return ''.join(numeral(chord, layout)) if chord is not None else NO_CHORD


def has_key(layout):
    return layout.get('tonic') is not None


def degree_rows(layout):
    """Stufen fürs Notenbild: je Takt die Abschnitte (Länge in Sechzehnteln,
    (Stufe, Zeichen, Ziffern) oder None), ein Abschnitt je Schlag. Eine Stufe
    steht nur dort, wo sie sich gegenüber der zuletzt genannten ändert. Leer
    ohne Tonart-Token."""
    if not has_key(layout):
        return []
    out, last = [], None
    for segments in layout['harmony']:
        row = []
        for length, chord in segments:
            label = numeral(chord, layout) if chord is not None else None
            if label == last:
                label = None
            elif label is not None:
                last = label
            row.append((length, label))
        out.append(row)
    return out


def beats(layout):
    """Die Schläge des ganzen Satzes: [(Rasterstelle, Länge, Klang oder None)]."""
    out, step = [], 0
    for segments in layout['harmony']:
        for length, chord in segments:
            out.append((step, length, chord))
            step += length
    return out


# ====== ZEILEN UND IHRE SCHLÜSSE ======

def line_spans(layout):
    """Die Zeilen des Chorals als (Beginn, Ende) in Rasterstellen: Eine Zeile
    reicht bis zum Ende des Tons unter der Fermate. Was nach der letzten
    Fermate noch klingt, ist eine weitere Zeile."""
    total = sum(layout['bars'])
    spans, begin = [], 0
    for start, length in layout['fermatas']:
        spans.append((begin, start + length))
        begin = start + length
    if begin < total:
        spans.append((begin, total))
    return spans


def line_endings(layout):
    """Der Schluss jeder Zeile: [{'step', 'before', 'final', 'cadence'}].

    final:   der Klang, mit dem die Zeile endet: der letzte Terzklang unter
             ihrem Schlusston (Bach bewegt die Unterstimmen manchmal unter der
             Fermate weiter); None, wenn dort keiner steht
    before:  der Klang davor, höchstens LOOK_BACK Schläge zurück und in
             derselben Zeile; sonst None
    cadence: Schlussformel nach harmony.cadence_type ('' ohne Tonart-Token)
    step:    Rasterstelle des Schlags, auf dem der Schlussklang eintritt,
             frühestens der, auf dem der Schlusston einsetzt
    """
    grid = beats(layout)
    sung = sorted(layout['onsets'])
    out = []
    for begin, end in line_spans(layout):
        last_onset = max((step for step in sung if begin <= step < end), default=begin)
        inside = [i for i, (step, length, _) in enumerate(grid) if step < end and step + length > last_onset]
        named = [i for i in inside if grid[i][2] is not None]
        final = before = None
        step = grid[inside[0]][0] if inside else last_onset
        if named:
            first = named[-1]
            final = grid[first][2]
            while first > 0 and grid[first - 1][2] == final:
                first -= 1
            step = max(step, grid[first][0])
            for i in range(first - 1, max(first - 1 - LOOK_BACK, -1), -1):
                if grid[i][0] < begin:
                    break
                if grid[i][2] is not None:
                    before = grid[i][2]
                    break
        cadence = cadence_type(before, final, layout['tonic'], layout['mode']) if has_key(layout) else ''
        out.append({'step': step, 'before': before, 'final': final, 'cadence': cadence})
    return out


def key_text(layout):
    """Die Tonart eines Notenbilds in Worten: 'h-Moll'; bei einer
    Kirchentonart mit der Dur- oder Molltonart, in der die Stufen gelesen
    sind: 'fis-phrygisch (Stufen in h-Moll)'."""
    tonal = key_name(layout['tonic'], layout['mode'])
    if layout.get('key_mode') in CHURCH_MODES:
        return f"{key_name(layout['final'], layout['key_mode'])} (Stufen in {tonal})"
    return tonal


def church_mode_note(layout):
    """Ein Satz für die Legende, wenn der Choral in einer Kirchentonart steht:
    wie die Stufen dann zu lesen sind; '' sonst."""
    mode = layout.get('key_mode')
    if not has_key(layout) or mode not in CHURCH_MODES:
        return ''
    name, tonal = key_name(layout['final'], mode), key_name(layout['tonic'], layout['mode'])
    final = note_name(layout['final'], layout['signature'])
    if mode == 'dorian':
        return (f'Der Choral steht in {name}: Die Stufen sind in {tonal} gelesen, die sechste Stufe ist hier '
                f'meist die große.')
    return (f'Der Choral steht in {name}: Die Stufen sind in {tonal} gelesen, sein Grundton {final} ist dort '
            f'die V. Stufe.')


def off_tonic_close(layout):
    """Wo ein Satz schließt, wenn es nicht der Grundton seiner Tonart ist:
    'III (D-Dur)'; '' sonst. In einer Kirchentonart ist der Grundton die
    V. Stufe der Tonart, in der die Stufen gelesen sind.

    Ist die Tonart am Satz gemessen (bach_chorales.measured_key), schließt
    Bachs Satz immer auf ihrem Grundton, und die Angabe trifft nur Sätze des
    Modells. Die Datendateien mit geschätzter Tonart (config.LEGACY_DATA_FILE,
    config.ESTIMATED_KEYS_DATA_FILE) kennen nur Dur und Moll. Dort schließt bei Bach jeder sechste Choral
    neben der Tonika, und die Klammer sagt, was dahintersteckt: Meist steht
    die Melodie in einer Kirchentonart, und ihr Grundton ist die fünfte Stufe
    der geschätzten Tonart (in Moll phrygisch, in Dur mixolydisch). Oder die
    Schätzung trifft den Satz nicht und nennt die Durparallele, die
    Mollparallele oder die Tonart eine Quinte höher."""
    if not has_key(layout):
        return ''
    endings = line_endings(layout)
    final = endings[-1]['final'] if endings else None
    home = layout.get('final', layout['tonic'])
    if final is None or final[0] == home:
        return ''
    root, name, _ = final
    text = numeral_text(final, layout)
    if name not in ('Dur', 'Moll'):
        return text
    signature, minor = layout['signature'], layout['mode'] == 'minor'
    chord = key_name(root, 'major' if name == 'Dur' else 'minor', signature)
    if layout.get('key_mode') in CHURCH_MODES:
        return f'{text} ({chord})'
    step = (root - layout['tonic']) % 12
    if name == 'Dur' and step == 7:
        reading = 'phrygisch' if minor else 'mixolydisch'
        return f'{text} ({chord}; {reading} gelesen ist {note_name(root, signature)} der Grundton)'
    if (name == 'Dur' and step == (3 if minor else 5)) or (name == 'Moll' and step == 9 and not minor):
        return f'{text} ({chord}, eher die Tonart des Satzes)'
    if name == 'Dur' and step == 9 and not minor:
        return f"{text} ({chord}; der Satz steht eher in {key_name(root, 'minor', signature)})"
    return f'{text} ({chord})'


def cadence_rows(layout):
    """Schlussformeln fürs Notenbild: je Takt die Abschnitte (Länge, Kürzel
    oder None), das Kürzel auf dem Schlag, auf dem der Schlussklang der Zeile
    eintritt."""
    labels = {ending['step']: ending['cadence'] for ending in line_endings(layout) if ending['cadence']}
    out, step = [], 0
    for segments in layout['harmony']:
        row = []
        for length, _ in segments:
            row.append((length, labels.get(step)))
            step += length
        out.append(row)
    return out


def line_texts(layout):
    """Der Text jeder Zeile (erste Textzeile), Silben zu Wörtern gefügt; ''
    für eine Zeile ohne Text. Leer, wenn der Satz keinen Text hat."""
    if not layout.get('lyrics'):
        return []
    row, onsets = layout['lyrics'][0], layout['onsets']
    out = []
    for begin, end in line_spans(layout):
        words, word = [], ''
        for syllable, step in zip(row, onsets):
            if not begin <= step < end or syllable == '_':
                continue
            word += syllable.rstrip('-').replace('_', ' ')
            if not syllable.endswith('-'):
                words.append(word)
                word = ''
        out.append(' '.join(words + ([word] if word else [])))
    return out


# ====== ÜBERSICHT ======

def ending_text(ending, layout):
    """'V–I  GS', 'iv6–V  HS', '·–III': die beiden letzten Klänge einer Zeile
    und ihre Schlussformel."""
    if not has_key(layout):
        return ''
    text = f"{numeral_text(ending['before'], layout)}–{numeral_text(ending['final'], layout)}"
    return f"{text}  {ending['cadence']}" if ending['cadence'] else text


def line_degrees(layout, unsure=()):
    """Die Stufen jeder Zeile als Text, ein Eintrag je Schlag, Taktstriche als
    '|': ['i V6 i | iv6 V', ...]. unsure: Rasterstellen, deren Stufe ein '?'
    bekommt (implied_harmony.py)."""
    bar_starts, step = set(), 0
    for length in layout['bars']:
        bar_starts.add(step)
        step += length
    out = []
    for begin, end in line_spans(layout):
        items = []
        for step, _, chord in beats(layout):
            if begin <= step < end:
                if step in bar_starts and items:
                    items.append('|')
                items.append(numeral_text(chord, layout) + ('?' if step in unsure else ''))
        out.append(' '.join(items))
    return out


LEGEND = (
    "Stufen in der Tonart des Chorals, mit den Ziffern des Generalbasses. Kleinbuchstaben heißen Mollterz,",
    "o vermindert, ø halbvermindert, + übermäßig, maj große Septime. Jeder Schlag ist für sich gelesen;",
    "Ausweichungen sind nicht erkannt: Die Dominante der Dominante heißt II. " + NO_CHORD + " ist ein Schlag ohne Terzklang.",
    "Schlussformeln: GS Ganzschluss (Dominante und Tonika in Grundstellung; in Klammern die Stufe, wenn er nicht",
    "auf der Tonika steht), HS Halbschluss (die Zeile endet auf der Dominante), TS Trugschluss (V–VI),",
    "PS Plagalschluss (IV–I). Kein Kürzel: keine dieser Formeln.",
    "Kirchentonarten: Steht ein Choral dorisch, phrygisch oder mixolydisch, sind die Stufen in der Dur- oder",
    "Molltonart gelesen, die dabeisteht: dorisch in Moll auf demselben Grundton, phrygisch und mixolydisch in",
    "der Tonart eine Quarte höher: Der Choral schließt dann auf deren V. Stufe, und dieser Schluss heißt hier HS.",
    "Bei Sätzen zu einer Datendatei mit geschätzter Tonart (nur Dur und Moll) zeigt sich die Kirchentonart daran,",
    "dass Bachs Satz auf V schließt; schließt er auf einer anderen Stufe, trifft die Schätzung den Satz nicht.",
)


def comparison(versions, degrees=True):
    """Stellt mehrere Sätze derselben Melodie Zeile für Zeile nebeneinander.

    versions: [(Name, Notenbild aus notation.read_chorale)], Bachs Satz zuerst,
              wenn es ihn gibt
    degrees:  auch die Stufen aller Schläge, Zeile für Zeile
    Returns: Textzeilen: die Schlüsse der Zeilen als Tabelle (je Fassung der
    Klang davor, der Schlussklang und die Schlussformel), darunter, wie oft
    der Schlussklang auf derselben Stufe steht wie in der ersten Fassung und
    welche Fassungen nicht auf dem Grundton der Tonart schließen
    (off_tonic_close).
    Leer ohne Tonart-Token. Was die Zeichen bedeuten, sagt LEGEND."""
    if not versions or not has_key(versions[0][1]):
        return []
    names = [name for name, _ in versions]
    first = versions[0][1]
    texts = line_texts(first)
    endings = [line_endings(layout) for _, layout in versions]
    cells = [[ending_text(ending, layout) for ending in column] for column, (_, layout) in zip(endings, versions)]
    lines = len(endings[0])
    widths = [max([len(name)] + [len(cell) for cell in column]) for name, column in zip(names, cells)]
    text_width = max([len('Text')] + [len(text) for text in texts]) if texts else 0

    def row(number, text, columns):
        left = f'  {number:<5} ' + (f'{text:<{text_width}}  ' if texts else '')
        return (left + '  '.join(f'{cell:<{width}}' for cell, width in zip(columns, widths))).rstrip()

    out = [f"Zeilenschlüsse in {key_text(first)}: Klang davor – Schlussklang, Schlussformel",
           row('Zeile', 'Text', names)]
    for number in range(lines):
        out.append(row(number + 1, texts[number] if texts else '',
                       [column[number] if number < len(column) else '' for column in cells]))
    if len(versions) > 1:
        def degree(ending, layout):
            return numeral(ending['final'], layout)[0] if ending['final'] is not None else None
        reference = [degree(ending, first) for ending in endings[0]]
        counts = []
        for name, column, (_, layout) in list(zip(names, endings, versions))[1:]:
            same = sum(1 for ending, wanted in zip(column, reference)
                       if wanted is not None and degree(ending, layout) == wanted)
            counts.append(f'{name} {same} von {lines}')
        out.append(f"  Schlussklang auf derselben Stufe wie bei {names[0]}: {', '.join(counts)}")
    elsewhere = [f'{name} auf {close}' for name, close in
                 ((name, off_tonic_close(layout)) for name, layout in versions) if close]
    if elsewhere:
        out.append(f"  Nicht auf dem Grundton der Tonart schließen: {', '.join(elsewhere)}")
    if not degrees:
        return out
    out += ['', f'Stufen je Schlag ({NO_CHORD} kein Terzklang, | Taktstrich)']
    width = max(len(name) for name in names)
    columns = [line_degrees(layout) for _, layout in versions]
    for number in range(lines):
        out.append(f'  Zeile {number + 1}' + (f': {texts[number]}' if texts and texts[number] else ''))
        for name, column in zip(names, columns):
            if number < len(column):
                out.append(f'    {name:<{width}}  {column[number]}')
    return out
