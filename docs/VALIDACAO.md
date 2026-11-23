# Validação — Whisper Box 1.1

Evidências do estado atual: motor `large-v3-turbo` (pipeline 0.2.0), 4 CPUs por padrão. Nenhuma fala, gravação ou transcrição real está neste documento; relatórios brutos ficam em `logs/`, `entrada/` e `saida/`, fora do Git.

## Ambiente

| Item | Valor |
| --- | --- |
| Host | Windows 11, Intel i5-12450H (12 threads lógicas), Python 3.12.6 |
| Docker | Docker Desktop com WSL 2 (kernel 5.15, cgroup v1), engine Linux amd64, 12 CPUs e 7,6 GiB para a VM; Compose 5.5.1 |
| Modelo | `mobiuslabsgmbh/faster-whisper-large-v3-turbo`, revisão `0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf`, `model.bin` de 1.617.884.929 bytes |
| Decodificação | CPU, `int8`, `beam_size` 5, VAD, `condition_on_previous_text` falso, blocos de 300 s |
| Limites do worker | 4 GiB de RAM (`memswap` igual), `network_mode: none`, sistema de arquivos somente leitura, sem capabilities |

## Desempenho

Gravação real de reunião em português: 12 min 5,6 s (725,6 s), 659,7 s de fala após o VAD, `language: pt`. Uma execução por configuração, em 23/11/2026, com a máquina em uso normal.

| CPUs / threads | processing_seconds | Tempo ÷ duração do áudio | Segmentos | Pico de memória do container |
| --- | --- | --- | --- | --- |
| 2 / 2 | 704,2 | 0,97 | 284 | 2,27 GiB em uso após o job (`docker stats`) |
| **4 / 4 (padrão)** | **533,8** | **0,74** | 290 | **2,70 GiB** (2.702.266.368 bytes) |
| 6 / 6 | 551,4 | 0,76 | 306 | 2,69 GiB (2.689.982.464 bytes) |

- **Padrão de 4 CPUs:** é 1,32× mais rápido que 2; 6 CPUs não ganham nada sobre 4 nesta máquina. Com 4, uma reunião de 1 h leva cerca de 45 min.
- **Carga do modelo:** de 24 a 52 s entre `job_started` e `model_loaded`, uma vez por worker (varia com o cache de disco).
- **Memória:** pico de 2,7 GiB, folga de 1,3 GiB sobre o limite de 4 GiB; nenhum `OOMKilled`. O pico vem de `memory.peak` (cgroup v2) ou de `memory.max_usage_in_bytes` (cgroup v1) e cobre o container desde que subiu, não um job isolado.
- **Determinismo:** cada contagem de threads gera um texto diferente (284, 290 e 306 segmentos), por isso as threads entram na deduplicação.
- **Qualidade:** sem transcrição humana de referência, então sem WER. Na leitura comparada com um modelo menor (`small`) na mesma gravação, o turbo corrige trocas que mudam o sentido (“falsificando a natureda médica” vira “falsificando a assinatura da médica”) e pontua melhor; em troca, quebra a fala em segmentos mais curtos.

## Ensaio real (`tests/smoke.py`, 4 CPUs)

“Ensaio aprovado: 7 casos.”

| Caso | Duração | Processamento | Resultado |
| --- | --- | --- | --- |
| Fala sintética pt-BR (WAV) | 11,2 s | 27,4 s | Texto correto, palavra por palavra. Áudio curto paga o custo fixo de um bloco inteiro. |
| Silêncio de 2 h (WAV) | 7.200 s | 24,4 s | Sucesso, zero segmentos; valida a decodificação em blocos com memória constante. |
| Silêncio em WAV, MP3, M4A e MP4 | 2 s | < 0,1 s | Sucesso, zero segmentos. |
| MP4 inválido | — | — | Falha esperada com `invalid_media`. |
| Reenvio da mesma mídia | — | — | `reused: true`, mesmo `job_id`. |

## Suíte e qualidade de código

| Verificação | Resultado |
| --- | --- |
| `docker compose --profile test run --rm --no-deps -T test` | **196 testes aprovados**, sem rede. |
| `ruff check --select F,E9` em `src`, `tests` e `whisper-box.py` | Sem achados. |
| `whisper-box.py` em Python 3.8 (`py_compile`) | Aprovado, como no CI. |
| `doctor` real | `ready: true`, `image_current: atual` (imagem com o rótulo `whisper-box.source-digest`). |
| `docker inspect` do worker | `NanoCpus` 4×10⁹, `Memory` 4 GiB, `NetworkMode none`, `ReadonlyRootfs true`. |
| `doctor` com mais CPUs do que o Docker tem | Testado com Docker simulado: `next_step` `set_cpus` com o valor sugerido. |

## Comportamentos validados

Ensaios de 12 a 23/11/2026 no mesmo ambiente; o código envolvido não depende do modelo.

| Área | Verificação | Resultado |
| --- | --- | --- |
| Fila | Worker parado e reiniciado com um trabalho em execução | Recuperado; concluiu na tentativa 2, com a interrupção registrada. |
| Fila | Segundo worker no mesmo estado | Recusado com `worker_already_running`. |
| CLI | `wait --timeout 1` com trabalho em andamento | Código 2; o trabalho continuou e concluiu. |
| CLI | `result` de trabalho pendente | Código 4, sem anunciar artefatos. |
| CLI | Caminho com espaços e acentos | Aceito; deduplicação preservada. |
| CLI | Caminho POSIX com `:` e caminho de rede (UNC) | Recusados com `unsupported_path` (código 3). |
| CLI | `saida/<job_id>` removida e mídia reenviada | Novo `job_id` reprocessado; o antigo ficou `failed/output_lost`. |
| Limpeza | Sucesso verificado com retenção `delete` | `entrada/<job_id>/` removida (`input_removed`); reenvio devolve `reused: true`. |
| Limpeza | `purge` sem `--yes` / com `--yes` | Só lista / remove entrada, saída e registro; job inexistente devolve `job_not_found`. |
| Limpeza | Início do worker | `saida/.partial/` esvaziado (`partial_cleaned`). |
| Disco | `shutil.disk_usage` no container do painel | Idêntico ao disco do host (bind mount do Docker Desktop). |
| Painel | `python whisper-box.py painel` | Edge em modo app, perfil `.navegador/`, janela 380×640, `status: open`. |
| Painel | Captura real de áudio do sistema e do microfone, transcrever, abrir a pasta | Aprovada pelo usuário em 20/11/2026 (aceite, não medição). |
| Painel | `transcrever` com o worker parado | `503 worker_unavailable`; a gravação ficou em `entrada/.gravacoes/` para nova tentativa. |
| Painel | `POST /api/gravacoes` com `fuso_minutos: -180` na API real | Início e fuso gravados no `.meta`; valor inválido devolve `400 fuso_invalido`. O nome segue o horário local (testes). |
| Ajudante | Preflight com a origem do painel / token errado / origem estranha | `204` com CORS restrito / `403 token_invalido` / `403 origem_invalida`. |
| Análise | `tests/check_analise.py` com transcrição sintética | Citações de horário conferidas contra segmentos reais. |

## Comandos para reproduzir

```bash
docker compose build worker
docker compose --profile test run --rm --no-deps -T test
python whisper-box.py prepare
python tests/smoke.py --input "C:\Reunioes\gravacao.mp4"
WHISPER_BOX_CPUS=4 python whisper-box.py transcribe --input "C:\Reunioes\gravacao.mp4"   # medir: rtf e peak_memory_bytes em `logs`
```

Para repetir a recuperação: submeta uma mídia nova, rode `wait --timeout 1` com ela em andamento, pare e inicie o worker e aguarde o mesmo `job_id`; os metadados registram a tentativa 2 e uma interrupção.

## Limites desta validação

- Uma execução por configuração de CPU; a variação entre execuções não foi medida para o turbo.
- Sem WER: a qualidade foi avaliada por leitura, sem transcrição humana de referência.
- Sem ensaio em Linux/macOS como host, em ARM ou com GPU; o ajudante usa `xdg-open`/`open` nesses sistemas, cobertos só por testes.
- Não ensaiados de ponta a ponta: Chrome, gravações longas pelo painel, queda do navegador no meio da gravação, o limite de 2 GiB, Ctrl+C real contra `docker compose run`, caminhos UNC reais, queda de energia e restauração de backup.
- Não há garantia de prazo ou precisão para outras gravações: ruído, duração de fala e carga da máquina alteram os resultados.
