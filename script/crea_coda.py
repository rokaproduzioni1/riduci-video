#!/usr/bin/env python3
"""Crea un lavoro di riduzione video: cerca i video piu' grandi della soglia, scrive la coda e l'anteprima.
Non tocca nessun video.

Uso:
  crea_coda.py --lavoro <cartella del lavoro> --nome "Nome lavoro" --cartelle <cartelle o file...>
               [--volume <radice del disco>] [--soglia-mb 150] [--anni 2022 2023 ...] [--solo-girato]
               [--giorni-minimi 90] [--escludi "Nome cartella" ...]

- --cartelle: cartelle e singoli file, con percorso completo (anche trascinati nel Terminale).
  Con --volume si possono scrivere anche relativi al volume.
- Senza --volume: la cartella comune a tutto quello che e' stato scelto. Il cestino _DA_ELIMINARE nasce li' dentro,
  sullo stesso disco, cosi' lo spostamento e' istantaneo. Tutto deve stare sullo stesso disco: altrimenti un lavoro per disco.
- Cartelle escluse: di sistema, cestini, librerie (.fcpbundle, .photoslibrary...), quelle passate con --escludi
  e quelle scritte una per riga in ~/.config/riduci-video/escludi.txt.
- Scrive: coda.txt (dal piu' grande), anteprima.txt (per cartella), lavoro.json, altri-formati.txt, esclusi.txt.
"""
import os, re, sys, json, time, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from comune import EST, ALTRI

SISTEMA = {"_DA_ELIMINARE", "@eaDir", "#recycle", "#snapshot", "$RECYCLE.BIN", "System Volume Information",
           "CacheClip", "Proxy", "Optimized Media", "Render Files", "Transcoded Media"}
BUNDLE = re.compile(r"\.(fcpbundle|photoslibrary|logicx|fcpx|imovielibrary|dvr|lrdata|app)$", re.I)
EXPORT = re.compile(r"(^|/)[^/]*(export|consegn|definitiv|bozz|finale|master|render|montato|integrale)[^/]*(/|$)", re.I)
CONFIG = os.path.join(os.path.expanduser("~"), ".config", "riduci-video", "escludi.txt")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lavoro", required=True)
    ap.add_argument("--nome", required=True)
    ap.add_argument("--cartelle", nargs="+", required=True)
    ap.add_argument("--volume", default=None)
    ap.add_argument("--soglia-mb", type=float, default=150)
    ap.add_argument("--anni", nargs="*", default=[])
    ap.add_argument("--solo-girato", action="store_true", help="salta export, bozze, finali, master...")
    ap.add_argument("--giorni-minimi", type=float, default=90, help="salta i file modificati negli ultimi N giorni")
    ap.add_argument("--escludi", nargs="*", default=[], help="nomi di cartelle da non toccare")
    ap.add_argument("--cestino", default=None)
    a = ap.parse_args()

    if os.path.exists(os.path.join(a.lavoro, "coda.txt")):
        sys.exit(f"Il lavoro {a.lavoro} esiste gia': usa un'altra cartella (non si mescolano due code).")

    escludi = set(SISTEMA) | set(a.escludi)
    if os.path.isfile(CONFIG):
        escludi |= {r.strip() for r in open(CONFIG, encoding="utf-8") if r.strip() and not r.startswith("#")}

    # percorsi scelti, tutti assoluti
    if a.volume:
        vol = os.path.abspath(a.volume)
        scelte = [os.path.abspath(c if os.path.isabs(c) else os.path.join(vol, c)) for c in a.cartelle]
    else:
        if not all(os.path.isabs(c) for c in a.cartelle):
            sys.exit("Senza --volume servono percorsi completi (trascina le cartelle nel Terminale).")
        scelte = [os.path.abspath(c) for c in a.cartelle]
        try:
            vol = os.path.commonpath(scelte)
        except ValueError:
            sys.exit("Le cartelle sono su dischi diversi: fai un lavoro per ogni disco.")
        if os.path.isfile(vol):
            vol = os.path.dirname(vol)
    esistenti = [s for s in scelte if os.path.exists(s)]
    for s in scelte:
        if s not in esistenti:
            print(f"ATTENZIONE: non esiste {s}")
        elif os.path.commonpath([vol, s]) != vol:
            sys.exit(f"{s} non e' dentro il volume {vol}.")
    if not esistenti:
        sys.exit("Niente da cercare.")
    if len({os.stat(s).st_dev for s in esistenti} | {os.stat(vol).st_dev}) > 1:
        sys.exit("Le cartelle scelte sono su dischi diversi (o dentro un altro disco montato): fai un lavoro per disco.")

    soglia = a.soglia_mb * 1e6
    limite = time.time() - a.giorni_minimi * 86400
    anni = set(a.anni)
    trovati, altri, saltati_cartelle, visti = [], [], set(), set()
    cont = {"recenti": 0, "sotto": 0}

    def valuta(p, esplicito=False):
        f = os.path.basename(p); low = f.lower()
        if p in visti or f.startswith("._") or f.endswith(".ricodifica-in-corso"):
            return
        visti.add(p)
        if not (low.endswith(EST) or low.endswith(ALTRI)):
            if esplicito: print(f"SALTO (non e' un video gestito): {p}")
            return
        if "\t" in p or "\n" in p:
            print(f"SALTO (nome con tabulazioni o a capo): {p}"); return
        pp = os.path.relpath(p, vol).replace("\\", "/")
        if anni and not (anni & set(pp.split("/"))):
            return
        if a.solo_girato and EXPORT.search(pp):
            return
        try:
            st = os.stat(p)
        except OSError:
            return
        if st.st_size < soglia:
            cont["sotto"] += 1
            if esplicito: print(f"SALTO (sotto {a.soglia_mb:.0f} MB): {p}")
            return
        if st.st_mtime > limite:
            cont["recenti"] += 1
            if esplicito: print(f"SALTO (modificato negli ultimi {a.giorni_minimi:.0f} giorni): {p}")
            return
        (trovati if low.endswith(EST) else altri).append((st.st_size, os.path.relpath(p, vol)))

    for s in esistenti:
        if os.path.isfile(s):
            valuta(s, esplicito=True); continue
        for d, sub, files in os.walk(s):
            tieni = []
            for x in sub:
                if x in escludi or x.startswith(".") or BUNDLE.search(x) or os.path.ismount(os.path.join(d, x)):
                    saltati_cartelle.add(os.path.relpath(os.path.join(d, x), vol))
                else:
                    tieni.append(x)
            sub[:] = tieni
            for f in files:
                valuta(os.path.join(d, f))

    trovati.sort(reverse=True)
    os.makedirs(os.path.join(a.lavoro, "lock"), exist_ok=True)
    with open(os.path.join(a.lavoro, "coda.txt"), "w", encoding="utf-8") as f:
        for _, rel in trovati:
            f.write(rel + "\n")
    cestino = a.cestino or os.path.join("_DA_ELIMINARE", time.strftime("%Y-%m-%d") + " riduzione video - " + a.nome)
    info = {"nome": a.nome, "volume": vol, "creato": time.strftime("%F %T"), "soglia_mb": a.soglia_mb,
            "cestino": cestino, "cartelle": scelte, "anni": a.anni, "solo_girato": a.solo_girato,
            "giorni_minimi": a.giorni_minimi, "file": len(trovati), "byte": sum(s for s, _ in trovati)}
    with open(os.path.join(a.lavoro, "lavoro.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=1)
    with open(os.path.join(a.lavoro, "altri-formati.txt"), "w", encoding="utf-8") as f:
        for s, rel in sorted(altri, reverse=True):
            f.write(f"{s/1e9:.2f} GB\t{rel}\n")
    with open(os.path.join(a.lavoro, "esclusi.txt"), "w", encoding="utf-8") as f:
        for c in sorted(saltati_cartelle):
            f.write(c + "\n")

    per = {}
    for sz, rel in trovati:
        k = os.path.dirname(rel) or "."
        n, b = per.get(k, (0, 0)); per[k] = (n + 1, b + sz)
    ordinate = sorted(per.items(), key=lambda x: -x[1][1])
    with open(os.path.join(a.lavoro, "anteprima.txt"), "w", encoding="utf-8") as f:
        f.write(f"Volume: {vol}\nCestino: {os.path.join(vol, cestino)}\n\n")
        for k, (n, b) in ordinate:
            f.write(f"{b/1e9:8.1f} GB  {n:5d} video  {k}\n")

    tot = info["byte"]
    print(f"Volume: {vol}")
    print(f"Cartelle con video da ridurre: {len(per)} (le prime 25 per peso; tutte in anteprima.txt)")
    for k, (n, b) in ordinate[:25]:
        print(f"  {b/1e9:7.1f} GB  {n:4d} video  {k}")
    print(f"Coda: {len(trovati)} video sopra {a.soglia_mb:.0f} MB, {tot/1e9:.1f} GB "
          f"(recuperabili circa {tot*0.9/1e9:.1f} GB)")
    print(f"Saltati: {cont['recenti']} modificati negli ultimi {a.giorni_minimi:.0f} giorni, {cont['sotto']} sotto soglia, "
          f"{len(saltati_cartelle)} cartelle escluse (esclusi.txt)")
    print(f"Altri formati non gestiti (MXF, MTS, AVI...): {len(altri)} file, "
          f"{sum(s for s, _ in altri)/1e9:.0f} GB -> altri-formati.txt")


if __name__ == "__main__":
    main()
