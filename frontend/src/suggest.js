// Sugestão de item do checklist pelo nome do arquivo. É só um ponto de
// partida para a tela de envio em lote: quem envia confere e escolhe antes de
// enviar, e o vínculo registrado é a escolha da pessoa, nunca o nome.

const RULES = [
  ['vistoria_entrada', /(vistoria|laudo).*(entrada|inicial)|(entrada|inicial).*(vistoria|laudo)/],
  ['vistoria_saida', /(vistoria|laudo).*(saida|final)|(saida|final).*(vistoria|laudo)/],
  ['chaves', /chave/],
  ['aviso', /desocupa|aviso|notificacao de saida/],
  ['extrato_caucao', /(extrato|rendimento|poupanca)/],
  ['caucao', /cauc|deposito/],
  ['aditivos', /aditivo|renovacao/],
  ['contrato', /contrato|locacao/],
  ['encargos', /condominio|iptu|energia|\bluz\b|agua|\bgas\b|enel|sabesp|cemig|copel|boleto|conta/],
  ['reparos', /orcamento|reparo|conserto|pintura|nota fiscal|\bnf\b/],
  ['recibos_aluguel', /aluguel|recibo|comprovante|\bpix\b/],
  ['comunicacoes', /whatsapp chat|conversa|mensage|e ?mail/]
]

const PHOTO = /\.(jpe?g|png)$/i

export function suggestItem(filename) {
  const name = String(filename || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '')
    .toLowerCase().replace(/\.[a-z0-9]+$/, '').replace(/[_\-.]+/g, ' ')
  const hit = RULES.find(([, pattern]) => pattern.test(name))
  if (hit) return hit[0]
  return PHOTO.test(String(filename || '')) ? 'fotos' : ''
}
