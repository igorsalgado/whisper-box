# Fluxos de execução — Whisper Box

Este documento descreve o comportamento implementado: três serviços Docker Compose permanecem ligados, com modelos carregados somente durante o trabalho. Uso do aplicativo no [README](../README.md), contratos HTTP em [painel-api.md](painel-api.md) e medições em [VALIDACAO.md](VALIDACAO.md).

## Inicialização e parada

| Ação | Serviços e processos |
| --- | --- |
| `prepare` | Constrói a imagem e prepara Whisper e Qwen, uma vez com internet. `WHISPER_BOX_SUMMARY=0` dispensa a preparação do Qwen. |
| `prepare-summary` | Reconstrói a imagem e prepara somente Qwen; exige internet para o primeiro download. Não reinicia os serviços. |
| `start` | Inicia worker, resumidor e servidor HTTP do painel. Não abre o navegador. |
| `painel` | Inicia os três serviços, abre a janela do navegador e mantém o ajudante local para abrir pastas. |
| `transcribe --input ...` ou `transcribe --job ...` | Garante worker e resumidor ativos; não inicia o servidor do painel nem abre navegador. Espera a transcrição, sem esperar o resumo. |
| `submit` | Só enfileira; exige worker disponível. Use `start` antes. |
| Fechar a janela / Ctrl+C no comando `painel` | Encerra o ajudante e a janela gerenciada; os serviços Docker e trabalhos enviados continuam. |
| `stop` | Para os três serviços. Fila, modelos, resumos e arquivos ficam preservados. Um trabalho interrompido será tratado na próxima inicialização. |

Verificar a integridade dos modelos na inicialização envolve leitura de disco, sem carregar os motores de inferência. O `doctor` verifica ambiente, imagem e modelo Whisper; não garante Qwen preparado. A disponibilidade da identificação aparece no objeto `resumo` da API do painel.

## Da gravação ao card

Fluxo de uma nova transcrição com fala e Qwen preparado:

```mermaid
flowchart TD
    A[Gravar no navegador] --> B[Enviar pedaços a cada 5 s]
    B --> C[Parar e Transcrever]
    C --> D[Fila local no SQLite]
    D --> E[Worker executa Whisper em processo filho]
    E --> F[Publica TXT, SRT, segmentos e metadados]
    F --> G[Encerra filho e libera RAM do Whisper]
    G --> H[Registra transcrição concluída]
    H --> I[Arquivos e ação de pasta disponíveis]
    H --> J[Resumidor detecta a conclusão]
    J --> K[Aguarda áudios pendentes e vaga de inferência]
    K --> L[Qwen gera título e tópicos]
    L --> M[Libera RAM e salva identificação no SQLite]
    M --> N[Painel atualiza o card]
    N --> O[Edição manual opcional pelo lápis]
```

O painel envia a gravação pela fila, sem chamar o worker por rede. O resumidor observa transcrições `succeeded` concluídas depois da sua ativação, a cada 3 s quando está livre. A geração automática funciona também para trabalhos enviados pela CLI e com a janela fechada, desde que os serviços continuem ativos.

O histórico anterior à ativação não é resumido em massa: **Gerar título** solicita apenas o item escolhido. Reenviar mídia já concluída pode reaproveitar o job existente; isso não cria uma nova conclusão nem força o resumo de um item antigo.

A lista faz `GET /api/transcricoes` a cada 3 s enquanto há transcrição ou resumo `queued`/`running`. Consultas GET apenas leem o estado/cache. A pasta e a transcrição ficam disponíveis independentemente do resumo; a conclusão da CLI não espera título e tópicos.

## Vaga compartilhada de inferência

Worker e resumidor montam o mesmo volume de estado. A trava `/state/inference.lock` impede que os dois modelos carreguem para inferência ao mesmo tempo. Não há Docker socket, serviço de LLM por HTTP ou coordenador adicional no host.

```mermaid
sequenceDiagram
    participant W as Worker
    participant S as SQLite
    participant M as Trava de inferência
    participant R as Resumidor
    W->>S: Assume próximo áudio (running)
    W->>M: Aguarda e adquire a vaga
    Note over W: Cria filho spawn e carrega Whisper
    W->>W: Transcreve e publica artefatos
    Note over W: Aguarda filho encerrar e liberar RAM
    W->>M: Libera a vaga
    W->>S: Registra succeeded
    R->>S: Descobre a conclusão quando está livre
    Note over R: Adia próximo resumo se houver áudio pendente
    R->>M: Aguarda e adquire a vaga
    Note over R: Copia GGUF para tmpfs e executa Qwen
    R->>R: Gera e seleciona título e tópicos
    Note over R: Encerra CLI e remove a cópia temporária
    R->>M: Libera a vaga
    R->>S: Salva se a origem ainda for automática
```

Áudios pendentes têm prioridade sobre o próximo resumo. Uma geração do Qwen já iniciada termina normalmente; um áudio enviado nesse intervalo aguarda a vaga. Uma nova submissão pode disputar a trava no mesmo instante em que um resumo começa; a exclusão permanece garantida. Cada fila tem um único consumidor.

`running` significa que o consumidor assumiu o trabalho; ele pode estar aguardando a vaga antes de carregar o modelo. O heartbeat continua ativo durante essa espera, e a API permanece disponível. Não há estimativa de término a partir de `progress_seconds`.

## RAM e persistência

| Componente | Em repouso | Durante o trabalho | Ao terminar |
| --- | --- | --- | --- |
| Worker | Supervisor, fila e heartbeat; sem Whisper residente. | Um filho `spawn` carrega o modelo com as threads do job. | Aguarda o filho sair; pesos e bibliotecas nativas são liberados antes do sucesso. |
| Resumidor | Observador da fila; sem Qwen residente. | Copia o GGUF para tmpfs, processa blocos com llama.cpp e consolida as notas. | Encerra processos, remove a cópia temporária e persiste o resultado. |
| Painel | Servidor HTTP e interface; sem modelos. | Recebe gravações e atende consultas/edições. | Continua disponível até `stop`. |

Os limites de 4 GiB do worker e 1,5 GiB do resumidor são tetos, não reservas. Liberar modelos reduz o uso entre trabalhos; o pico individual do Whisper continua semelhante. O custo é recarregar o Whisper em cada transcrição, mesmo em uma fila com vários áudios. O pequeno resource tracker de multiprocessing pode permanecer junto do supervisor, sem manter os pesos.

`saida/<job_id>/` contém apenas os artefatos verificados da transcrição. A tabela `summaries` de `jobs.sqlite` guarda estado, título/tópicos, origem, hash do texto e fingerprint da identificação. Os modelos instalados continuam no disco em `modelos/`; liberar RAM não os apaga nem exige novo download. GET, recarga de página e reinício não repetem uma geração já salva e válida.

O resumo tem versão e cache próprios. Alterar somente sua geração não muda a inferência ou a deduplicação do Whisper. `purge --yes`, exclusivamente sob pedido do usuário, remove o registro derivado junto do job; `--inputs-only` o preserva.

## Edição manual

```mermaid
flowchart LR
    A[Lápis no card concluído] --> B[Editar título e tópicos]
    B --> C{Ação}
    C -->|Cancelar| D[Descarta rascunho]
    C -->|Salvar| E[PUT do resumo e validação]
    E --> F[SQLite com origem manual]
    F --> G[Card mostra Editado por você]
```

Título obrigatório de até 80 caracteres; de 0 a 3 tópicos de até 120 caracteres, um por linha. Entradas fora dos limites são recusadas, sem truncar o texto editado. O formulário preserva rascunho, foco e seleção durante as consultas periódicas.

A edição não depende do Qwen e não altera os arquivos em `saida/`. Uma edição salva tem prioridade sobre uma geração pendente ou em andamento, inclusive após reiniciar e mudar o prompt. Se o modelo terminar depois, seu resultado não substitui a edição. **Cancelar** não grava.

## Falhas e retomada

| Situação | Comportamento |
| --- | --- |
| Texto vazio/sem fala | Resumo `skipped`; não carrega Qwen nem inventa assunto. |
| Qwen ausente ou recurso desativado, sem registro anterior | Resumo `unavailable`; transcrição e edição manual seguem disponíveis. Resultados salvos e válidos continuam visíveis. |
| Erro ou timeout do resumo | Erro fica em `resumo.error`, sem mudar o sucesso da transcrição. **Tentar novamente** solicita nova tentativa. |
| Espera da CLI acaba / janela fecha | Trabalho enviado continua nos serviços. Retome pelo mesmo `job_id`. |
| Worker interrompido | No início seguinte, recupera artefatos completos ou recoloca o trabalho na fila; até três tentativas totais. |
| Filho do Whisper falha | Supervisor encerra/recolhe o filho e limpa saídas parciais, sem tocar nos resultados publicados. O job registra a falha. |
| Resumidor interrompido | Recupera gerações `running` no início seguinte, com limite de duas tentativas totais por recuperação. |
| Dono da trava encerra | O SO libera a trava. A espera pode ser cancelada durante a parada. |

Títulos e tópicos são aproximados: até 6 palavras no título e até 3 tópicos de 8 palavras na geração automática. A seleção favorece termos da transcrição e pode usar palavras-chave como título alternativo quando o modelo produz algo genérico. Essa identificação não substitui uma ata revisada ou a análise por agente sob pedido, salva separadamente em `analises/`.

## Onde conferir

- [API do painel](painel-api.md): rotas, estados, edição e proteções HTTP.
- [Validação](VALIDACAO.md): medições de RAM/tempo e limites dos ensaios.
- [Guia de desenvolvimento](../AGENTS.md): invariantes, testes e regras de dados.
- [README — Referência](../README.md#referência): comandos, saída JSON e códigos de retorno.

`python whisper-box.py logs` consulta o worker; `docker compose logs --tail 30 resumidor` consulta o resumidor. Eventos de inferência mostram espera, aquisição e liberação da vaga, sem registrar falas, títulos ou tópicos.
