import { Suspense, lazy, useEffect, useRef, useState } from 'react'
import ValinorMark from './ValinorMark.jsx'
import { Info, LogIn, LogOut, Mail, Plus, UserRound } from 'lucide-react'
import {
  API_BASE,
  CONTACT_EMAIL,
  MATTERS,
  RENTAL_EXIT,
  STAGE_PROCESSING_STATUS,
  canSeeSystemBadge,
  formatApiDetail,
  statusLabels
} from './shared.js'
import { InviteDialog, LeadDialog } from './Dialogs.jsx'
import Markdown from './Markdown.jsx'
import InviteWelcome from './InviteWelcome.jsx'
import { clearEstimate } from './Estimate.jsx'
import { LiveMessage, LoadingState, Modal, ProcessingCard } from './ui.jsx'

// A landing e o workspace são chunks separados: quem chega sem conta só baixa a
// apresentação, e quem já está logado não baixa a landing.
// Termos e política abrem em modal e têm endereço próprio (/ui/termos e
// /ui/privacidade); o servidor devolve o index para esses caminhos.
const LEGAL_SLUGS = { terms: 'termos', privacy: 'privacidade' }

function legalFromPath() {
  const match = window.location.pathname.match(/\/(termos|privacidade)\/?$/)
  if (!match) return null
  return match[1] === 'termos' ? 'terms' : 'privacy'
}

function adminFromPath() {
  return /\/admin\/?$/.test(window.location.pathname)
}

const Landing = lazy(() => import('./Landing.jsx'))
const Workspace = lazy(() => import('./Workspace.jsx'))
const Admin = lazy(() => import('./Admin.jsx'))

function llmReady(system) {
  if (!system) return false
  if (typeof system.llm_enabled === 'boolean') return system.llm_enabled
  return Boolean(system.openrouter_enabled || system.openai_enabled)
}

export default function App() {
  const [cases, setCases] = useState([])
  const [caseData, setCaseData] = useState(null)
  const [system, setSystem] = useState(null)
  const [documentText, setDocumentText] = useState('')
  const [documentName, setDocumentName] = useState('contrato.txt')
  const [documentParty, setDocumentParty] = useState('claimant')
  const [materialType, setMaterialType] = useState('evidence')
  const [documentPurpose, setDocumentPurpose] = useState('')
  const [evidenceResponses, setEvidenceResponses] = useState({})
  const [status, setStatus] = useState('')
  const [error, setError] = useState('')
  // Cada ação tem a sua chave: { chave: exclusiva }. Só as exclusivas (escritas
  // no caso) travam outras escritas; auth, criação, conta e downloads são
  // independentes e não desabilitam o resto da tela.
  const [pending, setPending] = useState({})
  const pendingRef = useRef({})
  const [activity, setActivity] = useState(null)
  const [showCreate, setShowCreate] = useState(false)
  const [showTechnical, setShowTechnical] = useState(false)
  const [claimantResponse, setClaimantResponse] = useState('')
  const [respondentResponse, setRespondentResponse] = useState('')
  const [conciliationUpdate, setConciliationUpdate] = useState('')
  const [user, setUser] = useState(null)
  const [showAuth, setShowAuth] = useState(false)
  const [authMode, setAuthMode] = useState('register')
  // De onde o acesso foi aberto: muda o texto (abrir caso, convite recebido).
  const [authContext, setAuthContext] = useState('default')
  const [showInvite, setShowInvite] = useState(false)
  const [showLead, setShowLead] = useState(false)
  const [leadSent, setLeadSent] = useState(false)
  const [leadError, setLeadError] = useState('')
  // O convite sobrevive à ida e volta da confirmação de e-mail, que abre o
  // app por outro link: o token fica guardado até ser aceito.
  const [inviteToken, setInviteToken] = useState(() => {
    const fromUrl = new URLSearchParams(window.location.search).get('invite') || ''
    try {
      if (fromUrl) window.localStorage.setItem('valinor.invite', fromUrl)
      return fromUrl || window.localStorage.getItem('valinor.invite') || ''
    } catch {
      return fromUrl
    }
  })
  // Quem convidou e para quê, sem valores nem documentos: { data } ou { error }.
  const [invitePreview, setInvitePreview] = useState(null)
  const [resetToken, setResetToken] = useState(() => new URLSearchParams(window.location.search).get('reset') || '')
  const [terms, setTerms] = useState(null)
  const [privacy, setPrivacy] = useState(null)
  const [authNotice, setAuthNotice] = useState('')
  const [showAccount, setShowAccount] = useState(false)
  const [legalView, setLegalViewState] = useState(legalFromPath)
  const [adminView, setAdminViewState] = useState(adminFromPath)
  // Link de aviso por e-mail (?case=<id>): abre o caso certo depois do login.
  const deepLinkCase = useRef(new URLSearchParams(window.location.search).get('case') || '')
  const [pendingStart, setPendingStart] = useState(false)
  const workspaceRef = useRef(null)

  function setLegalView(kind) {
    setLegalViewState(kind)
    const path = kind ? `${import.meta.env.BASE_URL}${LEGAL_SLUGS[kind]}` : import.meta.env.BASE_URL
    if (window.location.pathname !== path) window.history.pushState({}, '', path)
  }

  function setAdminView(open) {
    setAdminViewState(open)
    const path = open ? `${import.meta.env.BASE_URL}admin` : import.meta.env.BASE_URL
    if (window.location.pathname !== path) window.history.pushState({}, '', path)
  }

  const isPending = (key) => key in pending
  const busy = Object.values(pending).some(Boolean)

  function markPending(key, exclusive) {
    pendingRef.current = { ...pendingRef.current, [key]: exclusive }
    setPending(pendingRef.current)
  }

  function clearPending(key) {
    const { [key]: _removed, ...rest } = pendingRef.current
    pendingRef.current = rest
    setPending(rest)
  }

  // Executa `fn` com um estado de carregamento próprio. Chamar de novo a mesma
  // ação enquanto ela roda não faz nada (protege contra duplo clique).
  async function track(key, fn, { exclusive = false } = {}) {
    if (key in pendingRef.current) return undefined
    if (exclusive && Object.values(pendingRef.current).some(Boolean)) return undefined
    markPending(key, exclusive)
    try {
      return await fn()
    } finally {
      clearPending(key)
    }
  }

  async function request(path, options = {}) {
    const response = await fetch(`${API_BASE}${path}`, {
      ...options,
      credentials: 'include',
      headers: options.headers || {}
    })
    const data = await response.json().catch(() => ({}))
    if (!response.ok) {
      const error = new Error(formatApiDetail(data.detail, `Erro HTTP ${response.status}`))
      error.status = response.status
      throw error
    }
    return data
  }

  function actorHeaders() {
    // The HttpOnly cookie authenticates the account; the backend derives roles.
    return {}
  }

  function authenticate(event) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    return track('auth', async () => {
      setError('')
      try {
        const path = authMode === 'register' ? '/auth/register' : '/auth/login'
        const payload = authMode === 'register'
          ? { display_name: form.get('display_name'), email: form.get('email'), password: form.get('password') }
          : { email: form.get('email'), password: form.get('password') }
        const data = await request(path, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload)
        })
        setUser(data.user)
        setShowAuth(false)
        if (authMode === 'register' && data.user?.email_verified === false) {
          const delivery = data.email_verification?.delivery || {}
          if (data.email_verification?.verification_path) {
            setAuthNotice(`Confirme o e-mail. Link local: ${data.email_verification.verification_path}`)
          } else if (delivery.delivered) {
            setAuthNotice(`Enviamos um link de confirmação para ${data.user.email}.`)
          } else if (delivery.error) {
            setAuthNotice(`Não foi possível enviar o e-mail de confirmação (${delivery.error}). Use Reenviar link.`)
          } else {
            setAuthNotice(`Confirme o e-mail enviado para ${data.user.email} para continuar.`)
          }
        } else {
          setStatus('')
        }
        const items = await loadCases()
        // Quem entrou para abrir um caso cai direto no formulário, desde que o
        // e-mail já esteja confirmado; senão o aviso de confirmação vem antes.
        if (pendingStart) {
          setPendingStart(false)
          setShowCreate(true)
          scrollToWorkspace()
        } else if (!items.length && !inviteToken) {
          setShowCreate(true)
        }
      } catch (err) {
        setError(err.message)
      }
    })
  }

  function resendVerification() {
    return track('resend-verification', async () => {
      setError('')
      try {
        const data = await request('/auth/verify-email/resend', { method: 'POST' })
        setAuthNotice(data.message)
      } catch (err) {
        setError(err.message)
      }
    })
  }

  function requestPasswordReset(event) {
    event.preventDefault()
    const email = new FormData(event.currentTarget).get('email')
    return track('auth', async () => {
      setError('')
      try {
        const data = await request('/auth/password-reset', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email })
        })
        // Em produção o link só chega por e-mail; no modo local ele volta aqui.
        setAuthNotice(data.reset_path
          ? `${data.message} Link local: ${data.reset_path}`
          : data.message)
        setAuthMode('login')
      } catch (err) {
        setError(err.message)
      }
    })
  }

  function confirmPasswordReset(event) {
    event.preventDefault()
    const password = new FormData(event.currentTarget).get('password')
    return track('reset', async () => {
      setError('')
      try {
        const data = await request('/auth/password-reset/confirm', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ token: resetToken, password })
        })
        setAuthNotice(data.message)
        setUser(null)
        setResetToken('')
        setAuthMode('login')
        window.history.replaceState({}, '', window.location.pathname)
      } catch (err) {
        setError(err.message)
      }
    })
  }

  async function logout() {
    try { await request('/auth/logout', { method: 'POST' }) } catch { /* clear local UI regardless */ }
    setUser(null)
    setCases([])
    setCaseData(null)
    setShowCreate(false)
    setShowAccount(false)
    // Aparelho compartilhado: a próxima pessoa não vê a estimativa desta.
    clearEstimate()
    window.scrollTo({ top: 0 })
  }

  function exportAccountData() {
    return track('account-export', async () => {
      setError('')
      try {
        const data = await request('/account/data-export')
        const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
        const url = URL.createObjectURL(blob)
        const anchor = document.createElement('a')
        anchor.href = url
        anchor.download = 'valinor-meus-dados.json'
        anchor.click()
        URL.revokeObjectURL(url)
        setStatus('Exportação da conta baixada.')
        setShowAccount(false)
      } catch (err) {
        setError(err.message)
      }
    })
  }

  function eraseAccount() {
    return track('account-erase', async () => {
      setError('')
      try {
        const preview = await request('/account/erasure/preview')
        if (!preview.allowed) {
          throw new Error(preview.detail)
        }
        const confirmed = window.confirm(
          'Anonimizar esta conta? A identificação é removida e a sessão encerra. Casos, hashes e a cadeia de auditoria permanecem.'
        )
        if (!confirmed) return
        await request('/account/erasure', { method: 'POST' })
        setAuthNotice('Conta anonimizada. A identificação pessoal foi removida.')
        setUser(null)
        setCases([])
        setCaseData(null)
        setShowCreate(false)
        setShowAccount(false)
        clearEstimate()
        window.scrollTo({ top: 0 })
      } catch (err) {
        setError(err.message)
      }
    })
  }

  async function acceptPendingInvite() {
    const accepted = await run('Vinculando o convite à sua conta...', () => request('/invitations/accept', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token: inviteToken })
    }), { key: 'accept-invite' })
    // Sem e-mail confirmado o aceite é recusado e o convite continua guardado.
    if (!accepted) return
    clearInvite()
    if (accepted.case_id) await loadCases(accepted.case_id)
  }

  // Convite vencido, revogado ou já usado: quem recebeu pode descartá-lo, para
  // o aviso não voltar a cada visita.
  function clearInvite() {
    try { window.localStorage.removeItem('valinor.invite') } catch { /* sem armazenamento local */ }
    setInviteToken('')
    // Tira só o convite da URL: outro parâmetro (confirmação de e-mail, caso)
    // pode ainda não ter sido lido.
    const params = new URLSearchParams(window.location.search)
    if (params.has('invite')) {
      params.delete('invite')
      const query = params.toString()
      window.history.replaceState({}, '', `${window.location.pathname}${query ? `?${query}` : ''}${window.location.hash}`)
    }
  }

  async function loadCase(caseId) {
    const data = await request(`/cases/${caseId}`)
    setCaseData(data)
    setShowCreate(false)
    setShowTechnical(false)
    setClaimantResponse('')
    setRespondentResponse('')
    setConciliationUpdate('')
  }

  // O caso apontado pelo link do e-mail, se a conta participa dele. Vale uma vez.
  function takeDeepLinkCase(items) {
    const wanted = deepLinkCase.current
    if (!wanted) return ''
    deepLinkCase.current = ''
    const params = new URLSearchParams(window.location.search)
    if (params.has('case') && !adminFromPath()) {
      params.delete('case')
      const rest = params.toString()
      window.history.replaceState({}, '', window.location.pathname + (rest ? `?${rest}` : ''))
    }
    return items.some((item) => item.id === wanted) ? wanted : ''
  }

  async function loadCases(selectId) {
    const items = await request('/cases')
    setCases(items)
    const target = selectId || takeDeepLinkCase(items) || caseData?.id || items[0]?.id
    if (target) await loadCase(target)
    return items
  }

  useEffect(() => {
    if (!inviteToken) { setInvitePreview(null); return undefined }
    let alive = true
    setInvitePreview(null)
    request('/invitations/preview', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token: inviteToken })
    })
      .then((data) => { if (alive) setInvitePreview({ data }) })
      .catch((err) => { if (alive) setInvitePreview({ error: err }) })
    return () => { alive = false }
  }, [inviteToken])

  useEffect(() => {
    const onPop = () => {
      setLegalViewState(legalFromPath())
      setAdminViewState(adminFromPath())
    }
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  useEffect(() => {
    // Remove credentials left by versions that stored bearer tokens in the browser.
    localStorage.removeItem('arbitragem_session')
    localStorage.removeItem('arbitragem_user')
    localStorage.removeItem('arbitragem_case_credentials')

    async function bootstrap() {
      try {
        const root = await request('/')
        setSystem(root)
        try {
          setTerms(await request('/terms'))
        } catch { /* sem os termos, o painel de aceite avisa e não deixa aceitar às cegas */ }
        try {
          setPrivacy(await request('/privacy'))
        } catch { /* a política é informativa aqui; o aceite não depende dela */ }

        // Retorno do provedor de pagamento (só existe com pagamentos habilitados).
        if (root.payments_enabled) {
          const params = new URLSearchParams(window.location.search)
          const notices = {
            'connect=return': 'Cadastro de recebimento enviado. A situação aparece no caso.',
            'settlement=success': 'Pagamento iniciado. A confirmação chega do provedor em instantes.',
            'settlement=cancelled': 'Pagamento cancelado. Nada foi cobrado.'
          }
          const hit = Object.keys(notices).find((entry) => {
            const [key, value] = entry.split('=')
            return params.get(key) === value
          })
          if (hit) {
            setAuthNotice(notices[hit])
            window.history.replaceState({}, '', window.location.pathname)
          }
        }

        const verifyToken = new URLSearchParams(window.location.search).get('verify')
        if (verifyToken) {
          try {
            const verified = await request('/auth/verify-email', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ token: verifyToken })
            })
            setAuthNotice(`E-mail ${verified.user.email} confirmado.`)
          } catch (err) {
            setError(err.message)
          }
          window.history.replaceState({}, '', window.location.pathname)
        }
        try {
          setUser(await request('/auth/me'))
          const items = await request('/cases')
          setCases(items)
          const first = takeDeepLinkCase(items) || items[0]?.id
          if (first) await loadCase(first)
          else if (!inviteToken) setShowCreate(true)
        } catch (err) {
          // Sem sessão: o visitante vê a apresentação e entra quando quiser.
          if (!/401|sessão|entre/i.test(err.message)) throw err
        }
      } catch (err) {
        setError(err.message)
      }
    }
    bootstrap()
  }, [])

  // O card de processamento acompanha a etapa de IA em andamento: `status` é o
  // status `processing_*` quando já se sabe qual é, e `label` é o que o usuário pediu.
  function beginActivity(label, startedAt, stage) {
    setActivity({ label, startedAt, status: STAGE_PROCESSING_STATUS[stage] || null })
  }

  function updateActivityStatus(status) {
    if (!String(status || '').startsWith('processing')) return
    setActivity((current) => (current && current.status !== status ? { ...current, status } : current))
  }

  // As etapas que chamam modelos respondem 202 e seguem em segundo plano: uma
  // decisão pode levar minutos e nenhum gateway segura a conexão até lá. O
  // cliente acompanha pelo endpoint de polling que veio na resposta.
  async function settleCase(caseId, startedAt) {
    const deadline = Date.now() + 15 * 60 * 1000
    let delay = 800
    let previous = ''
    setActivity((current) => current || {
      label: 'O gestor está conduzindo o procedimento...',
      startedAt,
      status: null
    })
    while (Date.now() < deadline) {
      const current = await request(`/cases/${caseId}`)
      const working = String(current.status || '').startsWith('processing')
        || current.steward?.state === 'processing'
      updateActivityStatus(current.status)
      const signature = `${current.status}|${current.steward?.state}|${current.steward?.action}`
      if (!working && signature === previous) return current
      previous = working ? '' : signature
      await new Promise((resolve) => setTimeout(resolve, delay))
      delay = Math.min(Math.round(delay * 1.4), 5000)
    }
    throw new Error(
      'O gestor ainda está conduzindo o procedimento. Recarregue o caso em alguns minutos.'
    )
  }

  async function waitForStage(pollPath) {
    const deadline = Date.now() + 15 * 60 * 1000
    let delay = 800
    while (Date.now() < deadline) {
      await new Promise((resolve) => setTimeout(resolve, delay))
      delay = Math.min(Math.round(delay * 1.4), 5000)
      const body = await request(pollPath)
      if (body.state === 'failed') {
        throw new Error(
          body.error
            ? `A etapa não pôde ser concluída (${body.error}). Você pode tentar de novo.`
            : 'A etapa não pôde ser concluída. Você pode tentar de novo.'
        )
      }
      if (body.state !== 'processing') return body.result
    }
    throw new Error(
      'A etapa está demorando mais do que o esperado. Ela continua rodando: '
      + 'recarregue o caso em alguns minutos para ver o resultado.'
    )
  }

  // `options.key` identifica a ação (padrão: o próprio rótulo); `exclusive:
  // false` é para ações que não escrevem no caso, como baixar um arquivo.
  function run(label, action, { key = label, exclusive = true } = {}) {
    return track(key, async () => {
      const startedAt = Date.now()
      setError('')
      setStatus(label)
      try {
        let result = await action()
        if (result?.state === 'processing' && result?.poll) {
          beginActivity(label, startedAt, result.stage)
          result = await waitForStage(result.poll)
        }
        if (caseData?.id) await loadCases(caseData.id)
        const stewardBusy = result?.steward?.state === 'processing'
          || String(result?.status || '').startsWith('processing')
        if (stewardBusy && caseData?.id) await settleCase(caseData.id, startedAt)
        setStatus(caseData?.pathway?.matter_framework_id === RENTAL_EXIT
          ? 'Pronto, registrado.'
          : 'Pronto. O gestor segue com o que for da conta dele.')
        return result
      } catch (err) {
        setError(err.message)
        setStatus('')
        if (caseData?.id) await loadCases(caseData.id).catch(() => {})
      } finally {
        setActivity(null)
      }
      return undefined
    }, { exclusive })
  }

  function createCase(event) {
    event.preventDefault()
    const formElement = event.currentTarget
    const form = new FormData(formElement)
    return track('create-case', async () => {
      setError('')
      try {
        const data = await request('/cases', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            title: form.get('title'),
            claimant: form.get('claimant'),
            respondent: form.get('respondent'),
            matter_framework_id: form.get('matter_framework_id'),
            entry_point: form.get('entry_point'),
            creator_role: form.get('creator_role') || 'claimant',
            // Na locação quem abre é a parte "claimant": o lado marcado diz quem é o inquilino.
            ...(form.get('side') ? { tenant_party: form.get('side') === 'tenant' ? 'claimant' : 'respondent' } : {}),
            ...(form.get('acting_as_counsel')
              ? { acting_as_counsel: true, counsel_bar_number: form.get('counsel_bar_number') }
              : {}),
            ...(form.get('entry_point') === 'pending_lawsuit'
              ? { lawsuit_number: form.get('lawsuit_number'), court: form.get('court') }
              : {}),
            ...(MATTERS.find((item) => item.id === form.get('matter_framework_id'))?.consumer
              ? { consumer_party: form.get('consumer_party') }
              : {})
          })
        })
        delete data.access_credentials
        formElement.reset()
        await loadCases(data.id)
        setStatus(form.get('matter_framework_id') === RENTAL_EXIT
          ? 'Acerto aberto. Siga o cartão acima: uma tarefa por vez.'
          : 'Caso criado. Agora adicione os documentos da disputa.')
      } catch (err) {
        setError(err.message)
      }
    })
  }

  async function addTextDocument() {
    await run('Lendo e registrando o documento...', async () => {
      const data = await request(`/cases/${caseData.id}/documents/text`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...actorHeaders(caseData.id, documentParty)
        },
        body: JSON.stringify({
          name: documentName,
          content: documentText,
          submitted_by: documentParty,
          material_type: materialType,
          purpose: documentPurpose
        })
      })
      setDocumentText('')
      setDocumentPurpose('')
      return data
    })
  }

  async function uploadPdf(event) {
    const file = event.target.files[0]
    if (!file) return
    const form = new FormData()
    form.append('file', file)
    form.append('submitted_by', documentParty)
    form.append('material_type', materialType)
    form.append('purpose', documentPurpose)
    const data = await run('Lendo e registrando o arquivo...', () => request(
      `/cases/${caseData.id}/documents/file`,
      {
        method: 'POST',
        headers: actorHeaders(caseData.id, documentParty),
        body: form
      }
    ))
    // Sem texto legível o arquivo entra, mas a Valinor não sabe o que ele
    // mostra: o aviso precisa aparecer, não sumir num "Pronto".
    if (data?.warning) setStatus(`${data.document?.id || 'Arquivo'} registrado. ${data.warning}`)
    event.target.value = ''
  }

  function scrollToWorkspace() {
    requestAnimationFrame(() => {
      workspaceRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    })
  }

  function openAuth(mode = 'login', context = 'default') {
    setAuthMode(mode)
    setAuthContext(context)
    setShowInvite(false)
    setShowAuth(true)
  }

  function openInvite() {
    setShowInvite(true)
  }

  function openLead() {
    setLeadSent(false)
    setLeadError('')
    setShowLead(true)
  }

  function submitLead(event) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    return track('lead', async () => {
      setLeadError('')
      try {
        await request('/leads', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            name: form.get('name'),
            company: form.get('company'),
            email: form.get('email'),
            monthly_volume: Number(form.get('monthly_volume') || 0),
            website: form.get('website') || ''
          })
        })
        setLeadSent(true)
      } catch (err) {
        setLeadError(err.message)
      }
    })
  }

  function startNewCase() {
    setError('')
    setStatus('')
    if (!user) {
      // Criar um caso exige conta: abre o acesso e retoma o formulário depois.
      setPendingStart(true)
      openAuth('register', 'start')
      return
    }
    setShowCreate(true)
    scrollToWorkspace()
  }

  function closeAuth() {
    setShowAuth(false)
    setPendingStart(false)
  }

  const processingTitle = activity
    ? statusLabels[activity.status] || activity.label
    : ''
  const processingDetail = activity?.status
    ? 'Pode levar alguns minutos. A etapa continua mesmo se você sair desta tela.'
    : 'Aguardando o início da etapa. Pode levar alguns minutos.'

  // Só o 404 diz que o convite não vale; numa falha de rede ele pode valer.
  const inviteGone = invitePreview?.error?.status === 404
  const inviter = invitePreview?.data?.inviter_name

  return (
    <div className="app">
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <span className="brand-mark"><ValinorMark size={44} tone="light" title="Valinor" /></span>
            <div>
              <strong>Valinor</strong>
              <small>Conflitos resolvidos fora da Justiça</small>
            </div>
          </div>
          <div className="topbar-actions">
            {canSeeSystemBadge(user) && (
              <span className={`system-status ${llmReady(system) ? 'online' : 'demo'}`}>
                <span />
                {llmReady(system) ? 'Chave de IA configurada' : 'Modo demonstração'}
              </span>
            )}
            {user ? (
              <div className="account-menu-wrap">
                <span className="account-chip">
                  <button type="button" className="account-chip-open" onClick={() => setShowAccount((open) => !open)}>
                    <UserRound size={15} /> {user.display_name}
                  </button>
                  <button type="button" onClick={logout} title="Sair" aria-label="Sair"><LogOut size={14} /></button>
                </span>
                {showAccount && (
                  <AccountPanel
                    user={user}
                    onOpenAdmin={user.is_admin ? () => { setShowAccount(false); setAdminView(true) } : null}
                    exporting={isPending('account-export')}
                    erasing={isPending('account-erase')}
                    onClose={() => setShowAccount(false)}
                    onExport={exportAccountData}
                    onErase={eraseAccount}
                    onOpenLegal={setLegalView}
                  />
                )}
              </div>
            ) : (
              <>
                <button type="button" className="topbar-link" onClick={openInvite}>
                  Recebi um convite
                </button>
                <button type="button" className="button ghost compact" onClick={() => openAuth('login')} aria-label="Entrar">
                  <LogIn size={16} /> Entrar
                </button>
              </>
            )}
            <button type="button" className="button primary compact" onClick={startNewCase} aria-label="Novo acerto">
              <Plus size={17} /> Novo acerto
            </button>
          </div>
        </div>
      </header>

      <main className="page">
        {authNotice && (
          <div className="invite-banner" role="status">
            <Mail size={20} />
            <div>
              <strong>{authNotice}</strong>
            </div>
            <button type="button" className="button ghost compact" onClick={() => setAuthNotice('')}>Fechar</button>
          </div>
        )}

        {resetToken && (
          <PasswordResetPanel
            busy={isPending('reset')}
            onSubmit={confirmPasswordReset}
            onCancel={() => {
              setResetToken('')
              window.history.replaceState({}, '', window.location.pathname)
            }}
          />
        )}

        {user && user.email_verified === false && (
          <div className="invite-banner">
            <Mail size={20} />
            <div>
              <strong>Confirme seu e-mail para continuar</strong>
              <span>
                Abra o link que enviamos para {user.email}. Sem isso, não dá para abrir
                um acerto nem enviar documentos.
              </span>
            </div>
            <button type="button" className="button primary" onClick={resendVerification} disabled={isPending('resend-verification')}>
              Reenviar link
            </button>
          </div>
        )}

        {showAuth && !resetToken && (
          <Modal onClose={closeAuth} labelledBy="auth-dialog-title">
            <AuthPanel
              mode={authMode}
              context={authContext}
              setMode={setAuthMode}
              busy={isPending('auth')}
              error={error}
              onSubmit={authMode === 'forgot' ? requestPasswordReset : authenticate}
              onClose={closeAuth}
              terms={terms}
              privacy={privacy}
              onOpenLegal={setLegalView}
            />
          </Modal>
        )}

        {showInvite && !user && (
          <InviteDialog
            hasToken={Boolean(inviteToken)}
            onClose={() => setShowInvite(false)}
            onLogin={() => openAuth('login', 'invite')}
            onRegister={() => openAuth('register', 'invite')}
          />
        )}

        {showLead && (
          <LeadDialog
            sent={leadSent}
            pending={isPending('lead')}
            error={leadError}
            onSubmit={submitLead}
            onClose={() => setShowLead(false)}
            onOpenPrivacy={() => { setShowLead(false); setLegalView('privacy') }}
          />
        )}

        {!user && deepLinkCase.current && !inviteToken && (
          <div className="invite-banner" role="status">
            <Mail size={20} />
            <div>
              <strong>Entre para abrir o caso do aviso que você recebeu</strong>
              <span>Use a conta cadastrada com o mesmo e-mail em que o aviso chegou.</span>
            </div>
            <button type="button" className="button primary" onClick={() => openAuth('login')}>Entrar</button>
          </div>
        )}

        {!user && (inviteToken ? (
          <InviteWelcome
            preview={invitePreview}
            onRegister={() => openAuth('register', 'invite')}
            onLogin={() => openAuth('login', 'invite')}
            onDiscard={clearInvite}
          />
        ) : (
          <Suspense fallback={<div className="landing-fallback" aria-busy="true" />}>
            <Landing onStart={startNewCase} onLead={openLead} />
          </Suspense>
        ))}

        {user && inviteToken && (
          <div className="invite-banner">
            <Mail size={20} />
            <div>
              <strong>{inviteGone
                ? 'Este convite não funciona mais'
                : inviter ? `${inviter} convidou você` : 'Você recebeu um convite'}</strong>
              <span>{inviteGone
                ? invitePreview.error.message
                : user.email_verified === false
                  ? `Antes, confirme o e-mail ${user.email} pelo link que enviamos. Depois, volte aqui e aceite o convite: ele fica guardado neste navegador.`
                  : `Aceitar o convite só abre o caso para você ver. Não é concordar com nenhum valor.${invitePreview?.data ? ` O convite é para ${invitePreview.data.email_hint}.` : ''}`}</span>
            </div>
            <div className="invite-banner-actions">
              {!inviteGone && (
                <button type="button" className="button primary" onClick={acceptPendingInvite} disabled={isPending('accept-invite') || user.email_verified === false}>Aceitar convite</button>
              )}
              <button type="button" className="button ghost" onClick={clearInvite} disabled={isPending('accept-invite')}>Descartar convite</button>
            </div>
          </div>
        )}

        {/* Visitante não vê aviso de infraestrutura. Quem está logado vê o efeito
            (sem decisão de mérito); o detalhe da chave só aparece para admin/dev. */}
        {user && !llmReady(system) && (
          <div className="demo-notice">
            <Info size={19} />
            <div>
              <strong>A análise por IA está indisponível neste ambiente</strong>
              <span>
                {canSeeSystemBadge(user)
                  ? 'Sem uma chave OpenRouter, o agente julgador não profere decisão de mérito e o caso permanece inconclusivo.'
                  : 'O caso é registrado, mas a IA não profere decisão de mérito: ele permanece inconclusivo.'}
              </span>
            </div>
          </div>
        )}

        <LiveMessage
          type="error"
          text={error && !caseData && !showCreate && !showAuth ? error : ''}
        />

        {user && adminView && user.is_admin && (
          <Suspense fallback={<LoadingState />}>
            <Admin request={request} user={user} onBack={() => setAdminView(false)} />
          </Suspense>
        )}

        {user && !(adminView && user.is_admin) && (
          <Suspense fallback={<LoadingState />}>
            <Workspace
              workspaceRef={workspaceRef}
              waitingInvite={Boolean(inviteToken)}
              cases={cases}
              caseData={caseData}
              showCreate={showCreate}
              setShowCreate={setShowCreate}
              loadCase={loadCase}
              loadCases={loadCases}
              createCase={createCase}
              creating={isPending('create-case')}
              createError={error}
              busy={busy}
              isPending={isPending}
              status={status}
              error={error}
              documentName={documentName}
              documentText={documentText}
              documentParty={documentParty}
              materialType={materialType}
              documentPurpose={documentPurpose}
              setDocumentName={setDocumentName}
              setDocumentText={setDocumentText}
              setDocumentParty={setDocumentParty}
              setMaterialType={setMaterialType}
              setDocumentPurpose={setDocumentPurpose}
              evidenceResponses={evidenceResponses}
              setEvidenceResponses={setEvidenceResponses}
              addTextDocument={addTextDocument}
              uploadPdf={uploadPdf}
              run={run}
              request={request}
              actorHeaders={actorHeaders}
              claimantResponse={claimantResponse}
              respondentResponse={respondentResponse}
              conciliationUpdate={conciliationUpdate}
              setClaimantResponse={setClaimantResponse}
              setRespondentResponse={setRespondentResponse}
              setConciliationUpdate={setConciliationUpdate}
              terms={terms}
              privacy={privacy}
              showTechnical={showTechnical}
              setShowTechnical={setShowTechnical}
              paymentsEnabled={system?.payments_enabled === true}
              user={user}
            />
          </Suspense>
        )}

        {legalView && (
          <LegalReader
            kind={legalView}
            terms={terms}
            privacy={privacy}
            onClose={() => setLegalView(null)}
          />
        )}
      </main>
      <footer className="legal-footer">
        <div className="legal-footer-inner">
          <button type="button" onClick={() => setLegalView('terms')}>Termos do procedimento</button>
          <button type="button" onClick={() => setLegalView('privacy')}>Política de privacidade</button>
          <span>Contato e privacidade: <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a></span>
        </div>
      </footer>

      {activity && (
        <ProcessingCard
          title={processingTitle}
          detail={processingDetail}
          startedAt={activity.startedAt}
        />
      )}
    </div>
  )
}

const AUTH_COPY = {
  register: {
    title: 'Crie sua conta',
    description: 'Leva um minuto. Só você e a outra pessoa do acerto veem o que for enviado.',
    submit: 'Criar conta'
  },
  login: {
    title: 'Entre na sua conta',
    description: 'Continue de onde parou.',
    submit: 'Entrar'
  },
  forgot: {
    title: 'Recuperar acesso',
    description: 'Informe o e-mail da conta. Se existir cadastro, enviamos um link de uso único para escolher uma nova senha. Redefinir a senha encerra todas as sessões abertas.',
    submit: 'Enviar link'
  }
}

// Variações do texto por origem: quem vem de "abrir um caso" ou de um convite
// precisa saber o que vem depois do cadastro.
const AUTH_CONTEXT_COPY = {
  start: {
    register: {
      title: 'Crie sua conta para abrir o acerto',
      description: 'Leva um minuto. Depois é só convidar a outra pessoa e enviar os documentos.'
    },
    login: {
      title: 'Entre para abrir o acerto',
      description: 'Use a conta que você já tem.'
    }
  },
  invite: {
    register: {
      title: 'Crie a conta com o e-mail do convite',
      description: 'O convite vale só para esse endereço. Depois do cadastro, confirme o e-mail e volte aqui: o convite fica guardado neste navegador.'
    },
    login: {
      title: 'Entre com o e-mail do convite',
      description: 'O convite vale só para o endereço em que foi feito. Se a sua conta usa outro e-mail, peça um convite novo para ele.'
    }
  }
}

function AuthPanel({ mode, context = 'default', setMode, busy, error, onSubmit, onClose, terms, privacy, onOpenLegal }) {
  const copy = { ...(AUTH_COPY[mode] || AUTH_COPY.login), ...(AUTH_CONTEXT_COPY[context]?.[mode] || {}) }
  return (
    <section className="auth-panel">
      <div>
        <span className="section-label">{mode === 'register' ? 'Criar conta' : 'Entrar'}</span>
        <h2 id="auth-dialog-title">{copy.title}</h2>
        <p>{copy.description}</p>
        {mode === 'register' && (
          <p className="auth-callout" role="note">
            <Mail size={16} aria-hidden="true" /> Depois do cadastro, abra o link que enviamos para confirmar o seu e-mail.
          </p>
        )}
        {mode === 'register' && (
          <p className="auth-legal">
            Ao criar a conta você declara ter lido os{' '}
            <button type="button" className="auth-switch" onClick={() => onOpenLegal?.('terms')}>
              termos do procedimento
            </button>
            {terms?.version ? ` (versão ${terms.version})` : ''} e a{' '}
            <button type="button" className="auth-switch" onClick={() => onOpenLegal?.('privacy')}>
              política de privacidade
            </button>
            {privacy?.version ? ` (versão ${privacy.version})` : ''}.
          </p>
        )}
      </div>
      <form onSubmit={onSubmit} className="auth-form">
        {mode === 'register' && (
          <label className="mini-field">
            <span>Seu nome</span>
            <input name="display_name" minLength="2" required placeholder="Nome completo" />
          </label>
        )}
        <label className="mini-field">
          <span>E-mail</span>
          <input name="email" type="email" required placeholder="voce@exemplo.com" autoComplete="email" />
        </label>
        {mode !== 'forgot' && (
          <label className="mini-field">
            <span>Senha</span>
            <input name="password" type="password" minLength={mode === 'register' ? 10 : 1} required placeholder={mode === 'register' ? 'Mínimo de 10 caracteres' : 'Sua senha'} autoComplete={mode === 'register' ? 'new-password' : 'current-password'} />
          </label>
        )}
        <div className="auth-error"><LiveMessage type="error" text={error} /></div>
        <div className="auth-actions">
          <button type="button" className="button ghost" onClick={onClose}>Agora não</button>
          <button className="button primary" disabled={busy}>{copy.submit}</button>
        </div>
      </form>
      <div className="auth-links">
        <button type="button" className="auth-switch" onClick={() => setMode(mode === 'register' ? 'login' : 'register')}>
          {mode === 'register' ? 'Já tenho uma conta' : 'Quero criar uma conta'}
        </button>
        <button type="button" className="auth-switch" onClick={() => setMode(mode === 'forgot' ? 'login' : 'forgot')}>
          {mode === 'forgot' ? 'Voltar para o acesso' : 'Esqueci minha senha'}
        </button>
      </div>
    </section>
  )
}

function AccountPanel({ user, exporting, erasing, onClose, onExport, onErase, onOpenLegal, onOpenAdmin }) {
  return (
    <div className="account-panel">
      <strong>{user.display_name}</strong>
      <span>{user.email}</span>
      {onOpenAdmin && (
        <button type="button" className="button secondary compact" onClick={onOpenAdmin}>
          Painel de operação
        </button>
      )}
      <button type="button" className="button ghost compact" onClick={onExport} disabled={exporting}>
        Baixar meus dados
      </button>
      <button type="button" className="button ghost compact" onClick={onErase} disabled={erasing}>
        Anonimizar conta
      </button>
      <button type="button" className="button ghost compact" onClick={() => onOpenLegal('privacy')}>
        Política de privacidade
      </button>
      <button type="button" className="button ghost compact" onClick={onClose}>
        Fechar
      </button>
    </div>
  )
}

function LegalReader({ kind, terms, privacy, onClose }) {
  const doc = kind === 'privacy' ? privacy : terms
  const title = kind === 'privacy' ? 'Política de privacidade' : 'Termos do procedimento'
  return (
    <Modal onClose={onClose} labelledBy="legal-title">
      <section className="dialog-card legal-card">
        <button type="button" className="dialog-close" onClick={onClose} aria-label="Fechar">×</button>
        <header className="legal-head">
          <span className="section-label">{title}</span>
          <h2 id="legal-title">{doc?.version ? `Versão ${doc.version}` : title}</h2>
          {doc?.sha256 && <small>SHA-256 {doc.sha256.slice(0, 16)}…</small>}
        </header>
        <div className="legal-scroll" tabIndex={0}>
          {doc?.text
            ? <Markdown source={doc.text} />
            : <p>Não foi possível carregar este texto agora.</p>}
        </div>
      </section>
    </Modal>
  )
}

function PasswordResetPanel({ busy, onSubmit, onCancel }) {
  return (
    <section className="auth-panel">
      <div>
        <span className="section-label">Redefinição de senha</span>
        <h2>Escolha uma nova senha</h2>
        <p>Ao concluir, todas as sessões abertas nesta conta são encerradas e você entra de novo com a senha nova.</p>
      </div>
      <form onSubmit={onSubmit} className="auth-form">
        <label className="mini-field">
          <span>Nova senha</span>
          <input name="password" type="password" minLength={10} required placeholder="Mínimo de 10 caracteres" />
        </label>
        <div className="auth-actions">
          <button type="button" className="button ghost" onClick={onCancel}>Cancelar</button>
          <button className="button primary" disabled={busy}>Redefinir senha</button>
        </div>
      </form>
    </section>
  )
}
