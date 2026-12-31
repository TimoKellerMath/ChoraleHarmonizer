"""Ein Modell, das zwischen zwei Aufträgen geladen bleibt.

Laden und Anlaufen kosten sechs bis sieben Sekunden, fast so viel wie eine Fassung. Die Oberfläche (gui.py) startet
deshalb für ihr Modell einen eigenen Prozess und gibt ihm einen Auftrag nach dem anderen (Service):

    python model_service.py --model-dir models/NAME

Er liest je Auftrag eine Zeile JSON von der Standardeingabe, schreibt dazu, was das Programm sagt, und schließt mit einer
Zeile, die mit END beginnt und nennt, wie es ausging: {"code": 0, wenn alles gut ging, "result": das Ergebnis}.

    {"do": "harmonize", "argv": [...]}      setzt Melodien, Aufruf wie von chorale_harmonizer.py
    {"do": "rewrite", ...}                  schreibt eine Stelle eines fertigen Satzes neu (rewrite)

SIGINT (Strg+C) bricht nur den laufenden Auftrag ab. Kommt config.KEEP_MODEL_MINUTES lang keiner, beendet sich der
Prozess und gibt den Speicher der Grafikkarte frei. Was ein Auftrag an config.py ändert, gilt nur für ihn.
"""

import argparse
import contextlib
import json
import os
import select
import signal
import subprocess
import sys
import time

import config as C

END = '\x1e'        # dieses Zeichen schreibt sonst niemand


# ====== IM PROZESS MIT DEM MODELL ======

def harmonize(harmonizer, raw_dataset, request):
    import chorale_harmonizer
    args = chorale_harmonizer.parse_args(request['argv'])
    overrides = chorale_harmonizer.overrides_of(args)
    for key, value in overrides.items():
        setattr(C, key, value)
    chorale_harmonizer.harmonize(args, harmonizer, raw_dataset, overrides, request['begun'])


def rewrite(harmonizer, raw_dataset, request):
    """Neue Fassungen einer Stelle (rewriting.Place.versions) -> [[Nummer der Suche, Satz]].

    request: 'source', 'setting', 'start', 'stop', 'repeats' und 'closes' für die Stelle, 'count', 'seed', 'first' und
    'known' für die Fassungen; 'preset' und 'overrides' (Werte für config.py) stellen die Suche ein wie in dem Lauf, aus
    dem der Satz stammt."""
    from rewriting import Place
    from rules import load_search_weights
    from style_model import set_preset
    for key, value in request['overrides'].items():
        setattr(C, key, value)
    load_search_weights(C.MODEL_DIR)
    set_preset(request['preset'])
    try:
        place = Place(harmonizer, *(request[key] for key in ('source', 'setting', 'start', 'stop', 'repeats', 'closes')))
    except ValueError as error:
        sys.exit(str(error))
    found = []
    print('[Fassung 1]', flush=True)
    for number, setting in place.versions(*(request[key] for key in ('count', 'seed', 'first', 'known'))):
        found.append([number, setting])
        if len(found) < request['count']:
            print(f'[Fassung {len(found) + 1}]', flush=True)
    return found


JOBS = {'harmonize': harmonize, 'rewrite': rewrite}


def carry_out(loaded, line):
    """Führt einen Auftrag aus -> {'code', 'result'}."""
    try:
        request = json.loads(line)
        with C.changed():
            return {'code': 0, 'result': JOBS[request['do']](*loaded, {'begun': time.perf_counter(), **request})}
    except KeyboardInterrupt:
        return {'code': 130}
    except SystemExit as error:
        print(error)
    except Exception as error:      # Der nächste Auftrag soll wieder gehen
        print(f"Fehler im Programm: {error!r}")
    return {'code': 1}


def serve(load, minutes):
    """Lädt mit load() und nimmt Aufträge an, bis so viele Minuten nach dem letzten keiner mehr kommt."""
    # Ein Programm, das eine Shell im Hintergrund startet, erbt ein ignoriertes SIGINT: Dann bräche nichts den Auftrag ab.
    signal.signal(signal.SIGINT, signal.default_int_handler)
    loaded, waiting, patience = load(), b'', None
    while True:
        with contextlib.suppress(KeyboardInterrupt):        # abgebrochen, als der Auftrag gerade fertig war
            if not select.select([0], [], [], patience)[0]:
                return
            chunk = os.read(0, 1 << 20)
            if not chunk:
                return
            waiting += chunk
            while b'\n' in waiting:
                line, waiting = waiting.split(b'\n', 1)
                print(END + json.dumps(carry_out(loaded, line), ensure_ascii=False), flush=True)
            patience = 60 * minutes


def main(argv=None):
    parser = argparse.ArgumentParser(description="Hält ein Modell für die Oberfläche geladen")
    parser.add_argument('--model-dir', default=C.MODEL_DIR)
    args = parser.parse_args(argv)
    C.MODEL_DIR = args.model_dir

    def load():
        from generation import load_harmonizer
        loaded = load_harmonizer(C.MODEL_DIR)
        print(f"Modell: {C.MODEL_DIR}", flush=True)
        return loaded
    serve(load, C.KEEP_MODEL_MINUTES)


# ====== AUF DER ANDEREN SEITE ======

class Service:
    """Ein Prozess, der Aufträge annimmt. Er schreibt weiter, solange jemand liest (read): Zu jedem Auftrag gehört die
    Ausgabe bis zur Zeile mit END oder, wenn er sich vorher beendet, bis zum Schluss."""

    def __init__(self, command, cwd=None, env=None, model=None):
        self.model, self.warm = model, False        # warm: Hat er schon einen Auftrag erledigt?
        self.process = subprocess.Popen(command, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, start_new_session=True, env=env)

    def alive(self):
        return self.process.poll() is None

    def ask(self, request):
        with contextlib.suppress(BrokenPipeError):      # Was schiefging, steht in der Ausgabe
            self.process.stdin.write(json.dumps(request, ensure_ascii=False).encode('utf-8') + b'\n')
            self.process.stdin.flush()

    def read(self):
        """Die Ausgabe zum laufenden Auftrag in Stücken, zuletzt sein Ausgang als dict."""
        rest = b''
        while chunk := self.process.stdout.read1(65536):
            text, mark, answer = (rest + chunk).partition(END.encode())
            if not mark:
                rest = b''
                yield text
                continue
            if text:
                yield text
            while not answer.endswith(b'\n') and (chunk := self.process.stdout.read1(65536)):
                answer += chunk
            self.warm = True
            yield json.loads(answer)
            return
        yield {'code': self.process.wait()}

    def interrupt(self):
        """Bricht den laufenden Auftrag ab, mit allem, was er gestartet hat (LilyPond, MuseScore)."""
        with contextlib.suppress(ProcessLookupError):
            os.killpg(self.process.pid, signal.SIGINT)

    def close(self):
        """Beendet den Prozess und gibt den Speicher frei."""
        for sign, patience in ((signal.SIGTERM, 5), (signal.SIGKILL, 5)):
            with contextlib.suppress(ProcessLookupError):
                os.killpg(self.process.pid, sign)
            with contextlib.suppress(subprocess.TimeoutExpired):
                self.process.wait(patience)
                return


if __name__ == '__main__':
    main()
