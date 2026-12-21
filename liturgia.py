"""Extrai as leituras do dia da página diária do Vatican News (pt).

Fonte: https://www.vaticannews.va/pt/palavra-do-dia/AAAA/MM/DD.html
A página tem seções <h2>Leitura do Dia</h2> e <h2>Evangelho do Dia</h2>; cada
uma traz parágrafos <p> com título, referência e versículos. Os números dos
versículos vêm num <p> próprio (ex.: <p>26</p>), mas há dias sem números.
"""
from __future__ import annotations

import re
from html import unescape
import urllib.request
from dataclasses import dataclass, field
from datetime import date
from html.parser import HTMLParser

URL_DIA = "https://www.vaticannews.va/pt/palavra-do-dia/{:04d}/{:02d}/{:02d}.html"
# O Vatican News não traz o Salmo; ele vem da API aberta "Liturgia Diária" (texto da CNBB).
URL_SALMO = "https://liturgia.up.railway.app/v2/?dia={:02d}&mes={:02d}&ano={:04d}"
USER_AGENT = "Mozilla/5.0 (compatible; evangelho-do-dia/1.0)"

RE_MARCADOR = re.compile(r"(\d+\s*,\s*)?\d+[a-z]?")  # "26", "10,1", "9a"
RE_REF_FINAL = re.compile(r"(\d+\s*,\s*\d[\w\s.,;\-–]*?)\s*$")
RE_REF_LINHA = re.compile(r"^(?:[1-3]?\s?[A-ZÀ-Ú][a-zà-ú]{0,4}\.?\s+)?\d+\s*,\s*\d")  # "3,8" ou "Ecl 48,1"
RE_ROTULO = re.compile(r"^(Primeira|Segunda|Terceira) Leitura$", re.I)
# número de versículo colado no texto: "10os discípulos", "1O profeta", "“11Jesus"
RE_MARCADOR_COLADO = re.compile(r"(?:(?<=^)|(?<=[\s“\"«(]))(\d{1,3})(?=[^\W\d_]|[“\"«])")
RE_ACLAMACAO = re.compile(r"^(—\s*)?Palavra d[oa] (Senhor|Salvação)\.?$", re.I)


@dataclass
class Versiculo:
    numero: str | None
    texto: str


@dataclass
class Leitura:
    rotulo: str            # "Primeira Leitura", "Salmo Responsorial", "Segunda Leitura", "Evangelho"
    titulo: str            # "Leitura do Livro do Profeta Isaías"
    referencia: str        # "35,1-10"
    versiculos: list[Versiculo] = field(default_factory=list)
    refrao: str = ""       # só no Salmo

    @property
    def salmo(self) -> bool:
        return self.rotulo == "Salmo Responsorial"

    @property
    def livro_curto(self) -> str:
        if self.salmo:  # "Salmo 84(85)"; cânticos já vêm com o livro ("Lc 1", "Is 12")
            return "Salmo" if self.referencia[:1].isdigit() else ""
        return nome_curto(self.titulo)

    @property
    def citacao(self) -> str:
        if getattr(self, "citacao_pronta", ""):
            return self.citacao_pronta
        return f"{self.livro_curto} {self.referencia}".strip()

    @property
    def texto_corrido(self) -> str:
        return " ".join(v.texto for v in self.versiculos)


@dataclass
class Liturgia:
    data: date
    url: str
    indicacao: str                         # "Terça-feira, Imaculada Conceição..., Solenidade"
    leituras: list[Leitura]                # primeira (e segunda, se houver)
    evangelho: Leitura | None
    salmo: Leitura | None = None

    def secao(self, nome: str) -> Leitura | None:
        if nome == "evangelho":
            return self.evangelho
        if nome == "salmo":
            return self.salmo
        idx = {"leitura1": 0, "leitura2": 1}.get(nome)
        if idx is None:
            raise ValueError(f"seção desconhecida: {nome}")
        return self.leituras[idx] if idx < len(self.leituras) else None


# ----------------------------------------------------------------- HTML

def _limpa(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\xa0", " ")).strip()


class _Parser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.secoes: dict[str, list[list[str]]] = {}
        self.indicacao = ""
        self._atual: str | None = None
        self._h2: str | None = None
        self._div = 0
        self._conteudo: int | None = None   # profundidade do div.section__content
        self._lit: int | None = None        # profundidade do div.indicazioneLiturgica
        self._linhas: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        classes = (dict(attrs).get("class") or "").split()
        if tag == "div":
            self._div += 1
            if "section__content" in classes and self._atual and self._conteudo is None:
                self._conteudo = self._div
            if "indicazioneLiturgica" in classes:
                self._lit = self._div
        elif tag == "h2":
            self._h2 = ""
        elif tag == "p" and self._conteudo is not None:
            self._linhas = [""]
        elif tag == "br" and self._linhas is not None:
            self._linhas.append("")

    def handle_endtag(self, tag):
        if tag == "div":
            if self._conteudo == self._div:
                self._fecha_p()
                self._conteudo = None
            if self._lit == self._div:
                self._lit = None
            self._div -= 1
        elif tag == "h2" and self._h2 is not None:
            self._atual = _limpa(self._h2)
            self.secoes.setdefault(self._atual, [])
            self._h2 = None
        elif tag == "p":
            self._fecha_p()

    def _fecha_p(self):
        if self._linhas is None:
            return
        linhas = [_limpa(l) for l in self._linhas]
        linhas = [l for l in linhas if l]
        if linhas and self._atual:
            self.secoes[self._atual].append(linhas)
        self._linhas = None

    def handle_data(self, data):
        if self._h2 is not None:
            self._h2 += data
        elif self._linhas is not None:
            self._linhas[-1] += data
        elif self._lit is not None:
            self.indicacao += data


# ------------------------------------------------------------ leituras

def _divide_leituras(paragrafos: list[list[str]]) -> list[tuple[str | None, list[list[str]]]]:
    blocos: list[tuple[str | None, list[list[str]]]] = []
    for p in paragrafos:
        if len(p) == 1 and RE_ROTULO.match(p[0]):
            blocos.append((p[0].title(), []))
            continue
        if not blocos:
            blocos.append((None, []))
        blocos[-1][1].append(p)
    return [b for b in blocos if b[1]]


def _monta_leitura(rotulo: str, paragrafos: list[list[str]]) -> Leitura:
    # fluxo de linhas com quebras de parágrafo (None)
    fluxo: list[str | None] = []
    for p in paragrafos:
        fluxo.extend(p)
        fluxo.append(None)

    def proxima_linha() -> str | None:
        while fluxo and fluxo[0] is None:
            fluxo.pop(0)
        return fluxo.pop(0) if fluxo else None

    titulo = proxima_linha() or ""
    referencia = ""
    m = RE_REF_FINAL.search(titulo)
    if m and m.start() > 0:  # referência colada ao título: "...São Pedro3,8-14"
        referencia, titulo = m.group(1), titulo[: m.start()]
    if not referencia:
        while fluxo and fluxo[0] is None:
            fluxo.pop(0)
        if fluxo and fluxo[0] and RE_REF_LINHA.match(fluxo[0]):
            referencia = fluxo.pop(0)
    titulo = titulo.rstrip(" /").strip()
    referencia = re.sub(r"\s*\([^)]*\)\s*$", "", referencia)            # "(NV)"
    referencia = re.sub(r"^[1-3]?\s?[A-ZÀ-Ú][a-zà-ú]{0,4}\.?\s+", "", referencia.strip())  # "Ecl "
    referencia = re.sub(r"\s+", "", referencia.strip(" /"))
    referencia = referencia.replace(";", "; ")

    # reagrupa o corpo em parágrafos de texto
    textos: list[str] = []
    buf: list[str] = []
    for item in fluxo:
        if item is None:
            if buf:
                textos.append(" ".join(buf))
                buf = []
        else:
            buf.append(item)
    if buf:
        textos.append(" ".join(buf))
    textos = [t.strip(" /") for t in textos]
    textos = [t for t in textos if t and not RE_ACLAMACAO.match(t)]

    versiculos: list[Versiculo] = []
    intro: list[str] = []
    tem_numeros = any(RE_MARCADOR.fullmatch(t) for t in textos)
    if tem_numeros:
        atual: Versiculo | None = None
        for t in textos:
            if RE_MARCADOR.fullmatch(t):
                atual = Versiculo(re.sub(r"\s+", "", t), "")
                versiculos.append(atual)
            elif atual is None:
                intro.append(t)
            else:
                atual.texto = f"{atual.texto} {t}".strip()
        versiculos = [v for v in versiculos if v.texto]
        if intro and versiculos:
            versiculos[0].texto = " ".join(intro + [versiculos[0].texto])
    elif len(RE_MARCADOR_COLADO.findall(" ".join(textos))) >= 2:
        # números colados no texto (formato do Vatican News desde 12/12/2026)
        partes = RE_MARCADOR_COLADO.split(" ".join(textos))
        intro_txt = partes[0].strip()
        for num, txt in zip(partes[1::2], partes[2::2]):
            if txt.strip():
                versiculos.append(Versiculo(num, txt.strip()))
        if intro_txt and versiculos:
            versiculos[0].texto = f"{intro_txt} {versiculos[0].texto}"
    else:
        # sem números: junta fragmentos curtos que terminam sem pontuação final
        for t in textos:
            if versiculos and (len(versiculos[-1].texto) < 60
                               or not re.search(r"[.!?\"”»']$", versiculos[-1].texto)):
                versiculos[-1].texto += " " + t
            else:
                versiculos.append(Versiculo(None, t))

    return Leitura(rotulo=rotulo, titulo=titulo, referencia=referencia, versiculos=versiculos)


def interpretar(html: str, dia: date, url: str = "") -> Liturgia:
    p = _Parser()
    p.feed(html)
    p.close()
    leituras_par = p.secoes.get("Leitura do Dia", [])
    evangelho_par = p.secoes.get("Evangelho do Dia", [])
    if not leituras_par and not evangelho_par:
        raise RuntimeError(f"Leituras não encontradas na página {url or dia}")

    leituras = []
    for i, (rotulo, pars) in enumerate(_divide_leituras(leituras_par)):
        rotulo = rotulo or ("Primeira Leitura" if i == 0 else "Segunda Leitura")
        leituras.append(_monta_leitura(rotulo, pars))
    evangelho = _monta_leitura("Evangelho", evangelho_par) if evangelho_par else None
    if evangelho and not evangelho.referencia:
        evangelho.referencia = _referencia_no_texto(html, evangelho)
    return Liturgia(dia, url, _limpa(p.indicacao), leituras, evangelho)


_SIGLAS_EVANGELHO = {"mateus": "Mt", "marcos": "Mc", "lucas": "Lc", "joão": "Jo"}


def _referencia_no_texto(html: str, leit: Leitura) -> str:
    """Quando a página não traz a referência no lugar de costume, procura uma citação do
    mesmo trecho no resto da página (ex.: "Mt 17, 10-13" no comentário)."""
    nome = leit.titulo.lower().rsplit(" ", 1)[-1]
    sigla = _SIGLAS_EVANGELHO.get(nome)
    numerados = [v.numero for v in leit.versiculos if v.numero and v.numero.isdigit()]
    if not sigla or not numerados:
        return ""
    texto = _limpa(re.sub(r"<[^>]+>", " ", unescape(html)))
    for m in re.finditer(rf"\b{sigla}\s*(\d+)\s*,\s*(\d+)([\w\s.,;\-–]*?\d)?(?=\W)", texto):
        if m.group(2) == numerados[0]:
            return re.sub(r"\s+", "", m.group(0)[len(sigla):]).replace("–", "-")
    return ""


def baixar(dia: date) -> Liturgia:
    url = URL_DIA.format(dia.year, dia.month, dia.day)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        html = r.read().decode("utf-8", errors="replace")
    lit = interpretar(html, dia, url)
    try:
        lit.salmo = baixar_salmo(dia, lit)
    except Exception as e:  # sem o Salmo, o resto do dia segue normalmente
        print(f"[salmo] não foi possível obter: {e}")
    return lit


def _dados_salmo(dia: date) -> dict:
    import json
    req = urllib.request.Request(URL_SALMO.format(dia.day, dia.month, dia.year),
                                 headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        dados = json.loads(r.read().decode("utf-8"))
    if dados.get("data") != dia.strftime("%d/%m/%Y"):
        raise RuntimeError(f"a API devolveu outra data ({dados.get('data')})")
    return dados


def _so_numeros(ref: str) -> str:
    """'Mt 17, 10-13' e '17,10-13' -> '17,10-13' (para comparar referências)."""
    return re.sub(r"[^\d,.\-]", "", ref.replace("–", "-"))


def _combina(dados: dict, lit: Liturgia) -> bool:
    """O Salmo da API só serve se a API estiver no mesmo dia litúrgico do Vatican News
    (no Brasil há festas próprias, ex.: Guadalupe em 12/12)."""
    L = dados.get("leituras") or {}
    pares = [((L.get("evangelho") or [{}])[0].get("referencia", ""),
              lit.evangelho.referencia if lit.evangelho else "")]
    if lit.leituras:
        pares.append(((L.get("primeiraLeitura") or [{}])[0].get("referencia", ""), lit.leituras[0].referencia))
    pares = [(_so_numeros(a), _so_numeros(b)) for a, b in pares if a and b]
    return bool(pares) and all(a == b for a, b in pares)


def baixar_salmo(dia: date, lit: Liturgia | None = None) -> Leitura | None:
    dados = _dados_salmo(dia)
    if lit is not None and not _combina(dados, lit):
        # procura o mesmo dia litúrgico em anos anteriores (mesmo dia da semana, ±2 semanas)
        from datetime import timedelta
        achado = None
        for anos in (1, 2, 3):
            for semanas in (0, -1, 1, -2, 2):
                outro = dia - timedelta(days=364 * anos + 7 * semanas)
                try:
                    d2 = _dados_salmo(outro)
                except Exception:
                    continue
                if _combina(d2, lit):
                    achado = (outro, d2)
                    break
            if achado:
                break
        if not achado:
            raise RuntimeError(f"o Salmo da API ({dados.get('liturgia')}) não combina com as leituras do dia")
        print(f"[salmo] a API traz outra celebração hoje ({dados.get('liturgia')}); "
              f"usando o Salmo de {achado[0].strftime('%d/%m/%Y')}, com as mesmas leituras")
        dados = achado[1]
    return interpretar_salmo((dados.get("leituras") or {}).get("salmo") or [])


def interpretar_salmo(itens: list[dict]) -> Leitura | None:
    if not itens:
        return None
    s = itens[0]  # quando há opções, a primeira é a do dia
    estrofes = [re.sub(r"^[–—-]\s*", "", e).strip() for e in (s.get("texto") or "").split("\n")]
    estrofes = [e for e in estrofes if e]
    if not estrofes:
        return None
    ref = re.sub(r"^Sl\.?\s*", "", (s.get("referencia") or "").strip())
    return Leitura(rotulo="Salmo Responsorial", titulo="Salmo Responsorial", referencia=ref,
                   versiculos=[Versiculo(None, e) for e in estrofes],
                   refrao=_limpa(s.get("refrao") or "").rstrip())


# --------------------------------------------------------- nome curto

_ORDINAIS = {"primeira": "1", "segunda": "2", "terceira": "3",
             "primeiro": "1", "segundo": "2"}


def nome_curto(titulo: str) -> str:
    """'Leitura da Primeira Carta de São Paulo aos Coríntios' -> '1 Coríntios'."""
    t = titulo
    m = re.search(r"segundo (S\w+o )?(\w+)$", t)
    if "Evangelho" in t and m:
        return m.group(2)
    m = re.search(r"(Primeira|Segunda|Terceira) Carta de São (\w+)(?: (?:aos|a|às) (\w+))?", t, re.I)
    if m:
        return f"{_ORDINAIS[m.group(1).lower()]} {m.group(3) or m.group(2)}"
    m = re.search(r"Carta de São Paulo (?:aos|a|às) (\w+)", t, re.I)
    if m:
        return m.group(1)
    m = re.search(r"Carta aos (\w+)", t, re.I)
    if m:
        return m.group(1)
    m = re.search(r"Carta de São (\w+)", t, re.I)
    if m:
        return m.group(1)
    m = re.search(r"(Primeiro|Segundo) Livro d[oa]s? (\w+)", t, re.I)
    if m:
        return f"{_ORDINAIS[m.group(1).lower()]} {m.group(2)}"
    m = re.search(r"Livro d[oa]s? (?:Profeta |Profetisa )?([\wÀ-ú]+)", t, re.I)
    if m:
        return m.group(1)
    return re.sub(r"^(Leitura|Proclamação|D[oa]) (livro )?d[oa]s? ", "", t, flags=re.I)
