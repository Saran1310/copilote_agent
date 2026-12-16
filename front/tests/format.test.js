// Tests de mise en forme : npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { formatDate, formatDecimal, formatEuros, formatTaux, joursDepuis, estSansContenu } from '../src/format.js'

const n = (s) => s.replace(/[  ]/g, ' ')

test('montants : affichage seul, valeur reçue intacte', () => {
  assert.equal(n(formatEuros('7920.00')), '7 920,00 €')
  assert.equal(n(formatEuros('572.50')), '572,50 €')
  assert.equal(n(formatEuros('214350.00')), '214 350,00 €')
  assert.equal(n(formatEuros('31.49')), '31,49 €')
  assert.equal(n(formatEuros('-12.5')), '-12,50 €')
  assert.equal(n(formatEuros('1234567.005')), '1 234 567,005 €')
  assert.equal(formatEuros('abc'), 'abc')
  assert.equal(formatEuros(null), 'Non renseigné')
})

test('taux sans calcul flottant', () => {
  assert.equal(n(formatTaux('0.81')), '81 %')
  assert.equal(n(formatTaux('0.805')), '80,5 %')
  assert.equal(n(formatTaux('1.00')), '100 %')
  assert.equal(n(formatTaux('0')), '0 %')
})

test('décimales et dates', () => {
  assert.equal(formatDecimal('2.5'), '2,5')
  assert.equal(formatDate('2026-11-28'), '28/11/2026')
  assert.equal(formatDate(null), 'Non renseigné')
})

test('jours écoulés seulement à partir d\'une date valide', () => {
  assert.equal(joursDepuis('2026-11-24', new Date(2026, 11, 15)), 21)
  assert.equal(joursDepuis(null), null)
  assert.equal(joursDepuis('pas une date'), null)
})

test('texte sans contenu', () => {
  assert.equal(estSansContenu('…'), true)
  assert.equal(estSansContenu('Remplacement fenêtres'), false)
})
