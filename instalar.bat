@echo off
chcp 65001 >nul
set HF_HUB_DISABLE_SYMLINKS_WARNING=1
call "%~dp0config.bat"
echo ==================================================
echo  Social Music Beat - instalacao completa
echo ==================================================

echo.
echo [0/5] Verificando/instalando o ACE-Step 1.5...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0helper\install_acestep.ps1"
if errorlevel 2 goto cancelado_acestep
if errorlevel 1 goto falha_acestep
call "%~dp0config.bat"

if not defined SOCIAL_NEXUS_MODELS_DIR goto configurar_armazenamento
if not exist "%SOCIAL_NEXUS_MODELS_DIR%" goto armazenamento_indisponivel
REM A biblioteca ja existe (talvez criada pelo Social Sound): traz para ela o que estiver fora
REM e repara a junction dos checkpoints do ACE-Step.
echo.
echo Verificando a biblioteca de modelos e o redirecionamento do ACE-Step...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0helper\storage_manager.ps1" -App social-music-beat -Root "%SOCIAL_NEXUS_MODELS_DIR%"
if errorlevel 2 goto cancelado_armazenamento
if errorlevel 1 goto falha_armazenamento
goto armazenamento_pronto

:configurar_armazenamento
echo.
echo Vamos escolher onde os modelos de IA serao guardados.
echo Se o computador tem mais de um SSD, escolha o que voce quer usar para os modelos.
echo O Social Sound, se instalado, usa a mesma pasta e nao baixa de novo o que ja estiver la.
set "SOCIAL_MUSIC_BEAT_STORAGE_NO_PAUSE=1"
call "%~dp0configurar_armazenamento.bat"
set "STORAGE_EXIT=%ERRORLEVEL%"
set "SOCIAL_MUSIC_BEAT_STORAGE_NO_PAUSE="
if "%STORAGE_EXIT%"=="2" goto cancelado_armazenamento
if not "%STORAGE_EXIT%"=="0" goto falha_armazenamento

:armazenamento_pronto
call "%~dp0config.bat"
if not defined SOCIAL_NEXUS_MODELS_DIR goto falha_armazenamento
if not exist "%SOCIAL_NEXUS_MODELS_DIR%" goto falha_armazenamento
echo.
echo Destino dos modelos:
echo   Biblioteca .......... %SOCIAL_NEXUS_MODELS_DIR%
echo   Modelos GGUF ........ %SOCIAL_MUSIC_BEAT_MODELS_DIR%
echo   Hugging Face ........ %HF_HOME%
echo   PyTorch ............. %TORCH_HOME%
echo ACE-Step e armazenamento preparados.

echo.
echo [1/5] Criando o ambiente do separador de voz (Python 3.11)...
cd /d "%~dp0helper"
py -3.11 -m venv .venv
if errorlevel 1 goto sem_python
call .venv\Scripts\activate
python -m pip install --upgrade pip

echo.
echo [2/5] Instalando os programas do separador de voz (cerca de 0,5 GB)...
pip install -r requirements.txt
if errorlevel 1 goto falha

echo.
echo Verificando o armazenamento seguro de chaves (Keyring)...
python -m pip install --upgrade "keyring>=25.5,<26"
if errorlevel 1 goto falha
python -c "import keyring; print('Keyring instalado:', keyring.__file__)"
if errorlevel 1 goto falha

echo.
echo [3/5] Instalando o Whisper da aba de legendas (modo Preciso)...
pip install faster-whisper "numpy==1.26.4"
if errorlevel 1 echo AVISO: nao consegui instalar o Whisper. O modo Rapido das legendas funciona sem ele. Rode este instalar.bat de novo mais tarde.

echo.
echo [4/5] Baixando os modelos de voz: separador de voz e Whisper base (cerca de 150 MB)...
python -c "from demucs.pretrained import get_model; get_model('htdemucs')"
python -c "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8'); print('Whisper base ok')"
if errorlevel 1 echo AVISO: o modelo Whisper sera baixado no primeiro uso do modo Preciso.

echo.
echo [5/5] Verificando/baixando somente o modelo principal do ACE-Step...
cd /d "%ACESTEP_DIR%"
set ACESTEP_PROJECT_ROOT=%ACESTEP_DIR%

REM Os pacotes portateis do ACE-Step podem usar python_embeded (um d).
if exist "%ACESTEP_DIR%\python_embeded\python.exe" (
    set "ACESTEP_PYTHON=%ACESTEP_DIR%\python_embeded\python.exe"
) else if exist "%ACESTEP_DIR%\python_embedded\python.exe" (
    set "ACESTEP_PYTHON=%ACESTEP_DIR%\python_embedded\python.exe"
) else (
    echo ERRO: nao encontrei o Python portatil do ACE-Step.
    echo Procure python_embeded\python.exe dentro de: %ACESTEP_DIR%
    goto falha
)

REM O comando sem --model baixa apenas o pacote principal (Turbo + componentes compartilhados).
REM Se ele ja estiver instalado, o ACE-Step detecta e nao baixa novamente.
"%ACESTEP_PYTHON%" -c "import sys,runpy; sys.path.insert(0, r'%ACESTEP_DIR%'); sys.argv=['d']; runpy.run_module('acestep.model_downloader', run_name='__main__')"
if errorlevel 1 goto falha_modelos

echo.
echo Instalacao concluida! Agora use o iniciar.bat
pause
exit /b 0

:armazenamento_indisponivel
echo.
echo A biblioteca de modelos configurada nao esta acessivel: %SOCIAL_NEXUS_MODELS_DIR%
echo Conecte o SSD e rode o instalar.bat de novo, ou execute configurar_armazenamento.bat para escolher outra pasta.
echo Nada sera baixado no disco do Windows por conta propria.
pause
exit /b 1

:cancelado_armazenamento
echo.
echo A escolha da pasta de modelos foi cancelada. Os modelos de voz e do ACE-Step nao foram baixados.
pause
exit /b 1

:cancelado_acestep
echo.
echo A instalacao do ACE-Step foi cancelada. Nenhuma pasta existente foi removida.
pause
exit /b 1

:falha_acestep
echo.
echo Nao foi possivel preparar o ACE-Step. Confira a mensagem acima e tente novamente.
pause
exit /b 1

:falha_armazenamento
echo.
echo Nao foi possivel preparar a biblioteca de modelos. Leia a mensagem acima.
echo Os arquivos originais foram preservados. Rode o instalar.bat de novo depois de corrigir.
pause
exit /b 1

:sem_python
echo.
echo Python 3.11 nao encontrado. Instale em python.org e marque "Add python.exe to PATH". Depois rode este instalar.bat de novo.
pause
exit /b 1

:falha_modelos
echo.
echo ERRO ao verificar/baixar o modelo principal do ACE-Step. Confira a mensagem acima e rode instalar.bat novamente.
pause
exit /b 1

:falha
echo.
echo A instalacao falhou. Leia a mensagem acima e tente de novo.
pause
exit /b 1
