"""Gera dist/VideoConvert.exe (arquivo único, com ffmpeg e deno embutidos).

Uso (de dentro do venv do projeto):  python tools/build_exe.py
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
BUILD = RAIZ / "build"
BIN = BUILD / "bin"


def preparar_binarios() -> None:
    import deno
    import imageio_ffmpeg

    BIN.mkdir(parents=True, exist_ok=True)
    shutil.copy2(imageio_ffmpeg.get_ffmpeg_exe(), BIN / "ffmpeg.exe")
    shutil.copy2(deno.find_deno_bin(), BIN / "deno.exe")
    print("binários copiados para", BIN)


def gerar_splash() -> Path | None:
    """Janelinha estilo Windows 95 mostrada enquanto o .exe descompacta (precisa do Pillow)."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        print("Pillow não instalado: gerando o .exe sem tela de abertura")
        return None

    def fonte(nomes, tamanho):
        for nome in nomes:
            try:
                return ImageFont.truetype(nome, tamanho)
            except OSError:
                continue
        return ImageFont.load_default()

    w, h = 440, 172
    img = Image.new("RGB", (w, h), (192, 192, 192))
    d = ImageDraw.Draw(img)
    # moldura com relevo
    d.line([(0, h - 1), (0, 0), (w - 1, 0)], fill=(223, 223, 223))
    d.line([(1, h - 2), (1, 1), (w - 2, 1)], fill=(255, 255, 255))
    d.line([(1, h - 2), (w - 2, h - 2), (w - 2, 1)], fill=(128, 128, 128))
    d.line([(0, h - 1), (w - 1, h - 1), (w - 1, 0)], fill=(0, 0, 0))
    # barra de título
    d.rectangle([3, 3, w - 4, 22], fill=(0, 0, 128))
    d.text((8, 5), "Video Convert", font=fonte(["tahomabd.ttf", "arialbd.ttf"], 12), fill=(255, 255, 255))
    # corpo
    d.text((22, 38), "Video Convert", font=fonte(["timesbd.ttf"], 34), fill=(0, 0, 0))
    d.text((24, 84), "Abrindo... isso leva alguns segundos.", font=fonte(["times.ttf"], 17), fill=(0, 0, 0))
    mono = fonte(["courbd.ttf", "cour.ttf"], 16)
    x = 24
    for trecho, cor in (("[", (0, 0, 0)), ("#" * 12, (0, 0, 128)), ("." * 18, (128, 128, 128)), ("]", (0, 0, 0))):
        d.text((x, 122), trecho, font=mono, fill=cor)
        x += mono.getlength(trecho)
    destino = RAIZ / "assets" / "splash.png"
    img.save(destino)
    return destino


def main() -> None:
    if not (RAIZ / "assets" / "icone.ico").exists():
        subprocess.check_call([sys.executable, str(RAIZ / "tools" / "gerar_icone.py")])
    preparar_binarios()

    sep = ";" if sys.platform == "win32" else ":"
    args = [
        str(RAIZ / "app.py"),
        "--name=VideoConvert",
        "--onefile",
        "--windowed",
        "--noconfirm",
        "--clean",
        f"--icon={RAIZ / 'assets' / 'icone.ico'}",
        f"--add-data={RAIZ / 'web'}{sep}web",
        f"--add-binary={BIN / 'ffmpeg.exe'}{sep}bin",
        f"--add-binary={BIN / 'deno.exe'}{sep}bin",
        "--collect-all=yt_dlp_ejs",
        f"--distpath={RAIZ / 'dist'}",
        f"--workpath={BUILD / 'pyinstaller'}",
        f"--specpath={BUILD}",
        # O app não usa isso; deixa o .exe menor.
        "--exclude-module=imageio_ffmpeg",
        "--exclude-module=deno",
    ]
    splash = gerar_splash()
    if splash:
        args.append(f"--splash={splash}")
    import PyInstaller.__main__

    PyInstaller.__main__.run(args)
    exe = RAIZ / "dist" / "VideoConvert.exe"
    print(f"\npronto: {exe} ({exe.stat().st_size / 1024 / 1024:.0f} MB)")


if __name__ == "__main__":
    main()
