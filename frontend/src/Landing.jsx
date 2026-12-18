import { HeroArt } from './ValinorMark.jsx'
import {
  ArrowRight,
  Check,
  FileCheck2,
  FileText,
  Handshake,
  Mail,
  Scale,
  X
} from 'lucide-react'
import { CONTACT_EMAIL } from './shared.js'
import './landing.css'

// ---------------------------------------------------------------------------
// Conteúdo editável da landing. Setor atual: acerto de saída de locação
// residencial (matéria residential_rental_exit_v1). Os números do exemplo são
// fictícios e conferidos entre si; mude todos juntos.
// ---------------------------------------------------------------------------

// Preço do procedimento por caso. Com `null`, a página mostra "Sob consulta";
// use um texto como 'R$ 149' para publicar o valor.
const PRICE_PER_CASE = null

// Contato: VITE_PILOT_EMAIL, senão o e-mail de contato do site.
const PILOT_EMAIL = (import.meta.env.VITE_PILOT_EMAIL || '').trim() || CONTACT_EMAIL

// Aluguel de R$ 2.000,00; chaves em 14/04, 13 dias devidos de abril (30 dias).
// 6.000,00 + 382,40 − 866,67 − 285,00 − 420,00 = 4.810,73.
const EXAMPLE = {
  credits: [
    { name: 'Caução em dinheiro', reason: 'depósito original', value: 'R$ 6.000,00' },
    { name: 'Rendimentos da caução', reason: 'extrato da poupança', value: 'R$ 382,40' }
  ],
  creditsTotal: 'R$ 6.382,40',
  debits: [
    { name: 'Aluguel de abril', reason: 'R$ 2.000,00 × 13 ÷ 30 dias, até a entrega das chaves', value: 'R$ 866,67' },
    { name: 'Condomínio', reason: 'cota ordinária comprovada', value: 'R$ 285,00' },
    { name: 'Reparo da porta', reason: 'ausente na vistoria de entrada, registrado na de saída', value: 'R$ 420,00' }
  ],
  debitsTotal: 'R$ 1.571,67',
  balance: 'R$ 4.810,73',
  contestedBalance: 'R$ 5.230,73'
}

// Justiça × Valinor. Só fatos gerais; sem estatística que a página não cite.
const COMPARISON = [
  {
    topic: 'Até uma proposta',
    court: 'A audiência de conciliação do Juizado pode levar meses para acontecer.',
    valinor: 'A proposta sai minutos depois das provas. O caso fecha em dias.'
  },
  {
    topic: 'Custo',
    court: 'No Juizado, sem custas no primeiro grau; quem contrata advogado paga honorários, e o recurso exige preparo (Lei 9.099/95, art. 54). Na Justiça comum, há custas desde o início.',
    valinor: 'Sem custas judiciais, sem advogado obrigatório e sem deslocamento.'
  },
  {
    topic: 'Presença',
    court: 'Audiência marcada pelo cartório, em horário comercial.',
    valinor: 'Online, cada parte no seu tempo, dentro dos prazos do caso.'
  },
  {
    topic: 'Organização',
    court: 'Cada parte junta o que tem, quando pode.',
    valinor: 'Roteiro do que anexar, contraditório documento a documento e conta linha a linha.'
  },
  {
    topic: 'Sem acordo',
    court: 'Sem acordo na conciliação, o processo segue para instrução e sentença.',
    valinor: 'Auto de encerramento pronto para anexar à ação, com provas, versões e cálculo.'
  }
]

const HOW_STEPS = [
  {
    title: 'Locador e locatário aderem',
    text: 'Participar não obriga ninguém a aceitar a proposta. As regras são as mesmas para os dois.',
    time: '~10 min por parte'
  },
  {
    title: 'Provas com contraditório',
    text: 'Contrato, vistorias de entrada e saída, extrato da caução e comprovantes. Cada documento é visto e respondido pela outra parte.',
    time: '1 a 3 dias'
  },
  {
    title: 'Proposta de acerto',
    text: 'A IA identifica cada lançamento e cita o documento; a conta é feita por um módulo determinístico. Cada parte aceita, recusa ou contesta a linha.',
    time: 'minutos para a proposta'
  },
  {
    title: 'Sem acordo, sugestão ou abstenção',
    text: 'A IA pode sugerir uma solução fundamentada, que não obriga ninguém, ou se abster quando falta prova.',
    time: 'até 2 dias'
  },
  {
    title: 'Auto que encerra',
    text: 'Termo de acordo, se as duas partes aceitarem a mesma versão. Sem acordo, o auto vai pronto para a Justiça.',
    time: 'na hora'
  }
]

// O que o auto leva para a Justiça quando não há acordo (seções do documento).
const RECORD_CONTENTS = [
  'Qualificação das partes e objeto da disputa',
  'Todos os documentos, com registro de integridade (hash)',
  'As respostas de cada parte a cada documento',
  'As tentativas de acordo e as propostas recusadas',
  'A conta linha a linha, com fonte e fórmula de cada valor',
  'O que ficou pendente ou contestado, e por quê'
]

const LEGAL_POINTS = [
  {
    icon: Handshake,
    title: 'Acordo é transação',
    text: 'Aceita a mesma versão pelas duas partes, vale como transação (CC, art. 840) e pode ser homologada pelo juiz (CPC, art. 725, VIII).'
  },
  {
    icon: Scale,
    title: 'Sugestão não obriga',
    text: 'Sem acordo, a sugestão da IA é só uma referência fundamentada. Este procedimento não oferece arbitragem nem impede ninguém de ir à Justiça.'
  },
  {
    icon: FileText,
    title: 'Lei do Inquilinato',
    text: 'Caução e rendimentos (art. 38), multa proporcional (art. 4º) e deveres de locador e locatário (arts. 22 e 23) orientam cada linha.'
  },
  {
    icon: FileCheck2,
    title: 'Pronto para o Juizado',
    text: 'Causas até 40 salários mínimos podem ir ao Juizado Especial, e até 20 sem advogado (Lei 9.099/95, arts. 3º e 9º). O auto entra como prova.'
  }
]

const SCOPE_CATEGORIES = [
  'Devolução da caução em dinheiro e rendimentos',
  'Reparos: vistoria de entrada × vistoria de saída',
  'Multa proporcional por saída antecipada',
  'Aluguel, condomínio e contas finais',
  'IPTU e encargos conforme o contrato'
]

const SCOPE_EXCLUDED = [
  'Despejo, posse ou cobrança forçada',
  'Tutela de urgência',
  'Locação comercial ou por temporada',
  'Litígio com imobiliária, fiador ou seguradora',
  'Dano moral',
  'Questão que dependa de perícia'
]

const PRINCIPLES = [
  { title: 'Acordo antes de tudo', text: 'Só vale se os dois aceitarem a mesma versão.' },
  { title: 'Conta à vista', text: 'Cada valor com documento e fórmula.' },
  { title: 'Ninguém é obrigado', text: 'Sem arbitragem; a Justiça segue aberta.' },
  { title: 'Abstenção na dúvida', text: 'Sem prova, o saldo fica em aberto.' }
]

const HERO_FACTS = [
  { value: 'Dias', label: 'em vez de meses até uma proposta' },
  { value: '0', label: 'audiências e deslocamentos' },
  { value: '2', label: 'aceites para virar acordo' },
  { value: '1', label: 'auto pronto para a Justiça, se não houver acordo' }
]

export default function Landing({ onStart }) {
  const mailHref = `mailto:${PILOT_EMAIL}?subject=${encodeURIComponent('Acerto de locação na Valinor')}`

  return (
    <div className="landing">
      <Hero onStart={onStart} />
      <Comparison />
      <ExampleCalc />
      <HowItWorks />
      <CourtReady />
      <LegalSecurity />
      <ScopeCompare />
      <Principles />
      <ClosingBand mailHref={mailHref} onStart={onStart} />
    </div>
  )
}

function Hero({ onStart }) {
  return (
    <section className="intro" aria-labelledby="landing-title">
      <div className="intro-copy">
        <span className="eyebrow">Acerto de saída de locação residencial</span>
        <h1 id="landing-title">Caução, reparos e contas finais acertados <em>em dias</em>, sem processo</h1>
        <p>
          Locador e locatário apresentam provas pelas mesmas regras e recebem a mesma conta,
          linha a linha. Se não houver acordo, cada um sai com um auto pronto para a Justiça.
        </p>
        <div className="intro-actions">
          <button type="button" className="button gold" onClick={onStart}>
            Abrir um acerto <ArrowRight size={17} />
          </button>
          <a className="button ghost-light" href="#comparacao">
            Comparar com a Justiça
          </a>
        </div>
      </div>
      <aside className="intro-art" aria-hidden="true"><HeroArt /></aside>
      <dl className="intro-facts">
        {HERO_FACTS.map((fact) => (
          <div key={fact.label}>
            <dt>{fact.value}</dt>
            <dd>{fact.label}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}

function Comparison() {
  return (
    <section className="lp-section" id="comparacao" aria-labelledby="compare-title">
      <div className="value-heading">
        <span className="section-label">Mais rápido e mais barato</span>
        <h2 id="compare-title">O mesmo acerto, pela Justiça ou pela Valinor.</h2>
      </div>
      <div className="compare-table" role="table" aria-label="Justiça comparada à Valinor">
        <div className="compare-row compare-head" role="row">
          <span role="columnheader" />
          <span role="columnheader">Pela Justiça</span>
          <span role="columnheader">Pela Valinor</span>
        </div>
        {COMPARISON.map((row) => (
          <div className="compare-row" role="row" key={row.topic}>
            <strong role="rowheader">{row.topic}</strong>
            <span role="cell">{row.court}</span>
            <span role="cell" className="compare-valinor">{row.valinor}</span>
          </div>
        ))}
      </div>
      <p className="how-caption">
        Preço do procedimento por caso: {PRICE_PER_CASE || 'sob consulta durante o piloto'}.
      </p>
    </section>
  )
}

function ExampleCalc() {
  const e = EXAMPLE
  return (
    <section className="lp-section" id="exemplo" aria-labelledby="example-title">
      <div className="value-heading">
        <span className="section-label">A conta à vista</span>
        <h2 id="example-title">Um acerto de saída, com cada número no lugar.</h2>
      </div>
      <article className="calc-card">
        <header className="calc-banner">
          <span className="calc-badge">Exemplo fictício</span>
          <span>Locação inventada para mostrar o formato. Não é um caso real.</span>
        </header>
        <div className="calc-grid">
          <section className="calc-col" aria-labelledby="calc-credits">
            <h3 id="calc-credits">A favor do locatário</h3>
            <ul className="fee-list">
              {e.credits.map((item) => (
                <li key={item.name}>
                  <span><strong>{item.name}</strong><small>{item.reason}</small></span>
                  <b>{item.value}</b>
                </li>
              ))}
            </ul>
            <p className="calc-sum"><span>Créditos</span><b>{e.creditsTotal}</b></p>
          </section>

          <section className="calc-col" aria-labelledby="calc-debits">
            <h3 id="calc-debits">A favor do locador</h3>
            <ul className="fee-list">
              {e.debits.map((item) => (
                <li key={item.name}>
                  <span><strong>{item.name}</strong><small>{item.reason}</small></span>
                  <b>{item.value}</b>
                </li>
              ))}
            </ul>
            <p className="calc-sum"><span>Débitos</span><b>{e.debitsTotal}</b></p>
          </section>

          <section className="calc-col calc-proposal" aria-labelledby="calc-proposal">
            <h3 id="calc-proposal">Proposta de acerto</h3>
            <p className="proposal-total"><span>O locador devolve</span><b>{e.balance}</b></p>
            <p className="calc-note">
              Com compensação expressamente acordada no contrato. Se o locatário mostrar que o
              defeito da porta já constava da vistoria de entrada, o reparo sai da conta e o saldo
              vira {e.contestedBalance}; enquanto faltar prova, ele fica em aberto.
            </p>
          </section>
        </div>
        <footer className="calc-foot">
          Em um caso real, cada linha aponta para o trecho do documento de origem e para a fórmula
          usada. Quem discordar contesta a linha; sem acordo, a conta e as versões vão no auto.
        </footer>
      </article>
    </section>
  )
}

function HowItWorks() {
  return (
    <section className="lp-section" id="como" aria-labelledby="how-title">
      <div className="value-heading">
        <span className="section-label">Coordenação estruturada</span>
        <h2 id="how-title">Cinco etapas, as mesmas regras para os dois lados.</h2>
      </div>
      <ol className="how-steps">
        {HOW_STEPS.map((step, index) => (
          <li key={step.title}>
            <span className="how-number">{index + 1}</span>
            <strong>{step.title}</strong>
            <p>{step.text}</p>
            <span className="how-time">{step.time}</span>
          </li>
        ))}
      </ol>
      <p className="how-caption">
        Tempos estimados, sem contar os prazos que as partes definem no caso.
      </p>
    </section>
  )
}

function CourtReady() {
  return (
    <section className="lp-section" id="justica" aria-labelledby="court-title">
      <div className="value-heading">
        <span className="section-label">Se não houver acordo</span>
        <h2 id="court-title">Ninguém começa do zero na Justiça.</h2>
      </div>
      <div className="path-grid">
        <article className="path-card">
          <span className="path-icon"><Handshake size={22} /></span>
          <h3>Com acordo, termo de acordo</h3>
          <p>
            Quando locador e locatário aceitam a mesma versão, o auto vira termo de acordo, com a
            conta e as provas anexas. Ele vale como transação e pode ser homologado pelo juiz.
          </p>
          <p>A Valinor não movimenta dinheiro: o pagamento segue o que as partes aceitaram.</p>
        </article>
        <article className="path-card">
          <span className="path-icon"><FileText size={22} /></span>
          <h3>Sem acordo, auto para a ação</h3>
          <ul className="record-list">
            {RECORD_CONTENTS.map((item) => (
              <li key={item}><Check size={16} aria-hidden="true" />{item}</li>
            ))}
          </ul>
        </article>
      </div>
    </section>
  )
}

function LegalSecurity() {
  return (
    <section className="lp-section" id="seguranca" aria-labelledby="legal-title">
      <div className="value-heading">
        <span className="section-label">Segurança jurídica</span>
        <h2 id="legal-title">Cada resultado tem base legal e efeito conhecido.</h2>
      </div>
      <ul className="legal-grid">
        {LEGAL_POINTS.map(({ icon: Icon, title, text }) => (
          <li key={title}>
            <span className="path-icon"><Icon size={20} /></span>
            <strong>{title}</strong>
            <p>{text}</p>
          </li>
        ))}
      </ul>
    </section>
  )
}

function ScopeCompare() {
  return (
    <section className="lp-section" id="escopo" aria-labelledby="scope-title">
      <div className="value-heading">
        <span className="section-label">Escopo</span>
        <h2 id="scope-title">Quando não há base segura, o sistema não decide.</h2>
        <p>
          Matéria fora do escopo encerra sem decisão de mérito, e o conflito segue pela via que as
          partes escolherem.
        </p>
      </div>
      <div className="scope-compare">
        <div className="scope-col scope-in">
          <h3>
            <span className="scope-icon" aria-hidden="true"><Check size={20} /></span>
            <span>O que a Valinor trata</span>
            <span className="scope-meta">{SCOPE_CATEGORIES.length} temas</span>
          </h3>
          <p className="scope-lead">Encerramento de locação residencial, entre locador e locatário, depois da entrega das chaves.</p>
          <ul>
            {SCOPE_CATEGORIES.map((item) => (
              <li key={item}><Check size={16} aria-hidden="true" />{item}</li>
            ))}
          </ul>
        </div>
        <div className="scope-col scope-out">
          <h3>
            <span className="scope-icon" aria-hidden="true"><X size={20} /></span>
            <span>O que fica de fora</span>
            <span className="scope-meta">{SCOPE_EXCLUDED.length} exclusões</span>
          </h3>
          <p className="scope-lead">Aqui o sistema se abstém e diz por quê, em vez de arriscar um palpite.</p>
          <ul>
            {SCOPE_EXCLUDED.map((item) => (
              <li key={item}><X size={16} aria-hidden="true" />{item}</li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  )
}

function Principles() {
  return (
    <section className="lp-section" id="principios" aria-labelledby="principles-title">
      <div className="value-heading">
        <span className="section-label">Princípios</span>
        <h2 id="principles-title">Quatro regras que não mudam.</h2>
      </div>
      <ul className="principles">
        {PRINCIPLES.map((item, index) => (
          <li key={item.title}>
            <span className="how-number">{index + 1}</span>
            <strong>{item.title}</strong>
            <span>{item.text}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}

function ClosingBand({ mailHref, onStart }) {
  return (
    <section className="closing-band" id="comecar" aria-labelledby="closing-title">
      <div>
        <h2 id="closing-title">Tem um acerto de saída para resolver?</h2>
        <p>
          Abra o caso e convide a outra parte. Vocês veem a mesma conta antes de decidir, e ninguém
          é obrigado a aceitar.
        </p>
      </div>
      <div className="pilot-actions">
        <button type="button" className="button gold" onClick={onStart}>
          <ArrowRight size={17} /> Abrir um acerto
        </button>
        <a className="pilot-mail" href={mailHref}>
          <Mail size={15} /> Dúvidas? Escreva para {PILOT_EMAIL}
        </a>
      </div>
    </section>
  )
}
