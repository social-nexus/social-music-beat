@echo off
chcp 65001 >nul
title Social Nexus - Biblioteca de modelos
REM Escolhe ou troca a pasta (o SSD) onde ficam os modelos do Social Music Beat e do Social Sound.
REM Especificacao: docs\ARMAZENAMENTO.md
call "%~dp0config.bat"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0helper\storage_manager.ps1" -App social-music-beat %*
set "STORAGE_EXIT=%ERRORLEVEL%"
if "%STORAGE_EXIT%"=="0" goto fim
echo.
if "%STORAGE_EXIT%"=="2" echo Configuracao cancelada. Nada foi alterado.
if not "%STORAGE_EXIT%"=="2" echo A configuracao nao foi concluida. Os arquivos originais foram preservados.
:fim
echo.
if not "%SOCIAL_MUSIC_BEAT_STORAGE_NO_PAUSE%"=="1" pause
exit /b %STORAGE_EXIT%
