"""Configuração persistente e caminhos do aplicativo."""
from __future__ import annotations

import json
import os
import shutil
import sys
import threading
import uuid
from pathlib import Path

NOME_APP = "Video Convert"
VERSAO = "2.0"

APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "VideoConvert"
ARQUIVO_CONFIG = APP_DIR / "config.json"
# Nome antigo do app: a configuração de lá é aproveitada na primeira vez.
CONFIG_ANTIGA = APP_DIR.parent / "YTBaixador" / "config.json"

# Qual vídeo gerou cada arquivo das playlists: {pasta: {link: nome do arquivo}}
ARQUIVO_HISTORICO = APP_DIR / "historico.json"

# Preferências da janela de configurações: valor padrão e valores aceitos.
PREFERENCIAS = {
    "tema": ("sistema", ("sistema", "claro", "escuro")),
    "formato": ("mp4", ("mp4", "mp3")),
    "qualidade_mp4": (1080, (4320, 2160, 1440, 1080, 720, 480, 360, 240, 144)),
    "qualidade_mp3": (192, (320, 256, 192, 128, 96)),
    "simultaneos": (2, (1, 2, 3, 4)),
    "capa_mp3": (True, (True, False)),
    "numerar_playlist": (True, (True, False)),
    "pular_existentes": (True, (True, False)),
}

_lock = threading.Lock()


def pasta_recursos() -> Path:
    """Onde estão web/ e bin/ (dentro do .exe ou ao lado do código)."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parent


def caminho_ffmpeg() -> str | None:
    embutido = pasta_recursos() / "bin" / "ffmpeg.exe"
    if embutido.exists():
        return str(embutido)
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return shutil.which("ffmpeg")


def caminho_deno() -> str | None:
    embutido = pasta_recursos() / "bin" / "deno.exe"
    if embutido.exists():
        return str(embutido)
    try:
        import deno

        return deno.find_deno_bin()
    except Exception:
        return shutil.which("deno")


def _pasta_downloads_windows() -> str | None:
    """Pasta Downloads real do usuário (respeita redirecionamento p/ OneDrive)."""
    if os.name != "nt":
        return None
    try:
        import ctypes

        guid = uuid.UUID("374DE290-123F-4565-9164-39C4925E467B")  # FOLDERID_Downloads
        buf = (ctypes.c_byte * 16).from_buffer_copy(guid.bytes_le)
        ptr = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(buf), 0, None, ctypes.byref(ptr)) != 0:
            return None
        caminho = ptr.value
        ctypes.windll.ole32.CoTaskMemFree(ptr)
        return caminho
    except Exception:
        return None


def pasta_padrao() -> str:
    base = _pasta_downloads_windows() or str(Path.home() / "Downloads")
    return str(Path(base) / NOME_APP)


def _ler() -> dict:
    for arquivo in (ARQUIVO_CONFIG, CONFIG_ANTIGA):
        try:
            return json.loads(arquivo.read_text(encoding="utf-8"))
        except Exception:
            continue
    return {}


def _gravar(dados: dict) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    ARQUIVO_CONFIG.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")


def pasta_gravavel(pasta: str) -> bool:
    """Testa de verdade se dá para criar arquivos na pasta (cria a pasta se faltar)."""
    try:
        caminho = Path(pasta)
        caminho.mkdir(parents=True, exist_ok=True)
        teste = caminho / f".videoconvert-teste-{uuid.uuid4().hex[:8]}"
        teste.write_bytes(b"")
        teste.unlink()
        return True
    except OSError:
        return False


def _valido(chave: str, valor) -> bool:
    padrao, aceitos = PREFERENCIAS[chave]
    return type(valor) is type(padrao) and valor in aceitos  # type(): True não pode passar por 1


def preferencias() -> dict:
    with _lock:
        dados = _ler()
    return {
        chave: dados[chave] if chave in dados and _valido(chave, dados[chave]) else padrao
        for chave, (padrao, _) in PREFERENCIAS.items()
    }


def definir_preferencias(novas: dict) -> bool:
    """Grava só as chaves conhecidas; devolve False (sem gravar nada) se algum valor for inválido."""
    if not all(chave in PREFERENCIAS and _valido(chave, valor) for chave, valor in novas.items()):
        return False
    with _lock:
        dados = _ler()
        dados.update(novas)
        _gravar(dados)
    return True


def restaurar_preferencias() -> None:
    """Volta tudo ao padrão, menos a pasta de destino."""
    definir_preferencias({chave: padrao for chave, (padrao, _) in PREFERENCIAS.items()})


def _ler_historico() -> dict:
    try:
        dados = json.loads(ARQUIVO_HISTORICO.read_text(encoding="utf-8"))
        return dados if isinstance(dados, dict) else {}
    except (OSError, ValueError):
        return {}


def arquivos_da_playlist(pasta: Path) -> dict[str, str]:
    with _lock:
        return _ler_historico().get(str(pasta).lower(), {})


def lembrar_arquivo(pasta: Path, url: str, nome: str) -> None:
    with _lock:
        dados = _ler_historico()
        dados.setdefault(str(pasta).lower(), {})[url] = nome
        APP_DIR.mkdir(parents=True, exist_ok=True)
        novo = ARQUIVO_HISTORICO.with_suffix(".tmp")
        novo.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
        os.replace(novo, ARQUIVO_HISTORICO)  # troca de uma vez: nunca fica pela metade


def pasta_destino() -> str:
    with _lock:
        return _ler().get("pasta") or pasta_padrao()


def definir_pasta_destino(pasta: str) -> None:
    with _lock:
        dados = _ler()
        dados["pasta"] = pasta
        _gravar(dados)
