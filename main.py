"""Evangelho do Dia -> Reels narrado no Instagram e no Facebook.

Uso:
  python main.py gerar  [--secao todas|leitura1|leitura2|evangelho] [--data AAAA-MM-DD]
      Só gera os cards e a legenda em saida/ (para conferir localmente).

  python main.py ciclo  [--secao ...] [--data ...] [--simular]
      Gera, hospeda as imagens no GitHub (branch 'imagens') e publica no
      Instagram o que ainda não foi publicado. Usado pelo GitHub Actions.

Variáveis de ambiente (ciclo):
  IG_TOKEN            token de longa duração do Instagram (obrigatório)
  IG_USER_ID          id da conta (opcional; descoberto pelo token)
  GITHUB_REPOSITORY   dono/repo (preenchido pelo Actions)
  GITHUB_TOKEN        token do Actions, para enviar as imagens
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import cards
import liturgia
import narracao
import textos
from instagram import Instagram

RAIZ = Path(__file__).parent
SAIDA = RAIZ / "saida"
ESTADO = RAIZ / "estado" / "publicados.json"
SECOES = ["leitura1", "salmo", "leitura2", "evangelho"]  # ordem da liturgia
BRASILIA = timezone(timedelta(hours=-3))  # sem horário de verão desde 2019
LIMITE_LEGENDA = 2200
REELS = os.environ.get("PUBLICAR_REELS", "1") != "0"   # além do carrossel, publica um Reels narrado
CARROSSEL = os.environ.get("PUBLICAR_CARROSSEL", "0") == "1"  # versão escrita separada (desligada: o Reels já traz o texto)
FACEBOOK = os.environ.get("PUBLICAR_FACEBOOK", "0") == "1"  # também posta na Página do Facebook

HASHTAGS = {
    "evangelho": "#evangelhododia #evangelho #palavradodia #liturgiadiaria #catolicos",
    "leitura": "#leituradodia #palavradodia #liturgiadiaria #biblia #catolicos",
    "salmo": "#salmododia #salmos #palavradodia #liturgiadiaria #catolicos",
}


def hoje() -> date:
    return datetime.now(BRASILIA).date()


# ------------------------------------------------------------- legenda

def legenda(leit: liturgia.Leitura, lit: liturgia.Liturgia) -> str:
    evangelho = leit.rotulo == "Evangelho"
    icone = "✝️" if evangelho else "🎶" if leit.salmo else "📖"
    secao = cards.titulo_secao(leit).upper()
    if leit.salmo:
        cabeca = (f"{icone} {secao} · {cards.data_extenso(lit.data)}\n"
                  f"{lit.indicacao}\n\n"
                  f"{leit.citacao}\n"
                  f"R. {leit.refrao}\n\n")
        final = (f"\n\nFonte: Liturgia Diária (CNBB)\n"
                 f"{HASHTAGS['salmo']}")
    else:
        cabeca = (f"{icone} {secao} · {cards.data_extenso(lit.data)}\n"
                  f"{lit.indicacao}\n\n"
                  f"{leit.titulo} ({leit.citacao})\n\n")
        final = (f"\n\n{'Palavra da Salvação.' if evangelho else 'Palavra do Senhor.'}\n\n"
                 f"{lit.credito}\n"
                 f"{HASHTAGS['evangelho' if evangelho else 'leitura']}")
    separador = "\n\n" if leit.salmo else " "  # no Salmo, uma estrofe por parágrafo
    espaco = LIMITE_LEGENDA - len(cabeca) - len(final) - 40
    corpo = ""
    for v in leit.versiculos:
        trecho = (separador if corpo else "") + v.texto
        if len(corpo) + len(trecho) > espaco:
            corpo += " […] (texto completo no vídeo)"
            break
        corpo += trecho
    return cabeca + corpo + final


# -------------------------------------------------------------- estado

def ler_estado() -> dict:
    return json.loads(ESTADO.read_text("utf-8")) if ESTADO.exists() else {}


def gravar_estado(estado: dict) -> None:
    ESTADO.parent.mkdir(parents=True, exist_ok=True)
    ESTADO.write_text(json.dumps(estado, ensure_ascii=False, indent=2, sort_keys=True) + "\n", "utf-8")


# ------------------------------------------------------------- geração

def gerar_secao(lit: liturgia.Liturgia, secao: str) -> tuple[list[Path], str] | None:
    leit = lit.secao(secao)
    if not leit or not leit.versiculos:
        return None
    pasta = SAIDA / lit.data.isoformat() / secao
    if pasta.exists():
        shutil.rmtree(pasta)
    arquivos = cards.gerar(leit, lit.data, lit.indicacao, pasta)
    texto = legenda(leit, lit)
    (pasta / "legenda.txt").write_text(texto, "utf-8")
    return arquivos, texto


# ----------------------------------------------------------- hospedagem

def _git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


def hospedar(arquivos: list[Path]) -> list[str]:
    """Envia as imagens para a branch órfã 'imagens' e devolve URLs públicas."""
    repo = os.environ["GITHUB_REPOSITORY"]
    token = os.environ["GITHUB_TOKEN"]
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        nomes = []
        for a in arquivos:
            rel = a.relative_to(SAIDA).as_posix()
            destino = tmp / rel
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(a, destino)
            nomes.append(rel)
        _git("init", "-q", "-b", "imagens", cwd=tmp)
        _git("add", ".", cwd=tmp)
        _git("-c", "user.name=github-actions[bot]",
             "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
             "commit", "-q", "-m", "imagens do dia", cwd=tmp)
        remoto = f"https://x-access-token:{token}@github.com/{repo}.git"
        _git("push", "-q", "--force", remoto, "HEAD:refs/heads/imagens", cwd=tmp)
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp, check=True,
                             capture_output=True, text=True).stdout.strip()
    urls = [f"https://raw.githubusercontent.com/{repo}/{sha}/{n}" for n in nomes]
    _esperar_disponivel(urls[0])
    return urls


def hospedar_video(video: Path) -> str:
    """Põe o MP4 na branch 'imagens' e devolve o link pelo jsDelivr (CDN gratuita que serve
    como video/mp4; o raw.githubusercontent serve como octet-stream). Limite: 20 MB por arquivo."""
    raw = hospedar([video])[0]
    dono, repo, sha, caminho = raw.split("raw.githubusercontent.com/", 1)[1].split("/", 3)
    url = f"https://cdn.jsdelivr.net/gh/{dono}/{repo}@{sha}/{caminho}"
    _esperar_disponivel(url, limite=180)
    return url


def _esperar_disponivel(url: str, limite: int = 120) -> None:
    inicio = time.time()
    while True:
        try:
            with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=20) as r:
                if r.status == 200:
                    return
        except Exception:
            pass
        if time.time() - inicio > limite:
            raise RuntimeError(f"imagem não ficou disponível: {url}")
        time.sleep(5)


# ------------------------------------------------------------- comandos

def cmd_gerar(args) -> int:
    lit = textos.carregar(args.data, exigir_aprovacao=False)
    for secao in (SECOES if args.secao == "todas" else [args.secao]):
        r = gerar_secao(lit, secao)
        if not r:
            print(f"[{secao}] não há nesta data")
            continue
        arquivos, _ = r
        print(f"[{secao}] {len(arquivos)} cards em {arquivos[0].parent}")
    return 0


def _facebook():
    from facebook import Facebook
    return Facebook(os.environ.get("IG_TOKEN", ""), os.environ.get("FB_PAGE_ID") or None,
                    os.environ.get("IG_API_VERSAO", "v23.0"))


def cmd_ciclo(args) -> int:
    estado = ler_estado()
    lit = textos.carregar(args.data, exigir_aprovacao=not args.simular)
    ig = fb = None
    falhas = 0
    if not args.simular:
        ig = Instagram(os.environ.get("IG_TOKEN", ""), os.environ.get("IG_USER_ID") or None,
                       os.environ.get("IG_API_VERSAO", "v23.0"))
        if FACEBOOK:
            try:
                fb = _facebook()
            except Exception as e:  # problema só no Facebook não impede o Instagram
                print(f"ERRO ao conectar na Página do Facebook: {e}", file=sys.stderr)
                falhas += 1
    agora = lambda: datetime.now(BRASILIA).isoformat(timespec="seconds")
    for secao in (SECOES if args.secao == "todas" else [args.secao]):
        chave = f"{lit.data.isoformat()}/{secao}"
        # o que falta publicar nesta seção (cada item é registrado à parte, para a repescagem)
        falta = {"ig": CARROSSEL and chave not in estado,
                 "ig_reels": REELS and f"{chave}/reels" not in estado,
                 "fb": FACEBOOK and CARROSSEL and f"{chave}/fb" not in estado,
                 "fb_reels": FACEBOOK and REELS and f"{chave}/fb-reels" not in estado}
        if not any(falta.values()):
            print(f"[{secao}] já publicado: {(estado.get(chave + '/reels') or estado.get(chave) or {}).get('link')}")
            continue
        r = gerar_secao(lit, secao)
        if not r:
            print(f"[{secao}] não há nesta data")
            continue
        arquivos, texto = r
        leit = lit.secao(secao)
        video = None
        if falta["ig_reels"] or falta["fb_reels"]:
            try:
                video = narracao.montar_reels(leit, arquivos, arquivos[0].parent / "reels.mp4")
            except Exception as e:
                print(f"[{secao}] ERRO ao montar o Reels: {e}", file=sys.stderr)
                falhas += 1
        if args.simular:
            print(f"[{secao}] SIMULAÇÃO: {len(arquivos)} cards, legenda com {len(texto)} caracteres"
                  + (f", Reels em {video}" if video else ""))
            continue
        links = {}  # hospeda uma vez só e reaproveita nas duas redes

        def imagens():
            if "imagens" not in links:
                links["imagens"] = hospedar(arquivos)
            return links["imagens"]

        def link_video():
            if "video" not in links:
                links["video"] = hospedar_video(video)
            return links["video"]

        def registrar(nome, sufixo, publicar, link):
            nonlocal falhas
            try:
                media_id = publicar()
                k = chave + sufixo
                estado[k] = {"media_id": media_id, "link": link(media_id), "em": agora()}
                gravar_estado(estado)
                print(f"[{secao}] {nome} publicado: {estado[k]['link']}")
            except Exception as e:  # segue adiante; o Actions marca falha no fim
                print(f"[{secao}] ERRO no {nome}: {e}", file=sys.stderr)
                falhas += 1

        def ig_reels():
            try:
                return ig.publicar_reels_url(link_video(), texto)
            except Exception as e:
                print(f"[{secao}] Reels por link falhou ({e}); tentando upload direto...", file=sys.stderr)
                return ig.publicar_reels(video, texto)

        if falta["ig"]:
            registrar("carrossel", "", lambda: ig.publicar_carrossel(imagens(), texto), ig.link)
        if video and falta["ig_reels"]:
            registrar("Reels", "/reels", ig_reels, ig.link)
        if fb and falta["fb"]:
            registrar("álbum do Facebook", "/fb", lambda: fb.publicar_album(imagens(), texto), fb.link_post)
        if fb and video and falta["fb_reels"]:
            registrar("Reels do Facebook", "/fb-reels", lambda: fb.publicar_reels_url(link_video(), texto),
                      fb.link_reels)
    return 1 if falhas else 0


# Horário de Brasília de cada seção. Para voltar com o Salmo: ("00:15", "salmo").
AGENDA = [("00:05", "leitura1"), ("00:20", "leitura2"), ("00:35", "evangelho")]


def dia_da_agenda(agora: datetime) -> date:
    """Execução iniciada à noite prepara o dia seguinte; de madrugada ou de manhã, o próprio dia."""
    return agora.date() + timedelta(days=1 if agora.hour >= 18 else 0)


def cmd_agenda(args) -> int:
    """Um processo só para o dia: começa antes da meia-noite e espera a hora certa de cada post,
    para que o atraso do agendador do GitHub não atrase as publicações."""
    dia, falhas = dia_da_agenda(datetime.now(BRASILIA)), 0
    for hora, secao in AGENDA:
        h, m = map(int, hora.split(":"))
        alvo = datetime(dia.year, dia.month, dia.day, h, m, tzinfo=BRASILIA)
        espera = (alvo - datetime.now(BRASILIA)).total_seconds()
        if espera > 0 and not args.simular:
            print(f"[{secao}] aguardando {alvo:%d/%m %H:%M}", flush=True)
            time.sleep(espera)
        try:
            falhas += cmd_ciclo(argparse.Namespace(secao=secao, data=dia, simular=args.simular))
        except Exception as e:  # uma seção com problema não derruba as outras
            print(f"[{secao}] ERRO: {e}", file=sys.stderr)
            falhas += 1
    return 1 if falhas else 0


def cmd_refazer(args) -> int:
    """Apaga o que já foi publicado de uma seção (Instagram e Facebook) e publica de novo."""
    if args.secao == "todas":
        print("refazer precisa de uma seção específica (ex.: --secao evangelho)", file=sys.stderr)
        return 2
    estado = ler_estado()
    chave = f"{args.data.isoformat()}/{args.secao}"
    itens = [(k, estado[k]) for k in (chave, f"{chave}/reels", f"{chave}/fb", f"{chave}/fb-reels")
             if k in estado]
    if args.simular:
        for k, v in itens:
            print(f"SIMULAÇÃO: apagaria {k} ({v.get('link')})")
        return cmd_ciclo(args)
    ig = Instagram(os.environ.get("IG_TOKEN", ""), os.environ.get("IG_USER_ID") or None,
                   os.environ.get("IG_API_VERSAO", "v23.0"))
    fb = _facebook() if FACEBOOK else None
    falhas = 0
    for k, v in itens:
        rede = fb if "/fb" in k else ig
        try:
            if rede is None:
                raise RuntimeError("Facebook desligado")
            rede._req("DELETE", v["media_id"])
            print(f"apagado: {k} ({v.get('link')})")
        except Exception as e:  # segue: a nova publicação sai de qualquer forma
            if rede is ig:  # a API do Instagram não apaga posts: isso fica para o app
                print(f"AVISO: apague pelo app do Instagram: {v.get('link')}")
            else:
                print(f"NÃO consegui apagar {k} ({v.get('link')}): {e}", file=sys.stderr)
                falhas += 1
        del estado[k]
        gravar_estado(estado)
    r = cmd_ciclo(args)
    return 1 if (r or falhas) else 0


def _diagnostico() -> None:
    """Diz o que a Meta responde a este token (só nomes e permissões; nunca o token)."""
    ig = Instagram(os.environ.get("IG_TOKEN", ""), "0", os.environ.get("IG_API_VERSAO", "v23.0"))
    print(f"Tipo de token: {'Instagram' if ig.login_instagram else 'Facebook'}")
    for nome, caminho, campos in (("Dono", "me", "name"), ("Permissões", "me/permissions", "permission,status"),
                                  ("Páginas", "me/accounts", "name,tasks,instagram_business_account"),
                                  ("Páginas atribuídas", "me/assigned_pages", "name,instagram_business_account")):
        try:
            r = ig._req("GET", caminho, fields=campos)
            print(f"{nome}: {json.dumps(r.get('data', r.get('name')), ensure_ascii=False)}")
        except Exception as e:
            print(f"{nome}: {e}")


def cmd_verificar(args) -> int:
    try:
        return _verificar()
    except Exception as e:
        print(f"ERRO: {e}")
        _diagnostico()
        return 1


def _verificar() -> int:
    ig = Instagram(os.environ.get("IG_TOKEN", ""), os.environ.get("IG_USER_ID") or None,
                   os.environ.get("IG_API_VERSAO", "v23.0"))
    print(f"Token OK: conta @{ig.conta().get('username')} (id {ig.user_id}) via {ig.host}")
    try:
        fb = _facebook()
        print(f"Facebook OK: Página '{fb.nome}' (id {fb.page_id})")
    except Exception as e:
        print(f"Facebook ainda não liberado: {e}")
    try:
        from facebook import Facebook, ErroFacebook
        f = Facebook.__new__(Facebook)
        f.versao, f._segredos, f.token = os.environ.get("IG_API_VERSAO", "v23.0"), [ig.token], ig.token
        print(f"Permissões do token: {', '.join(f.permissoes())}")
    except Exception as e:
        print(f"Não consegui ler as permissões do token: {e}")
    return 0


def _folha_de_contato(urls: list[str], destino: Path) -> None:
    import io
    from PIL import Image
    folha = Image.new("RGB", (14 * 130, -(-len(urls) // 14) * 163))
    for i, u in enumerate(urls):
        with urllib.request.urlopen(u, timeout=60) as r:
            folha.paste(Image.open(io.BytesIO(r.read())).convert("RGB").resize((128, 160)), (i % 14 * 130, i // 14 * 163))
    destino.parent.mkdir(parents=True, exist_ok=True)
    folha.save(destino)


def cmd_limpar_fotos(args) -> int:
    """Apaga da Página as imagens dos posts antigos (publicadas de 01 a 20/12/2026).
    Nunca toca nos álbuns de perfil e de capa. Com --simular, só lista."""
    fb = _facebook()
    protegidas = set()
    for a in fb.listar("albums", fields="id,name,type"):
        if a.get("type") in ("profile", "cover"):
            protegidas |= {f["id"] for f in fb.listar(f"{a['id']}/photos", raiz=True, fields="id")}
            print(f"mantido: álbum {a['name']} ({a['type']})")
    if len(protegidas) < 2:
        print("ERRO: não localizei as fotos de perfil e de capa; nada foi apagado", file=sys.stderr)
        return 1
    alvo = [f for f in fb.listar("photos", type="uploaded", fields="id,created_time,width,height,picture")
            if f["id"] not in protegidas and "2026-12-01" <= f["created_time"][:10] <= "2026-12-20"]
    print(f"{len(alvo)} imagens antigas; {len(protegidas)} protegidas")
    from collections import Counter
    print(sorted(Counter((f["created_time"][:10], f.get("width"), f.get("height")) for f in alvo).items()))
    if args.simular:
        _folha_de_contato([f["picture"] for f in alvo], SAIDA / "fotos-antigas.png")
        hospedar([SAIDA / "fotos-antigas.png"])
        return 0
    if len(alvo) != int(os.environ.get("LIMPAR_QUANTAS") or -1):
        print("ERRO: o número de imagens não é o conferido; nada foi apagado", file=sys.stderr)
        return 1
    falhas = 0
    for f in alvo:
        try:
            fb._req("DELETE", f["id"])
        except Exception as e:
            print(f"não apaguei {f['id']}: {e}", file=sys.stderr)
            falhas += 1
    print(f"apagadas: {len(alvo) - falhas}; falhas: {falhas}")
    return 1 if falhas else 0


def cmd_testar_reels(args) -> int:
    """Diagnóstico: envia variantes do Reels do Evangelho SEM publicar e diz quais a Meta aceita."""
    ig = Instagram(os.environ.get("IG_TOKEN", ""), os.environ.get("IG_USER_ID") or None,
                   os.environ.get("IG_API_VERSAO", "v23.0"))
    lit = textos.carregar(args.data, exigir_aprovacao=False)
    arquivos, _ = gerar_secao(lit, "evangelho")
    pasta = arquivos[0].parent
    original = narracao.montar_reels(lit.secao("evangelho"), arquivos, pasta / "reels.mp4")
    ff = narracao._ffmpeg()
    comum = ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-r", "30",
             "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-movflags", "+faststart"]
    variantes = {"completo": original}
    for nome, extra in {"corte58s": ["-t", "58"], "corte62s": ["-t", "62"],
                        "720p": ["-vf", "scale=720:1280"]}.items():
        destino = pasta / f"teste-{nome}.mp4"
        subprocess.run([ff, "-y", "-loglevel", "error", "-i", str(original), *extra, *comum, str(destino)],
                       check=True)
        variantes[nome] = destino
    for nome, arq in variantes.items():
        try:
            cid = ig.enviar_reels(arq, "teste (não publicado)")
            ig._aguardar(cid, limite=600)
            print(f"[{nome}] ACEITO ({arq.stat().st_size // 1024} KB)")
        except Exception as e:
            print(f"[{nome}] RECUSADO ({arq.stat().st_size // 1024} KB): {e}")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("comando", choices=["gerar", "ciclo", "agenda", "refazer", "verificar", "testar-reels", "limpar-fotos"])
    p.add_argument("--secao", default="todas", choices=["todas", *SECOES])
    p.add_argument("--data", type=lambda s: date.fromisoformat(s) if s else hoje(), default="")
    p.add_argument("--simular", action="store_true", help="não hospeda nem publica")
    args = p.parse_args()
    if isinstance(args.data, str):
        args.data = hoje()
    return {"gerar": cmd_gerar, "ciclo": cmd_ciclo, "agenda": cmd_agenda, "verificar": cmd_verificar,
            "testar-reels": cmd_testar_reels, "limpar-fotos": cmd_limpar_fotos, "refazer": cmd_refazer}[args.comando](args)


if __name__ == "__main__":
    sys.exit(main())
