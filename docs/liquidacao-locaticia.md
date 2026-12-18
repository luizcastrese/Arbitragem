# Liquidação de saída residencial · locacao-1

## Como conferir um caso

No mesmo commit da emissão, instale os pacotes de requirements.txt. Salve localmente a resposta autenticada de GET /cases/{id}, incluindo locked_manifest e chunks. Proteja esse arquivo como os documentos do caso. Execute na raiz do repositório

```sh
python -m app.rental_replay caso.json
```

O comando confere o hash canônico do manifesto, cruza os trechos com os hashes congelados, reprocessa os parâmetros e compara a memória completa. Nenhuma chamada ao modelo é necessária. Hashes detectam mudanças em relação a uma referência confiável. Para autenticar o manifesto, confira também GET /cases/{id}/manifest/verify na plataforma e compare o manifest_hash com o do arquivo. A assinatura HMAC depende da chave do servidor.

## Origem dos números

Antes desta versão, a locação tinha regras e busca documental, mas a memória bancária pressupunha tarifas, parcelas e concessões. O verificador genérico aceitava uma fórmula do julgador. Agora apenas novos manifestos da matéria residencial recebem rental_memory, antes do hash e da assinatura. A extração usa o provedor configurado, com até 100 mil caracteres de trechos admitidos e até quatro cenários. Uma falha de extração ou cobertura deixa o saldo aberto. Novas provas só podem integrar outro conjunto documental antes de uma nova trava. Não há recálculo silencioso do caso travado.

A IA identifica as partes, interpreta o contrato vigente, aditivos, atribuição, contestação e dispensa e cita as passagens. O servidor verifica vínculo, transcrição e presença de valores e datas. Isso não comprova o sentido jurídico de uma frase, a autoria, a autenticidade externa nem a completude da extração. A conferência humana das premissas continua importante. O hash de cada cenário cobre linhas, parâmetros, fontes, regras, pendências e resultado. A ordem dos lançamentos não altera esse hash.

Cada lançamento usa ID único, situação probatória e base documental. Valores em reais no trecho usam vírgula e duas casas. Datas usam DD/MM/AAAA ou AAAA-MM-DD. Taxas em pontos-base inteiros exigem percentual documentado. O detector bloqueia repetições de IDs, fontes equivalentes e períodos sobrepostos da mesma rubrica. Descrições diferentes do mesmo fato em documentos distintos exigem conciliação documental. Alegações, estimativas e contestações podem mostrar a conta condicional, mas não integram totais comprovados. Vários cenários impedem proposta financeira única.

## Regras e convenções

- A [Lei 8.245/1991](https://www.planalto.gov.br/ccivil_03/leis/l8245compilado.htm), arts. 4, 22, 23 e 38, orienta a análise. A caução em dinheiro acima de três aluguéis exige revisão. A conta soma depósito e rendimento comprovado e deduz devoluções e abatimentos já efetivados. Nunca repetir um abatimento como débito aberto. O [Banco Central](https://www.bcb.gov.br/estatisticas/remuneradepositospoupanca) explica a incidência por aniversário e menor saldo. A versão usa extrato, sem estimar uma série.
- Intervalos civis incluem o início e excluem o fim. A multa integral é multiplicada pelos dias restantes e dividida pelos dias totais. Após o prazo ou com dispensa documentada, a multa é zero. O enquadramento da transferência profissional e do aviso cabe à análise documental.
- Aluguel e encargos usam a base da competência multiplicada pelos dias devidos e dividida pelos dias do mês, ou por 30 com cláusula. Separar competências e mudanças de preço. O modo integral de aluguel exige mês civil completo. A conta não extrapola a entrega das chaves. Encargo extraordinário atribuído ao locatário requer revisão. Desgaste, preexistência e melhoria ficam fora dos reparos atribuídos. Depreciação documentada reduz o custo pela fração indicada.
- Pagamentos reduzem principal na data informada. Juros simples contratuais somam saldo de cada intervalo × dias × taxa diária / 10000. Multa única e variação contratual acumulada incidem separadamente no vencido sem capitalização. Correção com pagamentos, índices negativos ou fracionários em pontos-base, taxas legais e outras bases de incidência exigem análise fora deste método. A [Lei 14.905/2024](https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2024/lei/l14905.htm) prevê efeitos temporais distintos no art. 5. A [Resolução CMN 5.171](https://www.bcb.gov.br/content/estabilidadefinanceira/especialnor/Resolu%C3%A7%C3%A3o5171.pdf) disciplina a Taxa Legal. Nenhum índice legal é aplicado automaticamente.
- Cada obrigação usa frações exatas de centavo e arredondamento ao centavo mais próximo, com empate para cima, só no fim. A soma preserva os lançamentos exibidos. Créditos brutos menos devoluções menos débitos brutos mais pagamentos dão o saldo do locatário. A proposta de compensação é o menor dos saldos devedores recíprocos. Exige-se acordo documentado e análise da exigibilidade e das restrições dos arts. 368–380 do [Código Civil](https://www.planalto.gov.br/ccivil_03/leis/2002/l10406compilada.htm), especialmente o art. 373. É uma escolha conservadora do produto. A conta não movimenta dinheiro e a solução depende do acatamento bilateral da mesma versão.

## Exemplo reproduzível

Execute `python -m pytest tests/test_rental_ledger.py::test_example`. O caso sintético contém caução de R$ 3.000,00 em 01/01/2024, aluguel de R$ 1.000,00, rendimentos de R$ 50,00 e compensação pactuada. A entrega em 16/02 limita fevereiro a 15 dias de 29. O aluguel equivale a R$ 517,24. O pagamento de R$ 10,00 em 15/02 reduz a parcela a R$ 507,24. Reparo de R$ 100,00 com depreciação técnica de 10% acrescenta R$ 90,00. Do crédito de R$ 3.050,00, a proposta compensa R$ 597,24 e restam R$ 2.452,76 do locador para o locatário. O teste repete todas as permutações dos três lançamentos.
