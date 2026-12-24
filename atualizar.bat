@echo off
title Video Convert - atualizando
cd /d "%~dp0"
call tools\preparar_ambiente.bat || goto erro
echo  Atualizando o yt-dlp (o YouTube muda com frequencia; atualizar resolve a maioria dos erros)...
".venv\Scripts\python.exe" -m pip install -U "yt-dlp[default]" deno || goto erro
echo.
echo  Pronto. Se voce usa o .exe, rode o gerar-exe.bat de novo para ele pegar a atualizacao.
pause
exit /b 0

:erro
echo.
echo  Algo deu errado. Veja a mensagem acima.
pause
exit /b 1
