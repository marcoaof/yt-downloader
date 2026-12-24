"""Gera web/favicon.ico e assets/icone.ico: um botão Win95 com uma seta de download.

Sem dependências: monta os PNGs na mão (zlib) e empacota num .ico.
Uso: python tools/gerar_icone.py
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

DESENHO = [
    "WWWWWWWWWWWWWWWK",
    "WGGGGGGGGGGGGGDK",
    "WGGGGGNNNGGGGGDK",
    "WGGGGGNNNGGGGGDK",
    "WGGGGGNNNGGGGGDK",
    "WGGGGGNNNGGGGGDK",
    "WGGNNNNNNNNNGGDK",
    "WGGGNNNNNNNGGGDK",
    "WGGGGNNNNNGGGGDK",
    "WGGGGGNNNGGGGGDK",
    "WGGGGGGNGGGGGGDK",
    "WGGGGGGGGGGGGGDK",
    "WGGNNNNNNNNNGGDK",
    "WGGGGGGGGGGGGGDK",
    "WDDDDDDDDDDDDDDK",
    "KKKKKKKKKKKKKKKK",
]

CORES = {
    "W": (255, 255, 255, 255),
    "G": (192, 192, 192, 255),
    "D": (128, 128, 128, 255),
    "K": (0, 0, 0, 255),
    "N": (0, 0, 128, 255),
    ".": (0, 0, 0, 0),
}


def _png(escala: int) -> bytes:
    lado = 16 * escala
    linhas = bytearray()
    for y in range(lado):
        linhas.append(0)  # filtro "none"
        linha = DESENHO[y // escala]
        for x in range(lado):
            linhas.extend(CORES[linha[x // escala]])

    def bloco(tipo: bytes, dados: bytes) -> bytes:
        return struct.pack(">I", len(dados)) + tipo + dados + struct.pack(">I", zlib.crc32(tipo + dados) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", lado, lado, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + bloco(b"IHDR", ihdr) + bloco(b"IDAT", zlib.compress(bytes(linhas), 9)) + bloco(b"IEND", b"")


def _ico(escalas: list[int]) -> bytes:
    imagens = [(16 * e, _png(e)) for e in escalas]
    cabecalho = struct.pack("<HHH", 0, 1, len(imagens))
    deslocamento = 6 + 16 * len(imagens)
    diretorio, dados = b"", b""
    for lado, png in imagens:
        medida = 0 if lado >= 256 else lado
        diretorio += struct.pack("<BBBBHHII", medida, medida, 0, 0, 1, 32, len(png), deslocamento + len(dados))
        dados += png
    return cabecalho + diretorio + dados


def main() -> None:
    (RAIZ / "assets").mkdir(exist_ok=True)
    (RAIZ / "assets" / "icone.ico").write_bytes(_ico([1, 2, 3, 4, 16]))
    (RAIZ / "web" / "favicon.ico").write_bytes(_ico([1, 2]))
    print("ícones gerados em assets/icone.ico e web/favicon.ico")


if __name__ == "__main__":
    main()
