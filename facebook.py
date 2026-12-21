"""Publicação na Página do Facebook pela Graph API (mesmo token de usuário do sistema do Instagram).

- Álbum: cada foto vai "não publicada" para a Página e um post do feed anexa todas (attached_media).
- Reels: /video_reels em 3 fases (start -> envio por link -> finish), como no Instagram.
O token do usuário do sistema precisa de pages_show_list, pages_read_engagement e pages_manage_posts;
com ele pegamos o token da própria Página, que é o que publica.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request


class ErroFacebook(RuntimeError):
    pass


class Facebook:
    HOST = "https://graph.facebook.com"

    def __init__(self, token: str, page_id: str | None = None, versao: str = "v23.0"):
        if not token:
            raise ErroFacebook("token não definido")
        self.versao = versao
        self._segredos = [token.strip()]
        self.token = token.strip()
        self.page_id, self.token = self._token_da_pagina(page_id)
        self._segredos.append(self.token)

    def _req(self, metodo: str, caminho: str, host: str | None = None, cabecalhos: dict | None = None,
             **params) -> dict:
        params.setdefault("access_token", self.token)
        url = f"{host or self.HOST}/{self.versao}/{caminho.lstrip('/')}"
        dados = urllib.parse.urlencode(params).encode()
        if metodo == "GET":
            req = urllib.request.Request(f"{url}?{dados.decode()}")
        else:
            req = urllib.request.Request(url, data=dados, method=metodo, headers=cabecalhos or {})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            corpo = e.read().decode(errors="replace")
            for s in self._segredos:
                corpo = corpo.replace(s, "***")
            raise ErroFacebook(f"{metodo} {caminho}: HTTP {e.code} {corpo}") from None

    def permissoes(self) -> list[str]:
        """Permissões concedidas ao token (só os nomes), para diagnóstico."""
        dados = self._req("GET", "me/permissions", access_token=self._segredos[0]).get("data", [])
        return sorted(d["permission"] for d in dados if d.get("status") == "granted")

    def _token_da_pagina(self, page_id: str | None) -> tuple[str, str]:
        if page_id:  # caminho direto: a Página pelo ID
            try:
                p = self._req("GET", page_id, fields="id,name,access_token")
                if p.get("access_token"):
                    self.nome = p.get("name", "")
                    return p["id"], p["access_token"]
            except ErroFacebook as e:
                self._erro_direto = str(e)
        paginas = self._req("GET", "me/accounts", fields="id,name,access_token").get("data", [])
        for p in paginas:
            if not page_id or p["id"] == page_id:
                if not p.get("access_token"):
                    break
                self.nome = p.get("name", "")
                return p["id"], p["access_token"]
        raise ErroFacebook("Página não encontrada para este token: confira se a Página foi atribuída ao "
                           "usuário do sistema e se o token tem pages_manage_posts / pages_show_list"
                           + (f" (consulta direta: {self._erro_direto})" if getattr(self, "_erro_direto", "") else "")
                           + f" (páginas listadas: {[(p.get('name'), p.get('id')) for p in paginas]})")

    def listar(self, caminho: str, raiz: bool = False, **params) -> list[dict]:
        """Todas as páginas de uma listagem (da Página ou, com raiz=True, de outro objeto)."""
        itens, base = [], caminho if raiz else f"{self.page_id}/{caminho}"
        while True:
            r = self._req("GET", base, limit="100", **params)
            itens += r.get("data", [])
            pag = r.get("paging", {})
            if not pag.get("next"):
                return itens
            params["after"] = pag["cursors"]["after"]

    # ------------------------------------------------------------ álbum

    def publicar_album(self, urls: list[str], legenda: str) -> str:
        fotos = [self._req("POST", f"{self.page_id}/photos", url=u, published="false")["id"] for u in urls]
        anexos = json.dumps([{"media_fbid": f} for f in fotos])
        return self._req("POST", f"{self.page_id}/feed", message=legenda, attached_media=anexos)["id"]

    def link_post(self, post_id: str) -> str:
        try:
            return self._req("GET", post_id, fields="permalink_url").get("permalink_url", "")
        except ErroFacebook:
            return f"https://www.facebook.com/{post_id}"

    # ------------------------------------------------------------ Reels

    def publicar_reels_url(self, url_video: str, legenda: str) -> str:
        vid = self._req("POST", f"{self.page_id}/video_reels", upload_phase="start")["video_id"]
        req = urllib.request.Request(f"https://rupload.facebook.com/video-upload/{self.versao}/{vid}",
                                     data=b"", method="POST",
                                     headers={"Authorization": f"OAuth {self.token}", "file_url": url_video})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                r.read()
        except urllib.error.HTTPError as e:
            raise ErroFacebook(f"envio do vídeo: HTTP {e.code} {e.read().decode(errors='replace')[:300]}") from None
        self._aguardar_envio(vid)
        r = self._req("POST", f"{self.page_id}/video_reels", upload_phase="finish", video_id=vid,
                      video_state="PUBLISHED", description=legenda)
        if not r.get("success", True):
            raise ErroFacebook(f"Reels não publicado: {r}")
        return vid

    def _aguardar_envio(self, vid: str, limite: int = 600) -> None:
        inicio = time.time()
        while time.time() - inicio < limite:
            st = self._req("GET", vid, fields="status").get("status", {})
            fase = (st.get("uploading_phase") or {}).get("status")
            if fase == "complete":
                return
            if st.get("video_status") == "error" or fase == "error":
                raise ErroFacebook(f"vídeo {vid} com erro: {st}")
            time.sleep(5)
        raise ErroFacebook(f"vídeo {vid} não terminou de enviar")

    @staticmethod
    def link_reels(video_id: str) -> str:
        return f"https://www.facebook.com/reel/{video_id}"
