"""Tonarten, Schreibweise, Klangklassen, Stufen und Schlussformeln — gemeinsame Musiktheorie-Bausteine.

Ohne Abhängigkeit von den übrigen Modulen; benutzt von rules.py (Satzregeln),
generation.py (Suche), bach_likeness.py (Kennzahlen), notation.py (Notenbild)
und analysis.py (harmonische Analyse).
"""

NOTE_BASE = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}


def name_to_midi(name):
    """Notenname im music21-Stil ('B-3', 'C#4') -> MIDI-Nummer; None, wenn
    der Text kein Notenname ist."""
    try:
        acc = 0
        j = 1
        while j < len(name) and name[j] in '#-':
            acc += 1 if name[j] == '#' else -1
            j += 1
        return (int(name[j:]) + 1) * 12 + NOTE_BASE[name[0]] + acc
    except (KeyError, ValueError, IndexError):
        return None


# ====== TONART ======

# Das Tonart-Token der Quelle nennt Grundton und Modus: "G:major", "B-:minor",
# "F#:phrygian". Neben Dur und Moll gibt es die drei Kirchentonarten, in denen
# Bach Choräle setzt. Der Grundton ist der, auf dem der Choral schließt (die
# Finalis). Je Modus:
#   - wo der Grundton in der Dur-Leiter mit demselben Tonvorrat liegt
#     (Halbtöne über deren Grundton): Daraus folgt die Vorzeichnung;
#   - die tonale Lesart, also die Dur- oder Molltonart, in der sich Bachs Satz
#     lesen lässt: (Halbtöne vom Grundton zu ihrer Tonika, Tongeschlecht).
#     Dorisch liest sich als Moll auf demselben Grundton (mit großer Sexte),
#     phrygisch als die Molltonart eine Quarte höher (der Choral schließt auf
#     ihrer Dominante), mixolydisch als die Durtonart eine Quarte höher.
MODES = {
    'major': (0, (0, 'major')),
    'minor': (9, (0, 'minor')),
    'dorian': (2, (0, 'minor')),
    'phrygian': (4, (5, 'minor')),
    'mixolydian': (7, (5, 'major')),
}
CHURCH_MODES = ('dorian', 'phrygian', 'mixolydian')
MAJOR_SCALE = (0, 2, 4, 5, 7, 9, 11)


def parse_mode(source):
    """Tonart-Token der Quellsequenz, wie es dasteht: (Tonklasse des Grundtons
    0..11, Modus) bzw. (None, None). "F#:phrygian" -> (6, 'phrygian')."""
    tok = next((t for t in source.split() if ':' in t), None)
    if tok is None:
        return None, None
    name, _, mode = tok.partition(':')
    if not name or name[0] not in NOTE_BASE:
        return None, None
    pc = NOTE_BASE[name[0]]
    for ch in name[1:]:
        pc += 1 if ch == '#' else -1 if ch == '-' else 0
    return pc % 12, mode


def tonal_key(final_pc, mode):
    """Tonale Lesart einer Tonart: (Tonika-Tonklasse, 'major'|'minor'). Dur
    und Moll bleiben, was sie sind; fis-phrygisch -> h-Moll, G-mixolydisch ->
    C-Dur, d-dorisch -> d-Moll."""
    if mode not in MODES:
        return final_pc, mode
    shift, quality = MODES[mode][1]
    return (final_pc + shift) % 12, quality


def parse_key(source):
    """Die Dur- oder Molltonart, auf die sich Stufen, Satzregeln und
    Statistiken beziehen: (Tonika-Tonklasse 0..11, 'major'|'minor') bzw.
    (None, None). Bei einer Kirchentonart ist das ihre tonale Lesart
    (tonal_key); was im Token steht, liefert parse_mode."""
    final, mode = parse_mode(source)
    return (None, None) if final is None else tonal_key(final, mode)


# Vorzeichnung der Dur-Tonart je Tonika-Tonklasse: Zahl der Kreuze (negativ: Bes).
# Bei enharmonisch doppeldeutigen Tonarten die mit weniger Vorzeichen (Des statt
# Cis, As statt Gis); Fis-Dur/dis-Moll bekommen Kreuze.
_MAJOR_SIGNATURE = {0: 0, 1: -5, 2: 2, 3: -3, 4: 4, 5: -1, 6: 6, 7: 1, 8: -4, 9: 3, 10: -2, 11: 5}


def key_signature(tonic_pc, mode):
    """Zahl der Kreuze (positiv) bzw. Bes (negativ) der Tonart; Moll und die
    Kirchentonarten bekommen die Vorzeichnung der Durtonart mit demselben
    Tonvorrat. Der Wert ist zugleich die Position des Dur-Grundtons auf der
    Quintenreihe (C = 0, G = 1, F = -1, ...)."""
    degree = MODES[mode][0] if mode in MODES else 0
    return _MAJOR_SIGNATURE[(tonic_pc - degree) % 12]


def key_token(final_pc, mode):
    """Tonart-Token aus Grundton und Modus: (6, 'phrygian') -> "F#:phrygian".
    Der Grundton heißt, wie er in der Vorzeichnung der Tonart geschrieben
    wird ("B-:minor", "D#:minor", "A-:major")."""
    letter, alter = spell_pitch_class(final_pc % 12, key_signature(final_pc, mode))
    return f"{letter}{'#' * alter if alter > 0 else '-' * -alter}:{mode}"


def key_pitch_classes(final_pc, mode):
    """Tonvorrat einer Tonart als Menge von Tonklassen: die sieben Töne ihrer
    Leiter, bei Mollterz dazu der Leitton ihrer tonalen Lesart (in a-Moll und
    a-dorisch gis, in e-phrygisch ebenfalls gis: der Leitton von a-Moll)."""
    major_tonic = final_pc - MODES[mode][0]
    pcs = {(major_tonic + step) % 12 for step in MAJOR_SCALE}
    tonic, quality = tonal_key(final_pc, mode)
    if quality == 'minor':
        pcs.add((tonic - 1) % 12)
    return frozenset(pcs)


# ====== SCHREIBWEISE ======

def spell_pitch_class(pc, signature):
    """Tonklasse -> (Stammton 'C'..'B', Alteration in Halbtönen) passend zur
    Vorzeichnung.

    Der Datensatz kennt nur zwölf feste Notennamen (C#, E-, F#, G#, B-). Die
    Schreibweise wird deshalb aus der Tonart bestimmt: zwölf aufeinander
    folgende Plätze der Quintenreihe, von der kleinen Septime der Durtonart
    (zwei Plätze unter dem Grundton) bis zur erhöhten zweiten Stufe (neun
    darüber). Das deckt die leitereigenen Töne ab, dazu die Leittöne der
    Nebenstufen (in C-Dur/a-Moll: fis, cis, gis, dis) und auf der B-Seite den
    einen Ton, den Bach am häufigsten erniedrigt (b)."""
    low = signature - 2
    position = (7 * pc - low) % 12 + low          # Platz auf der Quintenreihe (C = 0)
    return 'FCGDAEB'[(position + 1) % 7], (position + 1) // 7


def note_name(pc, signature):
    """Deutscher Name einer Tonklasse, geschrieben wie es zur Vorzeichnung
    passt: 'fis', 'b', 'h', 'es'."""
    letter, alter = spell_pitch_class(pc, signature)
    if letter == 'B':
        return {-1: 'b', 0: 'h', 1: 'his'}[alter]
    if alter < 0:
        return letter.lower() + ('s' if letter in 'EA' else 'es')
    return letter.lower() + 'is' * alter


_MODE_NAMES = {'major': 'Dur', 'minor': 'Moll', 'dorian': 'dorisch', 'phrygian': 'phrygisch',
               'mixolydian': 'mixolydisch'}


def key_name(tonic_pc, mode, signature=None):
    """Deutscher Name der Tonart: 'h-Moll', 'B-Dur', 'fis-Moll', 'Es-Dur',
    'fis-phrygisch', 'd-dorisch', 'G-mixolydisch' (klein bei Mollterz).
    Mit signature heißt der Grundton, wie er in dieser Vorzeichnung
    geschrieben wird: So lässt sich auch ein Dreiklang benennen ('Fis-Dur' in
    h-Moll, 'Ges-Dur' in b-Moll)."""
    name = note_name(tonic_pc, key_signature(tonic_pc, mode) if signature is None else signature)
    if tonal_key(tonic_pc, mode)[1] != 'minor':
        name = name.capitalize()
    return f"{name}-{_MODE_NAMES.get(mode, 'Dur')}"


# Die Terz eines Dur- oder Molldreiklangs, wie Regeln und Suche sie nennen, und der Modus, unter dem er heißt
THIRD_MODES = {'M': 'major', 'm': 'minor'}


def triad(root, third):
    """Die Tonklassen eines Dreiklangs: Grundton, Terz ('M': große, 'm': kleine) und Quinte."""
    return root % 12, (root + (4 if third == 'M' else 3)) % 12, (root + 7) % 12


def triads_with(tone):
    """Die sechs Dur- und Molldreiklänge, die diese Tonklasse enthalten: [(Grundton, Terz)]."""
    return [(root, third) for third in THIRD_MODES for root in ((tone - step) % 12 for step in triad(0, third))]


def triad_name(root, third, signature=None):
    """'G-Dur', 'e-Moll'. Zwischen Fis- und Ges-Dur, dis- und es-Moll entscheidet signature, die Vorzeichnung der
    Umgebung; ohne sie stehen Kreuze."""
    mode = THIRD_MODES[third]
    return key_name(root, mode, signature if abs(key_signature(root, mode)) == 6 else None)


def spell_midi(midi, signature):
    """MIDI-Nummer -> Notenname im music21-Stil ('F#4', 'B-3', 'E#4')."""
    letter, alter = spell_pitch_class(midi % 12, signature)
    octave = (midi - alter) // 12 - 1             # Oktave des Stammtons (His/Ces!)
    return letter + ('#' * alter if alter > 0 else '-' * -alter) + str(octave)


def is_augmented_second(lower_pc, signature):
    """Ist der Schritt von lower_pc drei Halbtöne aufwärts in dieser Tonart
    eine übermäßige Sekunde (benachbarte Stammtöne) und keine kleine Terz?
    Das trifft genau die Schritte von der erniedrigten sechsten zur erhöhten
    siebten Stufe der drei Molltonarten auf der II., III. und VI. Stufe der
    Durtonart (in C-Dur/a-Moll: b-cis, c-dis, f-gis)."""
    a = spell_pitch_class(lower_pc, signature)[0]
    b = spell_pitch_class((lower_pc + 3) % 12, signature)[0]
    return ('CDEFGAB'.index(b) - 'CDEFGAB'.index(a)) % 7 == 1


# ====== KLANGKLASSEN ======

# Terzgeschichtete Klänge (auch unvollständig); alles andere gilt als dissonant
TEMPLATES = [
    (frozenset({0, 4, 7}), 'Dur'), (frozenset({0, 3, 7}), 'Moll'),
    (frozenset({0, 3, 6}), 'vermindert'), (frozenset({0, 4, 8}), 'uebermaessig'),
    (frozenset({0, 4, 7, 10}), 'Dom7'), (frozenset({0, 3, 7, 10}), 'Moll7'),
    (frozenset({0, 4, 7, 11}), 'Maj7'), (frozenset({0, 3, 6, 10}), 'Halbverm7'),
    (frozenset({0, 3, 6, 9}), 'Verm7'), (frozenset({0, 3, 7, 11}), 'MollMaj7'),
    (frozenset({0, 4, 10}), 'Dom7o5'), (frozenset({0, 3, 10}), 'Moll7o5'),
    (frozenset({0, 4, 11}), 'Maj7o5'), (frozenset({0, 7, 10}), '7o3'),
    (frozenset({0, 4}), 'Terz-Zweiklang'), (frozenset({0, 3}), 'Terz-Zweiklang'),
    (frozenset({0, 7}), 'leere Quinte'), (frozenset({0}), 'Einklang'),
]
DISSONANT = 'sonstig(dissonant)'
# Septakkorde, auch unvollständig (ohne Quinte bzw. ohne Terz)
SEVENTH_CHORDS = frozenset({'Dom7', 'Moll7', 'Maj7', 'Halbverm7', 'Verm7', 'MollMaj7',
                            'Dom7o5', 'Moll7o5', 'Maj7o5', '7o3'})

_CLASSIFY_CACHE = {}


def classify_pcs(pcs):
    """Menge von Tonklassen -> (Klangklasse, Grundton-Tonklasse oder None)."""
    pcs = frozenset(pcs)
    hit = _CLASSIFY_CACHE.get(pcs)
    if hit is None:
        hit = (DISSONANT, None) if pcs else ('Pause', None)
        for template, name in TEMPLATES:
            if len(template) != len(pcs):
                continue
            root = next((r for r in sorted(pcs) if {(p - r) % 12 for p in pcs} == template), None)
            if root is not None:
                hit = (name, root)
                break
        _CLASSIFY_CACHE[pcs] = hit
    return hit


def classify(pitches):
    """Klingende Tonhöhen (None = Pause) -> (Klangklasse, Grundton oder None)."""
    return classify_pcs(p % 12 for p in pitches if p is not None)


# Zusatz zum Grundton je Klangklasse; unvollständige Septakkorde heißen wie die vollständigen
CHORD_SUFFIX = {'Dur': '', 'Moll': 'm', 'vermindert': 'o', 'uebermaessig': '+', 'Dom7': '7', 'Dom7o5': '7',
                'Moll7': 'm7', 'Moll7o5': 'm7', 'Maj7': 'maj7', 'Maj7o5': 'maj7', 'Halbverm7': 'ø7', 'Verm7': 'o7',
                'MollMaj7': 'm(maj7)'}


def chord_text(chord, signature):
    """Akkordbezeichnung eines Klangs (Grundton, Klangklasse, Basston) mit deutschen Tonnamen, wie im PDF:
    'Am7/g', 'Hø7/a'."""
    root, name, bass = chord
    text = note_name(root, signature)
    text = text[:1].upper() + text[1:] + CHORD_SUFFIX[name]
    return text if bass == root else f'{text}/{note_name(bass, signature)}'


def third_quality(pitches):
    """'Durterz' | 'Mollterz' | 'ohne Terz' | 'unklar' für einen Klang."""
    pcs = {p % 12 for p in pitches if p is not None}
    _, root = classify_pcs(pcs)
    if root is None:
        return 'unklar'
    if (root + 4) % 12 in pcs:
        return 'Durterz'
    if (root + 3) % 12 in pcs:
        return 'Mollterz'
    return 'ohne Terz'


# Dissonante Intervallklassen zwischen zwei Stimmen: Sekunden, Septimen,
# Tritonus; die Quarte nur über dem Bass
DISSONANT_CLASSES = frozenset({1, 2, 6, 10, 11})


def is_dissonant(upper, lower, lower_is_bass):
    """Bilden zwei klingende Tonhöhen (obere/untere Stimme) eine Dissonanz?"""
    ic = (upper - lower) % 12
    return ic in DISSONANT_CLASSES or (lower_is_bass and ic == 5)


# ====== STUFEN ======

# Name der Stufe je Halbton über der Tonika. In Moll gelten die Stufen der
# natürlichen Molltonleiter als Stammstufen: III ist die Durparallele, VII die
# Stufe einen Ganzton unter der Tonika, '#VII' die des Leittons.
DEGREES = {
    'major': ('I', 'bII', 'II', 'bIII', 'III', 'IV', '#IV', 'V', 'bVI', 'VI', 'bVII', 'VII'),
    'minor': ('I', 'bII', 'II', 'III', '#III', 'IV', '#IV', 'V', 'VI', '#VI', 'VII', '#VII'),
}
_MINOR_THIRD = frozenset({'Moll', 'vermindert', 'Moll7', 'Halbverm7', 'Verm7', 'MollMaj7', 'Moll7o5'})
# Zeichen hinter der Stufe: Art des Septakkords, soweit die Ziffern sie nicht zeigen
_SEVENTH_SIGN = {'Maj7': 'maj', 'Maj7o5': 'maj', 'MollMaj7': 'maj', 'Halbverm7': 'ø', 'Verm7': 'o'}
_TRIAD_SIGN = {'vermindert': 'o', 'uebermaessig': '+', 'leere Quinte': '5'}
# Generalbass-Ziffern je Abstand des Basstons vom Grundton (in Halbtönen)
_SEVENTH_FIGURES = {3: '65', 4: '65', 6: '43', 7: '43', 8: '43', 9: '2', 10: '2', 11: '2'}
_TRIAD_FIGURES = {3: '6', 4: '6', 6: '64', 7: '64', 8: '64'}


def roman_numeral(name, root, bass, tonic, mode, minor_third=False):
    """Klang -> (Stufe, Zeichen, Ziffern), bezogen auf die Tonart:
    ('V', '', '65'), ('vii', 'o', '6'), ('ii', 'ø', '65'), ('IV', 'maj', '7').

    name, root:  Klangklasse und Grundton-Tonklasse (classify_pcs)
    bass:        Tonklasse des tiefsten Tons; aus ihr folgen die Ziffern
    minor_third: nur für den Terz-Zweiklang, der seine Terz nicht im Namen trägt

    Kleinbuchstaben heißen Mollterz. Die Stufe zählt immer von der Tonart des
    Stücks aus: Eine Ausweichung erscheint als Stufe der Haupttonart (die
    Dominante der Dominante als 'II')."""
    degree = DEGREES['minor' if mode == 'minor' else 'major'][(root - tonic) % 12]
    if name in _MINOR_THIRD or (name == 'Terz-Zweiklang' and minor_third):
        degree = degree.lower()
    interval = (bass - root) % 12
    if name in SEVENTH_CHORDS:
        return degree, _SEVENTH_SIGN.get(name, ''), _SEVENTH_FIGURES.get(interval, '7')
    return degree, _TRIAD_SIGN.get(name, ''), _TRIAD_FIGURES.get(interval, '')


# ====== SCHLUSSFORMELN ======

_DOMINANT_KINDS = frozenset({'Dur', 'Dom7', 'Dom7o5'})
_TRIADS = frozenset({'Dur', 'Moll'})
CADENCE_NAMES = {'GS': 'Ganzschluss', 'HS': 'Halbschluss', 'TS': 'Trugschluss', 'PS': 'Plagalschluss'}


def cadence_type(before, final, tonic, mode):
    """Schlussformel aus den beiden letzten Klängen einer Zeile, nach den
    Begriffen der Harmonielehre; '' für alles, was in keinen davon passt.

    before, final: (Grundton-Tonklasse, Klangklasse, Bass-Tonklasse); before
    darf None sein.

      'GS'        Ganzschluss: Dominante und Tonika der Haupttonart, beide in
                  Grundstellung (der Grundton fällt eine Quinte)
      'GS (III)'  dieselbe Formel auf einer anderen Stufe: eine Ausweichung
      'TS'        Trugschluss: nach der Dominante die VI. Stufe
      'PS'        Plagalschluss: IV. Stufe und Tonika
      'HS'        Halbschluss: Die Zeile endet auf der Dominante der Haupttonart
    """
    if final is None or final[1] not in _TRIADS or final[0] != final[2]:
        return ''
    root, relative = final[0], (final[0] - tonic) % 12
    if before is not None and before[0] == before[2]:
        if before[1] in _DOMINANT_KINDS and (before[0] - root) % 12 == 7:
            return 'GS' if relative == 0 else f'GS ({roman_numeral(final[1], root, root, tonic, mode)[0]})'
        if before[1] in _DOMINANT_KINDS and (before[0] - tonic) % 12 == 7 and relative in (8, 9):
            return 'TS'
        if before[1] in _TRIADS and (before[0] - tonic) % 12 == 5 and relative == 0:
            return 'PS'
    if final[1] == 'Dur' and relative == 7:
        return 'HS'
    return ''
