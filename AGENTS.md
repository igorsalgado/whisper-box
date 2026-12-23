# Guia do agente — Whisper Box

## Operar (transcrever gravações)

A seção “Para agentes” do [README.md](README.md) é o prompt operacional completo: missão, regras, passos (`doctor` → corrigir ambiente → pedir a gravação → `transcribe`), erros e referência de comandos. Siga-a quando o usuário pedir uma transcrição. Quando ele pedir a **instalação** (o prompt de “Instalação com IA” do README), siga “Instalação a pedido do usuário”: ambiente pronto e painel aberto, sem transcrever. A parte “Para quem usa” do mesmo arquivo é o guia humano (instalação, painel).

## Analisar transcrições

Receita para qualquer agente (o Claude Code tem a skill `.claude/skills/whisper-box-analise/SKILL.md`, equivalente). Só sob pedido do usuário. A análise é do **texto**: o áudio nunca é enviado, nenhum serviço externo é usado, só a transcrição pedida é lida e ela não é colada inteira na conversa. Nunca escreva em `saida/`.

1. **Localizar:** converta o pedido em intervalo de datas no fuso local e rode `python whisper-box.py list --status succeeded --since AAAA-MM-DD --until AAAA-MM-DD` (stdout é JSON). Escolha por `created_at`/`started_at` e `duration_seconds`. Trabalhos enviados pela CLI têm `source_name` `recording.<ext>`, que não identifica a reunião.
2. **Desambiguar:** com mais de um candidato plausível, pergunte ao usuário (data/hora, `source_name`, duração). Nunca adivinhe; sem candidatos, diga e sugira ampliar o intervalo.
3. **Ler** só `files.text` do job escolhido (transcrições longas: por faixas de linhas ou `segmentos.jsonl`).
4. **Gerar** `analise.md`: cabeçalho (título, `job_id`, `source_name`, início, duração, data da análise, aviso de transcrição automática); **Resumo** (3 a 6 linhas); **Decisões** (cada item termina com `[hh:mm:ss]`); **Tarefas** (tabela `Tarefa | Responsável | Prazo | Horário`; o que não foi dito é “não informado”, nada inventado); **Pontos em aberto** (com horário). Horário citado é o **início** de um segmento existente em `transcricao.txt`.
5. **Gravar** em `analises/<job_id>/analise.md` (pasta ignorada pelo Git). Se já existir, pergunte se sobrescreve ou grava `analise-AAAAMMDD-HHMM.md`.
6. **Verificar:** `python tests/check_analise.py --analise analises/JOB_ID/analise.md --transcricao saida/JOB_ID/transcricao.txt` (código 0) e `python whisper-box.py result --job JOB_ID` (código 0, `saida/` intacta).
7. **Responder** com o caminho, um resumo curto e o aviso de que a transcrição é automática.

## Desenvolver (alterar o projeto)

### Princípios gerais

- Todo runtime e toda a suíte rodam em Docker. O host exige apenas Python 3.8+ para o wrapper.
- Não crie scripts específicos de shell (`.ps1`, `.sh`); a interface de host é somente Python.
- Uma alteração de inferência (modelo, parâmetros, decodificação) exige novo `pipeline_version` e revisão da deduplicação. O modelo (`large-v3-turbo`) é definido só em `config.py` (`MODEL_NAME`, `MODEL_REPO`), espelhado no wrapper e conferido por teste.
- Mantenha o contrato JSON (um objeto em stdout, diagnóstico em stderr) e os códigos de saída (0 a 4). Ao mudar comandos, atualize o README (seção “Para agentes”) no mesmo trabalho.
- Mudou o comportamento do painel? Atualize [docs/painel-api.md](docs/painel-api.md) junto.
- Mudou inicialização/parada, filas, execução dos modelos ou prioridade da edição? Atualize os [fluxos de execução](docs/fluxos.md), o README e o changelog no mesmo trabalho. Diferencie o ciclo dos containers do ciclo dos processos que carregam modelos.
- Títulos/tópicos do painel são uma etapa local independente: Qwen3 0.6B Q4_0, versão e fingerprint em `summary.py`, revisão/hash em `summary_model.py`. Não alterar a inferência nem o fingerprint do Whisper para renovar apenas um resumo. Dependência binária llama.cpp fixada no Dockerfile e referenciada em `requirements.lock`; nenhuma biblioteca adicional no host.
- Edições manuais de título/tópicos no painel (`PUT .../resumo`) ficam na mesma tabela com origem `manual`, dispensam o modelo e têm prioridade sobre resultados automáticos, inclusive se a edição ocorrer durante a inferência. Não truncar a edição; validar os limites documentados na API. Não alterar arquivos em `saida/`.
- Whisper e Qwen compartilham uma trava exclusiva em `/state/inference.lock` (`resources.py`): somente uma inferência pesada por vez, liberada pelo SO em falha/interrupção. O resumidor adia o próximo resumo enquanto houver áudio na fila ou em execução; não interrompe uma geração já iniciada. Heartbeat e painel continuam ativos durante a espera. A otimização é de ciclo de processos, sem mudar parâmetros, versão ou fingerprint da transcrição.
- O resumidor copia o GGUF para `/tmp` (tmpfs) durante cada geração para evitar mapeamentos repetidos do bind mount do Windows; remove a cópia ao terminar ou falhar. A RAM dessa cópia entra no limite de 1,5 GiB. Modelo não permanece carregado enquanto o serviço aguarda novos trabalhos.

### Por componente

| Componente | Onde | Regras |
| --- | --- | --- |
| Motor, fila e CLI do container | `src/whisper_box/` (`pipeline.py`, `worker.py`, `jobs.py`, `store.py`, `model.py`, `__main__.py`) | Dependências somente em `requirements.lock` (instaladas na imagem; `pip check` no build). Worker exclusivo (lock), 4 GiB e `network_mode: none` no worker e na CLI; worker, `cli`, `prepare` e `test` herdam de `x-runtime` `read_only: true`, `tmpfs: [/tmp, /root/.cache]`, `cap_drop: [ALL]` e `no-new-privileges` (como o painel; o código só pode escrever em `/state`, `/input`, `/output` e, no `prepare`, `/models`, nunca em outros caminhos do container); CPUs: padrão 4 (`DEFAULT_CPU_THREADS` em `config.py` = `DEFAULT_CPUS` no wrapper, conferido por teste; o `doctor` pede `set_cpus` se o Docker tiver menos CPUs), configurável por `WHISPER_BOX_CPUS` (`cpus`, `OMP_NUM_THREADS` e threads derivam dela no `compose.yaml`). As threads **entram no fingerprint** (medido: 2, 3 e 4 threads dão textos diferentes), o worker roda cada job com as threads do job em processo filho `spawn` e aguarda seu encerramento antes de concluir. Pesos e bibliotecas de inferência não ficam no supervisor entre trabalhos. Consultas `wait`/`status`/`result`/`list` do wrapper usam `exec` no worker com fallback para `run`. O healthcheck usa `health`, que só falha com heartbeat expirado; job `running` sem progresso por `WHISPER_BOX_STALL_SECONDS` apenas é reportado em `stalled` e registrado como `job_stalled` (nunca derruba o healthcheck, senão `up --wait` falha com o job rodando); `require_worker` (submit e painel) só confere o heartbeat. Não alterar limites padrão sem medição registrada em `docs/VALIDACAO.md`. Erros como `BoxError` com código e exit code. Nunca registrar áudio ou texto da reunião em logs. Limpeza (`retention.py`): `pipeline.transcribe` não deixa resíduo em `saida/.partial/` (falha, SIGTERM ou sucesso) e o worker o esvazia ao iniciar; a cópia `entrada/<job_id>/` só é removida (`WHISPER_BOX_INPUT_RETENTION`: `delete` padrão, `keep`, `<N>d`) para job `succeeded` com `complete_output` verdadeiro e concluído depois da ativação da retenção (`state/retention.json`); `failed`/`queued`/`running` nunca. `purge` (dry-run por padrão, `--yes` apaga) valida `job_id` (32 hex), deriva caminhos de `Settings`, não segue links simbólicos e recusa job ativo; o registro é removido sob `BEGIN IMMEDIATE`. Mudou retenção ou `purge`? Atualize README e este arquivo. |
| Wrapper de host | `whisper-box.py` | Somente biblioteca padrão e Python 3.8+ (sem sintaxe nem módulos mais novos). Nunca usar shell: argumentos em lista. stdout recebe um único JSON nos comandos de contrato. |
| Resumidor local | `summary.py`, `summary_model.py`, serviço `resumidor` | Qwen em CPU, 2 threads, 1,5 GiB, `network_mode: none`, herda as proteções de `x-runtime`; monta só `/state` gravável e `/output` e `/models` somente leitura. Consulta a fila de transcrições concluídas após a ativação em `state/summary-activation.json`, sem gerar conteúdo do histórico em massa; pedidos explícitos pela API podem incluir jobs antigos. Persistência na tabela `summaries` de `jobs.sqlite`, trava exclusiva e recuperação limitada a 2 tentativas após interrupção. Falhas do resumo nunca alteram o job de transcrição. Sem texto/prompt/título/tópicos nos logs. Textos longos são divididos e consolidados sem descartar o final. `purge --yes` remove o resumo junto do registro sob a mesma transação; `--inputs-only` o preserva. `prepare-summary` baixa só o Qwen e verifica revisão/SHA-256; `WHISPER_BOX_SUMMARY=0` desativa a geração e a preparação automática no `prepare`. |
| Painel (servidor) | `src/whisper_box/painel.py`, serviço `painel` no `compose.yaml` | Também só biblioteca padrão (`http.server`). Único serviço com rede: bridge própria e porta publicada **somente em `127.0.0.1`**. Limpa staging abandonado de `entrada/.gravacoes/` (`WHISPER_BOX_STAGING_DAYS`) ao iniciar e a cada hora; `/api/saude` traz `disco` (aditivo, falha de leitura omite o campo). Mantém `cap_drop: [ALL]`, `read_only`, `no-new-privileges`, `saida/` e `modelos/` somente leitura, validação de `Host` e `Origin` e cabeçalho `X-Whisper-Box`. Nunca expõe caminhos do host além de `pasta` na lista. Envia ao worker pela fila (`jobs.submit`), sem falar com ele por rede. |
| Frontend do painel | `painel/` (HTML, CSS e JS puros) | Vanilla, sem build, sem dependências e sem CDN: é montado em `/srv/painel` somente leitura. Alterar arquivos aqui não exige reconstruir a imagem. Segue o contrato da API; qualquer mudança de rota é feita primeiro em `painel.py` e no documento da API. |
| Ajudante de host | `helper_handler`/`start_helper` em `whisper-box.py` | Escuta só em `127.0.0.1`, uma rota (`POST /abrir-pasta`), token aleatório por execução comparado em tempo constante, `Host` e `Origin` restritos, `job_id` validado (32 hex) e pasta existente em `saida/`. Nunca abrir caminho vindo do cliente. |

### Validação

```bash
docker compose build worker
docker compose --profile test run --rm --no-deps -T test   # suíte completa, sem rede (inclui tests/test_wrapper.py e tests/test_painel.py)
python tests/smoke.py --input CAMINHO                       # ensaio real, com modelo preparado
```

- CI (`.github/workflows/ci.yml`, push e pull request para `main`): constrói a imagem e roda a suíte sem rede no Docker, e compila `whisper-box.py` em Python 3.8 (garante a compatibilidade do wrapper). O ensaio real (`smoke.py`) depende do modelo e fica fora do CI.

- Para o painel, valide também de ponta a ponta: `python whisper-box.py painel`, gravar, transcrever e abrir a pasta; confirme `NetworkMode: none` no worker e a porta apenas em `127.0.0.1`.
- `prepare` constrói a imagem com `--build-arg SOURCE_DIGEST` (digest de `Dockerfile`, `requirements.lock`, `src/**/*.py` e `whisper-box.py`, gravado no rótulo `whisper-box.source-digest`); o `doctor` compara com o código local e indica `rebuild` se divergir. Imagem sem rótulo (`docker compose build worker` direto) não é comparável e é aceita.
- Todo erro de comando de job posterior ao envio inclui `job_id`; stdout recebe sempre um único JSON e exceções inesperadas viram `operational_error` (código 1) sem traceback. `error` só existe em trabalhos `failed`.
- Para atualizar código ou dependências: `python whisper-box.py stop`, reconstrua a imagem (`docker compose build worker`) e execute `start`. Os dados ficam fora da imagem. Não há migração automática de schemas de versões futuras. Arquivos em `painel/` não exigem rebuild.
- Registre medições e ensaios em [docs/VALIDACAO.md](docs/VALIDACAO.md). Contratos: seção “Referência” do README (CLI) e [docs/painel-api.md](docs/painel-api.md) (painel). Planos de trabalho (`docs/actions/`, `docs/design/`) são locais e ficam fora do Git.

### Privacidade

Captura e transcrição permanecem locais. Analisar o texto de uma transcrição com um agente é permitido (decisão do projeto pessoal), mas nunca envie a gravação nem use APIs de transcrição em nuvem.

## Dados e Git

- Nunca versionar gravações, transcrições reais, modelos, logs, estado, perfil do navegador (`.navegador/`) ou credenciais.
- Inspecionar os arquivos selecionados antes de cada commit; usar pathspecs explícitos.
- Não apagar o original nem remover volumes de estado para corrigir uma falha.
- Commits em português, com Conventional Commits e uma mudança coerente por commit.
- Sem linhas de coautoria ou de sessão nas mensagens de commit e nos PRs (`Co-Authored-By`, `Claude-Session`, “Generated with”).
