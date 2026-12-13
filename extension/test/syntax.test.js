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
  assert.ok(!/\bapply\s*:/.test(fs.readFileSync(path.join(dir, 'lib.js'), 'utf8')));
  for (const s of ['run(true)', 'lastApply', 'Xem tự sửa', 'Ghi thay đổi']) assert.ok(!src.includes(s), s);
  assert.ok(!fs.readFileSync(path.join(dir, 'options.html'), 'utf8').includes('id="policy"'));
});

// Ghi vao CVAT chi co MOT duong: them track moi (PATCH ?action=create) tu nut "Them box vao CVAT". Khong sua / xoa box co san.
test('extension chi ghi vao CVAT bang lenh them track moi', () => {
  const read = (f) => fs.readFileSync(path.join(dir, f), 'utf8');
  const count = (src, s) => src.split(s).length - 1;
  for (const f of ['content.js', 'lib.js', 'background.js']) {
    const src = read(f);
    for (const s of ["method: 'DELETE'", "method: 'PUT'", 'action=update', 'action=delete', 'applyPlan', 'Ghi vào job']) assert.ok(!src.includes(s), f + ': ' + s);
  }
  assert.ok(!/patchJson|PATCH|csrf/i.test(read('background.js')));
  const lib = read('lib.js');
  assert.equal(count(lib, 'patchJson('), 1);                                   // chi writeTrack
  assert.ok(lib.includes("cvat.patchJson(`/api/jobs/${jobId}/annotations?action=create`, { tags: [], shapes: [], tracks: [track] })"));
  const content = read('content.js');
  assert.equal(count(content, "method: 'PATCH'"), 1);                         // chi makeCvat.patchJson
  assert.equal(count(content, 'L.writeTrack('), 1);                           // chi sau khi nguoi dung xac nhan
});
