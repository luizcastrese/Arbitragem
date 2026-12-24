// Contas e rótulos do painel "Inteligência e seleção de modelos". Dado ausente
// aparece como "sem dado", nunca como zero.

export const STAGE_LABELS = {
  extractor: 'Leitura dos documentos',
  conciliator: 'Conciliação',
  organizer: 'Organização',
  judge: 'Análise',
  reviewer: 'Conferência',
  appeal: 'Recurso',
  embedding: 'Busca nos documentos',
  selector: 'Escolha dos modelos',
  steward: 'Condução do caso'
}

export const STATE_LABELS = {
  descoberto: 'Descoberto',
  em_avaliacao: 'Em avaliação',
  homologado: 'Homologado',
  restrito: 'Restrito',
  suspenso: 'Suspenso',
  descontinuado: 'Descontinuado'
}

export const BASIS_LABELS = {
  benchmark: 'Benchmark próprio',
  excecao: 'Exceção registrada',
  herdada: 'Herdado, sem benchmark próprio'
}

export const SOURCE_LABELS = {
  optimizer: 'Otimizador',
  selector_agent: 'Agente, conferido pelo otimizador',
  operator_pin: 'Fixado pela operação',
  configuration: 'Configuração',
  unavailable: 'Indisponível'
}

export const usd = (value, digits = 4) => (
  value === null || value === undefined
    ? 'sem dado'
    : `US$ ${value.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: digits })}`
)
export const pct = (value) => (value === null || value === undefined ? 'sem dado' : `${Math.round(value * 100)}%`)
export const seconds = (ms) => (ms === null || ms === undefined ? 'sem dado' : `${(ms / 1000).toFixed(1).replace('.', ',')} s`)

// Só modelos medidos com benchmark próprio e custo conhecido entram no gráfico.
export function costQualityPoints(rows = []) {
  return rows
    .filter((row) => row.own_benchmark && row.expected_cost_usd !== null && row.expected_cost_usd !== undefined)
    .map((row) => ({
      id: row.id,
      cost: row.expected_cost_usd,
      quality: row.own_benchmark.correct / row.own_benchmark.n,
      low: row.own_benchmark.interval[0],
      high: row.own_benchmark.interval[1],
      n: row.own_benchmark.n
    }))
}

// Fronteira de Pareto: ninguém é ao mesmo tempo mais barato e melhor.
export function paretoFront(points) {
  const sorted = [...points].sort((a, b) => a.cost - b.cost || b.quality - a.quality)
  let best = -Infinity
  return sorted.filter((point) => {
    if (point.quality <= best) return false
    best = point.quality
    return true
  })
}

// Aceita vírgula ou ponto. Vazio vira nulo (sem limite).
export function parseNumber(text) {
  const clean = String(text ?? '').trim().replace(',', '.')
  if (!clean) return null
  const value = Number(clean)
  return Number.isFinite(value) ? value : NaN
}
