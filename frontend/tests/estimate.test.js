import test from 'node:test'
import assert from 'node:assert/strict'
import { EMPTY_ESTIMATE, estimate, estimateHeadline, parseCents } from '../src/estimate.js'

const plain = (text) => text.replace(/\u00a0/g, ' ')
const make = (values) => estimate({ ...EMPTY_ESTIMATE, ...values })

test('lê valores como as pessoas digitam no Brasil', () => {
  assert.equal(parseCents('6.000,00'), 600000)
  assert.equal(parseCents('6.000'), 600000)
  assert.equal(parseCents('R$ 6000,5'), 600050)
  assert.equal(parseCents('6000.50'), 600050)
  assert.equal(parseCents(''), 0)
  assert.equal(parseCents('abc'), null)
  assert.equal(parseCents('-10'), null)
})

test('refaz o exemplo da página: 13 dias, condomínio e reparo contestado', () => {
  const result = make({ deposit: '6.000', rent: '2.000', rentDays: '13', bills: '285', repairs: '420' })
  assert.equal(result.without, 600000 - 86667 - 28500)
  assert.equal(result.withRepairs, result.without - 42000)
  assert.equal(plain(estimateHeadline(result, 'tenant')), 'Entre R$ 4.428,33 e R$ 4.848,33 a receber')
  assert.equal(plain(estimateHeadline(result, 'landlord')), 'Entre R$ 4.428,33 e R$ 4.848,33 a devolver')
})

test('multa é proporcional aos meses que faltavam e nunca cobrada por palpite', () => {
  assert.equal(make({ deposit: '3000', early: true, penalty: '6000', termMonths: '30', missingMonths: '10' }).without, 100000)
  assert.deepEqual(make({ deposit: '3000', early: true, penalty: '6000' }).errors, ['penaltyMonths'])
  assert.deepEqual(make({ early: true, penalty: '6000', termMonths: '12', missingMonths: '20' }).errors, ['penaltyMonths'])
})

test('saldo que muda de lado conforme os reparos aparece com os dois lados', () => {
  const result = make({ deposit: '1000', repairs: '1500' })
  assert.equal(plain(estimateHeadline(result, 'tenant')), 'De R$ 500,00 a pagar a R$ 1.000,00 a receber')
  assert.equal(plain(estimateHeadline(result, 'landlord')), 'De R$ 500,00 a receber a R$ 1.000,00 a devolver')
})

test('sem dados não inventa resultado', () => {
  assert.equal(make({}).ready, false)
  assert.equal(estimateHeadline(make({}), 'tenant'), null)
  assert.deepEqual(make({ rentDays: '10' }).errors, ['rentMissing'])
  assert.equal(estimateHeadline(make({ deposit: '500', bills: '500' }), 'tenant'), 'Ninguém deve nada')
})
