"""Núcleo de download: análise de links e fila de downloads com yt-dlp."""
from __future__ import annotations

import logging
import re
import shutil
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import yt_dlp
from yt_dlp.postprocessor import PostProcessor
from yt_dlp.utils import DownloadCancelled, DownloadError

import config

log = logging.getLogger("baixador")

ALTURAS = [4320, 2160, 1440, 1080, 720, 480, 360, 240, 144]
APELIDOS = {4320: "8K", 2160: "4K", 1440: "2K", 1080: "Full HD", 720: "HD"}
BITRATES_MP3 = [320, 256, 192, 128, 96]
MP3_PADRAO = 192

MAX_ITENS_PLAYLIST = 5000


class ErroUsuario(Exception):
    """Erro com mensagem pronta para mostrar na tela."""


# --------------------------------------------------------------------------- yt-dlp


class _Logger:
    def debug(self, msg):
        if not msg.startswith("[debug] "):
            log.debug(msg)

    def info(self, msg):
        log.info(msg)

    def warning(self, msg):
        log.warning(msg)

    def error(self, msg):
        log.error(msg)


def _opcoes_base() -> dict:
    opcoes = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": True,
        "logger": _Logger(),
        "windowsfilenames": True,
        "socket_timeout": 20,
        "retries": 5,
        "fragment_retries": 5,
        "concurrent_fragment_downloads": 4,
    }
    ffmpeg = config.caminho_ffmpeg()
    if ffmpeg:
        opcoes["ffmpeg_location"] = ffmpeg
    deno = config.caminho_deno()
    if deno:
        opcoes["js_runtimes"] = {"deno": {"path": deno}}
    return opcoes


MSG_SEM_PERMISSAO = "Sem permissão para salvar na pasta escolhida. Use \"trocar\" para escolher outra."

_TRADUCOES = [
    ("playlist does not exist", "Essa playlist não existe mais ou é particular."),
    ("playlist is private", "Essa playlist é particular. Só dá para baixar playlists públicas ou não listadas."),
    ("api page: http error 40", "Não encontrei essa playlist. Confira o link; playlists particulares não funcionam."),
    ("private video", "Esse vídeo é privado."),
    ("confirm your age", "Esse vídeo tem restrição de idade e o YouTube exige login para ele."),
    ("not a bot", "O YouTube pediu uma verificação anti-robô. Espere alguns minutos e tente de novo."),
    ("members-only", "Esse vídeo é exclusivo para membros do canal."),
    ("join this channel", "Esse vídeo é exclusivo para membros do canal."),
    ("premiere", "Esse vídeo é uma estreia que ainda não começou."),
    ("live event will begin", "Essa transmissão ainda não começou."),
    ("copyright", "Esse vídeo foi removido por direitos autorais."),
    ("requested format is not available", "Essa qualidade não está disponível para esse vídeo."),
    ("live stream recording", "A gravação dessa transmissão ao vivo não está disponível."),
    ("unavailable", "Vídeo indisponível. Ele pode ter sido removido ou bloqueado no seu país."),
    ("is not available", "Esse vídeo não está disponível."),
    ("unsupported url", "Esse link não é de um vídeo que dá para baixar."),
    ("is not a valid url", "Esse link não é válido. Copie o endereço completo do vídeo."),
    ("getaddrinfo failed", "Sem conexão com a internet."),
    ("unable to download api page", "Não deu para acessar o YouTube. Verifique sua internet."),
    ("unable to download webpage", "Não deu para acessar o YouTube. Verifique sua internet."),
    ("no space left", "Acabou o espaço em disco."),
    ("espaço suficiente", "Acabou o espaço em disco."),
    ("permission denied", MSG_SEM_PERMISSAO),
    ("acesso negado", MSG_SEM_PERMISSAO),
    ("winerror 5]", MSG_SEM_PERMISSAO),
]


def _mensagem_amigavel(erro: Exception) -> str:
    texto = str(erro)
    texto = re.sub(r"\x1b\[[0-9;]*m", "", texto)
    texto = re.sub(r"^ERROR:\s*", "", texto)
    texto = re.sub(r"^\[[^\]]+\]\s*[\w-]+:\s*", "", texto)
    minusculo = texto.lower()
    for chave, traducao in _TRADUCOES:
        if chave in minusculo:
            return traducao
    return texto.split("\n")[0][:300] or "Erro desconhecido."


def normalizar_link(url: str) -> str:
    url = (url or "").strip()
    if not url:
        raise ErroUsuario("Cole o link de um vídeo ou de uma playlist.")
    if not re.match(r"^https?://", url, re.I):
        if re.match(r"^(www\.|m\.|music\.)?(youtube\.com|youtu\.be)/", url, re.I):
            url = "https://" + url
        else:
            raise ErroUsuario("Isso não parece um link. Copie o endereço completo do vídeo.")
    return url


# --------------------------------------------------------------------------- análise


def _altura_rotulo(fmt: dict) -> int | None:
    """Qualidade no padrão do YouTube (1080, 720…), funciona também para vídeo vertical."""
    nota = fmt.get("format_note") or ""
    m = re.match(r"(\d{3,4})p", nota)
    if m:
        return int(m.group(1))
    w, h = fmt.get("width"), fmt.get("height")
    if w and h:
        return min(w, h)
    return h


def _tamanho(fmt: dict) -> int:
    return int(fmt.get("filesize") or fmt.get("filesize_approx") or 0)


def _preferencia_codec(fmt: dict) -> int:
    vcodec = (fmt.get("vcodec") or "").lower()
    if vcodec.startswith(("avc", "h264")):
        return 0
    if vcodec.startswith("vp9") or vcodec.startswith("vp09"):
        return 1
    return 2


def _formatar_bytes(n: float) -> str:
    if not n:
        return ""
    for unidade in ("B", "KB", "MB", "GB"):
        if n < 1024 or unidade == "GB":
            casas = 0 if unidade in ("B", "KB") or n >= 100 else 1
            return f"{n:.{casas}f} {unidade}".replace(".", ",")
        n /= 1024
    return ""


def _formatar_duracao(segundos: float | None) -> str:
    if not segundos:
        return ""
    segundos = int(segundos)
    h, resto = divmod(segundos, 3600)
    m, s = divmod(resto, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _opcoes_video(formats: list[dict]) -> list[dict]:
    audios = [f for f in formats if f.get("vcodec") == "none" and f.get("acodec") not in (None, "none")]
    audios_m4a = [f for f in audios if f.get("ext") == "m4a" and "drc" not in str(f.get("format_id"))]
    melhor_audio = max(audios_m4a or audios, key=lambda f: f.get("abr") or 0, default=None)
    tamanho_audio = _tamanho(melhor_audio) if melhor_audio else 0

    por_altura: dict[int, list[dict]] = {}
    for f in formats:
        if f.get("vcodec") in (None, "none"):
            continue
        altura = _altura_rotulo(f)
        if not altura:
            continue
        # Encaixa resoluções fora do padrão (ex.: 1920x800) no degrau logo abaixo.
        degrau = next((a for a in ALTURAS if altura >= a), None)
        if degrau:
            por_altura.setdefault(degrau, []).append(f)

    opcoes = []
    for altura in ALTURAS:
        candidatos = por_altura.get(altura)
        if not candidatos:
            continue
        escolhido = min(
            candidatos,
            key=lambda f: (_preferencia_codec(f), f.get("protocol") != "https", -(f.get("tbr") or 0)),
        )
        fps = max((f.get("fps") or 0) for f in candidatos)
        tamanho = _tamanho(escolhido)
        if tamanho and escolhido.get("acodec") in (None, "none"):
            tamanho += tamanho_audio
        opcoes.append(
            {
                "valor": altura,
                "formato_id": str(escolhido.get("format_id") or ""),
                "rotulo": f"{altura}p",
                "apelido": APELIDOS.get(altura, ""),
                "fps": int(fps) if fps and fps > 30 else None,
                "tamanho": _formatar_bytes(tamanho),
                "codec": "H.264" if _preferencia_codec(escolhido) == 0 else ("VP9" if _preferencia_codec(escolhido) == 1 else "AV1"),
            }
        )
    return opcoes


def _opcoes_audio(duracao: float | None) -> list[dict]:
    return [
        {
            "valor": kbps,
            "rotulo": f"{kbps} kbps",
            "tamanho": _formatar_bytes(duracao * kbps * 1000 / 8) if duracao else "",
            "recomendado": kbps == MP3_PADRAO,
        }
        for kbps in BITRATES_MP3
    ]


def _extrair(url: str) -> dict:
    with yt_dlp.YoutubeDL(_opcoes_base() | {"skip_download": True, "extract_flat": "in_playlist"}) as ydl:
        info = ydl.extract_info(url, download=False)
    if not info:
        raise ErroUsuario("Não encontrei nenhum vídeo nesse link.")
    if info.get("_type") in ("playlist", "multi_video"):
        return info
    if info.get("is_live") or info.get("live_status") == "is_upcoming":
        raise ErroUsuario("Transmissões ao vivo não podem ser baixadas enquanto estão no ar.")
    return info


def _playlist_do_link(url: str) -> str | None:
    """Link da playlist quando o vídeo foi copiado de dentro de uma (watch?v=...&list=...)."""
    lista = (parse_qs(urlparse(url).query).get("list") or [""])[0]
    # RD = mix gerado na hora (não tem fim); WL e LL = listas particulares, exigem login.
    if not re.fullmatch(r"[\w-]{10,}", lista) or lista.startswith("RD"):
        return None
    return f"https://www.youtube.com/playlist?list={lista}"


def _resumo_playlist(url: str, info: dict) -> dict:
    entradas = [e for e in info.get("entries") or [] if e]
    if any(e.get("_type") == "playlist" or e.get("ie_key") == "YoutubeTab" for e in entradas):
        raise ErroUsuario("Esse link é de um canal. Abra uma playlist, ou a aba Vídeos do canal, e copie o link dela.")

    itens = []
    for posicao, e in enumerate(entradas[:MAX_ITENS_PLAYLIST], 1):
        titulo = e.get("title")
        duracao = e.get("duration")
        if titulo in (None, "", "[Private video]", "[Deleted video]"):  # privado ou apagado vem sem título
            titulo, fora_do_ar = "Vídeo privado ou removido", True
        else:
            fora_do_ar = e.get("live_status") in ("is_live", "is_upcoming")
        itens.append(
            {
                "posicao": posicao,
                "url": e.get("url") or e.get("webpage_url") or "",
                "titulo": titulo,
                "duracao": _formatar_duracao(duracao),
                "segundos": int(duracao or 0),
                "disponivel": bool(e.get("url") or e.get("webpage_url")) and not fora_do_ar,
            }
        )
    if not any(i["disponivel"] for i in itens):
        raise ErroUsuario("Essa playlist está vazia ou não tem nenhum vídeo público.")

    miniaturas = info.get("thumbnails") or entradas[0].get("thumbnails") or []
    return {
        "tipo": "playlist",
        "url": url,
        "titulo": info.get("title") or "Playlist",
        "canal": info.get("channel") or info.get("uploader") or "",
        "duracao": _formatar_duracao(sum(i["segundos"] for i in itens)),
        "miniatura": miniaturas[-1].get("url") if miniaturas else None,
        "itens": itens,
        # Sem abrir vídeo por vídeo não dá para saber o que cada um tem: a escolha é um teto.
        "video": [
            {"valor": a, "rotulo": "Máxima" if a == ALTURAS[0] else f"{a}p", "apelido": APELIDOS.get(a, "") if a != ALTURAS[0] else "",
             "fps": None, "tamanho": "", "codec": "", "formato_id": ""}
            for a in ALTURAS
        ],
        "audio": _opcoes_audio(None),
    }


def analisar(url: str) -> dict:
    url = normalizar_link(url)
    try:
        info = _extrair(url)
    except DownloadError as erro:
        raise ErroUsuario(_mensagem_amigavel(erro)) from erro
    if info.get("_type") in ("playlist", "multi_video"):
        return _resumo_playlist(url, info)

    formats = info.get("formats") or []
    duracao = info.get("duration")
    opcoes_video = _opcoes_video(formats)
    if not opcoes_video and not any(f.get("acodec") not in (None, "none") for f in formats):
        raise ErroUsuario("Esse vídeo não tem nenhum formato disponível para baixar.")

    return {
        "tipo": "video",
        "url": url,
        "playlist_url": _playlist_do_link(url),
        "id": info.get("id"),
        "titulo": info.get("title") or "Sem título",
        "canal": info.get("channel") or info.get("uploader") or "",
        "duracao": _formatar_duracao(duracao),
        "miniatura": info.get("thumbnail"),
        "video": opcoes_video,
        "audio": _opcoes_audio(duracao),
    }


# --------------------------------------------------------------------------- downloads

ETAPAS_POS = {
    "Merger": "juntando vídeo e áudio",
    "ExtractAudio": "convertendo para MP3",
    "Metadata": "gravando título e artista",
    "EmbedThumbnail": "colocando a capa",
    "MoveFiles": "finalizando",
}


@dataclass
class Playlist:
    titulo: str
    formato: str
    qualidade: int
    pasta: Path
    casas: int  # dígitos da numeração: 01, 001...
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    criado: float = field(default_factory=time.time)
    itens: list[Download] = field(default_factory=list, repr=False)

    @property
    def ativo(self) -> bool:
        return any(d.ativo for d in self.itens)

    def resumo(self, com_itens: bool) -> dict:
        contagem = {e: sum(d.estado == e for d in self.itens) for e in ("pronto", "erro", "cancelado")}
        andando = [d for d in self.itens if d.estado in ("baixando", "processando")]
        feitos = sum(contagem.values())
        parcial = sum((d.progresso or 0) / 100 for d in andando)
        if self.ativo:
            estado = "baixando" if andando or feitos else "na fila"
        elif contagem["erro"]:
            estado = "erro"
        elif contagem["cancelado"]:
            estado = "cancelado"
        else:
            estado = "pronto"
        return {
            "tipo": "playlist",
            "id": self.id,
            "titulo": self.titulo,
            "formato": self.formato,
            "qualidade": _rotulo_qualidade(self.formato, self.qualidade, teto=True),
            "estado": estado,
            "progresso": round(min(100 * (feitos + parcial) / max(len(self.itens), 1), 100), 1),
            "total": len(self.itens),
            "prontos": contagem["pronto"],
            "erros": contagem["erro"],
            "cancelados": contagem["cancelado"],
            "pulados": sum(d.pulado for d in self.itens),
            "pasta": self.pasta.name,
            "agora": [{"titulo": d.titulo, "etapa": d.etapa, "velocidade": d.velocidade} for d in andando],
            "itens": [d.resumo() for d in self.itens] if com_itens else None,
        }


def _rotulo_qualidade(formato: str, qualidade: int, teto: bool = False) -> str:
    if formato == "mp3":
        return f"{qualidade} kbps"
    if teto:
        return "qualidade máxima" if qualidade == ALTURAS[0] else f"até {qualidade}p"
    return f"{qualidade}p"


@dataclass
class Download:
    url: str
    formato: str  # "mp4" | "mp3"
    qualidade: int
    titulo: str
    formato_id: str = ""  # formato exato escolhido na análise (só MP4)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    estado: str = "na fila"  # na fila | baixando | processando | pronto | erro | cancelado
    etapa: str = "aguardando a vez"
    progresso: float | None = 0.0
    velocidade: str = ""
    restante: str = ""
    tamanho: str = ""
    arquivo: str | None = None
    erro: str | None = None
    pulado: bool = False  # já existia na pasta da playlist
    criado: float = field(default_factory=time.time)
    playlist: Playlist | None = field(default=None, repr=False)
    posicao: int = 0  # lugar na playlist
    _cancelar: threading.Event = field(default_factory=threading.Event, repr=False)
    _partes: list = field(default_factory=list, repr=False)  # [(format_id, bytes)] de cada arquivo baixado

    @property
    def ativo(self) -> bool:
        return self.estado in ("na fila", "baixando", "processando")

    def resumo(self) -> dict:
        return {
            "tipo": "video",
            "id": self.id,
            "titulo": self.titulo,
            "posicao": self.posicao,
            "pulado": self.pulado,
            "formato": self.formato,
            "qualidade": _rotulo_qualidade(self.formato, self.qualidade),
            "estado": self.estado,
            "etapa": self.etapa,
            "progresso": None if self.progresso is None else round(self.progresso, 1),
            "velocidade": self.velocidade,
            "restante": self.restante,
            "tamanho": self.tamanho,
            "arquivo": Path(self.arquivo).name if self.arquivo else None,
            "erro": self.erro,
        }


_lock = threading.Lock()  # protege tudo abaixo
_downloads: dict[str, Download] = {}  # inclui os itens das playlists
_playlists: dict[str, Playlist] = {}
_fila: deque[Download] = deque()
_rodando = 0
_nomes_reservados: set[str] = set()  # arquivos finais de downloads em andamento


def listar(abertas: set[str] = frozenset()) -> list[dict]:
    """Downloads avulsos e playlists, do mais novo ao mais antigo. Os itens de uma
    playlist só vão junto se ela estiver aberta na tela (podem ser milhares)."""
    with _lock:
        entradas = [d for d in _downloads.values() if d.playlist is None] + list(_playlists.values())
    entradas.sort(key=lambda e: e.criado, reverse=True)
    return [e.resumo(e.id in abertas) if isinstance(e, Playlist) else e.resumo() for e in entradas]


def obter(id_: str) -> Download | Playlist | None:
    with _lock:
        return _downloads.get(id_) or _playlists.get(id_)


def ha_downloads_ativos() -> bool:
    with _lock:
        return any(d.ativo for d in _downloads.values())


def _validar_escolha(formato: str, qualidade) -> int:
    if formato not in ("mp4", "mp3"):
        raise ErroUsuario("Escolha MP4 ou MP3.")
    try:
        qualidade = int(qualidade)
    except (TypeError, ValueError):
        raise ErroUsuario("Escolha uma qualidade.") from None
    if formato == "mp4" and qualidade not in ALTURAS:
        raise ErroUsuario("Qualidade de vídeo inválida.")
    if formato == "mp3" and qualidade not in BITRATES_MP3:
        raise ErroUsuario("Qualidade de áudio inválida.")
    return qualidade


def iniciar(url: str, formato: str, qualidade: int, titulo: str = "", formato_id: str = "") -> Download:
    url = normalizar_link(url)
    qualidade = _validar_escolha(formato, qualidade)
    formato_id = str(formato_id or "")
    if formato != "mp4" or not re.fullmatch(r"[\w-]{1,40}", formato_id):
        formato_id = ""
    dl = Download(url=url, formato=formato, qualidade=qualidade, titulo=str(titulo or "").strip()[:200], formato_id=formato_id)
    with _lock:
        _downloads[dl.id] = dl
        _fila.append(dl)
    despachar()
    return dl


def iniciar_playlist(titulo: str, itens: list, formato: str, qualidade: int, total: int = 0) -> Playlist:
    """Põe na fila os vídeos escolhidos. Cada playlist ganha uma pasta própria, com o
    formato no nome, para versões diferentes da mesma playlist não se misturarem."""
    qualidade = _validar_escolha(formato, qualidade)
    if not isinstance(itens, list) or not itens or not all(isinstance(i, dict) for i in itens):
        raise ErroUsuario("Marque pelo menos um vídeo da playlist.")
    itens = itens[:MAX_ITENS_PLAYLIST]
    titulo = str(titulo or "Playlist").strip()[:200]
    medida = f"MP3 {qualidade}" if formato == "mp3" else "MP4 máxima" if qualidade == ALTURAS[0] else f"MP4 {qualidade}p"
    pasta = Path(config.pasta_destino()) / f"{_nome_seguro(titulo, 60)} ({medida})"

    try:
        posicoes = [int(i.get("posicao") or n) for n, i in enumerate(itens, 1)]
        maior = max(int(total or 0), *posicoes)
    except (TypeError, ValueError):
        raise ErroUsuario("A lista de vídeos veio incompleta. Analise o link de novo.") from None
    pl = Playlist(titulo=titulo, formato=formato, qualidade=qualidade, pasta=pasta, casas=max(2, len(str(maior))))
    pl.itens = [
        Download(
            url=normalizar_link(str(i.get("url") or "")),
            formato=formato,
            qualidade=qualidade,
            titulo=str(i.get("titulo") or "").strip()[:200],
            playlist=pl,
            posicao=posicao,
        )
        for posicao, i in zip(posicoes, itens)
    ]
    with _lock:
        _playlists[pl.id] = pl
        for dl in pl.itens:
            _downloads[dl.id] = dl
            _fila.append(dl)
    despachar()
    return pl


def despachar() -> None:
    """Tira downloads da fila enquanto houver vaga (o limite vem das configurações)."""
    global _rodando
    limite = config.preferencias()["simultaneos"]
    with _lock:
        while _fila and _rodando < limite:
            dl = _fila.popleft()
            if dl.estado != "na fila":
                continue
            dl.estado, dl.etapa, dl.progresso = "baixando", "consultando o YouTube", None
            _rodando += 1
            threading.Thread(target=_trabalhar, args=(dl,), daemon=True, name=f"dl-{dl.id}").start()


def _trabalhar(dl: Download) -> None:
    global _rodando
    try:
        _executar(dl)
    finally:
        with _lock:
            _rodando -= 1
        despachar()


def _alvos(id_: str) -> list[Download]:
    """Um download avulso, um item de playlist ou todos os itens de uma playlist."""
    alvo = obter(id_)
    return alvo.itens if isinstance(alvo, Playlist) else [alvo] if alvo else []


def cancelar(id_: str) -> bool:
    alvos = _alvos(id_)
    mudou = False
    with _lock:
        for dl in alvos:
            if dl.estado == "na fila":
                dl.estado, dl.etapa, dl.progresso = "cancelado", "cancelado", None
                mudou = True
            elif dl.ativo:
                dl._cancelar.set()
                dl.etapa = "cancelando"
                mudou = True
    return mudou


def repetir(id_: str) -> bool:
    """Volta para a fila o que falhou ou foi cancelado."""
    alvos = _alvos(id_)
    mudou = False
    with _lock:
        for dl in alvos:
            if dl.estado in ("erro", "cancelado"):
                dl._cancelar = threading.Event()
                dl._partes = []
                dl.estado, dl.etapa, dl.progresso, dl.erro, dl.tamanho = "na fila", "aguardando a vez", 0.0, None, ""
                _fila.append(dl)
                mudou = True
    despachar()
    return mudou


def limpar_concluidos() -> None:
    with _lock:
        for pl in [p for p in _playlists.values() if not p.ativo]:
            del _playlists[pl.id]
            for dl in pl.itens:
                _downloads.pop(dl.id, None)
        for dl in [d for d in _downloads.values() if d.playlist is None and not d.ativo]:
            del _downloads[dl.id]


def _formatar_tempo(segundos) -> str:
    if segundos is None:
        return ""
    return _formatar_duracao(segundos) if segundos >= 1 else "0:01"


def _gancho_progresso(dl: Download):
    def gancho(d: dict):
        if dl._cancelar.is_set():
            raise DownloadCancelled("cancelado pelo usuário")

        info = d.get("info_dict") or {}
        if d["status"] == "downloading":
            feito = d.get("downloaded_bytes") or 0
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            partes = dl._partes
            dl.estado = "baixando"
            dl.etapa = "baixando vídeo" if info.get("vcodec") not in (None, "none") else "baixando áudio"

            if len(partes) > 1:
                indice = next((i for i, (fid, _) in enumerate(partes) if fid == info.get("format_id")), 0)
                tamanhos = [t for _, t in partes]
                tamanhos[indice] = total or tamanhos[indice]
                dl.etapa += f" ({indice + 1} de {len(partes)})"
                if all(tamanhos):
                    dl.progresso = 100 * (sum(tamanhos[:indice]) + feito) / sum(tamanhos)
                    dl.tamanho = _formatar_bytes(sum(tamanhos))
                elif total:
                    dl.progresso = 100 * (indice + feito / total) / len(partes)
            elif total:
                dl.progresso = 100 * feito / total
                dl.tamanho = _formatar_bytes(total)
            else:
                dl.progresso = None

            if dl.progresso is not None:
                dl.progresso = min(dl.progresso, 99.9)
            velocidade = d.get("speed")
            dl.velocidade = f"{_formatar_bytes(velocidade)}/s" if velocidade else ""
            dl.restante = _formatar_tempo(d.get("eta"))
        elif d["status"] == "finished":
            dl.velocidade = dl.restante = ""

    return gancho


class _Planejador(PostProcessor):
    """Roda depois da escolha de formatos e antes do download: anota as partes
    (vídeo + áudio) para a barra mostrar o progresso total, não só da parte atual."""

    def __init__(self, dl: Download):
        super().__init__()
        self.dl = dl

    def run(self, info):
        if info.get("is_live"):  # baixaria sem fim
            raise ErroUsuario("Transmissões ao vivo não podem ser baixadas enquanto estão no ar.")
        partes = info.get("requested_formats") or [info]
        self.dl._partes = [(f.get("format_id"), _tamanho(f)) for f in partes]
        return [], info


def _gancho_pos(dl: Download):
    def gancho(d: dict):
        if dl._cancelar.is_set():
            raise DownloadCancelled("cancelado pelo usuário")
        if d.get("status") == "started" and d.get("postprocessor") in ETAPAS_POS:
            dl.estado = "processando"
            dl.etapa = ETAPAS_POS[d["postprocessor"]]
            dl.progresso = 100.0
            dl.velocidade = dl.restante = ""

    return gancho


_RESERVADOS_WINDOWS = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def _nome_seguro(titulo: str, limite: int = 150) -> str:
    nome = yt_dlp.utils.sanitize_filename(titulo or "", restricted=False)
    nome = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", nome)
    nome = nome.strip(" .")[:limite].strip(" .")
    if nome.split(".")[0].upper() in _RESERVADOS_WINDOWS:
        nome = "_" + nome
    return nome or "video"


def _reservar_nome(pasta: Path, base: str, ext: str) -> Path:
    """Escolhe um nome que não existe na pasta nem está sendo usado por outro download.
    Vídeos diferentes com o mesmo título viram "Título.mp3", "Título (2).mp3"..."""
    with _lock:
        n = 1
        while True:
            caminho = pasta / (f"{base}.{ext}" if n == 1 else f"{base} ({n}).{ext}")
            chave = str(caminho).lower()
            if chave not in _nomes_reservados and not caminho.exists():
                _nomes_reservados.add(chave)
                return caminho
            n += 1


def _liberar_nome(caminho: Path | None) -> None:
    if caminho is not None:
        with _lock:
            _nomes_reservados.discard(str(caminho).lower())


def _opcoes_download(dl: Download, pasta: Path, temp: Path, destino: Path | None) -> dict:
    opcoes = _opcoes_base()
    if destino is not None:
        modelo = destino.stem.replace("%", "%%") + ".%(ext)s"
    elif dl.formato == "mp4":
        modelo = f"%(title).150B ({dl.qualidade}p).%(ext)s"
    else:
        modelo = "%(title).150B.%(ext)s"
    opcoes.update(
        {
            "paths": {"home": str(pasta), "temp": str(temp)},
            "outtmpl": {"default": modelo},
            "progress_hooks": [_gancho_progresso(dl)],
            "postprocessor_hooks": [_gancho_pos(dl)],
        }
    )
    if dl.formato == "mp4":
        # Usa exatamente o formato analisado (o tamanho mostrado bate); se ele sumir,
        # cai para a melhor resolução até a escolhida, preferindo H.264 + AAC.
        formato = "bv*+ba/b"
        if dl.formato_id:
            formato = f"{dl.formato_id}+ba/{dl.formato_id}/{formato}"
        opcoes.update(
            {
                "format": formato,
                "format_sort": [f"res:{dl.qualidade}", "vcodec:h264", "acodec:aac", "proto:https"],
                "merge_output_format": "mp4",
                "postprocessors": [{"key": "FFmpegVideoRemuxer", "preferedformat": "mp4"}],
            }
        )
    else:
        com_capa = config.preferencias()["capa_mp3"]
        opcoes.update(
            {
                "format": "ba/b",
                "format_sort": ["acodec:aac", "proto:https"],
                "writethumbnail": com_capa,
                "postprocessors": [
                    {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": str(dl.qualidade)},
                    {"key": "FFmpegMetadata", "add_metadata": True},
                    *([{"key": "EmbedThumbnail"}] if com_capa else []),
                ],
            }
        )
    return opcoes


def _caminho_final(info: dict) -> str | None:
    for item in info.get("requested_downloads") or []:
        if item.get("filepath"):
            return item["filepath"]
    return info.get("filepath") or info.get("_filename")


def _nome_base(dl: Download, pasta: Path, temp: Path) -> str:
    # O Windows recusa caminhos com mais de 260 caracteres: títulos longos são cortados
    # contando a pasta final, a temporária e as extensões que o yt-dlp acrescenta.
    limite = max(40, min(150, 215 - max(len(str(pasta)), len(str(temp)))))
    nome = _nome_seguro(dl.titulo, limite)
    if dl.playlist is None:
        return f"{nome} ({dl.qualidade}p)" if dl.formato == "mp4" else nome
    if config.preferencias()["numerar_playlist"]:
        return f"{dl.posicao:0{dl.playlist.casas}d} - {nome}"
    return nome


def _ja_baixado(dl: Download, pasta: Path, base: str) -> Path | None:
    """Arquivo que este vídeo já tem na pasta da playlist, mesmo que a posição tenha mudado."""
    if dl.playlist is None or not config.preferencias()["pular_existentes"]:
        return None
    conhecidos = config.arquivos_da_playlist(pasta)
    if dl.url in conhecidos and (pasta / conhecidos[dl.url]).exists():
        return pasta / conhecidos[dl.url]
    # Sem registro (config apagada, pasta copiada): vale o nome, se não for de outro vídeo.
    caminho = pasta / f"{base}.{dl.formato}"
    with _lock:
        em_uso = str(caminho).lower() in _nomes_reservados
    if caminho.exists() and not em_uso and caminho.name not in conhecidos.values():
        return caminho
    return None


def _executar(dl: Download) -> None:
    raiz = Path(config.pasta_destino())
    pasta = dl.playlist.pasta if dl.playlist else raiz
    temp = raiz / ".baixando" / uuid.uuid4().hex[:10]  # cada tentativa tem sua pasta temporária
    destino = None
    try:
        try:
            temp.mkdir(parents=True, exist_ok=True)
            pasta.mkdir(parents=True, exist_ok=True)
        except PermissionError:
            raise ErroUsuario(MSG_SEM_PERMISSAO) from None
        if dl.titulo:
            base = _nome_base(dl, pasta, temp)
            existente = _ja_baixado(dl, pasta, base)
            if existente:
                dl.arquivo, dl.pulado = str(existente), True
                dl.tamanho = _formatar_bytes(existente.stat().st_size)
                dl.estado, dl.etapa, dl.progresso = "pronto", "já existia", 100.0
                return
            destino = _reservar_nome(pasta, base, dl.formato)
        # Extrai de novo aqui: os links dos arquivos dependem dos cookies da mesma sessão.
        with yt_dlp.YoutubeDL(_opcoes_download(dl, pasta, temp, destino)) as ydl:
            ydl.add_post_processor(_Planejador(dl), when="before_dl")
            info = ydl.extract_info(dl.url, download=True)
        if dl._cancelar.is_set():
            raise DownloadCancelled("cancelado pelo usuário")
        dl.arquivo = _caminho_final(info or {})
        if not dl.arquivo or not Path(dl.arquivo).exists():
            raise ErroUsuario("O YouTube não entregou o arquivo. Tente de novo.")
        dl.tamanho = _formatar_bytes(Path(dl.arquivo).stat().st_size)
        if dl.playlist:
            try:
                config.lembrar_arquivo(pasta, dl.url, Path(dl.arquivo).name)
            except OSError:
                log.warning("não deu para gravar o histórico", exc_info=True)
        dl.estado, dl.etapa, dl.progresso = "pronto", "pronto", 100.0
    except DownloadCancelled:
        dl.estado, dl.etapa, dl.progresso = "cancelado", "cancelado", None
    except Exception as erro:  # noqa: BLE001 — qualquer falha vira mensagem na tela
        if dl._cancelar.is_set():
            dl.estado, dl.etapa, dl.progresso = "cancelado", "cancelado", None
        else:
            if not isinstance(erro, (DownloadError, ErroUsuario)):
                log.exception("falha no download %s", dl.id)
            dl.erro = _mensagem_amigavel(erro)
            dl.estado, dl.etapa = "erro", "erro"
    finally:
        _liberar_nome(destino)
        shutil.rmtree(temp, ignore_errors=True)  # sobras de download cancelado ou com erro
        for sobra in [temp.parent, pasta] if dl.playlist else [temp.parent]:
            try:
                sobra.rmdir()  # só apaga se estiver vazia
            except OSError:
                pass
