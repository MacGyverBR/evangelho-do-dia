"""Estilos visuais: Iluminura (dias comuns), Vitral (domingos e solenidades) e Bíblia antiga (Quaresma).

As molduras ficam prontas em molduras/; aqui só entram os textos e a letra inicial.
Título, data e texto ficam na mesma posição nos três, para o perfil parecer um só.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

RAIZ = Path(__file__).parent
W, H = 1080, 1350
LETRA_MIN, LETRA_MAX, MAX_LINHAS = 66, 84, 7   # tamanho do texto, pensado para leitura confortável no celular
TRACO = .028   # folga máxima entre letras ao justificar (fração do tamanho da letra)
SERIFA, ITALICO, NEGRITO = "eb-garamond-400-normal", "eb-garamond-400-italic", "eb-garamond-700-normal"
ESTILOS = {
    # tit/sec: (fonte, tamanho); caixa: área do texto (x0, topo, x1, base); cores: (texto, destaque, suave)
    "iluminura": dict(tit=("uncial-antiqua-400-normal", 92), sec=("uncial-antiqua-400-normal", 46), data=38,
                      cab=("uncial-antiqua-400-normal", 41, 222), caixa=(176, 290, 904, 1130), rodape=1186,
                      letra=("uncial-antiqua-400-normal", (247, 234, 208), (58, 36, 21)),
                      claro=((51, 32, 26), (155, 36, 31), (112, 86, 62)),
                      escuro=((245, 232, 200), (224, 182, 85), (192, 168, 196))),
    "vitral": dict(tit=("cinzel-700-normal", 88), sec=("cinzel-700-normal", 42), data=36,
                   cab=("cinzel-700-normal", 36, 190), caixa=(140, 250, 940, 1150), rodape=1206, letra=None,
                   claro=((29, 36, 64), (140, 31, 43), (106, 98, 88)),
                   escuro=((246, 239, 221), (220, 178, 88), (169, 178, 204))),
    "antiga": dict(tit=("im-fell-english-400-normal", 106), sec=("im-fell-english-sc-400-normal", 56), data=44,
                   cab=("im-fell-english-sc-400-normal", 48, 228), caixa=(160, 290, 920, 1130), rodape=1190,
                   letra=("im-fell-english-400-normal", (238, 223, 190), (42, 28, 20)),
                   claro=((42, 28, 20), (156, 31, 26), (107, 77, 53)),
                   escuro=((243, 223, 176), (232, 191, 104), (207, 160, 122))),
}


def pascoa(ano: int) -> date:
    a, b, c = ano % 19, ano // 100, ano % 100
    d = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    e = (32 + 2 * (b % 4) + 2 * (c // 4) - d - c % 4) % 7
    f = d + e - 7 * ((a + 11 * d + 22 * e) // 451) + 114
    return date(ano, f // 31, f % 31 + 1)


def estilo_do_dia(dia: date, indicacao: str) -> str:
    p = pascoa(dia.year)
    if "solenidade" in indicacao.lower():
        return "vitral"
    if p - timedelta(days=46) <= dia < p:   # Quarta-feira de Cinzas ao Sábado Santo
        return "antiga"
    return "vitral" if dia.weekday() == 6 else "iluminura"


@lru_cache(maxsize=512)
def _f(nome: str, tam: float) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(RAIZ / "fontes" / f"{nome}.ttf"), int(tam))


def _caber(nome, tam, texto, larg, minimo=40):
    while tam > minimo and _f(nome, tam).getlength(texto) > larg:
        tam -= 2
    return _f(nome, tam)


def _dividir(texto: str, n: int) -> list[str]:
    """Divide em n partes de tamanho parecido, de preferência no fim de frase, depois em : ; e vírgula."""
    if n == 1:
        return [texto]
    alvo, melhor = len(texto) / n, None
    for m in re.finditer(r"[.!?:;,—]?[”\"’)]*\s", texto):
        p = m.group()[0]
        custo = abs(m.end() - alvo) / alvo + (0 if p in ".!?" else .12 if p in ":;" else .25 if p in ",—" else 1.2)
        if melhor is None or custo < melhor[0]:
            melhor = (custo, m.end())
    corte = melhor[1] if melhor else len(texto)
    return [texto[:corte].strip()] + _dividir(texto[corte:].strip(), n - 1)


def _silabas(palavra) -> list[int]:
    """Posições onde a palavra pode ser separada."""
    if "-" in palavra.strip("-"):                 # "levantou-se", "Bem-aventurada": só no hífen
        return [palavra.index("-") + 1]
    nucleo = palavra.strip(",.;:!?\"“”‘’()")
    if len(nucleo) < 5 or nucleo[:1].isupper():   # nomes próprios ficam inteiros
        return []
    antes = palavra.index(nucleo)
    return [antes + int(i) for i in _dicionario().positions(nucleo)]


@lru_cache(maxsize=1)
def _dicionario():
    import pyphen
    return pyphen.Pyphen(lang="pt_BR", left=2, right=3)


def _centro(d, y, texto, fonte, cor, larg=640, passo=None):
    linhas, a = [], ""
    for w in texto.split():
        if a and fonte.getlength(f"{a} {w}") > larg:
            linhas.append(a); a = w
        else:
            a = f"{a} {w}".strip()
    for l in linhas + [a]:
        d.text((W / 2, y), l, font=fonte, fill=cor, anchor="ms"); y += passo or fonte.size * 1.22
    return y


class Estilo:
    def __init__(self, nome: str, modo: str):
        self.nome, self.modo, self.e = nome, modo, ESTILOS[nome]
        self.texto, self.destaque, self.suave = self.e[modo]

    def _abrir(self, parte: str) -> Image.Image:
        ext = "png" if parte in ("letra", "cruz") else "jpg"
        return Image.open(RAIZ / "molduras" / f"{self.nome}-{self.modo}-{parte}.{ext}").convert("RGB")

    def _letra(self, img, x, y, lado, letra):
        nome, cor, borda = self.e["letra"]
        if self.nome == "antiga" and self.modo == "escuro":
            cor, borda = (58, 20, 14), (220, 174, 82)
        img.paste(self._abrir("letra").resize((lado, lado), Image.LANCZOS), (int(x), int(y)))
        d, tam = ImageDraw.Draw(img), lado * .85
        while True:   # centraliza pelo desenho real da letra e reduz as acentuadas
            f = _f(nome, tam); b = f.getbbox(letra, anchor="ls")
            if b[3] - b[1] <= lado * .72 and b[2] - b[0] <= lado * .76: break
            tam -= 4
        d.text((x + lado / 2 - (b[0] + b[2]) / 2, y + lado / 2 - (b[1] + b[3]) / 2), letra, font=f, fill=cor,
               anchor="ls", stroke_width=max(2, lado // 80), stroke_fill=borda)

    def capa(self, secao, citacao, abertura, data, indicacao) -> Image.Image:
        img = self._abrir("capa"); d = ImageDraw.Draw(img); e = self.e
        if self.nome == "iluminura":
            self._letra(img, 420, 222, 240, next((c for c in citacao if c.isalpha()), "S").upper())
        sec = secao.upper() if self.nome == "vitral" else secao
        _centro(d, 585, sec, _caber(*e["sec"], sec, 720), self.destaque, 760)
        _centro(d, 705, citacao, _caber(*e["tit"], citacao, 760), self.texto, 900)
        _centro(d, 795, abertura, _f(ITALICO, 46), self.suave)
        if self.nome != "antiga":
            d.line((470, 925, 610, 925), fill=self.destaque, width=2)
        else:  # a cruz central já está na moldura
            d.line((390, 925, 516, 925), fill=self.destaque, width=2)
            d.line((564, 925, 690, 925), fill=self.destaque, width=2)
        _centro(d, 988, data, _f(e["tit"][0], e["data"]), self.texto, 760)
        _centro(d, 1042, indicacao, _f(SERIFA, 40), self.suave, 640, 46)
        _centro(d, 1180, "ouça a leitura", _f(ITALICO, 36), self.destaque)
        return img

    def _linhas(self, grupo, tam, larg, recuo, n_recuo):
        """Justifica como num livro: escolhe as quebras olhando o parágrafo inteiro, com separação de sílabas.
        As primeiras linhas desviam da letra inicial. Devolve linhas de (x, número, palavra), fontes e a maior
        abertura entre palavras (1 = espaço normal)."""
        f, num = _f(SERIFA, tam), _f(NEGRITO, tam * .5)
        esp = f.getlength(" ")
        pal = [(numero if j == 0 else "", w) for numero, texto in grupo for j, w in enumerate(texto.split())]
        cortes = [[] if i == len(pal) - 1 else _silabas(w) for i, (_, w) in enumerate(pal)]
        larguras, memo = {}, {}

        def medir(i, de, ate):
            k = (i, de, ate)
            if k not in larguras:
                t = pal[i][1][de:ate]
                t += "-" if ate is not None and not t.endswith("-") else ""
                m = num.getlength(pal[i][0]) + 7 if pal[i][0] and de == 0 else 0
                larguras[k] = (m + f.getlength(t), pal[i][0] if de == 0 else "", t)
            return larguras[k]

        def melhor(i, de, n):
            """Menor custo para compor da palavra i (a partir da letra `de`) até o fim, começando na linha n."""
            if i == len(pal):
                return 0.0, None
            n = min(n, n_recuo)
            if (i, de, n) in memo:
                return memo[i, de, n]
            util, soma, opcoes = larg - (recuo if n < n_recuo else 0), 0.0, []
            for j in range(i, len(pal)):
                ini = de if j == i else 0
                for c in ([] if ini else cortes[j]) + [None]:   # uma palavra só se parte uma vez
                    total, k = soma + medir(j, ini, c)[0], j - i
                    if total + k * esp * .8 > util:
                        continue
                    if c is None and j == len(pal) - 1:
                        custo, prox = (.3 if k == 0 and len(pal) > 4 else 0), (j + 1, 0)   # evita palavra sozinha no fim
                    else:
                        resto = util - total
                        if k:   # parte da folga pode ir para entre as letras
                            resto -= min(max(0, resto - k * esp), sum(len(medir(q, 0, None)[2]) for q in range(i, j + 1)) * tam * TRACO)
                        r = resto / (k * esp) if k else 1 + resto / (esp * 3)
                        custo = (r - 1) ** 2 * (1 if r > 1 else 6) + (.12 if c else 0) + max(0, r - 1.8) ** 2 * 4
                        prox = (j, c) if c else (j + 1, 0)
                    opcoes.append((custo + melhor(*prox, n + 1)[0], (j, c, prox)))
                soma += medir(j, ini, None)[0]
                if soma + (j - i) * esp * .8 > util:
                    break
            memo[i, de, n] = min(opcoes, key=lambda o: o[0]) if opcoes else (99.0, (i, None, (i + 1, 0)))
            return memo[i, de, n]

        linhas, folga, i, de = [], 1.0, 0, 0
        while i < len(pal):
            _, (j, c, prox) = melhor(i, de, len(linhas))
            ini = recuo if len(linhas) < n_recuo else 0
            pecas = [medir(k, de if k == i else 0, c if k == j else None) for k in range(i, j + 1)]
            vao, livre, traco = esp, larg - ini - sum(p[0] for p in pecas), 0.0
            if prox[0] < len(pal):
                if len(pecas) > 1:
                    letras = sum(len(p[2]) for p in pecas)
                    traco = min(max(0, livre - (len(pecas) - 1) * esp) / letras, tam * TRACO)
                    vao = (livre - traco * letras) / (len(pecas) - 1)
                folga = max(folga, vao / esp if len(pecas) > 1 else 1 + livre / (esp * 3))
                vao = min(vao, esp * 2.3)   # caso raro: melhor a linha um pouco mais curta do que um buraco
            elif len(pecas) > 1:
                vao = min(esp, livre / (len(pecas) - 1))
            x, saida = float(ini), []
            for l, marca, t in pecas:
                saida.append((x, marca, t, traco)); x += l + traco * len(t) + vao
            linhas.append(saida)
            i, de = prox
        return linhas, f, num, folga

    def _diagramar(self, grupo, tam, base):
        """Monta uma página nesse tamanho de letra."""
        x0, topo, x1, _ = self.e["caixa"]
        grupo_cru, grupo = grupo, [(v.numero or "", v.texto) for v in grupo]
        numero, texto = grupo[0]
        limpo = texto.lstrip("\"“‘'«([ ")
        abre = texto[: len(texto) - len(limpo)].strip().replace('"', "“")
        usa = bool(self.e["letra"]) and limpo[:1].isalpha() and grupo_cru[0].numero != ""   # "" = continuação do versículo
        passo = tam * 1.24
        lado = int(passo * 2.6) if usa else 0
        colado = usa and limpo[1:2].isalpha()      # "Naquele": o resto da palavra encosta na letra
        linhas, f, num, folga = self._linhas([("", limpo[1:])] + grupo[1:] if usa else grupo, tam, x1 - x0,
                                             lado + (14 if colado else 26) if usa else 0, 3 if usa else 0)
        acima = tam * .62 if usa and (numero or abre) else 0
        alt = acima + max(len(linhas) * passo, lado)
        return dict(tam=tam, passo=passo, lado=lado, linhas=linhas, f=f, num=num, folga=folga, acima=acima, alt=alt,
                    cabe=alt <= base - topo, usa=usa, rotulo=f"{numero} {abre}".strip(), letra=limpo[:1].upper())

    def _base(self, refrao):
        return self.e["caixa"][3] - (170 if refrao else 0)

    def paginas(self, versiculos, refrao=""):
        """Um versículo por página. O que não cabe com letra grande é dividido em pausas naturais do texto."""
        base, saida = self._base(refrao), []
        for v in versiculos:
            n = 1
            while True:
                partes = _dividir(v.texto, n)
                grupos = [[type(v)(v.numero if k == 0 else "", p)] for k, p in enumerate(partes)]
                if n > 8 or all((p := self._diagramar(g, LETRA_MIN + 2, base))["cabe"] and len(p["linhas"]) <= MAX_LINHAS
                                 for g in grupos):
                    break
                n += 1
            saida += grupos
        return saida

    def tamanho(self, grupos, refrao="") -> int:
        """Um tamanho só para a leitura inteira: o maior que cabe, sem buracos entre as palavras.
        Página longa demais não encolhe as outras (ela diminui sozinha)."""
        base, melhor, maior = self._base(refrao), None, None
        maximo = lambda g: next((t for t in range(LETRA_MAX, 35, -2) if self._diagramar(g, t, base)["cabe"]), 36)
        normais = [g for g in grupos if maximo(g) >= 54] or grupos
        for tam in range(LETRA_MAX, 35, -1):
            pags = [self._diagramar(g, tam, base) for g in normais]
            if not all(p["cabe"] for p in pags):
                continue
            maior = maior or tam
            buracos = [max(0, p["folga"] - 1.4) for p in pags]
            nota = max(buracos) + sum(buracos) / len(buracos) + (maior - tam) * .03
            if melhor is None or nota < melhor[0]:
                melhor = (nota, tam)
            if tam <= max(maior - 14, LETRA_MIN):
                break
        return melhor[1] if melhor else 36

    def pagina(self, grupo, tam, base):
        p = self._diagramar(grupo, tam, base)
        while not p["cabe"] and tam > 30:
            tam -= 1
            p = self._diagramar(grupo, tam, base)
        if p["folga"] > 1.6:   # um ajuste mínimo na letra, que não se nota, costuma fechar os buracos
            perto = [q for t in range(max(tam - 7, min(tam, LETRA_MIN - 3)), tam + 8) if (q := self._diagramar(grupo, t, base))["cabe"]]
            p = min(perto, key=lambda q: max(0, q["folga"] - 1.5) + abs(q["tam"] - tam) * .02)
        return p

    def versiculos(self, grupo, secao, citacao, indice, total, refrao="", perfil="", tam=0) -> Image.Image:
        img = self._abrir("texto"); d = ImageDraw.Draw(img); e = self.e
        x0, topo, x1, _ = e["caixa"]; base = self._base(refrao)
        nome, tcab, y = e["cab"]
        rotulo = secao.upper() if self.nome == "vitral" else secao
        d.text((x0, y), rotulo, font=_f(nome, tcab), fill=self.destaque, anchor="ls")
        d.text((x1, y), citacao, font=_caber(ITALICO, 42, citacao, x1 - x0 - 40 - _f(nome, tcab).getlength(rotulo), 24), fill=self.suave, anchor="rs")
        d.line((x0, y + 28, x1, y + 28), fill=self.destaque, width=2)
        if refrao:
            d.line((480, base + 40, 600, base + 40), fill=self.destaque, width=2)
            _centro(d, base + 100, f"R. {refrao}", _f(ITALICO, 44), self.destaque, x1 - x0, 50)
        p = self.pagina(grupo, tam or self.tamanho([grupo], refrao), base)
        tam = p["tam"]
        y = topo + max(0, (base - topo - p["alt"]) / 2) * (.8 if p["usa"] else 1) + p["acima"]
        if p["usa"]:
            if p["rotulo"]:
                d.text((x0, y - 14), p["rotulo"], font=_f(NEGRITO, max(30, tam * .5)), fill=self.destaque, anchor="ls")
            self._letra(img, x0, y, p["lado"], p["letra"])
        y += tam * .86
        for li in p["linhas"]:
            for x, marca, w, traco in li:
                x += x0
                if marca:
                    d.text((x, y - tam * .32), marca, font=p["num"], fill=self.destaque, anchor="ls")
                    x += p["num"].getlength(marca) + 7
                if traco < .3:
                    d.text((x, y), w, font=p["f"], fill=self.texto, anchor="ls")
                else:
                    for k, ch in enumerate(w):   # mantém o ajuste natural entre pares de letras
                        antes = p["f"].getlength(w[:k + 1]) - p["f"].getlength(ch)
                        d.text((x + antes + traco * k, y), ch, font=p["f"], fill=self.texto, anchor="ls")
            y += p["passo"]
        fr = _f(SERIFA, 36)
        d.text((x0, e["rodape"]), perfil, font=fr, fill=self.suave, anchor="ls")
        d.text((x1, e["rodape"]), f"{indice}/{total}", font=fr, fill=self.suave, anchor="rs")
        return img

    def final(self, frase, resposta, credito, perfil) -> Image.Image:
        img = self._abrir("capa"); d = ImageDraw.Draw(img)
        if self.nome == "iluminura":
            img.paste(self._abrir("cruz"), (420, 222))
        nome, tam = self.e["tit"]
        y = _centro(d, 660, frase, _caber(nome, tam * .8, max(frase.split(), key=len), 700), self.texto, 720)
        if resposta:
            _centro(d, y + 20, resposta, _f(ITALICO, 56), self.destaque)
        if credito:
            _centro(d, 1090, credito, _f(SERIFA, 30), self.suave)
        _centro(d, 1150, f"Siga {perfil}", _f(NEGRITO, 36), self.texto)
        return img
