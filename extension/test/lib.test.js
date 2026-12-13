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

test('objectUrl: track va shape', () => {
  assert.equal(L.objectUrl('http://h', 3, 4, { kind: 'track', track_id: 41, frame: 15 }),
    'http://h/tasks/3/jobs/4?frame=15&serverID=41&type=track');
  assert.equal(L.objectUrl('http://h', 3, 4, { kind: 'shape', shape_id: 9, frame: 2 }),
    'http://h/tasks/3/jobs/4?frame=2&serverID=9&type=shape');
  assert.equal(L.objectUrl('http://h', 3, 4, { kind: 'shape', shape_id: null, frame: 2 }), 'http://h/tasks/3/jobs/4?frame=2');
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
  const out = await L.runQc(f, { jobId: 38, origin: 'http://h' });
  const puts = f.calls.filter((c) => c[0] === 'server' && c[1] === 'PUT').map((c) => c[2]).sort();
  assert.deepEqual(puts, ['/frames/0', '/frames/2']);
  assert.equal(out.uploaded, 2);
  const body = out.result.body;
  assert.deepEqual(body.frame_names, ['0.pcd', '1.pcd', '2.pcd']);
  assert.equal(body.apply_policy, undefined);
  assert.equal(body.apply, undefined);                       // server chi doc: khong co che do tu sua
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

test('noteIssue: lay ten loai co o dau ghi chu', () => {
  assert.equal(L.noteIssue('BOX_OFFSET: dich ~1.8 m'), 'BOX_OFFSET');
  assert.equal(L.noteIssue('kich thuoc lech'), null);
  assert.equal(L.noteIssue(''), null);
  assert.equal(L.noteIssue(undefined), null);
});

const rv = (token, notes, extra) => ({ token, kind: 'track', track_id: 1, shape_id: null, frame: 3, severity: 'WARNING', label: 'Car', notes, ...extra });

const LEAD = { jobId: 2876, origin: 'http://localhost:8080', taskId: 74, rulesId: 'abc123' };

test('fpCases: chi lay co bi danh dau bao nham, moi (box, loai) mot lan', () => {
  const items = [rv('a', ['BAD_SIZE: x', 'BAD_SIZE: lap', 'OVERLAP: y']), rv('b', ['BAD_SIZE: x'])];
  const cases = L.fpCases(items, { 'a|BAD_SIZE': 'fp', 'b|BAD_SIZE': 'ok' });      // 'ok' la du lieu cu: bo qua
  assert.deepEqual(cases.map((c) => [c.item.token, c.issue]), [['a', 'BAD_SIZE']]);
});

test('fpLogCsv: moi case bao nham mot dong kem ghi chu cho lead va link toi frame; ghi chu chung o cuoi', () => {
  const m = L.uiIdMap({ shapes: [], tracks: [{ id: 1 }] });
  const items = [rv('t1:3', ['BAD_SIZE: kich thuoc "x", lech', 'OVERLAP: y'], { frame: 3 })];
  const notes = { 't1:3|BAD_SIZE': 'xe tai, dung roi', '': 'frame 5 thieu box' };
  const csv = L.fpLogCsv(LEAD, items, { 't1:3|BAD_SIZE': 'fp' }, notes, m).trim().split('\n');
  assert.equal(csv[0], 'job,frame,object_id,class,issue,severity,qc_note,lead_note,link,rules_id');
  assert.equal(csv.length, 3);
  assert.equal(csv[1], '2876,3,1,Car,BAD_SIZE,WARNING,"BAD_SIZE: kich thuoc ""x"", lech","xe tai, dung roi",'
    + L.objectUrl(LEAD.origin, 74, 2876, items[0]) + ',abc123');
  assert.equal(csv[2], '2876,,,,GENERAL,,,frame 5 thieu box,,abc123');
  assert.equal(L.fpLogCsv(LEAD, items, {}, {}, null).trim().split('\n').length, 1);      // khong co gi: chi tieu de
});

test('fpLogCsv: co thoi gian QC thi them dong QC_TIME (so lan chay, tong giay)', () => {
  const rows = L.fpLogCsv({ ...LEAD, qcRuns: 3, qcSeconds: 17.46 }, [], {}, {}, null).trim().split('\n');
  assert.equal(rows.length, 2);
  assert.equal(rows[1], '2876,,,,QC_TIME,,3 lan chay | 17.5 s,,,abc123');
  assert.equal(L.fpLogCsv({ ...LEAD, qcRuns: 0, qcSeconds: 0 }, [], {}, {}, null).trim().split('\n').length, 1);
});

test('fmtSeconds: ngan gon, lam tron mot chu so', () => {
  assert.equal(L.fmtSeconds(0.04), '<0,1 s');
  assert.equal(L.fmtSeconds(6.24), '6,2 s');
  assert.equal(L.fmtSeconds(75), '1 ph 15 s');
});

test('fpLogCsv: ghi chu bat dau bang = + - @ khong thanh cong thuc khi lead mo bang Excel', () => {
  for (const bad of ['=1+1', '+1', '-1', '@x']) {
    const row = L.fpLogCsv(LEAD, [], {}, { '': bad }, null).trim().split('\n')[1];
    assert.ok(row.includes(",'" + bad + ','), row);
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
  const out = JSON.parse(L.verdictJson(2876, items, { 't1:3|BAD_SIZE': 'fp' }, m, { 't1:3|BAD_SIZE': 'xe tai' }));
  assert.deepEqual(out.flags.map((f) => f.lead_note), [null, 'xe tai']);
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

test('mergeUiIds: giu ID luc mo trang du da xoa box; box moi duoc danh so tiep', () => {
  const base = L.uiIdMap({ shapes: [], tracks: [{ id: 10 }, { id: 11 }, { id: 12 }] });          // 1, 2, 3
  const after = L.uiIdMap({ shapes: [], tracks: [{ id: 10 }, { id: 12 }] });                      // xoa track 11: theo vi tri se thanh 12 -> 2 (SAI)
  assert.equal(after.track[12], 2);
  const m = L.mergeUiIds(base, after);
  assert.deepEqual([m.track[10], m.track[12]], [1, 3]);                                          // CVAT khong danh so lai
  const grown = L.mergeUiIds(base, L.uiIdMap({ shapes: [], tracks: [{ id: 10 }, { id: 12 }, { id: 40 }] }));
  assert.equal(grown.track[40], 4);
  assert.deepEqual(L.mergeUiIds(null, after), after);
});

test('pruneItems: bo muc cua box da xoa tren CVAT (track mat, shape mat, hoac het o frame do)', () => {
  const ann = { shapes: [{ id: 5, frame: 2, outside: false }], tracks: [
    { id: 1, shapes: [{ frame: 0, outside: false }, { frame: 3, outside: false }] },
    { id: 2, shapes: [{ frame: 3, outside: true }] }] };
  const it = (token, kind, track_id, shape_id, frame) => ({ token, kind, track_id, shape_id, frame, issues: ['BAD_SIZE'], notes: [] });
  const items = [it('a', 'track', 1, null, 3), it('b', 'track', 1, null, 4), it('c', 'track', 2, null, 3), it('d', 'track', 9, null, 3),
                 it('e', 'shape', null, 5, 2), it('f', 'shape', null, 6, 2)];
  const r = L.pruneItems(items, ann);
  assert.deepEqual(r.kept.map((x) => x.token), ['a', 'e']);
  assert.deepEqual(r.removed.map((x) => x.token), ['b', 'c', 'd', 'f']);
});

test('resolvedByIssue: co chay lai khong con nua = da xu ly (sua hoac xoa)', () => {
  const mk = (token, ...issues) => ({ token, notes: issues.map((i) => i + ': x') });
  const prev = [mk('a', 'BAD_SIZE', 'OVERLAP'), mk('b', 'BAD_SIZE'), mk('c', 'LOW_LIDAR_PTS')];
  const now = [mk('a', 'OVERLAP')];
  assert.deepEqual(L.resolvedByIssue(prev, now), { BAD_SIZE: 2, LOW_LIDAR_PTS: 1 });
  assert.deepEqual(L.resolvedByIssue(prev, prev), {});
  assert.deepEqual(L.resolvedByIssue([], now), {});
});

test('eventsCsv: moi su kien mot dong, thoi gian ISO, escape; rong thi chi co tieu de', () => {
  const info = { jobId: 78, rulesId: 'r1' };
  const ev = [{ t: Date.UTC(2026, 11, 9, 1, 2, 3), e: 'run', n: 32, s: 14.9, d: 'boxes=464;run=1' },
              { t: Date.UTC(2026, 11, 9, 1, 2, 3), e: 'flag', issue: 'BAD_SIZE', n: 15, d: 'run=1' },
              { t: Date.UTC(2026, 11, 9, 1, 5, 0), e: 'fp', issue: 'LOW_LIDAR_PTS', label: 'Car', frame: 7, obj: 12, d: 'a "b", c' }];
  const rows = L.eventsCsv(info, ev).trim().split('\n');
  assert.equal(rows[0], 'time,job,event,issue,class,frame,object_id,n,seconds,detail,rules_id');
  assert.equal(rows[1], '2026-12-09T01:02:03.000Z,78,run,,,,,32,14.9,boxes=464;run=1,r1');
  assert.equal(rows[3], '2026-12-09T01:05:00.000Z,78,fp,LOW_LIDAR_PTS,Car,7,12,,,"a ""b"", c",r1');
  assert.equal(L.eventsCsv(info, []).trim().split('\n').length, 1);
});

test('eventsCsv: chi tiet bat dau bang = + - @ khong thanh cong thuc', () => {
  const row = L.eventsCsv({ jobId: 1, rulesId: '' }, [{ t: 0, e: 'x', d: '=1+1' }]).trim().split('\n')[1];
  assert.ok(row.includes(",'=1+1,"), row);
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

test('overview: dem theo cap (muc, loai co); bao nham tach rieng, khong tinh vao can sua hay canh bao', () => {
  const it = (token, severity, ...issues) => ({ token, severity, issues, notes: issues.map((i) => i + ': x') });
  const r = { summary: { cuboids: 200 }, items: [it('a', 'ERROR', 'OVERLAP', 'BAD_SIZE'), it('b', 'ERROR', 'BAD_SIZE'), it('c', 'WARNING', 'OVERLAP')] };
  const o = L.overview(r, { 'a|BAD_SIZE': 'fp', 'c|OVERLAP': 'fp', 'b|BAD_SIZE': 'ok' }, []);
  assert.deepEqual([o.todo, o.warnings, o.fp, o.flagged, o.rate], [2, 0, 2, 3, 3 / 200]);
  assert.deepEqual(o.byIssue, [                                     // nhieu loi truoc, roi nhieu co
    { issue: 'BAD_SIZE', total: 2, errors: 2, warnings: 0, fp: 1 },
    { issue: 'OVERLAP', total: 2, errors: 1, warnings: 1, fp: 1 }]);
});

test('overview: lich su chay lay tu nhat ky; job khong co box thi ti le 0 (khong NaN)', () => {
  const ev = [{ e: 'run', t: 1, n: 5, s: 2.5 }, { e: 'fp', t: 2 }, { e: 'run', t: 3, n: 1, s: 1 }];
  const o = L.overview({ summary: { cuboids: 0 }, items: [] }, {}, ev);
  assert.equal(o.rate, 0);
  assert.deepEqual(o.runs, [{ run: 1, t: 1, flagged: 5, seconds: 2.5 }, { run: 2, t: 3, flagged: 1, seconds: 1 }]);
});

test('fmtPct: dau phay thap phan; rat nho thi ghi <0,1%', () => {
  assert.equal(L.fmtPct(0.0276), '2,8%');
  assert.equal(L.fmtPct(0), '0%');
  assert.equal(L.fmtPct(0.0004), '<0,1%');
  assert.equal(L.fmtPct(1), '100,0%');
});

test('nextStep: con loi chua sua / chua bao nham thi chua nop duoc; canh bao khong chan', () => {
  const it = (token, severity, ...issues) => ({ token, severity, notes: issues.map((i) => i + ': x') });
  const items = [it('a', 'ERROR', 'OVERLAP', 'BAD_SIZE'), it('b', 'ERROR', 'BAD_SIZE'), it('c', 'WARNING', 'OVERLAP')];
  assert.deepEqual(L.nextStep(items, {}), { step: 1, todo: 3, warnings: 1 });
  assert.deepEqual(L.nextStep(items, { 'a|BAD_SIZE': 'fp' }), { step: 1, todo: 2, warnings: 1 });
  assert.deepEqual(L.nextStep(items, { 'a|OVERLAP': 'ok' }), { step: 1, todo: 3, warnings: 1 });      // 'ok' cu khong bo chan
  assert.deepEqual(L.nextStep(items, { 'a|OVERLAP': 'fp', 'a|BAD_SIZE': 'fp', 'b|BAD_SIZE': 'fp' }), { step: 2, todo: 0, warnings: 1 });
  assert.deepEqual(L.nextStep([], {}), { step: 2, todo: 0, warnings: 0 });
});

test('thieu box (MISSING_BOX): giu khi dong bo, gom theo vat, viec can lam, khong tinh vao ti le box co co', () => {
  const miss = (frame, group) => ({ token: `m${group}:${frame}`, kind: 'missing', track_id: null, shape_id: null, group, frame,
    label: 'Car', severity: 'ERROR', issues: ['MISSING_BOX'],
    notes: ['MISSING_BOX: 2/3 model thấy Car ở (20,0; 5,0), cách xe 20,6 m, tin cậy tb 0,71; chưa có box nào trong 2,0 m'] });
  const items = [miss(0, 1), miss(1, 1), miss(4, 2),
    { token: 't5:0', kind: 'track', track_id: 5, frame: 0, label: 'Car', severity: 'WARNING', issues: ['BAD_SIZE'], notes: [] }];
  const { kept, removed } = L.pruneItems(items, { tracks: [], shapes: [] });
  assert.deepEqual(kept.map((it) => it.token), ['m1:0', 'm1:1', 'm2:4']);      // khong co doi tuong CVAT nhung khong bi bo
  assert.deepEqual(removed.map((it) => it.token), ['t5:0']);
  const groups = L.groupByObject(items.slice(0, 3), { track: {}, shape: {} });
  assert.deepEqual(groups.map((g) => g.items.length), [2, 1]);
  assert.equal(L.actionOf(items[0].notes[0], null), 'Thêm box Car ở (20,0; 5,0) • 2/3 model thấy');
  const ov = L.overview({ items, summary: { cuboids: 100 } }, {}, []);
  assert.equal(ov.rate, 0.01);                                                 // 1 box co co / 100; muc thieu box khong phai box
  assert.equal(ov.missing, 3);
  assert.equal(ov.todo, 3);
  assert.equal(L.objectUrl('http://h', 1, 2, items[0]), 'http://h/tasks/1/jobs/2?frame=0');
});

test('khung nhin thieu box: duong dan /view, toa do ve (x truoc = len, y trai = trai), goc box', () => {
  const it = { kind: 'missing', job: 'http://localhost:8080#85', frame: 7, box: [20.04, -5.5, 0.8, 4.5, 1.9, 1.6, 0.3] };
  assert.equal(L.viewPath(it, 12), '/view?job=http%3A%2F%2Flocalhost%3A8080%2385&frame=7&x=20.04&y=-5.5&r=12');
  const m = L.bevMap(20, -5, 12, 240);                       // 240 px cho 24 m: 10 px / m
  assert.equal(m.scale, 10);
  assert.deepEqual(m.px(20, -5), [120, 120]);                // tam khung
  assert.deepEqual(m.px(21, -5), [120, 110]);                // 1 m ve phia truoc xe: len tren
  assert.deepEqual(m.px(20, -4), [110, 120]);                // 1 m sang trai xe: sang trai
  const c = L.boxCorners(0, 0, 4, 2, 0);                     // dai doc truc x
  assert.deepEqual(c, [[2, 1], [2, -1], [-2, -1], [-2, 1]]);  // truoc-trai, truoc-phai, sau-phai, sau-trai
  const r = L.boxCorners(10, 0, 4, 2, Math.PI / 2).map((p) => p.map((v) => Math.round(v * 1e9) / 1e9));
  assert.deepEqual(r, [[9, 2], [11, 2], [11, -2], [9, -2]]);  // quay 90 do: mui xe huong +y
});

test('service worker chi chuyen cac duong dan cua server QC (co /view cho khung nhin thieu box)', () => {
  for (const p of ['/health', '/rules', '/frames?job=a', '/frames/3?job=a', '/qc',
    '/view?job=http%3A%2F%2Flocalhost%3A8080%7Cjob85&frame=3&x=15.87&y=17.29&r=12']) assert.ok(L.allowedPath(p), p);
  for (const p of ['', '/', '/admin', '/viewx', '/view/1', '//evil.com/view', 'http://evil.com/qc', '/frames/x', '/../qc']) {
    assert.ok(!L.allowedPath(p), p);
  }
});

test('them box vao CVAT: nhom, CSRF, de xuat (nap frame thieu roi hoi lai), ghi track bang PATCH create', async () => {
  const miss = (frame, group) => ({ token: `m${group}:${frame}`, kind: 'missing', group, frame, label: 'Car', box: [20, 5, 0.8, 4.5, 1.9, 1.6, 0], job: 'K' });
  const items = [miss(3, 1), miss(1, 1), miss(2, 2), { token: 't1:0', kind: 'track', frame: 0, group: 1 }];
  assert.deepEqual(L.missingGroup(items, items[0]).map((it) => it.frame), [1, 3]);       // cung nhom, theo frame
  assert.equal(L.csrfToken('a=1; csrftoken=abc%3D; x=2'), 'abc=');
  assert.equal(L.csrfToken('a=1'), '');
  assert.ok(L.allowedPath('/propose'));

  const calls = [];
  let asked = 0;
  const cvat = {
    async getJson(path) {
      calls.push(['get', path]);
      if (path.includes('/data/meta')) return { frames: [{ name: '0.pcd' }, { name: '1.pcd' }, { name: '2.pcd' }, { name: '3.pcd' }], size: 4 };
      if (path.includes('/annotations')) return { shapes: [], tracks: [] };
      if (path.includes('/api/labels')) return { results: [{ id: 1, name: 'Car', attributes: [] }] };
      throw new Error(path);
    },
    async getBytes(path) { calls.push(['bytes', path]); return new Uint8Array([1]); },
    async patchJson(path, body) { calls.push(['patch', path, body]); return { tracks: [{ id: 99 }] }; },
  };
  const server = {
    async call(method, path, o) {
      calls.push([method, path.split('?')[0]]);
      if (method === 'PUT') return { status: 200, json: { ok: true } };
      asked++;
      if (asked === 1) return { status: 200, json: { missing_frames: [1] } };
      return { status: 200, json: { ok: true, track: { label_id: 1, shapes: [] }, issues: [], body: o.json } };
    },
  };
  const out = await L.proposeTrack({ cvat, server }, { jobId: 5, items: L.missingGroup(items, items[0]) });
  assert.equal(out.ok, true);
  assert.deepEqual(calls.filter((c) => c[0] === 'PUT').map((c) => c[1]), ['/frames/1']);   // nap frame server con thieu
  assert.equal(asked, 2);
  assert.equal(out.body.job, 'K');
  assert.deepEqual(out.body.items, [{ frame: 1, box: [20, 5, 0.8, 4.5, 1.9, 1.6, 0], label: 'Car' }, { frame: 3, box: [20, 5, 0.8, 4.5, 1.9, 1.6, 0], label: 'Car' }]);
  assert.deepEqual(out.body.frame_names, ['0.pcd', '1.pcd', '2.pcd', '3.pcd']);
  await L.writeTrack(cvat, 5, out.track);
  const p = calls.find((c) => c[0] === 'patch');
  assert.equal(p[1], '/api/jobs/5/annotations?action=create');
  assert.deepEqual(p[2], { tags: [], shapes: [], tracks: [{ label_id: 1, shapes: [] }] });
});

test('them box: server van thieu frame sau khi nap -> bao loi, chi hoi lai mot lan', async () => {
  let asked = 0;
  const cvat = {
    async getJson(path) {
      if (path.includes('/data/meta')) return { frames: [{ name: '0.pcd' }, { name: '1.pcd' }], size: 2 };
      if (path.includes('/annotations')) return { shapes: [], tracks: [] };
      return { results: [{ id: 1, name: 'Car' }] };
    },
    async getBytes() { return new Uint8Array([1]); },
  };
  const server = { async call(method) {
    if (method === 'PUT') return { status: 200, json: { ok: true } };
    asked++;
    return { status: 200, json: { missing_frames: [1] } };
  } };
  const items = [{ kind: 'missing', group: 1, frame: 1, label: 'Car', box: [1, 2, 0, 4, 2, 1.5, 0], job: 'K' }];
  await assert.rejects(L.proposeTrack({ cvat, server }, { jobId: 1, items }), /vẫn thiếu point cloud của frame: 1/);
  assert.equal(asked, 2);
});

test('nhan thu nghiem: chi kiem tra thieu box (bo phieu model)', () => {
  assert.ok(L.isExperimental('MISSING_BOX'));
  for (const i of ['LOW_LIDAR_PTS', 'BAD_SIZE', 'OVERLAP', 'HEADING_REVERSED', 'X']) assert.ok(!L.isExperimental(i), i);
});
