@echo off
rem Prepara el taller en Windows: instala lo que falta, crea config.ini y descarga los trucos. Se puede repetir sin miedo.
chcp 65001 >nul
cd /d "%~dp0"
set PY=py
where py >nul 2>nul || set PY=python
%PY% --version >nul 2>nul || (
  echo [X] Falta Python 3. Instalalo desde https://www.python.org/downloads/ marcando "Add python.exe to PATH" y vuelve a ejecutar esto.
  pause & exit /b 1
)
echo [OK] Python
%PY% -m pip install --user --quiet pyyaml pillow && echo [OK] PyYAML y Pillow || echo [X] No pude instalar PyYAML/Pillow
if not exist config.ini (
  copy config.ejemplo.ini config.ini >nul
  echo [!] Cree config.ini: se abre ahora. Pon la carpeta del juego y la de Attribulator, guarda y cierra.
  notepad config.ini
)
echo Descargando los trucos en vivo (dinero, velocidad, coche en uso)...
for %%f in (enuso dinero mem) do (
  powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing 'https://github.com/firufa/nfs-taller/releases/latest/download/%%f.exe' -OutFile 'taller\trucos\%%f.exe'; exit 0 } catch { exit 1 }" && echo [OK] %%f.exe || echo [!] No pude bajar %%f.exe: el taller funciona, pero sin los trucos con el juego abierto
)
echo.
echo Listo. Arranca con taller.bat
pause
