# Whisper Box

Grave uma reunião, encontre a transcrição pelo título e abra a pasta com o texto. Tudo roda **localmente**, em Docker: **Whisper large-v3-turbo** para transcrever e **Qwen3 0.6B** para um título e poucos tópicos. Sem API externa, sem chave, sem custo por uso e, depois da preparação inicial, sem internet.

| Gravar | Gravando |
| :---: | :---: |
| <img src="docs/imagens/gravar.png" alt="Tela Gravar do painel" width="260"> | <img src="docs/imagens/gravando.png" alt="Gravação em andamento, com níveis de áudio e cronômetro" width="260"> |
| **Transcrições** | **Logs** |
| <img src="docs/imagens/transcricoes.png" alt="Transcrições com título, tópicos, estado, pasta e edição manual" width="260"> | <img src="docs/imagens/logs.png" alt="Tela de diagnóstico e eventos da sessão" width="260"> |

- [Instalação com IA](#instalação-com-ia-recomendado): cole um prompt no seu agente e ele instala tudo.
- [Para quem usa](#para-quem-usa): instalar, gravar, transcrever.
- [Para agentes](#para-agentes): prompt operacional da CLI (é o que o `CLAUDE.md` importa).
- [Fluxos de execução](docs/fluxos.md): serviços, filas, modelos sob demanda e edição manual.
- Desenvolvimento: [AGENTS.md](AGENTS.md).

---

# Para quem usa

## Como funciona

1. **Gravar:** o painel, uma janela pequena do Edge ou do Chrome, grava o áudio do sistema e, se você quiser, o microfone.
2. **Transcrever:** ao clicar em **Transcrever**, a gravação entra numa fila local. O motor ([faster-whisper](https://github.com/SYSTRAN/faster-whisper) com o `large-v3-turbo` em CPU) detecta o idioma e gera o texto, sem nenhum agente envolvido.
3. **Encontrar a reunião:** depois da transcrição, o Qwen3 0.6B local gera um título e até três tópicos bem curtos na aba **Transcrições**. **Abrir pasta** mostra `saida/<job_id>/` com o texto com horários, a legenda SRT, os segmentos e os metadados.

O mesmo motor transcreve arquivos de áudio ou vídeo que você já tem (mp4, mp3, m4a, wav…) pela linha de comando, e um agente de código (Claude Code, Codex etc.) pode operá-lo por você: veja [Para agentes](#para-agentes).

```mermaid
flowchart LR
    A[Gravação na fila] --> B[Whisper transcreve]
    B --> C[Libera RAM do Whisper]
    C --> D[Transcrição disponível]
    D --> E[Qwen gera título e tópicos]
    E --> F[Libera RAM do Qwen]
    F --> G[Card atualizado no painel]
```

O resumo aguarda áudios pendentes antes de iniciar; uma geração já ativa termina normalmente. A transcrição pode ser aberta enquanto o resumo aguarda ou é gerado. Veja os [fluxos completos](docs/fluxos.md).

## Requisitos

- Windows (validado), Linux ou macOS. A captura do áudio do sistema exige Chrome ou Edge.
- [Python 3.8+](https://www.python.org/downloads/), sem pacotes extras: o wrapper usa só a biblioteca padrão.
- [Docker](https://docs.docker.com/get-started/get-docker/) com engine Linux (no Windows e no macOS, o Docker Desktop). O FFmpeg já vem dentro da imagem.
- Cerca de **2,1 GB** de download uma única vez (Whisper e Qwen), até **4 GiB de RAM** para o worker e **1,5 GiB** para o resumidor, além de espaço em disco para as gravações. O resumidor usa 2 CPUs e não altera os limites do Whisper. Esses valores são tetos, não reservas de RAM. Whisper e Qwen processam um de cada vez e liberam os modelos ao terminar; os observadores ociosos usam apenas dezenas de MiB.
- CPU: 4 núcleos por padrão (`WHISPER_BOX_CPUS`; o `doctor` avisa se o Docker tiver menos). Com 4 CPUs, a transcrição leva cerca de três quartos da duração da gravação.

## Instalação com IA (recomendado)

Você não precisa digitar nenhum comando. Abra um agente de código (Claude Code, Codex, Cursor ou similar) num terminal, na pasta onde quer instalar, e **cole o prompt abaixo**. O agente clona o projeto, confere o ambiente e instala o que faltar, sempre pedindo permissão antes de instalar programas ou baixar o modelo. No fim, ele abre o painel.

```text
Instale o Whisper Box neste computador para mim.

1. Clone https://github.com/igorsalgado/whisper-box (ou use o clone que já existir nesta pasta) e trabalhe na raiz dele.
2. Leia o README.md inteiro, principalmente a seção "Para agentes", e siga as regras e a seção "Instalação a pedido do usuário".
3. Antes de instalar qualquer programa (Python, Docker) ou de rodar o prepare (download de cerca de 2,1 GB), me explique o que vai fazer e peça minha permissão.
4. Rode python whisper-box.py doctor até "ready": true, resolvendo o next_step que ele indicar.
5. No fim, abra o painel com python whisper-box.py painel em segundo plano e me explique como gravar a primeira reunião.

Não grave nem transcreva nada sem eu pedir.
```

- **Tempo:** com Python e Docker já instalados, de 10 a 20 minutos, quase todo no download do modelo. Instalar o Docker Desktop pode exigir administrador, WSL 2 e reiniciar o computador.
- **Se precisar reiniciar:** abra o agente na mesma pasta e cole o prompt de novo. Ele reaproveita o clone e continua de onde parou.
- **Depois:** para abrir o painel de novo, rode `python whisper-box.py painel` na pasta do projeto ou peça ao agente "abra o painel do Whisper Box".

## Instalação manual

```bash
git clone https://github.com/igorsalgado/whisper-box.git
cd whisper-box
python whisper-box.py doctor     # 1. diagnostica o ambiente e diz o que falta
python whisper-box.py prepare    # 2. uma vez, com internet: constrói a imagem e prepara os dois modelos
python whisper-box.py painel     # 3. abre o painel
```

- O `doctor` aponta um `next_step` (instalar ou iniciar o Docker, por exemplo). Resolva e repita até `"ready": true`.
- O `prepare` só é necessário na primeira vez. Depois dele, nada mais usa a internet.
- Use sempre o mesmo clone: o modelo, a fila e os resultados ficam nele.

## Usar o painel

`python whisper-box.py painel` sobe worker, resumidor e servidor do painel, abre a janela (380×640, perfil próprio em `.navegador/`) e fica rodando enquanto ela estiver aberta. Fechar a janela ou Ctrl+C encerra só o ajudante; os três serviços Docker continuam em segundo plano.

1. **Gravar:** clique em **Gravar**. No seletor do navegador, escolha **Tela inteira** e marque **Compartilhar áudio do sistema**. O interruptor ao lado do medidor **Microfone** liga ou desliga a sua voz (antes de começar). Dá para pausar e retomar. A gravação é enviada em pedaços de 5 s; mantenha a janela aberta.
2. **Parar e transcrever:** clique em **Parar** e depois em **Transcrever**, ou em **Descartar gravação** (com confirmação). O idioma é detectado automaticamente.
3. **Acompanhar:** na aba **Transcrições**, cada item mostra Na fila, Processando, Concluída ou Falhou. Depois de concluir, aparece “Gerando título e tópicos…” e, em seguida, o assunto da reunião e até três tópicos. O resumo é aproximado e automático; serve para reconhecer a reunião. A transcrição e a pasta já ficam disponíveis durante essa geração. Cada transcrição carrega o modelo em um processo próprio, que encerra ao terminar para liberar RAM.
4. **Abrir a pasta:** numa transcrição concluída, **Abrir pasta** abre `saida/<job_id>/` no gerenciador de arquivos. Fora da janela criada pelo comando, o botão vira **Copiar caminho**.
5. **Logs:** a aba mostra o diagnóstico (motor, modelo, navegador, disco) e os eventos da sessão, com botão para copiar. Nada ali contém áudio ou texto da reunião.

Atalhos: **Espaço** grava, pausa ou retoma (na aba Gravar); **Alt+1/2/3** alternam entre Gravar, Transcrições e Logs; **Esc** fecha a confirmação de descarte. O modo demonstração (`http://127.0.0.1:8765/?demo=gravar|gravando|pausado|parado|transcricoes|logs`) usa dados fictícios e não grava nem envia nada; os prints acima vêm dele.

### Títulos e tópicos locais

O título tem até 6 palavras; cada tópico, até 8. O Qwen3 0.6B Q4_0 lê somente o texto, sem raciocínio prolongado, com llama.cpp em um serviço Docker separado e sem rede. O resumidor acompanha a fila a cada 3 segundos quando está livre e inicia a geração após uma transcrição concluída. Reuniões longas são divididas e consolidadas; a geração pode levar alguns minutos. Whisper e Qwen compartilham uma vaga de inferência: um modelo espera o outro liberar a RAM antes de carregar. Áudios pendentes têm prioridade sobre o próximo resumo; uma geração já iniciada termina normalmente. O modelo é carregado sob demanda e liberado ao terminar. O resultado é salvo no volume de estado e reaproveitado ao reabrir o painel. Texto vazio não gera assunto inventado, e falha no resumo não altera a transcrição.

Para facilitar a identificação com esse modelo pequeno, a seleção favorece notas que usam termos da própria transcrição. Quando o título do modelo fica genérico, a alternativa é um título de palavras-chave extraídas do texto. Os tópicos continuam sendo pistas aproximadas sobre a conversa.

Para uma instalação existente, prepare apenas o modelo novo com `python whisper-box.py prepare-summary` (cerca de 429 MB, com internet; também reconstrói a imagem) e depois reinicie os serviços com `stop` e `start`. Peça autorização antes desse download ao operar como agente. Novas instalações usam `prepare`, que prepara os dois modelos. Se quiser somente transcrever, defina `WHISPER_BOX_SUMMARY=0` antes da preparação e da inicialização.

O histórico não é resumido em massa: use **Gerar título** no item desejado. **Tentar novamente** repete uma geração com falha. Durante a geração, a página se atualiza automaticamente. Sem o modelo, permanece a identificação anterior.

Para ajustar o resultado, clique no **lápis** do card: edite o título e os tópicos (um por linha) e escolha **Salvar** ou **Cancelar**. A edição permite título de até 80 caracteres e até 3 tópicos de até 120 caracteres; pode deixar os tópicos vazios. Funciona mesmo sem o modelo local e aparece como **Editado por você**. A geração automática nunca sobrescreve uma edição salva.

> **Consentimento:** gravar uma reunião exige a ciência dos participantes. A responsabilidade é de quem grava.

## Serviços e uso de memória

São três containers do Docker Compose. Eles permanecem ligados para receber trabalhos e servir o painel; os processos que carregam os modelos são iniciados sob demanda e encerrados depois do trabalho.

| Serviço | Trabalho sob demanda | CPUs / teto de RAM |
| --- | --- | --- |
| `worker` | Um processo filho do Whisper por transcrição; encerra antes de registrar sucesso. | 4 configuráveis / 4 GiB |
| `resumidor` | Qwen local para os resumos pendentes; libera processos e cópia temporária do modelo ao terminar. | 2 / 1,5 GiB |
| `painel` | API HTTP e interface; não carrega modelos. | 0,5 / 256 MiB |

Os tetos não são reservas. Whisper e Qwen compartilham uma trava: apenas um modelo processa por vez. O Whisper volta a carregar em cada transcrição, inclusive quando há vários áudios na fila; esse é o custo de liberar a RAM entre trabalhos.

No ensaio de 21/12/2026, os três serviços ociosos somaram cerca de **49 MiB**. Em um teste isolado com Whisper real, o uso após concluir caiu de **2,18 GiB para 41,54 MiB**; o pico durante a transcrição permaneceu semelhante. Valores medidos, sem garantia para outras máquinas: [metodologia e resultados](docs/VALIDACAO.md#otimização-de-ram--21122026).

Para desligar os três serviços, rode `python whisper-box.py stop`. A fila, os modelos, os resumos e os arquivos ficam preservados; `start` ou `painel` os iniciam novamente. Abrir/fechar a janela não liga/desliga os containers a cada trabalho. O [fluxo de inicialização e parada](docs/fluxos.md#inicialização-e-parada) detalha cada comando.

## Onde ficam os arquivos

| Local | Conteúdo |
| --- | --- |
| `saida/<job_id>/` | `transcricao.txt` (texto com horários), `transcricao.srt`, `segmentos.jsonl`, `metadados.json` e `manifest.json` (hashes de integridade). |
| `entrada/<job_id>/` | Cópia da mídia enviada à fila, **apagada depois da transcrição concluída e verificada** (veja “Limpeza”). |
| `entrada/.gravacoes/` | Gravações do painel ainda não enviadas (`.part`). |
| `analises/<job_id>/analise.md` | Resumo, decisões e tarefas feitos por um agente a partir do texto, sob pedido. |
| `modelos/` | Whisper `large-v3-turbo`, com revisão e hashes em `manifest.json`, e Qwen em `resumo/`, com revisão e SHA-256 fixados em `summary_model.py`. |
| `.navegador/` | Perfil da janela do painel. |
| Volume Docker `whisper-box_state` | Fila SQLite, sinal de saúde, travas de worker/resumidor/inferência e marcadores de ativação e retenção. |
| `jobs.sqlite`, tabela `summaries`, no mesmo volume | Títulos, tópicos e estados da geração; separados dos arquivos verificados em `saida/`. |

Nada disso vai para o Git.

### Limpeza

- **Cópia de entrada:** depois que a transcrição termina e o resultado é verificado, o worker apaga `entrada/<job_id>/` e mantém `saida/<job_id>/`. **Numa gravação do painel, essa cópia é o único exemplar do áudio.** Arquivos enviados pela linha de comando continuam intactos onde estavam. Transcrições com falha mantêm a entrada. Para mudar, defina `WHISPER_BOX_INPUT_RETENTION` antes de `start`: `delete` (padrão), `keep` (nunca apaga) ou `<N>d` (apaga após N dias, verificando a cada hora); valor inválido equivale a `keep`.
- **Automática:** tentativas incompletas (`saida/.partial/`) são descartadas, e gravações abandonadas em `entrada/.gravacoes/` somem depois de `WHISPER_BOX_STAGING_DAYS` dias (padrão 7).
- **Sob demanda:** `python whisper-box.py purge --job ID` (ou `--older-than DIAS [--status failed|succeeded]`) **só lista** o que seria removido; `--yes` apaga entrada, saída, registro e seu título/resumo salvo. `--inputs-only` remove só a cópia de entrada e preserva o resumo. Trabalhos de transcrição na fila ou em andamento são recusados.
- **Disco:** a aba **Logs** mostra o espaço livre, e a aba **Gravar** avisa abaixo de `WHISPER_BOX_DISK_WARN_GIB` GiB (padrão 5), sem impedir a gravação.
- `saida/` nunca é apagada automaticamente. Em Linux, os arquivos criados pelo container pertencem ao `root`, e removê-los pode exigir `sudo`.

## Privacidade e segurança

- Captura e transcrição são **100% locais**: o áudio nunca sai da máquina e nenhuma API de transcrição em nuvem é usada.
- O worker roda sem rede (`network_mode: none`), sem capabilities (`cap_drop: ALL`, `no-new-privileges`) e com o sistema de arquivos do container somente leitura; só escreve no volume de estado, em `entrada/` e em `saida/`. Apenas o `prepare` usa internet.
- O painel é o único serviço com rede e só escuta em `127.0.0.1` (porta 8765, ou `WHISPER_BOX_PAINEL_PORT`). Valida `Host` e `Origin`, sem capabilities e com sistema de arquivos somente leitura.
- Um agente pode analisar o **texto** (ata, resumo, decisões) quando você pedir; só a transcrição pedida é lida, e o áudio nunca é enviado.

## Limitações

- Sem identificação de falantes. O título e os tópicos do painel servem para identificação rápida. Uma análise detalhada ou ata continua sendo feita por um agente, sob pedido, pela skill `whisper-box-analise` (ou pela receita do [AGENTS.md](AGENTS.md)): “resuma a reunião de ontem” gera `analises/<job_id>/analise.md`.
- A captura exige Chrome ou Edge; Firefox e Safari não capturam o áudio do sistema, e no macOS ele é limitado.
- Uma gravação do painel tem no máximo 2 GiB. Fechar a janela no meio perde os últimos segundos ainda não enviados.
- A transcrição é automática: nomes próprios, siglas, ruído e falas simultâneas podem exigir revisão. O áudio é processado em blocos de cinco minutos, e a fronteira pode cortar uma palavra. Silêncio gera texto vazio (`no_speech: true`); mídia sem áudio falha.
- Um trabalho por vez, em CPU (`int8`, sem GPU), em fila FIFO. Se o worker cair, o arquivo recomeça do zero, com até três tentativas automáticas.
- Validado em Windows com Docker Linux amd64; Linux, macOS e ARM ainda sem ensaio completo.

## Mais detalhes

[docs/fluxos.md](docs/fluxos.md) (execução e ciclo de memória) · [docs/VALIDACAO.md](docs/VALIDACAO.md) (medições) · [docs/painel-api.md](docs/painel-api.md) (API do painel) · [CHANGELOG.md](CHANGELOG.md). Transcrição: [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [CTranslate2](https://github.com/OpenNMT/CTranslate2), [PyAV](https://pyav.org/docs/stable/) e [mobiuslabsgmbh/faster-whisper-large-v3-turbo](https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo). Identificação: [Qwen3 0.6B em GGUF](https://huggingface.co/ggml-org/Qwen3-0.6B-GGUF) e [llama.cpp](https://github.com/ggml-org/llama.cpp). Cada componente mantém sua licença. O Whisper Box é distribuído sob a licença [MIT](LICENSE).

---

# Para agentes

> **Esta seção é um prompt.** Se você é um agente de código (Claude Code, Codex, Cursor ou similar), os textos abaixo são as suas instruções para operar este projeto pela CLI. Siga-os do início ao fim. Para alterar o projeto, siga o [AGENTS.md](AGENTS.md).
>
> Humano: para instalar, cole no seu agente o prompt de [Instalação com IA](#instalação-com-ia-recomendado). Para transcrever um arquivo que você já tem, diga **“Clone https://github.com/igorsalgado/whisper-box, leia o README e transcreva uma gravação minha.”**

## Sua missão

Transcrever gravações de áudio ou vídeo do usuário **localmente**, com Docker, e devolver os caminhos dos arquivos gerados: TXT com horários, legenda SRT, segmentos JSONL e metadados JSON.

O motor (faster-whisper com `large-v3-turbo`, CPU, `int8`; português por padrão na CLI), a fila, a deduplicação e a recuperação de falhas já estão prontos dentro da imagem Docker, inclusive o FFmpeg, embutido no PyAV, que decodifica mp4, mp3, m4a, wav e outros formatos. O host não precisa de FFmpeg nem de bibliotecas Python. Seu trabalho é **preparar o ambiente, pedir o arquivo, executar um comando e reportar o resultado**. Depois da preparação, tudo roda offline, sem API, chave ou custo de tokens.

## Regras invioláveis

1. Use somente `whisper-box.py`. Não escreva código de transcrição, não instale faster-whisper/FFmpeg no host e não crie scripts `.ps1`/`.sh`.
2. Peça permissão ao usuário antes de instalar software no sistema (Python, Docker) e antes dos downloads iniciais (`prepare`, cerca de 2,1 GB; `prepare-summary`, cerca de 429 MB).
3. **Captura e transcrição são locais:** nunca envie a gravação (áudio ou vídeo) para fora da máquina nem use APIs de transcrição em nuvem. A **análise do texto** (resumo, ata, decisões, tarefas) por você é permitida, mas só quando o usuário pedir e usando apenas o conteúdo necessário.
4. Não mova, renomeie ou apague o arquivo original do usuário.
5. Não rode `docker compose down -v` e não apague `entrada/`, `saida/`, `modelos/` ou volumes para “corrigir” falhas. Disco se libera só com `purge` (regra 10) e com a limpeza automática.
6. Não rode `prepare` a cada reunião; ele é feito uma única vez.
7. Leia stdout como JSON e stderr como diagnóstico, em canais separados. Nunca use `2>&1` ao interpretar a resposta.
8. Não cole a transcrição na conversa, a menos que o usuário peça resumo, ata ou análise.
9. Não suba o painel (`painel`) por conta própria: ele é a interface do humano e bloqueia até a janela fechar. Rode-o só se o usuário pedir (o prompt de instalação pede), em segundo plano.
10. **`purge --yes` só a pedido explícito do usuário.** Ele apaga entrada, saída e registro de forma irreversível. Fora disso, use `purge` sem `--yes` (só lista) e mostre o resultado. Nunca use `purge` para “corrigir” falhas.

## Instalação a pedido do usuário

Quando o usuário pedir para **instalar** (por exemplo, colando o prompt de “Instalação com IA”), o objetivo é deixar o ambiente pronto e o painel aberto, sem transcrever nada:

1. Execute os passos 0, 1 e 2 abaixo, nessa ordem, até o `doctor` devolver `"ready": true` com `next_step.code` igual a `ask_for_recording`. Peça permissão antes de cada instalação de software e antes do `prepare` (regra 2), explicando em uma frase o que cada um faz.
2. Se uma instalação exigir reinício ou administrador e você não puder concluir, entregue ao usuário o comando exato e diga para, depois, abrir o agente na mesma pasta e colar o prompt de novo. Não crie outro clone: os passos são idempotentes.
3. Com o ambiente pronto, abra o painel **em segundo plano**, porque o comando bloqueia até a janela fechar: `python whisper-box.py painel` (o pedido explícito previsto na regra 9). Confirme em stdout `{"status": "open", "painel_url": ...}`. Se vier `browser_not_found`, informe a URL `http://127.0.0.1:8765/` e explique que, fora da janela própria, **Abrir pasta** vira **Copiar caminho**.
4. Não vá para o passo 3 (pedir gravação), a menos que o usuário peça uma transcrição.
5. Responda com:
   - o que foi instalado e a pasta do projeto (`project_root` do `doctor`);
   - como gravar: **Gravar**, escolher **Tela inteira**, marcar **Compartilhar áudio do sistema** e, ao terminar, **Parar** e **Transcrever**;
   - onde ficam as transcrições: aba **Transcrições** e **Abrir pasta** (`saida/<job_id>/`);
   - como reabrir o painel: `python whisper-box.py painel` na pasta do projeto;
   - que gravar uma reunião exige a ciência dos participantes.

## Passo 0 — Obter o projeto

Se o repositório ainda não estiver na máquina, clone-o e trabalhe na raiz:

```bash
git clone https://github.com/igorsalgado/whisper-box.git
cd whisper-box
```

Reutilize sempre o mesmo clone: o modelo, a fila e os resultados ficam nele, e um clone novo exige preparar tudo de novo.

## Passo 1 — Garantir Python 3.8+

Teste, nesta ordem, até um responder 3.8 ou superior: `python --version`, `python3 --version` e, no Windows, `py -3 --version`. Nos exemplos abaixo, `python` é o interpretador encontrado.

Se nenhum existir, peça permissão e instale:

| Sistema | Comando |
| --- | --- |
| Windows | `winget install -e --id Python.Python.3.12` |
| macOS | `brew install python` |
| Linux | `sudo apt install python3` / `sudo dnf install python3` (conforme a distribuição) |

Nenhum `pip install` é necessário.

## Passo 2 — Diagnosticar e corrigir o ambiente

```bash
python whisper-box.py doctor
```

A resposta é um JSON com `ready`, `platform`, `project_root`, `checks` e **um** `next_step`. Execute o passo indicado e rode `doctor` de novo, até `"ready": true`.

| `next_step.code` | O que você faz |
| --- | --- |
| `install_docker` / `install_compose` | Explique e peça permissão (`requires_user_approval: true`). Instale com o comando de `next_step.action`. Pode exigir administrador, WSL 2 ou reinício; se você não puder executar, entregue a instrução ao usuário e aguarde. |
| `start_docker` | Inicie o Docker conforme `action`, aguarde até cerca de 2 minutos e rode `doctor` de novo. |
| `prepare` | Avise que serão baixados cerca de 2,1 GB uma única vez, com internet (Whisper e Qwen). Com o ok, execute `python whisper-box.py prepare` (vários minutos). Se `checks.model.detail` indicar outro modelo instalado, o `prepare` o substitui. Para preparar só o Qwen em uma instalação existente, use `prepare-summary` (429 MB). |
| `set_cpus` | O Docker tem menos CPUs que `WHISPER_BOX_CPUS` (padrão 4) ou o valor é inválido (`requires_user_approval: false`). Grave a linha de 
ext_step.action` no arquivo `.env` da raiz (crie se não existir) e rode `doctor` de novo. |
| `rebuild` | A imagem está defasada em relação ao código local (`requires_user_approval: false`). Execute o comando de `next_step.action` (`python whisper-box.py stop` e o `docker compose build ... worker` indicado) e rode `doctor` de novo. |
| `ask_for_recording` | Ambiente pronto. Vá ao passo 3. |

Recursos: o worker usa até **4 CPUs e 4 GiB de RAM** por padrão, sem GPU. O número de CPUs é configurável (`WHISPER_BOX_CPUS`, na Referência); a memória não.

## Passo 3 — Pedir a gravação ao usuário

Se o caminho ainda não estiver na conversa, pergunte:

> Qual gravação devo transcrever? Envie o caminho completo do arquivo — por exemplo `C:\Reunioes\call.mp4` ou `/home/voce/Reunioes/call.mp4`. Aceito vídeo ou áudio (mp4, mp3, wav, m4a…). A gravação precisa estar finalizada. Vou transcrever em português, a menos que você prefira inglês, espanhol ou detecção automática.

- O arquivo precisa estar **no computador que roda o Docker**. Se o usuário anexou o arquivo e ele existe localmente, use esse caminho; senão, peça o caminho local.
- Caminhos com espaços e acentos são aceitos. Caminhos POSIX com `:` e caminhos de rede (`\\servidor\pasta`) são recusados com `unsupported_path` (código 3): peça uma cópia num disco local, num caminho sem `:`.
- Uma gravação por chamada. Para várias, transcreva em sequência.

## Passo 4 — Transcrever

```bash
python whisper-box.py transcribe --input "CAMINHO" --language pt
```

- `--language`: `pt` (padrão da CLI), `en`, `es` ou `auto` (o painel usa `auto`).
- O comando sobe worker e resumidor (sem abrir o painel), copia e enfileira a gravação, aguarda e verifica o resultado. Ele **bloqueia até a transcrição terminar**, com orçamento de 4 horas (`--timeout-seconds`, de 1 a 86400). O resumo segue de forma independente; o JSON da CLI não espera nem inclui título/tópicos.
- **Tempo:** a medição com 4 CPUs ficou perto de três quartos da duração da gravação (uma reunião de 1 h leva uns 45 min), além da carga do modelo em cada transcrição. A carga pode levar dezenas de segundos; se o Qwen já estiver gerando, o Whisper também espera a vaga de inferência. Avise o usuário antes de começar. Para gravações acima de ~5 h, passe um `--timeout-seconds` maior ou retome depois.
- stderr recebe `{"event": "whisper_waiting", "job_id": "..."}`. **Guarde o `job_id`.**
- Se a sua ferramenta de execução tiver limite de tempo, rode o comando em segundo plano. Se a execução cair ou o orçamento acabar, retome com:

```bash
python whisper-box.py transcribe --job JOB_ID
```

- **Nunca** submeta a mesma gravação de novo só porque a espera terminou: a fila continua processando. Mesmo que submeta, os mesmos bytes com o mesmo idioma reaproveitam o trabalho existente (`reused: true`). A exceção é um trabalho `succeeded` cuja pasta `saida/<job_id>/` sumiu: reenviar reprocessa (novo `job_id`, `reused: false`; o antigo vira `failed` com `output_lost`).
- Falhas transitórias do Docker durante a espera são repetidas até 2 vezes (2 s e 5 s). Todo erro depois do envio traz o `job_id` em stdout; Ctrl+C devolve `interrupted` e estouro de tempo de um subprocesso devolve `docker_timeout`, ambos com código 1.

## Passo 5 — Interpretar e responder

| Código de saída | Significado | O que você faz |
| --- | --- | --- |
| `0` | Concluído e verificado. | Entregue os caminhos de `files`. |
| `1` | Falha da transcrição ou do ambiente. | Relate `error.code` e `error.message`; consulte a tabela de erros. |
| `2` | Orçamento de espera esgotado; o trabalho continua. | Informe o `job_id` e retome com `transcribe --job`. |
| `3` | Argumento, arquivo ou trabalho inválido. | Corrija ou peça outro caminho ao usuário. |
| `4` | `result` de trabalho ainda pendente (não ocorre em `transcribe`). | Use `wait` e repita `result`. |

Resposta de sucesso (Windows; em Linux/macOS os caminhos são `/home/.../saida/...`):

```json
{
  "job_id": "identificador",
  "status": "succeeded",
  "files": {
    "text": "C:\\Projetos\\whisper-box\\saida\\identificador\\transcricao.txt",
    "srt": "C:\\Projetos\\whisper-box\\saida\\identificador\\transcricao.srt",
    "segments": "C:\\Projetos\\whisper-box\\saida\\identificador\\segmentos.jsonl",
    "metadata": "C:\\Projetos\\whisper-box\\saida\\identificador\\metadados.json"
  },
  "output_relative": "saida/identificador"
}
```

Responda ao usuário assim:

> Transcrição concluída (job `JOB_ID`).
> - Texto com horários: `files.text`
> - Legendas SRT: `files.srt`
> - Segmentos e metadados: `files.segments`, `files.metadata`

Avise sempre que a transcrição é automática: nomes próprios, siglas, ruído e falas simultâneas podem exigir revisão.

## Passo 6 — Analisar uma transcrição (sob pedido)

Só quando o usuário pedir resumo, ata, decisões ou tarefas. No Claude Code use a skill `whisper-box-analise` (`.claude/skills/`); nos demais agentes siga a receita “Analisar transcrições” do [AGENTS.md](AGENTS.md). Em resumo: localize a reunião com `list --status succeeded --since AAAA-MM-DD --until AAAA-MM-DD` (pergunte se houver mais de uma candidata; trabalhos da CLI têm `source_name` `recording.<ext>`, então use data/hora e duração), leia apenas `files.text` desse job, cite horários `[hh:mm:ss]` de segmentos reais e grave em `analises/<job_id>/analise.md`, **nunca** em `saida/`. Confira com `python tests/check_analise.py` e com `result --job ID` (código 0).

## Erros e como agir

| Sinal | O que você faz |
| --- | --- |
| `python` não encontrado | Passo 1. No Windows, tente `py -3 whisper-box.py`. |
| `docker_error`, `worker_unavailable` | Rode `doctor`, corrija e repita `transcribe` (com `--job` se já houver identificador). |
| `permission denied` no socket do Docker (Linux) | Peça permissão para `sudo usermod -aG docker $USER`; o usuário precisa abrir nova sessão. |
| `model_not_ready` | Rode `doctor` e, se indicado, `prepare`. Se o modelo estiver corrompido, peça ao usuário para preservar ou renomear `modelos/` antes de preparar de novo. |
| `model_changed` | O trabalho foi enfileirado com outra revisão do modelo. Reenvie a gravação. |
| `input_not_found` | Confirme o caminho com o usuário. |
| `input_changed` | A gravação ainda está sendo escrita; aguarde terminar e repita. |
| `invalid_media`, `no_audio` | O arquivo não tem áudio legível; peça outro. |
| `browser_not_found` (`painel`) | Edge ou Chrome ausente: informe a URL da mensagem ou defina `WHISPER_BOX_NAVEGADOR` com o caminho do executável. |
| `failed` com outro motivo | Relate o erro; uma nova submissão cria outro `job_id` e preserva o histórico. |
| `output_incomplete` | A pasta `saida/<job_id>/` sumiu ou foi alterada. Não apague nada; reenvie a mesma gravação para reprocessar (o job antigo passa a `output_lost`). |
| `output_lost` | Job cuja saída foi perdida e que já foi reprocessado em outro `job_id`. Use o `job_id` novo de `submit`/`list`. |
| `output_unreachable` | Os arquivos existem no motor, mas o host não os alcança. Não apague nada; relate ao usuário com o `job_id`. |
| `unsupported_path` | Caminho com `:` (POSIX) ou de rede (UNC): peça uma cópia em disco local, num caminho sem `:`. |
| `docker_timeout`, `interrupted` | O Docker não respondeu a tempo ou houve Ctrl+C. Com `job_id`, retome com `transcribe --job`; sem ele, rode `doctor` e repita. |
| `operational_error` | Falha inesperada do wrapper (o tipo da exceção vai para stderr). Rode `doctor` e repita. |
| Worker encerrado por memória | Relate e peça ao usuário para reduzir outras cargas. Não altere limites por conta própria. |

## Referência

### Comandos

Todos são `python whisper-box.py COMANDO` e escrevem um único JSON em stdout (exceto `logs`). Comando desconhecido ou sem argumentos devolve `invalid_arguments` com código 3.

| Comando | Uso |
| --- | --- |
| `doctor` | Diagnostica Python, Docker, Compose, engine, CPUs, imagem e modelo Whisper; indica um `next_step`. Código 0 quando pronto, 1 caso contrário. Não confirma a disponibilidade do Qwen; o painel a informa em `resumo.status`. |
| `prepare` | Uma vez, com internet: constrói a imagem (saída do build em stderr) e prepara/verifica Whisper e Qwen, salvo com `WHISPER_BOX_SUMMARY=0`. Reaproveita os modelos íntegros já instalados e substitui um modelo Whisper de outro repositório. Um único JSON em stdout, inclusive em falha. |
| `prepare-summary` | Constrói a imagem e prepara somente Qwen3 0.6B Q4_0 (429 MB, revisão e SHA-256 fixados). Reaproveita o arquivo íntegro. Não altera o modelo Whisper nem reinicia serviços. Um único JSON com `status`, `model`, `revision`, `reused`; falha `summary_download_failed` (1). `prepare` também prepara esse modelo e inclui o objeto `resumo`, salvo com `WHISPER_BOX_SUMMARY=0`. |
| `transcribe --input CAMINHO` | Fluxo completo: sobe worker e resumidor, submete, espera e verifica a transcrição; não abre o painel nem espera o resumo. Aceita `--language` (`pt`, `en`, `es`, `auto`; padrão `pt`) e `--timeout-seconds`. |
| `transcribe --job ID` | Retoma um trabalho existente, sem submeter de novo (não aceita `--language`). |
| `start` | Sobe worker, resumidor **e painel**. Devolve `{"status":"ready","painel_url":"http://127.0.0.1:8765/"}`. Se só o painel falhar, devolve `painel_error` no lugar de `painel_url`; o código de saída segue o da inicialização do motor. Sem o Qwen preparado, o resumidor aguarda e a transcrição segue disponível. |
| `stop` | Para worker, resumidor e painel; fila, modelos, resumos e arquivos são preservados. Devolve `{"status":"stopped"}`. |
| `painel` | Para o humano: garante worker, resumidor e painel no ar, abre Edge/Chrome em modo app (perfil `.navegador/`, janela 380×640) e mantém um ajudante em `127.0.0.1:8766` (próximas portas se ocupada; `WHISPER_BOX_AJUDANTE_PORT`), com token por execução, que abre `saida/<job_id>` no gerenciador de arquivos. Imprime `{"status":"open","painel_url":"...","ajudante_port":8766}` e **bloqueia** até a janela fechar ou Ctrl+C; os serviços Docker continuam. Procura o navegador em locais padrão ou em `WHISPER_BOX_NAVEGADOR`; sem ele, devolve `browser_not_found` (código 1) com a URL na mensagem. |
| `submit --input CAMINHO [--language pt]` | Só enfileira e devolve `job_id`. Não sobe o worker; rode `start` antes. |
| `wait --job ID --timeout 30` | Aguarda de 1 a 60 segundos; código 2 se o tempo acabar. |
| `status --job ID` / `result --job ID` | Estado e progresso / caminhos verificados; `result` devolve código 4 se o trabalho ainda estiver pendente. |
| `list [--status S] [--since AAAA-MM-DD] [--until AAAA-MM-DD] [--limit N]` | Transcrições do mais recente ao mais antigo (`{"jobs": [...]}`; lista vazia é sucesso). `--limit` de 1 a 200 (padrão 20); `--since`/`--until` inclusivos no fuso do host; `--status` em `queued`, `running`, `succeeded`, `failed`. Cada item traz `job_id`, `source_name`, `status`, `language`, `created_at`/`started_at`/`finished_at` (ISO 8601 com fuso), `duration_seconds`, `progress_seconds` e, só em `succeeded` com saída verificada, `files` e `output_relative`; `error` só em `failed`. Nunca inclui texto da reunião. Valores inválidos: código 3. |
| `purge --job ID [--yes]` / `purge --older-than DIAS [--status S] [--yes]` (DIAS de 1 a 36500) | Remove trabalhos (entrada, saída, parciais e registro). **Sem `--yes`, só lista** `{"dry_run": true, "would_purge": [...], "freed_bytes": N}`; com `--yes`, apaga e devolve `{"dry_run": false, "purged": [...], "freed_bytes": N}`. `--inputs-only` limita a remoção à cópia de entrada. Recusa `queued`/`running` (`job_active`, 3), `job_id` malformado e job inexistente (`job_not_found`, 3); falha parcial devolve `errors` e código 1. |
| `logs` | Últimos 50 eventos do worker, para diagnóstico. |

`wait`, `status`, `result` e `list` usam `docker compose exec` no worker em execução (cerca de 0,4 s por consulta) e caem para `run --rm cli` quando ele está parado; o contrato é o mesmo. O log do worker registra, por job, `job_started` (com `queue_wait_seconds`) e `job_succeeded` (com `rtf`, `duration_seconds`, `processing_seconds`, `attempts` e `peak_memory_bytes`, que é `null` quando o kernel não expõe o pico), além de `job_stalled` (só aviso) quando um job fica sem progresso além de `WHISPER_BOX_STALL_SECONDS`. `metadados.json` traz `config` (modelo, revisão e parâmetros) e `runtime` (threads e CPUs).

Os eventos `inference_waiting`, `inference_acquired` e `inference_released` indicam a disputa pela vaga de inferência (`engine: whisper|qwen`). `model_loaded` e `model_released` mostram o ciclo do Whisper. Eventos do resumo (`summary_ready`, `summary_finished`, `summary_failed`) ficam no log do serviço `resumidor`; o comando `logs` do wrapper consulta apenas o worker. Nenhum desses eventos contém título, tópicos ou falas.

Estados: `queued`, `running`, `succeeded`, `failed`. `progress_seconds` é a posição processada no áudio, não uma previsão de término. `error` só aparece em `failed`; um trabalho recolocado na fila após interrupção do worker não o traz.

### Variáveis de ambiente

Defina num `.env` ao lado do `compose.yaml` (vale para todos os comandos) e rode `stop` e `start` depois de mudar.

| Variável | Padrão | Efeito |
| --- | --- | --- |
| `WHISPER_BOX_CPUS` | `4` | CPUs do worker e threads de inferência (inteiro de 1 a 16, até o número de CPUs do Docker). As threads **entram na deduplicação** (contagens diferentes produzem textos diferentes), então mudar o valor reprocessa uma mídia já transcrita. O `doctor` informa o valor quando não é 4. |
| `WHISPER_BOX_SUMMARY` | `1` | `0` desativa a preparação e a geração de título/tópicos. O resumo tem versão e cache próprios; não altera a inferência ou a deduplicação do Whisper. Reinicie com `stop`/`start` após mudar. |
| `WHISPER_BOX_CPU_THREADS` | igual a `WHISPER_BOX_CPUS` | Threads de inferência separadas das CPUs (para benchmark). |
| `WHISPER_BOX_INPUT_RETENTION` | `delete` | Cópia de entrada: `delete`, `keep` ou `<N>d`. |
| `WHISPER_BOX_STALL_SECONDS` | `1200` | Job sem progresso por mais de N s registra `job_stalled` e aparece em `stalled` no `health`; não reinicia nada. |
| `WHISPER_BOX_STAGING_DAYS` | `7` | Dias até remover gravações abandonadas do painel. |
| `WHISPER_BOX_DISK_WARN_GIB` | `5` | Aviso de pouco espaço no painel. |
| `WHISPER_BOX_PAINEL_PORT` | `8765` | Porta do painel (1 a 65535; fora disso, `invalid_arguments`). |
| `WHISPER_BOX_AJUDANTE_PORT` | `8766` | Porta do ajudante que abre pastas (1 a 65535). |
| `WHISPER_BOX_NAVEGADOR` | — | Executável do Edge/Chrome, se não estiver no local padrão. |

### Garantias do sistema

- Fechar o terminal, desconectar o agente ou esgotar a espera **não** interrompe o worker; retome pelo mesmo `job_id`.
- Depois de uma interrupção, o worker recupera o trabalho e reinicia o arquivo, com até três tentativas automáticas.
- Resultados só aparecem completos e com hashes verificados; alterar arquivos finais invalida a verificação.
- Whisper e Qwen não executam inferência simultaneamente. Cada transcrição encerra seu processo do Whisper; cada resumo libera o processo do Qwen e a cópia temporária do modelo. A identificação permanece salva no SQLite e os modelos instalados continuam no disco, sem exigir novo download.
- Worker e containers de trabalho rodam com `network_mode: none`; só o `prepare` usa internet. Sem telemetria, credenciais ou envio de mídia. Logs não contêm o texto da reunião.
- O painel é a única exceção de rede: bridge própria, publicado só em `127.0.0.1`, sem capabilities, com `saida/` e `modelos/` somente leitura. Contrato em [docs/painel-api.md](docs/painel-api.md).

### Limitações para informar ao usuário

- Sem captura ao vivo pela CLI (a captura é do painel) e sem identificação de falantes. O resumo automático é curto e aproximado, exige o Qwen preparado e não substitui uma ata revisada. A conclusão da CLI não espera o resumo.
- A transcrição leva cerca de três quartos da duração da gravação com 4 CPUs.
- Silêncio gera texto vazio (`no_speech: true`); mídia sem áudio falha. Fronteiras de cinco minutos podem cortar uma palavra.
- Validado em Windows com Docker Linux amd64; Linux e macOS são suportados, mas sem ensaio completo registrado; ARM não foi testado.

## Se pedirem para alterar o projeto

Operar e desenvolver são tarefas diferentes. Para mudar código, testes ou documentação, siga o [AGENTS.md](AGENTS.md) (regras por componente, testes em Docker e Git). Fluxos: [docs/fluxos.md](docs/fluxos.md). Medições: [docs/VALIDACAO.md](docs/VALIDACAO.md). Contrato do painel: [docs/painel-api.md](docs/painel-api.md); o contrato da CLI é a seção “Referência” acima.
