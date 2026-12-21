"""Leituras preparadas e aprovadas: textos/AAAA-MM-DD.json. Sem "aprovado": true, nada é publicado.
Cada lote é comparado, versículo a versículo, com a liturgia do Vatican News antes de ser liberado."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from liturgia import Leitura, Liturgia, Versiculo

PASTA = Path(__file__).parent / "textos"
ROTULOS = {"leitura1": "Primeira Leitura", "leitura2": "Segunda Leitura", "evangelho": "Evangelho"}


class TextoPendente(RuntimeError):
    pass


def carregar(dia: date, exigir_aprovacao: bool = True) -> Liturgia:
    arq = PASTA / f"{dia.isoformat()}.json"
    if not arq.exists():
        raise TextoPendente(f"não há leituras preparadas para {dia:%d/%m/%Y} ({arq.name})")
    d = json.loads(arq.read_text("utf-8"))
    if d["data"] != dia.isoformat():
        raise TextoPendente(f"{arq.name} traz outra data: {d['data']}")
    if exigir_aprovacao and d.get("aprovado") is not True:
        raise TextoPendente(f"as leituras de {dia:%d/%m/%Y} ainda não foram aprovadas")
    ls = {}
    for secao, x in d["leituras"].items():
        l = Leitura(ROTULOS[secao], x["titulo"], x["citacao"], [Versiculo(n, t) for n, t in x["versiculos"]])
        l.citacao_pronta = x["citacao"]
        ls[secao] = l
    lit = Liturgia(dia, "", d["indicacao"], [ls[s] for s in ("leitura1", "leitura2") if s in ls], ls.get("evangelho"))
    lit.credito = d["credito"]
    return lit
