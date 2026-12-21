import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, CheckCircle2, Circle, CircleDot, ClipboardList, RefreshCw, Upload } from 'lucide-react'
import RentalMemory from './RentalMemory.jsx'

// Jornada do acerto de saída. O estado de cada etapa vem dos dados do caso e
// da visão consolidada do backend; nada é marcado como feito só pela interface.

const CHECK_TONE = {
  apresentado: 'proven', faltante: 'missing', contestado: 'contested', insuficiente: 'contested',
  nao_se_aplica: 'neutral', aguardando_resposta: 'alleged'
}
const LINKED = new Set(['apresentado', 'contestado', 'insuficiente', 'aguardando_resposta'])

function other(party) { return party === 'claimant' ? 'respondent' : 'claimant' }

function dateOf(iso) {
  return iso ? new Date(iso).toLocaleDateString('pt-BR') : ''
}

export function journey(caseData, view) {
  const names = { claimant: caseData.claimant, respondent: caseData.respondent }
  const consent = caseData.consent || {}
  const checklist = Object.fromEntries((view?.checklist || []).map(item => [item.key, item]))
  const has = key => LINKED.has(checklist[key]?.status)
  const settled = key => has(key) || checklist[key]?.status === 'nao_se_aplica'
  const missingParties = ['claimant', 'respondent'].filter(p => !consent[p]?.accepted)
  const notReady = ['claimant', 'respondent'].filter(p => !caseData.submission?.[p]?.ready)
  const pendingDocs = (caseData.documents || []).filter(d => !d.contradictory_complete)
  const memory = caseData.locked_manifest?.rental_memory
  const scenarios = view?.scenarios || []
  const contested = scenarios.flatMap(s => s.lines.filter(l => l.position === 'contestado'))
  const waiting = scenarios.flatMap(s => s.lines.filter(l => l.position === 'aguardando_manifestacao' || l.position === 'esclarecimento_pendente'))
  const agreement = (caseData.conciliation_rounds || []).some(r => r.agreement?.complete) || caseData.status === 'agreement'
  // Aceite e encerramento vêm do backend: a lista de aceites guarda também
  // aceites de propostas superadas, e um auto emitido não encerra a negociação.
  const accepted = Boolean(view?.proposal_accepted_by_both)
  const withdrawn = caseData.status === 'withdrawn'
  const negotiationClosed = view ? !view.statements_open : agreement || withdrawn
  const closed = Boolean(caseData.decision_record) && negotiationClosed
  const both = 'As duas partes'

  return [
    {
      key: 'partes', title: 'Partes e imóvel', done: !missingParties.length,
      who: missingParties.length === 1 ? names[missingParties[0]] : both,
      next: 'Aceitar os termos do procedimento e qualificar-se com CPF ou CNPJ.',
      pending: missingParties.map(p => `${names[p]} ainda não aderiu`)
    },
    {
      key: 'contrato', title: 'Contrato', done: has('contrato'),
      who: both, next: 'Enviar o contrato de locação e vinculá-lo ao item “Contrato” do checklist.',
      pending: has('contrato') ? [] : ['Contrato não vinculado']
    },
    {
      key: 'saida', title: 'Rescisão e entrega das chaves', done: has('chaves') && settled('aviso'),
      who: both, next: 'Vincular o termo de entrega das chaves e o aviso de desocupação (ou dizer por que não se aplica).',
      pending: [!has('chaves') && 'Entrega das chaves sem documento', !settled('aviso') && 'Aviso de desocupação sem resposta'].filter(Boolean)
    },
    {
      key: 'documentos', title: 'Documentos', done: Boolean(caseData.submission?.complete),
      who: notReady.length === 1 ? names[notReady[0]] : both,
      next: 'Completar o checklist e declarar encerrada a própria apresentação.',
      pending: [
        ...(view?.checklist || []).filter(i => i.status === 'faltante').map(i => `${i.label}: faltante`),
        ...notReady.map(p => `${names[p]} não encerrou a apresentação`)
      ]
    },
    {
      key: 'contraditorio', title: 'Manifestação sobre os documentos', done: Boolean(caseData.contradictory?.complete) && caseData.documents?.length > 0,
      who: pendingDocs.length ? [...new Set(pendingDocs.map(d => names[d.counterparty]))].join(' e ') : both,
      next: 'Ler cada documento da outra parte, confirmar a ciência e responder ou contestar.',
      pending: pendingDocs.map(d => `${d.name}: aguardando ${names[d.counterparty]}`)
    },
    {
      key: 'calculo', title: 'Cálculo', done: Boolean(memory),
      who: 'Valinor', next: 'Com o conjunto travado, a Valinor lê os documentos e calcula cada lançamento com fórmula e trecho citado.',
      pending: memory ? (scenarios[0]?.pending || []) : ['O conjunto documental ainda não foi travado']
    },
    {
      key: 'negociacao', title: 'Negociação', done: agreement || accepted || negotiationClosed,
      who: both,
      next: 'Concordar, contestar ou pedir esclarecimento em cada lançamento; depois aceitar ou recusar a proposta.',
      pending: [...contested.map(l => `${l.id}: contestado`), ...waiting.map(l => `${l.id}: sem manifestação das duas partes`)]
    },
    {
      key: 'final', title: 'Documento final', done: closed,
      who: 'Valinor', next: withdrawn
        ? 'O auto de encerramento reúne o histórico para levar à Justiça.'
        : 'Com acordo, recusa ou encerramento sem acordo, a Valinor emite o auto com o histórico completo.',
      pending: closed ? [] : ['Auto ainda não emitido']
    }
  ]
}

function Stage({ stage, index, current }) {
  const Icon = stage.done ? CheckCircle2 : index === current ? CircleDot : Circle
  return <li className={`journey-stage ${stage.done ? 'done' : index === current ? 'current' : 'todo'}`}
    aria-current={index === current ? 'step' : undefined}>
    <Icon size={18} aria-hidden="true" />
    <div>
      <span className="journey-roman">{['I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII'][index]}</span>
      <strong>{stage.title}</strong>
      {index === current && <>
        <p>{stage.next}</p>
        <small>Responsável: {stage.who}</small>
        {!!stage.pending.length && <ul>{stage.pending.slice(0, 6).map(p => <li key={p}>{p}</li>)}</ul>}
      </>}
    </div>
  </li>
}

export function RentalJourney({ caseData, view, roles }) {
  const stages = journey(caseData, view)
  // O caso pode avançar sem que uma etapa anterior tenha sido cumprida (o
  // cálculo não depende do checklist). A etapa atual é a primeira em aberto
  // depois da mais avançada já concluída; as anteriores em aberto ficam
  // listadas como pendências, sem prender o cabeçalho no início.
  const furthest = stages.map(s => s.done).lastIndexOf(true)
  const current = stages.findIndex((s, i) => !s.done && i > furthest)
  const behind = stages.filter((s, i) => !s.done && i < furthest)
  const me = roles.claimant ? 'claimant' : roles.respondent ? 'respondent' : null
  const deadline = (caseData.deadlines || []).filter(d => !d.completed_at).sort((a, b) => String(a.due_at).localeCompare(String(b.due_at)))[0]
  const counterpart = me && {
    consent: caseData.consent?.[other(me)]?.accepted,
    ready: caseData.submission?.[other(me)]?.ready
  }
  return <section className="journey-card" aria-labelledby="journey-title">
    <header>
      <span className="section-label">Acerto de saída</span>
      <h3 id="journey-title">{current === -1 ? (behind.length ? 'Procedimento encerrado' : 'Todas as etapas concluídas') : `Etapa ${current + 1} de 8 · ${stages[current].title}`}</h3>
      <div className="journey-facts">
        {deadline && <span>Próximo prazo: {deadline.label} até {dateOf(deadline.due_at)}</span>}
        {!!behind.length && <span>Em aberto em etapas anteriores: {behind.map(s => s.title).join(', ')}</span>}
        {counterpart && <span>{caseData[other(me)]}: {counterpart.consent ? 'aderiu' : 'ainda não aderiu'} · {counterpart.ready ? 'encerrou a apresentação' : 'apresentação em aberto'}</span>}
      </div>
    </header>
    <ol className="journey">{stages.map((stage, i) => <Stage key={stage.key} stage={stage} index={i} current={current} />)}</ol>
  </section>
}

function ChecklistActions({ item, documents, onSubmit, busy }) {
  const [action, setAction] = useState('')
  const [documentId, setDocumentId] = useState('')
  const [text, setText] = useState('')
  const linked = new Set(item.documents.map(d => d.id))
  const options = action === 'desvincula' ? documents.filter(d => linked.has(d.id)) : documents.filter(d => !linked.has(d.id))
  const needsDoc = action === 'vincula' || action === 'desvincula'
  const ready = action && !busy && (needsDoc ? documentId : text.trim().length >= 10)
  return <form className="checklist-actions" onSubmit={e => {
    e.preventDefault()
    onSubmit({ target: 'checklist', item: item.key, stance: action, document_id: needsDoc ? documentId : null, text: needsDoc ? '' : text })
      .then(ok => { if (ok) { setAction(''); setDocumentId(''); setText('') } })
  }}>
    <select aria-label={`Ação para ${item.label}`} value={action} onChange={e => { setAction(e.target.value); setDocumentId('') }}>
      <option value="">Registrar…</option>
      <option value="vincula">Vincular documento</option>
      {item.documents.length > 0 && <option value="desvincula">Retirar vínculo</option>}
      <option value="nao_se_aplica">Não se aplica</option>
      <option value="insuficiente">Apontar insuficiência</option>
      {item.status === 'insuficiente' && <option value="suficiente">Considerar suficiente</option>}
    </select>
    {needsDoc && <select aria-label="Documento" value={documentId} onChange={e => setDocumentId(e.target.value)}>
      <option value="">Escolha o documento</option>
      {options.map(d => <option key={d.id} value={d.id}>{d.id} · {d.name}</option>)}
    </select>}
    {action && !needsDoc && <input aria-label="Motivo" placeholder="Explique em uma frase" value={text} onChange={e => setText(e.target.value)} maxLength={4000} />}
    {action && <button className="button secondary" disabled={!ready}>Registrar</button>}
  </form>
}

// Envio do PDF direto no item do checklist: o arquivo entra no caso e já sai
// vinculado ao item, sem passar pelo bloco genérico de documentos.
function ChecklistUpload({ item, onUpload, busy }) {
  const input = useRef(null)
  return <label className={`checklist-upload ${busy ? 'disabled' : ''}`}>
    <Upload size={15} aria-hidden="true" />
    <span>Enviar PDF para “{item.label}”</span>
    <input ref={input} type="file" accept="application/pdf" disabled={busy}
      aria-label={`Enviar PDF e vincular a ${item.label}`}
      onChange={event => {
        const file = event.target.files?.[0]
        if (file) onUpload(item, file).finally(() => { if (input.current) input.current.value = '' })
      }} />
  </label>
}

export function RentalChecklist({ caseData, view, roles, onSubmit, onUpload, busy, actingAs, setActingAs }) {
  if (!view) return null
  const canAct = roles.claimant || roles.respondent
  // Documentos só entram enquanto o conjunto não foi travado.
  const canUpload = canAct && onUpload && caseData.status === 'draft' && !caseData.manifest_locked
  const names = { claimant: caseData.claimant, respondent: caseData.respondent }
  return <section className="checklist-card" aria-labelledby="checklist-title">
    <header>
      <span className="action-icon"><ClipboardList size={20} /></span>
      <div>
        <span className="section-label">Checklist documental</span>
        <h3 id="checklist-title">O que costuma provar cada ponto do acerto</h3>
        <p>Envie o PDF no próprio item: ele entra no caso já vinculado. O status vem desse vínculo, da resposta da outra parte e das marcações de cada um; apresentado não quer dizer suficiente.</p>
      </div>
    </header>
    {/* Com os dois papéis, é preciso dizer em nome de quem se envia e se marca. */}
    {canAct && roles.claimant && roles.respondent && setActingAs && view.statements_open && <label className="acting-as">Enviar e marcar como
      <select value={actingAs || ''} onChange={e => setActingAs(e.target.value)}>
        <option value="claimant">{names.claimant}</option>
        <option value="respondent">{names.respondent}</option>
      </select>
    </label>}
    <ul className="checklist">
      {view.checklist.map(item => <li key={item.key}>
        <div className="checklist-head">
          <strong>{item.label}</strong>
          <span className={`evidence-tag tone-${CHECK_TONE[item.status]}`}>{item.status_label}</span>
        </div>
        <p>{item.purpose}</p>
        {!!item.documents.length && <p className="checklist-docs">{item.documents.map(d => `${d.id} · ${d.name} (${names[d.submitted_by]})`).join('; ')}</p>}
        {item.note && <p className="checklist-note">“{item.note}”</p>}
        {canUpload && view.statements_open && <ChecklistUpload item={item} onUpload={onUpload} busy={busy} />}
        {canAct && view.statements_open && <ChecklistActions item={item} documents={caseData.documents || []} onSubmit={onSubmit} busy={busy} />}
      </li>)}
    </ul>
  </section>
}

export default function RentalCase({ caseData, roles, request, run, actorHeaders = () => ({}), busy, children }) {
  const [view, setView] = useState(null)
  const [viewError, setViewError] = useState('')
  const [reload, setReload] = useState(0)
  const [actingAs, setActingAs] = useState(roles.claimant ? 'claimant' : roles.respondent ? 'respondent' : null)
  const count = caseData?.rental_statements?.length || 0
  const docs = (caseData?.documents || []).map(d => d.id + d.response_status).join()
  // Aceite, acordo, desistência e auto também mudam o que a visão diz.
  const stage = [caseData?.status, caseData?.decision_acceptances?.length || 0,
    caseData?.decision_record?.integrity?.basis_hash || '', caseData?.attestation?.attestation_hash || '',
    (caseData?.conciliation_rounds || []).filter(r => r.agreement?.complete).length].join('|')
  useEffect(() => {
    if (!caseData?.id || !request) return
    let alive = true
    request(`/cases/${caseData.id}/rental/dispute`)
      .then(data => { if (alive) { setView(data); setViewError('') } })
      // Sem a visão consolidada, checklist e manifestações somem da tela:
      // avisar em vez de falhar em silêncio.
      .catch(err => { if (alive) setViewError(err?.message || 'Erro inesperado') })
    return () => { alive = false }
  }, [caseData?.id, count, docs, caseData?.manifest_locked, stage, reload])

  // Com os dois papéis, a parte escolhida em "Manifestar como" fala.
  function speaker() {
    return roles.claimant && roles.respondent ? actingAs : (roles.claimant ? 'claimant' : 'respondent')
  }

  async function submit(body) {
    const result = await run('Registrando...', () => request(`/cases/${caseData.id}/rental/statements`, {
      method: 'POST', headers: { 'Content-Type': 'application/json', ...actorHeaders() }, body: JSON.stringify(roles.claimant && roles.respondent ? { ...body, party: actingAs } : body)
    }))
    if (result) { setView(result); setViewError('') }
    return Boolean(result)
  }

  async function uploadToItem(item, file) {
    const party = speaker()
    const result = await run(`Enviando o PDF e vinculando a “${item.label}”...`, async () => {
      const form = new FormData()
      form.append('file', file)
      form.append('submitted_by', party)
      form.append('material_type', 'evidence')
      form.append('purpose', item.label)
      const uploaded = await request(`/cases/${caseData.id}/documents/pdf`, {
        method: 'POST', headers: actorHeaders(caseData.id, party), body: form
      })
      const documentId = uploaded?.document?.id
      if (!documentId) throw new Error('O PDF foi recebido, mas o vínculo não pôde ser feito. Vincule pelo menu “Registrar…” do item.')
      try {
        return await request(`/cases/${caseData.id}/rental/statements`, {
          method: 'POST', headers: { 'Content-Type': 'application/json', ...actorHeaders() },
          body: JSON.stringify({
            target: 'checklist', item: item.key, stance: 'vincula', document_id: documentId, text: '',
            ...(roles.claimant && roles.respondent ? { party } : {})
          })
        })
      } catch (err) {
        throw new Error(`O PDF entrou no caso como ${documentId}, mas não foi vinculado a “${item.label}”: ${err.message}. Vincule pelo menu “Registrar…” do item.`)
      }
    })
    if (result) { setView(result); setViewError('') }
    return Boolean(result)
  }

  const hasMemory = Boolean(caseData?.locked_manifest?.rental_memory)
  const memory = <RentalMemory key="memory" caseData={caseData} roles={roles} view={view} onSubmit={submit} busy={busy} actingAs={actingAs} setActingAs={setActingAs} />
  const checklist = <RentalChecklist key="checklist" caseData={caseData} view={view} roles={roles} onSubmit={submit} onUpload={uploadToItem} busy={busy}
    actingAs={actingAs} setActingAs={setActingAs} />

  return <>
    <RentalJourney caseData={caseData} view={view} roles={roles} />
    {viewError && <div className="rental-view-error" role="alert">
      <AlertTriangle size={18} aria-hidden="true" />
      <div>
        <strong>Não foi possível carregar o checklist e a conta do acerto.</strong>
        <span>{viewError}. O resto do caso continua disponível; tente de novo em instantes.</span>
      </div>
      <button type="button" className="button secondary compact" onClick={() => setReload(n => n + 1)}>
        <RefreshCw size={15} aria-hidden="true" /> Tentar de novo
      </button>
    </div>}
    {children}
    {/* Antes do cálculo, o que importa é completar o checklist; depois, a conta vem primeiro. */}
    {hasMemory ? [memory, checklist] : [checklist, memory]}
  </>
}
