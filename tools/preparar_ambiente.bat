@echo off
rem Cria o .venv e instala as dependencias (so na primeira vez).
cd /d "%~dp0.."
if exist ".venv\Scripts\python.exe" exit /b 0
echo.
echo  Primeira vez: preparando o Video Convert (leva 1 ou 2 minutos)...
echo.
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo  Python nao encontrado. Instale pelo site https://www.python.org/downloads/
  echo  e marque a opcao "Add python.exe to PATH" durante a instalacao.
  exit /b 1
)
%PY% -m venv .venv || exit /b 1
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\python.exe" -m pip install -r requirements.txt || exit /b 1
exit /b 0
