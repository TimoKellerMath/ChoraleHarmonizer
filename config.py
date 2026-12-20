"""Zentrale Konfiguration für ChoraleHarmonizer.

Alle Pfade und Hyperparameter für Datenaufbereitung, Training und Generierung.
Die Werkzeuge überschreiben einzelne Werte für einen Lauf mit --set KEY=VALUE
(parse_overrides am Ende der Datei); die Datei selbst bleibt dabei unverändert.
"""

import ast
import sys

# ====== PFADE ======
MODEL_DIR = "./models/default"  # Modell für den Gebrauch: trainiert mit allen 366 Chorälen und gemessenen
                                # Tonarten samt Kirchentonarten (RAW_DATA_FILE). Melodie-Split, Stimmreihenfolge
                                # S B A T, Vorschau einen, zwei und vier Schläge voraus, Stellung in Takt und Zeile
                                # als Einbettung (Note-Accuracy der Validierung rund 0.70). Die Gewichte seiner
                                # Suche liegen als search_weights.json im Verzeichnis, mit den Merkmalen der
                                # Zeilenschlüsse und den Schaltern ENDING_LOOKAHEAD und ENDING_PROPOSAL
                                # (Abschnitt 'search'). Fehlt das Verzeichnis, trainiert chorale_harmonizer.py es
                                # neu; danach die Gewichte kalibrieren (python measure_rule_weights.py --write),
                                # sonst gelten die eingebauten.
RAW_DATA_FILE = "bach-chorales/chorales-366-modes"  # Hauptdatendatei (Format v2.2): alle 366 brauchbaren Choräle, auch
                                # die 23, bei denen dafür Instrumentalstimmen oder Verzierungen wegfallen mussten.
                                # Die Tonart jedes Chorals ist an Bachs Satz gemessen und kennt auch dorisch,
                                # phrygisch und mixolydisch (bach_chorales.measured_key).
                                # Erzeugen mit: python bach_chorales.py. Neue Modelle trainieren damit.
ESTIMATED_KEYS_DATA_FILE = "bach-chorales/chorales-366"  # dieselben 366 Choräle mit der Tonart, die music21 schätzt
                                # (nur Dur und Moll), zum Vergleich der beiden Tonartangaben.
TIES_DATA_FILE = "bach-chorales/chorales-366-ties"  # wie RAW_DATA_FILE, aber ein übergebundener Ton in Alt, Tenor
                                # oder Bass klingt weiter ('_'), statt neu einzusetzen: so notiert ihn Bach.
                                # Erzeugen mit: python bach_chorales.py --hold-ties --out bach-chorales/chorales-366-ties
                                # Ein Modell darauf setzt Bachs vorbereitete Vorhalte, hält aber zu oft über den
                                # Taktstrich (14.7 je 100 Takte, Bach 6.2 in denselben Chorälen) und trifft den
                                # phrygischen Schluss seltener (19 statt 34 von 48 Läufen); trainiert wird deshalb mit
                                # RAW_DATA_FILE. Die Datei liefert Bachs Fassung in den Ausschnitten (excerpts.py
                                # --bach-file).
LEGACY_DATA_FILE = "bach-chorales/data-3-voices-False-satb-ts-key"  # die 343 Choräle, die ohne Eingriff passen, mit
                                # geschätzter Tonart, die ursprüngliche Datendatei. Ein Modell
                                # merkt sich seine Datei (run_info.json), und die Werkzeuge stellen sich darauf
                                # ein (data_prep.load_model_format); Modelle ohne run_info.json gehören hierher.
OUTPUT_DIR = "output"

# ====== NOTENAUSGABE (notation.py) ======
# Jeder Export schreibt MIDI und MusicXML (vier Systeme, Tenor im oktavierenden
# Violinschlüssel), mit Vorzeichnung, Auftakt und Stimmnamen.
EXPORT_LILYPOND = True       # zusätzlich LilyPond-Quelltext (.ly)
EXPORT_PDF = True            # .ly mit LilyPond zu PDF setzen; wird übersprungen, wenn `lilypond` nicht installiert ist
EXPORT_MP3 = True            # .mid mit MuseScore zu MP3 rendern (audio.py, rund vier Sekunden je Satz); wird
                             # übersprungen, wenn MuseScore nicht installiert ist. Auch für die Ausschnitte (excerpts.py)
LILYPOND_STAVES = 2          # 2: Sopran+Alt und Tenor+Bass auf je einem System (wie in Choralausgaben); 4: jede Stimme eigenes System
EXPORT_CHORD_SYMBOLS = True  # Akkordbezeichnungen über dem Sopran (MusicXML, LilyPond, PDF): je Schlag aus dem
                             # klingenden Satz bestimmt, nur terzgeschichtete Klänge, nur bei Akkordwechsel
EXPORT_LYRICS = True         # Liedtext unter dem Sopran und Wiederholungszeichen (MusicXML, LilyPond, PDF), soweit
                             # das Verzeichnis der Choräle sie kennt (aus dem music21-Korpus: bach_chorales.py)
EXPORT_ANALYSIS = True       # Stufen unter dem Bass und Schlussformeln an den Fermaten (MusicXML, LilyPond, PDF),
                             # dazu die Übersicht analyse.txt im Ausgabeverzeichnis (analysis.py)
STYLE_CONFIG_FILE = "style_config.json"          # Stil-Terme + Presets (konservativ..kuehn); Datei weg = Terme aus
STYLE_STATS_FILE = "bach-chorales/style_stats.json"  # Cache der Harmonik-/Textur-Statistiken zu LEGACY_DATA_FILE; zu
                                                     # jeder anderen Datendatei: style_stats_file() am Ende der Datei

# ====== DATEN / TRAINING ======
TRAIN_BATCH_SIZE = 8   # diese beiden gelten nur mit LENGTH_BUCKETING = False; sonst bestimmt
GRAD_ACCUM_STEPS = 2   # BUCKET_MAX_TOKENS, wie viel in einen Optimizer-Schritt geht
VAL_BATCH_SIZE = 8  # 32 ist für den Speicher der Grafikkarte zu viel
NUM_EPOCHS = 60  # rund 30 Minuten auf der freien Grafikkarte (RTX 5080) im jetzigen Format mit drei
                 # Vorschau-Tokens und 343 Chorälen, 35 bis 40 mit 366; mit nur einem Vorschau-Token
                 # 20 bis 25. Von Epoche 40 auf 60 kommt noch etwa ein Punkt Note-Accuracy dazu
                 # (mit einem Vorschau-Token: 0.671 -> 0.682), die letzten zehn sind flach; meist endet das Training
                 # deshalb einige Epochen früher (EARLY_STOP_PATIENCE)
EARLY_STOP_PATIENCE = 8       # Das Training endet vorzeitig, wenn die Note-Accuracy der Validierung so viele
EARLY_STOP_MIN_DELTA = 0.001  # Epochen in Folge nicht um mindestens diesen Betrag über ihren letzten Bestwert
                              # gestiegen ist; gespeichert wird der Stand dieser Epoche. 0 Epochen: aus, es
                              # laufen immer NUM_EPOCHS. Nachgerechnet an den Lernkurven von sieben Läufen
                              # (train_log.json): Das
                              # Training hätte zwischen Epoche 52 und 60 geendet, im Mittel bei 55, und die
                              # Note-Accuracy läge dabei höchstens 0.001 unter der der letzten Epoche. Mehr
                              # ist nicht zu holen: Die Lernrate fällt nach einem Cosinus-Zeitplan über
                              # NUM_EPOCHS, und die Kurve wird erst flach, wenn die Lernrate fast bei null
                              # ist (Epoche 52 von 60: 4 % des Höchstwerts). Mit 5 Epochen Geduld hätte es
                              # schon ab Epoche 35 geendet, bis zu 0.9 Punkte schlechter: Die Kurve steht
                              # auch mittendrin immer wieder einige Epochen.
LEARNING_RATE = 3e-4  # from-scratch Modell verträgt/braucht mehr als feingetuntes t5-small
WARMUP_STEPS = 200
LABEL_SMOOTHING = 0.05    # 0.1 drückte das Gradientensignal der harten Noten-Tokens zu stark.
                          # 0.0 ist teacher-forced besser (NLL 1.16 statt 1.27 je Sechzehntel), frei
                          # erzeugt aber schlechter: Übereinstimmung mit Bachs Satz im Grundton 47
                          # statt 50 %, Regel-Score höher.
SOPRANO_SLOT_WEIGHT = 0.1 # CE-Gewicht der Sopran-Kopien im Target: bei Generierung forciert,
                          # sollen den Loss nicht dominieren (nur als Alignment-Hilfssignal)
FORCE_RETRAIN = False  # True: Training neu starten, auch wenn Modell bereits existiert
AUGMENT_PHRASES = True # Phrasen (zwischen Fermaten) zusätzlich als eigene Trainingsbeispiele —
                       # nur aus den Originaltonarten des Trainingssplits, damit die
                       # Epochenzeit nicht explodiert; Kadenzen werden konzentrierter gelernt
DECODER_INPUT_DROPOUT = 0.1  # Anteil der A/T/B-Tokens im Decoder-Input, die beim Training
                             # durch Zufallstoken ersetzt werden (Exposure Bias: das Modell
                             # lernt, sich von eigenen Fehlern zu erholen). 0 = aus.
DECODER_INPUT_CORRUPTION = 'zufall'  # womit ersetzt wird: 'zufall' (Zufallsnoten) oder 'modell' (aus den
                                     # eigenen Vorhersagen des Modells gezogen: zweistufiges Scheduled
                                     # Sampling, ein zusätzlicher Vorwärtsdurchgang je Schritt).
                                     # 'modell' mit Anteil 0.25: Rohproben stimmen etwas öfter
                                     # mit Bach überein (+3 Punkte), die Stimmführung leidet aber (Bass
                                     # schrittweise 59 statt 65 %, mehr Dissonanzfehler). Nicht übernommen.
LENGTH_BUCKETING = True   # Batches aus ähnlich langen Sequenzen mit festem Token-Budget statt
                          # fester Batchgröße. Bei Zufalls-Batches ist die Hälfte aller Tokens
                          # Padding (kurze Phrasen neben ganzen Chorälen) und die Attention kostet
                          # quadratisch in der Batch-Länge. Gemessen (RTX 5080, mit
                          # GRADIENT_CHECKPOINTING = False): 55 s -> 19.5 s pro Epoche, Lernkurve
                          # über die ersten 10 Epochen gleichauf (note_acc 0.423 vs. 0.413).
                          # False = feste Batchgröße (TRAIN_BATCH_SIZE x GRAD_ACCUM_STEPS, Zufall).
BUCKET_MAX_TOKENS = 12000 # Ziel-Tokens inkl. Padding pro Optimizer-Schritt; entspricht einem
                          # effektiven Batch von 16 Samples x Ø 770 Tokens. Im jetzigen
                          # Format mit 366 Chorälen sind das 602 Schritte und 35 s je Epoche, in
                          # der Spitze 4.7 GB belegt (6.6 GB reserviert, von 16).
                          # Mehr Speicher zu nutzen bringt nichts. Gemessen, je eine Epoche:
                          # 24000 Tokens: 310 Schritte, 33 s, 10 GB reserviert; 48000: 178
                          # Schritte, 36 s, 13 GB. Die Epoche dauert gleich lang, weil die
                          # ganzen Choräle die Rechenzeit bestimmen (bis 5450 Tokens, Attention
                          # quadratisch in der Länge), und mit weniger Schritten lernt das
                          # Modell je Epoche weniger (Note-Accuracy nach der ersten Epoche
                          # 0.27, 0.26, 0.23). Die Karte ist am Rechnen ausgelastet, nicht am
                          # Speicher; zwei Läufe zugleich teilen sich deshalb nur die Zeit.
BUCKET_MAX_BATCH = 64     # Obergrenze Samples pro Batch (greift nur bei sehr kurzen Phrasen)
GRADIENT_CHECKPOINTING = False  # True spart Speicher und kostet etwa ein Viertel der Trainingszeit
                                # (gemessen im Format ohne Vorschau: 1.2 statt 2.5 GB Spitze; im jetzigen
                                # sind es ohne 4.7 GB). Nur auf Grafikkarten mit wenig Speicher nötig.
SAVE_CHECKPOINTS = False  # False: keine Zwischenstände; gespeichert wird das Modell der letzten
                          # Epoche. Bei 30 Minuten Laufzeit lohnt weder das Fortsetzen noch die
                          # Auswahl des besten Checkpoints (mit Cosine-Zeitplan liegen die letzten
                          # Epochen innerhalb des Rauschens).
                          # True: Checkpoint je Epoche, am Ende wird der beste (note_accuracy)
                          # geladen, abgebrochene Läufe setzen am letzten Checkpoint fort.
SAVE_TOTAL_LIMIT = 2      # nur mit SAVE_CHECKPOINTS: so viele bleiben liegen (der beste und der
                          # letzte; alle 60 wären 7.5 GB). None = alle.
SEED = 42           # Startgewichte eines neuen Modells, Reihenfolge der Batches, Dropout. Mit demselben Wert
                    # beginnt jeder Trainingslauf gleich; ein anderer zeigt, wie stark ein Ergebnis am Zufall hängt.
# Zurückgehaltene Choräle, nach Riemenschneider-Nummer: So bleiben es dieselben, wenn die Datendatei
# wächst oder umsortiert wird. Die Testchoräle sind die Beispiele 1 bis 5 in output/.
VAL_RIEMENSCHNEIDER = (355, 356, 357, 358, 359, 360, 361, 363, 364, 365)
TEST_RIEMENSCHNEIDER = (366, 367, 369, 370, 371)
VAL_CHORALES = 10   # nur für Datendateien ohne Verzeichnis der Choräle (<Datei>.chorales.json): Dann sind die
TEST_CHORALES = 5   # letzten Choräle der Datei zurückgehalten, erst so viele Validierungs-, dann Testchoräle.
SPLIT = 'melody'    # 'tail':   nur die 15 festgelegten Choräle sind zurückgehalten.
                    #           Nicht melodie-disjunkt: Bach hat viele
                    #           Kirchenlieder mehrfach gesetzt, alle 15 zurückgehaltenen Melodien
                    #           haben Verwandte im Training; die Messwerte fallen dadurch einige
                    #           Punkte zu gut aus.
                    # 'melody': dieselben 15 bleiben zurückgehalten, dazu wandern alle Choräle mit
                    #           verwandter Melodie (data_prep.melody_families) in die Validierung —
                    #           in LEGACY_DATA_FILE 51 statt 15 zurückgehaltene Choräle, das Training
                    #           verliert 36 von 328.
MELODY_SIMILARITY = 0.3   # Zwei Choräle gelten als dieselbe Melodie, wenn ihr Anfang (16 Töne)
                          # übereinstimmt oder mindestens dieser Anteil der Intervall-8-Gramme der
                          # kürzeren Melodie in der anderen vorkommt (transpositionsunabhängig)
MELODY_ALIGNMENT = 0.76   # Zweites Maß derselben Frage (data_prep.melody_alignment): Zwei Choräle gelten auch
                          # dann als dieselbe Melodie, wenn ihre Melodien, so wie sie gesungen werden
                          # (Wiederholungszeichen ausgeschrieben), in der günstigsten Transposition mindestens
                          # diesen Anteil ihrer Töne in gleicher Reihenfolge gemeinsam haben. Die 8-Gramme
                          # übersehen verzierte Fassungen: Eine Durchgangsnote zerstört alle 8-Gramme, in denen
                          # sie steht. Mit den 8-Grammen allein stünden deshalb sechs Trainingschoräle neben einer
                          # zurückgehaltenen Fassung ihrer Melodie (R96 und R138 «Jesu, meine Freude», R114,
                          # R186, R320, R350). Ab 0,76 sind alle Fassungen gefunden, die sich an Titel und
                          # Noten nachprüfen ließen; darunter wachsen verschiedene Lieder zusammen (ab 0,74
                          # «Jesu, der du meine Seele» mit «Werde munter, mein Gemüte»). None: nur das erste
                          # Maß; so ist ein Modell geteilt, dessen run_info.json den Wert nicht nennt
                          # (load_model_format stellt das wieder her).
VAL_TRANSPOSITIONS = (3, 6, 9)  # nur SPLIT='melody': welche der 12 Transpositionen je Choral in
                                # die Validierung gehen (6 = Originaltonart, 3/9 = drei Halbtöne
                                # tiefer/höher) — alle 12 würden jede Epoche um 7 s verlängern
VOICE_ORDER = 'SBAT'  # Reihenfolge der Stimmen in jeder Sechzehntel-Gruppe der Zielsequenz, wie das
                      # Modell sie sieht und erzeugt. 'SBAT': der Bass wird vor den Mittelstimmen
                      # entschieden (Außenstimmensatz zuerst). Die Datendatei bleibt 'S A T B ;' —
                      # umsortiert wird erst beim Tokenisieren (data_prep) und nach dem Erzeugen.
                      # Gemessen gegen 'SATB': Note-Accuracy 0.662 statt 0.642, Parallelen in
                      # Rohproben 0.10 statt 0.49 je 100 Sechzehntel, Bass schrittweise 66 statt 59 %.
LOOKAHEAD_STEPS = (4, 8, 16)  # 0: jede Sechzehntel-Gruppe endet mit ';'. Sonst (Vorschau-Format): An die
                      # Stelle des ';' tritt je Wert ein Vorschau-Token mit dem Sopranton, der so viele
                      # Sechzehntel NACH dem nächsten Schritt klingt ('>D5', mit Fermate '>D5^',
                      # Pause '>R', hinter dem Schluss '>E'), nah vor fern. Der Decoder sieht damit an
                      # der Stelle, an der er entscheidet, wohin die Melodie geht und wann Fermate und
                      # Schluss kommen. (4, 8, 16) = einen, zwei und vier Schläge voraus; eine einzelne
                      # Zahl setzt ein Token. Wie VOICE_ORDER nur eine Sicht des Modells: Datendatei
                      # und Ausgabe behalten ';'. Das erste Token ersetzt das ';', jedes weitere
                      # verlängert die Zielfolge um ein Fünftel (hier 7 statt 5 Tokens je Sechzehntel).
                      # Gemessen auf den 51 zurückgehaltenen Chorälen, je Lauf Note-Accuracy der
                      # Validierung, dann wie oft der Akkordgrundton je Schlag mit Bachs Satz
                      # übereinstimmt, in einzelnen Rohproben und in der vollen Suche:
                      #   0 (ohne Vorschau)  0.662   50 %   –
                      #   4                  0.682   55 %   58.5 %
                      #   8                  0.680   57 %   wie 4
                      #   16                 0.664   56 %   –
                      #   (4, 8)             0.691   57 %   59.8 %
                      #   (4, 8, 16)         0.701   60 %   62.4 %
                      #   (4, 8, 16, 32)     0.701   59 %   –   (kein Gewinn mehr)
                      # Der Sprung bei (4, 8, 16) kommt nicht aus den zusätzlichen Optimierungsschritten
                      # der längeren Folge: Dasselbe Format wie 4 mit entsprechend kleineren Stapeln
                      # sagt Bachs Noten besser vorher (0.697), seine eigenen Sätze treffen Bach aber
                      # nicht öfter (55 %, in der Suche 57.9 %).

# ====== MODELL ======
# t5-small ist auf englischen Text vortrainiert; nach dem Embedding-Resize auf
# knapp 200 Musik-Tokens bleibt davon wenig Nützliches, aber 60M Parameter
# Overfitting-Risiko. Ein kleines, von Grund auf trainiertes T5 mit relativer
# Attention (wie im constraint-transformer) generalisiert auf rund 5000
# Trainingsbeispielen besser.
TRAIN_FROM_SCRATCH = True
SCRATCH_D_MODEL = 256
SCRATCH_D_FF = 1024
SCRATCH_LAYERS = 6      # je Encoder und Decoder
SCRATCH_HEADS = 4       # 8 Heads brachten nichts: Note-Accuracy und Übereinstimmung mit Bachs
                        # Satz in der Suche gleichauf (0.709 / 62.7 % gegen 0.708 / 62.9 %).
                        # Die Architektur ist nicht der Engpass.
SCRATCH_DROPOUT = 0.15  # wichtigste Regularisierung gegen Auswendiglernen
ALIGN_METRIC = True            # Architektur (aligned_model.py): Die Stellung im Takt und in der Zeile
                               # (Sechzehntel seit dem Taktstrich und bis zum nächsten, seit der letzten
                               # Fermate und bis zur nächsten) liegt als gelernte Einbettung auf der
                               # Eingabe von Encoder und Decoder (0.1 Mio. Parameter mehr). Gemessen in
                               # drei Paaren von Läufen (mit Vorschau über einen, über zwei und über vier
                               # Schläge): Der Bass stimmt in der Suche je rund anderthalb Punkte öfter
                               # mit Bachs Satz überein; Akkordgrundton und Tonklassenmenge bleiben gleich.
                               # False: gewöhnliches T5.
                               # Drei weitere Zusätze dieser Art sind gemessen und wieder entfernt
                               # (Bias der Kreuz-Attention, Encoder-Zustand der Melodiestelle,
                               # klingender Ton je Stimme): siehe aligned_model.py.
ALIGN_REPEAT = False           # Architektur (aligned_model.py, nur mit ALIGN_METRIC): Das Modell erfährt je
                               # Sechzehntel, ob die laufende Zeile vor einem Wiederholungszeichen endet
                               # (aus dem Verzeichnis der Choräle, 'repeats'; bei einer eigenen Melodie
                               # aus ihrer Datei), als weitere gelernte Einbettung. In den Daten steht das
                               # Zeichen nicht: Die Quelle zeigt nur Töne, Taktstriche und Fermaten.
                               # Gemessen ohne Gewinn und deshalb aus (je acht Läufe mit und ohne auf 58
                               # zurückgehaltenen Chorälen):
                               # Bachs Klang vor dem Wiederholungszeichen in 217 statt 213 von 264 Läufen,
                               # die Übereinstimmung mit Bachs Satz je Schlag 0.2 bis 0.7 Punkte tiefer,
                               # die Zeilenschlüsse 1.3 Punkte seltener auf Bachs Stufe.
REPEAT_INFO_DROPOUT = 0.15     # In diesem Anteil der Trainingsbeispiele bleibt die Angabe aus (Wert
                               # "unbekannt"): So setzt das Modell auch eine Melodie, zu der sie fehlt.
# T5-Relativattention: Buckets/Reichweite so, dass die 5er-Periode (S A T B ;),
# ganze Takte (~80 Tokens) UND Phrasenlängen (~300-500 Tokens) aufgelöst werden
REL_ATTN_NUM_BUCKETS = 32
REL_ATTN_MAX_DISTANCE = 256

# ====== GENERIERUNG ======
SAMPLING_FLOOR = 0.002    # Wird vor dem Sampling von jeder Token-Wahrscheinlichkeit abgezogen.
                          # Das Training mit LABEL_SMOOTHING hinterlässt auf JEDEM Token einen
                          # Boden von etwa LABEL_SMOOTHING / Vokabulargröße (0.0004): In der Hälfte
                          # aller Slots sagt das Modell 1.3 % Einsatzwahrscheinlichkeit voraus, wo
                          # Bach 0.13 % hat — bei Temperatur 1 rund vier Zufallsnoten pro Choral.
PITCH_TEMPERATURE = 0.75  # Temperatur der Tonhöhenwahl BEI GEGEBENEM EINSATZ. Ob eine Stimme hält
PITCH_TOP_P = 0.92        # oder einsetzt, entscheidet immer die Modell-Wahrscheinlichkeit selbst.
HOLD_BIAS = 0.0           # Logit-Verschiebung der Halte-Entscheidung: <0 mehr Einsätze, >0 mehr Haltungen
RULE_PENALTY_WEIGHT = 1.0  # Partikel-Suche: Gewicht des Regel-Scores (1 = kalibriert: die Regel-
                           # gewichte sind Log-Ratios, damit landen die Raten bei Bach)
SEARCH_WEIGHTS_FILE = None  # Regel- und Textur-Gewichte der Suche. None: <MODEL_DIR>/search_weights.json,
                            # falls vorhanden (schreibt measure_rule_weights.py --write), sonst die
                            # eingebauten Gewichte in rules.py
CONSENSUS_WEIGHT = 0.5     # Partikel-Suche: Schärfung der Harmonik. Partikel, deren Schlag-Akkord (Grundton +
                           # Terz) viele andere Partikel teilen, werden bevorzugt. 0: jede Stichprobe für sich
                           # (Übereinstimmung mit Bachs Satz wie bei Rohproben). 0.5 ist kalibriert. 1.0 (Preset
                           # konservativ): auf 52 zurückgehaltenen Chorälen, gepaart gemessen, 0.6 / 0.8 / 0.7
                           # Punkte mehr Übereinstimmung mit Bachs Satz bei Grundton, Tonklassenmenge und Bass
                           # (einer von zwei Seeds zeigt allein nichts), dafür mehr Tonika und Dominante: Die
                           # Dur-Dreiklänge steigen von 65 auf 67 % (Bach 61 %, Bachs Streuung endet bei 66 %).
                           # Weil die Merkmale der Zeilenschlüsse für 0.5 kalibriert sind, schließen die
                           # phrygischen Sätze dann nur noch in 32 statt 43 von 48 Läufen auf dem Grundton.
                           # Preset kuehn: 0.2.
RESAMPLE_ESS = 0.5         # neu ziehen, sobald die effektive Partikelzahl unter diesen Anteil fällt
# Keine repetition_penalty / no_repeat_ngram: in dieser Darstellung sind
# Wiederholungen ('_'-Haltungen, wiederkehrende Tonhöhen) musikalisch korrekt.
# Eine globale Penalty verzerrt genau die Statistik von Haltungen und
# Durchgangsnoten (=> unbachische Mittelstimmen und Bässe).
GEN_CANDIDATES = 32      # Zahl der Partikel der Suche (1 = eine Einzelprobe ohne Suche). 64 brachte
                         # in der Messung nichts mehr; die Laufzeit wächst etwa linear.
REPEAT_NOTE_PENALTY = 1.5  # Logit-Malus, wenn Alt/Tenor den gerade klingenden Ton ERNEUT anschlagen
                           # würden (statt zu halten) — gezielt gegen repetierende Mittelstimmen;
                           # Durchgangsnoten (andere Tonhöhen) sind nicht betroffen. 0 = aus.
PARALLEL_PENALTY = 6.0     # Logit-Malus beim Sampling eines A/T/B-Slots für Tonhöhen, die mit
                           # einer bereits festgelegten Stimme der Gruppe eine parallele
                           # Quinte/Oktave bilden würden (gemessene Kernschwäche des Modells).
                           # Kein hartes Verbot: Bach erlaubt sich Parallelen selten (0.18/100),
                           # der Malus lässt sie nur gegen sehr starke Modell-Präferenz zu. 0 = aus.
FERMATA_FORCE_ONSET = True # An Fermaten-Schritten kein '_' in A/T/B: alle Stimmen artikulieren
                           # den Kadenzakkord (bei Bach zu 99.3-99.7% der Fall).
# Die Suche an den Zeilenschlüssen (generation.ChoraleHarmonizer.sample, rules.Ending). None: so, wie die
# Suchgewichte des Modells kalibriert sind (search_weights.json, Abschnitt 'search'; Modelle ohne diesen
# Abschnitt: beides aus). True oder False erzwingt es, zum Messen und Kalibrieren.
ENDING_LOOKAHEAD = None    # Schon am Schlag vor einer Fermate zählt, was der Zeilenschluss von dort aus nach
                           # Bachs Tabelle voraussichtlich kostet; und solange unter dem Fermatenton noch ein
                           # Schlag folgt, gilt ein Klang nicht als endgültig (Bach setzt die Kadenz manchmal
                           # erst unter dem liegenden Schlusston, am Schluss phrygischer Choräle oft).
ENDING_PROPOSAL = None     # An diesen Stellen zieht die Suche die Töne aus der Verteilung des Modells mal dem
                           # Faktor der Schluss-Merkmale (rules.ENDING_FEATURES: Stufe und Weg nach Bachs
                           # Tabelle, die Schlüsse auf der III. Stufe, die seltenen Wege; am Schluss des
                           # Chorals dazu schluss_nicht_grundton), statt erst hinterher unter den Partikeln
                           # auszuwählen. Das Partikelgewicht gleicht den Faktor aus: Das Ziel der
                           # Suche bleibt dasselbe, aber die Partikel bieten an, was sonst keiner gezogen hätte.

# ====== SELBST-DESTILLATION (self_distill.py) ======
DISTILL_MODEL_DIR = "./models/distilled"   # Ziel des Feintunings
DISTILL_FILE = "bach-chorales/distill-search.json"  # die Sätze der Suche, aus denen es lernt
DISTILL_MAX_RULE_SCORE = 5.5  # Qualitätsfilter: nur Sätze unter diesem Regel-Score je 100 Sechzehntel.
                              # Die Zahl hängt an den Gewichten der Suche: Mit den eingebauten liegt
                              # Bach selbst bei Median 4.0, 5-95 %: 2.0-6.2, und 89 % seiner Sätze
                              # unter 5.5.
DISTILL_REPEAT = 2            # Gewicht der destillierten Paare gegenüber den Bach-Ankern
DISTILL_EPOCHS = 5            # kurzes Feintuning — gegen Drift in Modell-Eigenheiten
DISTILL_LR = 5e-5             # kleine Lernrate, Basis ist das fertige Modell in MODEL_DIR
DISTILL_WARMUP = 50


# ====== ABGELEITETE PFADE ======

def chorale_index_file(data_file=None):
    """Pfad des Verzeichnisses der Choräle zu einer Datendatei (Titel, BWV- und
    Riemenschneider-Nummer je Choral). bach_chorales.py schreibt es neben die Datei."""
    return (data_file or RAW_DATA_FILE) + '.chorales.json'


def style_stats_file(data_file=None):
    """Pfad des Caches der Stil-Statistiken (style_model.py) zu einer Datendatei.
    Die Statistiken sind aus den Chorälen der Datei gezählt, jede Datei hat
    deshalb ihren eigenen Cache."""
    data_file = data_file or RAW_DATA_FILE
    return STYLE_STATS_FILE if data_file == LEGACY_DATA_FILE else data_file + '.style_stats.json'


# ====== ÜBERSCHREIBEN AUF DER KOMMANDOZEILE ======

def parse_overrides(pairs):
    """Angaben der Form KEY=VALUE (Option --set der Werkzeuge) -> dict.

    Zulässig sind nur die Schlüssel dieser Datei. Der Wert wird als
    Python-Literal gelesen (Zahl, True, Tupel, None) und sonst als Text
    (Pfad, 'SBAT'). Ein unbekannter Schlüssel beendet das Programm."""
    overrides = {}
    for item in pairs:
        key, sep, value = item.partition('=')
        if not sep or not key.isupper() or key not in globals():
            sys.exit(f"--set {item}: unbekannter Konfigurationsschlüssel '{key}'")
        try:
            overrides[key] = ast.literal_eval(value)
        except (ValueError, SyntaxError):
            overrides[key] = value
    return overrides
