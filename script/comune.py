"""Funzioni condivise: ffmpeg, encoder, analisi dei video, comando di codifica."""
import os, sys, json, shutil, subprocess

for _f in (sys.stdout, sys.stderr):   # Windows con uscita rediretta: niente crash sui nomi accentati
    try: _f.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

if sys.platform == "darwin":  # Homebrew non sempre e' nel PATH dei processi lanciati da Claude
    os.environ["PATH"] = os.pathsep.join(["/opt/homebrew/bin", "/usr/local/bin", os.environ.get("PATH", "")])

EST = (".mp4", ".mov", ".m4v")
FORMATO = {".mov": "mov", ".mp4": "mp4", ".m4v": "mp4"}   # .m4v da solo farebbe un flusso grezzo
ALTRI = (".mxf", ".mts", ".m2ts", ".avi", ".mkv", ".mpg", ".wmv", ".3gp")


def strumenti_ok():
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def encoder():
    """(nome, opzioni). Mac: codifica hardware; altrove NVENC se funziona, se no libx265."""
    if sys.platform == "darwin":
        return "hevc_videotoolbox", ["-c:v", "hevc_videotoolbox", "-q:v", "60"]
    enc = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
    if "hevc_nvenc" in enc and subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=256x256:d=0.1", "-c:v", "hevc_nvenc",
             "-f", "null", "-"], capture_output=True).returncode == 0:
        return "hevc_nvenc", ["-c:v", "hevc_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "28", "-b:v", "0"]
    return "libx265", ["-c:v", "libx265", "-preset", "fast", "-crf", "23", "-x265-params", "log-level=error"]


def probe(p):
    """Durata, lato corto, codec, 10 bit, tag colore e tracce audio del primo video."""
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "format=duration:stream=index,codec_type,codec_name,width,height,pix_fmt,channels,"
                        "color_primaries,color_transfer,color_space",
                        "-of", "json", p], capture_output=True, text=True, timeout=300)
    d = json.loads(r.stdout or "{}")
    st = d.get("streams", [])
    vs = [s for s in st if s.get("codec_type") == "video" and s.get("codec_name") not in ("mjpeg", "png")]
    au = [s for s in st if s.get("codec_type") == "audio"]
    v = vs[0] if vs else {}
    w, h = int(v.get("width") or 0), int(v.get("height") or 0)
    return {
        "durata": float(d.get("format", {}).get("duration") or 0),
        "video": bool(vs),
        "indice": int(v.get("index", 0)),
        "corto": min(w, h) if w and h else max(w, h),
        "codec": v.get("codec_name"),
        "dieci_bit": any(x in (v.get("pix_fmt") or "") for x in ("10", "12")),
        "colore": {k: v.get(k) for k in ("color_primaries", "color_transfer", "color_space")
                   if v.get(k) and v.get(k) not in ("unknown", "reserved")},
        "canali": [int(a.get("channels") or 2) for a in au],
    }


def leggero(size, info):
    """Gia' leggero: lato corto <= 1080 e HEVC, oppure sotto 25 Mbit/s."""
    return info["corto"] <= 1080 and (info["codec"] == "hevc" or size / max(info["durata"], 1) * 8 < 25e6)


def comando(src, dst, info, enc_opz, ss=None, t=None):
    """Lato corto a 1080 (orizzontali e verticali), 10 bit se la sorgente e' a 10 bit, tag colore copiati,
    tutte le tracce audio in AAC con bitrate in base ai canali, metadati (timecode compreso)."""
    ext = os.path.splitext(src)[1].lower()
    scala = "scale='if(gt(iw,ih),-2,min(1080,iw))':'if(gt(iw,ih),min(1080,ih),-2)'"
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y"]
    if ss is not None:
        cmd += ["-ss", f"{ss:.2f}", "-t", f"{t:.2f}"]
    cmd += ["-i", src, "-map", f"0:{info['indice']}", "-map", "0:a?", "-vf", scala] + enc_opz
    if info["dieci_bit"]:
        cmd += ["-pix_fmt", "yuv420p10le" if "libx265" in enc_opz else "p010le"]
        if "libx265" not in enc_opz:
            cmd += ["-profile:v", "main10"]
    else:
        cmd += ["-pix_fmt", "yuv420p"]
    for k, val in info["colore"].items():
        cmd += ["-" + {"color_transfer": "color_trc", "color_space": "colorspace"}.get(k, k), val]
    cmd += ["-tag:v", "hvc1", "-c:a", "aac"]
    for i, ch in enumerate(info["canali"]):
        cmd += [f"-b:a:{i}", f"{min(96 * ch, 512)}k"]
    cmd += ["-map_metadata", "0", "-movflags", "+faststart", "-f", FORMATO.get(ext, "mp4"), dst]
    return cmd


def timeout(durata, enc_nome):
    return max(1800, durata * (12 if enc_nome == "libx265" else 4))
