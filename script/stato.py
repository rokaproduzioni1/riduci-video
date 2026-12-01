#!/usr/bin/env python3
"""Stato di un lavoro di riduzione: fatti, spazio, errori, ultimo log di ogni computer.
Uso: stato.py <cartella del lavoro>"""
import os, sys, glob, json, time
for _f in (sys.stdout, sys.stderr):
    try: _f.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

LAV = sys.argv[1]
info = json.load(open(os.path.join(LAV, "lavoro.json"), encoding="utf-8"))
coda = sum(1 for r in open(os.path.join(LAV, "coda.txt"), encoding="utf-8") if r.strip())
print(f"Lavoro: {info['nome']}  (soglia {info['soglia_mb']:.0f} MB, creato {info['creato']})")
print(f"In coda {coda} file, {info['byte']/1e9:.1f} GB; esaminati {len(os.listdir(os.path.join(LAV, 'lock')))}")
chi = {os.path.basename(p)[len("registro-"):-4] for p in glob.glob(os.path.join(LAV, "registro-*.tsv"))} | \
      {os.path.basename(p)[len("log-"):-4] for p in glob.glob(os.path.join(LAV, "log-*.txt"))}
tot_o = tot_n = 0
for c in sorted(chi):
    n = o = nb = 0
    reg = os.path.join(LAV, f"registro-{c}.tsv")
    if os.path.exists(reg):
        righe_reg = [r.rstrip("\n").split("\t") for r in open(reg, encoding="utf-8")]
        annullati = {x[2] for x in righe_reg if len(x) >= 3 and x[1] == "ANNULLATO"}
        for x in righe_reg:
            if len(x) >= 5 and x[2] not in annullati:
                n += 1; o += int(x[3]); nb += int(x[4])
    tot_o += o; tot_n += nb
    lg = os.path.join(LAV, f"log-{c}.txt")
    righe = open(lg, encoding="utf-8").read().splitlines() if os.path.exists(lg) else []
    err = sum(1 for r in righe if " ERRORE " in r)
    eta = (time.time() - os.path.getmtime(lg)) / 60 if os.path.exists(lg) else 0
    print(f"- {c}: {n} file, {(o-nb)/1e9:.1f} GB in meno, {err} errori; "
          f"ultimo log {eta:.0f} min fa: {(righe[-1] if righe else '')[:110]}")
print(f"Totale: {(tot_o-tot_n)/1e9:.1f} GB in meno su {tot_o/1e9:.1f} GB di originali")
print(f"Originali da controllare e poi svuotare a mano: {os.path.join(info['volume'], info['cestino'])}")
