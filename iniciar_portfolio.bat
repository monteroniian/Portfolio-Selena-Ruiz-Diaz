@echo off
cd /d "%~dp0"
echo Iniciando Portfolio de Selena Ruiz Diaz + Tienda Bazar Milonga...
start "" "http://127.0.0.1:8080/"
python servidor_portfolio.py
pause
