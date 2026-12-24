@echo off
title Video Convert
cd /d "%~dp0"
call tools\preparar_ambiente.bat || goto erro
".venv\Scripts\python.exe" app.py --site %*
exit /b 0

:erro
echo.
echo  Nao deu para preparar o ambiente. Veja a mensagem acima.
pause
exit /b 1
