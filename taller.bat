@echo off
rem Arranca el taller y abre la pagina en el navegador. Para pararlo, cierra esta ventana.
cd /d "%~dp0taller"
where py >nul 2>nul && (py -X utf8 taller.py %*) || (python -X utf8 taller.py %*)
pause
