import { useEffect, useState } from 'react'
import { ChevronDown } from 'lucide-react'

const STATUS = {
  usado: 'Usado neste caso',
  previsto: 'Previsto, ainda não usado',
  configurado: 'Configurado para os documentos',
  sem_resposta: 'Chamado, sem resposta',
  indisponivel: 'Sem modelo disponível'
}

// Seção secundária para as partes: quais modelos participaram, em que papel e
// por quê. Só carrega quando a pessoa abre.
export default function Technology({ caseData, request }) {
  const [open, setOpen] = useState(false)
  const [view, setView] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => {
    if (!open) return undefined
    let alive = true
    request(`/cases/${caseData.id}/technology`)
      .then((data) => { if (alive) { setView(data); setError('') } })
      .catch((err) => { if (alive) setError(err.message) })
    return () => { alive = false }
    // `request` muda a cada render do aplicativo; o que importa é o caso.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, caseData.id, caseData.status])

  return (
    <section className="technical">
      <button type="button" className="technical-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span>
          <strong>Tecnologia e critérios de análise</strong>
          <small>Quais modelos de IA participam, o que cada um faz e o que é conta do servidor.</small>
        </span>
        <ChevronDown size={18} className={open ? 'rotated' : ''} aria-hidden="true" />
      </button>
      {open && error && <p className="tech-body" role="alert">{error}</p>}
      {open && view && (
        <div className="tech-body">
          {!view.started && <p>Os modelos são escolhidos quando a análise começa. A partir daí a escolha fica registrada e não muda.</p>}
          {view.models.length > 0 && <ul className="tech-models">
            {view.models.map((item) => (
              <li key={item.stage}>
                <div><strong>{item.role}</strong><span>{STATUS[item.status]}</span></div>
                <p>{item.description}</p>
                <small>{item.executed.length ? `Modelo usado: ${item.executed.join(', ')}. ` : item.model && item.status !== 'indisponivel' ? `Modelo: ${item.model}. ` : ''}{item.why}</small>
              </li>
            ))}
          </ul>}
          {view.independence && <p>{view.independence.text}</p>}
          {view.substitutions.length > 0 && <>
            <h4>Substituições</h4>
            <ul>{view.substitutions.map((item, index) => <li key={index}>{item.role}: {item.from} deu lugar a {item.to}. {item.reason}</li>)}</ul>
          </>}
          <h4>O que não depende de IA</h4>
          <ul>{view.deterministic.map((item) => <li key={item}>{item}</li>)}</ul>
          <h4>Limitações</h4>
          <ul>{view.limitations.map((item) => <li key={item}>{item}</li>)}</ul>
        </div>
      )}
    </section>
  )
}
