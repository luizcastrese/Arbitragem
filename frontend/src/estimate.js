// Estimativa rápida do acerto de saída, feita no navegador antes do cadastro.
// Só usa o que a pessoa digitou. Não é a conta do procedimento: aquela sai dos
// documentos, no servidor. Tudo em centavos inteiros.

export const EMPTY_ESTIMATE = {
  side: 'tenant', deposit: '', rent: '', rentDays: '', bills: '', repairs: '',
  early: false, penalty: '', termMonths: '', missingMonths: ''
}

// "6.000,00", "6000,5", "6.000", "6000.50" e "R$ 6.000" → centavos.
export function parseCents(text) {
  const raw = String(text ?? '').replace(/[R$\s\u00a0]/g, '')
  if (!raw) return 0
  let normal = raw
  if (raw.includes(',')) normal = raw.replace(/\./g, '').replace(',', '.')
  else if (/^\d{1,3}(\.\d{3})+$/.test(raw)) normal = raw.replace(/\./g, '')
  if (!/^\d+(\.\d*)?$/.test(normal)) return null
  const cents = Math.round(Number(normal) * 100)
  return Number.isSafeInteger(cents) ? cents : null
}

function whole(text) {
  const raw = String(text ?? '').trim()
  if (!raw) return 0
  return /^\d{1,4}$/.test(raw) ? Number(raw) : null
}

// Divisão com arredondamento ao centavo mais próximo, meio para cima.
function share(value, part, total) {
  return Math.floor((value * part * 2 + total) / (total * 2))
}

// Saldo na perspectiva do inquilino: positivo, ele recebe; negativo, ele paga.
// Os reparos ficam à parte: é o ponto que mais se discute, então a estimativa
// mostra o saldo com e sem eles.
export function estimate(input) {
  const money = {
    deposit: parseCents(input.deposit), rent: parseCents(input.rent),
    bills: parseCents(input.bills), repairs: parseCents(input.repairs),
    penalty: input.early ? parseCents(input.penalty) : 0
  }
  const days = whole(input.rentDays)
  const term = input.early ? whole(input.termMonths) : 0
  const missing = input.early ? whole(input.missingMonths) : 0
  const errors = Object.keys(money).filter((key) => money[key] === null)
  if (days === null) errors.push('rentDays')
  if (term === null) errors.push('termMonths')
  if (missing === null) errors.push('missingMonths')
  // Multa sem os meses não se rateia: cobrar inteira seria um palpite.
  if (input.early && money.penalty > 0 && (!term || missing === 0 || missing > term)) errors.push('penaltyMonths')
  if (days > 0 && money.rent === 0) errors.push('rentMissing')
  if (errors.length) return { ready: false, errors }

  const rentDue = share(money.rent, days, 30)
  const penaltyDue = input.early && money.penalty ? share(money.penalty, missing, term) : 0
  const without = money.deposit - rentDue - money.bills - penaltyDue
  const withRepairs = without - money.repairs
  const empty = !money.deposit && !rentDue && !money.bills && !penaltyDue && !money.repairs
  const lines = [
    ['Caução', money.deposit],
    ['Aluguel em aberto', -rentDue],
    ['Contas em aberto', -money.bills],
    ['Multa proporcional', -penaltyDue],
    ['Reparos em discussão', -money.repairs]
  ].filter(([, value]) => value !== 0)
  return { ready: !empty, errors: [], without, withRepairs, repairs: money.repairs, lines }
}

export function formatCents(cents) {
  const abs = Math.abs(cents)
  const units = String(Math.floor(abs / 100)).replace(/\B(?=(\d{3})+(?!\d))/g, '.')
  return `R$\u00a0${units},${String(abs % 100).padStart(2, '0')}`
}

// Frase do resultado para quem está olhando: inquilino ou proprietário.
export function estimateHeadline(result, side) {
  if (!result?.ready) return null
  const receives = (value) => (side === 'tenant' ? value > 0 : value < 0)
  const verb = (value) => {
    if (side === 'tenant') return receives(value) ? 'a receber' : 'a pagar'
    return receives(value) ? 'a receber' : 'a devolver'
  }
  const { without, withRepairs } = result
  const phrase = (value) => (value === 0 ? 'nada a pagar' : `${formatCents(value)} ${verb(value)}`)
  if (without === withRepairs) {
    return without === 0 ? 'Ninguém deve nada' : `Cerca de ${phrase(without)}`
  }
  if (without !== 0 && withRepairs !== 0 && Math.sign(without) === Math.sign(withRepairs)) {
    const [low, high] = [Math.abs(without), Math.abs(withRepairs)].sort((a, b) => a - b)
    return `Entre ${formatCents(low)} e ${formatCents(high)} ${verb(without)}`
  }
  return `De ${phrase(withRepairs)} a ${phrase(without)}`
}
