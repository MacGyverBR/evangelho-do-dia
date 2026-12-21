"""Confere os arquivos de textos/ antes de liberar. Uso: python validar_textos.py [AAAA-MM-DD ...]
Sem datas, confere todos. Sai com erro se algo estiver fora do padrão."""
import json
import re
import sys
from datetime import date
from pathlib import Path

PASTA = Path(__file__).parent / "textos"
CREDITO = "Texto: Bíblia Figueiredo, ed. Toma e Lê (tomaele.com.br), CC BY 4.0, adaptado"
ANTIGAS = r"\b(mangedoura|pejada|timorato|vós outros|nós outros|Cirino|Madian|Natan|vestidura|contumélia|desdoiro|lavandeiros|apoucado)\b"


def conferir(arq: Path) -> list[str]:
    e, d = [], json.loads(arq.read_text("utf-8"))
    dia = date.fromisoformat(arq.stem)
    if d.get("data") != arq.stem:
        e.append("data diferente do nome do arquivo")
    if d.get("credito") != CREDITO:
        e.append("crédito diferente do padrão")
    if not d.get("indicacao"):
        e.append("sem indicação litúrgica")
    if not isinstance(d.get("aprovado"), bool):
        e.append("campo 'aprovado' precisa ser true ou false")
    ls = d.get("leituras", {})
    if not {"leitura1", "evangelho"} <= set(ls) or set(ls) - {"leitura1", "leitura2", "evangelho"}:
        e.append(f"seções inesperadas: {sorted(ls)}")
    if dia.weekday() == 6 and "leitura2" not in ls:
        e.append("domingo sem segunda leitura")
    for s, l in ls.items():
        if not l.get("titulo") or not l.get("citacao"):
            e.append(f"{s}: falta título ou citação")
        if s == "evangelho" and "Evangelho de Jesus Cristo segundo" not in l.get("titulo", ""):
            e.append("evangelho: título fora do padrão")
        if not l.get("versiculos"):
            e.append(f"{s}: sem versículos")
        for n, t in l.get("versiculos", []):
            onde = f"{s} v.{n}"
            if not re.fullmatch(r"\d+", n):
                e.append(f"{onde}: número inválido")
            if t != t.strip() or "  " in t or len(t) < 8:
                e.append(f"{onde}: espaços ou texto curto demais")
            if re.search(r"[\"“”«»\[\]<>*_#\n]", t):
                e.append(f"{onde}: caractere fora do padrão (sem aspas nem marcação)")
            if t[-1] not in ".,;:!?" and n != l["versiculos"][-1][0]:
                if not l["versiculos"][[v[0] for v in l["versiculos"]].index(n) + 1][1][0].islower():
                    e.append(f"{onde}: sem pontuação no fim")
            if m := re.search(ANTIGAS, t):
                e.append(f"{onde}: termo antigo '{m.group()}'")
        if l.get("versiculos") and l["versiculos"][-1][1][-1] not in ".!?":
            e.append(f"{s}: o último versículo precisa terminar a frase")
    return e


if __name__ == "__main__":
    arqs = [PASTA / f"{a}.json" for a in sys.argv[1:]] or sorted(PASTA.glob("*.json"))
    ruins = 0
    for a in arqs:
        erros = conferir(a) if a.exists() else ["arquivo não existe"]
        ruins += bool(erros)
        print(a.stem, "OK" if not erros else "; ".join(erros))
    sys.exit(1 if ruins else 0)
