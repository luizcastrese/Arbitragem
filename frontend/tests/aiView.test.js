import test from 'node:test'
import assert from 'node:assert/strict'
import { costQualityPoints, paretoFront, parseNumber, usd } from '../src/aiView.js'

test('sem benchmark próprio ou sem preço, o modelo não entra no gráfico', () => {
  const measured = { id: 'a/um', expected_cost_usd: 0.01, own_benchmark: { n: 40, correct: 38, interval: [0.83, 0.99] } }
  const points = costQualityPoints([measured, { ...measured, id: 'b/dois', expected_cost_usd: null }, { ...measured, id: 'c/tres', own_benchmark: null }])
  assert.deepEqual(points.map((p) => p.id), ['a/um'])
})

test('fronteira tira quem é mais caro e não é melhor', () => {
  const front = paretoFront([
    { id: 'caro', cost: 3, quality: 0.9 }, { id: 'barato', cost: 1, quality: 0.8 },
    { id: 'pior', cost: 2, quality: 0.7 }, { id: 'topo', cost: 4, quality: 0.95 }
  ])
  assert.deepEqual(front.map((p) => p.id), ['barato', 'caro', 'topo'])
})

test('dado ausente não vira zero e vírgula é aceita', () => {
  assert.equal(usd(null), 'sem dado')
  assert.equal(usd(0), 'US$ 0,00')
  assert.equal(parseNumber('1,5'), 1.5)
  assert.equal(parseNumber(''), null)
  assert.ok(Number.isNaN(parseNumber('abc')))
})
