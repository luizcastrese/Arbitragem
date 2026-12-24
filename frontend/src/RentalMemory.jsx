import { useEffect, useMemo, useState } from 'react'
import { Calculator, Clock3, FileText, Link2, MessageSquare, Scale } from 'lucide-react'

// Tudo o que é número vem do backend (memória travada e visão consolidada).
// Aqui só se apresenta: nenhuma regra financeira é refeita no navegador.

const labels = {
  amount: 'Valor de origem', rent: 'Aluguel na contratação', income: 'Rendimentos',
  start: 'Início', end: 'Último dia', months: 'Prazo em meses', keys: 'Chaves', allocation: 'Atribuição',
  convention: 'Rateio', due: 'Vencimento', through: 'Fim da mora', index: 'Índice',
  interest_bps: 'Juros', fine_bps: 'Multa', adjustment_bps: 'Correção',
  depreciation_bps: 'Depreciação'
}

// Memórias locacao-1 usavam fim exclusivo e juros diários.
const legacy = { end: 'Fim exclusivo', daily_bps: 'Juros diários' }

const KIND_LABELS = {
  'caução': 'Caução', multa: 'Multa por saída antecipada', aluguel: 'Aluguel', 'ordinário': 'Despesa ordinária',
  'extraordinário': 'Despesa extraordinária', IPTU: 'IPTU', 'água': 'Água', energia: 'Energia', 'gás': 'Gás',
  outro: 'Outro encargo', reparo: 'Reparo', 'crédito': 'Crédito documentado'
}

// Norma que orienta cada regra do framework. É referência, não conclusão.
const NORMS = {
  deposit: 'Lei 8.245/91, art. 38, § 2º (caução em dinheiro e rendimentos)',
  penalty: 'Lei 8.245/91, art. 4º (multa proporcional e dispensa por transferência)',
  condition: 'Lei 8.245/91, arts. 22, V, e 23, III (vistorias, desgaste e dano)',
  charges: 'Lei 8.245/91, arts. 22 e 23 (aluguel, encargos e despesas)'
}

const EVIDENCE = {
  comprovado: { label: 'Fato comprovado', tone: 'proven' },
  alegado: { label: 'Alegação', tone: 'alleged' },
  contestado: { label: 'Ponto contestado', tone: 'contested' },
  estimado: { label: 'Estimativa', tone: 'alleged' },
  indeterminado: { label: 'Informação insuficiente', tone: 'missing' }
}

// Linguagem comum para as chaves de posição do backend.
const POSITION_LABEL = {
  incontroverso: 'Os dois concordam', contestado: 'Em discussão', indeterminado: 'Sem valor fechado',
  aguardando_manifestacao: 'Falta alguém responder', esclarecimento_pendente: 'Pergunta sem resposta'
}

const POSITION_TONE = {
  incontroverso: 'proven', contestado: 'contested', indeterminado: 'missing',
  esclarecimento_pendente: 'alleged', aguardando_manifestacao: 'neutral'
}

const LEGEND = [
  ['proven', 'Fato comprovado', 'trecho literal de documento admitido'],
  ['alleged', 'Alegação', 'afirmado por uma parte, sem prova suficiente'],
  ['inference', 'Leitura da IA', 'parâmetro extraído e conferido contra o trecho'],
  ['rule', 'Regra contratual', 'cláusula ou fundamento indicado'],
  ['norm', 'Norma', 'dispositivo legal de referência'],
  ['result', 'Resultado determinístico', 'fórmula aplicada em centavos'],
  ['contested', 'Ponto contestado', 'uma das partes não concorda'],
  ['missing', 'Informação insuficiente', 'falta prova ou dado para calcular']
]

const SCOPES = [
  ['fato', 'O fato', 'O que aconteceu e os documentos que o provam'],
  ['interpretacao', 'A regra', 'A cláusula ou a lei aplicada ao fato'],
  ['lancamento', 'O valor', 'O valor deste item, como calculado']
]
const SCOPE_NAME = { fato: 'ao fato', interpretacao: 'à regra', lancamento: 'ao valor' }

const STANCE_TEXT = {
  concorda: 'concorda', contesta: 'não concorda', esclarecer: 'perguntou', responde: 'responde'
}

export function brl(value) {
  if (value === null || value === undefined) return 'Indeterminado'
  const n = BigInt(value)
  const abs = n < 0n ? -n : n
  return (n < 0n ? '−' : '') + 'R$\u00a0' + (abs / 100n).toLocaleString('pt-BR') + ',' + String(abs % 100n).padStart(2, '0')
}

// 100 pontos-base = 1%.
function percent(bps) {
  return (Number(bps) / 100).toLocaleString('pt-BR', { maximumFractionDigits: 4 }) + '%'
}

function sumCents(...values) {
  return values.reduce((total, value) => total + BigInt(value || 0), 0n)
}

function when(iso) {
  if (!iso) return ''
  return new Date(iso).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' })
}

function Tag({ tone, children }) {
  return <span className={`evidence-tag tone-${tone}`}>{children}</span>
}

function Quote({ source, onOpen }) {
  return <blockquote className="trace-quote tone-proven">
    <q>{source.quote}</q>
    <footer>
      <button type="button" className="link-button" onClick={() => onOpen?.(source.document_id)}>
        <FileText size={13} aria-hidden="true" /> {source.name || 'Documento'} · {source.document_id}
      </button>
      <span> · trecho {source.id}</span>
    </footer>
  </blockquote>
}

function Parameters({ line }) {
  const data = line.inputs || {}
  const map = line.version === 'locacao-1' ? { ...labels, ...legacy } : labels
  const rows = Object.entries(map).filter(([key]) => data[key] != null).map(([key, label]) => [label,
    ['amount', 'rent', 'income'].includes(key) ? brl(data[key])
      : key.endsWith('_bps') ? percent(data[key]) + ' (' + data[key] + ' pontos-base)'
        + (key === 'interest_bps' && data.interest_period ? ' ao ' + data.interest_period : '')
        : String(data[key])])
  Object.entries(line.details || {}).forEach(([key, value]) => rows.push([key, key === 'limite' ? brl(value) : String(value)]))
  ;(data.payments || []).forEach(p => rows.push(['Dedução em ' + p.day, brl(p.amount)]))
  if (!rows.length) return null
  return <dl className="trace-params">
    {rows.map(([k, v], i) => <div key={i}><dt>{k}</dt><dd>{v}</dd></div>)}
  </dl>
}

function Statements({ items, parties, roleOf }) {
  if (!items.length) return <p className="trace-empty">Ninguém respondeu sobre este item ainda.</p>
  return <ol className="statement-thread">
    {items.map(item => <li key={item.id} className={item.current === false ? 'stale' : ''}>
      <strong>{parties[item.party]}{roleOf[item.party] ? ` (${roleOf[item.party]})` : ''}</strong>{' '}
      {STANCE_TEXT[item.stance] || item.stance}
      {item.scope && <> quanto {SCOPE_NAME[item.scope]}</>}
      <span className="statement-meta"> · {when(item.created_at)}{item.current === false && ' · versão anterior da memória'}</span>
      {item.text && <p>{item.text}</p>}
      {item.document_id && <small>Documento de apoio · {item.document_id}</small>}
    </li>)}
  </ol>
}

function StatementForm({ line, scenario, view, actingAs, documents, onSubmit, busy, questions, parties }) {
  const [stance, setStance] = useState('concorda')
  const [scope, setScope] = useState('lancamento')
  const [text, setText] = useState('')
  const [documentId, setDocumentId] = useState('')
  const [replyTo, setReplyTo] = useState('')
  const answerable = questions.filter(q => q.party !== actingAs)
  const needsText = stance !== 'concorda'
  const ready = !busy && (!needsText || text.trim().length >= 10) && (stance !== 'responde' || replyTo)

  function submit(event) {
    event.preventDefault()
    onSubmit({
      target: 'line', item: line.id, scenario_index: scenario.index, scenario_sha256: scenario.sha256,
      memory_sha256: view.memory_sha256, stance,
      scope: ['concorda', 'contesta'].includes(stance) ? scope : null,
      text, document_id: documentId || null, reply_to: stance === 'responde' ? replyTo : null
    }).then(ok => { if (ok) { setText(''); setDocumentId('') } })
  }

  return <form className="statement-form" onSubmit={submit}>
    <fieldset className="segmented">
      <legend>O que você acha deste valor? ({parties[actingAs]})</legend>
      {[['concorda', 'Concordo'], ['contesta', 'Não concordo'], ['esclarecer', 'Quero perguntar'],
        ...(answerable.length ? [['responde', 'Responder']] : [])].map(([key, name]) =>
        <label key={key} className={stance === key ? 'active' : ''}>
          <input type="radio" name={`stance-${line.id}`} value={key} checked={stance === key} onChange={() => setStance(key)} />
          {name}
        </label>)}
    </fieldset>
    {['concorda', 'contesta'].includes(stance) && <fieldset className="scope-choice">
      <legend>Sobre o quê</legend>
      {SCOPES.map(([key, name, hint]) => <label key={key}>
        <input type="radio" name={`scope-${line.id}`} value={key} checked={scope === key} onChange={() => setScope(key)} />
        <span><strong>{name}</strong> <small>{hint}</small></span>
      </label>)}
    </fieldset>}
    {stance === 'responde' && <label>Pergunta da outra parte
      <select value={replyTo} onChange={e => setReplyTo(e.target.value)} required>
        <option value="">Escolha</option>
        {answerable.map(q => <option key={q.id} value={q.id}>{q.text.slice(0, 90)}</option>)}
      </select>
    </label>}
    <label>{needsText ? 'Justificativa' : 'Observação (opcional)'}
      <textarea rows={3} value={text} onChange={e => setText(e.target.value)} maxLength={4000}
        placeholder={stance === 'contesta' ? 'Explique o que está errado e por quê.' : ''} />
    </label>
    <label>Documento de apoio (opcional)
      <select value={documentId} onChange={e => setDocumentId(e.target.value)}>
        <option value="">Nenhum</option>
        {documents.map(d => <option key={d.id} value={d.id}>{d.id} · {d.name}</option>)}
      </select>
    </label>
    <p className="form-note">Concordar com um item não é aceitar a proposta.</p>
    <button className="button primary" disabled={!ready}>Enviar resposta</button>
  </form>
}

function LineDetail({ line, consolidated, scenario, view, actingAs, documents, onSubmit, busy, parties, roleOf, openDocument, canSpeak }) {
  const rule = String(line.rule || '').split(':').pop()
  const statements = view.statements.filter(s => s.target === 'line' && s.item === line.id && s.scenario_index === scenario.index)
  const current = statements.filter(s => s.current)
  const questions = current.filter(s => s.stance === 'esclarecer' && (consolidated?.open_questions || []).includes(s.id))
  const evidence = EVIDENCE[line.status] || EVIDENCE.indeterminado
  return <div className="trace-detail" id={`line-${line.id}`}>
    <header>
      <span className="section-label">{line.side === 'crédito' ? 'A favor do inquilino' : 'A favor do proprietário'} · {line.id}</span>
      <h4>{line.inputs?.description || KIND_LABELS[line.label] || line.label}</h4>
      <div className="trace-tags">
        <Tag tone={evidence.tone}>{evidence.label}</Tag>
        {consolidated && <Tag tone={POSITION_TONE[consolidated.position]}>{POSITION_LABEL[consolidated.position] || consolidated.position_label}</Tag>}
      </div>
    </header>
    <div className="trace-grid">
      <section className="trace-block tone-result">
        <span className="trace-kind">Como chegamos ao valor</span>
        <strong className="trace-value">{line.display || 'Indeterminado'}</strong>
        <code>{line.formula || 'Fórmula não aplicada: faltam dados.'}</code>
        {consolidated?.impact_if_removed != null && <small>
          Sem este item, o saldo do inquilino muda em {brl(consolidated.impact_if_removed)}
          {!scenario.net_is_final && ' (o saldo ainda não está fechado)'}.
        </small>}
      </section>
      {line.issue && <section className="trace-block tone-missing">
        <span className="trace-kind">Informação insuficiente</span>
        <p>{line.issue}</p>
      </section>}
      <section className="trace-block tone-rule">
        <span className="trace-kind">Regra do contrato</span>
        <p>{line.inputs?.basis}</p>
      </section>
      <section className="trace-block tone-norm">
        <span className="trace-kind">Lei de referência</span>
        <p>{NORMS[rule] || 'Regra geral de encargos'}</p>
      </section>
      <section className="trace-block tone-proven">
        <span className="trace-kind">De onde saiu</span>
        {line.sources.length ? line.sources.map((s, i) => <Quote key={i} source={s} onOpen={openDocument} />)
          : <p>Nenhum trecho dos documentos sustenta este item.</p>}
      </section>
    </div>
    <details className="trace-tech">
      <summary>Detalhes técnicos do cálculo</summary>
      <section className="trace-block tone-inference">
        <span className="trace-kind">Parâmetros lidos pela IA, conferidos contra os trechos</span>
        <Parameters line={line} />
      </section>
      <p>Arredondamento {line.rounding} · método {line.version} · {line.unit}</p>
      {!!line.sources.length && <ul>
        {line.sources.map((s, i) => <li key={i}>{s.document_id} · trecho {s.id} · SHA-256 <code>{s.document_sha256}</code></li>)}
      </ul>}
    </details>
    <section className="trace-statements">
      <h5><MessageSquare size={15} aria-hidden="true" /> Respostas</h5>
      <Statements items={statements} parties={parties} roleOf={roleOf} />
      {canSpeak && actingAs && <StatementForm line={line} scenario={scenario} view={view} actingAs={actingAs}
        documents={documents} onSubmit={onSubmit} busy={busy} questions={questions} parties={parties} />}
    </section>
  </div>
}

function Totals({ scenario, consolidated }) {
  const t = consolidated?.totals
  return <div className="statement-totals">
    <dl>
      <div><dt>A favor do inquilino</dt><dd>{brl(scenario.credits)}</dd></div>
      <div><dt>Devoluções e abatimentos já feitos</dt><dd>{brl(scenario.refunds)}</dd></div>
      <div><dt>A favor do proprietário</dt><dd>{brl(scenario.debits)}</dd></div>
      <div><dt>Pagamentos já feitos pelo inquilino</dt><dd>{brl(scenario.payments)}</dd></div>
      <div><dt>Descontado de um lado e do outro</dt><dd>{scenario.offset == null ? 'Não aplicada' : brl(scenario.offset)}</dd></div>
      <div className="final"><dt>Saldo final</dt><dd>{scenario.net == null ? 'Em aberto' : brl(scenario.net)}</dd></div>
    </dl>
    {t && <dl className="position-totals">
      <div className="tone-proven"><dt>Os dois concordam</dt><dd>{brl(consolidated.uncontested_balance)}</dd></div>
      <div className="tone-contested"><dt>Em discussão</dt><dd>{brl(t.contestado['crédito'])} a favor · {brl(t.contestado['débito'])} contra</dd></div>
      <div className="tone-neutral"><dt>Falta alguém responder</dt><dd>{brl(t.aguardando_manifestacao['crédito'] + t.esclarecimento_pendente['crédito'])} a favor · {brl(t.aguardando_manifestacao['débito'] + t.esclarecimento_pendente['débito'])} contra</dd></div>
      <div className="tone-missing"><dt>Sem valor fechado</dt><dd>{consolidated.indeterminate_lines.length} item(ns)</dd></div>
    </dl>}
    <p className="form-note">Valores do ponto de vista do inquilino: positivo, ele recebe; negativo, ele paga. A soma do que os dois já concordam serve para negociar e não é proposta.</p>
  </div>
}

function Scenarios({ memory, index, setIndex, view }) {
  if (memory.scenarios.length < 2) return null
  return <div className="scenario-tabs" role="tablist" aria-label="Cenários condicionais">
    {memory.scenarios.map((s, i) => <button key={i} type="button" role="tab" aria-selected={i === index}
      className={i === index ? 'active' : ''} onClick={() => setIndex(i)}>
      <span>Cenário {String.fromCharCode(65 + i)}</span>
      <strong>{s.net == null ? 'Saldo em aberto' : brl(s.net)}</strong>
      <small>{s.premise}</small>
    </button>)}
    <p className="form-note">Os cenários são alternativos: cada um é uma hipótese completa e os valores de um nunca se somam aos de outro.
      {view && ' Os itens que mudam entre cenários estão marcados com ◆.'}</p>
  </div>
}

function DocumentsIndex({ scenario, onSelectLine, focus }) {
  const docs = {}
  scenario.lines.forEach(line => line.sources.forEach(s => {
    const entry = docs[s.document_id] || (docs[s.document_id] = { id: s.document_id, name: s.name, sha: s.document_sha256, uses: [] })
    entry.uses.push({ line, quote: s.quote, chunk: s.id })
  }))
  const list = Object.values(docs)
  if (!list.length) return <p className="trace-empty">Nenhum documento sustenta lançamentos neste cenário.</p>
  return <div className="doc-index">
    {list.map(doc => <article key={doc.id} id={`doc-${doc.id}`} className={focus === doc.id ? 'focused' : ''}>
      <header><FileText size={16} aria-hidden="true" /> <strong>{doc.name || 'Documento'}</strong> · {doc.id}</header>
      <ul>{doc.uses.map((use, i) => <li key={i}>
        <button type="button" className="link-button" onClick={() => onSelectLine(use.line.id)}>
          <Link2 size={13} aria-hidden="true" /> {use.line.inputs?.description || use.line.label} · {use.line.display || 'Indeterminado'}
        </button>
        <q>{use.quote}</q>
      </li>)}</ul>
    </article>)}
  </div>
}

// O que ainda falta para a conta existir, em linguagem simples.
function memoryMissing(caseData, view) {
  const consent = caseData.consent || {}
  const names = { claimant: caseData.claimant, respondent: caseData.respondent }
  const missing = []
  const notJoined = ['claimant', 'respondent'].filter(p => !consent[p]?.accepted)
  if (notJoined.length) missing.push(`Adesão de ${notJoined.map(p => names[p]).join(' e ')} ao procedimento.`)
  const faltantes = (view?.checklist || []).filter(i => i.status === 'faltante')
  if (faltantes.length) {
    const first = faltantes.slice(0, 3).map(i => i.label).join(', ')
    const rest = faltantes.length > 3 ? ` e mais ${faltantes.length - 3}` : ''
    missing.push(`${faltantes.length} item(ns) do checklist sem documento ou sem marcação de “não se aplica”: ${first}${rest}.`)
  }
  else if (!(caseData.documents || []).length) missing.push('Os documentos do acerto: contrato, entrega das chaves, vistorias e comprovantes.')
  const pendingDocs = (caseData.documents || []).filter(d => !d.contradictory_complete)
  if (pendingDocs.length) missing.push(`Ciência e resposta da outra parte a ${pendingDocs.length} documento(s).`)
  const notReady = ['claimant', 'respondent'].filter(p => !caseData.submission?.[p]?.ready)
  if (notReady.length) missing.push(`${notReady.map(p => names[p]).join(' e ')} ${notReady.length > 1 ? 'precisam' : 'precisa'} declarar a apresentação encerrada.`)
  return missing
}

function MemoryEmpty({ caseData, view }) {
  const ended = caseData.status === 'withdrawn' || caseData.procedure_conclusion === 'withdrawn' || Boolean(caseData.decision_record)
  if (ended) {
    return <section className="calc-card-ui rental-statement rental-empty" aria-labelledby="rental-statement-title">
      <div className="calc-ui-heading">
        <span className="action-icon"><Clock3 size={22} /></span>
        <div>
          <span className="section-label">Conta do acerto</span>
          <h3 id="rental-statement-title">O acerto foi encerrado antes do cálculo</h3>
          <p>Não há conta da Valinor neste caso. O documento final reúne os documentos e o histórico até o encerramento.</p>
        </div>
      </div>
    </section>
  }
  const missing = caseData.manifest_locked ? [] : memoryMissing(caseData, view)
  return <section className="calc-card-ui rental-statement rental-empty" aria-labelledby="rental-statement-title">
    <div className="calc-ui-heading">
      <span className="action-icon"><Clock3 size={22} /></span>
      <div>
        <span className="section-label">Conta do acerto</span>
        <h3 id="rental-statement-title">A conta ainda não está pronta</h3>
        <p>{caseData.manifest_locked
          ? 'Os documentos já foram travados. A Valinor está lendo os documentos e montando cada lançamento; a conta aparece aqui assim que ficar pronta.'
          : 'A Valinor só calcula quando o conjunto de documentos estiver completo e travado. Assim, a conta usa só o que as duas partes viram e puderam responder.'}</p>
      </div>
    </div>
    {!!missing.length && <div className="pending-list">
      <h4>O que falta</h4>
      <ul>{missing.map(item => <li key={item}>{item}</li>)}</ul>
    </div>}
  </section>
}

// Uma frase para quem só quer saber o resultado: quem paga ou devolve, quanto,
// e quanto disso ainda está em disputa.
function PlainSummary({ scenario, consolidated, parties }) {
  const tenant = scenario.tenant
  const landlord = tenant === 'claimant' ? 'respondent' : tenant === 'respondent' ? 'claimant' : null
  const t = consolidated?.totals
  const contested = t ? sumCents(t.contestado?.['crédito'], t.contestado?.['débito']) : null
  let headline
  if (scenario.net == null) headline = 'O saldo ainda não pode ser fechado'
  else if (scenario.net === 0) headline = 'Ninguém paga nada a ninguém'
  else if (scenario.creditor === 'locatário' && landlord) headline = `${parties[landlord]} devolve ${brl(Math.abs(scenario.net))} a ${parties[tenant]}`
  else if (scenario.creditor === 'locador' && tenant) headline = `${parties[tenant]} paga ${brl(Math.abs(scenario.net))} a ${parties[landlord]}`
  else headline = `Saldo de ${brl(Math.abs(scenario.net))}`
  return <div className={`balance-band plain-summary ${scenario.net == null ? 'open' : ''}`} role="status">
    <Scale size={20} aria-hidden="true" />
    <div>
      <strong>{headline}{contested != null && contested > 0n && <> · {brl(contested)} em discussão</>}</strong>
      <span>{scenario.net == null
        ? `Veja abaixo o que falta. Nada foi tratado como zero.`
        : 'Pela conta deste cenário. É uma proposta: só vale com o aceite expresso das duas partes.'}</span>
    </div>
  </div>
}

export default function RentalMemory({ caseData, roles = {}, view, onSubmit, busy, actingAs: actingAsProp, setActingAs: setActingAsProp }) {
  const memory = caseData?.locked_manifest?.rental_memory
  const [index, setIndex] = useState(0)
  const [selected, setSelected] = useState(null)
  const [mode, setMode] = useState('lines')
  const [focusDoc, setFocusDoc] = useState(null)
  const [ownActingAs, setOwnActingAs] = useState(roles.claimant ? 'claimant' : roles.respondent ? 'respondent' : null)
  const actingAs = actingAsProp === undefined ? ownActingAs : actingAsProp
  const setActingAs = setActingAsProp || setOwnActingAs

  useEffect(() => {
    if (!actingAs) setActingAs(roles.claimant ? 'claimant' : roles.respondent ? 'respondent' : null)
  }, [roles.claimant, roles.respondent])

  const scenario = memory?.scenarios[Math.min(index, (memory?.scenarios.length || 1) - 1)]
  const consolidated = view?.scenarios?.[index]
  const variable = useMemo(() => {
    if (!memory || memory.scenarios.length < 2) return new Set()
    const results = {}
    memory.scenarios.forEach(s => s.lines.forEach(l => { (results[l.id] ||= new Set()).add(String(l.result)) }))
    return new Set(Object.keys(results).filter(id => results[id].size > 1 || memory.scenarios.some(s => !s.lines.find(l => l.id === id))))
  }, [memory])
  if (!caseData) return null
  if (!memory || !scenario) return <MemoryEmpty caseData={caseData} view={view} />

  const parties = { claimant: caseData.claimant, respondent: caseData.respondent }
  const roleOf = consolidated?.roles || {}
  const canSpeak = Boolean(view?.statements_open && onSubmit && (roles.claimant || roles.respondent))
  const credits = scenario.lines.filter(l => l.side === 'crédito')
  const debits = scenario.lines.filter(l => l.side !== 'crédito')
  const positionOf = id => consolidated?.lines.find(l => l.id === id)

  function openDocument(id) { setMode('documents'); setFocusDoc(id); setTimeout(() => document.getElementById(`doc-${id}`)?.scrollIntoView({ block: 'center' }), 0) }
  function selectLine(id) { setMode('lines'); setSelected(id); setTimeout(() => document.getElementById(`line-${id}`)?.scrollIntoView({ block: 'start' }), 0) }

  function row(item) {
    const p = positionOf(item.id)
    return <li key={item.id}>
      <button type="button" className={`ledger-row ${selected === item.id ? 'active' : ''}`} onClick={() => setSelected(selected === item.id ? null : item.id)}
        aria-expanded={selected === item.id}>
        <span className="ledger-desc"><span>{variable.has(item.id) && <span className="ledger-variable" title="Muda entre cenários" aria-label="Muda entre cenários">◆ </span>}
          {item.inputs?.description || KIND_LABELS[item.label] || item.label}</span>
          <small>{KIND_LABELS[item.label] || item.label} · {item.id}</small></span>
        <span className="ledger-tags">
          <Tag tone={(EVIDENCE[item.status] || EVIDENCE.indeterminado).tone}>{(EVIDENCE[item.status] || EVIDENCE.indeterminado).label}</Tag>
          {p && <Tag tone={POSITION_TONE[p.position]}>{POSITION_LABEL[p.position] || p.position_label}</Tag>}
        </span>
        <span className={`ledger-value ${item.result == null || item.issue ? 'pending' : ''}`}>
          {item.side === 'crédito' ? '' : '−'}{item.display || 'Indeterminado'}</span>
      </button>
      {selected === item.id && <LineDetail line={item} consolidated={p} scenario={{ ...scenario, index, net_is_final: scenario.net != null }}
        view={view || { statements: [], memory_sha256: null }} actingAs={actingAs} documents={caseData.documents || []} onSubmit={onSubmit}
        busy={busy} parties={parties} roleOf={roleOf} openDocument={openDocument} canSpeak={canSpeak} />}
    </li>
  }

  return <section className="calc-card-ui rental-statement" aria-labelledby="rental-statement-title">
    <PlainSummary scenario={scenario} consolidated={consolidated} parties={parties} />

    <div className="calc-ui-heading">
      <span className="action-icon"><Calculator size={22} /></span>
      <div>
        <span className="section-label">Conta do acerto</span>
        <h3 id="rental-statement-title">De onde vem cada valor</h3>
        <p>Toque em um item para ver de onde ele saiu e dizer se concorda.</p>
      </div>
    </div>

    <Scenarios memory={memory} index={index} setIndex={i => { setIndex(i); setSelected(null) }} view={view} />
    <p className="memory-premise"><strong>Premissa do cenário:</strong> {scenario.premise}
      {scenario.tenant && <> · Inquilino: {parties[scenario.tenant]} · Proprietário: {parties[scenario.tenant === 'claimant' ? 'respondent' : 'claimant']}</>}</p>

    {(roles.claimant && roles.respondent) && <label className="acting-as">Responder como
      <select value={actingAs || ''} onChange={e => setActingAs(e.target.value)}>
        <option value="claimant">{parties.claimant}</option>
        <option value="respondent">{parties.respondent}</option>
      </select>
    </label>}

    <div className="trace-switch" role="tablist" aria-label="Navegação">
      <button type="button" role="tab" aria-selected={mode === 'lines'} className={mode === 'lines' ? 'active' : ''} onClick={() => setMode('lines')}>Por valor</button>
      <button type="button" role="tab" aria-selected={mode === 'documents'} className={mode === 'documents' ? 'active' : ''} onClick={() => setMode('documents')}>Por documento</button>
    </div>

    {mode === 'lines' ? <div className="ledger">
      <div>
        <h4>A favor do inquilino</h4>
        <ul className="ledger-list">{credits.map(row)}</ul>
        {!credits.length && <p className="trace-empty">Nada a favor do inquilino.</p>}
      </div>
      <div>
        <h4>A favor do proprietário</h4>
        <ul className="ledger-list">{debits.map(row)}</ul>
        {!debits.length && <p className="trace-empty">Nada a favor do proprietário.</p>}
      </div>
    </div> : <DocumentsIndex scenario={scenario} onSelectLine={selectLine} focus={focusDoc} />}

    <Totals scenario={scenario} consolidated={consolidated} />
    {scenario.agreement?.kind === 'authorization' && <p><span className="trace-kind">Desconto na caução</span> Os dois autorizaram neste acerto descontar da caução os débitos comprovados.</p>}
    {scenario.agreement && scenario.agreement.kind !== 'authorization' && <div><span className="trace-kind">Cláusula que permite descontar</span><Quote source={scenario.agreement} onOpen={openDocument} /></div>}

    {!!scenario.pending.length && <div className="pending-list tone-missing">
      <h4>O que falta para fechar o saldo</h4>
      <ul>{scenario.pending.map(p => <li key={p}>{p}</li>)}</ul>
      {scenario.pending.some(p => /compensa/i.test(p)) && <p>Há valores para os dois lados, mas nenhum documento diz que um pode ser descontado do outro, e os dois não autorizaram o desconto antes de a conta começar. Sem isso, a Valinor mostra cada valor e não propõe um saldo único.</p>}
    </div>}

    <details className="trace-legend">
      <summary>Como ler as marcações</summary>
      <ul>{LEGEND.map(([tone, name, hint]) => <li key={tone}><Tag tone={tone}>{name}</Tag> {hint}</li>)}</ul>
      <p>Mostrar a fonte não garante que o valor está certo: permite conferir. Se um trecho não sustenta o que se afirma, diga que não concorda.</p>
    </details>
    <details className="trace-tech memory-foot">
      <summary>Detalhes técnicos (versão do método e hashes)</summary>
      <p>Método {view?.memory_version || scenario.version}</p>
      <p>Cenário · SHA-256 <code>{scenario.sha256}</code></p>
      {view?.memory_sha256 && <p>Memória · SHA-256 <code>{view.memory_sha256}</code></p>}
      <ul>{[...new Map(scenario.lines.flatMap(l => l.sources).map(s => [s.document_id, s])).values()]
        .map(s => <li key={s.document_id}>{s.name || 'Documento'} · {s.document_id} · SHA-256 <code>{s.document_sha256}</code></li>)}</ul>
      <p>Os hashes permitem conferir que nenhum documento nem a conta mudaram depois da trava.</p>
    </details>
  </section>
}
