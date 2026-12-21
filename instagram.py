"""Publicação de carrosséis pela API oficial do Instagram.

Docs: https://developers.facebook.com/docs/instagram-platform/content-publishing
Fluxo: 1 container por imagem (is_carousel_item) -> container CAROUSEL -> media_publish.

Funciona com os dois tipos de token:
- login do Instagram (token começa com "IG")  -> graph.instagram.com
- login unificado / Facebook (token "EAA...") -> graph.facebook.com
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

class ErroInstagram(RuntimeError):
    pass


class Instagram:
    def __init__(self, token: str, user_id: str | None = None, versao: str = "v23.0"):
        if not token:
            raise ErroInstagram("IG_TOKEN não definido")
        self.token = token.strip()
        self.versao = versao
        self.login_instagram = self.token.startswith("IG")
        self.host = "https://graph.instagram.com" if self.login_instagram else "https://graph.facebook.com"
        self.user_id = user_id or self._descobrir_conta()

    def _descobrir_conta(self) -> str:
        if self.login_instagram:
            return self._req("GET", "me", fields="user_id")["user_id"]
        # token do Facebook: procura a conta do Instagram ligada às páginas/ativos
        try:
            paginas = self._req("GET", "me/accounts",
                                fields="name,instagram_business_account,connected_instagram_account").get("data", [])
        except ErroInstagram as e:
            raise ErroInstagram(f"a Meta recusou o token: {e}") from None
        for p in paginas:
            ig = p.get("instagram_business_account") or p.get("connected_instagram_account")
            if ig:
                return ig["id"]
        raise ErroInstagram(f"o token é aceito, mas nenhuma Página dele tem Instagram ligado "
                            f"(Páginas que ele enxerga: {[p.get('name') for p in paginas]})")

    def _req(self, metodo: str, caminho: str, **params) -> dict:
        params["access_token"] = self.token
        url = f"{self.host}/{self.versao}/{caminho.lstrip('/')}"
        dados = urllib.parse.urlencode(params).encode()
        if metodo == "GET":
            req = urllib.request.Request(f"{url}?{dados.decode()}")
        else:
            req = urllib.request.Request(url, data=dados, method=metodo)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            corpo = e.read().decode(errors="replace").replace(self.token, "***")
            raise ErroInstagram(f"{metodo} {caminho}: HTTP {e.code} {corpo}") from None

    def conta(self) -> dict:
        return self._req("GET", self.user_id, fields="username")

    def _aguardar(self, container_id: str, limite: int = 300) -> None:
        inicio = time.time()
        while True:
            st = self._req("GET", container_id, fields="status_code,status").get("status_code")
            if st in ("FINISHED", "PUBLISHED"):
                return
            if st in ("ERROR", "EXPIRED"):
                raise ErroInstagram(f"container {container_id} com status {st}")
            if time.time() - inicio > limite:
                raise ErroInstagram(f"container {container_id} não ficou pronto ({st})")
            time.sleep(4)

    def publicar_carrossel(self, urls: list[str], legenda: str) -> str:
        if not 2 <= len(urls) <= 10:
            raise ErroInstagram(f"carrossel precisa de 2 a 10 imagens (recebeu {len(urls)})")
        filhos = []
        for url in urls:
            r = self._req("POST", f"{self.user_id}/media", image_url=url, is_carousel_item="true")
            filhos.append(r["id"])
        for f in filhos:
            self._aguardar(f)
        r = self._req("POST", f"{self.user_id}/media", media_type="CAROUSEL",
                      children=",".join(filhos), caption=legenda)
        self._aguardar(r["id"])
        pub = self._req("POST", f"{self.user_id}/media_publish", creation_id=r["id"])
        return pub["id"]

    def publicar_reels_url(self, url: str, legenda: str) -> str:
        """Reels a partir de um MP4 público (a Meta baixa o arquivo)."""
        r = self._req("POST", f"{self.user_id}/media", media_type="REELS", video_url=url,
                      caption=legenda, share_to_feed="true")
        self._aguardar(r["id"], limite=900)
        pub = self._req("POST", f"{self.user_id}/media_publish", creation_id=r["id"])
        return pub["id"]

    def publicar_reels(self, video, legenda: str) -> str:
        """Envia o MP4 direto para a Meta (upload resumable), sem precisar hospedar."""
        # O servidor de upload da Meta às vezes recusa o mesmo vídeo ("ProcessingFailedError")
        # e aceita na tentativa seguinte; cada tentativa usa um contêiner novo (os recusados expiram).
        import time
        tentativas = 3
        for n in range(1, tentativas + 1):
            try:
                cid = self.enviar_reels(video, legenda)
                self._aguardar(cid, limite=900)
                break
            except ErroInstagram as e:
                if n == tentativas:
                    raise
                print(f"  Reels: tentativa {n} recusada ({str(e)[:80]}); tentando de novo...", flush=True)
                time.sleep(20 * n)
        pub = self._req("POST", f"{self.user_id}/media_publish", creation_id=cid)
        return pub["id"]

    def enviar_reels(self, video, legenda: str) -> str:
        """Cria o contêiner e envia o vídeo, SEM publicar. Devolve o id do contêiner."""
        from pathlib import Path
        dados = Path(video).read_bytes()
        r = self._req("POST", f"{self.user_id}/media", media_type="REELS", upload_type="resumable",
                      caption=legenda, share_to_feed="true")
        cid = r["id"]
        req = urllib.request.Request(f"https://rupload.facebook.com/ig-api-upload/{self.versao}/{cid}", data=dados, method="POST", headers={
            "Authorization": f"OAuth {self.token}", "offset": "0", "file_size": str(len(dados)),
            "Content-Type": "application/octet-stream"})
        try:
            with urllib.request.urlopen(req, timeout=300) as resp:
                corpo = json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace").replace(self.token, "***")
            raise ErroInstagram(f"upload do vídeo: HTTP {e.code} {msg}") from None
        if corpo and corpo.get("success") is False:
            raise ErroInstagram(f"upload do vídeo falhou: {corpo}")
        return cid

    def link(self, media_id: str) -> str:
        return self._req("GET", media_id, fields="permalink").get("permalink", "")
