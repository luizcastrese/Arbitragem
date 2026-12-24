# Liquidação de saída residencial · locacao-3

## Como conferir um caso

No mesmo commit da emissão, instale os pacotes de requirements.txt. Salve localmente a resposta autenticada de GET /cases/{id}, incluindo locked_manifest e chunks. Proteja esse arquivo como os documentos do caso. Execute na raiz do repositório

```sh
python -m app.rental_replay caso.json
```

O comando confere o hash canônico do manifesto, cruza os trechos com os hashes congelados, reprocessa os parâmetros e compara a memória completa. Nenhuma chamada ao modelo é necessária. Uma memória emitida por outra versão do método (por exemplo locacao-1) só se confere no commit da emissão; o verificador atual a recusa com essa indicação, sem recalcular. Hashes detectam mudanças em relação a uma referência confiável. Para autenticar o manifesto, confira também GET /cases/{id}/manifest/verify na plataforma e compare o manifest_hash com o do arquivo. A assinatura HMAC depende da chave do servidor.

## Origem dos números

Antes desta versão, a locação tinha regras e busca documental, mas a memória bancária pressupunha tarifas, parcelas e concessões. O verificador genérico aceitava uma fórmula do julgador. Agora apenas novos manifestos da matéria residencial recebem rental_memory, antes do hash e da assinatura. A extração usa o provedor configurado, com até 100 mil caracteres de trechos admitidos e até quatro cenários. Uma falha de extração ou cobertura deixa o saldo aberto. Novas provas só podem integrar outro conjunto documental antes de uma nova trava. Não há recálculo silencioso do caso travado.

A IA identifica as partes, interpreta o contrato vigente, aditivos, atribuição, contestação e dispensa e cita as passagens. O servidor verifica vínculo, transcrição e presença de valores e datas. Isso não comprova o sentido jurídico de uma frase, a autoria, a autenticidade externa nem a completude da extração. A conferência humana das premissas continua importante. O hash de cada cenário cobre linhas, parâmetros, fontes, regras, pendências e resultado. A ordem dos lançamentos não altera esse hash.

Cada lançamento usa ID único, situação probatória e base documental. Valores podem estar com centavos (6.000,00) ou, quando redondos, sem eles se a moeda estiver escrita (R$ 6.000 ou 6.000 reais). Datas podem estar em números (10/01/2023, 10/1/2023, 10.01.2023, 10/01/23, 2023-01-10) ou por extenso (10 de janeiro de 2023) e são as escritas no documento: o fim de um período é o último dia, inclusive. O início e o fim da competência de aluguel e encargos são deduzidos do mês e da entrega das chaves e não precisam constar do trecho; a estrutura (antes da entrega das chaves, que deve constar do trecho, um mês quando houver rateio e sem sobreposição) é conferida pelo servidor. O vencimento pode constar como data ou, só em aluguel e encargos, como dia do mês ("dia 05"), no mês da competência ou no seguinte. Trechos citados são conferidos separadamente: um percentual ao fim de um trecho não se junta ao período no início de outro. O prazo da multa pode ser o último dia escrito ou o número de meses escrito ("12 meses"). Taxas em pontos-base inteiros exigem percentual documentado; a taxa de juros exige também o período escrito junto ao percentual ("1% ao mês", "a.m.", "ao dia", "ao ano"). O detector bloqueia repetições de IDs, fontes equivalentes e períodos sobrepostos da mesma rubrica. Descrições diferentes do mesmo fato em documentos distintos exigem conciliação documental. Alegações, estimativas e contestações podem mostrar a conta condicional, mas não integram totais comprovados. Vários cenários impedem proposta financeira única.

## Regras e convenções

- A [Lei 8.245/1991](https://www.planalto.gov.br/ccivil_03/leis/l8245compilado.htm), arts. 4, 22, 23 e 38, orienta a análise. A caução em dinheiro acima de três aluguéis exige revisão. A conta soma depósito e rendimento comprovado e deduz devoluções e abatimentos já efetivados. Nunca repetir um abatimento como débito aberto. O [Banco Central](https://www.bcb.gov.br/estatisticas/remuneradepositospoupanca) explica a incidência por aniversário e menor saldo. A versão usa extrato, sem estimar uma série.
- Períodos incluem o primeiro e o último dia; internamente a conta usa o dia seguinte ao último como limite. O prazo em meses termina no mesmo dia do mês final, limitado ao último dia desse mês. A multa integral é multiplicada pelos dias restantes e dividida pelos dias totais. Após o prazo ou com dispensa documentada, a multa é zero. O enquadramento da transferência profissional e do aviso cabe à análise documental.
- Aluguel e encargos usam a base da competência multiplicada pelos dias devidos e dividida pelos dias do mês, ou por 30 com cláusula. Separar competências e mudanças de preço. O modo integral de aluguel exige mês civil completo. A conta não extrapola a entrega das chaves. Encargo extraordinário atribuído ao locatário requer revisão. Desgaste, preexistência e melhoria ficam fora dos reparos atribuídos. Depreciação documentada reduz o custo pela fração indicada.
- Pagamentos reduzem principal na data informada. Juros simples contratuais somam saldo de cada intervalo × dias × taxa / dias do período / 10000, com 1 dia para taxa ao dia, 30 para taxa ao mês (pro rata die comercial) e 365 para taxa ao ano. A taxa é gravada como escrita, sem conversão pela IA. Multa única e variação contratual acumulada incidem separadamente no vencido sem capitalização. Correção com pagamentos, índices negativos ou fracionários em pontos-base, taxas legais e outras bases de incidência exigem análise fora deste método. A [Lei 14.905/2024](https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2024/lei/l14905.htm) prevê efeitos temporais distintos no art. 5. A [Resolução CMN 5.171](https://www.bcb.gov.br/content/estabilidadefinanceira/especialnor/Resolu%C3%A7%C3%A3o5171.pdf) disciplina a Taxa Legal. Nenhum índice legal é aplicado automaticamente.
- Cada obrigação usa frações exatas de centavo e arredondamento ao centavo mais próximo, com empate para cima, só no fim. A soma preserva os lançamentos exibidos. Créditos brutos menos devoluções menos débitos brutos mais pagamentos dão o saldo do locatário. A proposta de compensação é o menor dos saldos devedores recíprocos. Exige-se cláusula ou acordo documentado (compensar, abater, descontar, deduzir ou usar a caução para pagar débitos; trecho que proíbe não serve) ou, na falta dele, a autorização das duas partes dada no caso antes da trava (`POST /cases/{id}/rental/offset`), com o texto e o hash congelados no manifesto. Exige-se também análise da exigibilidade e das restrições dos arts. 368–380 do [Código Civil](https://www.planalto.gov.br/ccivil_03/leis/2002/l10406compilada.htm), especialmente o art. 373. É uma escolha conservadora do produto. A conta não movimenta dinheiro e a solução depende do acatamento bilateral da mesma versão.

## Exemplo reproduzível

Execute `python -m pytest tests/test_rental_ledger.py::test_example`. O caso sintético contém caução de R$ 3.000,00 em 01/01/2024, aluguel de R$ 1.000,00, rendimentos de R$ 50,00 e compensação pactuada. A entrega em 16/02 limita fevereiro a 15 dias de 29 (01/02 a 15/02). O aluguel equivale a R$ 517,24. O pagamento de R$ 10,00 em 15/02 reduz a parcela a R$ 507,24. Reparo de R$ 100,00 com depreciação técnica de 10% acrescenta R$ 90,00. Do crédito de R$ 3.050,00, a proposta compensa R$ 597,24 e restam R$ 2.452,76 do locador para o locatário. O teste repete todas as permutações dos três lançamentos.

## Manifestações por lançamento e checklist documental

A memória travada é a única fonte dos valores. As partes não a alteram: elas se manifestam sobre ela, e cada manifestação fica em `rental_statements` (migração `c6e2a9f4d8b3`), só por acréscimo, com autor, momento, sequência e evento `rental_statement_recorded` na trilha de auditoria (o texto entra na trilha pelo SHA-256).

| Endpoint | Função |
|---|---|
| `GET /cases/{id}/rental/dispute` | Visão consolidada: por cenário, a posição de cada lançamento, os totais por posição, o impacto marginal e o checklist. Só membros do caso. |
| `POST /cases/{id}/rental/statements` | Manifestação de locador ou locatário. O gestor legado e credenciais de outros casos recebem 403. |

**Sobre lançamentos** (`target: "line"`). O corpo leva `memory_sha256` e `scenario_sha256`, que vêm da visão consolidada. Se a memória ou o cenário mudaram, a resposta é 409: ninguém se manifesta sobre uma versão que não está mais em vigor. Posições:

- `concorda` ou `contesta`, sempre com um nível: `fato` (o que aconteceu e a prova), `interpretacao` (a cláusula ou norma aplicada) ou `lancamento` (o valor). Contestar exige justificativa;
- `esclarecer` (pergunta) e `responde` (só a outra parte, apontando para a pergunta do mesmo lançamento e da mesma versão);
- documento de apoio opcional, que precisa ser do mesmo caso.

A posição consolidada de cada lançamento é `incontroverso` (as duas partes concordaram com o lançamento), `contestado`, `esclarecimento_pendente`, `aguardando_manifestacao` ou `indeterminado` (fora dos totais da memória: prova pendente ou valor não calculado; nunca vira zero). O impacto marginal é o efeito direto no saldo do locatário se o lançamento for afastado, sem recálculo da memória. O saldo do que já é incontroverso serve para negociar e não é proposta. Cenários são alternativos: os totais de um nunca se somam aos de outro.

**Concordar com um lançamento não é aceitar a proposta.** O aceite continua sendo o ato próprio sobre o hash da proposta. Depois do acordo fechado, do aceite das duas partes ou do encerramento, novas manifestações recebem 409 e o histórico fica preservado. Manifestações sobre uma versão anterior da memória continuam no histórico, marcadas como tal, e não contam na consolidação.

**Checklist** (`target: "checklist"`). Itens fixos no backend (`app/domain/rental_dispute.py`), cada um com a finalidade do documento. Marcações: `vincula` e `desvincula` (documento do caso), `nao_se_aplica`, `insuficiente` e `suficiente` (com motivo). Vincular outro documento não apaga uma insuficiência apontada: só uma marcação `suficiente` posterior a encerra. "Não se aplica" cai quando alguém vincula um documento depois. O status (`apresentado`, `faltante`, `contestado`, `insuficiente`, `nao_se_aplica`, `aguardando_resposta`) vem do vínculo expresso, da resposta da outra parte ao documento e das marcações. **O nome do arquivo nunca define o status**, e apresentado não quer dizer suficiente.

As manifestações continuam abertas depois de emitida a proposta; fecham com acordo, aceite das duas partes ou opção pela via judicial (`statements_open` e `closed_reason` na visão). Se já houver auto emitido, uma nova manifestação gera nova versão dele. Quem tem os dois papéis no caso informa `party` para dizer em nome de quem fala.

**Documento final.** Quando há manifestações, o auto ganha a seção `rental_dispute`: pontos incontroversos e controvertidos por cenário, checklist e histórico de manifestações, assinados com o restante do auto. Autos sem manifestações mantêm a forma e o hash anteriores. O Word lista os parâmetros de cada lançamento por nome, os trechos citados e as pendências.

**Limitação conhecida.** A memória nasce na trava do conjunto documental. Corrigir uma premissa extraída antes da trava ainda exige revisar os documentos; depois dela, a correção é feita por contestação do lançamento e, se for o caso, por um novo conjunto documental com nova memória, com as manifestações anteriores preservadas no histórico.
