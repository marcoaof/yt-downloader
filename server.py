"""Servidor web local (Flask) que entrega a página e a API do Video Convert."""
from __future__ import annotations

import gc
import os
import subprocess
import threading
import time
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_from_directory

import config
import downloader

PASTA_WEB = config.pasta_recursos() / "web"
CABECALHO = "X-VideoConvert"


class Presenca:
    """Sabe se ainda há alguma janela/aba do app aberta (para o .exe fechar sozinho).

    Cada página aberta tem um id e manda "ping" a cada 5 s. Ao fechar, manda "tchau".
    Uma página minimizada pode pingar só 1x por minuto (o navegador economiza),
    por isso uma página só é dada como fechada depois de LIMITE_SILENCIO sem ping.
    """

    LIMITE_SILENCIO = 150.0  # s sem ping até considerar a página fechada
    ESPERA_TCHAU = 6.0  # s de tolerância depois do último "tchau" (um F5 também manda tchau)

    def __init__(self):
        self.inicio = time.time()
        self.paginas: dict[str, float] = {}
        self.ultimo_tchau: float | None = None
        self.lock = threading.Lock()

    def ping(self, pagina: str):
        with self.lock:
            self.paginas[pagina] = time.time()

    def tchau(self, pagina: str | None = None):
        with self.lock:
            if pagina:
                self.paginas.pop(pagina, None)
            self.ultimo_tchau = time.time()

    def deve_encerrar(self) -> bool:
        if downloader.ha_downloads_ativos():
            return False
        agora = time.time()
        with self.lock:
            for pagina, visto in list(self.paginas.items()):
                if agora - visto > self.LIMITE_SILENCIO:
                    del self.paginas[pagina]
            if self.paginas:
                return False
            if self.ultimo_tchau is not None:
                return agora - self.ultimo_tchau > self.ESPERA_TCHAU
            return agora - self.inicio > self.LIMITE_SILENCIO  # a página nunca chegou a abrir


presenca = Presenca()


def _escolher_pasta(inicial: str) -> str | None:
    """Abre o seletor de pasta nativo numa thread própria (o Tk exige isso)."""
    resultado: list[str] = []

    def dialogo():
        import tkinter as tk
        from tkinter import filedialog

        raiz = tk.Tk()
        raiz.withdraw()
        raiz.attributes("-topmost", True)
        raiz.lift()
        raiz.focus_force()
        try:
            escolhida = filedialog.askdirectory(
                parent=raiz, initialdir=inicial, title="Onde salvar os downloads", mustexist=False
            )
            if escolhida:
                resultado.append(str(Path(escolhida)))
        finally:
            raiz.destroy()
            del raiz
            gc.collect()

    t = threading.Thread(target=dialogo, daemon=True)
    t.start()
    t.join()
    return resultado[0] if resultado else None


_dialogo_lock = threading.Lock()


def criar_app(porta: int) -> Flask:
    app = Flask(__name__, static_folder=None)
    hosts_validos = {f"127.0.0.1:{porta}", f"localhost:{porta}"}

    @app.before_request
    def proteger():
        # Bloqueia sites de fora tentando usar a API local (DNS rebinding / CSRF).
        if request.host not in hosts_validos:
            abort(403)
        if request.path.startswith("/api/") and request.headers.get(CABECALHO) != "1":
            abort(403)

    @app.after_request
    def sem_cache(resposta):
        resposta.headers["Cache-Control"] = "no-store"
        resposta.headers["X-Content-Type-Options"] = "nosniff"
        return resposta

    @app.errorhandler(downloader.ErroUsuario)
    def erro_usuario(erro):
        return jsonify(erro=str(erro)), 400

    # ------------------------------------------------------------------ página

    @app.get("/")
    def inicio():
        # O tema já vai no HTML para a página não piscar branca no modo escuro.
        html = (PASTA_WEB / "index.html").read_text(encoding="utf-8")
        html = html.replace('data-tema="sistema"', f'data-tema="{config.preferencias()["tema"]}"', 1)
        return html.replace("{{versao}}", config.VERSAO)

    @app.get("/<path:arquivo>")
    def estaticos(arquivo):
        return send_from_directory(PASTA_WEB, arquivo)

    # ------------------------------------------------------------------ API

    @app.get("/api/ping")
    def ping():
        pagina = request.args.get("p", "")[:40]
        if pagina:  # sem id = só checagem de "já está rodando?" de outra instância
            presenca.ping(pagina)
        return jsonify(ok=True, app="videoconvert", versao=config.VERSAO)

    @app.post("/api/tchau")
    def tchau():
        dados = request.get_json(silent=True) or {}
        presenca.tchau(str(dados.get("p", ""))[:40] or None)
        return jsonify(ok=True)

    @app.post("/api/analisar")
    def analisar():
        dados = request.get_json(silent=True) or {}
        return jsonify(downloader.analisar(dados.get("url", "")))

    @app.post("/api/baixar")
    def baixar():
        dados = request.get_json(silent=True) or {}
        dl = downloader.iniciar(
            dados.get("url", ""),
            dados.get("formato", ""),
            dados.get("qualidade"),
            dados.get("titulo", ""),
            dados.get("formato_id", ""),
        )
        return jsonify(id=dl.id)

    @app.post("/api/baixar-playlist")
    def baixar_playlist():
        dados = request.get_json(silent=True) or {}
        pl = downloader.iniciar_playlist(
            dados.get("titulo", ""),
            dados.get("itens"),
            dados.get("formato", ""),
            dados.get("qualidade"),
            dados.get("total", 0),
        )
        return jsonify(id=pl.id)

    @app.get("/api/downloads")
    def lista():
        ativos = downloader.ha_downloads_ativos()  # antes da lista: o último estado sempre chega à tela
        abertas = set(request.args.get("abertas", "").split(","))
        return jsonify(downloads=downloader.listar(abertas), ativos=ativos)

    @app.post("/api/repetir/<id_>")
    def repetir(id_):
        return jsonify(ok=downloader.repetir(id_))

    @app.post("/api/cancelar/<id_>")
    def cancelar(id_):
        return jsonify(ok=downloader.cancelar(id_))

    @app.post("/api/limpar")
    def limpar():
        downloader.limpar_concluidos()
        return jsonify(ok=True)

    @app.get("/api/config")
    def ver_config():
        return jsonify(pasta=config.pasta_destino(), versao=config.VERSAO, **config.preferencias())

    @app.post("/api/config")
    def mudar_config():
        dados = request.get_json(silent=True)
        if dados == {"restaurar": True}:
            config.restaurar_preferencias()
        elif not isinstance(dados, dict) or not config.definir_preferencias(dados):
            return jsonify(erro="Configuração inválida."), 400
        downloader.despachar()  # o limite de downloads simultâneos pode ter aumentado
        return ver_config()

    @app.post("/api/pasta")
    def trocar_pasta():
        if not _dialogo_lock.acquire(blocking=False):
            return jsonify(erro="O seletor de pasta já está aberto."), 409
        try:
            escolhida = _escolher_pasta(config.pasta_destino())
        finally:
            _dialogo_lock.release()
        if escolhida:
            if not config.pasta_gravavel(escolhida):
                return jsonify(erro=f"Sem permissão para salvar em {escolhida}. Escolha outra pasta."), 400
            config.definir_pasta_destino(escolhida)
        return jsonify(pasta=config.pasta_destino(), trocou=bool(escolhida))

    @app.post("/api/abrir")
    def abrir():
        dados = request.get_json(silent=True) or {}
        alvo = downloader.obter(str(dados.get("id") or ""))
        try:
            if isinstance(alvo, downloader.Download) and alvo.arquivo and Path(alvo.arquivo).exists():
                subprocess.Popen(["explorer", "/select,", str(Path(alvo.arquivo))])
            else:
                pasta = alvo.pasta if isinstance(alvo, downloader.Playlist) else Path(config.pasta_destino())
                pasta.mkdir(parents=True, exist_ok=True)
                os.startfile(pasta)  # type: ignore[attr-defined]
        except OSError:
            return jsonify(erro="Não deu para abrir a pasta. Confira se ela existe ou escolha outra."), 400
        return jsonify(ok=True)

    return app
