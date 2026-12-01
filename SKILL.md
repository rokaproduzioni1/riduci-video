---
name: riduci-video-locale
description: Riduce i video più grandi di 150 MB ricodificandoli in 1080p H.265 sul computer dove gira Claude, con lo stesso nome e nella stessa cartella; gli originali vanno in _DA_ELIMINARE con un registro per annullare. Prima mostra quali cartelle e file verranno toccati e quanto tempo ci vorrà. Usala quando l'utente chiede di "ridurre", "alleggerire", "comprimere" o "ricodificare" video, cartelle o un disco per liberare spazio.
---
# Riduci video (su questo computer)

Ricodifica in 1080p H.265 i video sopra i **150 MB**: di solito si recupera il 90-98% dello spazio, con una qualità ancora buona
per rivedere e rimontare. Il lavoro gira **su questo computer**, un file alla volta. Non si cancella mai niente:
gli originali si spostano in `_DA_ELIMINARE` e li butta via l'utente quando ha controllato.

Script nella cartella `script/` di questa skill (Python 3 + ffmpeg/ffprobe, nessuna libreria da installare).
Qui sotto `<skill>` è la cartella di questa skill.
- `crea_coda.py`: cerca i video e prepara l'anteprima, non tocca niente.
- `stima.py`: misura la velocità del computer e stima il tempo, non tocca niente.
- `riduci.py`: fa il lavoro.
- `stato.py`: avanzamento.
- `ripristina.py`: annulla.

## 0. Requisiti
- `ffmpeg` e `ffprobe` nel PATH. Se mancano, chiedi prima di installarli. Mac `brew install ffmpeg`; Linux `sudo apt install ffmpeg`; Windows `winget install ffmpeg`.
- Codifica:
  - Mac: hardware (`hevc_videotoolbox`), veloce, 5-10 volte il tempo reale;
  - Linux e Windows: NVENC se c'è una scheda NVIDIA, se no `libx265` (lento, all'incirca il tempo reale).

## 1. Quali cartelle o file
All'avvio chiedi all'utente **quali cartelle o file** vuole ridurre, se non l'ha già detto. Può trascinarli nella finestra:
i percorsi arrivano con gli spazi preceduti da `\` o tra virgolette, quindi ripuliscili. Non scegliere tu il perimetro.
Crea il lavoro in `~/Riduci video/<AAAA-MM-GG> <nome>/`:
```
python3 "<skill>/script/crea_coda.py" --lavoro "$HOME/Riduci video/2026-12-01 Archivio 2023" \
  --nome "Archivio 2023" --cartelle "/Volumes/Disco/Archivio/2023" "/Volumes/Disco/Varie/intervista.mov"
```
Opzioni:
- `--soglia-mb` (predefinita 150);
- `--solo-girato`: salta export, bozze, finali e master;
- `--anni 2022 2023`;
- `--giorni-minimi` (predefinito 90: i file modificati di recente sono probabilmente lavori in corso);
- `--escludi "Nome cartella"`: per escluderla sempre, scrivila in `~/.config/riduci-video/escludi.txt`, un nome per riga.
Ogni lavoro ha la sua cartella. Le cartelle scelte devono stare sullo stesso disco: se sono su dischi diversi, fai un lavoro per disco.

## 2. Anteprima e stima, PRIMA di partire
Lancia subito la stima, che prova la codifica vera su 3 file per circa un minuto:
```
python3 "<skill>/script/stima.py" --lavoro "<lavoro>"
```
Poi presenta all'utente, in chiaro e in un unico messaggio:
- **cosa viene toccato**: le cartelle, in ordine di peso, con GB e numero di video (dall'uscita di `crea_coda.py` o da `anteprima.txt`).
  Se i file sono pochi elencali uno per uno; se le cartelle sono molte, mostra le principali e di' dove sta l'elenco completo;
- **cosa resta fuori**: i file recenti, le cartelle escluse (`esclusi.txt`), i video già leggeri e i formati non gestiti
  (`altri-formati.txt`: MXF, MTS, AVI…; si gestiscono .mp4, .mov e .m4v);
- **quanto ci vuole**: il "TEMPO PREVISTO" della stima, con la forchetta, e se conviene lanciarlo di notte;
- **quanto spazio si recupera** e dove finiscono gli originali (`<cartella comune>/_DA_ELIMINARE/<data> riduzione video - <nome>/`).
Parti **solo dopo l'ok**. Se l'utente vuole cambiare qualcosa, crea un nuovo lavoro con altre cartelle o opzioni.

## 3. Avvio
- Mac: `caffeinate -i python3 "<skill>/script/riduci.py" --lavoro "<lavoro>" --ore 24`
  (caffeinate tiene sveglio il Mac; un portatile è meglio tenerlo collegato alla corrente).
- Linux e Windows: lo stesso comando senza `caffeinate` (su Windows `python` invece di `python3`).
Lancialo in background (per esempio con `run_in_background`) e non lanciarne due insieme sullo stesso computer.
Lo script non parte se sul disco restano meno di 300 GB liberi: per un disco piccolo aggiungi `--min-liberi-gb 20`.
Lo spazio si libera davvero solo quando l'utente svuota `_DA_ELIMINARE`. Fino ad allora sul disco ci sono gli originali più le versioni ridotte, che pesano poco.

## 4. Cosa fa per ogni file (è già nello script)
1. Lo prenota con un lock.
2. Lo codifica in una cartella temporanea (`~/riduci-video-tmp`): lato corto a 1080, quindi i verticali restano verticali; il 10 bit resta a 10 bit, con i tag colore e tutte le tracce audio.
3. Controlla che durata e numero di tracce audio siano uguali all'originale e che l'originale non sia cambiato nel frattempo.
4. Copia la nuova versione accanto all'originale e la verifica.
5. Scrive la riga nel registro, sposta l'originale in `_DA_ELIMINARE` e mette la nuova versione con lo stesso nome e la stessa data. Se qualcosa va storto a metà, rimette l'originale al suo posto.
Salta i file già leggeri (lato corto ≤1080 e HEVC, oppure sotto 25 Mbit/s) e quelli che risparmierebbero meno del 20%.
Si ferma a fine tempo (`--ore`) e dopo 5 errori di fila. Se viene interrotto si può rilanciare: riprende da dove era arrivato e recupera il file lasciato a metà.

## 5. Durante e dopo
- Avanzamento: `python3 "<skill>/script/stato.py" "<lavoro>"`.
- Alla fine: file fatti, GB recuperabili, eventuali errori con il nome del file e dove sono gli originali da controllare e poi svuotare.
- I progetti di montaggio (DaVinci, Premiere, Final Cut) che usano quei file trovano la versione 1080p con lo stesso nome.
- Annullare: `python3 "<skill>/script/ripristina.py" --lavoro "<lavoro>" [--filtro "testo nel percorso"]` mostra cosa farebbe;
  con `--esegui` rimette gli originali (la versione ridotta va nel cestino come `.ridotto`).
