# Histórico de alterações

## [3.1.0]
- Criar música usa o planejador do ACE-Step (5Hz LM, `thinking`) sempre que o motor o carregou; sem ele, repete o pedido sem planejador e avisa na faixa como ligá-lo. O planejador organiza a letra no tempo e o motor pula bem menos linhas.
- Nova opção "Introdução máxima" (padrão 10 s): depois de criar, a voz é separada (Demucs), o Whisper acha a primeira linha da letra (vocalizes não contam) e a introdução que passar do limite é cortada com fade-in. A letra também leva `[Intro - short]` e o estilo "short intro" como dica.
- Nova opção "Conferir se a letra foi toda cantada": a faixa mostra quantas e quais linhas o motor não cantou, para criar de novo quando fizer falta. Falhar na conferência nunca perde a música.
- Compositor IA: nova opção "Escolher a estrutura da música" com a quantidade de versos (1–4), refrões (0–4) e pontes (0–2) e as linhas de cada parte (2–8). A IA segue essa ordem, o programa corta as linhas que passarem do limite e a tela avisa quando o total passa do recomendado para a duração.
- Local AI job polling now returns a detached snapshot under the state lock, preventing concurrent workers from exposing mutable or inconsistent job state; regression tests added.
- Added regression coverage for restoring deletion quarantines belonging to full-UUID imported models.
- Imported GGUF models now use full UUID-based IDs to reduce collision risk; cleanup and deletion/recovery validation remain compatible with legacy 10-character IDs. Regression test added for full-UUID staging cleanup.
- Imported GGUF filenames now truncate only the basename, preserving the `.gguf` extension and a bounded cross-platform filename length; regression test added.
- Interrupted deletion recovery now recognizes legacy imported GGUF files with uppercase or mixed-case extensions on case-sensitive filesystems; regression test added.
- GGUF import filename validation regression coverage now includes invalid extensions, empty names, Windows reserved device names, and path-like input sanitization.
- Imported GGUF filenames now normalize the extension to lowercase so uppercase `.GGUF` imports remain discoverable on case-sensitive systems; regression test added.
- Model publication now rejects directory destinations as well as symlinks and invalid staging files, avoiding unexpected directory moves into backup paths; regression test added.
- Model file publication now rejects symbolic-link destinations (including dangling links) and symlinked/invalid staging inputs before moving any files; regression tests added.
- Model publication rollback now attempts each cleanup/restore step independently so failure recovering one file does not block restoring the other; failed recovery leaves backups and annotates the original exception.
- Stale import-staging cleanup now removes only folders matching the exact generated ID format, leaving malformed or unrelated hidden staging folders untouched.
- Model recovery now rolls back the matching GGUF and metadata backups together whenever either half of a previously published pair is missing, preventing mixed model generations; regression coverage added.
- Model backup recovery now treats dangling symlink destinations as occupied and preserves both the link and recovery backup instead of replacing an unexpected filesystem entry; regression coverage added.
- Startup now recovers interrupted GGUF/model-metadata publication pairs from transaction backups when a final file is missing, rolling back a partially published new model when needed; complete published pairs and their backups are left untouched. Regression tests cover interrupted and completed transactions.
- Startup cleanup now also removes aged partial model downloads inside direct catalog model folders, while skipping unrelated directories, symlinks, recent files, and backups; regression tests cover the real storage layout.
- Model-download and runtime-install workers now mark their queued jobs as failed if lock acquisition itself is interrupted, rather than leaving operations stuck in the queue; regression tests cover both paths.
- Runtime directory swaps now restore the previous installation when publication is cancelled or interrupted after the new directory has been moved into place.
- GGUF model publication now rolls back the previous model and metadata pair even when the publishing worker is cancelled or interrupted between atomic file moves.
- Model and runtime background workers now mark jobs as failed when interrupted by cancellation-level exceptions, then re-raise the interruption; temporary artifacts are still cleaned up.
- Download staging now removes partial `.part` files even when a worker is cancelled or interrupted by a `BaseException`, while re-raising the interruption unchanged.
- Per-model and per-runtime lock registries now release their reference counts even if waiting to acquire a lock is interrupted, preventing stale registry entries after exceptional thread exits.
- The local AI status endpoint now snapshots process metadata and recent jobs under the shared state lock, avoiding mixed runtime fields and mutable job objects in concurrent responses.
- GGUF import now serializes its final folder publication with activation and deletion locks, preventing a newly visible imported model from racing with management operations.
- Local AI stop failures now refresh runtime status before showing the localized error, so the UI reflects whether the server is still running after a failed shutdown.
- Runtime installation requests for the same variant are now serialized across the full download/verification/publication cycle, preventing simultaneous duplicate archive downloads without blocking runtime activation or shutdown; concurrency regression test added.
- Runtime backup recovery now treats dangling destination symlinks as occupied paths, preserving valid backups instead of replacing unexpected links; regression test added.
- Runtime discovery and staged activation now reject zero-byte llama-server executables, preventing incomplete files from being treated as a healthy installation.
- Runtime backup recovery now rejects empty executables and verifies the candidate remains inside its backup directory before restoring; regression test added.
- Runtime install workers now recheck the installed binary before network downloads, skipping redundant queued installs; regression test added.
- GGUF imports now clean up staged files even when the upload request is cancelled mid-stream; regression coverage verifies cleanup and upload closure.
- Model download workers now recheck the installed file under the model lock and skip redundant queued downloads; regression coverage added.
- Added regression coverage ensuring active-model deletion aborts and preserves GGUF files when runtime shutdown fails.
- Local AI model activation failures now refresh runtime status before displaying the localized error, keeping UI state synchronized after failed starts/stops.
- Runtime state is retained when process shutdown fails, so status does not falsely report a stubborn llama-server as stopped; regression test added.
- Runtime shutdown now waits for process exit after force-kill escalation, reducing the chance of a lingering llama-server; added regression coverage.
- Fix stale local AI model selection after catalog refresh; preserve imported selections and recover to a valid fallback after deletion, with regression coverage.
- Use the selected interface language for local AI manager startup errors, with regression coverage.
- Prevent oversized GGUF imports in the UI before uploading, with a localized 30 GB limit warning.
- Localized runtime/model download success messages for the selected PT-BR, English, or Spanish interface language.
- Added safe local model deletion from the AI composer, with confirmation, localized feedback, and selection reset after imported-model removal.
- Hardening of local model/runtime storage roots: symlink and redirected-path validation before installation, model download, import, activation, deletion, and runtime recovery.
- GGUF imports are staged and validated (size, header, safe filename, metadata) and storage is revalidated immediately before atomic publication; regression coverage verifies cleanup when storage validation changes mid-upload.
- Runtime installation uses validated staged packages, pinned SHA-256 checks, guarded replacement/rollback, and recovery validation.
- Display localized playback errors when audio files cannot load in the library player.
- Synchronize separation-job registry access and use full UUIDs to prevent concurrent status races and ID collisions.
- Bound the separation job registry: expired completed jobs are pruned after one hour and the completed-job history is capped at 200.
- Fail closed on malformed library metadata instead of silently treating corruption as an empty library; validate batch IDs as non-empty strings.
- Serialize backend Demucs separation jobs so concurrent requests queue safely instead of using the model at the same time.
- Persist multi-version song generation as a single library batch; clean up all downloaded files if the batch fails.
- Save downloaded generated audio through a temporary file and atomic rename to avoid partially written library files.
- Register separated vocal and instrumental stems together, preventing partial library updates.
- Clean up downloaded audio when library persistence fails, without deleting audio referenced by library metadata.
- Tradução para inglês e espanhol de mensagens de estado do compositor, runtime, gestão de chaves, análise musical, importação de modelos e confirmação do resultado da composição, incluindo nome do modelo usado.
- Correção de inconsistências de catálogo: adicionadas chaves de instrumentos/faixas que faltavam nos idiomas e normalizada a paridade PT/EN/ES.
- Teste de i18n agora também detecta chaves duplicadas no código-fonte.

- Catálogos PT-BR/EN/ES extraídos para módulo próprio, com teste automatizado de paridade de chaves, idiomas obrigatórios e fallback.
- Correção de compilação durante a refatoração de i18n: removida declaração duplicada de `uiText`.
- Auditoria de diagnóstico: mensagens técnicas inesperadas preservadas para facilitar suporte, com regra explícita de traduzir apenas erros previsíveis/controlados pela interface.
- Revisão adicional de labels na biblioteca: download localizado e texto espanhol de separação refinado.
 — Em desenvolvimento

- Polling de tarefas ACE-step e legendas agora detecta estados desconhecidos e encerra com mensagem localizada, evitando loops infinitos em status inválidos.\n\n- Exclusão de faixa da Biblioteca agora é transacional: o áudio é movido temporariamente antes da atualização de metadados e restaurado quando a gravação falha; escrita JSON atômica e testes de falha incluídos.\n\n- Corrigido o salvamento de faixas geradas para usar o caminho local retornado pela API, evitando registrar URLs temporárias do ACE-step; novas faixas só aparecem na UI após persistência confirmada. Resultado de separação incompleto agora é rejeitado.\n\n- Separação Demucs agora grava os dois stems em arquivos temporários e promove os resultados em conjunto; falha no segundo arquivo remove o primeiro e limpa temporários. Teste de rollback adicionado.\n\n- Biblioteca test harness now stubs the unrelated subtitle router so backend library tests run without optional NumPy/audio dependencies.\n\n### Implementado até agora
- Branch de desenvolvimento criada diretamente da tag estável `v3.0.0`, sem alterar a versão estável.
- Preferência persistente de idioma da interface iniciada: Português do Brasil, English e Español.
- Tradução ampliada para as três línguas na criação musical, ajuda, compositor IA, configuração de provedores/modelos, modais Cantar por cima e Legendas, validações locais, análise melódica, categorias musicais e nomes dos 55 estilos predefinidos.
- Cronômetro do compositor durante geração, instalação/download/ativação de modelos, análise de referência melódica e transcrição Whisper.
- Cronômetro de geração de legendas SRT/LRC, com tempo decorrido e duração final após conclusão ou falha.
- Reforço dos prompts multilíngues para Qwen/Gemma e APIs: título, descrições e letra seguem o idioma escolhido, mantendo tags estruturais em inglês.
- Cabeçalhos do resultado (título, estilo, configurações e letra) localizados para português, inglês e espanhol.
- Testes de regressão para português do Brasil, inglês e espanhol.
- Faixas passam a guardar o idioma vocal selecionado; a criação posterior de banda e as faixas derivadas preservam o idioma original, sem depender da seleção atual do formulário.
- Cronômetro das operações de áudio visível também em dispositivos móveis e ao navegar entre abas; o tempo final permanece na tela após a conclusão.
- Versão do pacote da interface atualizada para `3.1.0`.

### Em andamento
- Tradução de status da separação Demucs (fila, carregamento e execução) para PT-BR, EN e ES.
- Revisão dos fluxos de áudio: fases de separação/salvamento e nomes de faixas derivadas localizados para PT-BR, inglês e espanhol.
- Revisão final de textos dinâmicos vindos do backend/provedores, acessibilidade e extração dos catálogos de idioma para arquivos próprios.
- Revisão e testes multilíngues dos prompts Qwen/Gemma e dos parâmetros de idioma vocal do ACE-Step.
- Testes automatizados e validação de geração real antes da publicação.

> Esta versão ainda não está pronta para distribuição. Acompanhe o plano em [docs/PLANO-VERSAO-3.1.0.md](docs/PLANO-VERSAO-3.1.0.md).


As versões e datas abaixo descrevem a evolução do projeto. Consulte também o README, os avisos de terceiros e as licenças dos modelos antes de instalar ou usar componentes opcionais.

## [3.0.0] — Grande atualização: compositor com IA e novos fluxos de instalação

### Novidades
- Compositor opcional de letras com IA local usando llama.cpp e modelos GGUF Qwen3 e Gemma 3.
- Integração opcional com provedores de IA por API, com credenciais armazenadas pelo cofre do sistema operacional.
- Fluxos para música completa, continuação de composição e criação de refrão.
- Melhorias no instalador do Windows para localizar ou baixar automaticamente o ACE-Step 1.5 portátil.
- Gerenciamento de armazenamento compartilhado de modelos, com cópia verificada por SHA-256 e junction NTFS no Windows.
- Scripts de instalação, inicialização e encerramento para Linux e macOS.
- Documentação de licenças, avisos de terceiros e validações automatizadas em diferentes plataformas.

### Melhorias e correções
- Verificação de integridade dos downloads de runtime e modelos GGUF por SHA-256.
- Proteção para não gravar chaves de API em texto simples quando o cofre seguro do sistema não estiver disponível.
- Tratamento de falhas de instalação para preservar arquivos temporários necessários à recuperação.
- Atualização da documentação para distinguir testes reais no Windows de verificações automatizadas e validação comunitária pendente em Linux/macOS.

### Observações
- O compositor local e os provedores por API são opcionais; a criação musical principal continua usando o ACE-Step.
- A instalação completa e a geração de áudio em Linux/macOS ainda precisam de validação prática em hardware dessas plataformas.
- A disponibilidade de uso comercial e a proteção autoral das músicas geradas dependem dos termos do modelo/ferramenta, da contribuição humana, dos materiais utilizados e das regras de cada plataforma. Consulte o guia **CUIDADO, LEIA ANTES DE CRIAR**.

## [2.0.0]
- Versão anterior publicada no repositório principal. Consulte a tag/release correspondente para o histórico e os arquivos daquela versão.

- Localizadas mensagens de confirmação de remoção de API Key e validações de gravação/transcrição Whisper nos três idiomas.


### Auditoria de interface — legendas e Biblioteca
- Tradução centralizada dos metadados de legendas, confirmação de exclusão e etiqueta de separação da banda em PT-BR, inglês e espanhol.
- Testes de i18n ampliados para garantir os valores exatos em cada idioma.


### Erros genéricos de geração localizados
- Mensagens de falha de criação, ausência de áudio e validações de letra/estilo centralizadas para PT-BR, inglês e espanhol.
- Diagnósticos técnicos do backend continuam sendo exibidos sem tradução destrutiva.


### Ajustes adicionais de localização
- Textos de configuração do Whisper, validação de letra vazia e timer do compositor centralizados nos catálogos PT-BR/EN/ES.
- Mensagens de ausência de áudio e faixa somente banda também reutilizam as traduções centralizadas.


### Fases de geração centralizadas
- Status da geração musical e separação de áudio agora usam catálogo único de traduções, com testes explícitos em três idiomas.


### Estados inesperados de tarefas
- Prevenção de tarefas globais simultâneas e encerramento explícito de polling com status desconhecido.


### Exclusão com restauração em falha
- Falhas ao excluir recarregam a Biblioteca para sincronizar estado real do servidor; se essa recarga falhar, restaura-se a faixa/player localmente.
