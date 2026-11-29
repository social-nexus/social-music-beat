@echo off
REM Rede: o Python passa a tentar IPv4 primeiro. Em redes com IPv6 quebrado os downloads de
REM modelos (Hugging Face, Demucs, GGUF) ficavam parados. Ver helper\netfix\sitecustomize.py
set "PYTHONPATH=%~dp0helper\netfix"
set "PIP_DEFAULT_TIMEOUT=60"
set "PIP_RETRIES=10"
set "HF_HUB_DISABLE_SYMLINKS_WARNING=1"

REM Caminho da instalacao do ACE-Step (os programas continuam nesta pasta).
set "ACESTEP_DIR=C:\ACE-Step-1.5"
if exist "%LOCALAPPDATA%\SocialNexus\acestep-path.bat" call "%LOCALAPPDATA%\SocialNexus\acestep-path.bat"

REM Biblioteca de modelos Social Nexus, compartilhada com o Social Sound.
REM Especificacao: docs\ARMAZENAMENTO.md. Quem escreve o arquivo abaixo e o configurar_armazenamento.bat.
REM Sem biblioteca, as variaveis ficam vazias e o Python usa os caches padrao do sistema
REM (%USERPROFILE%\.cache), que tambem sao os do Social Sound: nada e baixado duas vezes.
REM Sem parenteses de bloco aqui: uma pasta com ")" quebraria o bloco inteiro.
set "SOCIAL_NEXUS_MODELS_DIR="
if exist "%LOCALAPPDATA%\SocialNexus\model-storage.bat" call "%LOCALAPPDATA%\SocialNexus\model-storage.bat"
if not defined SOCIAL_NEXUS_MODELS_DIR goto sem_biblioteca

set "SOCIAL_MUSIC_BEAT_MODELS_DIR=%SOCIAL_NEXUS_MODELS_DIR%\LLM"
set "HF_HOME=%SOCIAL_NEXUS_MODELS_DIR%\HuggingFace"
set "HF_HUB_CACHE=%SOCIAL_NEXUS_MODELS_DIR%\HuggingFace\hub"
set "HUGGINGFACE_HUB_CACHE=%SOCIAL_NEXUS_MODELS_DIR%\HuggingFace\hub"
set "TRANSFORMERS_CACHE=%SOCIAL_NEXUS_MODELS_DIR%\HuggingFace\hub"
set "TORCH_HOME=%SOCIAL_NEXUS_MODELS_DIR%\Torch"
REM Downloads do pip (PyTorch etc., varios GB) tambem na biblioteca, e nao no C:.
set "PIP_CACHE_DIR=%SOCIAL_NEXUS_MODELS_DIR%\Cache\pip"
REM ACE-Step usa a pasta checkpoints original, redirecionada pelo configurador via junction NTFS.
goto fim_config

:sem_biblioteca
REM Opcional, sem biblioteca: pasta GGUF manual.
REM set "SOCIAL_MUSIC_BEAT_MODELS_DIR=D:\IA_MODELS\LLM"

:fim_config
