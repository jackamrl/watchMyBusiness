import test from 'node:test';
import assert from 'node:assert/strict';
import { politesse } from './politesse';

const dire = (q: string) => politesse(q, 'Chez Test', 'semaine 2026-W45');

test('salutations seules : on salue au lieu de résumer la semaine', () => {
  for (const q of ['hello', 'Coucou !', 'bonjour Watchy', 'slt', 'hey there', 'Hello hello']) {
    assert.match(dire(q) ?? '', /^Bonjour !/, q);
  }
  assert.match(dire('salut, ça va ?') ?? '', /Très bien/);
});

test('merci, ok, au revoir', () => {
  assert.match(dire('merci beaucoup !') ?? '', /^Avec plaisir/);
  assert.match(dire('ok') ?? '', /^Parfait/);
  assert.match(dire('bonne soirée') ?? '', /^Bonne soirée/);
  assert.match(dire('bye') ?? '', /^Bonne journée/);
});

test('qui es-tu ? → présentation', () => {
  assert.match(dire('qui es-tu ?') ?? '', /Je suis Watchy/);
  assert.match(dire('salut, tu sers à quoi ?') ?? '', /Je suis Watchy/);
});

test('salutation suivie d\'une vraie question : la question compte', () => {
  for (const q of ['bonjour, quel est mon problème ?', 'hello résume la semaine', 'merci, et le prix ?']) {
    assert.equal(dire(q), null, q);
  }
});
