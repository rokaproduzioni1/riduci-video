#!/usr/bin/env python3
"""Riduce i video della coda in 1080p H.265, uno alla volta.

Uso: riduci.py --lavoro <cartella del lavoro> [--volume <radice>] [--chi <nome computer>] [--ore 12]
               [--min-liberi-gb 300] [--pausa-se <script>]

- Stesso nome e stessa cartella; l'originale va nel cestino del lavoro (_DA_ELIMINARE/...), MAI cancellato.
  Ogni scambio viene scritto nel registro PRIMA di farlo (registro-<chi>.tsv): ripristina.py lo annulla.
- Piu' computer possono lavorare sulla stessa coda: ogni file viene prenotato con una cartella in lock/.
  I lock lasciati da un processo interrotto vengono recuperati al rilancio.
- Salta i file gia' leggeri, quelli cambiati durante la codifica e quelli che risparmierebbero meno del 20%.
- Si ferma: a fine tempo, sotto il minimo di spazio libero, dopo 5 errori di fila.
- --pausa-se: script facoltativo; finche' esce con 0 il lavoro resta in pausa (es. durante una diretta).
"""
import os, sys, json, time, shutil, hashlib, subprocess, argparse, platform, socket, signal
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import comune

ap = argparse.ArgumentParser()
ap.add_argument("--lavoro", required=True)
ap.add_argument("--volume", default=None)
ap.add_argument("--chi", default=(platform.node().split(".")[0] or "questo-computer"))
ap.add_argument("--ore", type=float, default=12)
ap.add_argument("--min-liberi-gb", type=float, default=300)
ap.add_argument("--pausa-se", default=None)
a = ap.parse_args()

LAV = os.path.abspath(a.lavoro); CHI = a.chi
INFO = json.load(open(os.path.join(LAV, "lavoro.json"), encoding="utf-8"))
VOL = os.path.abspath(a.volume or INFO["volume"])
SOGLIA = INFO.get("soglia_mb", 150) * 1e6
CODA = os.path.join(LAV, "coda.txt")
LOCK = os.path.join(LAV, "lock")
REG = os.path.join(LAV, f"registro-{CHI}.tsv")
LOG = os.path.join(LAV, f"log-{CHI}.txt")
CESTINO = os.path.join(VOL, INFO["cestino"])
TMP = os.path.join(os.path.expanduser("~"), "riduci-video-tmp")
FINE = time.time() + a.ore * 3600
HOST = socket.gethostname()


def log(m):
    riga = time.strftime("%d/%m %H:%M:%S ") + m
    try:
        print(riga, flush=True)                        # il Terminale puo' essere stato chiuso: il log su file resta
    except (OSError, ValueError):
        pass
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(riga + "\n")


def togli(p):
    try: os.remove(p)
    except OSError: pass


def interno(base, p):
    return os.path.commonpath([os.path.abspath(base), os.path.abspath(p)]) == os.path.abspath(base)


# --- controlli prima di partire
if not comune.strumenti_ok():
    log("MANCA ffmpeg o ffprobe su questo computer: non parto"); sys.exit(1)
coda = [r.rstrip("\n") for r in open(CODA, encoding="utf-8") if r.strip()]
if not os.path.isdir(VOL) or not os.listdir(VOL):
    log(f"Il volume {VOL} non c'e' o e' vuoto (disco non montato?): non parto"); sys.exit(1)
if coda and not any(os.path.exists(os.path.join(VOL, r)) for r in coda[:50]):
    log(f"Nessuno dei primi file della coda esiste in {VOL}: volume sbagliato? Non parto"); sys.exit(1)
os.makedirs(LOCK, exist_ok=True); os.makedirs(TMP, exist_ok=True); os.makedirs(CESTINO, exist_ok=True)
if os.stat(VOL).st_dev != os.stat(CESTINO).st_dev:
    log(f"Il cestino {CESTINO} non e' sullo stesso disco del volume: non parto"); sys.exit(1)
ENC_NOME, ENC = comune.encoder()


# --- lock: cartella con dentro chi, pid e ora; recupero di quelli abbandonati
def pid_vivo(pid):
    if os.name == "nt":                                # su Windows os.kill chiuderebbe il processo
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        codice = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(codice))
        ctypes.windll.kernel32.CloseHandle(h)
        return codice.value == 259                     # STILL_ACTIVE
    try:
        os.kill(pid, 0); return True
    except (OSError, SystemError):
        return False


def segna(key, rel, stato, provv=None, dest=None):
    with open(os.path.join(LOCK, key, "chi.json"), "w", encoding="utf-8") as f:
        json.dump({"host": HOST, "pid": os.getpid(), "ora": time.time(), "rel": rel, "stato": stato,
                   "provv": provv, "dest": dest}, f, ensure_ascii=False)


def completa_scambio(src, provv):
    """Scambio interrotto tra i due spostamenti: l'originale e' gia' nel cestino (e nel registro),
    la versione ridotta verificata e' accanto. La metto al suo posto, cosi' il file non manca."""
    if not os.path.exists(src) and os.path.exists(provv):
        os.rename(provv, src)
        log(f"completato scambio interrotto {os.path.relpath(src, VOL)}")
        return True
    return False


def libera(key):
    d = os.path.join(LOCK, key)
    togli(os.path.join(d, "chi.json"))
    try: os.rmdir(d)
    except OSError: pass


def recupera_lock():
    for k in os.listdir(LOCK):
        f = os.path.join(LOCK, k, "chi.json")
        try:
            c = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue                                   # lock senza informazioni: non toccarlo
        if c.get("stato") == "fatto":
            continue
        morto = (c.get("host") == HOST and not pid_vivo(c.get("pid", 0))) or time.time() - c.get("ora", 0) > 48 * 3600
        if morto:
            if c.get("provv"):
                src_c = c["provv"][: -len(".ricodifica-in-corso")]
                if c.get("dest") and os.path.exists(c["dest"]) and completa_scambio(src_c, c["provv"]):
                    pass
                elif os.path.exists(src_c):
                    togli(c["provv"])                  # copia a meta', l'originale e' ancora al suo posto
            if c.get("host") == HOST and os.path.isdir(TMP):
                for f_tmp in os.listdir(TMP):
                    if f_tmp.startswith(k):
                        togli(os.path.join(TMP, f_tmp))
            libera(k)
            log(f"recuperato lock abbandonato ({c.get('host')}, pid {c.get('pid')}) {c.get('rel')}")


def prenota(key, rel):
    try:
        os.mkdir(os.path.join(LOCK, key))              # prenotazione atomica
    except FileExistsError:
        return False
    segna(key, rel, "in corso")
    return True


def dest_libera(p):
    if not os.path.exists(p):
        return p
    b, e = os.path.splitext(p); n = 2
    while os.path.exists(f"{b} ({n}){e}"):
        n += 1
    return f"{b} ({n}){e}"


def in_pausa():
    return bool(a.pausa_se) and subprocess.run([os.path.expanduser(a.pausa_se)], capture_output=True).returncode == 0


def una(rel, key):
    """Lavora un file. Ritorna (esito, byte risparmiati); esito: ok, salto, errore."""
    src = os.path.join(VOL, rel)
    tmp = os.path.join(TMP, key + os.path.splitext(rel)[1])
    provv = src + ".ricodifica-in-corso"
    if not interno(VOL, src):
        log(f"SALTO percorso fuori dal volume {rel}"); return "salto", 0
    if not os.path.isfile(src):
        log(f"SALTO non trovato {rel}"); libera(key); return "salto", 0
    st0 = os.stat(src)
    if st0.st_size < SOGLIA:
        return "salto", 0
    info = comune.probe(src)
    if not info["video"] or info["durata"] <= 0:
        log(f"SALTO senza video o senza durata {rel}"); return "salto", 0
    if comune.leggero(st0.st_size, info):
        log(f"SALTO gia' leggero ({info['corto']}p {info['codec']}) {rel}"); return "salto", 0
    t0 = time.time()
    try:
        ok = subprocess.run(([] if os.name == "nt" else ["nice", "-n", "15"]) + comune.comando(src, tmp, info, ENC),
                            capture_output=True, text=True,
                            timeout=comune.timeout(info["durata"], ENC_NOME)).returncode == 0
    except subprocess.TimeoutExpired:
        ok = False
    if not ok:
        togli(tmp); libera(key); log(f"ERRORE codifica {rel}"); return "errore", 0
    nuovo = comune.probe(tmp)
    if not nuovo["video"] or abs(nuovo["durata"] - info["durata"]) > 1.0 or len(nuovo["canali"]) != len(info["canali"]):
        togli(tmp); libera(key)
        log(f"ERRORE verifica (durata {info['durata']:.1f} -> {nuovo['durata']:.1f}, "
            f"audio {len(info['canali'])} -> {len(nuovo['canali'])}) {rel}"); return "errore", 0
    nb = os.path.getsize(tmp)
    if nb > st0.st_size * 0.8:
        togli(tmp); log(f"SALTO poco risparmio {rel}"); return "salto", 0
    st1 = os.stat(src)
    if (st1.st_size, st1.st_mtime) != (st0.st_size, st0.st_mtime):
        togli(tmp); libera(key); log(f"SALTO l'originale e' cambiato durante la codifica {rel}"); return "salto", 0

    # copia accanto all'originale e verifica
    segna(key, rel, "in corso", provv)
    shutil.copyfile(tmp, provv)
    togli(tmp)
    cp = comune.probe(provv)
    if os.path.getsize(provv) != nb or abs(cp["durata"] - info["durata"]) > 1.0:
        togli(provv); libera(key); log(f"ERRORE copia {rel}"); return "errore", 0

    # scambio: prima il registro, poi i due spostamenti, con ritorno indietro se qualcosa va storto
    dest = dest_libera(os.path.join(CESTINO, rel))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    segna(key, rel, "scambio", provv, dest)
    with open(REG, "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%F %T')}\t{rel.replace(os.sep, '/')}\t"
                f"{os.path.relpath(dest, VOL).replace(os.sep, '/')}\t{st0.st_size}\t{nb}\t{info['durata']:.1f}\t{CHI}\n")
    try:
        os.rename(src, dest)
    except OSError as e:
        togli(provv); libera(key)
        with open(REG, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%F %T')}\tANNULLATO\t{os.path.relpath(dest, VOL).replace(os.sep, '/')}\n")
        log(f"ERRORE spostamento originale ({e}) {rel}"); return "errore", 0
    try:
        os.rename(provv, src)
    except BaseException as e:                         # anche Ctrl+C / kill tra i due spostamenti
        if not os.path.exists(src):
            os.rename(dest, src)                       # rimetto l'originale al suo posto
        togli(provv); libera(key)
        with open(REG, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%F %T')}\tANNULLATO\t{os.path.relpath(dest, VOL).replace(os.sep, '/')}\n")
        log(f"ERRORE scambio ({e!r}), originale rimesso a posto {rel}")
        if isinstance(e, KeyboardInterrupt):
            raise
        return "errore", 0
    try:
        os.utime(src, (st0.st_atime, st0.st_mtime))
    except OSError:
        pass
    segna(key, rel, "fatto")
    log(f"OK {st0.st_size/1e9:.2f} -> {nb/1e9:.2f} GB in {time.time()-t0:.0f}s {rel}")
    return "ok", st0.st_size - nb


def pulisci(key, rel):
    """File lasciato a meta' (errore o interruzione): via temporanei e copia provvisoria, lock libero."""
    src = os.path.join(VOL, rel)
    togli(os.path.join(TMP, key + os.path.splitext(rel)[1]))
    if os.path.exists(src):                            # l'originale c'e': la copia provvisoria si puo' togliere
        togli(src + ".ricodifica-in-corso")
    else:
        completa_scambio(src, src + ".ricodifica-in-corso")
    libera(key)


def _stop(sig, frame):
    raise KeyboardInterrupt


for _s in ("SIGTERM", "SIGHUP"):                       # chiusura del Terminale o kill: pulisco come con Ctrl+C
    if hasattr(signal, _s):
        signal.signal(getattr(signal, _s), _stop)

recupera_lock()
log(f"== parto: {CHI}, lavoro '{INFO['nome']}', volume {VOL}, encoder {ENC_NOME}, {a.ore:g} ore")
fatti = 0; risparmio = 0; errori_di_fila = 0; corrente = None
try:
    for rel in coda:
        if not rel.lower().endswith(comune.EST):
            continue
        if time.time() > FINE:
            log("tempo finito"); break
        if shutil.disk_usage(VOL).free < a.min_liberi_gb * 1e9:
            log(f"meno di {a.min_liberi_gb:.0f} GB liberi sul volume: mi fermo"); break
        while in_pausa():
            log("pausa richiesta (--pausa-se): riprovo tra 10 minuti"); time.sleep(600)
        key = hashlib.sha1(rel.encode()).hexdigest()
        if not prenota(key, rel):
            continue
        corrente = (key, rel)
        try:
            esito, b = una(rel, key)
        except Exception as e:
            esito, b = "errore", 0
            pulisci(key, rel)
            log(f"ERRORE {type(e).__name__}: {e} {rel}")
        corrente = None
        if esito == "salto" and os.path.isdir(os.path.join(LOCK, key)):
            segna(key, rel, "fatto")                   # niente da fare: non ripassarci ai prossimi giri
        if esito == "ok":
            fatti += 1; risparmio += b; errori_di_fila = 0
        elif esito == "errore":
            errori_di_fila += 1
            if errori_di_fila >= 5:
                log("5 errori di fila: mi fermo per sicurezza"); break
except KeyboardInterrupt:
    log("interrotto a mano")
finally:
    if corrente:
        pulisci(*corrente)
    log(f"== fine: {fatti} file, {risparmio/1e9:.0f} GB risparmiati")
