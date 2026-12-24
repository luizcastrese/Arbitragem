# Seleção, otimização e avaliação de modelos

Como a Valinor decide qual modelo de IA faz cada etapa, como isso fica
registrado e como medir os modelos com casos próprios.

## Em uma página

1. O servidor mede a **complexidade** do caso com contagens (`app/llm/complexity.py`).
2. A **política** vigente diz quais modelos estão homologados, em quais etapas,
   com que orçamento e com que exigência (`app/llm/policy.py`).
3. Os modelos passam por **filtros**, e cada recusa tem motivo registrado.
4. O **otimizador** escolhe a melhor combinação sob as restrições
   (`app/llm/optimizer.py`). É código comum, exato e reproduzível.
5. Em caso de complexidade alta, um **agente** pode sugerir trocas. O otimizador
   confere cada uma. Sem o agente, tudo segue igual.
6. O resultado é congelado no **manifesto** assinado. Mudar política, catálogo
   ou `LLM_FALLBACK_*` depois não altera um caso já travado.

A escolha não faz contas do acerto, não lê documentos e não opina sobre o caso.

## O que é maximizado

Para cada etapa `i` e modelo `j`, com `x_ij` igual a 0 ou 1:

    max Σ_i Σ_j x_ij · (α_i·Q_ij − β_i·C_ij − γ_i·L_ij − δ_i·R_ij − λ_i·U_ij)

    Σ_j x_ij = 1                                  um modelo por etapa
    Σ_i Σ_j x_ij · custo_ij ≤ orçamento
    família(análise) ≠ família(revisão)
    família(recurso) ∉ {família(análise), família(revisão)}
    x_ij = 0 quando o modelo falha em qualquer filtro

| Termo | Como é obtido |
|---|---|
| `Q` qualidade | Média de uma Beta. Parte de uma suposição fraca e é corrigida por certos e erros comuns do benchmark próprio |
| `U` incerteza | Desvio-padrão da mesma Beta. Cai conforme a amostra cresce |
| `R` risco | Taxa de erro crítico, partindo de 10% com peso de 5 casos |
| `C` custo | Custo esperado da chamada, normalizado entre os candidatos da etapa |
| `L` tempo | Mediana observada, com 5 chamadas ou mais; sem dado, 0,5 |

Suposição inicial de `Q`: `0,3 + 0,006 × índice externo`, com peso de 8 casos;
sem índice, 0,5 com peso de 2. Com 44 casos próprios, o benchmark próprio
responde por cerca de 85% da estimativa. Cada etapa usa **um** índice, o mesmo para
todos os candidatos; índices diferentes não se misturam.

A complexidade aumenta o peso da qualidade em 10% por nível e reduz o do custo.
O julgador, o revisor e o recurso são enumerados em conjunto; as demais etapas
entram por programação dinâmica sobre custo e nota. A solução é a ótima, não
uma aproximação. Os testes a comparam com força bruta.

### Quando não há solução

- Só faltou família independente para o **recurso**: o caso segue, o recurso fica
  indisponível e isso aparece no manifesto.
- Qualquer outra falta, inclusive de orçamento: a trava **não acontece**. O caso
  volta ao rascunho, a parte vê que a análise está indisponível e a auditoria
  registra `model_selection_infeasible`. Nenhum mínimo é reduzido.

## Estados de um modelo

`descoberto → em avaliação → homologado ou restrito → suspenso ou descontinuado`

- Aparecer no catálogo só torna o modelo **descoberto**. Isso não libera o uso.
- **Homologar** exige, em cada etapa nova: 20 casos ou mais na partição de teste,
  limite inferior de Wilson acima do mínimo da etapa, até 5% de erros críticos,
  prompt em vigor e medição de até 180 dias.
- Dá para liberar sem isso, com exceção expressa e motivo. A política guarda
  `excecao` como base.
- **Restrito** não atende leitura, análise, revisão nem recurso.
- Variantes `:free`, apelidos e roteadores automáticos nunca são homologáveis.

Os cinco modelos liberados na versão 0 vieram da configuração anterior e estão
marcados como **herdados, sem benchmark próprio**. Medi-los é o primeiro passo.

## Alternativas e escalonamento

- **Alternativas**: até duas por etapa, congeladas no manifesto e sempre de família
  diferente das etapas ligadas. Com três famílias homologadas para análise,
  revisão e recurso, essas etapas ficam sem alternativa. Uma quarta família
  resolve.
- **Escalonamento**: só na leitura dos documentos. O servidor confere se cada
  trecho citado existe e contém os valores e datas. Se algo não confere, a
  próxima alternativa relê, dentro dos limites de repetições, tempo e gasto.
  Fica a leitura com menos falhas; no empate, a primeira. O que continuar sem
  lastro deixa o saldo aberto. A confiança declarada pelo modelo não conta.

## O agente seletor

Modelo próprio (`SELECTOR_MODEL`), um reserva na política e, se os dois falharem,
o otimizador. Os dois precisam estar homologados. O agente recebe contagens e as
opções já filtradas, nunca texto de documento, e não escolhe o próprio modelo.
Uma sugestão só vale se couber nas restrições e custar até 0,10 da nota ótima.
Sugestões iguais são reaproveitadas da memória do processo.

## Catálogo

`/models` e `/benchmarks` da OpenRouter, consultados a cada 24 horas e gravados
com data e hash em `ai_catalog_snapshots` (as últimas 60 versões). Sem rede, vale
o último gravado; depois de 7 dias ele é usado com aviso de vencido. Sem nenhum,
vale uma lista de contingência sem preço de saída, e o manifesto diz que o
orçamento não pôde ser conferido. Índices de Artificial Analysis, via OpenRouter.

O **desenvolvedor** (quem fez o modelo) vem do catálogo. O **provedor de inferência**
(quem o executou) só é conhecido na resposta e fica no registro da execução.

## Privacidade

Toda chamada pede `data_collection: deny`. `LLM_ZDR_ONLY=true` exige também
retenção zero. Se nenhum provedor do modelo aceitar, a chamada falha em vez de
relaxar. Dados de casos reais não entram em base de avaliação.

## Benchmark próprio

Base `locacao-sintetica-1`: 22 situações do acerto de saída, 88 casos fictícios
gerados por código, com a leitura correta e o saldo esperado. O teste confere o
saldo contra o motor de cálculo.

| Partição | Casos | Uso |
|---|---|---|
| `dev` | 22 | ajustar o prompt |
| `validation` | 22 | comparar candidatos |
| `test` | 44 | homologar; cada uso real fica em `test_split_uses.jsonl` |

Cada caso termina **certo**, com **erro comum** (não fechou o que dava para fechar) ou
com **erro crítico** (fechou um valor errado, ou fechou quando devia deixar aberto).
O relatório traz também precisão, recall, F1, valores e datas errados, citações
inexistentes, abstenção, custo, tokens, P50/P95/P99, falhas e estabilidade.

```bash
# confere a medição; leitor simulado, sem custo
python -m evals.rental_bench.run --simulate --split test

# quanto custaria, com o preço do dia
python -m evals.rental_bench.run --estimate --split test

# modelo real, com teto obrigatório; --save grava como evidência
python -m evals.rental_bench.run --live --split test --max-usd 5 --save

# estratégias A (um modelo), B (fixo por tarefa), C (otimizador), D (com agente)
python -m evals.rental_bench.run --live --strategies --split test --max-usd 10
```

As estratégias C e D escolhem com o benchmark gravado de `validation`, nunca com o
da partição medida. Rode antes `--live --split validation --save`.

`--save` grava no banco de `DATABASE_URL`. `--with-scenarios` inclui os cenários das
outras etapas, fora do teto de gasto; são poucos e não bastam para homologar.

## O que ainda falta

- Nenhum modelo real foi medido. Os números de `--simulate` vêm de perfis
  inventados e só provam que a medição funciona.
- Análise, revisão, recurso, conciliação e organização têm poucos cenários. Hoje
  só a leitura pode ser homologada por benchmark.
- Os casos sintéticos são mais limpos que os reais. Casos reais só entram com
  autorização, anonimização e revisão humana.
- Contradição e ambiguidade não entram na complexidade, porque exigem leitura.
- Fotografias não são interpretadas.
- Não há aprendizado automático com o uso. O painel mostra o desempenho, e quem
  muda a política é uma pessoa. Fechar acordo não conta como acerto do modelo.
- Congelar a escolha não garante resposta idêntica: o provedor pode atualizar o
  modelo sob o mesmo nome.
