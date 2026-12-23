# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/); versões seguem [SemVer](https://semver.org/lang/pt-BR/).

## [Não lançado]

### Adicionado

- **Título e tópicos automáticos locais:** Qwen3 0.6B Q4_0 com llama.cpp, em serviço `resumidor` sem rede, após transcrição concluída. Persistência e cache próprios no SQLite, sem modificar os artefatos do Whisper nem resumir o histórico em massa.
- **Edição manual no card:** título e tópicos com Salvar/Cancelar, preservação do rascunho durante atualização e prioridade sobre gerações automáticas.
- **`prepare-summary`:** prepara apenas o Qwen, com revisão e SHA-256 fixados; `prepare` também o inclui, salvo com `WHISPER_BOX_SUMMARY=0`.
- **Documentação dos fluxos:** [serviços, filas, ciclo de RAM, edição e recuperação](docs/fluxos.md), com diagramas e imagem atualizada de Transcrições no README.

### Alterado

- **Transcrições:** cards com título, tópicos, estado independente do resumo e acesso à pasta; atualização continua enquanto a identificação estiver pendente.
- **RAM entre trabalhos:** cada transcrição usa um filho `spawn` e libera o Whisper antes de concluir. Uma trava compartilhada serializa Whisper e Qwen; áudios pendentes têm prioridade sobre o próximo resumo. Cada transcrição volta a carregar o modelo; parâmetros, `pipeline_version` e deduplicação do Whisper permanecem iguais.
- **Ciclo dos serviços:** `start` e `painel` iniciam worker, resumidor e servidor do painel; `transcribe` garante worker e resumidor sem abrir painel; `stop` para os três e preserva dados. Os containers leves permanecem ativos até a parada explícita.

### Validação

- **227 testes** aprovados em Docker, sem rede. Ensaio isolado com Whisper real: memória após concluir de 2,18 GiB para 41,54 MiB; pico individual semelhante. Metodologia, custo de recarga e limites em [VALIDACAO.md](docs/VALIDACAO.md#otimização-de-ram--21122026).

## [1.1.0] — 2026-11-23

Motor com o Whisper `large-v3-turbo`: transcrição mais fiel em fala coloquial, ainda 100% local e em CPU.

### Alterado

- **Modelo `large-v3-turbo`** ([mobiuslabsgmbh/faster-whisper-large-v3-turbo](https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo), MIT) no lugar do `small`, em CPU/`int8`. Download de cerca de 1,6 GB; o `prepare` substitui um modelo diferente já instalado e o `doctor` pede `prepare` quando o encontra. Nome e repositório ficam só em `config.py`, espelhados no wrapper e conferidos por teste.
- **`pipeline_version` 0.2.0:** a deduplicação não reaproveita transcrições do modelo anterior; as saídas antigas continuam válidas.
- **4 CPUs por padrão** (antes 2): medido, 0,74 do tempo do áudio contra 0,97 com 2 CPUs. O `doctor` confere o número de CPUs do Docker (`docker info`) e pede `set_cpus` quando o valor configurado não cabe ou é inválido; ele também lê o `.env` da raiz, como o Compose.
- **`transcribe` espera até 4 horas** por padrão (antes 2), coerente com o tempo do novo modelo.

### Corrigido

- **Nome da gravação do painel no fuso local:** o arquivo `gravacao-AAAA-MM-DD_HHMM` usava o relógio UTC do container e o momento do clique em Transcrever. Agora usa o início da gravação no fuso do navegador (`fuso_minutos` em `POST /api/gravacoes`).
- **`peak_memory_bytes` em cgroup v1** (WSL 2 do Docker Desktop): vinha `null`; agora lê `memory.max_usage_in_bytes` quando `memory.peak` não existe.

### Interno

- Fixture de modelo dos testes centralizada em `tests/support.py`; comentários sem referências a planos de trabalho.
- CI com `actions/checkout@v7` (Node.js 24), sem o aviso de descontinuação do Node.js 20.

## [1.0.0] — 2026-11-22

Primeira versão estável: gravar no painel, transcrever localmente e analisar o texto com um agente.

### Funcionalidades

- **Motor offline:** faster-whisper `small`/`int8` em CPU, dentro do Docker, com fila SQLite persistente, deduplicação por conteúdo, até três tentativas e resultados com hashes verificados (`manifest.json`).
- **Wrapper de host** `whisper-box.py` (só biblioteca padrão, Python 3.8+): `doctor`, `prepare`, `transcribe`, `submit`, `wait`, `status`, `result`, `list`, `purge`, `start`, `stop`, `logs` e `painel`, com um JSON em stdout e códigos de saída 0 a 4.
- **Painel desktop** (Edge/Chrome em modo app): grava áudio do sistema e microfone, pausa e retoma, envia em pedaços de 5 s, acompanha a fila e abre a pasta do resultado por um ajudante local com token.
- **Análise por agente** (A05): skill `whisper-box-analise` e receita no AGENTS.md geram `analises/<job_id>/analise.md` com resumo, decisões, tarefas e horários verificados por `tests/check_analise.py`.
- **Retenção e limpeza** (A04): cópia de entrada apagada após sucesso verificado (`WHISPER_BOX_INPUT_RETENTION`), `purge` com dry-run por padrão, limpeza de parciais e de gravações abandonadas, aviso de pouco espaço em disco.
- **Desempenho e observabilidade** (A06): CPUs configuráveis (`WHISPER_BOX_CPUS`), consultas via `exec`, métricas `rtf`, `queue_wait_seconds` e `peak_memory_bytes`, comando `health` e aviso `job_stalled`.
- **Instalação com IA:** prompt pronto no README para um agente instalar tudo pedindo permissão.

### Segurança

- Worker e containers de CLI sem rede (`network_mode: none`); painel publicado só em `127.0.0.1`, com validação de `Host`/`Origin`.
- Containers com sistema de arquivos somente leitura, sem capabilities e com `no-new-privileges` (A07).
- CI no GitHub Actions roda a suíte em Docker a cada push e pull request (A07).

### Decisões

- **Salvamento por bloco (retomada parcial): adiado.** Hoje um worker interrompido recomeça o arquivo do zero (até três tentativas). Medido: 23 min de áudio levam cerca de 3 min em CPU, então o custo de recomeçar é baixo para reuniões típicas, e retomar por bloco exige checkpoint de segmentos, mudança do formato de `.partial/` e novo `pipeline_version`. Reavaliar quando o log (`attempts` > 1 em `job_succeeded`) mostrar reinícios frequentes em gravações longas.
- **`pipeline_version` continua `0.1.0`:** a inferência não mudou; alterar esse valor reprocessaria todas as mídias já transcritas (ele entra na deduplicação). A versão do produto é a tag `v1.0.0`.
- **Licença MIT.** Dependências (faster-whisper, CTranslate2, PyAV) e o modelo Systran/faster-whisper-small mantêm suas próprias licenças.

### Limitações conhecidas

- Validado em Windows com Docker Linux amd64; Linux, macOS e ARM sem ensaio completo.
- Sem identificação de falantes; transcrição automática pode exigir revisão.
