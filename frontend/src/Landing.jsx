import { useMemo, useState } from 'react'
import Estimate from './Estimate.jsx'
import {
  ArrowRight,
  Building2,
  Check,
  FileText,
  Mail,
  Scale,
  X
} from 'lucide-react'
import { CONTACT_EMAIL } from './shared.js'
import './landing.css'

// ---------------------------------------------------------------------------
// Landing do acerto de saída de locação residencial (residential_rental_exit_v1).
//
// Regras de conteúdo desta página:
// - nenhum número do Judiciário sem fonte oficial, data, abrangência e método;
// - nenhuma métrica da Valinor que o piloto ainda não tenha observado;
// - o exemplo e a demonstração usam dados sintéticos, marcados como tal;
// - a estimativa do topo e o simulador só usam o que a própria pessoa digita.
// ---------------------------------------------------------------------------

// Preço do procedimento por caso. Com `null`, a página mostra "sob consulta"
// e o simulador pede o valor; use um número em reais (ex.: 149) para publicar.
const PRICE_PER_CASE = null

// Contato: VITE_PILOT_EMAIL, senão o e-mail de contato do site.
const PILOT_EMAIL = (import.meta.env.VITE_PILOT_EMAIL || '').trim() || CONTACT_EMAIL

const PROMISES = [
  'A outra pessoa vê os mesmos documentos e a mesma conta.',
  'Só vira acordo se os dois aceitarem.',
  'Sem audiência e sem advogado obrigatório.'
]

const SIDES = {
  landlord: [
    'Aluguel, contas e reparos calculados a partir dos documentos.',
    'Vistoria de saída comparada com a de entrada, item por item.',
    'Termo de acordo ou documento organizado, se precisar ir à Justiça.'
  ],
  tenant: [
    'Caução, rendimentos e cada desconto à vista, com o documento que o sustenta.',
    'Dá para discordar de um item sem travar o resto.',
    'Desgaste natural separado de dano.'
  ],
  common: [
    'As mesmas regras e o mesmo material para os dois lados.',
    'Ninguém é obrigado a aceitar a proposta nem a continuar.',
    'Tudo online, sem audiência e sem deslocamento.'
  ]
}

// Versão curta da comparação, sem citação de lei, para ler no celular. A
// tabela completa (Juizado, Justiça comum e Valinor) fica logo abaixo, recolhida.
const COMPARISON_SHORT = [
  ['Primeira proposta', 'Na audiência de conciliação, quando há pauta.', 'Assim que os documentos são travados.'],
  ['Custos', 'Custas (exceto no 1º grau do Juizado), honorários e deslocamento.', 'Preço do procedimento. Sem custas judiciais; advogado opcional.'],
  ['Onde acontece', 'Audiências em data marcada pelo juízo.', 'Online, cada parte no seu tempo.'],
  ['A conta', 'Cada parte apresenta a sua; a conferência vem na sentença.', 'Cada valor com documento, trecho e fórmula.'],
  ['Sem acordo', 'Sentença que obriga e pode ser executada.', 'Nada obriga ninguém. Cada parte leva o documento final à via que escolher.']
]

// Seção para imobiliárias: o que o piloto oferece a quem administra a
// carteira. Sem métrica nem promessa de resultado.
const AGENCY_POINTS = [
  'Locador e locatário conferem a mesma conta, com cada desconto da caução ligado ao documento.',
  'Checklist de saída padronizado: contrato, chaves, vistorias, boletos e orçamentos.',
  'Menos idas e vindas por mensagem para explicar cada desconto.',
  'Documento final com o histórico completo, com ou sem acordo.'
]

// Comparação qualitativa: só regras legais e características do procedimento.
const COMPARISON = [
  ['Tempo até a primeira proposta',
    'Depende da pauta da audiência de conciliação de cada juizado.',
    'Depende da pauta da audiência de conciliação ou mediação (CPC, art. 334), quando designada.',
    'Calculada quando o conjunto documental é travado. Antes, depende de as partes apresentarem e responderem os documentos.'],
  ['Tempo até a solução',
    'Sem acordo: instrução, sentença e, se houver, recurso à turma recursal.',
    'Sem acordo: instrução, sentença e recursos.',
    'Acordo, encerramento sem acordo ou opção pela Justiça a qualquer momento. Sem acordo, a disputa continua em aberto.'],
  ['Custas judiciais',
    'Sem custas no primeiro grau; o recurso exige preparo (Lei 9.099/95, arts. 54 e 55).',
    'Custas e despesas conforme o regimento de cada tribunal.',
    'Não há custas judiciais. Há o preço do procedimento.'],
  ['Honorários profissionais',
    'Advogado facultativo até 20 salários mínimos; obrigatório acima disso e no recurso (arts. 9º e 41, § 2º).',
    'Advogado obrigatório; pode haver honorários de sucumbência.',
    'Advogado não é obrigatório. Quem quiser participa assistido.'],
  ['Dinheiro parado',
    'A caução e os valores em disputa ficam parados enquanto o processo corre.',
    'A caução e os valores em disputa ficam parados enquanto o processo corre.',
    'Também ficam parados até o acordo. Veja o simulador com as suas premissas.'],
  ['Deslocamento e tempo das partes',
    'Audiências em data e hora marcadas pelo juízo, presenciais ou por vídeo.',
    'Audiências em data e hora marcadas pelo juízo, presenciais ou por vídeo.',
    'Online. Cada parte apresenta e responde no seu tempo, dentro dos prazos do caso.'],
  ['Organização dos documentos',
    'Cada parte junta o que tem; a organização depende de quem peticiona.',
    'Cada parte junta o que tem; a organização depende de quem peticiona.',
    'Checklist por item, com a finalidade de cada documento e a resposta da outra parte a cada um.'],
  ['Conferência dos cálculos',
    'Cada parte apresenta a sua conta; a conferência vem na sentença ou na liquidação.',
    'Cada parte apresenta a sua conta; a conferência vem na sentença ou na liquidação.',
    'Cada lançamento com fórmula, parâmetros e trecho citado, conferível por qualquer parte.'],
  ['Rastreabilidade',
    'Fundamentação na sentença.',
    'Fundamentação na sentença (CPC, art. 489).',
    'Cada valor ligado a documento, trecho, cláusula, norma e versão do método, com hash.'],
  ['Como contestar',
    'Contestação, audiência e recurso previstos em lei.',
    'Contestação, réplica e recursos previstos em lei.',
    'Por lançamento: quanto ao fato, à interpretação ou ao valor, com justificativa e documento.'],
  ['Sem acordo',
    'Sentença que obriga as partes e pode ser executada.',
    'Sentença que obriga as partes e pode ser executada.',
    'Nada obriga ninguém. Cada parte sai com o documento final e segue pela via que escolher.']
]

// Caso fictício. Aluguel de R$ 2.000,00; chaves devolvidas em 14/04/2025 e
// 13 dias devidos de abril sobre 30. 6.000,00 + 382,40 − 866,67 − 285,00 − 420,00 = 4.810,73.
const DEMO = [
  {
    id: 'L1', side: 'credit', name: 'Caução em dinheiro', value: 600000,
    formula: 'Depósito original', status: 'proven',
    docs: [
      { id: 'D1', name: 'Contrato de locação', page: 'p. 3, cláusula 5ª', quote: 'O LOCATÁRIO entrega, a título de caução, a quantia de R$ 6.000,00, depositada em caderneta de poupança.' },
      { id: 'D2', name: 'Comprovante de depósito', page: 'p. 1', quote: 'Depósito em poupança: R$ 6.000,00 em 10/01/2023.' }
    ],
    clause: 'Cláusula 5ª do contrato', norm: 'Lei 8.245/91, art. 38, § 2º',
    reasoning: 'Valor e data constam do contrato e do comprovante, sem divergência entre eles.'
  },
  {
    id: 'L2', side: 'credit', name: 'Rendimentos da caução', value: 38240,
    formula: 'Rendimentos acumulados até a devolução das chaves', status: 'proven',
    docs: [{ id: 'D3', name: 'Extrato da poupança', page: 'p. 2', quote: 'Rendimentos acumulados até 14/04/2025: R$ 382,40.' }],
    clause: 'Cláusula 5ª do contrato', norm: 'Lei 8.245/91, art. 38, § 2º',
    reasoning: 'Os rendimentos da poupança pertencem ao locatário. Sem extrato, o valor ficaria indeterminado, nunca zero.'
  },
  {
    id: 'L3', side: 'debit', name: 'Aluguel proporcional de abril', value: 86667,
    formula: 'R$ 2.000,00 × 13 ÷ 30 = R$ 866,666… → R$ 866,67 (meio para cima)', status: 'proven',
    docs: [
      { id: 'D4', name: 'Termo de entrega das chaves', page: 'p. 1', quote: 'Chaves recebidas pelo LOCADOR em 14/04/2025.' },
      { id: 'D1', name: 'Contrato de locação', page: 'p. 2, cláusula 3ª', quote: 'Fração de mês será cobrada proporcionalmente, à razão de 30 dias.' }
    ],
    clause: 'Cláusula 3ª do contrato', norm: 'Lei 8.245/91, art. 23, I',
    reasoning: 'De 1º a 13 de abril o imóvel esteve com o locatário: 13 dias devidos, divisor de 30 dias por cláusula expressa.'
  },
  {
    id: 'L4', side: 'debit', name: 'Condomínio de abril', value: 28500,
    formula: 'Cota ordinária da competência', status: 'proven',
    docs: [{ id: 'D5', name: 'Boleto do condomínio', page: 'p. 1', quote: 'Competência 04/2025 · cota ordinária · R$ 285,00.' }],
    clause: 'Cláusula 7ª do contrato', norm: 'Lei 8.245/91, art. 23, XII',
    reasoning: 'Despesa ordinária da competência, a cargo do locatário pelo contrato.'
  },
  {
    id: 'L5', side: 'debit', name: 'Reparo da porta do quarto', value: 42000, contestable: true,
    formula: 'Custo orçado, atribuído ao locatário', status: 'contested',
    docs: [
      { id: 'D6', name: 'Laudo de vistoria de entrada', page: 'p. 4, item 12', quote: 'Porta do quarto: em bom estado, sem avarias.' },
      { id: 'D7', name: 'Laudo de vistoria de saída', page: 'p. 5, item 12', quote: 'Porta do quarto: dobradiça solta e lasca de 10 cm na borda. Ver foto 12.' },
      { id: 'D7', name: 'Foto 12 do laudo de saída', page: 'anexo', quote: 'Descrição no laudo: lasca na borda inferior da porta. A Valinor não interpreta imagem sem descrição em texto.' },
      { id: 'D8', name: 'Orçamento do marceneiro', page: 'p. 1', quote: 'Troca de dobradiças e reparo da borda da porta: R$ 420,00.' }
    ],
    clause: 'Cláusula 9ª: devolver o imóvel no estado em que o recebeu, salvo deteriorações do uso normal',
    norm: 'Lei 8.245/91, art. 23, III',
    reasoning: 'A entrada não tem ressalva e a saída registra o dano. Atribuição ao locatário, com uma ressalva: orçamento prova o preço, não quem causou o dano.',
    contest: 'O locatário contesta: diz que a porta tinha dez anos de uso e que a lasca é desgaste natural.'
  }
]

const RECORD_CONTENTS = [
  'Partes, imóvel e objeto do acerto',
  'Cronologia do caso e todos os documentos, com identificador e hash',
  'Pontos incontroversos e pontos contestados, lançamento por lançamento',
  'Memória de cálculo com fórmulas, parâmetros e referências',
  'Histórico das manifestações de cada parte, com autor e data',
  'Resultado, pendências, limitações e natureza do documento',
  'Verificações de integridade: hashes, assinatura e trilha de auditoria'
]

const SIMPLE_STEPS = [
  ['Envie o que tiver', 'Contrato, vistorias e comprovantes, em PDF ou foto. A tela pede um por vez.'],
  ['Convide a outra pessoa', 'Mande o link pelo WhatsApp. Ela vê o que você enviou, responde e envia o que tem.'],
  ['Confiram e fechem', 'A Valinor faz a conta e mostra de onde saiu cada valor. Se os dois aceitarem, sai o termo de acordo em PDF.']
]

const STEPS = [
  ['Partes e imóvel', 'Locador e locatário aderem às mesmas regras.'],
  ['Contrato', 'Prazo, aluguel, caução, multa e encargos.'],
  ['Rescisão e chaves', 'Aviso de desocupação e entrega das chaves.'],
  ['Documentos', 'Checklist: vistorias, extratos, boletos, orçamentos.'],
  ['Manifestação', 'Cada parte lê e responde os documentos da outra.'],
  ['Cálculo', 'A IA lê e cita; um módulo determinístico calcula.'],
  ['Negociação', 'Concorde, conteste ou peça esclarecimento por lançamento.'],
  ['Documento final', 'Termo de acordo ou encerramento sem acordo.']
]

const TRACE_KINDS = [
  ['proven', 'Fato comprovado', 'Trecho literal de documento que as duas partes puderam ver e responder.'],
  ['alleged', 'Alegação', 'O que uma parte afirma, sem prova suficiente.'],
  ['inference', 'Leitura da IA', 'Parâmetro extraído pela IA e conferido contra o trecho citado.'],
  ['rule', 'Regra contratual', 'A cláusula aplicada.'],
  ['norm', 'Norma', 'O dispositivo legal de referência.'],
  ['result', 'Resultado determinístico', 'Fórmula aplicada em centavos, sempre igual para os mesmos dados.'],
  ['contested', 'Ponto contestado', 'Uma das partes discorda, e diz de quê.'],
  ['missing', 'Informação insuficiente', 'Falta prova ou dado: o valor fica em aberto, nunca vira zero.']
]

const GUARANTEES = [
  ['Participação voluntária', 'Ninguém é obrigado a entrar, a ficar nem a aceitar. A Justiça segue aberta a qualquer momento.'],
  ['Contraditório', 'Cada documento é visto e respondido pela outra parte antes de entrar no cálculo.'],
  ['Acordo só com dois aceites', 'Aceita a mesma versão pelas duas partes, vale como acordo e pode ser levada à homologação judicial, que depende do juiz.'],
  ['Sugestão que não obriga', 'Sem acordo, a sugestão da IA é só uma referência fundamentada. Não é sentença: este piloto não oferece arbitragem.'],
  ['Abstenção na dúvida', 'Sem prova suficiente ou com necessidade de perícia, o sistema não fecha o saldo e diz o que falta.'],
  ['Integridade e sigilo', 'Documentos travados e assinados, com trilha de auditoria. Só as partes veem o caso.']
]

const SCOPE_IN = [
  'Devolução da caução em dinheiro e rendimentos',
  'Reparos: vistoria de entrada × vistoria de saída',
  'Multa proporcional por saída antecipada',
  'Aluguel, condomínio e contas finais',
  'IPTU e encargos conforme o contrato'
]

const SCOPE_OUT = [
  'Despejo, posse ou cobrança forçada',
  'Tutela de urgência',
  'Locação comercial ou por temporada',
  'Litígio com imobiliária, fiador ou seguradora',
  'Dano moral',
  'Questão que dependa de perícia'
]

const FAQ = [
  ['A Valinor é arbitragem?', 'Não. Neste piloto não há árbitro nem sentença arbitral. A Valinor organiza as provas, calcula e propõe; quem decide aceitar são as partes.'],
  ['A proposta me obriga?', 'Não. Ela só vira acordo se locador e locatário aceitarem expressamente a mesma versão, depois do prazo de reflexão.'],
  ['Se eu concordar com um lançamento, aceitei o acordo?', 'Não. Concordar com um fato, com uma interpretação ou com um lançamento ajuda a reduzir a disputa, mas o aceite da proposta é um ato separado.'],
  ['E se não houver acordo?', 'O caso se encerra com um documento final que reúne documentos, pontos incontroversos e contestados, memória de cálculo e histórico. Ele pode ser usado como prova; a Valinor não garante o resultado de uma ação.'],
  ['A IA decide sozinha?', 'A IA lê os documentos e indica de onde tirou cada dado. As contas são feitas por um módulo determinístico, em centavos. Se falta prova, o saldo fica em aberto. Cada parte confere e contesta o que quiser.'],
  ['Rastreabilidade quer dizer que a conta está certa?', 'Não. Quer dizer que dá para conferir. Se o trecho citado não sustenta o valor, conteste o lançamento.'],
  ['Preciso de advogado?', 'Não é obrigatório. Quem quiser pode participar com advogado.'],
  ['Quem vê os meus documentos?', 'Só as partes do caso. Nada de um caso aparece em outro, e nenhuma demonstração pública usa documentos reais.'],
  ['A Valinor movimenta dinheiro?', 'Não. O pagamento segue o que as partes aceitarem, fora da plataforma.']
]

function brl(cents) {
  const sign = cents < 0 ? '−' : ''
  const abs = Math.abs(Math.round(cents))
  return sign + 'R$\u00a0' + Math.floor(abs / 100).toLocaleString('pt-BR') + ',' + String(abs % 100).padStart(2, '0')
}

export default function Landing({ onStart, onLead }) {
  const mailHref = `mailto:${PILOT_EMAIL}?subject=${encodeURIComponent('Acerto de locação na Valinor')}`
  const agencyMailHref = `mailto:${PILOT_EMAIL}?subject=${encodeURIComponent('Piloto da Valinor para imobiliárias')}`
  // Sem o formulário (onLead), o contato do piloto cai no e-mail.
  const openLead = onLead || (() => { window.location.href = agencyMailHref })
  return (
    <div className="landing">
      <Hero onStart={onStart} />
      <HowItWorks />
      <Demo />
      <BothSides />
      <Scope />
      <Costs />
      <ForAgencies onLead={openLead} mailHref={agencyMailHref} />
      <Faq />
      <Method />
      <ClosingBand mailHref={mailHref} onStart={onStart} onLead={openLead} />
    </div>
  )
}

function Hero({ onStart }) {
  return (
    <section className="intro" aria-labelledby="landing-title">
      <div className="intro-copy">
        <span className="eyebrow">Acerto de saída de imóvel residencial · piloto</span>
        <h1 id="landing-title">Saiu do imóvel? Descubra <em>quanto da caução volta</em>.</h1>
        <p>
          Faça a conta agora, sem cadastro. Depois, inquilino e proprietário conferem juntos,
          com os documentos, e fecham o acerto pelo celular.
        </p>
        <ul className="intro-promises">
          {PROMISES.map((item) => <li key={item}><Check size={17} aria-hidden="true" />{item}</li>)}
        </ul>
        <div className="intro-links">
          <a href="#demonstracao">Ver um exemplo de conta</a>
          <a href="#imobiliarias"><Building2 size={15} aria-hidden="true" /> É imobiliária?</a>
        </div>
      </div>
      <Estimate onStart={onStart} />
    </section>
  )
}

// Método, garantias e comparação com a Justiça: para quem quer conferir antes de
// confiar. Fica recolhido para não ficar no caminho de quem só quer resolver.
function Method() {
  return (
    <section className="lp-section" id="metodo" aria-labelledby="method-title">
      <SectionHead id="method-title" label="Para conferir antes de confiar" title="O método, os limites e as leis." />
      <div className="faq method">
        <details>
          <summary>Como a Valinor chega a cada valor</summary>
          <Traceability />
        </details>
        <details>
          <summary>O que o procedimento garante, e o que ele não faz</summary>
          <Guarantees />
        </details>
        <details>
          <summary>Valinor ou Justiça: o que muda</summary>
          <Comparison />
        </details>
      </div>
    </section>
  )
}

function SectionHead({ id, label, title, children }) {
  return (
    <div className="value-heading">
      <span className="section-label">{label}</span>
      <h2 id={id}>{title}</h2>
      {children && <p>{children}</p>}
    </div>
  )
}

function BothSides() {
  return (
    <section className="lp-section" id="vantagens" aria-labelledby="sides-title">
      <SectionHead id="sides-title" label="Para os dois lados" title="As mesmas regras, o mesmo material, a mesma conta.">
        A Valinor não representa nenhum dos lados.
      </SectionHead>
      <div className="sides">
        <article className="side">
          <h3>Para o proprietário</h3>
          <ul>{SIDES.landlord.map((item) => <li key={item}><Check size={16} aria-hidden="true" />{item}</li>)}</ul>
        </article>
        <article className="side">
          <h3>Para o inquilino</h3>
          <ul>{SIDES.tenant.map((item) => <li key={item}><Check size={16} aria-hidden="true" />{item}</li>)}</ul>
        </article>
      </div>
      <div className="side-common">
        <h3>Benefícios comuns</h3>
        <ul>{SIDES.common.map((item) => <li key={item}>{item}</li>)}</ul>
      </div>
    </section>
  )
}

function Comparison() {
  return (
    <div className="method-body" id="comparacao">
      <p className="method-lead">
        A Justiça decide e obriga; a Valinor não. Ela serve a quem quer chegar a um acordo mais cedo,
        com a conta à vista, sem abrir mão da Justiça.
      </p>
      <div className="compare-table" role="table" aria-label="Via judicial e Valinor">
        <div className="compare-row compare-head" role="row">
          <span role="columnheader">Ponto</span>
          <span role="columnheader">Via judicial</span>
          <span role="columnheader">Valinor (piloto)</span>
        </div>
        {COMPARISON_SHORT.map(([topic, court, valinor]) => (
          <div className="compare-row" role="row" key={topic}>
            <strong role="rowheader">{topic}</strong>
            <span role="cell" data-label="Via judicial">{court}</span>
            <span role="cell" data-label="Valinor" className="compare-valinor">{valinor}</span>
          </div>
        ))}
      </div>
      <p className="data-note-short">
        Sem tempos médios do Judiciário nem métricas da Valinor: não há recorte oficial confiável
        para fim de locação, e o piloto ainda não tem volume para medir.
      </p>
      <details className="lp-more">
        <summary>Ver a comparação detalhada (Juizado, Justiça comum e Valinor)</summary>
        <div className="compare-table compare-3" role="table" aria-label="Juizado Especial, Justiça comum e Valinor">
          <div className="compare-row compare-head" role="row">
            <span role="columnheader">Dimensão</span>
            <span role="columnheader">Juizado Especial Cível</span>
            <span role="columnheader">Justiça comum</span>
            <span role="columnheader">Valinor (piloto)</span>
          </div>
          {COMPARISON.map(([topic, jec, common, valinor]) => (
            <div className="compare-row" role="row" key={topic}>
              <strong role="rowheader">{topic}</strong>
              <span role="cell" data-label="Juizado Especial Cível">{jec}</span>
              <span role="cell" data-label="Justiça comum">{common}</span>
              <span role="cell" data-label="Valinor" className="compare-valinor">{valinor}</span>
            </div>
          ))}
        </div>
        <aside className="data-note">
          <strong>Sobre números</strong>
          <p>
            Esta página não traz tempos médios do Judiciário. Médias gerais não representam disputas
            de fim de locação, e ainda não há aqui um recorte oficial do CNJ com fonte, data,
            abrangência e metodologia. Também não publicamos métricas da Valinor: o piloto ainda não
            tem volume para isso. Quando houver, os números entram aqui com a referência.
          </p>
        </aside>
      </details>
      <details className="lp-more">
        <summary>Simular os custos com os seus números</summary>
        <Simulator />
      </details>
    </div>
  )
}

function ForAgencies({ onLead, mailHref }) {
  return (
    <section className="lp-section" id="imobiliarias" aria-labelledby="agency-title">
      <div className="agency-band">
        <div className="agency-copy">
          <span className="section-label">Para imobiliárias</span>
          <h2 id="agency-title">Leve o acerto de saída da sua carteira para um só lugar.</h2>
          <p>
            Estamos abrindo o piloto para imobiliárias que acompanham saídas de locação residencial.
            Conte quantos acertos você faz por mês e combinamos um teste com casos reais.
          </p>
          <ul className="record-list">
            {AGENCY_POINTS.map((item) => <li key={item}><Check size={16} aria-hidden="true" />{item}</li>)}
          </ul>
          <p className="agency-limits">
            Limites do piloto: quem aceita ou recusa são locador e locatário, nunca a imobiliária;
            disputas em que a própria imobiliária é parte ficam de fora; preço sob consulta.
          </p>
        </div>
        <div className="agency-actions">
          <button type="button" className="button gold" onClick={onLead}>
            <Building2 size={17} aria-hidden="true" /> Quero testar o piloto
          </button>
          <a className="pilot-mail" href={mailHref}><Mail size={15} aria-hidden="true" /> Prefiro escrever: {PILOT_EMAIL}</a>
        </div>
      </div>
    </section>
  )
}

function Field({ label, hint, value, onChange, suffix, step = '0.01' }) {
  return (
    <label className="sim-field">
      <span>{label}</span>
      <span className="sim-input">
        <input type="number" inputMode="decimal" min="0" step={step} value={value}
          onChange={(event) => onChange(event.target.value)} />
        {suffix && <small>{suffix}</small>}
      </span>
      {hint && <small>{hint}</small>}
    </label>
  )
}

function Simulator() {
  const [p, setP] = useState({
    value: '5000', rate: '1', courtMonths: '', valinorMonths: '',
    fees: '', courtCosts: '0', travel: '', hourValue: '', courtHours: '', valinorHours: '',
    price: PRICE_PER_CASE == null ? '' : String(PRICE_PER_CASE)
  })
  const set = (key) => (value) => setP((current) => ({ ...current, [key]: value }))
  const n = (key) => (p[key] === '' ? null : Number(p[key]))
  const result = useMemo(() => {
    const value = n('value')
    const rate = n('rate')
    const months = { court: n('courtMonths'), valinor: n('valinorMonths') }
    if ([value, rate, months.court, months.valinor].some((x) => x == null || Number.isNaN(x))) return null
    const opportunity = (m) => value * (Math.pow(1 + rate / 100, m) - 1)
    const hour = n('hourValue') || 0
    const court = {
      opportunity: opportunity(months.court),
      direct: (n('fees') || 0) + (n('courtCosts') || 0) + (n('travel') || 0),
      time: hour * (n('courtHours') || 0)
    }
    const valinor = {
      opportunity: opportunity(months.valinor),
      direct: n('price'),
      time: hour * (n('valinorHours') || 0)
    }
    court.total = court.opportunity + court.direct + court.time
    valinor.total = valinor.direct == null ? null : valinor.opportunity + valinor.direct + valinor.time
    return { court, valinor }
  }, [p])

  return (
    <div className="simulator" aria-labelledby="sim-title">
      <div className="sim-head">
        <h3 id="sim-title">Simulador com as suas premissas</h3>
        <p>Nenhum campo traz média oficial. Preencha com o que você sabe ou estima para o seu caso; a conta é só aritmética sobre o que você digitou.</p>
      </div>
      <div className="sim-grid">
        <fieldset>
          <legend>O seu caso</legend>
          <Field label="Valor em disputa" suffix="R$" value={p.value} onChange={set('value')} />
          <Field label="Rendimento que esse dinheiro teria" suffix="% ao mês" value={p.rate} onChange={set('rate')} hint="A sua taxa de oportunidade." />
          <Field label="Valor da sua hora" suffix="R$" value={p.hourValue} onChange={set('hourValue')} />
        </fieldset>
        <fieldset>
          <legend>Pela via judicial</legend>
          <Field label="Meses até receber" suffix="meses" step="1" value={p.courtMonths} onChange={set('courtMonths')} hint="A sua estimativa." />
          <Field label="Honorários" suffix="R$" value={p.fees} onChange={set('fees')} />
          <Field label="Custas" suffix="R$" value={p.courtCosts} onChange={set('courtCosts')} hint="Juizado, 1º grau: zero. Justiça comum: conforme o tribunal." />
          <Field label="Deslocamento e cópias" suffix="R$" value={p.travel} onChange={set('travel')} />
          <Field label="Horas suas no caso" suffix="h" step="1" value={p.courtHours} onChange={set('courtHours')} />
        </fieldset>
        <fieldset>
          <legend>Pela Valinor</legend>
          <Field label="Meses até o acordo" suffix="meses" step="1" value={p.valinorMonths} onChange={set('valinorMonths')} hint="A sua estimativa. Sem acordo, some o tempo da via judicial." />
          <Field label="Preço do procedimento" suffix="R$" value={p.price} onChange={set('price')}
            hint={PRICE_PER_CASE == null ? 'Preço do piloto sob consulta: informe o valor combinado.' : 'Preço publicado do piloto.'} />
          <Field label="Horas suas no caso" suffix="h" step="1" value={p.valinorHours} onChange={set('valinorHours')} />
        </fieldset>
      </div>
      <div className="sim-result" aria-live="polite">
        {!result ? <p>Preencha valor, taxa e os meses das duas vias para ver a estimativa.</p> : (
          <table>
            <thead><tr><th scope="col" /><th scope="col">Via judicial</th><th scope="col">Valinor</th></tr></thead>
            <tbody>
              <tr><th scope="row">Rendimento perdido do dinheiro parado</th><td>{brl(result.court.opportunity * 100)}</td><td>{brl(result.valinor.opportunity * 100)}</td></tr>
              <tr><th scope="row">Custos diretos</th><td>{brl(result.court.direct * 100)}</td><td>{result.valinor.direct == null ? 'Informe o preço' : brl(result.valinor.direct * 100)}</td></tr>
              <tr><th scope="row">Seu tempo</th><td>{brl(result.court.time * 100)}</td><td>{brl(result.valinor.time * 100)}</td></tr>
              <tr className="total"><th scope="row">Total estimado</th><td>{brl(result.court.total * 100)}</td><td>{result.valinor.total == null ? '—' : brl(result.valinor.total * 100)}</td></tr>
            </tbody>
          </table>
        )}
        <p className="sim-warning">Estimativa hipotética, feita só com as suas premissas. Não é promessa de economia nem de resultado: sem acordo, o caso pode ir à Justiça e somar os dois custos.</p>
      </div>
    </div>
  )
}

function HowItWorks() {
  return (
    <section className="lp-section" id="como" aria-labelledby="how-title">
      <SectionHead id="how-title" label="Como funciona" title="Três passos, no seu tempo." />
      <ol className="how-steps how-three">
        {SIMPLE_STEPS.map(([title, text], index) => (
          <li key={title}>
            <span className="how-number">{index + 1}</span>
            <strong>{title}</strong>
            <p>{text}</p>
          </li>
        ))}
      </ol>
      <details className="lp-more">
        <summary>Ver as oito etapas em detalhe</summary>
        <ol className="how-list">
          {STEPS.map(([title, text]) => <li key={title}><strong>{title}.</strong> {text}</li>)}
        </ol>
        <p className="how-caption">A Valinor não promete duração: depende de os dois enviarem e responderem.</p>
      </details>
    </section>
  )
}

function Demo() {
  const [selected, setSelected] = useState('L5')
  const [scenario, setScenario] = useState('A')
  const lines = DEMO.map((line) => (scenario === 'B' && line.contestable ? { ...line, excluded: true } : line))
  const total = lines.reduce((sum, line) => sum + (line.excluded ? 0 : line.side === 'credit' ? line.value : -line.value), 0)
  const line = lines.find((item) => item.id === selected)
  const row = (item) => (
    <li key={item.id}>
      <button type="button" className={`demo-row ${selected === item.id ? 'active' : ''} ${item.excluded ? 'excluded' : ''}`}
        aria-pressed={selected === item.id} onClick={() => setSelected(item.id)}>
        <span>{item.name}{item.status === 'contested' && <em className="demo-flag">contestado</em>}</span>
        <b>{item.excluded ? 'excluído' : (item.side === 'credit' ? '' : '−') + brl(item.value)}</b>
      </button>
    </li>
  )
  return (
    <section className="lp-section" id="demonstracao" aria-labelledby="demo-title">
      <SectionHead id="demo-title" label="Exemplo" title="Toque em um valor e veja de onde ele vem.">
        Caso fictício, com documentos sintéticos criados para esta página. Nenhum dado é de pessoa real.
      </SectionHead>
      <article className="demo">
        <header className="calc-banner">
          <span className="calc-badge">Dados sintéticos</span>
          <span>Aluguel de R$ 2.000,00 · chaves devolvidas em 14/04/2025 · caução em poupança</span>
        </header>
        <div className="demo-scenarios" role="radiogroup" aria-label="Cenário">
          {[['A', 'Cenário A', 'Dano imputável ao locatário'], ['B', 'Cenário B', 'Desgaste natural da porta']].map(([key, name, premise]) => (
            <button key={key} type="button" role="radio" aria-checked={scenario === key}
              className={scenario === key ? 'active' : ''} onClick={() => setScenario(key)}>
              <span>{name}</span><strong>{brl(key === 'A' ? 481073 : 523073)}</strong><small>{premise}</small>
            </button>
          ))}
          <p>Diferença entre os cenários: <strong>{brl(42000)}</strong>, exatamente o reparo contestado. Os cenários são alternativos: nunca se somam.</p>
        </div>
        <div className="demo-body">
          <div className="demo-ledger">
            <h3>Créditos do locatário</h3>
            <ul>{lines.filter((l) => l.side === 'credit').map(row)}</ul>
            <h3>Créditos do locador</h3>
            <ul>{lines.filter((l) => l.side === 'debit').map(row)}</ul>
            <p className="demo-total"><span>O locador devolve</span><b>{brl(total)}</b></p>
            <small>Compensação expressamente prevista no contrato. Proposta: só vale com o aceite das duas partes.</small>
          </div>
          {line && <div className="demo-detail" aria-live="polite">
            <span className="section-label">{line.id} · {line.side === 'credit' ? 'Crédito do locatário' : 'Crédito do locador'}</span>
            <h3>{line.name}</h3>
            <div className="trace-block tone-result">
              <span className="trace-kind">Resultado determinístico</span>
              <strong>{line.excluded ? 'Excluído neste cenário' : brl(line.value)}</strong>
              <code>{line.formula}</code>
            </div>
            <div className="trace-block tone-proven">
              <span className="trace-kind">Evidências citadas</span>
              {line.docs.map((doc, i) => (
                <blockquote key={i} className="trace-quote">
                  <q>{doc.quote}</q>
                  <footer>{doc.name} · {doc.id} · {doc.page}</footer>
                </blockquote>
              ))}
            </div>
            <div className="trace-block tone-rule"><span className="trace-kind">Regra contratual</span><p>{line.clause}</p></div>
            <div className="trace-block tone-norm"><span className="trace-kind">Norma de referência</span><p>{line.norm}</p></div>
            <div className="trace-block tone-inference"><span className="trace-kind">Raciocínio de atribuição</span><p>{line.reasoning}</p></div>
            {line.contest && <div className="trace-block tone-contested">
              <span className="trace-kind">Ponto contestado</span>
              <p>{line.contest}</p>
              <p>Impacto: se o reparo sair da conta, o locatário recebe {brl(42000)} a mais.</p>
              <button type="button" className="button secondary" onClick={() => setScenario(scenario === 'A' ? 'B' : 'A')}>
                {scenario === 'A' ? 'Ver o cenário sem o reparo' : 'Voltar ao cenário com o reparo'}
              </button>
            </div>}
          </div>}
        </div>
        <footer className="calc-foot">
          No caso real, cada trecho é um link para o documento admitido, com identificador e hash, e
          cada parte registra ali se concorda, contesta ou pede esclarecimento.
        </footer>
      </article>
    </section>
  )
}

function Traceability() {
  return (
    <div className="method-body" id="rastreabilidade">
      <p className="method-lead">
        Cada valor pode ser conferido no documento que lhe deu origem.
      </p>
      <div className="trace-two-ways">
        <article>
          <h3>Da conclusão para a evidência</h3>
          <p>Abra um lançamento e veja o documento, o trecho, a cláusula, a fórmula e o que cada parte disse.</p>
        </article>
        <article>
          <h3>Da evidência para as conclusões</h3>
          <p>Abra um documento e veja todos os lançamentos que dependem dele. Se um documento cai, você sabe o que muda.</p>
        </article>
      </div>
      <details className="lp-more">
        <summary>Como ler as marcações de cada valor</summary>
        <ul className="trace-kinds">
          {TRACE_KINDS.map(([tone, name, text]) => (
            <li key={tone}><span className={`evidence-tag tone-${tone}`}>{name}</span><span>{text}</span></li>
          ))}
        </ul>
      </details>
      <p className="trace-warning"><strong>Rastrear não garante que a conta está certa.</strong> Permite conferir: se o trecho citado não sustenta o valor, conteste. A Valinor mostra as fontes e os cálculos, não o raciocínio interno do modelo.</p>
    </div>
  )
}

function Guarantees() {
  return (
    <div className="method-body" id="garantias">
      <ul className="legal-grid legal-three">
        {GUARANTEES.map(([title, text]) => (
          <li key={title}><span className="path-icon"><Scale size={20} /></span><strong>{title}</strong><p>{text}</p></li>
        ))}
      </ul>
      <div className="path-grid">
        <article className="path-card">
          <span className="path-icon"><FileText size={22} /></span>
          <h3>O documento final</h3>
          <p>Com acordo, termo de acordo. Sem acordo, encerramento com tudo o que aconteceu, para quem quiser seguir à Justiça.</p>
          <details className="lp-more">
            <summary>O que o documento final reúne</summary>
            <ul className="record-list">{RECORD_CONTENTS.map((item) => <li key={item}><Check size={16} aria-hidden="true" />{item}</li>)}</ul>
          </details>
        </article>
        <article className="path-card">
          <span className="path-icon"><X size={22} /></span>
          <h3>O que a Valinor não faz</h3>
          <ul className="record-list">
            {['Não profere sentença nem sentença arbitral.', 'Não garante homologação nem o resultado de uma ação.',
              'Não retém, debita nem transfere dinheiro.', 'Não interpreta foto sem descrição em texto.',
              'Não representa nenhuma das partes.'].map((item) => <li key={item}><X size={16} aria-hidden="true" />{item}</li>)}
          </ul>
        </article>
      </div>
    </div>
  )
}

function Scope() {
  return (
    <section className="lp-section" id="escopo" aria-labelledby="scope-title">
      <SectionHead id="scope-title" label="O que entra" title="Saída de imóvel residencial, entre inquilino e proprietário.">
        Fora do escopo, o sistema se abstém e diz por quê, em vez de arriscar um palpite.
      </SectionHead>
      <div className="scope-compare">
        <div className="scope-col scope-in">
          <h3><span className="scope-icon" aria-hidden="true"><Check size={20} /></span><span>O que entra</span></h3>
          <ul>{SCOPE_IN.map((item) => <li key={item}><Check size={16} aria-hidden="true" />{item}</li>)}</ul>
        </div>
        <div className="scope-col scope-out">
          <h3><span className="scope-icon" aria-hidden="true"><X size={20} /></span><span>O que fica de fora</span></h3>
          <ul>{SCOPE_OUT.map((item) => <li key={item}><X size={16} aria-hidden="true" />{item}</li>)}</ul>
        </div>
      </div>
    </section>
  )
}

function Costs() {
  return (
    <section className="lp-section" id="custos" aria-labelledby="costs-title">
      <SectionHead id="costs-title" label="Quanto custa" title="Um preço por acerto, combinado antes de começar." />
      <div className="costs">
        <p className="costs-price"><span>Preço do procedimento</span><b>{PRICE_PER_CASE == null ? 'Sob consulta no piloto' : brl(PRICE_PER_CASE * 100)}</b></p>
        <ul className="record-list">
          {['Ambiente para as duas partes, do primeiro documento ao documento final.',
            'Leitura dos documentos, conta detalhada e proposta.',
            'Resposta item por item e histórico completo.',
            'Sem custas judiciais e sem advogado obrigatório.'].map((item) => <li key={item}><Check size={16} aria-hidden="true" />{item}</li>)}
        </ul>
        <p className="costs-note">No Juizado Especial, o primeiro grau não tem custas: ali, a diferença vem do tempo e do deslocamento. Use o simulador, no fim da página, com os seus números.</p>
      </div>
    </section>
  )
}

function Faq() {
  return (
    <section className="lp-section" id="perguntas" aria-labelledby="faq-title">
      <SectionHead id="faq-title" label="Perguntas" title="O que costumam perguntar antes de abrir um acerto." />
      <div className="faq">
        {FAQ.map(([question, answer]) => (
          <details key={question}>
            <summary>{question}</summary>
            <p>{answer}</p>
          </details>
        ))}
      </div>
    </section>
  )
}

function ClosingBand({ mailHref, onStart, onLead }) {
  return (
    <section className="closing-band" id="comecar" aria-labelledby="closing-title">
      <div>
        <h2 id="closing-title">Pronto para resolver com a outra pessoa?</h2>
        <p>Abra o acerto, mande o convite pelo WhatsApp e confiram a mesma conta. Ninguém é obrigado a aceitar.</p>
      </div>
      <div className="pilot-actions">
        <button type="button" className="button gold" onClick={onStart}>
          <ArrowRight size={17} /> Abrir um acerto
        </button>
        <button type="button" className="button ghost-light" onClick={onLead}>
          <Building2 size={17} aria-hidden="true" /> Sou imobiliária: testar o piloto
        </button>
        <a className="pilot-mail" href={mailHref}><Mail size={15} /> Dúvidas? Escreva para {PILOT_EMAIL}</a>
      </div>
    </section>
  )
}
