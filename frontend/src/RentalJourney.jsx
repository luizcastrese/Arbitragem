import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, CheckCircle2, ChevronDown, Circle, CircleDot, RefreshCw } from 'lucide-react'
import RentalMemory, { brl } from './RentalMemory.jsx'
import { RentalNow, scrollToId, useSkipped } from './RentalNow.jsx'
import { ChecklistUpload } from './Upload.jsx'
import { ESSENTIAL_ITEMS, currentTask } from './tasks.js'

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
      next: 'Aceitar os termos e informar CPF ou CNPJ.',
      pending: missingParties.map(p => `${names[p]} ainda não confirmou a participação`)
    },
    {
      key: 'contrato', title: 'Contrato', done: has('contrato'),
      who: both, next: 'Enviar o contrato de locação.',
      pending: has('contrato') ? [] : ['Contrato ainda não enviado']
    },
    {
      key: 'saida', title: 'Rescisão e entrega das chaves', done: has('chaves') && settled('aviso'),
      who: both, next: 'Enviar a entrega das chaves e o aviso de saída (ou dizer por que não se aplica).',
      pending: [!has('chaves') && 'Entrega das chaves sem documento', !settled('aviso') && 'Aviso de saída sem documento'].filter(Boolean)
    },
    {
      key: 'documentos', title: 'Documentos', done: Boolean(caseData.submission?.complete),
      who: notReady.length === 1 ? names[notReady[0]] : both,
      next: 'Enviar o que tiver da lista e dizer que já enviou tudo.',
      pending: [
        ...(view?.checklist || []).filter(i => i.status === 'faltante').map(i => `${i.label}: não enviado`),
        ...notReady.map(p => `${names[p]} ainda não disse que enviou tudo`)
      ]
    },
    {
      key: 'contraditorio', title: 'Resposta aos documentos', done: Boolean(caseData.contradictory?.complete) && caseData.documents?.length > 0,
      who: pendingDocs.length ? [...new Set(pendingDocs.map(d => names[d.counterparty]))].join(' e ') : both,
      next: 'Ler cada documento da outra pessoa e dizer se concorda.',
      pending: pendingDocs.map(d => `${d.name}: aguardando ${names[d.counterparty]}`)
    },
    {
      key: 'calculo', title: 'Cálculo', done: Boolean(memory),
      who: 'Valinor', next: 'Com os documentos travados, a Valinor lê tudo e calcula cada valor, mostrando de onde saiu.',
      pending: memory ? (scenarios[0]?.pending || []) : ['Os documentos ainda não foram travados']
    },
    {
      key: 'negociacao', title: 'Negociação', done: agreement || accepted || negotiationClosed,
      who: both,
      next: 'Conferir cada valor e depois aceitar ou recusar a proposta.',
      pending: [...contested.map(l => `${l.id}: em discussão`), ...waiting.map(l => `${l.id}: falta alguém responder`)]
    },
    {
      key: 'final', title: 'Documento final', done: closed,
      who: 'Valinor', next: withdrawn
        ? 'O documento final reúne o histórico para levar à Justiça.'
        : 'Com ou sem acordo, a Valinor emite o documento final com o histórico completo.',
      pending: closed ? [] : ['Documento final ainda não emitido']
    }
  ]
}

function Stage({ stage, index, current }) {
  const Icon = stage.done ? CheckCircle2 : index === current ? CircleDot : Circle
  return <li className={`journey-stage ${stage.done ? 'done' : index === current ? 'current' : 'todo'}`}
    aria-current={index === current ? 'step' : undefined}>
    <Icon size={18} aria-hidden="true" />
    <div>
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
        {counterpart && <span>{caseData[other(me)]}: {counterpart.consent ? 'confirmou a participação' : 'ainda não confirmou a participação'} · {counterpart.ready ? 'já enviou tudo' : 'ainda pode enviar documentos'}</span>}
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
      <option value="">Outras opções…</option>
      <option value="vincula">Usar um documento já enviado</option>
      {item.documents.length > 0 && <option value="desvincula">Tirar um documento daqui</option>}
      <option value="nao_se_aplica">Não se aplica ao nosso caso</option>
      <option value="insuficiente">O que foi enviado não basta</option>
      {item.status === 'insuficiente' && <option value="suficiente">Agora é suficiente</option>}
    </select>
    {needsDoc && <select aria-label="Documento" value={documentId} onChange={e => setDocumentId(e.target.value)}>
      <option value="">Escolha o documento</option>
      {options.map(d => <option key={d.id} value={d.id}>{d.id} · {d.name}</option>)}
    </select>}
    {action && !needsDoc && <input aria-label="Motivo" placeholder="Explique em uma frase" value={text} onChange={e => setText(e.target.value)} maxLength={4000} />}
    {action && <button className="button secondary" disabled={!ready}>Registrar</button>}
  </form>
}

// Como o texto de cada documento foi lido. Sem texto legível, a Valinor não
// sabe o que o arquivo mostra: o aviso fica visível para as duas partes.
export function textSourceNote(document) {
  switch (document?.text_source) {
    case 'ocr': return { tone: 'info', label: 'texto lido por OCR' }
    case 'legenda': return { tone: 'warning', label: 'sem texto legível: vale só a legenda' }
    case 'sem_texto': return { tone: 'warning', label: 'sem texto legível' }
    default: return null
  }
}

// Rótulos em linguagem comum; a chave do status continua a do backend.
const CHECK_LABEL = {
  apresentado: 'Enviado', faltante: 'Falta enviar', contestado: 'Em discussão', insuficiente: 'Não basta',
  nao_se_aplica: 'Não se aplica', aguardando_resposta: 'Aguardando resposta'
}

export function RentalChecklist({ caseData, view, roles, onSubmit, onUpload, busy, actingAs, setActingAs }) {
  if (!view) return null
  const canAct = roles.claimant || roles.respondent
  // Documentos só entram enquanto o conjunto não foi travado.
  const canUpload = canAct && onUpload && caseData.status === 'draft' && !caseData.manifest_locked
  const names = { claimant: caseData.claimant, respondent: caseData.respondent }
  const byId = Object.fromEntries((caseData.documents || []).map(d => [d.id, d]))
  const essential = ESSENTIAL_ITEMS.map(key => view.checklist.find(item => item.key === key)).filter(Boolean)
  const others = view.checklist.filter(item => !ESSENTIAL_ITEMS.includes(item.key))
  const row = item => <li key={item.key}>
    <div className="checklist-head">
      <strong>{item.label}</strong>
      <span className={`evidence-tag tone-${CHECK_TONE[item.status]}`}>{CHECK_LABEL[item.status] || item.status_label}</span>
    </div>
    <p>{item.purpose}</p>
    {!!item.documents.length && <p className="checklist-docs">{item.documents.map((d, index) => {
      const note = textSourceNote(byId[d.id])
      return <span key={d.id}>{index > 0 && '; '}{d.name} ({names[d.submitted_by]})
        {byId[d.id]?.caption && <> · “{byId[d.id].caption}”</>}
        {note && <em className={`text-source ${note.tone}`}> · {note.label}</em>}</span>
    })}</p>}
    {item.note && <p className="checklist-note">“{item.note}”</p>}
    {canUpload && view.statements_open && <ChecklistUpload item={item} onUpload={onUpload} busy={busy} />}
    {canAct && view.statements_open && <ChecklistActions item={item} documents={caseData.documents || []} onSubmit={onSubmit} busy={busy} />}
  </li>
  return <section className="checklist-card">
    <p>Envie PDF ou foto direto no item. Em foto, escreva o que ela mostra: a Valinor não interpreta imagens. “Enviado” não quer dizer que a prova basta.</p>
    {/* Com os dois papéis, é preciso dizer em nome de quem se envia e se marca. */}
    {canAct && roles.claimant && roles.respondent && setActingAs && view.statements_open && <label className="acting-as">Enviar e marcar como
      <select value={actingAs || ''} onChange={e => setActingAs(e.target.value)}>
        <option value="claimant">{names.claimant}</option>
        <option value="respondent">{names.respondent}</option>
      </select>
    </label>}
    <h4>Os principais</h4>
    <ul className="checklist">{essential.map(row)}</ul>
    <details className="checklist-others">
      <summary>Outros que podem ajudar ({others.length})</summary>
      <ul className="checklist">{others.map(row)}</ul>
    </details>
  </section>
}

// Um bloco da tela. Os blocos da tarefa atual ficam abertos, logo abaixo do
// cartão; os demais ficam recolhidos. É sempre o mesmo elemento, com a mesma
// chave, para que mudar de lugar não apague o que a pessoa está escrevendo.
function Block({ id, title, active, children }) {
  return <details id={id} className={`rental-block ${active ? 'active' : ''}`} open={active}>
    <summary><span>{title}</span><ChevronDown size={18} aria-hidden="true" /></summary>
    <div className="rental-block-body">{children}</div>
  </details>
}

// Quais blocos cada tarefa traz para o alto da tela, na ordem.
const TASK_BLOCKS = {
  aderir: ['participacao'], convidar: ['convite'], compartilhar: [], responder: ['documentos-do-caso'],
  enviar: [], concluir: [], valinor: ['conta-do-acerto'],
  proposta: ['responder-proposta', 'conta-do-acerto'], posicao: ['responder-proposta', 'conta-do-acerto'],
  final: ['proposta-final', 'conta-do-acerto', 'documento-final'],
  acordo: ['documento-final', 'conta-do-acerto'], encerrado: ['documento-final', 'conta-do-acerto']
}

export default function RentalCase({
  caseData, roles, request, run, actorHeaders = () => ({}), busy,
  blocks = {}, messages = null, shareInvite = null, onInviteShared
}) {
  const [view, setView] = useState(null)
  const [viewError, setViewError] = useState('')
  const [reload, setReload] = useState(0)
  const [actingAs, setActingAs] = useState(roles.claimant ? 'claimant' : roles.respondent ? 'respondent' : null)
  const count = caseData?.rental_statements?.length || 0
  const docs = (caseData?.documents || []).map(d => d.id + d.response_status).join()
  // Aceite, acordo, desistência e auto também mudam o que a visão diz.
  const stage = [caseData?.status, Object.keys(caseData?.pathway?.offset_authorization || {}).join(), caseData?.decision_acceptances?.length || 0,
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

  async function authorizeOffset(party, authorized) {
    const result = await run(authorized ? 'Registrando a autorização...' : 'Retirando a autorização...', () => request(`/cases/${caseData.id}/rental/offset`, {
      method: 'POST', headers: { 'Content-Type': 'application/json', ...actorHeaders(caseData.id, party) },
      body: JSON.stringify({ party, authorized, statement_sha256: view?.offset?.statement_sha256 })
    }))
    if (result) { setView(result); setViewError('') }
  }

  async function uploadToItem(item, file, caption = '', party = speaker()) {
    let uploaded = null
    const result = await run(`Enviando o arquivo...`, async () => {
      const form = new FormData()
      form.append('file', file)
      form.append('submitted_by', party)
      form.append('material_type', 'evidence')
      form.append('purpose', item.label)
      form.append('caption', caption)
      uploaded = await request(`/cases/${caseData.id}/documents/file`, {
        method: 'POST', headers: actorHeaders(caseData.id, party), body: form
      })
      const documentId = uploaded?.document?.id
      if (!documentId) throw new Error('O arquivo foi recebido, mas não ficou ligado ao item. Na lista de documentos, escolha “Outras opções…” → “Usar um documento já enviado”.')
      try {
        return await request(`/cases/${caseData.id}/rental/statements`, {
          method: 'POST', headers: { 'Content-Type': 'application/json', ...actorHeaders() },
          body: JSON.stringify({
            target: 'checklist', item: item.key, stance: 'vincula', document_id: documentId, text: '',
            ...(roles.claimant && roles.respondent ? { party } : {})
          })
        })
      } catch (err) {
        throw new Error(`O arquivo entrou no caso como ${documentId}, mas não ficou ligado a “${item.label}”: ${err.message}. Na lista de documentos, escolha “Outras opções…” → “Usar um documento já enviado”.`)
      }
    })
    if (result) { setView(result); setViewError('') }
    // Se o arquivo entrou mas o vínculo falhou, ele não pode ser reenviado:
    // viraria um segundo documento. O aviso de texto ilegível vale de todo jeito.
    const documentId = uploaded?.document?.id
    const captionOnly = uploaded?.document?.text_source === 'legenda'
    return {
      ok: Boolean(result),
      uploaded: Boolean(documentId),
      // Foto sem texto, mas com legenda: a pessoa já fez o que o aviso pede.
      warning: captionOnly ? null : uploaded?.warning || null,
      message: result
        ? `${file.name} enviado.${captionOnly ? ' Vale o que você escreveu na legenda.' : ''}`
        : documentId ? `${documentId} entrou no caso, mas não ficou ligado a “${item.label}”: na lista de documentos, use “Outras opções…”.` : ''
    }
  }

  const skipState = useSkipped(caseData.id)
  const parties = ['claimant', 'respondent'].filter(p => roles[p])
  // Com os dois papéis, o cartão fala de quem tem algo a fazer agora.
  const tasks = parties.map(p => ({ me: p, task: currentTask(caseData, view, p, skipState.skipped) }))
  const chosen = tasks.find(t => t.task?.who === 'me') || tasks[0]
  const me = chosen?.me
  // Antes da trava, a tarefa depende da lista de documentos: sem ela, o
  // cartão diria "já enviou tudo?" por engano.
  let task = view || caseData.status !== 'draft' ? chosen?.task : null
  if (task && shareInvite && task.phase === 0) {
    task = {
      key: 'compartilhar', who: 'me', phase: 0, title: `Mande o link para ${caseData[other(me)]}`,
      text: 'Envie pelo WhatsApp ou copie. Se perder o link, é só gerar outro.'
    }
  }

  // Quando a tarefa muda, o cartão volta para a tela: a pessoa pode ter agido
  // num bloco bem mais abaixo.
  const card = useRef(null)
  const taskKey = task ? `${task.key}|${task.item?.key || ''}` : ''
  const lastTask = useRef('')
  useEffect(() => {
    const changed = lastTask.current && taskKey && lastTask.current !== taskKey
    if (taskKey) lastTask.current = taskKey
    const box = changed && card.current?.getBoundingClientRect()
    if (box && (box.top < 70 || box.top > window.innerHeight * .6)) scrollToId('agora')
  }, [taskKey])

  const hasMemory = Boolean(caseData?.locked_manifest?.rental_memory)
  const ended = task?.who === 'done'
  const sent = (view?.checklist || []).filter(item => LINKED.has(item.status)).length
  const all = [
    { id: 'participacao', title: 'Participação e termos', node: blocks.consent },
    { id: 'convite', title: 'Convite, participantes e relatório', node: blocks.invite },
    { id: 'responder-proposta', title: 'Negociação', node: blocks.negotiation },
    { id: 'proposta-final', title: 'Proposta final', node: blocks.final },
    { id: 'documento-final', title: 'Documento final', node: blocks.record },
    {
      id: 'conta-do-acerto', title: 'Conta do acerto',
      node: (hasMemory || ended || !me) && <RentalMemory caseData={caseData} roles={roles} view={view} onSubmit={submit} busy={busy} actingAs={actingAs} setActingAs={setActingAs} />
    },
    { id: 'documentos-do-caso', title: `Documentos no caso (${caseData.documents?.length || 0})`, node: blocks.documents },
    {
      id: 'lista-de-documentos', title: `Lista de documentos (${sent} de ${view?.checklist?.length || 0} enviados)`,
      node: view && <RentalChecklist caseData={caseData} view={view} roles={roles} onSubmit={submit} onUpload={uploadToItem} busy={busy}
        actingAs={actingAs} setActingAs={setActingAs} />
    },
    { id: 'outros-envios', title: 'Colar uma conversa ou enviar outro arquivo', node: blocks.manual },
    { id: 'historico', title: 'Histórico da negociação e da análise', node: blocks.history },
    { id: 'encerrar', title: 'Encerrar sem acordo e levar à Justiça', node: blocks.withdraw },
    {
      id: 'etapas', title: 'Ver todas as etapas',
      node: <><RentalJourney caseData={caseData} view={view} roles={roles} />{blocks.note}</>
    }
  ].filter(block => block.node)
  // Quem não é parte, ou ainda sem a lista carregada, vê os blocos na ordem normal.
  const first = task
    ? TASK_BLOCKS[task.key] || (caseData.status === 'draft' ? [] : ['conta-do-acerto', 'responder-proposta'])
    : me ? [] : ['conta-do-acerto', 'documentos-do-caso', 'documento-final']
  const ordered = [
    ...first.map(id => all.find(block => block.id === id)).filter(Boolean),
    ...all.filter(block => !first.includes(block.id))
  ]

  return <>
    <div id="agora" ref={card} className="now-anchor">
      {task && <RentalNow caseData={caseData} view={view} me={me} task={task} skipState={skipState} both={parties.length > 1} busy={busy}
        onUpload={(item, file, caption) => uploadToItem(item, file, caption, me)}
        shareInvite={shareInvite} onInviteShared={onInviteShared} onAuthorizeOffset={(authorized) => authorizeOffset(me, authorized)}
        run={run} request={request} actorHeaders={actorHeaders} />}
    </div>
    {messages}
    {viewError && <div className="rental-view-error" role="alert">
      <AlertTriangle size={18} aria-hidden="true" />
      <div>
        <strong>Não foi possível carregar a lista de documentos e a conta do acerto.</strong>
        <span>{viewError}. O resto do caso continua disponível; tente de novo em instantes.</span>
      </div>
      <button type="button" className="button secondary compact" onClick={() => setReload(n => n + 1)}>
        <RefreshCw size={15} aria-hidden="true" /> Tentar de novo
      </button>
    </div>}
    <div className="rental-blocks">
      {ordered.map(block => <Block key={block.id} id={block.id} title={block.title} active={first.includes(block.id)}>{block.node}</Block>)}
    </div>
  </>
}

// Depois das contestações: a memória travada não se recalcula sozinha. Uma das
// partes pode pedir a proposta revisada, que tira do saldo os lançamentos
// contestados e mantém os demais valores da memória. O acordo continua
// exigindo o aceite das duas partes.
export function RentalRevision({ caseData, roles, request, run, actorHeaders = () => ({}), busy }) {
  const [view, setView] = useState(null)
  const rounds = caseData?.conciliation_rounds || []
  const latest = rounds[rounds.length - 1] || {}
  const count = caseData?.rental_statements?.length || 0
  useEffect(() => {
    if (!caseData?.id || !request) return
    let alive = true
    request(`/cases/${caseData.id}/rental/dispute`).then(data => { if (alive) setView(data) }).catch(() => {})
    return () => { alive = false }
  }, [caseData?.id, count, rounds.length])

  const scenarios = view?.scenarios || []
  const single = scenarios.length === 1 ? scenarios[0] : null
  const contested = (single?.lines || []).filter(l => l.position === 'contestado' && l.impact_if_removed !== null && l.impact_if_removed !== undefined)
  const revisedNet = single && single.net !== null && single.net !== undefined
    ? contested.reduce((total, line) => total + BigInt(line.impact_if_removed), BigInt(single.net))
    : null
  const excluded = new Set((latest.rental_revision?.excluded_lines || []).map(l => l.id))
  const alreadyOnTable = latest.kind === 'rental_revision'
    && excluded.size === contested.length && contested.every(l => excluded.has(l.id))
  const party = roles.claimant ? 'claimant' : roles.respondent ? 'respondent' : null
  const names = { claimant: caseData.claimant, respondent: caseData.respondent }
  const tenant = Object.entries(single?.roles || {}).find(([, role]) => role === 'locatário')?.[0]
  const landlord = tenant ? other(tenant) : null

  function sentence(net) {
    if (net === null) return 'saldo em aberto'
    if (net === 0n) return 'ninguém paga nada'
    if (!tenant) return brl(net < 0n ? -net : net)
    const [payer, payee] = net > 0n ? [landlord, tenant] : [tenant, landlord]
    return `${names[payer]} paga ${brl(net < 0n ? -net : net)} a ${names[payee]}`
  }

  async function issue() {
    await run('Emitindo a proposta revisada...', () => request(`/cases/${caseData.id}/rental/revised-proposal`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...actorHeaders(caseData.id, party) },
      body: JSON.stringify({ party })
    }))
  }

  return <div className="rental-revision">
    <div className="rental-revision-notice">
      <AlertTriangle size={17} aria-hidden="true" />
      <p><strong>Dizer que não concorda não muda o valor na hora.</strong> A conta fica travada. Para mudar o
        valor da proposta, peça uma proposta revisada.</p>
    </div>
    {latest.kind === 'rental_revision' && <p className="rental-revision-current">
      Esta é a proposta revisada pedida por {names[latest.rental_revision?.requested_by] || 'uma das partes'},
      sem {latest.rental_revision?.excluded_lines?.map(l => `${l.label} · ${l.id}`).join(', ')}.
      Os itens tirados ficam fora do acordo: ninguém renuncia a eles nem os reconhece.
    </p>}
    {scenarios.length > 1 && contested.length === 0 && (scenarios.some(s => s.lines.some(l => l.position === 'contestado'))) && <p className="muted-note">
      A conta tem mais de um cenário possível, então não há proposta revisada automática. O que está em discussão segue para a negociação ou para a proposta final.
    </p>}
    {single && contested.length > 0 && !alreadyOnTable && party && <div className="rental-revision-offer">
      <p>
        {contested.length === 1 ? 'Um valor está em discussão' : `${contested.length} valores estão em discussão`}:{' '}
        {contested.map(l => `${l.label} · ${l.id} (${l.display})`).join('; ')}.
      </p>
      <p>
        Sem eles, {sentence(revisedNet)}{single.net !== null ? ` (na conta original: ${sentence(BigInt(single.net))})` : ''}.
      </p>
      <button type="button" className="button secondary" disabled={busy || single.net === null} onClick={issue}>
        <RefreshCw size={16} aria-hidden="true" /> Pedir proposta sem os itens em discussão
      </button>
      <small>Nada muda até os dois aceitarem a mesma proposta.</small>
    </div>}
  </div>
}
