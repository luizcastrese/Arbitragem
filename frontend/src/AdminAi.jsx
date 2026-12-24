import { useCallback, useEffect, useState } from 'react'
import { AlertTriangle, RefreshCw } from 'lucide-react'
import {
  BASIS_LABELS, SOURCE_LABELS, STAGE_LABELS, STATE_LABELS, costQualityPoints, paretoFront, parseNumber, pct, seconds, usd
} from './aiView.js'
import { LoadingState, Modal } from './ui.jsx'

const when = (value) => (value ? new Date(value).toLocaleString('pt-BR') : 'nunca')
const TONES = { homologado: 'ok', restrito: 'warn', em_avaliacao: 'neutral', suspenso: 'bad', descontinuado: 'bad' }
const WEIGHTS = [['quality', 'Qualidade'], ['cost', 'Custo'], ['latency', 'Tempo'], ['risk', 'Risco'], ['uncertainty', 'Incerteza']]

function Table({ head, children, caption }) {
  return (
    <div className="adm-table-wrap">
      <table className="adm-table">
        {caption && <caption className="ai-caption">{caption}</caption>}
        <thead><tr>{head.map((item) => <th key={item} scope="col">{item}</th>)}</tr></thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
}

export default function AdminAi({ api, setError, setNotice }) {
  const [data, setData] = useState(null)
  const [busy, setBusy] = useState(false)
  const [stage, setStage] = useState('extractor')
  const [editing, setEditing] = useState(null)

  const run = useCallback(async (call, done) => {
    setBusy(true)
    try {
      setData(await call())
      setError('')
      if (done) setNotice(done)
      return true
    } catch (err) {
      setError(err.message)
      return false
    } finally {
      setBusy(false)
    }
  }, [setError, setNotice])

  // Só na abertura: `api` muda a cada render do aplicativo.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { run(() => api('/admin/ai')) }, [])
  if (!data) return busy ? <LoadingState /> : null

  const { policy, catalog } = data
  const rows = data.ranking[stage] || []
  const live = catalog.source !== 'snapshot'
  return (
    <div className="adm-stack">
      <div className="adm-row between">
        <h2>Inteligência e seleção de modelos</h2>
        <button type="button" className="button ghost compact" disabled={busy}
          onClick={() => run(() => api('/admin/ai/catalog/refresh', { method: 'POST' }), 'Catálogo atualizado.')}>
          <RefreshCw size={15} aria-hidden="true" /> Atualizar catálogo
        </button>
      </div>
      {data.infeasible && (
        <p className="ai-alert" role="alert"><AlertTriangle size={18} aria-hidden="true" /> {data.infeasible}. Novos casos não travam até isso ser resolvido.</p>
      )}

      <div className="adm-cards">
        <div className="adm-card"><strong>v{policy.version}</strong><span>Política vigente</span><small>{policy.version ? `Mudada em ${when(policy.history[0]?.created_at)}` : 'A que vem com o sistema'}</small></div>
        <div className="adm-card"><strong>{catalog.models}</strong><span>Modelos no catálogo</span><small>{live ? `Consultado em ${when(catalog.fetched_at)}` : 'Lista de contingência: a OpenRouter ainda não foi consultada'}</small></div>
        <div className="adm-card"><strong>{data.models.filter((m) => ['homologado', 'restrito'].includes(m.state)).length}</strong><span>Modelos liberados</span><small>Estar no catálogo não libera o uso</small></div>
        <div className="adm-card"><strong>{policy.payload.budget_usd === null ? '—' : usd(policy.payload.budget_usd, 2)}</strong><span>Teto por procedimento</span><small>Se nada couber, o caso não trava; a qualidade exigida não baixa</small></div>
      </div>

      <h3>Escolha de hoje para um caso médio</h3>
      <Table head={['Etapa', 'Modelo', 'Quem escolheu', 'Alternativas']}>
        {Object.entries(data.picks).map(([name, pick]) => (
          <tr key={name}>
            <td>{STAGE_LABELS[name] || name}</td>
            <td>{pick.unavailable ? 'Sem modelo admissível' : pick.model}</td>
            <td>{SOURCE_LABELS[pick.source] || pick.source}</td>
            <td>{pick.alternates.join(', ') || 'nenhuma'}</td>
          </tr>
        ))}
      </Table>

      <div className="adm-row between">
        <h3>Ranking por etapa</h3>
        <label className="ai-inline">Etapa
          <select value={stage} onChange={(event) => setStage(event.target.value)}>
            {data.stages.map((name) => <option key={name} value={name}>{STAGE_LABELS[name]}</option>)}
          </select>
        </label>
      </div>
      <Table head={['Modelo', 'Nota final', 'Qualidade estimada', 'Benchmark próprio', 'Índice externo', 'Custo por chamada', 'Tempo mediano']}>
        {rows.map((row) => (
          <tr key={row.id}>
            <td>{row.id}</td>
            <td>{row.score.toFixed(3).replace('.', ',')}</td>
            <td>{pct(row.quality)} <small>incerteza de {pct(row.uncertainty)}</small></td>
            <td>{row.own_benchmark
              ? <>{row.own_benchmark.correct} de {row.own_benchmark.n} <small>entre {pct(row.own_benchmark.interval[0])} e {pct(row.own_benchmark.interval[1])}</small></>
              : 'sem dado'}</td>
            <td>{row.external_score ?? 'sem dado'}{row.external_score !== null && <small>{row.external_index}</small>}</td>
            <td>{usd(row.expected_cost_usd)}</td>
            <td>{seconds(row.observed_latency_ms)}</td>
          </tr>
        ))}
        {Object.entries(data.discarded[stage] || {}).map(([id, reason]) => (
          <tr key={id} className="ai-out"><td>{id}</td><td colSpan={6}>Fora: {reason.startsWith('estado ') && STATE_LABELS[reason.slice(7)] ? `está “${STATE_LABELS[reason.slice(7)]}”` : reason}</td></tr>
        ))}
      </Table>
      <CostQuality rows={rows} />
      <p className="adm-muted">{catalog.attribution}{catalog.benchmarks?.as_of ? ` Data dos índices: ${catalog.benchmarks.as_of}.` : ''} Eles só ajudam enquanto falta benchmark próprio.</p>

      <h3>Modelos e estados</h3>
      <Table head={['Modelo', 'Estado', 'Etapas liberadas', 'Base', 'Preço (US$ por milhão)', '']}>
        {data.models.map((model) => (
          <tr key={model.id}>
            <td>{model.id}{model.absent && <small>Não consta do catálogo atual</small>}</td>
            <td><span className={`adm-badge ${TONES[model.state] || 'neutral'}`}>{STATE_LABELS[model.state]}</span></td>
            <td>{model.entry.stages.map((name) => STAGE_LABELS[name]).join(', ') || 'nenhuma'}</td>
            <td>{BASIS_LABELS[model.entry.basis] || '—'}</td>
            <td>{model.prompt_price?.toLocaleString('pt-BR') ?? '—'} entrada · {model.completion_price?.toLocaleString('pt-BR') ?? '—'} saída</td>
            <td><button type="button" className="adm-link" onClick={() => setEditing({ id: model.id, state: model.state, stages: model.entry.stages })}>Mudar</button></td>
          </tr>
        ))}
      </Table>
      {catalog.discovered.length > 0 && (
        <label className="ai-inline">Avaliar um modelo descoberto ({catalog.discovered.length})
          <select value="" onChange={(event) => setEditing({ id: event.target.value, state: 'descoberto', stages: [] })}>
            <option value="" disabled>Escolha</option>
            {catalog.discovered.map((id) => <option key={id}>{id}</option>)}
          </select>
        </label>
      )}

      <h3>Uso real nos últimos 30 dias</h3>
      <Observed observed={data.observed} />
      <Consumption days={data.consumption} />

      <h3>Benchmarks próprios</h3>
      {data.benchmarks.length === 0
        ? <p className="adm-muted">Nenhum resultado com modelo real ainda. A bateria e o custo estimado estão em docs/selecao-de-modelos.md.</p>
        : <Table head={['Quando', 'Etapa', 'Modelo', 'Base', 'Certos', 'Erros comuns', 'Erros críticos', 'Intervalo de 95%']}>
          {data.benchmarks.map((item) => (
            <tr key={`${item.created_at}${item.stage}${item.model}`}>
              <td>{when(item.created_at)}</td><td>{STAGE_LABELS[item.stage]}</td><td>{item.model}</td>
              <td>{item.dataset} · {item.split}</td><td>{item.correct} de {item.n}</td><td>{item.minor}</td><td>{item.critical}</td>
              <td>{pct(item.interval[0])} a {pct(item.interval[1])}</td>
            </tr>
          ))}
        </Table>}

      <PolicyForm key={policy.version} policy={policy} busy={busy} stages={data.stages}
        onSave={(body) => run(() => api('/admin/ai/policy', { method: 'PUT', body }), 'Política salva. Vale para os próximos casos.')} />

      <h3>Versões da política</h3>
      {policy.history.length === 0 ? <p className="adm-muted">Nenhuma mudança feita.</p> : (
        <ul className="adm-timeline">
          {policy.history.map((item) => <li key={item.version}><time>{when(item.created_at)}</time><b>v{item.version}</b><span>{item.reason}</span></li>)}
        </ul>
      )}

      {editing && <StateDialog editing={editing} data={data} busy={busy} onClose={() => setEditing(null)}
        onSave={async (body) => {
          if (await run(() => api('/admin/ai/models', { body }), 'Estado do modelo alterado.')) setEditing(null)
        }} />}
    </div>
  )
}

function Observed({ observed }) {
  const rows = Object.entries(observed).flatMap(([agent, models]) => Object.entries(models).map(([model, stats]) => ({ agent, model, ...stats })))
  if (!rows.length) return <p className="adm-muted">Nenhuma chamada de modelo no período.</p>
  return (
    <Table head={['Etapa', 'Modelo', 'Chamadas', 'Falhas', 'Substituições', 'Escalonamentos', 'Tempo (mediana, P95, P99)', 'Custo', 'Previsto × cobrado']}>
      {rows.map((row) => (
        <tr key={row.agent + row.model}>
          <td>{STAGE_LABELS[row.agent] || row.agent}</td><td>{row.model}</td><td>{row.calls}</td><td>{row.failures}</td>
          <td>{row.fallbacks}</td><td>{row.escalations}</td>
          <td>{row.latency_ms?.n ? [row.latency_ms.p50, row.latency_ms.p95, row.latency_ms.p99].map(seconds).join(' · ') : 'sem dado'}</td>
          <td>{usd(row.cost_usd)}{row.cost_calls < row.calls && <small>conhecido em {row.cost_calls} de {row.calls}</small>}</td>
          <td>{row.expected_vs_actual_usd ? `${usd(row.expected_vs_actual_usd[0])} × ${usd(row.expected_vs_actual_usd[1])}` : 'sem dado'}</td>
        </tr>
      ))}
    </Table>
  )
}

// Dispersão custo × qualidade, com a fronteira. Só com benchmark próprio.
function CostQuality({ rows }) {
  const [active, setActive] = useState(null)
  const points = costQualityPoints(rows)
  if (points.length < 2) return <p className="adm-muted">O gráfico de custo e qualidade aparece quando dois modelos desta etapa tiverem benchmark próprio e preço.</p>
  const [w, h, left, bottom, top, right] = [640, 280, 48, 40, 16, 150]
  const max = Math.max(...points.map((p) => p.cost)) * 1.1 || 1
  const floor = Math.floor(Math.min(...points.map((p) => p.low)) * 10) / 10
  const x = (value) => left + (value / max) * (w - left - right)
  const y = (value) => h - bottom - ((value - floor) / (1 - floor)) * (h - bottom - top)
  const front = paretoFront(points)
  const ticks = [floor, (floor + 1) / 2, 1]
  const shown = points.find((p) => p.id === active)
  return (
    <figure className="ai-chart">
      <figcaption>Custo por chamada e acerto no benchmark próprio. A linha liga os modelos que nenhum outro supera nos dois critérios; a barra vertical é o intervalo de 95%.</figcaption>
      <svg viewBox={`0 0 ${w} ${h}`} role="img" aria-label="Custo por chamada e acerto por modelo; os valores estão na tabela acima">
        {ticks.map((tick) => <g key={tick}><line x1={left} x2={w - right} y1={y(tick)} y2={y(tick)} className="ai-grid" /><text x={left - 8} y={y(tick) + 4} textAnchor="end">{pct(tick)}</text></g>)}
        {[0, max / 2, max].map((tick) => <text key={tick} x={x(tick)} y={h - bottom + 20} textAnchor="middle">{usd(tick, 3)}</text>)}
        <polyline points={front.map((p) => `${x(p.cost)},${y(p.quality)}`).join(' ')} className="ai-front" />
        {points.map((p) => (
          <g key={p.id} tabIndex={0} onPointerEnter={() => setActive(p.id)} onPointerLeave={() => setActive(null)} onFocus={() => setActive(p.id)} onBlur={() => setActive(null)}
            aria-label={`${p.id}: ${pct(p.quality)}, ${usd(p.cost)}`}>
            <line x1={x(p.cost)} x2={x(p.cost)} y1={y(p.low)} y2={y(p.high)} className="ai-interval" />
            <circle cx={x(p.cost)} cy={y(p.quality)} r={16} fill="transparent" />
            <circle cx={x(p.cost)} cy={y(p.quality)} r={active === p.id ? 7 : 5} className="ai-dot" />
            <text x={x(p.cost) + 10} y={y(p.quality) + 4} className="ai-name">{p.id.split('/')[1]}</text>
          </g>
        ))}
      </svg>
      <p className="ai-readout" aria-live="polite">{shown ? <><b>{pct(shown.quality)}</b> de acerto em {shown.n} casos (entre {pct(shown.low)} e {pct(shown.high)}), {usd(shown.cost)} por chamada: {shown.id}</> : 'Passe sobre um ponto para ver os valores.'}</p>
    </figure>
  )
}

function Consumption({ days }) {
  const [active, setActive] = useState(null)
  const priced = days.filter((day) => day.priced > 0)
  if (!priced.length) return <p className="adm-muted">Sem custo registrado no período.</p>
  const max = Math.max(...priced.map((day) => day.cost_usd)) || 1
  const total = priced.reduce((sum, day) => sum + day.cost_usd, 0)
  const shown = priced.find((day) => day.day === active)
  const label = (day) => day.split('-').reverse().slice(0, 2).join('/')
  return (
    <figure className="ai-chart">
      <figcaption>Custo por dia com chamadas. Total conhecido: {usd(total, 2)}.</figcaption>
      <div className="ai-bars">
        {priced.map((day) => (
          <button type="button" key={day.day} onPointerEnter={() => setActive(day.day)} onPointerLeave={() => setActive(null)} onFocus={() => setActive(day.day)} onBlur={() => setActive(null)}
            aria-label={`${label(day.day)}: ${usd(day.cost_usd)} em ${day.priced} chamadas`}>
            <i style={{ height: `${Math.max(2, (day.cost_usd / max) * 120)}px` }} />
          </button>
        ))}
      </div>
      <div className="ai-axis"><span>{label(priced[0].day)}</span>{priced.length > 1 && <span>{label(priced[priced.length - 1].day)}</span>}</div>
      <p className="ai-readout" aria-live="polite">{shown ? <><b>{usd(shown.cost_usd)}</b> em {label(shown.day)}, com custo conhecido em {shown.priced} de {shown.calls} chamadas</> : 'Passe sobre uma barra para ver o dia.'}</p>
    </figure>
  )
}

function StateDialog({ editing, data, busy, onClose, onSave }) {
  const options = [...new Set([editing.state, ...(data.states.transitions[editing.state] || [])])]
  const [state, setState] = useState(editing.state)
  const [stages, setStages] = useState(editing.stages)
  const [reason, setReason] = useState('')
  const [exception, setException] = useState(false)
  const releases = ['homologado', 'restrito'].includes(state)
  const ready = reason.trim().length >= 5 && state !== 'descoberto' && (!releases || stages.length > 0)
  return (
    <Modal onClose={onClose} labelledBy="ai-state-title" size="narrow">
      <form className="dialog-card adm-reason" onSubmit={(event) => {
        event.preventDefault()
        onSave({ base_version: data.policy.version, model: editing.id, state, stages: releases ? stages : [], reason: reason.trim(), exception: releases && exception })
      }}>
        <h2 id="ai-state-title">{editing.id}</h2>
        <label className="mini-field"><span>Estado</span>
          <select value={state} onChange={(event) => setState(event.target.value)}>
            {options.map((name) => <option key={name} value={name}>{STATE_LABELS[name]}</option>)}
          </select>
        </label>
        {releases && <>
          <fieldset className="ai-stages"><legend>Etapas em que pode ser usado</legend>
            {data.stages.map((name) => (
              <label key={name}><input type="checkbox" checked={stages.includes(name)}
                onChange={(event) => setStages(event.target.checked ? [...stages, name] : stages.filter((s) => s !== name))} /> {STAGE_LABELS[name]}</label>
            ))}
          </fieldset>
          <label className="ai-check"><input type="checkbox" checked={exception} onChange={(event) => setException(event.target.checked)} />
            Liberar mesmo sem benchmark próprio suficiente. Fica marcado como exceção.</label>
        </>}
        <label className="mini-field"><span>Motivo (fica no registro de operação)</span>
          <textarea rows={3} maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} required />
        </label>
        <div className="adm-row end">
          <button type="button" className="button ghost compact" onClick={onClose}>Cancelar</button>
          <button className="button primary compact" disabled={busy || !ready}>Salvar</button>
        </div>
      </form>
    </Modal>
  )
}

const FIELDS = [
  ['budget_usd', 'Teto por procedimento (US$, vazio = sem teto)'],
  ['max_latency_ms', 'Tempo máximo por chamada (ms, vazio = sem limite)'],
  ['max_critical_rate', 'Taxa máxima de erro crítico (0 a 0,2)'],
  ['min_sample', 'Casos mínimos para valer o benchmark'],
  ['evidence_max_age_days', 'Validade do benchmark (dias)'],
  ['fallback.max_alternates', 'Alternativas por etapa'],
  ['escalation.max_escalations', 'Novas leituras por caso'],
  ['escalation.max_seconds', 'Tempo máximo para nova leitura (s)'],
  ['escalation.max_cost_usd', 'Gasto máximo antes de nova leitura (US$)'],
  ['selector.tolerance', 'Perda aceita ao seguir o agente (0 a 0,5)'],
  ['catalog.refresh_hours', 'Atualizar o catálogo a cada (horas)'],
  ['catalog.max_age_hours', 'Catálogo vence em (horas)']
]
const read = (payload, path) => path.split('.').reduce((value, key) => value?.[key], payload)

function PolicyForm({ policy, stages, busy, onSave }) {
  const { payload } = policy
  const [fields, setFields] = useState(() => Object.fromEntries(FIELDS.map(([path]) => [path, String(read(payload, path) ?? '').replace('.', ',')])))
  const [grid, setGrid] = useState(() => Object.fromEntries(stages.flatMap((stage) => [
    ...WEIGHTS.map(([name]) => [`${stage}.${name}`, String(payload.weights[stage][name]).replace('.', ',')]),
    [`${stage}.min`, String(payload.min_quality[stage]).replace('.', ',')]
  ])))
  const [mode, setMode] = useState(payload.selector.mode)
  const [alternate, setAlternate] = useState(payload.selector.alternate || '')
  const [escalate, setEscalate] = useState(payload.escalation.enabled)
  const [reason, setReason] = useState('')
  const number = (path) => parseNumber(fields[path])
  const optional = new Set(['budget_usd', 'max_latency_ms'])
  const invalid = FIELDS.some(([path]) => Number.isNaN(number(path)) || (number(path) === null && !optional.has(path)))
    || Object.values(grid).some((text) => { const value = parseNumber(text); return value === null || Number.isNaN(value) })
  const released = Object.entries(payload.models).filter(([, entry]) => ['homologado', 'restrito'].includes(entry.state)).map(([id]) => id)

  function submit(event) {
    event.preventDefault()
    const cell = (key) => parseNumber(grid[key])
    onSave({
      base_version: policy.version,
      reason: reason.trim(),
      policy: {
        budget_usd: number('budget_usd'),
        max_latency_ms: number('max_latency_ms'),
        max_critical_rate: number('max_critical_rate'),
        min_sample: number('min_sample'),
        evidence_max_age_days: number('evidence_max_age_days'),
        fallback: { max_alternates: number('fallback.max_alternates') },
        escalation: {
          enabled: escalate, max_escalations: number('escalation.max_escalations'),
          max_seconds: number('escalation.max_seconds'), max_cost_usd: number('escalation.max_cost_usd')
        },
        selector: { mode, tolerance: number('selector.tolerance'), alternate: alternate || null },
        catalog: { refresh_hours: number('catalog.refresh_hours'), max_age_hours: number('catalog.max_age_hours') },
        weights: Object.fromEntries(stages.map((stage) => [stage, Object.fromEntries(WEIGHTS.map(([name]) => [name, cell(`${stage}.${name}`)]))])),
        min_quality: Object.fromEntries(stages.map((stage) => [stage, cell(`${stage}.min`)]))
      }
    })
  }

  return (
    <details className="ai-policy">
      <summary>Configurar orçamento, exigências e pesos</summary>
      <form className="adm-stack" onSubmit={submit}>
        <p className="adm-muted">Vale para os casos travados depois de salvar. Os já travados seguem com a política deles.</p>
        <div className="ai-fields">
          {FIELDS.map(([path, label]) => (
            <label key={path}><span>{label}</span>
              <input inputMode="decimal" value={fields[path]} onChange={(event) => setFields({ ...fields, [path]: event.target.value })} />
            </label>
          ))}
          <label><span>Agente seletor</span>
            <select value={mode} onChange={(event) => setMode(event.target.value)}>
              <option value="complex">Só em casos complexos</option>
              <option value="always">Em todos os casos</option>
              <option value="off">Desligado</option>
            </select>
          </label>
          <label><span>Modelo reserva do agente seletor</span>
            <select value={alternate} onChange={(event) => setAlternate(event.target.value)}>
              <option value="">Nenhum</option>
              {released.map((id) => <option key={id}>{id}</option>)}
            </select>
          </label>
        </div>
        <label className="ai-check"><input type="checkbox" checked={escalate} onChange={(event) => setEscalate(event.target.checked)} />
          Repetir a leitura com outro modelo quando um dado não se confirmar no trecho citado</label>
        <Table head={['Etapa', ...WEIGHTS.map(([, label]) => label), 'Qualidade mínima (0,5 a 1)']} caption="Pesos e exigência por etapa">
          {stages.map((stage) => (
            <tr key={stage}><td>{STAGE_LABELS[stage]}</td>
              {[...WEIGHTS.map(([name, label]) => [name, label]), ['min', 'Qualidade mínima']].map(([name, label]) => (
                <td key={name}><input className="ai-cell" inputMode="decimal" aria-label={`${label} em ${STAGE_LABELS[stage]}`} value={grid[`${stage}.${name}`]}
                  onChange={(event) => setGrid({ ...grid, [`${stage}.${name}`]: event.target.value })} /></td>
              ))}
            </tr>
          ))}
        </Table>
        <label className="mini-field"><span>Motivo da mudança</span>
          <textarea rows={2} maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} required />
        </label>
        <div className="adm-row end">
          {invalid && <span className="adm-error">Confira os números: há campo vazio ou inválido.</span>}
          <button className="button primary compact" disabled={busy || invalid || reason.trim().length < 5}>Salvar nova versão</button>
        </div>
      </form>
    </details>
  )
}
