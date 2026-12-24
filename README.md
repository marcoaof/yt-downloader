# Video Convert

Cole o link de um vídeo **ou de uma playlist inteira** do YouTube e salve como **MP4** (escolhendo a
resolução, de 144p a 8K) ou **MP3** (de 96 a 320 kbps, com capa, título e artista).
Tem tema claro e escuro, e tudo roda no seu computador (Windows).

## Baixar

Clique em **Code → Download ZIP** nesta página e extraia, ou:

```
git clone https://github.com/marcoaof/yt-downloader.git
```

Depois escolha um dos dois jeitos de usar.

## Jeito 1: o site local (mais simples)

Dê dois cliques em **`iniciar-site.bat`**.

- Na primeira vez ele prepara o ambiente sozinho (precisa do [Python 3.10+](https://www.python.org/downloads/)
  instalado com a opção *Add python.exe to PATH*). Leva um ou dois minutos.
- Depois abre <http://127.0.0.1:8765> no seu navegador padrão.
- Deixe a janela preta aberta enquanto usa; para sair, feche-a.

Porta ocupada? `iniciar-site.bat --porta 9000`.

## Jeito 2: o programa (.exe)

O .exe não vem no repositório (passa do limite de tamanho do GitHub). Para gerar o seu, dê dois cliques em
**`gerar-exe.bat`** (também precisa do Python). Ele cria **`dist\VideoConvert.exe`**, que depois funciona sozinho.

- Abre numa janela própria (usa o Edge que já vem no Windows, sem barra de endereço).
- Fechou a janela, o programa fecha junto. Se houver download em andamento, ele termina antes.
- Não precisa instalar nada: ffmpeg e o resto já vão dentro do arquivo. Pode copiar o .exe para onde quiser.
- Enquanto ele está aberto, o site também responde em <http://127.0.0.1:8765> em qualquer navegador.

> Na primeira vez o Windows SmartScreen pode avisar que o programa não é conhecido:
> clique em **Mais informações → Executar assim mesmo**. A abertura leva alguns segundos,
> porque o .exe descompacta o ffmpeg ao iniciar.

## Playlists

- Cole o link da playlist, desmarque o que não quiser e escolha formato e qualidade uma vez só.
- A qualidade do vídeo é um teto: quem não chega a 1080p, por exemplo, vem na maior que tiver.
- Cada playlist ganha uma pasta própria, ex.: `Minha playlist (MP3 192)`, com os arquivos numerados na ordem.
- Baixou de novo? O que já está na pasta é pulado, então dá para usar o mesmo link para pegar só os vídeos novos,
  mesmo que a ordem da playlist tenha mudado.
- Se um vídeo falhar, os outros continuam. Depois use **tentar os que faltam**.
- Link de vídeo aberto dentro de uma playlist baixa só o vídeo, mas oferece **Ver a playlist inteira**.
- Playlists particulares e mixes automáticos do YouTube não funcionam. A aba *Vídeos* de um canal funciona.

## Configurações

O botão de engrenagem abre as opções, que ficam salvas: tema (claro, escuro ou igual ao Windows), formato e
qualidades que já vêm escolhidos, pasta de destino, quantos arquivos baixar ao mesmo tempo, capa no MP3,
numeração e pular repetidos nas playlists.

## Onde ficam os arquivos

Por padrão em `Downloads\Video Convert`. Use **trocar** ao lado da pasta para escolher outra (fica salvo).
Os nomes são o título do vídeo; MP4 leva a resolução no nome, ex.: `Título (1080p).mp4`.
Se já existir um arquivo com o mesmo nome, o novo ganha um número: `Título (1080p) (2).mp4`. Nada é sobrescrito.
Nas playlists, o padrão é pular o que já existe (dá para mudar nas configurações).

## Qualidade, em resumo

| Formato | Opções | Observação |
|---|---|---|
| MP4 | só as resoluções que o vídeo tem | até 1080p sai em H.264 + AAC, que abre em qualquer player. Acima disso o YouTube só tem VP9/AV1 (o VLC abre). |
| MP3 | 320, 256, 192, 128, 96 kbps | o áudio original do YouTube fica entre 128 e 160 kbps, então 192 já é o teto real. |

## Quando parar de funcionar

O YouTube muda com frequência. Quase sempre resolve atualizar o yt-dlp:

- **site:** rode `atualizar.bat`;
- **.exe:** rode `atualizar.bat` e depois `gerar-exe.bat` para gerar um .exe novo.

## Arquivos do projeto

```
app.py            ponto de entrada (modo app ou --site)
server.py         servidor local (Flask + waitress, só em 127.0.0.1)
downloader.py     análise, playlists, fila e downloads (yt-dlp)
config.py         preferências salvas e caminhos do ffmpeg/deno
web/              a página: index.html, style.css, app.js
tools/            build do .exe, ícone e preparo do ambiente
iniciar-site.bat  sobe o site local
gerar-exe.bat     gera dist\VideoConvert.exe
atualizar.bat     atualiza o yt-dlp
```

Configuração, histórico das playlists e log ficam em `%APPDATA%\VideoConvert`.

Use para baixar o que você tem direito de baixar: seus vídeos, conteúdo livre ou com permissão do autor.
