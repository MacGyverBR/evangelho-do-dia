"""Gera os cards (JPEG 1080x1350) de um carrossel a partir de uma Leitura.

Layout PROVISÓRIO: todas as cores, fontes e medidas estão em TEMA, para
facilitar a troca do visual depois.
"""
from __future__ import annotations

import os
import random
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from liturgia import Leitura, Versiculo

PASTA_FONTES = Path(__file__).parent / "fontes"

TEMA = {
    "largura": 1080,
    "altura": 1350,
    "margem": 84,
    "fundo": (28, 37, 61),          # azul-noite
    "fundo_capa": (20, 27, 46),
    "texto": (245, 239, 224),       # creme
    "destaque": (212, 175, 85),     # dourado
    "suave": (160, 168, 190),
    "fonte": "CrimsonText-Regular.ttf",
    "fonte_negrito": "CrimsonText-Bold.ttf",
    "fonte_semi": "CrimsonText-SemiBold.ttf",
    "fonte_italico": "CrimsonText-Italic.ttf",
    "corpo_max": 76,
    "corpo_min": 36,
    "entrelinha": 1.32,
    "perfil": "@evangelhododiabrasil",
    "paleta": "alternado",          # "alternado" (escuro/claro dia sim, dia não), "noite", "claro", "pergaminho" ou "liturgico"
    "fundo_imagem": None,           # nome em fundos/ (ex.: "raios") para os cards de versículo; None = cor lisa
    "fundo_capa_imagem": None,      # idem para capa e encerramento
    "fundos_sorteio": ["luz", "raios", "linho", "cruz"],  # sorteia 1 por post (vazio = usa os dois acima)
    "fundos_sorteio_claro": ["luz-claro", "raios-claro", "linho-claro", "cruz-claro", "papel-claro"],
    "credito": "",                  # a fonte vai no fim da legenda; a arte fica limpa
    "max_itens": 10,                # limite de itens por carrossel na API
}

PALETAS = {
    # nome: (fundo, fundo_capa, texto, destaque, suave)
    "noite":      ((28, 37, 61), (20, 27, 46), (245, 239, 224), (212, 175, 85), (160, 168, 190)),
    "claro":      ((243, 236, 220), (236, 227, 206), (28, 37, 61), (140, 102, 32), (98, 94, 92)),
    "pergaminho": ((244, 236, 216), (236, 225, 197), (52, 38, 28), (128, 32, 40), (120, 100, 80)),
    # cores do tempo litúrgico (modo "liturgico")
    "advento":    ((58, 36, 82), (44, 26, 64), (246, 240, 228), (218, 182, 96), (190, 172, 206)),
    "natal":      ((250, 246, 236), (244, 236, 214), (48, 40, 30), (176, 136, 42), (130, 114, 90)),
    "quaresma":   ((70, 40, 78), (52, 28, 58), (244, 238, 230), (200, 170, 120), (186, 166, 190)),
    "pascoa":     ((250, 246, 236), (244, 236, 214), (48, 40, 30), (176, 136, 42), (130, 114, 90)),
    "comum":      ((30, 70, 52), (22, 54, 40), (244, 240, 226), (214, 182, 98), (168, 196, 176)),
    "vermelho":   ((112, 24, 30), (88, 16, 22), (248, 238, 226), (230, 190, 110), (214, 170, 160)),
}


def tempo_liturgico(indicacao: str) -> str:
    """Escolhe a paleta pela indicação do dia (ex.: '2ª Semana do Advento')."""
    t = indicacao.lower()
    if any(p in t for p in ("mártir", "martir", "pentecostes", "paixão", "apóstolo")):
        return "vermelho"
    if "solenidade" in t or "festa" in t:   # festas e solenidades: branco
        return "natal"
    if "advento" in t:
        return "advento"
    if "quaresma" in t or "cinzas" in t:
        return "quaresma"
    if "páscoa" in t or "pascoa" in t:
        return "pascoa"
    if "natal" in t or "epifania" in t:
        return "natal"
    return "comum"


def usar_paleta(nome: str) -> None:
    fundo, capa, texto, destaque, suave = PALETAS[nome]
    TEMA.update(fundo=fundo, fundo_capa=capa, texto=texto, destaque=destaque, suave=suave)


MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro"]


def _fonte(nome: str, tamanho: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(PASTA_FONTES / TEMA[nome]), tamanho)


def _tela(capa: bool) -> Image.Image:
    nome = TEMA["fundo_capa_imagem"] if capa else TEMA["fundo_imagem"]
    if nome:
        caminho = Path(__file__).parent / "fundos" / f"{nome}.jpg"
        return Image.open(caminho).convert("RGB").resize((TEMA["largura"], TEMA["altura"]))
    return Image.new("RGB", (TEMA["largura"], TEMA["altura"]), TEMA["fundo_capa" if capa else "fundo"])


def data_extenso(d: date) -> str:
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


# --------------------------------------------------------- agrupamento

def agrupar(versiculos: list[Versiculo], max_grupos: int) -> list[list[Versiculo]]:
    """Divide em até max_grupos blocos contíguos, equilibrando o tamanho do texto."""
    if len(versiculos) <= max_grupos:
        return [[v] for v in versiculos]
    tamanhos = [len(v.texto) + 4 for v in versiculos]

    def cabe(cap: int) -> bool:
        grupos, soma = 1, 0
        for t in tamanhos:
            if soma + t > cap:
                grupos, soma = grupos + 1, t
            else:
                soma += t
        return grupos <= max_grupos

    lo, hi = max(tamanhos), sum(tamanhos)
    while lo < hi:
        mid = (lo + hi) // 2
        if cabe(mid):
            hi = mid
        else:
            lo = mid + 1
    grupos: list[list[Versiculo]] = [[]]
    soma = 0
    for v, t in zip(versiculos, tamanhos):
        if grupos[-1] and soma + t > lo:
            grupos.append([])
            soma = 0
        grupos[-1].append(v)
        soma += t
    return grupos


# ------------------------------------------------------------- texto

@dataclass
class _Palavra:
    texto: str
    fonte: ImageFont.FreeTypeFont
    cor: tuple
    subir: int = 0          # deslocamento vertical (número do versículo)
    quebra: bool = False    # início de novo parágrafo


def _diagramar(grupo: list[Versiculo], tamanho: int, largura: int):
    corpo = _fonte("fonte", tamanho)
    num = _fonte("fonte_semi", int(tamanho * 0.58))
    palavras: list[_Palavra] = []
    for i, v in enumerate(grupo):
        primeira = True
        if v.numero:
            palavras.append(_Palavra(v.numero, num, TEMA["destaque"], int(tamanho * 0.32), quebra=i > 0))
            primeira = False
        for j, w in enumerate(v.texto.split()):
            palavras.append(_Palavra(w, corpo, TEMA["texto"], quebra=(i > 0 and primeira and j == 0)))

    espaco = corpo.getlength(" ")
    linhas: list[list[tuple[_Palavra, float]]] = [[]]
    quebras_antes: list[bool] = [False]
    x = 0.0
    for p in palavras:
        w = p.fonte.getlength(p.texto)
        if p.quebra and linhas[-1]:
            linhas.append([])
            quebras_antes.append(True)
            x = 0.0
        elif linhas[-1] and x + w > largura:
            linhas.append([])
            quebras_antes.append(False)
            x = 0.0
        linhas[-1].append((p, x))
        x += w + (espaco * 0.45 if p.subir else espaco)

    passo = tamanho * TEMA["entrelinha"]
    altura = passo * len(linhas) + sum(quebras_antes) * tamanho * 0.55
    return linhas, quebras_antes, altura, passo


def _desenhar_bloco(draw, grupo, caixa):
    x0, y0, x1, y1 = caixa
    larg, alt = x1 - x0, y1 - y0
    tamanho = TEMA["corpo_max"]
    while True:
        linhas, quebras, altura, passo = _diagramar(grupo, tamanho, larg)
        if altura <= alt or tamanho <= TEMA["corpo_min"]:
            break
        tamanho -= 2
    y = y0 + max(0, (alt - altura) / 2) + tamanho  # linha de base da 1ª linha
    for linha, quebra in zip(linhas, quebras):
        if quebra:
            y += tamanho * 0.55
        for p, x in linha:
            draw.text((x0 + x, y - p.subir), p.texto, font=p.fonte, fill=p.cor, anchor="ls")
        y += passo


def _centralizado(draw, y, texto, fonte, cor, largura_max=None):
    W = TEMA["largura"]
    largura_max = largura_max or (W - 2 * TEMA["margem"])
    linhas, atual = [], ""
    for w in texto.split():
        teste = f"{atual} {w}".strip()
        if fonte.getlength(teste) > largura_max and atual:
            linhas.append(atual)
            atual = w
        else:
            atual = teste
    if atual:
        linhas.append(atual)
    tam = fonte.size
    for l in linhas:
        draw.text((W / 2, y), l, font=fonte, fill=cor, anchor="ms")
        y += tam * 1.25
    return y


def _espacado(texto: str) -> str:
    return " ".join(texto.upper())


def _rodape(draw, indice: int, total: int):
    W, H, m = TEMA["largura"], TEMA["altura"], TEMA["margem"]
    f = _fonte("fonte", 32)
    draw.text((m, H - 64), TEMA["perfil"], font=f, fill=TEMA["suave"], anchor="ls")
    draw.text((W - m, H - 64), f"{indice}/{total}", font=f, fill=TEMA["suave"], anchor="rs")


def _cabecalho(draw, titulo_secao: str, citacao: str):
    W, m = TEMA["largura"], TEMA["margem"]
    draw.text((m, 120), _espacado(titulo_secao), font=_fonte("fonte_semi", 32),
              fill=TEMA["destaque"], anchor="ls")
    draw.text((W - m, 120), citacao, font=_fonte("fonte_italico", 34),
              fill=TEMA["suave"], anchor="rs")
    draw.line((m, 150, W - m, 150), fill=TEMA["destaque"], width=2)


def titulo_secao(leitura: Leitura) -> str:
    return "Evangelho do Dia" if leitura.rotulo == "Evangelho" else leitura.rotulo


# ------------------------------------------------------------- cards

def gerar(leitura: Leitura, dia: date, indicacao: str, pasta: Path) -> list[Path]:
    from estilos import Estilo, estilo_do_dia
    pasta.mkdir(parents=True, exist_ok=True)
    # todas as seções do mesmo dia no mesmo tom; o dia seguinte no outro
    est = Estilo(estilo_do_dia(dia, indicacao), "claro" if dia.toordinal() % 2 else "escuro")
    if os.environ.get("PUBLICAR_CARROSSEL", "0") == "1":   # o carrossel tem limite de páginas; o Reels não
        grupos = agrupar(leitura.versiculos, TEMA["max_itens"] - 2)
    else:
        grupos = est.paginas(leitura.versiculos, leitura.refrao if leitura.salmo else "")
    leitura.paginas = grupos                               # a narração segue exatamente estas páginas
    total, secao, perfil = len(grupos) + 2, titulo_secao(leitura), TEMA["perfil"]
    refrao = leitura.refrao if leitura.salmo else ""
    imagens = [est.capa(secao, leitura.citacao, f"R. {refrao}" if refrao else leitura.titulo,
                        data_extenso(dia), indicacao)]
    tam = est.tamanho(grupos, refrao)
    for i, grupo in enumerate(grupos, start=2):
        imagens.append(est.versiculos(grupo, secao, leitura.citacao, i, total, refrao, perfil, tam))
    if leitura.salmo:
        imagens.append(est.final(leitura.refrao, "", "Fonte: Liturgia Diária · CNBB", perfil))
    elif leitura.rotulo == "Evangelho":
        imagens.append(est.final("Palavra da Salvação.", "Glória a vós, Senhor.", TEMA["credito"], perfil))
    else:
        imagens.append(est.final("Palavra do Senhor.", "Graças a Deus.", TEMA["credito"], perfil))
    arquivos = []
    for n, img in enumerate(imagens, start=1):
        arquivos.append(pasta / f"{n:02d}.jpg")
        img.save(arquivos[-1], "JPEG", quality=92)
    return arquivos
