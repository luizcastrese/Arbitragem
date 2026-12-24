import { useRef, useState } from 'react'
import { ArrowDown, CheckCircle2, Clock3, Copy, Send, Sparkles, Upload, Wallet, X } from 'lucide-react'
import { PHASES, agreedRound, essentialsMissing, settlement } from './tasks.js'
import { suggestItem } from './suggest.js'
import { ChecklistUpload, UPLOAD_ACCEPT } from './Upload.jsx'
import { formatCents } from './estimate.js'

// Cartão "Agora": uma tarefa por vez, no topo do caso. O resto da tela
// continua disponível abaixo; este cartão só responde "o que eu faço agora?".

const SKIP_KEY = 'valinor.skip.'

// "Não tenho agora" é um lembrete deste aparelho, não um ato no caso: não
// marca "não se aplica" nem é visto pela outra parte.
export function useSkipped(caseId) {
  const [skipped, setSkipped] = useState({})
  const read = () => {
    try { return JSON.parse(window.localStorage.getItem(SKIP_KEY + caseId) || '[]') } catch { return [] }
  }
  const list = skipped[caseId] || read()
  function write(next) {
    setSkipped((current) => ({ ...current, [caseId]: next }))
    try { window.localStorage.setItem(SKIP_KEY + caseId, JSON.stringify(next)) } catch { /* sem armazenamento local */ }
  }
  return { skipped: Array.isArray(list) ? list : [], skip: (key) => write([...new Set([...list, key])]), reset: () => write([]) }
}

export function scrollToId(id) {
  const target = document.getElementById(id)
  if (!target) return
  if (target.tagName === 'DETAILS') target.open = true
  const calm = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  target.scrollIntoView({ behavior: calm ? 'auto' : 'smooth', block: 'start' })
}

function whatsapp(text) { return `https://wa.me/?text=${encodeURIComponent(text)}` }

function caseLink(caseData) { return `${window.location.origin}/ui/?case=${caseData.id}` }

const TARGETS = {
  proposta: [['conta-do-acerto', 'Ver a conta'], ['responder-proposta', 'Responder à proposta']],
  posicao: [['conta-do-acerto', 'Ver o que falta na conta'], ['responder-proposta', 'Escrever minha resposta']],
  final: [['conta-do-acerto', 'Ver a conta'], ['proposta-final', 'Ver a proposta final']],
  responder: [['documentos-do-caso', 'Ver os documentos']],
  encerrado: [['documento-final', 'Ver o documento final']]
}

export function RentalNow({ caseData, view, me, both, task, skipState, busy, onUpload, shareInvite, onInviteShared, onAuthorizeOffset, run, request, actorHeaders }) {
  const { skipped, skip, reset } = skipState
  // O aviso do último envio fica aqui: o formulário some quando a tarefa muda.
  const [sent, setSent] = useState(null)
  const other = me === 'claimant' ? 'respondent' : 'claimant'
  const ready = Boolean(caseData.submission?.[me]?.ready)
  const Icon = task.who === 'done' ? CheckCircle2 : task.who === 'me' ? Sparkles : Clock3
  const label = { me: 'Sua vez', other: 'Aguardando', valinor: 'Em andamento', done: 'Concluído' }[task.who]

  function setReady(value) {
    return run(value ? 'Registrando que você já enviou tudo...' : 'Reabrindo o seu envio...', () => request(`/cases/${caseData.id}/submission-ready`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...actorHeaders() },
      body: JSON.stringify({ party: me, ready: value })
    }))
  }

  async function send(item, file, caption) {
    setSent(null)
    const result = await onUpload(item, file, caption)
    if (result?.ok || result?.uploaded) {
      setSent({ warning: Boolean(result.warning || !result.ok), text: [result.message, result.warning].filter(Boolean).join(' ') })
    }
    return result
  }

  const offset = view?.offset && (
    <OffsetAuthorization caseData={caseData} offset={view.offset} me={me} busy={busy} onChange={onAuthorizeOffset} />
  )
  const missing = essentialsMissing(caseData, view)
  const joined = (caseData.participants || []).some((p) => p.role === other)
  const nudge = [
    `Oi, ${caseData[other]}!`,
    `No nosso acerto de saída do imóvel, na Valinor, falta a sua parte: ${(task.reasons || []).join(', ')}.`,
    `Entre por aqui: ${caseLink(caseData)}`
  ].join(' ')

  return (
    <section className={`now-card ${task.who}`} aria-labelledby="now-title">
      <ol className="now-phases" aria-label="Andamento do acerto">
        {PHASES.map((name, index) => (
          <li key={name} className={index < task.phase || task.who === 'done' ? 'done' : index === task.phase ? 'current' : ''}
            aria-current={index === task.phase ? 'step' : undefined}>{name}</li>
        ))}
      </ol>
      <div className="now-head" aria-live="polite">
        <Icon size={22} aria-hidden="true" />
        <div>
          <span className="now-label">{label}{both && task.who === 'me' ? ` · como ${caseData[me]}` : ''}</span>
          <h3 id="now-title">{task.title}</h3>
          <p>{task.text}</p>
        </div>
      </div>

      {sent && <p className={`now-sent ${sent.warning ? 'warning' : ''}`} role="status">{sent.text}</p>}

      {task.key === 'enviar' && (
        <div className="now-actions stacked">
          {/* A chave troca o formulário quando o item muda: nada do anterior sobra. */}
          {task.item && <ChecklistUpload key={task.item.key} item={task.item} onUpload={send} busy={busy} prominent />}
          {task.item && (
            <button type="button" className="link-button" disabled={busy} onClick={() => skip(task.item.key)}>
              Não tenho agora, pular
            </button>
          )}
          {task.left > 1 && <small>Depois deste, {task.left === 2 ? 'falta mais 1' : `faltam mais ${task.left - 1}`} dos principais.</small>}
        </div>
      )}

      {task.key === 'convidar' && !ready && (
        <div className="now-actions">
          <button type="button" className="link-button" onClick={() => skip('convidar')}>Convidar depois e enviar documentos</button>
        </div>
      )}

      {task.key === 'concluir' && (
        <div className="now-actions">
          {offset}
          <button type="button" className="button primary" disabled={busy} onClick={() => setReady(true)}>Já enviei tudo</button>
          {missing.length > 0 && skipped.length > 0 && (
            <button type="button" className="link-button" onClick={reset}>Enviar o que pulei</button>
          )}
          {missing.length > 0 && (
            <small>Ainda não enviado: {missing.map((item) => item.label.toLowerCase()).join(', ')}. Dá para seguir sem, mas a conta pode ficar em aberto, e depois da trava não dá para incluir.{missing.some((item) => item.key === 'extrato_caucao') ? ' Sem o extrato, o rendimento da caução não entra e o valor não fecha.' : ''}</small>
          )}
        </div>
      )}

      {/* No mesmo lugar nas duas tarefas: o envio em lote pode terminar os itens
          principais e trocar de tarefa no meio do caminho. */}
      {(task.key === 'enviar' || task.key === 'concluir') && <BulkUpload view={view} onUpload={onUpload} onStart={() => setSent(null)} busy={busy} />}

      {task.key === 'compartilhar' && (
        <div className="now-actions">
          {shareInvite}
          <button type="button" className="button primary" onClick={onInviteShared}>Já mandei, continuar</button>
        </div>
      )}

      {task.key === 'esperar' && (
        <div className="now-actions">
          {task.phase === 0 && offset}
          {!joined && <button type="button" className="button secondary" onClick={() => scrollToId('convite')}>Ver ou reenviar o convite</button>}
          {joined && task.reasons?.length > 0 && (
            <a className="button whatsapp" href={whatsapp(nudge)} target="_blank" rel="noopener noreferrer">
              <Send size={16} aria-hidden="true" /> Lembrar pelo WhatsApp
            </a>
          )}
          {task.phase === 0 && ready && (
            <button type="button" className="link-button" disabled={busy} onClick={() => setReady(false)}>Ainda quero enviar algo</button>
          )}
        </div>
      )}

      {TARGETS[task.key] && (
        <div className="now-actions">
          {TARGETS[task.key].map(([id, text], index, all) => (
            <button key={id} type="button" className={`button ${index === all.length - 1 ? 'primary' : 'secondary'}`} onClick={() => scrollToId(id)}>
              {text} <ArrowDown size={16} aria-hidden="true" />
            </button>
          ))}
        </div>
      )}

      {task.key === 'acordo' && <Settle caseData={caseData} me={me} />}
    </section>
  )
}

// Quando o contrato não diz que os débitos saem da caução, a conta só fecha num
// valor único se os dois autorizarem. É opcional e não aceita valor nenhum.
function OffsetAuthorization({ caseData, offset, me, busy, onChange }) {
  const other = me === 'claimant' ? 'respondent' : 'claimant'
  const mine = offset.authorized[me]
  const theirs = offset.authorized[other]
  const status = mine && theirs ? 'Os dois autorizaram.'
    : mine ? `Falta ${caseData[other]} autorizar também.`
      : theirs ? `${caseData[other]} já autorizou. Falta você decidir.` : ''
  return (
    <div className="offset-choice">
      <strong>Pode descontar os débitos da caução?</strong>
      <p>Se o contrato já permite, não precisa marcar. Se não permite ou você não tem certeza, a conta só fecha num valor único com a autorização dos dois.</p>
      <label className="check-line">
        <input type="checkbox" checked={mine} disabled={busy} onChange={(event) => onChange(event.target.checked)} />
        <span>{offset.statement}</span>
      </label>
      {status && <small role="status">{status}</small>}
    </div>
  )
}

// Vários arquivos de uma vez. O nome do arquivo só preenche a sugestão: quem
// envia confere o item de cada arquivo antes de mandar.
function BulkUpload({ view, onUpload, onStart, busy }) {
  const input = useRef(null)
  const [files, setFiles] = useState([])
  const [sending, setSending] = useState(false)
  const [notice, setNotice] = useState('')
  const items = view?.checklist || []
  const missing = files.some((entry) => !entry.item)

  function choose(event) {
    const chosen = [...(event.target.files || [])].map((file, index) => ({
      id: `${Date.now()}-${index}`, file, item: suggestItem(file.name), caption: ''
    }))
    setNotice('')
    setFiles((current) => [...current, ...chosen])
    if (input.current) input.current.value = ''
  }

  const change = (id, patch) => setFiles((current) => current.map((entry) => (entry.id === id ? { ...entry, ...patch } : entry)))
  const remove = (id) => setFiles((current) => current.filter((entry) => entry.id !== id))

  async function send() {
    setSending(true)
    setNotice('')
    onStart?.()
    const problems = []
    let sent = 0
    for (const entry of files) {
      const item = items.find((candidate) => candidate.key === entry.item)
      if (!item) continue
      const result = await onUpload(item, entry.file, entry.caption.trim())
      // Arquivo que entrou no caso sai da lista mesmo se o vínculo falhou:
      // reenviar criaria um segundo documento.
      if (result?.ok || result?.uploaded) {
        sent += 1
        remove(entry.id)
        if (!result.ok || result.warning) problems.push(`${entry.file.name}: ${[result.ok ? '' : result.message, result.warning].filter(Boolean).join(' ')}`)
      } else {
        // O erro já aparece na página; os que faltam continuam na lista.
        problems.push(`${entry.file.name} não foi enviado.`)
        break
      }
    }
    setNotice([sent ? `${sent} ${sent === 1 ? 'arquivo enviado' : 'arquivos enviados'}.` : '', ...problems].filter(Boolean).join(' '))
    setSending(false)
  }

  return (
    <div className="bulk-upload">
      <label className={`bulk-pick ${busy || sending ? 'disabled' : ''}`}>
        <Upload size={15} aria-hidden="true" /> Enviar vários arquivos de uma vez
        <input ref={input} type="file" multiple accept={UPLOAD_ACCEPT} disabled={busy || sending} onChange={choose} />
      </label>
      {files.length > 0 && (
        <>
          <p>Confira o que é cada arquivo antes de enviar.</p>
          <ul>
            {files.map((entry) => (
              <li key={entry.id}>
                <div className="bulk-name">
                  <span>{entry.file.name}</span>
                  <button type="button" onClick={() => remove(entry.id)} disabled={sending} aria-label={`Tirar ${entry.file.name}`}><X size={15} /></button>
                </div>
                <select aria-label={`O que é ${entry.file.name}`} value={entry.item} disabled={sending}
                  onChange={(event) => change(entry.id, { item: event.target.value })}>
                  <option value="">Escolha o que é</option>
                  {items.map((item) => <option key={item.key} value={item.key}>{item.label}</option>)}
                </select>
                {/\.(jpe?g|png)$/i.test(entry.file.name) && (
                  <input aria-label={`Legenda de ${entry.file.name}`} value={entry.caption} maxLength={280} disabled={sending}
                    placeholder="O que a foto mostra (ex.: porta do quarto lascada)"
                    onChange={(event) => change(entry.id, { caption: event.target.value })} />
                )}
              </li>
            ))}
          </ul>
          <button type="button" className="button primary" disabled={busy || sending || missing} onClick={send}>
            {sending ? 'Enviando...' : `Enviar ${files.length} ${files.length === 1 ? 'arquivo' : 'arquivos'}`}
          </button>
        </>
      )}
      {notice && <small role="status">{notice}</small>}
    </div>
  )
}

// Depois do acordo: quem paga, quanto e como combinar o Pix. A chave vai
// direto na mensagem do WhatsApp; a Valinor não guarda nem movimenta nada.
function Settle({ caseData, me }) {
  const [pix, setPix] = useState('')
  const [copied, setCopied] = useState('')
  // Acordo por aceite da proposta final não traz rodada aceita: o valor está no termo.
  const round = agreedRound(caseData)
  const deal = round && settlement(caseData, round)
  const hasTerm = Boolean(caseData.decision_record)
  if (!deal) {
    return hasTerm && (
      <div className="now-actions">
        <button type="button" className="button primary" onClick={() => scrollToId('documento-final')}>Ver o termo de acordo <ArrowDown size={16} aria-hidden="true" /></button>
      </div>
    )
  }
  if (deal.cents === 0) return <p className="settle-amount">Ninguém paga nada a ninguém.</p>
  const amount = formatCents(deal.cents)
  const receiving = deal.payee === me
  const text = receiving
    ? `Oi, ${caseData[deal.payer]}! Fechamos o acerto do imóvel em ${amount}. Minha chave Pix: ${pix.trim()}. Quando pagar, me mande o comprovante, por favor.`
    : `Oi, ${caseData[deal.payee]}! Fechamos o acerto do imóvel em ${amount}. Pode me mandar a sua chave Pix e o nome do titular?`

  async function copy() {
    try { await navigator.clipboard.writeText(text); setCopied('Mensagem copiada.') } catch { setCopied('Não deu para copiar. Use o botão do WhatsApp.') }
  }

  return (
    <div className="settle">
      <p className="settle-amount"><Wallet size={20} aria-hidden="true" /> {caseData[deal.payer]} paga <strong>{amount}</strong> a {caseData[deal.payee]}</p>
      {receiving && (
        <label className="mini-field">
          <span>Sua chave Pix</span>
          <input value={pix} onChange={(event) => setPix(event.target.value)} maxLength={90} autoComplete="off" placeholder="CPF, celular, e-mail ou chave aleatória" />
        </label>
      )}
      <div className="now-actions">
        {receiving && !pix.trim()
          ? <button type="button" className="button whatsapp" disabled><Send size={16} aria-hidden="true" /> Enviar minha chave pelo WhatsApp</button>
          : <a className="button whatsapp" href={whatsapp(text)} target="_blank" rel="noopener noreferrer">
            <Send size={16} aria-hidden="true" /> {receiving ? 'Enviar minha chave pelo WhatsApp' : 'Pedir a chave Pix pelo WhatsApp'}
          </a>}
        <button type="button" className="button secondary" disabled={receiving && !pix.trim()} onClick={copy}><Copy size={16} aria-hidden="true" /> Copiar mensagem</button>
        {hasTerm && <button type="button" className="link-button" onClick={() => scrollToId('documento-final')}>Ver o termo de acordo</button>}
      </div>
      <small role="status">{copied || (receiving
        ? 'A Valinor não guarda a sua chave nem movimenta dinheiro.'
        : 'Antes de pagar, confira se o nome do titular da chave é o da pessoa certa. A Valinor não movimenta dinheiro.')}</small>
    </div>
  )
}
