@echo off
title Video Convert - gerando o .exe
cd /d "%~dp0"
call tools\preparar_ambiente.bat || goto erro
".venv\Scripts\python.exe" -m pip install -q pyinstaller pillow || goto erro
".venv\Scripts\python.exe" tools\build_exe.py || goto erro
echo.
echo  Pronto! O programa esta em dist\VideoConvert.exe
pause
exit /b 0

:erro
echo.
echo  Algo deu errado. Veja a mensagem acima.
pause
exit /b 1
