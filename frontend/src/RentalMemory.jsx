import { Calculator } from 'lucide-react'

const labels = {
  amount: 'Valor de origem', rent: 'Aluguel na contratação', income: 'Rendimentos',
  start: 'Início', end: 'Último dia', months: 'Prazo em meses', keys: 'Chaves', allocation: 'Atribuição',
  convention: 'Rateio', due: 'Vencimento', through: 'Fim da mora', index: 'Índice',
  interest_bps: 'Juros', fine_bps: 'Multa', adjustment_bps: 'Correção',
  depreciation_bps: 'Depreciação'
}

// Memórias locacao-1 usavam fim exclusivo e juros diários.
const legacy = { end: 'Fim exclusivo', daily_bps: 'Juros diários' }

function brl(value) {
  const n = BigInt(value)
  return 'R$ ' + (n / 100n).toLocaleString('pt-BR') + ',' + String(n % 100n).padStart(2, '0')
}

function Source({ source }) {
  return <div className="calc-citation">
    <strong>{source.name || source.document_id}</strong> · {source.id}
    <q>{source.quote}</q>
    <small>SHA-256 do documento · {source.document_sha256}</small>
  </div>
}

function Entry({ line }) {
  const data = line.inputs
  return <details className="memory-details">
    <summary>
      {line.side} · {line.label} · {data.description} — {line.display || 'Indeterminado'}{' '}
      <span className={line.issue ? 'chip warn' : 'chip ok'}>{line.status}</span>
    </summary>
    <p>{data.basis}</p>
    <strong>{line.formula}</strong>
    <ul>
      {Object.entries(line.version === 'locacao-1' ? { ...labels, ...legacy } : labels).filter(([key]) => data[key] != null).map(([key, label]) =>
        <li key={key}>{label} · {['amount', 'rent', 'income'].includes(key)
          ? brl(data[key]) : key.endsWith('_bps') ? data[key] + ' pontos-base'
            + (key === 'interest_bps' && data.interest_period ? ' ao ' + data.interest_period : '') : data[key]}</li>)}
      {Object.entries(line.details || {}).map(([key, value]) =>
        <li key={key}>{key} · {key === 'limite' ? brl(value) : value}</li>)}
      {data.payments.map((p, i) => <li key={i}>Dedução em {p.day} · {brl(p.amount)}</li>)}
    </ul>
    {line.sources.map((s, i) => <Source key={i} source={s} />)}
    <small>{line.id} · {line.version} · Arredondamento {line.rounding}</small>
  </details>
}

export default function RentalMemory({ memory, parties }) {
  if (!memory) return null
  return <section className="calc-card-ui" style={{ overflowWrap: 'anywhere' }}>
    <div className="calc-ui-heading">
      <span className="action-icon"><Calculator size={22} /></span>
      <div>
        <span className="section-label">Liquidação locatícia</span>
        <h3>Acerto de saída do imóvel</h3>
        <p>Valores na perspectiva do locatário. A proposta depende do aceite de ambas as partes.</p>
      </div>
    </div>
    {memory.scenarios.map((s, index) => <article key={index}>
      <span className="section-label">{memory.scenarios.length > 1 && 'Cenário condicional ' + (index + 1)}</span>
      <h3>{s.summary}</h3>
      {s.tenant && <p>Locatário · {parties[s.tenant]}<br />
        Locador · {parties[s.tenant === 'claimant' ? 'respondent' : 'claimant']}</p>}
      <p>{s.premise}</p>
      <p>Créditos brutos {brl(s.gross_credits)} − devoluções e abatimentos {brl(s.refunds)}<br />
        Débitos brutos {brl(s.gross_debits)} − pagamentos {brl(s.payments)}</p>
      <p>Créditos comprovados <strong>{brl(s.credits)}</strong> · Débitos comprovados <strong>{brl(s.debits)}</strong>
        {s.offset != null && <> · Compensação proposta {brl(s.offset)}</>}</p>
      {s.agreement && <Source source={s.agreement} />}
      {s.lines.map((line, i) => <Entry key={i} line={line} />)}
      {!!s.pending.length && <>
        <h4>O que falta esclarecer</h4>
        <ul>{s.pending.map(p => <li key={p}>{p}</li>)}</ul>
      </>}
      <small className="memory-foot">SHA-256 · {s.sha256}</small>
    </article>)}
  </section>
}
