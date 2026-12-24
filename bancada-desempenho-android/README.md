# Bancada de Desempenho Android

Ferramenta local para comparar duas versões já instaláveis do mesmo jogo num Android físico ligado por USB: **Fluentia World, MathBrave, Pixel Quest, GrandMaster World e Dragon Duel privado**. Não precisa do código dos projetos.

Mede o tempo do arranque a frio até o menu estar utilizável, a memória no menu e durante uma sessão, os bloqueios ou encerramentos observados e, quando houver uma medição fiável, a fluidez. Gera um relatório HTML offline que mostra **o que piorou, quanto piorou e em que etapa**.

**Estado desta entrega: validação feita com 49 testes automáticos e uma amostra fictícia. Medições reais por fazer** — não houve acesso a um Android físico neste ambiente, por isso não há nenhum valor real de nenhum dos cinco jogos. A amostra em `amostras/relatorio_fluentia.html` está marcada como dados fictícios.

A ferramenta não usa dados privados, GitHub Actions, compilações remotas, assinaturas de produção nem publicação. Só corre no computador do operador e fala com o `adb` local.

## Requisitos

- Python 3.8 ou mais recente. Só biblioteca padrão: não é preciso `pip install`.
- Android Platform Tools (`adb`) instalado no computador.
- Telefone Android ligado por USB, com **depuração USB** ativada e o computador autorizado no ecrã do telefone.
- As duas versões do jogo instaláveis pelo operador (APK escolhido expressamente por ele).

Confirme a ligação:

```bash
python3 bancada.py aparelho
```

## Fluxo para comparar duas versões

1. Instale a versão A (como quiser; a bancada não instala nada sozinha) e meça-a:

```bash
python3 bancada.py medir \
  --app com.exemplo.fluentiaworld \
  --roteiro roteiros/fluentia-world.json \
  --etiqueta "A — 1.0.0" \
  --repeticoes 3 \
  --saida resultados/a.json
```

2. Troque para a versão B. Pode instalá-la fora da bancada ou, expressamente, com:

```bash
python3 bancada.py instalar \
  --app com.exemplo.fluentiaworld \
  --apk /caminho/versao-b.apk \
  --confirmo
```

`instalar` usa `adb install -r`: substitui o APK e **preserva os dados da app**; não desinstala nem apaga nada. Sem `--apk` e `--confirmo` não instala nada.

3. Meça a versão B com **o mesmo aparelho, o mesmo roteiro e as mesmas condições**:

```bash
python3 bancada.py medir \
  --app com.exemplo.fluentiaworld \
  --roteiro roteiros/fluentia-world.json \
  --etiqueta "B — 1.1.0" \
  --repeticoes 3 \
  --saida resultados/b.json
```

Use o mesmo número de repetições nas duas versões (a bancada sugere 5 para uso real; o mínimo são 2).

4. Compare e gere o relatório HTML offline:

```bash
python3 bancada.py comparar \
  --a resultados/a.json --b resultados/b.json \
  --saida relatorio.html
```

Códigos de saída: `0` = sem regressão; `1` = regressão detetada acima do ruído; `2` = erro de entrada, aparelho ou dados; `130` = interrompido pelo operador.

### Opções úteis de `medir`

| Opção | Efeito |
| --- | --- |
| `--app` | Identificador da app (package id). Obrigatório. |
| `--roteiro` | Roteiro JSON do jogo. Obrigatório. |
| `--etiqueta` | Nome curto da versão, mostrado no relatório. |
| `--repeticoes N` | Número de repetições (mínimo 2; omissão 3). |
| `--saida` | Resultado JSON (omissão: `resultados/<app>_<etiqueta>_<data>.json`). |
| `--menu-manual` | Ignora o método do roteiro e espera que o operador carregue Enter quando o menu estiver utilizável. |
| `--serial` | Escolhe o aparelho quando há mais do que um ligado (`adb devices`). |
| `--adb` | Caminho ou nome do executável `adb` (omissão: `adb`). |
| `--pausa` | Segundos entre repetições (omissão: 2). |
| `--notas` | Notas das condições (ex.: modo avião, ventoinha, temperatura da sala). |

### Menu utilizável: sinal automático ou manual

O tempo medido é **desde o lançamento até o menu aceitar toques**, e não até o processo arrancar. O `TotalTime`/`WaitTime` do `am start -W` fica guardado apenas como informação.

No roteiro, `menu.metodo` pode ser:

- `manual` — o operador carrega Enter no terminal assim que o menu estiver utilizável (também disponível em qualquer roteiro com `--menu-manual`).
- `uiautomator` — a bancada procura um elemento do menu na árvore da app:
  `"seletor": {"texto": "Jogar"}` ou `{"resource_id": "menu_jogar"}` ou `{"descricao": "..."}` (pode combinar campos; o nó tem de ser do pacote da app).
- `logcat` — a bancada espera por uma linha que cumpra `"regex"` no logcat, depois da hora de início da repetição.

Os cinco roteiros entregues usam `manual` por omissão, porque não há acesso ao código dos jogos para saber o texto nem o id reais do botão do menu. Troque para `uiautomator` ou `logcat` quando conhecer esse sinal.

## O que é medido e o que fica «não medido»

| Indicador | Como é obtido (sem código da app) | Quando fica «não medido» |
| --- | --- | --- |
| **Arranque a frio até menu utilizável** | `am force-stop` (fecha a app, sem apagar dados) e novo lançamento; tempo desde o lançamento até ao sinal de menu utilizável | Tempo esgotado sem sinal; a repetição falha e não entra em cálculos |
| **Memória no menu (PSS)** | `dumpsys meminfo <app>` depois de `assentar_menu_s` segundos no menu | Comando falha, processo não encontrado ou PSS sem total |
| **Memória na sessão (PSS)** | Nova amostra depois de cada etapa do roteiro (ex.: «partida_em_curso») | O mesmo; motivo fica registado |
| **Fluidez — fotograma P90** | `dumpsys gfxinfo <app> framestats`; duração de cada fotograma entre `IntendedVsync` e `FrameCompleted` | Sem fotogramas ou menos de `minimo_fotogramas` (omissão 30) |
| **Fluidez — % de fotogramas acima do limiar** | Mesmos fotogramas; limiar `limiar_fotograma_ms` (omissão 16,7 ms) | O mesmo |
| **Bloqueios (ANR)** | Linhas `am_anr` / `ANR in <app>` no logcat depois do início da repetição | Logcat não pode ser lido; conta como «não medido», não como zero |
| **Encerramentos (falhas)** | Linhas `am_crash` / `FATAL EXCEPTION` com `Process: <app>` no logcat | O mesmo |

Cada repetição também guarda `am_start_total_ms` (informativo) e a lista de eventos observados. «Processo terminado» (`am_proc_died`) aparece na lista mas não conta como falha.

**Nenhum valor é fabricado.** Quando falta um dado, o resultado guarda `valor: null` com um motivo e o relatório mostra «não medido». Uma repetição falhada não contribui com nenhum número.

### Regra de regressão

- Cada versão é medida várias vezes; o relatório mostra **mediana**, mínimo, máximo, amplitude (máximo − mínimo), MAD e `n`.
- **Ruído observado** = maior amplitude entre as duas versões.
- Há **regressão** apenas quando a mediana de B é pior (maior) do que a mediana de A **e** a diferença é maior do que o ruído observado. Todos os indicadores são «quanto menor, melhor».
- São precisas pelo menos **2 medições válidas por versão**; com menos, o veredicto é «sem repetições suficientes».
- Uma execução anormalmente lenta é assinalada (aviso no relatório) mas mantida nos cálculos; se aumentar o ruído, pode impedir que uma diferença pequena seja chamada regressão — isso é intencional.
- A comparação recusa resultados de apps diferentes, aparelhos diferentes, roteiros diferentes, métodos de menu diferentes ou de uma mistura de medição real com amostra fictícia. Diferenças de condições (bateria, temperatura, brilho, notas) aparecem como avisos no relatório.

## Cinco roteiros adaptáveis

| Ficheiro | Jogo |
| --- | --- |
| `roteiros/fluentia-world.json` | Fluentia World |
| `roteiros/mathbrave.json` | MathBrave |
| `roteiros/pixel-quest.json` | Pixel Quest |
| `roteiros/grandmaster-world.json` | GrandMaster World |
| `roteiros/dragon-duel-privado.json` | Dragon Duel privado |

Cada roteiro tem três etapas de exemplo, coordenadas de exemplo para um ecrã 1080×2400 e notas para adaptar. Ajuste nomes, tempos, coordenadas ou seletores ao jogo e ao aparelho.

Campos principais:

```json
{
  "jogo": "Fluentia World",
  "menu": {
    "metodo": "manual",
    "tempo_maximo_s": 90,
    "intervalo_s": 0.5
  },
  "assentar_menu_s": 1.0,
  "minimo_fotogramas": 30,
  "limiar_fotograma_ms": 16.7,
  "etapas": [
    {"nome": "abertura_menu", "acao": "esperar", "segundos": 3},
    {"nome": "interacao_inicial", "acao": "tocar", "x": 540, "y": 1320},
    {"nome": "partida_em_curso", "acao": "esperar", "segundos": 8}
  ],
  "notas": "Texto livre para o operador."
}
```

Ações de etapa suportadas: `esperar` (`segundos`), `tocar` (`x`, `y`), `tocar_texto` (`seletor`, `tempo_maximo_s`), `deslizar` (`x1`, `y1`, `x2`, `y2`, `duracao_ms`) e `tecla` (`tecla`, ex.: `BACK`, `HOME` ou `4`). Cada etapa tem `amostrar_memoria` (omissão `true`). Uma etapa com `tocar_texto` que não encontre o elemento fica marcada como falhada, sem inventar valores.

Exemplo de menu automático por árvore da interface:

```json
"menu": {
  "metodo": "uiautomator",
  "seletor": {"texto": "Jogar"},
  "tempo_maximo_s": 60,
  "intervalo_s": 0.5
}
```

Exemplo de menu automático por logcat:

```json
"menu": {
  "metodo": "logcat",
  "regex": "APP_PRONTA",
  "tempo_maximo_s": 60,
  "intervalo_s": 0.5
}
```

## Relatório HTML offline

`comparar` gera um único ficheiro HTML com CSS próprio, sem ligações, scripts nem recursos externos. Pode abri-lo diretamente (`file://`) sem internet. Secções:

- **O que piorou** — lista de regressões com etapa, diferença absoluta e percentual, medianas A→B, ruído observado e `n`; também mostra melhorias, etapas «não medido», avisos de condições e execuções anormalmente lentas.
- **Tabela de comparação por etapa** — mediana e dispersão de A e B, diferença, ruído e veredicto.
- **Aparelho, versões e condições** — fabricante/modelo, versão Android, API, hash da série, versão instalada (`versionName`/`versionCode`), bateria, temperatura, brilho, ecrã aceso, método do menu, notas e hora.
- **Valores por repetição** — valores R1, R2, R3… e repetições falhadas com o motivo.
- **Bloqueios e encerramentos observados** — eventos com repetição, tipo, segundos após o arranque e detalhe.
- **Método, regra de decisão e limites**.

A amostra entregue está em `amostras/relatorio_fluentia.html` (com `amostras/fluentia_a.json` e `fluentia_b.json`). Mostra regressões fictícias no arranque, na memória da sessão e em bloqueios ANR, e a fluidez «não medida» por falta de fotogramas suficientes. Para a regerar:

```bash
python3 amostras/gerar_amostras.py
```

A amostra usa o simulador local e fica sempre marcada com a faixa «Amostra com dados fictícios — medições reais por fazer».

## Testes automáticos

```bash
python3 -m unittest discover -s testes -v
```

Os **49 testes** não precisam de `adb` real, aparelho nem internet: usam um aparelho simulado (relógio falso) e dados fictícios. Cobrem, entre outros:

- **aparelho desligado** (sem dispositivos, ou comandos `adb` inexistentes) → erro claro, código 2, sem ficheiro de resultado;
- **aparelho desligado a meio** → medição marcada como interrompida, sem valores para a repetição em falta;
- **métricas em falta** (memória, fluidez, logcat) → `null` + motivo, «não medido», nunca zero inventado;
- **execução anormalmente lenta** → aviso de valor atípico, sem falsa regressão;
- **regressão consistente** → o relatório mostra a etapa, quanto piorou e o veredicto, com o limiar do ruído;
- comparação recusada para aparelho, app, roteiro, método de menu ou origem (real vs fictícia) diferentes;
- ausência de comandos proibidos na medição: sem `install`, `uninstall` ou limpeza de dados;
- menu manual, `uiautomator` (ignorando o nó de outra app) e `logcat`;
- roteiros inválidos, cinco roteiros carregáveis, HTML offline sem recursos externos e escape de texto do operador.

## Estrutura

```
bancada-desempenho-android/
  bancada.py                 comando local (medir, comparar, instalar, aparelho)
  bancada/                   motor, adb, métricas, estatística, roteiros, comparação, relatório
  roteiros/                  cinco roteiros adaptáveis (um por jogo)
  amostras/                  amostra fictícia: dois JSON + relatório HTML + gerador
  simulador/                 aparelho simulado (só testes e amostra)
  testes/                    49 testes automáticos
  README.md
```

## Limites e privacidade

- **Medições reais por fazer.** Os testes e a amostra validam parsers, estatística, fluxo do motor, regras de decisão e relatório com dados fictícios. Não substituem uma medição num aparelho real com os APKs reais.
- A precisão do arranque depende do método: o menu manual tem a latência do operador; o `uiautomator` acrescenta o custo de cada `dump` (a sondagem periódica é configurável em `menu.intervalo_s`); o `logcat` depende de a app escrever o sinal. Não se promete precisão inferior a essas latências.
- O `dumpsys gfxinfo framestats` só guarda os fotogramas recentes (tipicamente até 120) e pode não existir em alguns aparelhos/versões; nesse caso a fluidez fica «não medido».
- A memória medida é PSS total do processo da app; não inclui CPU, GPU nem energia.
- O force-stop fecha a app antes de cada repetição. A bancada não desinstala, não limpa dados e não instala nada durante `medir`/`comparar`; o comando `instalar` só age com `--apk` e `--confirmo`.
- O `uiautomator dump` cria e remove um ficheiro temporário em `/data/local/tmp/bancada_ui.xml`; não mexe nos dados da app.
- Não foram usados dados privados, código dos jogos, GitHub Actions, compilações remotas, assinaturas de produção nem publicação. Os nomes dos jogos servem só para identificar os cinco roteiros.
- Se o cabo ou a autorização USB falharem, o aparelho é considerado desligado e a medição para; nenhum valor é preenchido à mão.
