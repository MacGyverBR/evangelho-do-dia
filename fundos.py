"""Gera fundos (1080x1350) para os cards, por código, sem custo.

Uso:  python fundos.py      -> cria fundos/<nome>.jpg
Os fundos já saem escurecidos o bastante para o texto creme ficar legível.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

W, H = 1080, 1350
PASTA = Path(__file__).parent / "fundos"
AZUL = np.array([28, 37, 61], dtype=np.float32)
AZUL_ESC = np.array([14, 19, 34], dtype=np.float32)
OURO = np.array([212, 175, 85], dtype=np.float32)
VINHETA = 0.55   # força do escurecimento nas bordas
TRAMA = 1.0      # intensidade da textura do linho
SUFIXO = ""      # "" = fundos escuros; "-claro" = versão clara (ver claros())

rng = np.random.default_rng(7)
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)


def _salvar(arr: np.ndarray, nome: str) -> Path:
    PASTA.mkdir(exist_ok=True)
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    caminho = PASTA / f"{nome}{SUFIXO}.jpg"
    img.save(caminho, quality=92)
    return caminho


def _vinheta(forca=None) -> np.ndarray:
    forca = VINHETA if forca is None else forca * VINHETA / 0.55
    d = np.sqrt(((xx - W / 2) / (W * 0.75)) ** 2 + ((yy - H / 2) / (H * 0.75)) ** 2)
    return (1 - forca * np.clip(d, 0, 1) ** 1.6)[..., None]


def _ruido(intensidade=6.0) -> np.ndarray:
    return rng.normal(0, intensidade, (H, W, 1)).astype(np.float32)


def _base_gradiente() -> np.ndarray:
    t = (yy / H)[..., None]
    return AZUL * (1 - t) + AZUL_ESC * t


def luz() -> Path:
    """Brilho dourado suave vindo do alto."""
    base = _base_gradiente()
    d = np.sqrt(((xx - W / 2) / W) ** 2 + ((yy + H * 0.05) / (H * 0.9)) ** 2)
    brilho = np.exp(-(d ** 2) / 0.09)[..., None] * 0.55
    arr = base * (1 - brilho) + OURO * 0.55 * brilho + base * brilho * 0.45
    return _salvar(arr * _vinheta() + _ruido(4), "luz")


def raios() -> Path:
    """Raios de luz partindo do topo, como sol atravessando uma janela."""
    base = _base_gradiente()
    ang = np.arctan2(xx - W / 2, yy + 260)
    feixes = np.zeros_like(ang)
    for _ in range(14):
        centro = rng.uniform(-0.55, 0.55)
        largura = rng.uniform(0.015, 0.06)
        feixes += rng.uniform(0.25, 1.0) * np.exp(-((ang - centro) ** 2) / (2 * largura ** 2))
    queda = np.exp(-yy / (H * 0.75))
    luz_ = (np.clip(feixes, 0, 1.4) * queda * 0.32)[..., None]
    arr = base + (OURO - base) * luz_
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(6))
    arr = np.asarray(img).astype(np.float32)
    return _salvar(arr * _vinheta() + _ruido(4), "raios")


def vitral() -> Path:
    """Mosaico de vitral (células de Voronoi) bem escurecido."""
    n = 70
    pts = np.stack([rng.uniform(0, W, n), rng.uniform(0, H, n)], 1)
    cores = np.array([[120, 30, 40], [30, 60, 120], [150, 115, 40], [40, 90, 70],
                      [80, 40, 110], [30, 45, 90]], dtype=np.float32)
    escala = 4  # calcula em resolução menor por velocidade
    gy, gx = np.mgrid[0:H:escala, 0:W:escala].astype(np.float32)
    d = (gx[..., None] - pts[:, 0]) ** 2 + (gy[..., None] - pts[:, 1]) ** 2
    ordem = np.sort(d, axis=-1)
    idx = np.argmin(d, axis=-1)
    borda = (np.sqrt(ordem[..., 1]) - np.sqrt(ordem[..., 0])) < 5  # "chumbo" do vitral
    paleta = cores[rng.integers(0, len(cores), n)]
    arr = paleta[idx]
    arr[borda] = [8, 8, 12]
    img = Image.fromarray(arr.astype(np.uint8)).resize((W, H), Image.BICUBIC)
    img = img.filter(ImageFilter.GaussianBlur(1.2))
    arr = np.asarray(img).astype(np.float32)
    # luz atrás do vitral, mais forte no alto
    luzv = (0.55 + 0.45 * np.exp(-((yy - H * 0.2) / (H * 0.6)) ** 2))[..., None]
    arr = arr * luzv
    arr = AZUL_ESC * 0.55 + arr * 0.45  # escurece para o texto ler bem
    return _salvar(arr * _vinheta(0.6) + _ruido(3), "vitral")


def linho() -> Path:
    """Textura de tecido/linho escuro."""
    base = _base_gradiente()
    fios_h = rng.normal(0, 1, (H, 1)) * 5
    fios_v = rng.normal(0, 1, (1, W)) * 5
    trama = (fios_h + fios_v + rng.normal(0, 3, (H, W)))[..., None] * TRAMA
    img = Image.fromarray(np.clip(base + trama, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.6))
    arr = np.asarray(img).astype(np.float32)
    return _salvar(arr * _vinheta(0.45), "linho")


def cruz() -> Path:
    """Brilho ao fundo com uma cruz luminosa sutil no alto."""
    base = _base_gradiente()
    cx, cy = W / 2, H * 0.30
    vert = np.exp(-((xx - cx) / 9) ** 2) * (np.abs(yy - cy) < 330)
    horiz = np.exp(-((yy - (cy - 110)) / 9) ** 2) * (np.abs(xx - cx) < 190)
    forma = np.clip(vert + horiz, 0, 1)
    img = Image.fromarray((forma * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(28))
    halo = np.asarray(img).astype(np.float32)[..., None] / 255 * 0.55
    d = np.sqrt(((xx - cx) / W) ** 2 + ((yy - cy) / H) ** 2)
    halo += (np.exp(-(d ** 2) / 0.05) * 0.18)[..., None]
    arr = base + (OURO - base) * np.clip(halo, 0, 1)
    return _salvar(arr * _vinheta() + _ruido(4), "cruz")


def papel() -> Path:
    """Papel de pergaminho com manchas suaves (pensado para a versão clara)."""
    base = _base_gradiente()
    manchas = rng.normal(0, 1, (H // 30 + 1, W // 30 + 1)).astype(np.float32)
    img = Image.fromarray(((manchas - manchas.min()) / np.ptp(manchas) * 255).astype(np.uint8))
    manchas = np.asarray(img.resize((W, H), Image.BICUBIC).filter(ImageFilter.GaussianBlur(40)))
    manchas = (manchas.astype(np.float32) / 255 - 0.5)[..., None]
    fibras = rng.normal(0, 1, (H, W)).astype(np.float32)
    fibras = np.asarray(Image.fromarray(np.clip(fibras * 40 + 128, 0, 255).astype(np.uint8))
                        .filter(ImageFilter.BoxBlur(1))).astype(np.float32)[..., None] - 128
    arr = base + manchas * 55 * np.array([1.0, 0.9, 0.6], dtype=np.float32) + fibras * 0.12
    return _salvar(arr * _vinheta() + _ruido(2), "papel")


GERADORES = {"luz": luz, "raios": raios, "vitral": vitral, "linho": linho, "cruz": cruz}


def claros() -> list[Path]:
    """Versão clara (marfim com luz dourada), para alternar com a escura dia sim, dia não."""
    global AZUL, AZUL_ESC, OURO, VINHETA, TRAMA, SUFIXO, rng
    rng = np.random.default_rng(11)
    AZUL = np.array([248, 243, 231], dtype=np.float32)      # topo: marfim
    AZUL_ESC = np.array([236, 226, 203], dtype=np.float32)  # base: areia
    OURO = np.array([232, 196, 120], dtype=np.float32)      # luz: dourado de sol
    VINHETA, TRAMA, SUFIXO = 0.14, 0.45, "-claro"
    return [f() for f in (luz, raios, linho, cruz, papel)]


if __name__ == "__main__":
    import sys
    if "--claros" in sys.argv:
        for c in claros():
            print(c)
    else:
        for nome, f in GERADORES.items():
            print(f())
