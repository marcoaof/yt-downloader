"""Video Convert — ponto de entrada.

    python app.py           abre como app (janela própria) e fecha junto com ela
    python app.py --site    só sobe o site local e abre no navegador padrão
    VideoConvert.exe        o mesmo que o modo app
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

import config

PORTA_PADRAO = 8765


def _preparar_saidas() -> None:
    """No .exe sem console, stdout/stderr não existem: manda tudo para um log."""
    if sys.stdout is None or sys.stderr is None:
        config.APP_DIR.mkdir(parents=True, exist_ok=True)
        arquivo = open(config.APP_DIR / "videoconvert.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or arquivo
        sys.stderr = sys.stderr or arquivo
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )
    logging.getLogger("waitress.queue").setLevel(logging.ERROR)


def _fechar_splash() -> None:
    """Fecha a tela de abertura do .exe (só existe no build com --splash)."""
    try:
        import pyi_splash  # type: ignore[import-not-found]

        pyi_splash.close()
    except Exception:
        pass


def _ja_rodando(porta: int) -> bool:
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{porta}/api/ping", headers={"X-VideoConvert": "1"})
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            return json.load(resp).get("app") == "videoconvert"
    except Exception:
        return False


_TRAVA = None  # handle do mutex: precisa viver enquanto o processo viver


def _primeira_instancia(porta: int) -> bool:
    """Mutex nomeado por porta: num duplo clique rápido no .exe, só um sobe o servidor."""
    global _TRAVA
    if os.name != "nt":
        return True
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = wintypes.HANDLE
    k32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    handle = k32.CreateMutexW(None, False, f"Local\\VideoConvert-{porta}")
    if not handle:
        return True  # não deu para saber; segue normalmente
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        k32.CloseHandle(handle)
        return False
    _TRAVA = handle
    return True


def _socket_exclusivo(porta: int) -> socket.socket | None:
    """Socket que nenhum outro programa consegue dividir (o Windows deixaria, com SO_REUSEADDR)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        s.bind(("127.0.0.1", porta))
        return s
    except OSError:
        s.close()
        return None


def _achar_navegador() -> str | None:
    """Edge (vem no Windows) ou Chrome/Brave, para abrir em modo janela de app."""
    bases = [os.environ.get(v) for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    relativos = [
        r"Microsoft\Edge\Application\msedge.exe",
        r"Google\Chrome\Application\chrome.exe",
        r"BraveSoftware\Brave-Browser\Application\brave.exe",
    ]
    for rel in relativos:
        for base in bases:
            if base and (Path(base) / rel).exists():
                return str(Path(base) / rel)
    return None


def _abrir_janela(url: str) -> subprocess.Popen | None:
    navegador = _achar_navegador()
    if navegador:
        perfil = config.APP_DIR / "janela"
        try:
            return subprocess.Popen(
                [
                    navegador,
                    f"--app={url}",
                    f"--user-data-dir={perfil}",
                    "--window-size=860,900",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--disable-features=Translate,msEdgeSidebarV2",
                ]
            )
        except OSError:
            logging.exception("não consegui abrir a janela do app")
    webbrowser.open(url)
    return None


def _vigiar(janela: subprocess.Popen | None) -> None:
    """Encerra o programa quando a janela fecha (esperando downloads em andamento).

    Vale o que vier primeiro: a página avisar que fechou ("tchau"), o processo do
    navegador terminar, ou a página ficar muito tempo sem dar sinal. O processo pode
    continuar vivo depois da janela fechar (Edge em segundo plano), por isso a
    presença é checada o tempo todo, e não só depois que ele termina.
    """
    from server import presenca

    aberta_em = time.time()
    processo_acabou = janela is None
    while True:
        time.sleep(2)
        if not processo_acabou and janela.poll() is not None:
            processo_acabou = True
            # Se durou pouco, o navegador só repassou a janela para outra instância dele.
            if time.time() - aberta_em > 8:
                presenca.tchau()
        if presenca.deve_encerrar():
            logging.info("janela fechada, encerrando")
            os._exit(0)


def main() -> None:
    parser = argparse.ArgumentParser(description="Baixe vídeos do YouTube em MP4 ou MP3.")
    parser.add_argument("--site", action="store_true", help="só servidor + navegador padrão (não fecha sozinho)")
    parser.add_argument("--porta", type=int, default=PORTA_PADRAO, help="porta do site local (padrão 8765)")
    parser.add_argument("--sem-navegador", action="store_true", help="não abre nenhuma janela")
    args = parser.parse_args()

    _preparar_saidas()

    porta = args.porta
    primeira = _primeira_instancia(porta)
    if not primeira:
        # Outra cópia acabou de abrir: espera ela ficar pronta e só mostra a janela dela.
        for _ in range(60):
            if _ja_rodando(porta):
                break
            time.sleep(0.5)
    if not primeira or _ja_rodando(porta):
        _fechar_splash()
        url = f"http://127.0.0.1:{porta}/"
        if not args.sem_navegador and _ja_rodando(porta):
            webbrowser.open(url) if args.site else _abrir_janela(url)
        return

    sock = _socket_exclusivo(porta) or _socket_exclusivo(0)  # porta ocupada por outro programa: qualquer uma
    porta = sock.getsockname()[1]
    url = f"http://127.0.0.1:{porta}/"

    from waitress import create_server

    from server import criar_app

    servidor = create_server(criar_app(porta), sockets=[sock], threads=8, ident="VideoConvert")
    _fechar_splash()

    if args.site:
        print(f"\n  {config.NOME_APP} rodando em {url}")
        print("  Deixe esta janela aberta enquanto usa. Para sair, feche-a ou aperte Ctrl+C.\n")
        if not args.sem_navegador:
            threading.Timer(0.6, webbrowser.open, args=(url,)).start()
    elif not args.sem_navegador:
        janela = _abrir_janela(url)
        threading.Thread(target=_vigiar, args=(janela,), daemon=True).start()

    try:
        servidor.run()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
