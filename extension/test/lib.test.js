// Chay: node --test extension/test
const test = require('node:test');
const assert = require('node:assert/strict');
const L = require('../lib.js');

test('parseJobUrl: trang job hop le', () => {
  assert.deepEqual(L.parseJobUrl('http://localhost:8080/tasks/38/jobs/38?frame=15'),
    { taskId: 38, jobId: 38, frame: 15, origin: 'http://localhost:8080' });
  assert.equal(L.parseJobUrl('https://cvat.edufun.ai/tasks/7/jobs/12/').jobId, 12);
  assert.equal(L.parseJobUrl('http://localhost:8080/tasks/38/jobs/38').frame, 0);
});

test('parseJobUrl: trang khac / URL hong -> null', () => {
  for (const u of ['http://localhost:8080/tasks', 'http://localhost:8080/tasks/38', 'http://localhost:8080/jobs/38',
    'http://127.0.0.1:8766/health', 'khong phai url', '']) assert.equal(L.parseJobUrl(u), null, u);
});

test('parseJobUrl: frame khong phai so -> 0', () => {
  assert.equal(L.parseJobUrl('http://x/tasks/1/jobs/2?frame=abc').frame, 0);
});

test('csrfFromCookie', () => {
  assert.equal(L.csrfFromCookie('a=1; csrftoken=abc%3D123; b=2'), 'abc=123');
  assert.equal(L.csrfFromCookie('sessionid=zzz'), '');
  assert.equal(L.csrfFromCookie(''), '');
  assert.equal(L.csrfFromCookie('xcsrftoken=nope'), '');
});

test('objectUrl: track va shape', () => {
  assert.equal(L.objectUrl('http://h', 3, 4, { kind: 'track', track_id: 41, frame: 15 }),
    'http://h/tasks/3/jobs/4?frame=15&serverID=41&type=track');
  assert.equal(L.objectUrl('http://h', 3, 4, { kind: 'shape', shape_id: 9, frame: 2 }),
    'http://h/tasks/3/jobs/4?frame=2&serverID=9&type=shape');
  assert.equal(L.objectUrl('http://h', 3, 4, { kind: 'shape', shape_id: null, frame: 2 }), 'http://h/tasks/3/jobs/4?frame=2');
});

test('planSteps: dung thu tu, bo qua buoc rong', () => {
  const full = { delete: { shapes: [{ id: 1 }], tracks: [], tags: [] }, update: { shapes: [], tracks: [{ id: 2 }], tags: [] },
    create: { shapes: [{}], tracks: [], tags: [] } };
  assert.deepEqual(L.planSteps(full).map((s) => s.action), ['delete', 'update', 'create']);
  const some = { delete: { shapes: [], tracks: [], tags: [] }, update: { shapes: [], tracks: [{ id: 2 }], tags: [] },
    create: { shapes: [], tracks: [], tags: [] } };
  assert.deepEqual(L.planSteps(some).map((s) => s.action), ['update']);
  assert.deepEqual(L.planSteps({}), []);
});

test('neededFrames: bo outside va lop khong phai cuboid', () => {
  const ann = { shapes: [{ type: 'cuboid', frame: 5 }, { type: 'rectangle', frame: 9 }, { type: 'cuboid', frame: 7, outside: true }],
    tracks: [{ shapes: [{ type: 'cuboid', frame: 1 }, { type: 'cuboid', frame: 2, outside: true }, { type: 'cuboid', frame: 5 }] }] };
  assert.deepEqual(L.neededFrames(ann), [1, 5]);
});

test('missingFrames', () => {
  assert.deepEqual(L.missingFrames({ 0: 10, 2: 10 }, [0, 1, 2, 3]), [1, 3]);
  assert.deepEqual(L.missingFrames(null, [4]), [4]);
});

test('frameNames: job bat dau tu frame > 0 duoc dem de chi so la tuyet doi', () => {
  assert.deepEqual(L.frameNames({ start_frame: 2, frames: [{ name: 'a' }, { name: 'b' }] }), ['', '', 'a', 'b']);
  assert.deepEqual(L.frameNames({ frames: [{ name: 'a' }] }), ['a']);
});

test('base64: khu hoi voi du lieu nhi phan lon (khong tran stack)', () => {
  const u8 = new Uint8Array(600000);
  for (let i = 0; i < u8.length; i++) u8[i] = (i * 31 + 7) & 255;
  const back = L.base64ToBytes(L.bytesToBase64(u8));
  assert.equal(back.length, u8.length);
  assert.ok(back.every((v, i) => v === u8[i]));
});

test('pool: gioi han dong thoi va xu ly het', async () => {
  let running = 0, peak = 0;
  const seen = [];
  await L.pool([...Array(20).keys()], 4, async (x) => {
    running++; peak = Math.max(peak, running);
    await new Promise((r) => setTimeout(r, 2));
    seen.push(x); running--;
  });
  assert.equal(seen.length, 20);
  assert.ok(peak <= 4 && peak >= 2, `peak=${peak}`);
});

test('pool: loi dau tien duoc nem ra va dung viec moi', async () => {
  const started = [];
  await assert.rejects(L.pool([...Array(50).keys()], 2, async (x) => {
    started.push(x);
    if (x === 3) throw new Error('hong');
    await new Promise((r) => setTimeout(r, 1));
  }), /hong/);
  assert.ok(started.length < 50);
});

// ---------- runQc voi CVAT / server gia ----------
function fakes(opts = {}) {
  const calls = [];
  const have = opts.have || {};
  const cvat = {
    async getJson(path) {
      calls.push(['cvat.json', path]);
      if (path.includes('/data/meta')) return { frames: [{ name: '0.pcd' }, { name: '1.pcd' }, { name: '2.pcd' }], size: 3, chunks_updated_date: 'D', start_frame: 0 };
      if (path.includes('/annotations')) return { shapes: [], tracks: [{ shapes: [{ type: 'cuboid', frame: 0 }, { type: 'cuboid', frame: 1 }, { type: 'cuboid', frame: 2 }] }] };
      if (path.includes('/api/labels')) return { results: [{ id: 1, name: 'Car', attributes: [] }] };
      throw new Error('bat ngo ' + path);
    },
    async getBytes(path) { calls.push(['cvat.bytes', path]); return new Uint8Array([1, 2, 3]); },
  };
  let qcCalls = 0;
  const server = {
    async call(method, path, o) {
      calls.push(['server', method, path.split('?')[0]]);
      if (method === 'GET') return { status: 200, json: { have } };
      if (method === 'PUT') { have[path.match(/\/frames\/(\d+)/)[1]] = 3; return { status: opts.putStatus || 200, json: { ok: true } }; }
      qcCalls++;
      if (opts.stillMissing) return { status: 200, json: { missing_frames: [1] } };
      return { status: 200, json: { summary: { flagged: 0 }, items: [], plan: {}, missing_frames: [], body: o.json } };
    },
  };
  return { cvat, server, calls };
}

test('runQc: chi nap frame con thieu, roi goi /qc voi du lieu dung', async () => {
  const f = fakes({ have: { 1: 3 } });
  const out = await L.runQc(f, { jobId: 38, origin: 'http://h', policy: 'all' });
  const puts = f.calls.filter((c) => c[0] === 'server' && c[1] === 'PUT').map((c) => c[2]).sort();
  assert.deepEqual(puts, ['/frames/0', '/frames/2']);
  assert.equal(out.uploaded, 2);
  const body = out.result.body;
  assert.deepEqual(body.frame_names, ['0.pcd', '1.pcd', '2.pcd']);
  assert.equal(body.apply_policy, 'all');
  assert.equal(body.apply, false);
  assert.ok(body.job.startsWith('http://h|job38|D|3'));
  assert.equal(body.labels[0].name, 'Car');
});

test('runQc: cache day du thi khong nap lai frame nao', async () => {
  const f = fakes({ have: { 0: 3, 1: 3, 2: 3 } });
  const out = await L.runQc(f, { jobId: 1, origin: 'o' });
  assert.equal(out.uploaded, 0);
  assert.equal(f.calls.filter((c) => c[0] === 'cvat.bytes').length, 0);
});

test('runQc: nap frame thất bại -> loi ro rang', async () => {
  const f = fakes({ putStatus: 400 });
  await assert.rejects(L.runQc(f, { jobId: 1, origin: 'o' }), /Nạp frame \d+ thất bại/);
});

test('runQc: server van bao thieu frame -> loi, khong tra ket qua sai', async () => {
  const f = fakes({ have: { 0: 3, 1: 3, 2: 3 }, stillMissing: true });
  await assert.rejects(L.runQc(f, { jobId: 1, origin: 'o' }), /thiếu point cloud của frame: 1/);
});

test('runQc: bao tien do', async () => {
  const f = fakes();
  const msgs = [];
  await L.runQc(f, { jobId: 1, origin: 'o', onProgress: (m) => msgs.push(m) });
  assert.ok(msgs.some((m) => /Nạp point cloud 3\/3/.test(m)));
  assert.ok(msgs.some((m) => /chạy QC/.test(m)));
});

// ---------- applyPlan ----------
test('applyPlan: PATCH dung thu tu va dung action', async () => {
  const sent = [];
  const cvat = { async patchJson(path, body) { sent.push([path, body]); } };
  const plan = { delete: { shapes: [{ id: 1 }], tracks: [], tags: [] }, update: { shapes: [], tracks: [{ id: 2 }], tags: [] },
    create: { shapes: [{ type: 'cuboid' }], tracks: [], tags: [] } };
  const done = await L.applyPlan(cvat, 36, plan);
  assert.deepEqual(done, ['delete', 'update', 'create']);
  assert.deepEqual(sent.map((s) => s[0]), ['/api/jobs/36/annotations?action=delete', '/api/jobs/36/annotations?action=update',
    '/api/jobs/36/annotations?action=create']);
});

test('applyPlan: dung o buoc loi va noi ro buoc nao da xong', async () => {
  const cvat = { async patchJson(path) { if (path.includes('action=update')) throw new Error('HTTP 400'); } };
  const plan = { delete: { shapes: [{ id: 1 }] }, update: { tracks: [{ id: 2 }] }, create: { shapes: [{}] } };
  await assert.rejects(L.applyPlan(cvat, 36, plan), (e) => {
    assert.match(e.message, /bước "update"/);
    assert.match(e.message, /đã xong: delete/);
    assert.deepEqual(e.done, ['delete']);
    return true;
  });
});

test('applyPlan: ke hoach rong thi khong goi mang', async () => {
  let n = 0;
  const done = await L.applyPlan({ async patchJson() { n++; } }, 1, { delete: {}, update: { shapes: [] }, create: null });
  assert.deepEqual(done, []);
  assert.equal(n, 0);
});

test('uiIdMap: danh so theo [tags, shapes, tracks] nhu giao dien CVAT', () => {
  // du lieu that cua job demo: 10 shape (QC_SUGGESTION), 36 track; track dau co serverID 48 -> ID 11; track 60 -> ID 23
  const ann = { tags: [], shapes: Array.from({ length: 10 }, (_, i) => ({ id: 100 + i })),
    tracks: Array.from({ length: 36 }, (_, i) => ({ id: 48 + i })) };
  const m = L.uiIdMap(ann);
  assert.equal(m.shape[100], 1);
  assert.equal(m.shape[109], 10);
  assert.equal(m.track[48], 11);
  assert.equal(m.track[60], 23);
  assert.equal(m.track[83], 46);
});

test('uiIdMap: tags dem truoc shapes; thieu id thi bo qua', () => {
  const m = L.uiIdMap({ tags: [{}, {}], shapes: [{ id: 5 }, {}], tracks: [{ id: 9 }] });
  assert.equal(m.shape[5], 3);
  assert.equal(m.track[9], 5);                    // 2 tag + 2 shape (1 khong id van duoc dem) + track
  assert.deepEqual(L.uiIdMap({}), { track: {}, shape: {} });
});

test('uiIdOf', () => {
  const m = L.uiIdMap({ shapes: [{ id: 7 }], tracks: [{ id: 3 }] });
  assert.equal(L.uiIdOf(m, { kind: 'track', track_id: 3 }), 2);
  assert.equal(L.uiIdOf(m, { kind: 'shape', shape_id: 7 }), 1);
  assert.equal(L.uiIdOf(m, { kind: 'track', track_id: 999 }), null);
  assert.equal(L.uiIdOf(null, { kind: 'track', track_id: 3 }), null);
});

test('groupByFrame: frame tang dan, ERROR truoc, roi theo ID CVAT', () => {
  const m = L.uiIdMap({ tracks: [{ id: 1 }, { id: 2 }, { id: 3 }] });          // ID CVAT 1, 2, 3
  const mk = (track_id, frame, severity) => ({ kind: 'track', track_id, frame, severity, token: `t${track_id}:${frame}`, issues: [] });
  const g = L.groupByFrame([mk(3, 5, 'ERROR'), mk(1, 2, 'WARNING'), mk(2, 5, 'WARNING'), mk(1, 5, 'ERROR')], m);
  assert.deepEqual(g.map((x) => x.frame), [2, 5]);
  assert.deepEqual(g[1].items.map((i) => i.token), ['t1:5', 't3:5', 't2:5']);     // ERROR (ID 1, 3) roi WARNING (ID 2)
});

test('groupByFrame: khong co ban do van sap on dinh', () => {
  const g = L.groupByFrame([{ frame: 1, severity: 'ERROR', token: 'b', kind: 'track' }, { frame: 1, severity: 'ERROR', token: 'a', kind: 'track' }], null);
  assert.deepEqual(g[0].items.map((i) => i.token), ['a', 'b']);
});

test('filterItems', () => {
  const items = [{ severity: 'ERROR', issues: ['BOX_OFFSET'] }, { severity: 'WARNING', issues: ['BAD_SIZE', 'OVERLAP'] }];
  assert.equal(L.filterItems(items, {}).length, 2);
  assert.equal(L.filterItems(items, { severity: 'ERROR' }).length, 1);
  assert.equal(L.filterItems(items, { issue: 'OVERLAP' }).length, 1);
  assert.equal(L.filterItems(items, { severity: 'ERROR', issue: 'OVERLAP' }).length, 0);
});

test('groupByObject: doi tuong co ERROR truoc, roi theo ID CVAT; trong nhom theo frame', () => {
  const m = L.uiIdMap({ shapes: [], tracks: [{ id: 10 }, { id: 11 }, { id: 12 }] });          // ID CVAT: 1, 2, 3
  const mk = (tid, frame, sev, label = 'Car') => ({ kind: 'track', track_id: tid, shape_id: null, frame, severity: sev, label, token: `t${tid}:${frame}` });
  const g = L.groupByObject([mk(10, 5, 'WARNING'), mk(12, 2, 'ERROR'), mk(11, 9, 'WARNING'), mk(10, 1, 'WARNING'), mk(12, 7, 'WARNING', 'Truck')], m);
  assert.deepEqual(g.map((x) => x.cid), [3, 1, 2]);                       // #3 co ERROR -> dau; sau do #1, #2
  assert.deepEqual(g[0].items.map((i) => i.frame), [2, 7]);
  assert.deepEqual([g[0].errors, g[0].warnings], [1, 1]);
  assert.deepEqual(g[1].items.map((i) => i.frame), [1, 5]);
});

test('groupByObject / objectKey: khong co ban do thi dung track, roi shape', () => {
  const t = { kind: 'track', track_id: 7, shape_id: null, frame: 0, severity: 'WARNING', label: 'Car', token: 'a' };
  const s = { kind: 'shape', track_id: null, shape_id: 4, frame: 0, severity: 'WARNING', label: 'Car', token: 'b' };
  assert.equal(L.objectKey(null, t), 't7');
  assert.equal(L.objectKey(null, s), 's4');
  assert.equal(L.groupByObject([t, s, { ...t, frame: 3, token: 'c' }], null).length, 2);
  assert.deepEqual(L.groupByObject([], null), []);
});

test('wilson: khop voi cuboidqc/evaluation/precision.py', () => {
  const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-3, `${a} vs ${b}`);
  const w = L.wilson(8, 10); near(w[0], 0.4902); near(w[1], 0.9433);
  const z = L.wilson(0, 5); near(z[0], 0); near(z[1], 0.4345);
  const a = L.wilson(5, 5); near(a[0], 0.5655); near(a[1], 1);
  assert.equal(L.wilson(0, 0), null);
});

test('noteIssue: lay ten loai co o dau ghi chu', () => {
  assert.equal(L.noteIssue('BOX_OFFSET: dich ~1.8 m'), 'BOX_OFFSET');
  assert.equal(L.noteIssue('kich thuoc lech'), null);
  assert.equal(L.noteIssue(''), null);
  assert.equal(L.noteIssue(undefined), null);
});

const rv = (token, notes, extra) => ({ token, kind: 'track', track_id: 1, shape_id: null, frame: 3, severity: 'WARNING', label: 'Car', notes, ...extra });

test('verdictSummary: dem dung/nham theo loai co, chua duyet khong tinh vao ty le', () => {
  const items = [rv('a', ['BAD_SIZE: x']), rv('b', ['BAD_SIZE: x', 'BOX_OFFSET: y']), rv('c', ['BAD_SIZE: x']), rv('d', ['BAD_SIZE: x'])];
  const v = { 'a|BAD_SIZE': 'ok', 'b|BAD_SIZE': 'fp', 'b|BOX_OFFSET': 'ok', 'c|BAD_SIZE': 'ok' };       // d chua duyet
  const s = L.verdictSummary(items, v);
  assert.deepEqual([s.total, s.reviewed, s.yes, s.no], [5, 4, 3, 1]);
  const bad = s.issues.find((e) => e.issue === 'BAD_SIZE');
  assert.deepEqual([bad.yes, bad.no, bad.total, bad.n], [2, 1, 4, 3]);
  assert.ok(Math.abs(bad.p - 2 / 3) < 1e-9);
  assert.equal(bad.ci.length, 2);
  const off = s.issues.find((e) => e.issue === 'BOX_OFFSET');
  assert.deepEqual([off.yes, off.no, off.p], [1, 0, 1]);
});

test('verdictSummary: loai co khong co phan quyet nao thi ty le la null; moi (box, loai) chi dem mot lan', () => {
  const s = L.verdictSummary([rv('a', ['BAD_SIZE: x', 'BAD_SIZE: lap'])], {});
  assert.equal(s.total, 1);
  assert.equal(s.issues[0].p, null);
  assert.equal(s.issues[0].ci, null);
  assert.equal(s.reviewed, 0);
});

test('verdictCsv: tieu de, escape dau phay / ngoac kep, phan quyet va ID CVAT', () => {
  const m = L.uiIdMap({ shapes: [], tracks: [{ id: 1 }] });
  const items = [rv('t1:3', ['BAD_SIZE: kich thuoc "x", lech'], { frame: 3 })];
  const csv = L.verdictCsv(2876, items, { 't1:3|BAD_SIZE': 'fp' }, m).trim().split('\n');
  assert.equal(csv[0], 'job,frame,object_id,track_id,class,issue,severity,verdict,note');
  assert.equal(csv[1], '2876,3,1,1,Car,BAD_SIZE,WARNING,fp,"BAD_SIZE: kich thuoc ""x"", lech"');
  const none = L.verdictCsv(2876, items, {}, null).trim().split('\n')[1].split(',');
  assert.equal(none[7], '');                         // chua duyet: de trong
  assert.equal(none[2], '');                         // khong biet ID CVAT
});

test('wilson: bien chinh xac - 0/n co can duoi dung 0 va n/n co can tren dung 1 voi moi n', () => {
  for (let n = 1; n <= 100; n++) {
    assert.strictEqual(L.wilson(0, n)[0], 0, 'k=0, n=' + n);
    assert.strictEqual(L.wilson(n, n)[1], 1, 'k=n, n=' + n);
  }
});

test('deviationOf: tach so do, nguong va khoang cach ra khoi ghi chu cua 4 rule', () => {
  assert.deepEqual(L.deviationOf('LOW_LIDAR_PTS: pts=3 < 4 | d=25 m [20-30m] | trung vị=22 (n=983, class)'),
    { metric: 'pts', observed: 3, expected_min: 4, distance_m: 25, median: 22 });
  assert.deepEqual(L.deviationOf('BAD_SIZE: w=0.10 ngoài [1.40, 2.40] (guideline)'),
    { metric: 'w', observed: 0.1, expected_min: 1.4, expected_max: 2.4, direction: 'below' });
  assert.deepEqual(L.deviationOf('BAD_SIZE: h=3.50 ngoài [1.10, 2.40] (data n=9 tracks=3)'),
    { metric: 'h', observed: 3.5, expected_min: 1.1, expected_max: 2.4, direction: 'above' });
  assert.deepEqual(L.deviationOf('OVERLAP: IoU=0.31, chứa 80% với a1b2c3d4 (vehicle.car)'),
    { metric: 'IoU', observed: 0.31, contain_pct: 80, partner: 'a1b2c3d4' });
  assert.deepEqual(L.deviationOf('HEADING_REVERSED: yaw lệch 175° so với hướng đi, 6.2 m/s'),
    { metric: 'yaw_diff_deg', observed: 175, speed_mps: 6.2 });
  assert.equal(L.deviationOf('YAW_JUMP: gi do'), null);          // rule khac: khong doan
  assert.equal(L.deviationOf(''), null);
});

test('verdictJson: moi (box, loai co) mot muc, co deviation, verdict null khi chua duyet', () => {
  const m = L.uiIdMap({ shapes: [], tracks: [{ id: 1 }] });
  const items = [rv('t1:3', ['LOW_LIDAR_PTS: pts=3 < 4 | d=25 m [20-30m] | trung vị=22 (n=983, class)',
                              'BAD_SIZE: w=0.10 ngoài [1.40, 2.40] (guideline)'], { frame: 3 })];
  const out = JSON.parse(L.verdictJson(2876, items, { 't1:3|BAD_SIZE': 'fp' }, m));
  assert.equal(out.job, 2876);
  assert.equal(out.flags.length, 2);
  const [lid, size] = out.flags;
  assert.equal(lid.issue, 'LOW_LIDAR_PTS');
  assert.equal(lid.verdict, null);
  assert.equal(lid.deviation.observed, 3);
  assert.equal(lid.frame, 3);
  assert.equal(lid.object_id, 1);
  assert.equal(size.verdict, 'fp');
  assert.equal(size.deviation.expected_max, 2.4);
  assert.equal(size.class, 'Car');
});

test('actionOf: moi loi mot cau viec can lam, khong kem so lieu thong ke', () => {
  const m = { track: { 12: 4 }, shape: { 34: 7 } };
  assert.equal(L.actionOf('LOW_LIDAR_PTS: pts=3 < 4 | d=30 m [20-30m] | trung vị=22 (n=983, class)', m),
    '3 điểm • Xóa nếu trống');
  assert.equal(L.actionOf('BAD_SIZE: w=0.10 ngoài [1.40, 2.40] (guideline)', m), 'Rộng 0.1 m • chuẩn 1.4–2.4 m');
  assert.equal(L.actionOf('OVERLAP: IoU=0.31, chứa 80% với t12:5 (vehicle.car)', m), 'Chồng #4 • Tách/xóa');
  assert.equal(L.actionOf('OVERLAP: IoU=0.31, chứa 80% với s34 (vehicle.car)', m), 'Chồng #7 • Tách/xóa');
  assert.equal(L.actionOf('OVERLAP: IoU=0.31, chứa 80% với t99:5 (vehicle.car)', null), 'Chồng box khác • Tách/xóa');
  assert.equal(L.actionOf('HEADING_REVERSED: yaw lệch 175° so với hướng đi, 6.2 m/s', m), 'Quay ngược box');
  assert.equal(L.actionOf('HEADING_REVERSED: yaw lệch 130° so với hướng đi, 6.2 m/s', m), 'Xoay theo hướng đi • lệch 130°');
  assert.equal(L.actionOf('YAW_JUMP: gi do', m), null);          // rule khac: giu ghi chu goc
});

test('commonIssues: ca nhom cung loai loi thi tra ve de ghi mot lan o dau nhom; khac nhau thi null', () => {
  assert.deepEqual(L.commonIssues([{ issues: ['OVERLAP', 'BAD_SIZE'] }, { issues: ['BAD_SIZE', 'OVERLAP'] }]), ['OVERLAP', 'BAD_SIZE']);
  assert.equal(L.commonIssues([{ issues: ['OVERLAP'] }, { issues: ['BAD_SIZE'] }]), null);
  assert.equal(L.commonIssues([{ issues: ['OVERLAP'] }, { issues: ['OVERLAP', 'BAD_SIZE'] }]), null);
  assert.equal(L.commonIssues([]), null);
});

test('footText: mot dong ngan', () => {
  const r = { summary: { flagged: 50 }, stats: { suggestions: 37, applied: 5, skipped: 12 } };
  assert.equal(L.footText(r), '50 mục xem • +37 box gợi ý');
});

test('nextStep: sau khi quet - xem loi, roi sua va quet lai, roi nop; canh bao khong chan', () => {
  const it = (token, severity, ...issues) => ({ token, severity, notes: issues.map((i) => i + ': x') });
  const items = [it('a', 'ERROR', 'OVERLAP', 'BAD_SIZE'), it('b', 'ERROR', 'BAD_SIZE'), it('c', 'WARNING', 'OVERLAP')];
  assert.deepEqual(L.nextStep(items, {}), { step: 1, todo: 3, fix: 0, warnings: 1 });
  assert.deepEqual(L.nextStep(items, { 'a|OVERLAP': 'ok', 'a|BAD_SIZE': 'fp' }), { step: 1, todo: 1, fix: 1, warnings: 1 });
  assert.deepEqual(L.nextStep(items, { 'a|OVERLAP': 'ok', 'a|BAD_SIZE': 'fp', 'b|BAD_SIZE': 'ok' }), { step: 2, todo: 0, fix: 2, warnings: 1 });
  assert.deepEqual(L.nextStep(items, { 'a|OVERLAP': 'fp', 'a|BAD_SIZE': 'fp', 'b|BAD_SIZE': 'fp' }), { step: 3, todo: 0, fix: 0, warnings: 1 });
  assert.deepEqual(L.nextStep([], {}), { step: 3, todo: 0, fix: 0, warnings: 0 });
});
