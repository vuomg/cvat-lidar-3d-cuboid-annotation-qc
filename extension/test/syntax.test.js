// Moi file cua extension phai parse duoc: mot loi cu phap lam service worker khong nap, nut bam treo am tham.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const dir = path.join(__dirname, '..');
for (const f of fs.readdirSync(dir).filter((n) => n.endsWith('.js'))) {
  test('cu phap hop le: ' + f, () => {
    assert.doesNotThrow(() => new vm.Script(fs.readFileSync(path.join(dir, f), 'utf8'), { filename: f }));
  });
}

test('manifest.json hop le va tro toi file co that', () => {
  const m = JSON.parse(fs.readFileSync(path.join(dir, 'manifest.json'), 'utf8'));
  const files = [m.background.service_worker, m.options_page, ...m.content_scripts.flatMap((c) => c.js)];
  for (const f of files) assert.ok(fs.existsSync(path.join(dir, f)), f);
});

// Khai bao trung ten trong cung mot cap: ban sau de ban truoc ma khong bao loi (tung lam Truoc/Sau di sai thu tu).
test('content.js khong khai bao trung ham', () => {
  const src = fs.readFileSync(path.join(dir, 'content.js'), 'utf8');
  const names = [...src.matchAll(/^  (?:async )?function (\w+)/gm)].map((m) => m[1]);
  assert.deepEqual(names.filter((n, i) => names.indexOf(n) !== i), []);
});

// Panel chi danh dau va goi y: khong co che do tu sua box.
test('content.js khong co duong nao yeu cau server tu sua box', () => {
  const src = fs.readFileSync(path.join(dir, 'content.js'), 'utf8');
  assert.ok(src.includes('apply: false,'));
  for (const s of ['run(true)', 'lastApply', 'Xem tự sửa', 'Ghi thay đổi']) assert.ok(!src.includes(s), s);
  assert.ok(!fs.readFileSync(path.join(dir, 'options.html'), 'utf8').includes('id="policy"'));
});
