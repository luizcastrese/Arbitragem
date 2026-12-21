import { useMemo, useState } from 'react'
import { ArrowRight, Calculator } from 'lucide-react'
import { EMPTY_ESTIMATE, estimate, estimateHeadline, formatCents } from './estimate.js'

// Calculadora do topo da página: o número antes do cadastro. Roda só no
// navegador. O que a pessoa digita fica no próprio aparelho e não entra no caso.
const STORAGE_KEY = 'valinor.estimate'

export function readEstimate() {
  try {
    const saved = JSON.parse(window.localStorage.getItem(STORAGE_KEY) || 'null')
    return saved && typeof saved === 'object' ? { ...EMPTY_ESTIMATE, ...saved } : null
  } catch {
    return null
  }
}

export function clearEstimate() {
  try { window.localStorage.removeItem(STORAGE_KEY) } catch { /* sem armazenamento local */ }
}

function saveEstimate(input) {
  try { window.localStorage.setItem(STORAGE_KEY, JSON.stringify(input)) } catch { /* sem armazenamento local */ }
}

const ERRORS = {
  rentMissing: 'Informe o valor do aluguel para calcular os dias em aberto.',
  penaltyMonths: 'Para calcular a multa, informe os meses do contrato e quantos faltavam.'
}

function Input({ label, hint, value, onChange, prefix, suffix, placeholder, invalid }) {
  return (
    <label className="est-field">
      <span>{label}</span>
      <span className={`est-input ${invalid ? 'invalid' : ''}`}>
        {prefix && <small>{prefix}</small>}
        <input inputMode="decimal" value={value} placeholder={placeholder} maxLength={14} autoComplete="off"
          aria-invalid={invalid || undefined} onChange={(event) => onChange(event.target.value)} />
        {suffix && <small>{suffix}</small>}
      </span>
      {hint && <small className="est-hint">{hint}</small>}
    </label>
  )
}

export default function Estimate({ onStart }) {
  const [input, setInput] = useState(() => readEstimate() || EMPTY_ESTIMATE)
  const result = useMemo(() => estimate(input), [input])
  const headline = estimateHeadline(result, input.side)
  const tenant = input.side === 'tenant'
  const bad = new Set(result.errors)
  const message = result.errors.map((key) => ERRORS[key]).find(Boolean)
    || (result.errors.length ? 'Confira os campos marcados: use só números, como 2.000,00.' : '')

  function set(key, value) {
    setInput((current) => {
      const next = { ...current, [key]: value }
      saveEstimate(next)
      return next
    })
  }
  const field = (key) => ({ value: input[key], onChange: (value) => set(key, value), invalid: bad.has(key) })

  return (
    <section className="estimate" aria-labelledby="estimate-title" id="estimativa">
      <h2 id="estimate-title"><Calculator size={20} aria-hidden="true" /> Faça a conta em 2 minutos</h2>
      <div className="est-side" role="radiogroup" aria-label="Quem é você na locação">
        {[['tenant', 'Sou inquilino'], ['landlord', 'Sou proprietário']].map(([key, label]) => (
          <button key={key} type="button" role="radio" aria-checked={input.side === key}
            className={input.side === key ? 'active' : ''} onClick={() => set('side', key)}>{label}</button>
        ))}
      </div>
      <div className="est-grid">
        <Input label="Caução paga" prefix="R$" placeholder="6.000" {...field('deposit')} />
        <Input label="Aluguel mensal" prefix="R$" placeholder="2.000" {...field('rent')} />
        <Input label="Aluguel ainda não pago" suffix="dias" placeholder="0" {...field('rentDays')} />
        <Input label="Contas em aberto" prefix="R$" placeholder="0" {...field('bills')} />
        <Input label={tenant ? 'Reparos que estão cobrando' : 'Reparos que você quer cobrar'} prefix="R$" placeholder="0" {...field('repairs')} />
      </div>
      <label className="est-check">
        <input type="checkbox" checked={input.early} onChange={(event) => set('early', event.target.checked)} />
        <span>A saída foi antes do fim do contrato</span>
      </label>
      {input.early && (
        <div className="est-grid est-early">
          <Input label="Multa cheia do contrato" prefix="R$" placeholder="6.000" {...field('penalty')} />
          <Input label="Duração do contrato" suffix="meses" placeholder="30" {...field('termMonths')} invalid={bad.has('termMonths') || bad.has('penaltyMonths')} />
          <Input label="Meses que faltavam" suffix="meses" placeholder="10" {...field('missingMonths')} invalid={bad.has('missingMonths') || bad.has('penaltyMonths')} />
        </div>
      )}
      <div className="est-result" aria-live="polite">
        {headline ? (
          <>
            <span>Sua estimativa</span>
            <strong>{headline}</strong>
            {result.repairs > 0 && <p>A diferença são os reparos: {formatCents(result.repairs)}. É o ponto que os documentos ajudam a resolver.</p>}
            <details>
              <summary>Ver a conta</summary>
              <ul>{result.lines.map(([label, value]) => (
                <li key={label}><span>{label}</span><b>{value < 0 ? '−' : ''}{formatCents(value)}</b></li>
              ))}</ul>
            </details>
          </>
        ) : <p>{message || 'Preencha o que souber. O resultado aparece aqui na hora.'}</p>}
      </div>
      <button type="button" className="button gold" onClick={onStart}>
        Resolver com a outra pessoa <ArrowRight size={17} />
      </button>
      <small className="est-note">
        Estimativa feita só com o que você digitou, com mês de 30 dias e sem o rendimento da caução.
        Não é proposta nem parecer. Os números ficam só neste aparelho.
      </small>
    </section>
  )
}

// Lembrete da estimativa na abertura do acerto.
export function EstimateReminder() {
  const [input, setInput] = useState(readEstimate)
  const headline = input && estimateHeadline(estimate(input), input.side)
  if (!headline) return null
  return (
    <div className="full-row est-reminder" role="note">
      <Calculator size={18} aria-hidden="true" />
      <div>
        <strong>Sua estimativa: {headline.charAt(0).toLowerCase() + headline.slice(1)}</strong>
        <span>Só você vê, neste aparelho. A conta do acerto vai sair dos documentos.</span>
      </div>
      <button type="button" className="link-button" onClick={() => { clearEstimate(); setInput(null) }}>Apagar</button>
    </div>
  )
}
