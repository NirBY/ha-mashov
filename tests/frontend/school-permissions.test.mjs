import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

test('school locks follow the selected hub in the menu and overview', () => {
  const classes = new Map();
  vm.runInNewContext(readFileSync(new URL('../../custom_components/mashov/schedule-editor.js', import.meta.url), 'utf8'), {
    HTMLElement: class {},
    customElements: {get: key => classes.get(key), define: (key, value) => classes.set(key, value)},
  });
  const editor = Object.create(classes.get('mashov-schedule-editor').prototype);
  const dataset = {key: 'weekly_plan', label: 'Weekly plan'};
  editor.payload = {ui: {school_blocked: 'Blocked by the school'}, entries: [
    {entry_id: 'a', school_blocked: ['weekly_plan'], enabled: ['weekly_plan']},
    {entry_id: 'b', enabled: ['weekly_plan']},
  ]};
  editor.entryId = 'a';
  assert.equal(editor.datasetLabel(dataset), 'Weekly plan — 🔒 Blocked by the school');
  assert.equal(editor.describe(dataset.key), '🔒 Blocked by the school');
  editor.entryId = 'b';
  assert.equal(editor.datasetLabel(dataset), 'Weekly plan');
});
