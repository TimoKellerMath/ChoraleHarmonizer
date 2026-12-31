"""Deutsche Verse als Silben mit Betonung: aus Regeln, oder von Hand festgelegt.

read_verse macht aus einem Vers Wörter mit Silben und je Silbe einer Betonung:

    2  die betonte Silbe eines mehrsilbigen Worts oder ein einsilbiges Inhaltswort (Herz, geht)
    1  ein einsilbiges Funktionswort (FUNCTION_WORDS: der, und, mir)
    0  jede andere Silbe

Trennung: Jeder Vokal oder Doppellaut trägt eine Silbe; von den Konsonanten dazwischen geht der größte
mögliche Anlaut zur zweiten. Vorsilben (ver-achten) und Nachsilben (glück-lich) bleiben ganz.

Betonung: auf der ersten Silbe, bei einer unbetonten Vorsilbe (PREFIXES) auf der nächsten. Dazu kommen die
Wörter, bei denen das nicht gilt: Adverbien wie hinaus, darin, zuletzt, allein (auf dem zweiten Glied),
untrennbare Verben wie vollenden und umfangen, die Endungen -ieren und -ei und einige Lehnwörter und Namen.
Ein einsilbiges Wort wie an oder nach (PARTICLES) ist vor einem Satzzeichen und am Ende des Verses keine
Präposition, sondern der abgetrennte Zusatz eines Verbs, und betont (und seh’s ihm an).

Kein Wörterbuch, und deshalb nicht immer richtig. Gemessen an den Texten der Choräle und der Lieder in
hymns/ steht in docs/results.md. Was nicht stimmt, legt man im Text selbst fest:

    wi|der|*fah|ren     '|' trennt die Silben, '*' steht vor der betonten
    *ein                ein einsilbiges Wort, das betont ist
    ~Herz               ein Wort ohne Betonung

Wer '|' setzt, setzt alle Trennstellen des Worts; '|' am Ende heißt: keine weitere. plain nimmt die Zeichen
wieder heraus, notated schreibt sie zu einem gelesenen Wort dazu.
"""

import dataclasses
import re

VOWELS = 'aeiouyäöü'
DIPHTHONGS = ('ei', 'ai', 'au', 'eu', 'äu', 'ie', 'ey', 'ay', 'aa', 'ee', 'oo', 'ui')
# Anlaute im Wortinneren, lange zuerst; sp und kn nur hinter einem Konsonanten (Vor-spiel, aber Knos-pe)
ONSETS = ('schl', 'schm', 'schn', 'schr', 'schw', 'sch', 'str', 'spr', 'spl', 'pfl', 'pfr', 'ch', 'ck', 'ph', 'th',
          'st', 'br', 'dr', 'fl', 'fr', 'gr', 'kr', 'pr', 'tr', 'qu', 'zw', 'bl', 'gl', 'kl', 'pl')
INITIAL = {*ONSETS, 'sp', 'pf', 'gn', 'kn', 'chr', 'phr', 'wr', 'rh', 'thr', 'thw'} - {'ck'}    # am Anfang eines Worts
PREFIXES = ('ent', 'emp', 'ver', 'zer', 'er', 'be', 'ge')
SUFFIXES = re.compile(r'(?<=[^aeiouyäöü])(?=(?:lich|lein|ling|los|nis|bar|sam|haft|heit|keit|schaft|thum|tum)'
                      r'(?:e[nrms]?|en|s|st|ste[nrms]?|er[ens]?|se[nrms]?|ig.*|keit(?:en)?)?$)'
                      r'|(?<=[bgdklmnr])(?=(?:lied|reich)(?:e[nrs]?|e?s)?$)')
# Wörter, deren erste Silbe nur aussieht wie eine Vorsilbe
STEMS = re.compile(
    r"(?:geh(?:e|en|er|et|n|st|est|t|end.*)|geb(?:e|en|ens|er|et|t|est|end.*)|gegen.*|geg?ner.*|gestern|gestrig.*|"
    r"genius|"
    r"gest(?:e|en)|bet(?:e|en|er|et|est|end.*)|beb(?:e|en|et|te|ten|end.*)|besen.*|becher.*|becken|beere?n?|besser.*|"
    r"best(?:e|er|en|es|em|ens)|beete?n?|erd(?:e|en.*|ig.*|reich.*|ball.*)|erbe(?:n|s|r)?|erbschaft|erbteil|erker.*|"
    r"erlen?|erlen?k.*|erlend.*|erst(?:e|er|en|es|em|ens|mals|lich|ling.*|gebor.*)|ernst.*|ente(?:n)?|verse?(?:n|s)?|"
    r"vesper|zerr(?:en|t|te)|"
    r"gerste.*|gerne?|geiz.*|ger(?:ber|te).*)$")
# Erstes und zweites Glied zusammengesetzter Adverbien, auch vor einem Verb (her-aus-ge-ris-sen)
PAIRED = re.compile(
    r"(?P<first>hin|her|hier|dar|da|wor|wo|vor|nach|um|mit|durch)(?!(?<=[mrt])zu|(?<=ch)zu)"
    r"(?P<second>ab|an|auf|aus|bald|bei|dann|durch|ein|fort|für|gegen|heim|her|hier|hinter|hin|in|lieb|mit|nach|neben|"
    r"nieder|nieden|selbst|sonst|über|um|unter|von|vor|wahr|weg|wider|zu|zwischen)")
ZU = re.compile(r"zu(?=vor|rück|letzt|gleich|mal|sam|fried|nicht|schand|grund|erst|gegen|wider|weil|tiefst|mut|theil|"
                r"teil|dem$|statten|nächst|haus|hauf|recht|nutz|oberst|viel|wegen|gunst|leid)")
ROUND = re.compile(r"um(?=arm|dräng|fa[nsß]|fi|fä|flat|fl[ieoö]|flecht|flor|ge?i?[be]b|gürt|gauk|glänz|grenz|hüll|"
                   r"kränz|kreis|sorg|laub|leucht|nacht|nebel|ring|rank|rausch|säum|saus|schatt|schl|schweb|schwirr|"
                   r"schwärm|"
                   r"sp[aioü]n|spiel|stell|strahl|strick|str[oö]m|tön|wall|web|weh|wind|wund|wog|wölk|zing|zäun|zog)")
VERBAL = re.compile(r"(?P<first>über(?!m[uü]t|fl[uü][sß])|voll(?=bring|brach|end|führ|streck|zieh|zog|zoch|komm|auf)|"
                    r"durch|wider(?=steh|stand|streb|fahr|fuhr|leg|r[ui]|sag|spr|setz|sinn)|"
                    r"hinter(?=lass|laß|lie|geh|gang)|"
                    r"unter(?=scheid|schied|drück|lieg|lag|leg|lass|laß|lie|nehm|nahm|w[ae]rf|w[oe]rf|sag|br[aeo]ch|"
                    r"halt|"
                    r"hielt|richt|stütz|such|weg|weis|wies|des))")
LATE = {      # Nummer der betonten Silbe, für Wörter, die so beginnen
    1: "alleluja halleluja allein allmächt allmähl allgüt allgemein alldort allda allzeit alsbald obgleich obwohl "
       "obschon wiewohl wohlan wohlauf vielleicht vielmehr gottlob indem indes inzwischen nachdem seitdem bisher "
       "empor beisammen beiseit beinah dereinst derweil desgleichen dieweil derselb dieselb dasselb demselb denselb "
       "desselb nunmehr jedoch jedweder einander weshalb deshalb desweg weswegen sobald sofort sogar sogleich soeben "
       "soviel solang sowie sowohl sofern woselbst wofern hinweg umsonst vorhanden annoch jetzund barmherz wahrhaft "
       "leibhaft lebendig jahrhundert willkomm anstatt fürwahr fürlieb herzallerlieb maria marie jerusalem jehova "
       "elias johann emanuel immanuel messias jesaia jesaja herodes eleis natur altar palast prophet person musik "
       "kristall krystall soldat forelle holunder hollunder wacholder trompete posaune tyrann kapelle april valet "
       "advent apost karfunkel gitarre guitarre choral pokal metall komet planet magnet juwel rubin figur kultur "
       "studenten student monarch gestalt kaplan kastell",
    2: "hinterher hinterdrein hosianna immerfort immerdar immerzu nimmermehr allerdings überall überaus insgesamt "
       "insgesammt kamerad paradies evangel allzumal allzugleich nebenan nebenbei philomel",
}
LATE = {number: tuple(words.split()) for number, words in LATE.items()}
# Einsilbige Wörter, die in den Chorälen meist nicht auf dem schweren Schlag stehen, und ihresgleichen
FUNCTION_WORDS = frozenset(
    "der die das den dem des dess dies ein ich du er sie es wir ihr mich dich sich uns euch mir dir ihn mein dein "
    "sein und denn dass daß wenn weil ob als wie wo wann so in im ins an am ans auf aufs zu zum zur von vom mit bei "
    "aus nach vor vors für fürs durch durchs um ums bis seit ohn ist sind war hat will bist sei nur auch noch nicht "
    "was wer wem wen o ach ja man da doch drum nun jetzt sonst je all kein".split())
PARTICLES = frozenset("an auf aus bei durch ein mit nach um vor zu".split())
CLITIC = re.compile(r"[’'`´]?[bcdfghjklmnpqrstvwxzß]+[’'`´]?")        # 's, z', d': ein Wort ohne Vokal
UNDERTIE = '_'        # verbindet es mit dem Nachbarn auf einem Ton, wie im Token-Format
ACCENTED = 'áàâéèêëíìîïóòôúùûçñ', 'aaaeeeeiiiiooouuucn'
ACCENTS = str.maketrans(*(letters + letters.upper() for letters in ACCENTED))
LETTER = f'[A-Za-zÄÖÜäöüß{ACCENTED[0]}{ACCENTED[0].upper()}]'


@dataclasses.dataclass(frozen=True)
class Word:
    """Ein gesungenes Wort."""
    syllables: tuple    # wie geschrieben, Satzzeichen bei ihrer Silbe
    marks: tuple        # je Silbe 2, 1 oder 0 (Modulkopf)
    by_hand: bool = dataclasses.field(default=False, compare=False)     # Betonung im Text festgelegt?


def letters(text):
    """Die Buchstaben eines Worts, klein und ohne Akzente."""
    return re.sub(r'[^a-zäöüß]', '', text.lower().translate(ACCENTS))


# ====== TRENNUNG ======

def nuclei(low):
    """[(Anfang, Ende)] der Vokale und Doppellaute eines kleingeschriebenen Worts."""
    out, i = [], 0
    while i < len(low):
        size = 2 if low[i:i + 2] in DIPHTHONGS else 1
        if low[i] in VOWELS and low[i - 1:i + 1] != 'qu':
            out.append((i, i + size))
            i += size
        else:
            i += 1
    return out


def possible_onset(rest):
    """Kann eine Silbe so anfangen (gn in be-gnügen, nicht rgs in Berg-stroms)?"""
    onset = re.match(f'[^{VOWELS}]*', rest).group()
    return len(onset) < 2 or onset in INITIAL or (onset[0] == onset[1] and len(onset) == 2)


def prefix_length(low):
    """Länge einer Vorsilbe, hinter der sicher getrennt wird, sonst 0."""
    if STEMS.match(low):
        return 0
    for prefix in PREFIXES + ('un(?=[^gkst])', 'auf(?=er)', 'aus(?=er)', 'ur(?=alt)', 'her(?=[aeü])', 'hin(?=[aeü])',
                              'vor(?=[aeü])', 'voll(?=[ae])', 'bei(?=sp)', 'über(?=[aeiou])', 'wieder(?=[aeiou])'):
        found = re.match(prefix, low)
        rest = low[found.end():] if found else ''
        # Dahinter muss eine Silbe kommen, die mehr ist als eine Endung (ver-eint, aber Ver-se), und die Grenze
        # darf keinen Doppellaut teilen (ge-ehrt, aber Geist, bei)
        if (re.search(f'[{VOWELS}]', rest) and possible_onset(rest)
                and not re.fullmatch(f'[^{VOWELS}]*e(?:n|r|s|l|m|t|st|rn|ln|nd)?', rest)
                and (low[found.end() - 1:found.end() + 1] not in DIPHTHONGS or rest.startswith(('eh', 'ei', 'er')))):
            return found.end()
    return 0


def split(word):
    """Ein Wort aus Buchstaben -> seine Silben."""
    low = word.lower()
    prefix = prefix_length(low)
    if prefix:
        return split(word[:prefix]) + split(word[prefix:])
    suffix = next((found.start() for found in SUFFIXES.finditer(low) if nuclei(low[:found.start()])), None)
    if suffix:
        return split(word[:suffix]) + split(word[suffix:])
    found, cuts = nuclei(low), [0]
    for (_, end), (start, _) in zip(found, found[1:]):
        between = low[end:start]
        onset = next((o for o in ONSETS if between.endswith(o)), between[-1:])
        if re.search('[^c](?:sp|kn)$', between):
            onset = between[-2:]
        cuts.append(start - len(onset))
    return [word[a:b] for a, b in zip(cuts, cuts[1:] + [len(word)])]


# ====== BETONUNG ======

def stressed(word, parts, first=False):
    """Nummer der betonten Silbe eines mehrsilbigen Worts mit den Silben `parts`. first: Am Anfang des Verses sagt
    ein großer Buchstabe nicht, ob es ein Hauptwort ist (der Überfluß, überdeckt)."""
    low, borders = letters(word), [0]
    for part in parts:
        borders.append(borders[-1] + len(letters(part)))
    starts = [start for start, _ in nuclei(low)]

    def syllable(index):
        """Die Silbe mit dem ersten Vokal ab dieser Stelle; None, wenn dort keine Silbe beginnen kann."""
        vowel = next((start for start in starts if start >= index), None)
        if vowel is None or any(start < index < end for start, end in nuclei(low)):
            return None
        return next(number for number, (a, b) in enumerate(zip(borders, borders[1:])) if a <= vowel < b)

    for number, words in LATE.items():
        if low.startswith(words) and number < len(parts):
            return number
    found = (re.search(r'ier(?:en?|t|et|est|st|te|ten|test|tes|ter|tem|end.*)?$', low)
             or re.search(r'(?<!schr)ei(?:en)?$', low))
    if found:
        return syllable(found.start()) or 0
    for pattern in (PAIRED, VERBAL):
        found = pattern.match(low)
        if found and (pattern is PAIRED or first or word[:1].islower()):
            number = syllable(found.end('first'))
            if number:
                return number
    for pattern in (ZU, ROUND):
        found = pattern.match(low)
        if found:
            return syllable(found.end()) or 0
    start = 0
    while not STEMS.match(low[start:]) or (start == 0 and word[:5] == 'Gebet'):
        prefix = next((p for p in PREFIXES if low.startswith(p, start)), None)
        number = prefix and syllable(start + len(prefix))
        if not number or start + len(prefix) not in borders:
            break
        start += len(prefix)
    return syllable(start) or 0


def function_word(token, last=False):
    """Ist ein einsilbiges Wort ein Funktionswort, auch gekürzt (ob's, sein'm, 's ist)? last: das letzte des Verses."""
    token = max(token.split(UNDERTIE), key=len)
    low = letters(token)
    if low in PARTICLES and (last or re.search(r'[,.;:!?]$', token)):
        return False
    return low in FUNCTION_WORDS or bool(re.search(r"[’'`´][snmr]\W*$", token.lower())) and low[:-1] in FUNCTION_WORDS


def marks_of(parts, first=False, last=False):
    """Betonungen eines Worts mit diesen Silben; first, last: das erste und das letzte des Verses."""
    if len(parts) == 1:
        return (1 if function_word(parts[0], last) else 2,)
    parts = [re.sub(r'[^\wäöüÄÖÜß]', '', part) for part in parts]
    stem = stressed(''.join(parts), parts, first)
    return tuple(2 if number == stem else 0 for number in range(len(parts)))


# ====== VERSE ======

def split_token(token):
    """Ein geschriebenes Wort -> seine Silben; Satzzeichen bleiben bei der ersten und letzten."""
    found = re.search(rf'{LETTER}(?:.*{LETTER})?', token)
    core = found.group()
    parts = split(''.join(re.findall(LETTER, core)).translate(ACCENTS))
    out, position = [], 0
    for part in parts:                      # Zeichen im Wort (geh’n) bleiben an ihrer Stelle
        begin, left = position, len(part)
        while left:
            left -= bool(re.match(LETTER, core[position]))
            position += 1
        out.append(core[begin:position])
    out[-1] += core[position:] + token[found.end():]
    return [token[:found.start()] + out[0], *out[1:]]


def read_word(token, first=False, last=False):
    """Ein Wort mit oder ohne Zeichen von Hand -> Word; first, last: das erste und das letzte des Verses."""
    if '|' in token:
        pieces = [piece for piece in token.split('|') if piece.strip('*~')]
        parts = [piece.replace('*', '').replace('~', '') for piece in pieces]
        starred = [number for number, piece in enumerate(pieces) if '*' in piece]
    else:
        parts = split_token(token.replace('*', '').replace('~', ''))
        starred = [0] if '*' in token else []
    if starred:
        return Word(tuple(parts), tuple(2 if number in starred else 0 for number in range(len(parts))), True)
    if '~' in token:
        return Word(tuple(parts), (1,) if len(parts) == 1 else (0,) * len(parts), True)
    return Word(tuple(parts), marks_of(parts, first, last))


def sung_words(line):
    """Ein Vers -> je gesungenem Wort die Nummern der geschriebenen (Trennung an Leerzeichen), die dazugehören: Ein
    Wort ohne Vokal ('s) geht mit dem nächsten auf einen Ton, am Ende des Verses mit dem vorigen."""
    tokens, out = line.split(), []
    for number, token in enumerate(tokens):
        if not letters(token):
            continue
        if out and CLITIC.fullmatch(tokens[out[-1][-1]].lower()) and len(out[-1]) == 1:
            out[-1].append(number)
        else:
            out.append([number])
    if len(out) > 1 and len(out[-1]) == 1 and CLITIC.fullmatch(tokens[out[-1][0]].lower()):
        out[-2:] = [out[-2] + out[-1]]
    return out


def read_verse(line):
    """Ein Vers -> seine gesungenen Wörter als Word."""
    tokens, words = line.split(), sung_words(line)
    return tuple(read_word(UNDERTIE.join(tokens[number] for number in numbers), place == 0, place == len(words) - 1)
                 for place, numbers in enumerate(words))


def with_stress(line, place, syllable):
    """Der Vers mit umgelegter Betonung: Die angegebene Silbe des gesungenen Worts Nr. `place` wird betont, und wenn
    sie es schon ist, unbetont. Das Wort steht danach in der Schreibweise von Hand darin."""
    word, numbers = read_verse(line)[place], sung_words(line)[place]
    marks = [2 if number == syllable and word.marks[syllable] != 2 else 0 for number in range(len(word.syllables))]
    changed = Word(word.syllables, tuple(marks) if len(marks) > 1 else (marks[0] or 1,))
    tokens = line.split()
    return ' '.join(notated(changed) if number == numbers[0] else token for number, token in enumerate(tokens)
                    if number not in numbers[1:])


def read_row(row):
    """Eine Textzeile des Token-Formats (melody_input.py: ein Wort je Ton) -> je Silbe (Nummer des Tons, ihr Word,
    Nummer der Silbe darin). Die Trennung ist die der Textzeile, die Betonung kommt aus den Regeln."""
    out, parts = [], []
    tokens = [(onset, token) for onset, token in enumerate(row.split()) if token != '_']
    for number, (onset, token) in enumerate(tokens, 1):
        parts.append((onset, token.rstrip('-')))
        if token.endswith('-') and number < len(tokens):
            continue
        texts = tuple(text for _, text in parts)
        word = Word(texts, marks_of(texts) if all(map(letters, texts)) else (1,) * len(texts))
        out += [(place, word, index) for index, (place, _) in enumerate(parts)]
        parts = []
    return out


def plain(line):
    """Der Vers ohne die Zeichen der Schreibweise von Hand."""
    return re.sub(r'[|*~]', '', line)


def notated(word):
    """Ein Word in der Schreibweise von Hand, mit allen Trennstellen und der Betonung."""
    if len(word.syllables) == 1:
        text = ('*' if word.marks[0] == 2 else '~') + word.syllables[0]
        return text if len(read_word(text).syllables) == 1 else text + '|'
    text = '|'.join(('*' if mark == 2 else '') + part for part, mark in zip(word.syllables, word.marks))
    return text if 2 in word.marks else '~' + text
