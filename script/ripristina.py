#!/usr/bin/env python3
"""Annulla la riduzione: rimette gli originali al loro posto leggendo i registri del lavoro.
La versione ridotta non si cancella: va nel cestino accanto all'originale, con ".ridotto" nel nome.

Uso: ripristina.py --lavoro <cartella> [--volume <radice>] [--filtro "testo nel percorso"] [--esegui]
Senza --esegui mostra soltanto cosa farebbe. I file gia' ripristinati finiscono in ripristinati.tsv."""
import os, sys, json, glob, time, argparse
for _f in (sys.stdout, sys.stderr):
    try: _f.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

ap = argparse.ArgumentParser()
ap.add_argument("--lavoro", required=True); ap.add_argument("--volume", default=None)
ap.add_argument("--filtro", default=""); ap.add_argument("--esegui", action="store_true")
a = ap.parse_args()
vol = a.volume or json.load(open(os.path.join(a.lavoro, "lavoro.json"), encoding="utf-8"))["volume"]
FATTI = os.path.join(a.lavoro, "ripristinati.tsv")
gia = {r.split("\t")[1] for r in open(FATTI, encoding="utf-8")} if os.path.exists(FATTI) else set()


def libero(p):
    if not os.path.exists(p):
        return p
    b, e = os.path.splitext(p); n = 2
    while os.path.exists(f"{b} ({n}){e}"):
        n += 1
    return f"{b} ({n}){e}"


n = 0
for reg in sorted(glob.glob(os.path.join(a.lavoro, "registro-*.tsv"))):
    righe = [r.rstrip("\n").split("\t") for r in open(reg, encoding="utf-8")]
    annullati = {c[2] for c in righe if len(c) >= 3 and c[1] == "ANNULLATO"}
    for c in righe:
        if len(c) < 5 or a.filtro not in c[1] or c[2] in gia or c[2] in annullati:
            continue
        att = os.path.join(vol, *c[1].split("/"))
        orig = os.path.join(vol, *c[2].split("/"))
        if not os.path.exists(orig):
            print(f"MANCA l'originale (cestino gia' svuotato?): {c[2]}"); continue
        n += 1
        print(("RIPRISTINO " if a.esegui else "ripristinerei ") + c[1])
        if a.esegui:
            if os.path.exists(att):
                b, e = os.path.splitext(orig)
                os.rename(att, libero(b + ".ridotto" + e))
            os.makedirs(os.path.dirname(att), exist_ok=True)
            os.rename(orig, att)
            with open(FATTI, "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%F %T')}\t{c[2]}\t{c[1]}\n")
print(f"{n} file {'ripristinati' if a.esegui else 'da ripristinare (aggiungi --esegui)'}")
