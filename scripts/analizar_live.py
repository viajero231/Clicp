#!/usr/bin/env python3
"""Vigilancia automática real para GitHub Actions / hosting con ffmpeg+yt-dlp.

Cada corrida graba un tramo del live, mide movimiento de cámara/escena y
energía de voces segundo a segundo, elige la ventana con más movimiento,
le pone puntuación 1-10, corta el MP4 vertical y lo registra en
cortes-auto.json para que index.html lo muestre solo.
No inventa frases ni participantes: el título dice la hora y la puntuación.
"""
import json, math, os, subprocess, sys, wave
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VIDEO_ID = os.environ.get("VIDEO_ID", "Dxi1CRQMQZo")
SEGUNDOS = int(os.environ.get("SEGUNDOS", "150"))
VENTANA = 35
MIN_SCORE = float(os.environ.get("MIN_SCORE", "6"))

def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)

def grabar(destino: Path) -> bool:
    url = f"https://www.youtube.com/watch?v={VIDEO_ID}"
    # URL directa del stream en vivo (formato liviano)
    r = run(["yt-dlp", "-g", "-f", "231+234/b[height<=480]/b", url])
    urls = [l.strip() for l in r.stdout.splitlines() if l.strip().startswith("http")]
    if not urls:
        print("yt-dlp no entregó stream:", r.stderr[-500:]); return False
    inputs = []
    for u in urls[:2]:
        inputs += ["-i", u]
    maps = ["-map", "0:v"] + (["-map", "1:a"] if len(urls) > 1 else ["-map", "0:a"])
    r = run(["ffmpeg", "-y", "-v", "error", *inputs, "-t", str(SEGUNDOS),
             *maps, "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
             "-c:a", "aac", "-b:a", "96k", str(destino)])
    if r.returncode != 0 or not destino.exists() or destino.stat().st_size < 100_000:
        print("ffmpeg no grabó el tramo:", r.stderr[-500:]); return False
    return True

def energia_audio(video: Path):
    wav = video.with_suffix(".wav")
    run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vn",
         "-ac", "1", "-ar", "16000", str(wav)])
    rms = []
    with wave.open(str(wav)) as w:
        n, rate = w.getnframes(), w.getframerate()
        data = w.readframes(n)
    import array
    a = array.array("h"); a.frombytes(data[: len(data)//2*2])
    for s in range(int(n / rate)):
        seg = a[s*rate:(s+1)*rate]
        if seg:
            rms.append(math.sqrt(sum(x*x for x in seg) / len(seg)) / 32768)
    wav.unlink(missing_ok=True)
    return rms

def cambios_escena(video: Path):
    r = run(["ffmpeg", "-i", str(video), "-filter:v",
             "select='gt(scene,0.35)',showinfo", "-f", "null", "-"])
    tiempos = []
    for linea in r.stderr.splitlines():
        if "pts_time:" in linea:
            try: tiempos.append(float(linea.split("pts_time:")[1].split()[0]))
            except Exception: pass
    return tiempos

def puntuar(rms, escenas):
    """Devuelve (inicio, score, razones) de la mejor ventana de 35 s."""
    ventana = min(VENTANA, len(rms))
    if ventana < 10:
        return 0, 0, []
    mejor = None
    for ini in range(0, len(rms) - ventana + 1, 5):
        w = rms[ini:ini+ventana]
        media = sum(w)/len(w)
        pico = max(w)
        activos = sum(1 for x in w if x > 0.03) / len(w)      # voces presentes
        saltos = sum(1 for i in range(1, len(w)) if abs(w[i]-w[i-1]) > 0.05)
        cortes_cam = sum(1 for t in escenas if ini <= t < ini+ventana)
        # Puntuación por movimiento real: voces, picos, reacciones y cámara
        score = 2.5 + activos*2.2 + min(pico*4, 1.8) + min(saltos*0.12, 1.5) \
              + min(cortes_cam*0.35, 1.4) + min(media*6, 1.0)
        score = round(max(1, min(10, score)))
        if mejor is None or score > mejor[1]:
            razones = [
                f"Voces activas en {round(activos*100)}% del tramo",
                f"{cortes_cam} cambios de cámara/escena en {ventana} s",
                f"{saltos} subidas fuertes de voz (reacciones)",
            ]
            mejor = (ini, score, razones)
    return mejor

def actividad_comentarios():
    """Cuenta comentarios recientes del chat del live (señal de momento caliente)."""
    import glob, json as _json
    run(["yt-dlp", "--skip-download", "--write-subs", "--sub-langs", "live_chat",
         "-o", str(ROOT / "_chat"), f"https://www.youtube.com/watch?v={VIDEO_ID}"])
    total = 0
    for f in glob.glob(str(ROOT / "_chat*.json")):
        try:
            datos = _json.loads(Path(f).read_text(errors="ignore"))
            total += len(datos) if isinstance(datos, list) else 1
        except Exception:
            pass
        Path(f).unlink(missing_ok=True)
    return total

def main():
    tmp = ROOT / "_tramo.mp4"
    fuente = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if fuente and fuente.exists():
        video = fuente  # modo prueba con un archivo local
    else:
        if not grabar(tmp):
            print("Sin tramo: live apagado o YouTube bloqueó la grabación.")
            return 0
        video = tmp
    rms = energia_audio(video)
    escenas = cambios_escena(video)
    ini, score, razones = puntuar(rms, escenas)
    # Comentarios: si la audiencia está comentando mucho, es momento caliente
    if not fuente:
        comentarios = actividad_comentarios()
        print(f"Comentarios recientes en el chat: {comentarios}")
        if comentarios >= 200:
            score = min(10, score + 2)
            razones.append(f"Chat explotando: {comentarios} comentarios recientes")
        elif comentarios >= 60:
            score = min(10, score + 1)
            razones.append(f"Muchos comentarios en el chat ({comentarios})")
    print(f"Mejor ventana: segundo {ini}, puntuación {score}/10, {razones}")
    if score < MIN_SCORE:
        print(f"Debajo de {MIN_SCORE}/10: no se guarda corte flojo.")
        tmp.unlink(missing_ok=True); return 0
    ahora = datetime.now(timezone.utc)
    nombre = f"corte-auto-{ahora:%Y%m%d-%H%M}-{score}de10.mp4"
    salida = ROOT / "assets" / "cortes" / nombre
    salida.parent.mkdir(parents=True, exist_ok=True)
    r = run(["ffmpeg", "-y", "-v", "error", "-ss", str(ini), "-i", str(video),
             "-t", str(VENTANA), "-filter_complex",
             "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,gblur=sigma=24[bg];"
             "[0:v]scale=1080:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,format=yuv420p[v]",
             "-map", "[v]", "-map", "0:a?", "-c:v", "libx264", "-preset", "veryfast",
             "-crf", "26", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(salida)])
    if r.returncode != 0:
        print("No se pudo cortar:", r.stderr[-500:]); return 1
    registro = ROOT / "cortes-auto.json"
    lista = json.loads(registro.read_text()) if registro.exists() else []
    lista.insert(0, {
        "id": nombre, "score": score, "file": nombre, "dur": VENTANA,
        "title": f"👀🔥 MOVIMIENTO EN LA CASA {ahora:%H:%M} UTC — puntuación automática {score}/10 | La Casa de Alofoke 3",
        "tags": "#LaCasaDeAlofoke3 #Alofoke #CasaAlofokeClips #AlofokeClips #RealityShow #RD #fyp #parati #viral #Momento",
        "reasons": razones, "people": "", "tipoLabel": "automático: movimiento y voces",
        "lugar": "", "dateLabel": f"{ahora:%d %b %Y}",
    })
    # Conservar los 20 más recientes y borrar MP4 viejos del automático
    for viejo in lista[20:]:
        (ROOT / "assets" / "cortes" / viejo.get("file", "")).unlink(missing_ok=True)
    registro.write_text(json.dumps(lista[:20], ensure_ascii=False, indent=1))
    tmp.unlink(missing_ok=True)
    print("Corte guardado:", nombre)
    return 0

if __name__ == "__main__":
    sys.exit(main())
