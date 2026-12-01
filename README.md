# riduci-video-locale

Skill per [Claude Code](https://claude.com/claude-code) che riduce i video più grandi di 150 MB ricodificandoli in **1080p H.265**:
si recupera di solito il 90-98% dello spazio. Lavora sul computer dove gira Claude.

- Prima di partire mostra **quali cartelle e file** verranno toccati e **quanto tempo** ci vorrà (prova la codifica vera sul tuo computer).
- Tiene lo stesso nome e la stessa cartella, così i progetti di montaggio continuano a trovare i file.
- **Non cancella niente**: gli originali vanno in `_DA_ELIMINARE` sullo stesso disco, con un registro. Si può annullare tutto con `ripristina.py`.
- Gestisce video verticali, 10 bit con tag colore, più tracce audio; si può interrompere e riprendere.

## Installazione
Servono Python 3, ffmpeg e git.

**Mac / Linux**
```
git clone https://github.com/rokaproduzioni1/riduci-video.git ~/.claude/skills/riduci-video-locale
```
**Windows (PowerShell)**
```
git clone https://github.com/rokaproduzioni1/riduci-video.git "$env:USERPROFILE\.claude\skills\riduci-video-locale"
```
ffmpeg: Mac `brew install ffmpeg` · Linux `sudo apt install ffmpeg` · Windows `winget install ffmpeg`.

Poi apri Claude Code e scrivi per esempio: *"riduci i video di questa cartella"* e trascina la cartella nella finestra.

Aggiornare: `git -C ~/.claude/skills/riduci-video-locale pull`

## Come funziona
1. Indichi (o trascini) cartelle e file.
2. Claude crea la coda (`crea_coda.py`) e la stima (`stima.py`): elenco per cartella, GB, tempo previsto, cosa resta fuori.
3. Dopo il tuo ok parte `riduci.py`, un file alla volta. `stato.py` mostra l'avanzamento.
4. Controlli i file e svuoti tu `_DA_ELIMINARE` quando sei sicuro.

Cartelle da non toccare mai: scrivile, una per riga, in `~/.config/riduci-video/escludi.txt`.
