"""Narração (Piper TTS, gratuito e local) e montagem do Reels com ffmpeg.

O vídeo mostra os mesmos cards do carrossel, cada um na tela pelo tempo da
sua leitura, em formato vertical 1080x1920 (o card 4:5 fica centralizado
sobre o próprio fundo desfocado).
"""
from __future__ import annotations

import re
import subprocess
import tempfile
import wave
from pathlib import Path

from PIL import Image, ImageFilter

from cards import agrupar, TEMA
from liturgia import Leitura

PASTA_VOZES = Path(__file__).parent / "vozes"
VOZ_PADRAO = "pt_BR-faber-medium"
VELOCIDADE = 1.08          # >1 = mais devagar (length_scale do Piper)
PAUSA = 0.8                # segundos de silêncio após cada card
RW, RH = 1080, 1920


def _ffmpeg() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def falar(texto: str, destino: Path, voz: str = VOZ_PADRAO) -> float:
    """Gera um WAV e devolve a duração em segundos."""
    from piper import PiperVoice, SynthesisConfig
    if not hasattr(falar, "_cache"):
        falar._cache = {}
    if voz not in falar._cache:
        falar._cache[voz] = PiperVoice.load(str(PASTA_VOZES / f"{voz}.onnx"))
    with wave.open(str(destino), "wb") as wf:
        falar._cache[voz].synthesize_wav(texto, wf, syn_config=SynthesisConfig(length_scale=VELOCIDADE))
    with wave.open(str(destino), "rb") as wf:
        return wf.getnframes() / wf.getframerate()


def _vertical(card: Path, destino: Path) -> None:
    img = Image.open(card).convert("RGB")
    fundo = img.resize((RW, int(RW * img.height / img.width))).resize((RW, RH)).filter(ImageFilter.GaussianBlur(40))
    fundo = Image.blend(fundo, Image.new("RGB", (RW, RH), (0, 0, 0)), 0.35)
    fundo.paste(img, (0, (RH - img.height) // 2))
    fundo.save(destino, quality=95)


def roteiro(leit: Leitura) -> list[str]:
    """Texto falado de cada card, na mesma ordem dos cards."""
    grupos = agrupar(leit.versiculos, TEMA["max_itens"] - 2)
    if leit.salmo:
        # R. · estrofe R. · estrofe R. · … · última estrofe · R. (no card final)
        numero = re.sub(r"\(.*?\)|[,.].*$", "", leit.referencia).strip()
        refrao = leit.refrao.rstrip(".!") + "."
        nome = f"Salmo {numero}. " if numero[:1].isdigit() else ""
        falas = [f"Salmo Responsorial. {nome}Refrão: {refrao}"]
        for i, grupo in enumerate(grupos):
            texto = " ".join(v.texto for v in grupo)
            falas.append(texto if i == len(grupos) - 1 else f"{texto} {refrao}")
        falas.append(refrao)
        return falas
    falas = [leit.titulo + "."]
    for grupo in grupos:
        falas.append(" ".join(v.texto for v in grupo))
    falas.append("Palavra da Salvação." if leit.rotulo == "Evangelho" else "Palavra do Senhor.")
    return falas


def montar_reels(leit: Leitura, cards_jpg: list[Path], destino: Path, voz: str = VOZ_PADRAO) -> Path:
    falas = roteiro(leit)
    if len(falas) != len(cards_jpg):
        raise RuntimeError(f"{len(falas)} falas para {len(cards_jpg)} cards")
    ff = _ffmpeg()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        partes = []
        for i, (fala, card) in enumerate(zip(falas, cards_jpg)):
            wav, quadro, parte = tmp / f"{i}.wav", tmp / f"{i}.jpg", tmp / f"{i}.mp4"
            dur = falar(fala, wav, voz) + PAUSA
            _vertical(card, quadro)
            subprocess.run([ff, "-y", "-loglevel", "error", "-loop", "1", "-framerate", "30", "-i", str(quadro),
                            "-i", str(wav), "-af", f"apad,aresample=48000", "-t", f"{dur:.2f}",
                            "-vf", "scale=out_range=tv,format=yuv420p",
                            "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-pix_fmt", "yuv420p",
                            "-r", "30", "-c:a", "aac", "-b:a", "128k", "-ac", "2", str(parte)], check=True)
            partes.append(parte)
        lista = tmp / "lista.txt"
        lista.write_text("".join(f"file '{p.as_posix()}'\n" for p in partes), "utf-8")
        destino.parent.mkdir(parents=True, exist_ok=True)
        # Recodifica numa passada só (fps constante, GOP fechado, áudio contínuo): a junção com
        # "-c copy" deixava lacunas de tempo que o Instagram recusa em vídeos mais longos.
        subprocess.run([ff, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lista),
                        "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast",
                        "-tune", "stillimage", "-profile:v", "high", "-g", "60", "-keyint_min", "60",
                        "-crf", "28", "-maxrate", "1000k", "-bufsize", "2000k",
                        "-sc_threshold", "0", "-af", "aresample=async=1:first_pts=0",
                        "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
                        "-avoid_negative_ts", "make_zero", "-movflags", "+faststart", str(destino)], check=True)
    return destino
