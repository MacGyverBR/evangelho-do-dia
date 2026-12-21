"""Narração (Supertonic 3, gratuito e local) e montagem do Reels com ffmpeg.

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

PASTA_VOZES = Path(__file__).parent / "vozes" / "supertonic"
# Vozes: mulher1 a mulher5 e homem1 a homem5
VOZES = {**{f"mulher{i + 1}": i for i in range(5)}, **{f"homem{i + 1}": i + 5 for i in range(5)}}
VOZ_PADRAO = "homem5"
VELOCIDADE = 0.95          # <1 = mais devagar
PASSOS = 32                # qualidade da síntese (mais passos = mais lento e mais limpo)
TOMADAS = 5                # tentativas por frase até sair uma leitura limpa
ERRO_MAX = 0.03            # diferença aceita entre o texto e o que o conferente ouviu
ALONGA_MAX = 0.32          # som contínuo mais longo aceito, em segundos ("eeeee disse")
PASTA_CONFERENTE = Path(__file__).parent / "vozes" / "conferente"
TRANSICAO = 0.5            # segundos do esmaecer entre páginas (acontece dentro da pausa)
PAUSA_MEIO = 0.6           # pausa menor quando a frase continua na página seguinte
PAUSA = 1.0                # segundos de silêncio após cada card
RW, RH = 1080, 1920


def _ffmpeg() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def _motor():
    if not hasattr(_motor, "_tts"):
        import sherpa_onnx as so
        p = lambda n: str(PASTA_VOZES / n)
        _motor._tts = so.OfflineTts(so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(
            supertonic=so.OfflineTtsSupertonicModelConfig(
                duration_predictor=p("duration_predictor.int8.onnx"), text_encoder=p("text_encoder.int8.onnx"),
                vector_estimator=p("vector_estimator.int8.onnx"), vocoder=p("vocoder.int8.onnx"),
                tts_json=p("tts.json"), unicode_indexer=p("unicode_indexer.bin"), voice_style=p("voice.bin")),
            num_threads=2)))
    return _motor._tts


def frases(texto: str, limite: int = 160) -> list[str]:
    """Divide em frases curtas: com o parágrafo inteiro de uma vez, a voz gagueja."""
    texto = re.sub(r"[\"“”«»‘]", "", texto).strip()
    saida = []
    for f in re.split(r"(?<=[.!?:])\s+", texto):
        while len(f) > limite and re.search(r"[,;] ", f[40:limite]):
            corte = max(f.rfind("; ", 40, limite), f.rfind(", ", 40, limite)) + 1
            saida.append(f[:corte])
            f = f[corte:].strip()
        if saida and len(f) < 25 and len(saida[-1]) + len(f) < limite and saida[-1][-1] in ",;":
            saida[-1] += " " + f   # pedaço curto sozinho sai embolado
        elif f:
            saida.append(f)
    return saida


def _letras(t: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFD", t.lower())
    return re.sub(r"[^a-z]", "", t)


def _distancia(a: str, b: str) -> int:
    ant = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        lin = [i]
        for j, y in enumerate(b, 1):
            lin.append(min(ant[j] + 1, lin[-1] + 1, ant[j - 1] + (x != y)))
        ant = lin
    return ant[-1]


def _ouvir(amostras, taxa: int) -> tuple[str, float]:
    """Transcreve som a som (sem corrigir gaguejos) e mede o som contínuo mais longo."""
    import numpy as np
    import sherpa_onnx as so
    if not hasattr(_ouvir, "_rec"):
        _ouvir._rec = so.OfflineRecognizer.from_omnilingual_asr_ctc(
            model=str(PASTA_CONFERENTE / "model.int8.onnx"), tokens=str(PASTA_CONFERENTE / "tokens.txt"),
            num_threads=2)
    fluxo = _ouvir._rec.create_stream()
    fluxo.accept_waveform(taxa, amostras)
    _ouvir._rec.decode_stream(fluxo)
    r, passo = fluxo.result, taxa // 100
    piso, longo = 0.1 * float(np.sqrt((amostras ** 2).mean())), 0.0
    for ini, fim in zip(r.timestamps, r.timestamps[1:]):
        t = amostras[int(ini * taxa):int(fim * taxa)]
        n = len(t) // passo
        if n:
            nivel = np.sqrt((t[:n * passo].reshape(n, passo) ** 2).mean(axis=1))
            longo = max(longo, float((nivel > piso).sum()) / 100)
    return r.text, longo


def _frase(texto: str, voz: str):
    """Gera a frase, confere e repete se sair com defeito; fica com a melhor tomada."""
    import numpy as np
    import sherpa_onnx as so
    cfg = so.GenerationConfig()
    cfg.sid, cfg.num_steps, cfg.speed, cfg.extra = VOZES[voz], PASSOS, VELOCIDADE, {"lang": "pt"}
    alvo, melhor = _letras(texto), None
    for n in range(1, TOMADAS + 1):
        audio = _motor().generate(texto, cfg)
        som, taxa = np.array(audio.samples, dtype="float32"), audio.sample_rate
        if not len(som):
            continue
        if not PASTA_CONFERENTE.exists():
            print("  AVISO: conferente de voz ausente; narração sem conferência")
            return som, taxa
        ouvido, longo = _ouvir(som, taxa)
        erro = _distancia(alvo, _letras(ouvido)) / max(len(alvo), 1)
        nota = erro + max(0.0, longo - ALONGA_MAX)
        if melhor is None or nota < melhor[0]:
            melhor = (nota, som, taxa, ouvido, longo)
        if erro <= ERRO_MAX and longo <= ALONGA_MAX:
            break
    if melhor is None:
        raise RuntimeError(f"a voz não gerou áudio para: {texto[:60]}")
    _frase.log.append((n, round(melhor[0], 3), texto, melhor[3], round(melhor[4], 2)))
    return melhor[1], melhor[2]


_frase.log = []


def falar(texto: str, destino: Path, voz: str = VOZ_PADRAO) -> float:
    """Gera um WAV e devolve a duração em segundos."""
    import numpy as np
    partes, taxa = [], 44100
    for f in frases(texto):
        som, taxa = _frase(f, voz)
        forte = np.flatnonzero(np.abs(som) > 0.01)
        if len(forte):  # apara o silêncio das pontas e põe uma pausa regular
            folga = int(0.05 * taxa)
            som = som[max(0, forte[0] - folga): forte[-1] + folga]
        pausa = 0.45 if f[-1] in ".!?" else 0.28
        partes += [som, np.zeros(int(pausa * taxa), dtype="float32")]
    pcm = (np.clip(np.concatenate(partes[:-1]), -1, 1) * 32767).astype("<i2")
    with wave.open(str(destino), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(taxa)
        wf.writeframes(pcm.tobytes())
    return len(pcm) / taxa


def _vertical(card: Path, destino: Path) -> None:
    img = Image.open(card).convert("RGB")
    fundo = img.resize((RW, int(RW * img.height / img.width))).resize((RW, RH)).filter(ImageFilter.GaussianBlur(40))
    fundo = Image.blend(fundo, Image.new("RGB", (RW, RH), (0, 0, 0)), 0.35)
    fundo.paste(img, (0, (RH - img.height) // 2))
    fundo.save(destino, quality=95)


def roteiro(leit: Leitura) -> list[str]:
    """Texto falado de cada card, na mesma ordem dos cards."""
    grupos = getattr(leit, "paginas", None) or agrupar(leit.versiculos, TEMA["max_itens"] - 2)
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
    """Cada página fica na tela enquanto é lida e esmaece para a seguinte na pausa da voz."""
    falas = roteiro(leit)
    if len(falas) != len(cards_jpg):
        raise RuntimeError(f"{len(falas)} falas para {len(cards_jpg)} cards")
    fps = 30
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        quadros, paginas, som, taxa = [], [], b"", 0
        for i, (fala, card) in enumerate(zip(falas, cards_jpg)):
            wav = tmp / f"{i}.wav"
            falar(fala, wav, voz)
            with wave.open(str(wav), "rb") as wf:
                taxa, pcm = wf.getframerate(), wf.readframes(wf.getnframes())
            pausa = PAUSA if re.search(r"[.!?][”\"’)]*$", fala.strip()) else PAUSA_MEIO
            n = round((len(pcm) / 2 / taxa + pausa) * fps)        # página em quadros inteiros: voz e imagem não desencontram
            som += pcm.ljust(round(n * taxa / fps) * 2, b"\0")
            quadros.append(n)
            _vertical(card, tmp / f"{i}.png")
            paginas.append(Image.open(tmp / f"{i}.png").convert("RGB"))
        with wave.open(str(tmp / "voz.wav"), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(taxa)
            wf.writeframes(som)
        destino.parent.mkdir(parents=True, exist_ok=True)
        ff = subprocess.Popen(
            [_ffmpeg(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{RW}x{RH}",
             "-r", str(fps), "-i", "-", "-i", str(tmp / "voz.wav"),
             "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-colorspace", "bt709",
             "-color_primaries", "bt709", "-color_trc", "bt709",
             "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-profile:v", "high",
             "-g", "60", "-keyint_min", "60", "-sc_threshold", "0", "-crf", "26", "-maxrate", "1500k", "-bufsize", "3000k",
             "-af", "loudnorm=I=-16:TP=-1.5", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
             "-movflags", "+faststart", str(destino)], stdin=subprocess.PIPE)
        t = round(TRANSICAO * fps)
        for i, n in enumerate(quadros):
            ultima = i == len(quadros) - 1
            parado = paginas[i].tobytes()
            for _ in range(n if ultima else n - t):
                ff.stdin.write(parado)
            if not ultima:
                for k in range(1, t + 1):
                    p = k / (t + 1)
                    ff.stdin.write(Image.blend(paginas[i], paginas[i + 1], p * p * (3 - 2 * p)).tobytes())
        ff.stdin.close()
        if ff.wait():
            raise RuntimeError("o ffmpeg falhou ao montar o Reels")
    return destino
