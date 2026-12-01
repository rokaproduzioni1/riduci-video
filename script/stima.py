#!/usr/bin/env python3
"""Stima quanto tempo ci vuole a ridurre la coda su QUESTO computer, prima di partire. Non modifica niente.

Uso: stima.py --lavoro <cartella del lavoro> [--volume <radice>] [--campione 300] [--prova-secondi 20]

1. Legge durata e formato dei video (tutti se sono pochi, altrimenti un campione: il resto si proporziona sui GB).
2. Prova la codifica vera (stesse impostazioni di riduci.py) su 3 file della coda per qualche secondo ciascuno:
   misura quante volte il tempo reale va questo computer, lettura dal disco compresa.
3. Stampa: ore di girato, velocita', tempo previsto con una forchetta, file che verranno saltati.
"""
import os, sys, json, time, random, subprocess, argparse, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import comune

ap = argparse.ArgumentParser()
ap.add_argument("--lavoro", required=True)
ap.add_argument("--volume", default=None)
ap.add_argument("--campione", type=int, default=300)
ap.add_argument("--prova-secondi", type=float, default=20)
a = ap.parse_args()
if not comune.strumenti_ok():
    sys.exit("Mancano ffmpeg o ffprobe su questo computer.")

LAV = os.path.abspath(a.lavoro)
INFO = json.load(open(os.path.join(LAV, "lavoro.json"), encoding="utf-8"))
VOL = os.path.abspath(a.volume or INFO["volume"])
coda = [r.rstrip("\n") for r in open(os.path.join(LAV, "coda.txt"), encoding="utf-8") if r.strip()]
coda = [r for r in coda if r.lower().endswith(comune.EST) and os.path.isfile(os.path.join(VOL, r))]
if not coda:
    sys.exit("La coda è vuota: niente da stimare.")


def hms(s):
    s = int(s)
    if s < 60:
        return "meno di un minuto"
    h, m = s // 3600, (s % 3600) // 60
    return f"{h} h {m:02d} min" if h else f"{m} min"


# 1. durate
dim = {r: os.path.getsize(os.path.join(VOL, r)) for r in coda}
camp = coda if len(coda) <= a.campione else random.Random(1).sample(coda, a.campione)
print(f"Leggo le durate di {len(camp)} video su {len(coda)}...", flush=True)
byte_camp = byte_fare = dur_fare = 0.0; saltati = 0; da_fare = []
for r in camp:
    try:
        info = comune.probe(os.path.join(VOL, r))
    except Exception:
        continue
    byte_camp += dim[r]
    if not info["video"] or info["durata"] <= 0 or comune.leggero(dim[r], info):
        saltati += 1; continue
    dur_fare += info["durata"]; byte_fare += dim[r]; da_fare.append((r, info))
if not da_fare:
    sys.exit("I video sono già leggeri: non c'è niente da ridurre.")
k = sum(dim.values()) / byte_camp            # da campione a coda intera
quota = len(coda) / len(camp)

# 2. prova di codifica: il piu' grande, il mediano e uno a caso
ENC_NOME, ENC = comune.encoder()
da_fare.sort(key=lambda x: -dim[x[0]])
scelti = {da_fare[0][0]: da_fare[0], da_fare[len(da_fare) // 2][0]: da_fare[len(da_fare) // 2]}
x = random.Random(2).choice(da_fare); scelti[x[0]] = x
vel = []
for r, info in scelti.values():
    t = min(a.prova_secondi, max(info["durata"] - 1, 1)); ss = max(0, info["durata"] / 2 - t / 2)
    out = os.path.join(tempfile.gettempdir(), "riduci-stima" + os.path.splitext(r)[1])
    t0 = time.time()
    ok = subprocess.run(comune.comando(os.path.join(VOL, r), out, info, ENC, ss, t), capture_output=True).returncode == 0
    el = time.time() - t0
    try: os.remove(out)
    except OSError: pass
    if ok and el > 0:
        vel.append(t / el)
        print(f"  prova: {os.path.basename(r)} -> {t/el:.1f}x il tempo reale", flush=True)
if not vel:
    sys.exit("La prova di codifica non è riuscita: controlla ffmpeg prima di partire.")
v = len(vel) / sum(1 / x for x in vel)       # media armonica: pesano di piu' i file lenti
n_fare = len(da_fare) * quota
secondi = dur_fare * k / v + n_fare * 3      # + circa 3 s a file per verifica e spostamenti

print()
print(f"Encoder: {ENC_NOME}  ·  velocità misurata: {v:.1f}x il tempo reale")
print(f"Da ridurre: circa {n_fare:.0f} video, {byte_fare*k/1e9:.1f} GB, {hms(dur_fare*k)} di girato")
print(f"Già leggeri, verranno saltati: circa {saltati*quota:.0f} video")
print(f"TEMPO PREVISTO: {hms(secondi)}" + (f" circa (tra {hms(secondi*0.8)} e {hms(secondi*1.4)})" if secondi >= 300 else ""))
print(f"Spazio recuperabile: circa {byte_fare*k*0.9/1e9:.1f} GB, dopo aver svuotato _DA_ELIMINARE")
