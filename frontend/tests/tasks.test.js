import test from 'node:test'
import assert from 'node:assert/strict'
import { currentTask, settlement } from '../src/tasks.js'
import { suggestItem } from '../src/suggest.js'

const checklist = (linked = []) => ['contrato', 'chaves', 'vistoria_entrada', 'vistoria_saida', 'caucao', 'fotos']
  .map((key) => ({ key, label: key, purpose: '', status: linked.includes(key) ? 'apresentado' : 'faltante' }))
const base = {
  status: 'draft', claimant: 'Maria', respondent: 'João', documents: [], invitations: [],
  participants: [{ role: 'claimant' }], consent: { claimant: { accepted: true } }, submission: {}
}
const key = (extra, view = { checklist: checklist() }, me = 'claimant', skipped = []) => (
  currentTask({ ...base, ...extra }, view, me, skipped).key
)
const invited = { invitations: [{ role: 'respondent', status: 'pending' }] }
const doc = { counterparty: 'respondent', acknowledged_at: null, response_status: 'pending' }
const all = { checklist: checklist(['contrato', 'chaves', 'vistoria_entrada', 'vistoria_saida', 'caucao']) }

test('uma tarefa por vez, na ordem do acerto', () => {
  assert.equal(key({ consent: {} }), 'aderir')
  assert.equal(key({}), 'convidar')
  assert.equal(key({}, undefined, 'claimant', ['convidar']), 'enviar')
  assert.equal(key(invited), 'enviar')
  assert.equal(key({ ...invited, documents: [doc] }, all), 'concluir')
  assert.equal(key({ ...invited, documents: [doc], submission: { claimant: { ready: true } } }, all), 'esperar')
})

test('pular um documento passa ao seguinte sem marcar nada no caso', () => {
  const task = currentTask({ ...base, ...invited }, { checklist: checklist() }, 'claimant', ['contrato'])
  assert.equal(task.item.key, 'chaves')
})

test('o extrato da caução é pedido antes de encerrar o envio', () => {
  const view = { checklist: [...all.checklist, { key: 'extrato_caucao', label: 'Extrato', status: 'faltante' }] }
  const task = currentTask({ ...base, ...invited, documents: [doc] }, view, 'claimant', [])
  assert.equal(task.item.key, 'extrato_caucao')
  assert.equal(key({ ...invited, documents: [doc] }, view, 'claimant', ['extrato_caucao']), 'concluir')
})

test('sem nenhum documento não se oferece encerrar o envio', () => {
  const skipped = ['contrato', 'chaves', 'vistoria_entrada', 'vistoria_saida', 'caucao']
  assert.equal(key(invited, undefined, 'claimant', skipped), 'enviar')
})

test('convite adiado volta quando só falta a outra pessoa', () => {
  assert.equal(key({ documents: [doc], submission: { claimant: { ready: true } } }, all, 'claimant', ['convidar']), 'convidar')
})

test('documento da outra parte vem antes de enviar os meus', () => {
  const extra = { participants: [{ role: 'claimant' }, { role: 'respondent' }], consent: { claimant: { accepted: true }, respondent: { accepted: true } } }
  assert.equal(key({ ...extra, documents: [doc] }, undefined, 'respondent'), 'responder')
})

test('proposta: responder, esperar e fechar', () => {
  const round = { possible_terms: ['x'], agreement: { responses: {} }, party_positions: {} }
  assert.equal(key({ status: 'conciliation', conciliation_rounds: [round] }), 'proposta')
  const mine = { ...round, agreement: { responses: { claimant: { accepted: true } } } }
  assert.equal(key({ status: 'conciliation', conciliation_rounds: [mine] }), 'esperar')
  assert.equal(key({ status: 'conciliation', conciliation_rounds: [mine] }, undefined, 'respondent'), 'proposta')
  const refused = {
    ...round, agreement: { responses: { claimant: { accepted: true }, respondent: { accepted: false } } },
    party_positions: { respondent: { text: 'não' } }
  }
  assert.equal(key({ status: 'conciliation', conciliation_rounds: [refused] }), 'posicao')
  assert.equal(key({ status: 'conciliation', conciliation_rounds: [refused] }, undefined, 'respondent'), 'esperar')
  // A outra pessoa recusou antes de eu responder: o cartão precisa dizer isso.
  const declinedFirst = { ...round, agreement: { responses: { respondent: { accepted: false } } } }
  assert.equal(key({ status: 'conciliation', conciliation_rounds: [declinedFirst] }), 'proposta')
  assert.match(currentTask({ ...base, status: 'conciliation', conciliation_rounds: [declinedFirst] }, { checklist: checklist() }, 'claimant', []).title, /recusou/)
  // Resposta por escrito, sem aceitar nem recusar: quem escreveu espera, e quem
  // já tinha aceitado precisa se posicionar.
  const wrote = { ...round, agreement: { responses: { claimant: { accepted: true } } }, party_positions: { respondent: { text: 'e a pintura?' } } }
  assert.equal(key({ status: 'conciliation', conciliation_rounds: [wrote] }, undefined, 'respondent'), 'esperar')
  assert.equal(key({ status: 'conciliation', conciliation_rounds: [wrote] }), 'posicao')
  const done = { ...round, agreement: { complete: true } }
  assert.equal(key({ status: 'agreement', conciliation_rounds: [done] }), 'acordo')
  assert.equal(key({ status: 'conciliation', conciliation_rounds: [{ ...round, possible_terms: [] }] }), 'posicao')
})

test('aceite de proposta final superada não conta', () => {
  const extra = (hash) => ({
    status: 'attested', decision_record: { outcome: { kind: 'decision' } }, attestation: { attestation_hash: 'b' },
    decision_acceptances: [{ party: 'claimant', attestation_hash: hash }]
  })
  assert.equal(key(extra('a')), 'final')
  assert.equal(key(extra('b')), 'esperar')
})

test('processamento e encerramento não pedem ação de ninguém', () => {
  assert.equal(currentTask({ ...base, status: 'locking' }, null, 'claimant').who, 'valinor')
  assert.equal(key({ status: 'withdrawn' }), 'encerrado')
  assert.equal(currentTask(base, null, null), null)
})

test('quem paga a quem vem da memória ou da revisão aceita', () => {
  const memory = (scenarios) => ({ locked_manifest: { rental_memory: { scenarios } } })
  assert.deepEqual(settlement(memory([{ net: 5000, tenant: 'claimant' }])), { cents: 5000, payer: 'respondent', payee: 'claimant' })
  assert.deepEqual(settlement(memory([{ net: -5000, tenant: 'claimant' }])), { cents: 5000, payer: 'claimant', payee: 'respondent' })
  assert.deepEqual(settlement(memory([{ net: 5000, tenant: 'claimant' }]), { rental_revision: { revised_net: 7000, tenant: 'claimant' } }).cents, 7000)
  assert.equal(settlement(memory([{ net: null, tenant: 'claimant' }])), null)
  assert.equal(settlement(memory([{ net: 1, tenant: 'claimant' }, { net: 2, tenant: 'claimant' }])), null)
})

test('nome do arquivo só sugere o item', () => {
  assert.equal(suggestItem('Laudo_Vistoria_Saída.pdf'), 'vistoria_saida')
  assert.equal(suggestItem('vistoria-entrada.pdf'), 'vistoria_entrada')
  assert.equal(suggestItem('Contrato de Locação.pdf'), 'contrato')
  assert.equal(suggestItem('termo entrega chaves.jpg'), 'chaves')
  assert.equal(suggestItem('IMG_2031.JPG'), 'fotos')
  assert.equal(suggestItem('scan0001.pdf'), '')
})

test('quem adere vê em que papel entra', () => {
  const task = currentTask({ ...base, consent: {}, pathway: { tenant_party: 'claimant' } }, { checklist: checklist() }, 'respondent', [])
  assert.match(task.text, /proprietário/)
})
