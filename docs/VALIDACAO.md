# Validação — Whisper Box 1.1

Evidências do estado atual: motor `large-v3-turbo` (pipeline 0.2.0), 4 CPUs por padrão. Nenhuma fala, gravação ou transcrição real está neste documento; relatórios brutos ficam em `logs/`, `entrada/` e `saida/`, fora do Git.

O comportamento atual dos serviços, filas e processos está em [fluxos.md](fluxos.md). As medições históricas abaixo indicam suas datas; a seção [Otimização de RAM](#otimização-de-ram--21122026) registra a mudança para liberar os modelos ao terminar.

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
- **Carga do modelo:** de 24 a 52 s entre `job_started` e `model_loaded` na implementação medida em novembro (varia com o cache de disco). Desde a otimização de 21/12, cada transcrição carrega o modelo em processo próprio e o libera ao terminar.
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
| `docker compose --profile test run --rm --no-deps -T test` | **227 testes aprovados**, sem rede (atualização de 21/12/2026). |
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

## Título e tópicos locais — 21/12/2026

Executor independente do Whisper: Qwen3 0.6B Q4_0, GGUF de 428.970.080 bytes, revisão `afe8ad3577aa22500b3cd1c880f153b3b0e1cae8`, SHA-256 `da2572f16c06133561ce56accaa822216f2391ef4d37fba427801cd6736417d4`. Runtime llama.cpp b6500, commit `a7a98e0fffed794396b3fbad4dcdbbc184963645`, compilado em CPU. Nenhuma alteração no modelo, nos parâmetros ou na deduplicação do Whisper.

Configuração final: contexto de 4.096 tokens, blocos de até 3.200 bytes, batch 256, microbatch 64, 2 threads, cache KV q8_0, flash attention, temperatura 0,2 e semente 42. Até 256 tokens por resposta JSON e orçamento de 600 s para o conjunto das inferências, além da preparação temporária do modelo. Textos longos passam por divisão e consolidação; o final não é truncado. A seleção compara as notas com termos do texto completo e usa um título de palavras-chave quando a resposta é genérica.

O limite do novo container é **1,5 GiB**, com swap igual e 2 CPUs. A cópia temporária do GGUF no tmpfs conta nesse limite e é removida ao terminar ou falhar; o modelo não fica carregado na espera. Worker segue com 4 GiB e 4 CPUs. Ambos executam sem rede, com raiz somente leitura e sem capabilities; o resumidor lê modelos e resultados somente leitura e grava apenas no estado e no tmpfs.

| Ensaio | Evidência |
| --- | --- |
| Transcrição sintética concluída, sem solicitar resumo | O observador detectou `succeeded`, gerou com o Qwen real e persistiu automaticamente. Execução final: 32,080 s incluindo ativação/verificação, pico 1.149.366.272 bytes. Uma execução anterior, com leitura mais lenta do modelo, levou 231,426 s. |
| Texto autorizado de reunião de aproximadamente 27 min | Ensaio final completo: 202,139 s, pico 1.119.383.552 bytes, integridade original preservada e título curto com termos concretos do texto. A seleção determinística foi reaplicada às notas reais para incluir a última revisão da lista de palavras comuns. |
| Whisper real sobre silêncio sintético de 2 s | 109,284 s incluindo carga do modelo, pico 2.292.486.144 bytes, `no_speech: true`, saída verificada e resumo `skipped`. Estado, entrada e saída de teste isolados. |
| Painel em 320, 380 e 560 px, temas claro/escuro | Sem rolagem horizontal; ações de pelo menos 44 px; título, tópicos e pasta disponíveis. |
| Edição manual com consulta periódica ativa | Rascunho, foco e seleção preservados; cancelar não grava; salvar persiste após recarga e reinício do servidor. Edição durante inferência vence o resultado automático. |
| Texto semelhante a HTML na edição | Exibido literalmente; nenhum elemento ou script injetado. Host, Origin, cabeçalho obrigatório e limites cobertos por chamadas HTTP reais da suíte. |
| Captura no navegador de teste | Fluxo Gravar → Parar → Transcrever até HTTP 202 com streams sintéticos de oscilador/canvas; não representa nova captura dos dispositivos físicos. |
| Contratos e compatibilidade | 220 testes em Docker sem rede; wrapper compilado em Python 3.8. Cache, retomada limitada, falha, timeout, ausência de modelo, edição manual e exclusão de registros derivados cobertos. |
| Aplicação da imagem final no desenvolvimento | `doctor` com `ready: true` e imagem `atual`; worker e painel saudáveis, sete jobs anteriores preservados. `result --job` da referência continua com código 0. Somente o ensaio autorizado foi incorporado ao histórico; os demais não foram resumidos em massa. |
| Serviços ociosos após aplicação | Worker 14,49 MiB, resumidor 15,98 MiB e painel 15,86 MiB em `docker stats`; o limite do Whisper continua 4 GiB. Porta do painel somente em `127.0.0.1:8765`. |

O mapeamento repetido do GGUF diretamente no bind mount do Windows foi lento: em uma entrada sintética curta, carga de 61,3 s e total de 63,0 s; com `--no-mmap`, 22,5 s e 25,0 s. A implementação copia uma vez por reunião para tmpfs e compartilha essa cópia entre as chamadas. A preparação ainda custa tempo de leitura no Docker Desktop; não há promessa de resposta imediata.

Limites: somente um texto real de reunião foi autorizado para este recurso. O modelo pode gerar termos genéricos ou incorretos, e os tópicos são pistas, sem garantia de fidelidade de uma ata. Há edição manual para corrigir. Os tempos variam com carga, cache e comprimento; não foi medido throughput sustentado de várias reuniões nem concorrência com uma transcrição longa ativa. Nenhum texto ou áudio foi enviado a serviços externos; somente o download inicial do modelo exigiu rede. Evidências detalhadas e capturas permanecem em `tmp/summary/`, ignorado pelo Git.

## Otimização de RAM — 21/12/2026

O container do worker agora mantém um supervisor leve com heartbeat e fila; a inferência usa um processo filho `spawn` por job. O supervisor espera esse processo encerrar antes de registrar sucesso e liberar a vaga de inferência. Bibliotecas nativas, alocações e pesos deixam de ficar residentes entre trabalhos. O Qwen mantém a execução sob demanda que já tinha.

Uma trava `flock` em `/state/inference.lock` serializa Whisper e Qwen entre containers. O próximo resumo espera áudios pendentes, sem interromper uma geração já iniciada. Esperar a trava não bloqueia o heartbeat nem a API; a espera pode ser cancelada na parada, e o SO libera a trava se o dono for encerrado. Os limites de memória/CPU, a ausência de rede e as montagens de dados permanecem iguais.

Ensaio antes/depois com o **Whisper real** e o mesmo WAV de silêncio sintético de 2 s, em containers isolados de 4 CPUs/4 GiB. Medição de memória pelo cgroup, com working set calculado como uso menos `inactive_file`, conforme a métrica exibida pelo Docker. O container de medição também contém o pequeno processo do ensaio em ambos os casos.

| Métrica | Versão anterior | Versão otimizada |
| --- | --- | --- |
| RAM após concluir, mantendo o worker vivo | 2.339.729.408 bytes (**2,18 GiB**) | 43.556.864 bytes (**41,54 MiB**) |
| Pico durante o ensaio | 2.340.544.512 bytes | 2.367.930.368 bytes |
| Tempo do job, incluindo carga | 63,970 s | 38,379 s |
| Saída completa, silêncio detectado e worker saudável | Sim | Sim |
| Configuração/fingerprint da inferência | Mesma configuração | Mesma configuração, pipeline `0.2.0` |

Redução de **98,14% da RAM residente após o trabalho** neste ensaio. O pico do próprio Whisper não diminuiu; o ganho é devolver a RAM e impedir a sobreposição com o Qwen. Uma execução por versão, com cache de disco variável: a diferença de tempo não demonstra aceleração. A versão otimizada volta a pagar a carga do modelo em cada transcrição, inclusive em filas com vários áudios.

Ensaio adicional com observador e Qwen reais e texto sintético: resumo ficou `queued` enquanto havia áudio pendente, sem processo `llama-cli`; ao encerrar a pendência, gerou automaticamente em 39,836 s totais. Pico de 1.151.512.576 bytes e uso após concluir de 36.036.608 bytes (**34,37 MiB**, incluindo o processo do ensaio). A cópia temporária do GGUF foi removida e o observador permaneceu vivo.

Testes adicionais verificam progresso do filho, saída por erro, falha nativa, encerramento do filho na interrupção do supervisor, exclusão real entre processos, liberação da trava após morte do dono, cancelamento da espera e heartbeat/recuperação do worker enquanto aguarda o Qwen. Parâmetros, threads do job, modelo e deduplicação foram preservados; não houve alteração da inferência que exigisse outro `pipeline_version`.

Aplicação no desenvolvimento com filas vazias e backup consistente de SQLite: worker e painel saudáveis, `doctor` pronto com imagem atual, 7 transcrições e 2 resumos preservados por comparação com o backup (payloads e fingerprints incluídos). `result` da referência continua com código 0. Serviços ociosos após aplicação: worker 14,71 MiB, resumidor 16,30 MiB e painel 17,72 MiB, aproximadamente 49 MiB no total. O worker pode manter um pequeno resource tracker após o primeiro processo filho; os pesos e bibliotecas de inferência ficam no filho encerrado.

Os três containers leves permanecem ligados para atender a fila/painel. Parar containers inteiros economizaria apenas dezenas de MiB no estado ocioso medido e exigiria um coordenador adicional no host. O uso total mostrado pelo Windows para a VM do Docker pode incluir cache e outros containers; esta mudança não reinicia WSL, não limpa caches globais e não altera outros projetos. Evidências e logs sintéticos em `tmp/memory/`, ignorados pelo Git.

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
