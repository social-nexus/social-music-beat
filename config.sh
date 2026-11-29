# Configuracao para Linux e macOS (equivalente ao config.bat do Windows).
# Pasta do ACE-Step (o projeto clonado do GitHub). Se voce extraiu/clonou em outro lugar, troque aqui.
# O instalar.sh oferece baixar o ACE-Step nesta pasta se ela ainda nao existir.
export ACESTEP_DIR="$HOME/ACE-Step-1.5"

# Rede: Python tenta IPv4 primeiro (downloads parados em redes com IPv6 quebrado). Ver helper/netfix.
SOCIAL_MUSIC_BEAT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
export PYTHONPATH="$SOCIAL_MUSIC_BEAT_ROOT/helper/netfix"
export PIP_DEFAULT_TIMEOUT=60
export PIP_RETRIES=10

# Biblioteca de modelos Social Nexus, compartilhada com o Social Sound (especificacao: docs/ARMAZENAMENTO.md).
# Exporte SOCIAL_NEXUS_MODELS_DIR no ambiente ou crie
# ${XDG_CONFIG_HOME:-$HOME/.config}/social-nexus/model-storage.sh contendo:
#   export SOCIAL_NEXUS_MODELS_DIR="/mnt/ssd2/IA_MODELS"
SOCIAL_NEXUS_STORAGE_FILE="${XDG_CONFIG_HOME:-$HOME/.config}/social-nexus/model-storage.sh"
if [ -z "${SOCIAL_NEXUS_MODELS_DIR:-}" ] && [ -f "$SOCIAL_NEXUS_STORAGE_FILE" ]; then
  . "$SOCIAL_NEXUS_STORAGE_FILE"
fi
if [ -n "${SOCIAL_NEXUS_MODELS_DIR:-}" ]; then
  export SOCIAL_MUSIC_BEAT_MODELS_DIR="${SOCIAL_NEXUS_MODELS_DIR}/LLM"
  export HF_HOME="${SOCIAL_NEXUS_MODELS_DIR}/HuggingFace"
  export HF_HUB_CACHE="${SOCIAL_NEXUS_MODELS_DIR}/HuggingFace/hub"
  export HUGGINGFACE_HUB_CACHE="${SOCIAL_NEXUS_MODELS_DIR}/HuggingFace/hub"
  export TRANSFORMERS_CACHE="${SOCIAL_NEXUS_MODELS_DIR}/HuggingFace/hub"
  export TORCH_HOME="${SOCIAL_NEXUS_MODELS_DIR}/Torch"
  # pip downloads (PyTorch etc.) also go to the library.
  export PIP_CACHE_DIR="${SOCIAL_NEXUS_MODELS_DIR}/Cache/pip"
  # O ACE-Step continua usando a pasta checkpoints dele; para mover, use um link simbolico manual.
fi
