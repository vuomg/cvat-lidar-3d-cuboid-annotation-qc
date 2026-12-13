/* Logic thuan cua extension cuboid-qc (khong dung DOM / chrome.*), de kiem thu bang Node.
 * Dung duoc ca trong trinh duyet (globalThis.QcLib) lan Node (module.exports). */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.QcLib = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const SEV_ORDER = { ERROR: 0, WARNING: 1, INFO: 2 };

  /** /tasks/38/jobs/38?frame=15 -> {taskId, jobId, frame, origin}; trang khac -> null */
  function parseJobUrl(href) {
    let u;
    try { u = new URL(href); } catch (e) { return null; }
    const m = u.pathname.match(/^\/tasks\/(\d+)\/jobs\/(\d+)\/?$/);
    if (!m) return null;
    const f = parseInt(u.searchParams.get('frame') || '0', 10);
    return { taskId: Number(m[1]), jobId: Number(m[2]), frame: Number.isNaN(f) ? 0 : f, origin: u.origin };
  }

  /** Lien ket toi dung frame va chon dung doi tuong trong CVAT (serverID + type). */
  function objectUrl(origin, taskId, jobId, item) {
    const isTrack = item.kind === 'track';
    const id = isTrack ? item.track_id : item.shape_id;
    let url = `${origin}/tasks/${taskId}/jobs/${jobId}?frame=${item.frame}`;
    if (id !== null && id !== undefined) url += `&serverID=${id}&type=${isTrack ? 'track' : 'shape'}`;
    return url;
  }

  /** Cac chi so frame co cuboid (khong tinh 'outside'). */
  function neededFrames(ann) {
    const used = new Set();
    for (const s of ann.shapes || []) if (s.type === 'cuboid' && !s.outside) used.add(s.frame);
    for (const t of ann.tracks || []) for (const s of t.shapes || []) if (s.type === 'cuboid' && !s.outside) used.add(s.frame);
    return [...used].sort((a, b) => a - b);
  }

  function missingFrames(have, needed) {
    return needed.filter((i) => !Object.prototype.hasOwnProperty.call(have || {}, String(i)));
  }

  /** Khoa cache phia server: doi khi du lieu job doi (chunks_updated_date / so frame). */
  function jobKey(origin, jobId, meta) {
    return `${origin}|job${jobId}|${meta.chunks_updated_date || ''}|${meta.size || ''}`;
  }

  /** Ten frame theo chi so tuyet doi (CVAT danh so frame cua job tu start_frame). */
  function frameNames(meta) {
    const start = meta.start_frame || 0;
    return new Array(start).fill('').concat((meta.frames || []).map((f) => f.name));
  }

  function bytesToBase64(u8) {
    let s = '';
    const CH = 0x8000;
    for (let i = 0; i < u8.length; i += CH) s += String.fromCharCode.apply(null, u8.subarray(i, i + CH));
    return (typeof btoa === 'function' ? btoa : (x) => Buffer.from(x, 'binary').toString('base64'))(s);
  }

  function base64ToBytes(b64) {
    const bin = (typeof atob === 'function' ? atob : (x) => Buffer.from(x, 'base64').toString('binary'))(b64);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }

  /** Chay worker tren tung phan tu, toi da `limit` cung luc; loi dau tien se dung het. */
  async function pool(items, limit, worker) {
    let next = 0;
    let failed = null;
    const runners = Array.from({ length: Math.min(limit, items.length) }, async () => {
      while (failed === null) {
        const i = next++;
        if (i >= items.length) return;
        try { await worker(items[i], i); } catch (e) { failed = e; return; }
      }
    });
    await Promise.all(runners);
    if (failed) throw failed;
  }

  /**
   * Luong chinh: doc nhan + label + ten frame tu CVAT, nap point cloud con thieu len server, chay QC.
   * deps.cvat   : {getJson(path), getBytes(path)}
   * deps.server : {call(method, path, {json?, bytes?}) -> Promise<{status, json}>}
   * opts        : {jobId, origin, onProgress(msg)}
   */
  async function runQc(deps, opts) {
    const { cvat, server } = deps;
    const say = opts.onProgress || (() => {});
    const jobId = opts.jobId;
    say('Đọc nhãn và thông tin job từ CVAT...');
    const [meta, ann, labelsResp] = await Promise.all([
      cvat.getJson(`/api/jobs/${jobId}/data/meta`),
      cvat.getJson(`/api/jobs/${jobId}/annotations`),
      cvat.getJson(`/api/labels?job_id=${jobId}&page_size=100`),
    ]);
    const labels = labelsResp.results || labelsResp;
    const names = frameNames(meta);
    const key = jobKey(opts.origin || '', jobId, meta);
    const needed = neededFrames(ann);

    const st = await server.call('GET', `/frames?job=${encodeURIComponent(key)}`, {});
    if (st.status !== 200) throw new Error(`Server QC: ${st.json && st.json.error ? st.json.error : 'HTTP ' + st.status}`);
    const todo = missingFrames(st.json.have, needed);
    await uploadFrames(deps, jobId, key, todo, say);

    const body = { job: key, annotations: ann, labels, frame_names: names };      // server chi doc, khong ghi vao CVAT
    say('Server đang chạy QC...');
    let res = await server.call('POST', '/qc', { json: body });
    if (res.status === 200 && res.json.missing_frames && res.json.missing_frames.length) {
      throw new Error(`Server vẫn thiếu point cloud của frame: ${res.json.missing_frames.join(', ')}`);
    }
    if (res.status !== 200) throw new Error(`Server QC: ${res.json && res.json.error ? res.json.error : 'HTTP ' + res.status}`);
    return { result: res.json, meta, annotations: ann, labels, uploaded: todo.length };
  }

  /** Doc point cloud cua cac frame `todo` tu CVAT va nap len server QC (4 frame song song). */
  async function uploadFrames(deps, jobId, key, todo, say) {
    let done = 0;
    await pool(todo, 4, async (idx) => {
      const bytes = await deps.cvat.getBytes(`/api/jobs/${jobId}/data?type=frame&quality=original&number=${idx}`);
      const r = await deps.server.call('PUT', `/frames/${idx}?job=${encodeURIComponent(key)}`, { bytes });
      if (r.status !== 200) throw new Error(`Nạp frame ${idx} thất bại: ${r.json && r.json.error ? r.json.error : r.status}`);
      done++;
      (say || (() => {}))(`Nạp point cloud ${done}/${todo.length}...`);
    });
    return done;
  }

  /** Cac muc thieu box cung nhom (cung mot vat qua cac frame) voi `item`, theo thu tu frame. */
  function missingGroup(items, item) {
    return items.filter((it) => it.kind === 'missing' && it.group === item.group).sort((a, b) => a.frame - b.frame);
  }

  /**
   * Hoi server QC dung track cho mot nhom thieu box va chay QC tren track do (chua ghi gi vao CVAT).
   * Doc nhan / label / ten frame HIEN TAI cua job tu CVAT; server thieu point cloud frame nao thi nap roi hoi lai mot lan.
   * Tra json cua server: {ok, track, label, issues} (them body da gui de kiem thu).
   */
  async function proposeTrack(deps, opts) {
    const { cvat, server } = deps;
    const jobId = opts.jobId, items = opts.items, key = items[0].job;
    const [meta, ann, labelsResp] = await Promise.all([
      cvat.getJson(`/api/jobs/${jobId}/data/meta`),
      cvat.getJson(`/api/jobs/${jobId}/annotations`),
      cvat.getJson(`/api/labels?job_id=${jobId}&page_size=100`),
    ]);
    const body = { job: key, annotations: ann, labels: labelsResp.results || labelsResp, frame_names: frameNames(meta),
                   items: items.map((it) => ({ frame: it.frame, box: it.box, label: it.label })) };
    for (let attempt = 0; ; attempt++) {
      const r = await server.call('POST', '/propose', { json: body });
      if (r.status !== 200) throw new Error(`Server QC: ${r.json && r.json.error ? r.json.error : 'HTTP ' + r.status}`);
      const want = r.json.missing_frames || [];
      if (!want.length) return { ...r.json, body };
      if (attempt) throw new Error(`Server vẫn thiếu point cloud của frame: ${want.join(', ')}`);
      await uploadFrames(deps, jobId, key, want, opts.onProgress);
    }
  }

  /** Ghi track moi vao job CVAT (them, khong sua / xoa gi cua job). */
  function writeTrack(cvat, jobId, track) {
    return cvat.patchJson(`/api/jobs/${jobId}/annotations?action=create`, { tags: [], shapes: [], tracks: [track] });
  }

  /** Ma CSRF cua Django (cookie csrftoken) can cho lenh ghi bang phien dang nhap cua trinh duyet. */
  function csrfToken(cookie) {
    const m = /(?:^|;\s*)csrftoken=([^;]*)/.exec(cookie || '');
    return m ? decodeURIComponent(m[1]) : '';
  }

  /**
   * Ban do ID cua CVAT (so hien o danh sach doi tuong ben phai): giao dien danh so 1, 2, 3... theo thu tu
   * [tags, shapes, tracks] cua annotation do API tra ve. Da kiem chung tren CVAT 2.81.1 (36/36 muc khop).
   * Tra {track: {serverID: id}, shape: {serverID: id}}.
   */
  function uiIdMap(ann) {
    const m = { track: {}, shape: {} };
    let i = (ann.tags || []).length;
    for (const s of ann.shapes || []) { i++; if (s.id !== null && s.id !== undefined) m.shape[s.id] = i; }
    for (const t of ann.tracks || []) { i++; if (t.id !== null && t.id !== undefined) m.track[t.id] = i; }
    return m;
  }

  /**
   * CVAT KHONG danh so lai sau khi xoa, nen ID tinh lai theo vi tri (uiIdMap) bi lech tu luc co box bi xoa. Giu ID cua luc mo trang (`base`);
   * box moi (khong co trong base) duoc danh so tiep theo thu tu trong annotation (xap xi: CVAT cap ID tang dan khi tao).
   */
  function mergeUiIds(base, fresh) {
    if (!base) return fresh;
    let max = 0;
    for (const k of ['track', 'shape']) for (const v of Object.values(base[k])) max = Math.max(max, v);
    const out = { track: { ...base.track }, shape: { ...base.shape } };
    const added = [];
    for (const k of ['track', 'shape']) for (const [id, pos] of Object.entries(fresh[k])) if (out[k][id] === undefined) added.push([pos, k, id]);
    added.sort((a, b) => a[0] - b[0]);
    for (const [, k, id] of added) out[k][id] = ++max;
    return out;
  }

  /** Tach cac muc cua box con ton tai tren CVAT (da luu) khoi cac muc cua box da bi xoa. */
  function pruneItems(items, ann) {
    const tracks = new Map((ann.tracks || []).map((t) => [t.id, t]));
    const shapes = new Map((ann.shapes || []).map((s) => [s.id, s]));
    const alive = (it) => {
      if (it.kind === 'missing') return true;               // nghi thieu box: chua co doi tuong CVAT, chay lai QC moi biet da them chua
      if (it.kind === 'track') {
        const t = tracks.get(it.track_id);
        return !!t && (t.shapes || []).some((s) => s.frame === it.frame && !s.outside);
      }
      const s = shapes.get(it.shape_id);
      return !!s && !s.outside;
    };
    const kept = [], removed = [];
    for (const it of items) (alive(it) ? kept : removed).push(it);
    return { kept, removed };
  }

  /** So co (theo loai) co o lan chay truoc ma lan chay nay khong con: da sua hoac da xoa. */
  function resolvedByIssue(prev, now) {
    const keys = (items) => {
      const out = new Set();
      for (const it of items) for (const n of it.notes || []) { const i = noteIssue(n); if (i) out.add(it.token + '|' + i); }
      return out;
    };
    const still = keys(now), out = {};
    for (const k of keys(prev)) if (!still.has(k)) { const i = k.split('|')[1]; out[i] = (out[i] || 0) + 1; }
    return out;
  }

  /** ID CVAT cua mot loi (item tu server); null neu khong tra duoc. */
  function uiIdOf(map, item) {
    if (!map) return null;
    const v = item.kind === 'track' ? map.track[item.track_id] : map.shape[item.shape_id];
    return v === undefined ? null : v;
  }

  /** Nhom loi theo frame (tang dan); trong moi frame: ERROR truoc WARNING, roi theo ID CVAT / token. */
  function groupByFrame(items, map) {
    const by = new Map();
    for (const it of items) {
      if (!by.has(it.frame)) by.set(it.frame, []);
      by.get(it.frame).push(it);
    }
    const key = (it) => [SEV_ORDER[it.severity], uiIdOf(map, it) ?? 1e9];
    return [...by.keys()].sort((a, b) => a - b).map((frame) => ({
      frame,
      items: by.get(frame).sort((a, b) => {
        const ka = key(a), kb = key(b);
        return ka[0] - kb[0] || ka[1] - kb[1] || String(a.token).localeCompare(String(b.token));
      }),
    }));
  }

  /** Khoa nhom theo doi tuong: ID CVAT neu tra duoc, khong thi track, khong thi shape. */
  function objectKey(map, item) {
    if (item.kind === 'missing') return 'm' + (item.group ?? item.token);   // cung mot vat chua gan qua cac frame
    const cid = uiIdOf(map, item);
    if (cid !== null) return 'c' + cid;
    if (item.track_id !== null && item.track_id !== undefined) return 't' + item.track_id;
    return 's' + item.shape_id;
  }

  /** Nhom loi theo DOI TUONG (viec sua la sua tung doi tuong): doi tuong co ERROR len truoc, roi theo ID CVAT tang dan;
   *  trong nhom xep theo frame. */
  function groupByObject(items, map) {
    const by = new Map();
    for (const it of items) {
      const key = objectKey(map, it);
      if (!by.has(key)) by.set(key, { key, cid: uiIdOf(map, it), label: it.label, items: [], errors: 0, warnings: 0 });
      const g = by.get(key);
      g.items.push(it);
      if (it.severity === 'ERROR') g.errors++; else g.warnings++;
    }
    const groups = [...by.values()];
    for (const g of groups) {
      g.items.sort((a, b) => a.frame - b.frame || String(a.token).localeCompare(String(b.token)));
    }
    groups.sort((a, b) => (b.errors > 0) - (a.errors > 0) || (a.cid ?? 1e9) - (b.cid ?? 1e9) || a.key.localeCompare(b.key));
    return groups;
  }

  /** Ten loai co o dau mot ghi chu ("BOX_OFFSET: dich ..."); null neu khong co. */
  function noteIssue(note) {
    const m = /^([A-Z][A-Z_]+):/.exec(String(note || ''));
    return m ? m[1] : null;
  }

  const verdictKey = (token, issue) => token + '|' + issue;

  /** Thoi gian cho nguoi doc: 6,2 s / 1 ph 15 s. */
  function fmtSeconds(s) {
    if (s < 0.05) return '<0,1 s';
    if (s < 60) return (Math.round(s * 10) / 10).toFixed(1).replace('.', ',') + ' s';
    return `${Math.floor(s / 60)} ph ${Math.round(s % 60)} s`;
  }

  /** Nhat ky thao tac: moi su kien mot dong ({t, e, issue, label, frame, obj, n, s, d}); de phan tich sau (cuboidqc.evaluation.usage_report). */
  function eventsCsv(info, events) {
    const rows = [['time', 'job', 'event', 'issue', 'class', 'frame', 'object_id', 'n', 'seconds', 'detail', 'rules_id']];
    for (const e of events) {
      rows.push([new Date(e.t).toISOString(), info.jobId, e.e, e.issue, e.label, e.frame, e.obj, e.n, e.s, plainText(e.d), info.rulesId]);
    }
    return rows.map((r) => r.map(csvCell).join(',')).join('\n') + '\n';
  }

  /** Cac co bi nguoi gan danh dau bao nham ('fp'), moi (box, loai co) mot lan. */
  function fpCases(items, verdicts) {
    const out = [];
    for (const item of items) {
      const seen = new Set();
      for (const note of item.notes || []) {
        const issue = noteIssue(note);
        if (!issue || seen.has(issue)) continue;
        seen.add(issue);
        const key = verdictKey(item.token, issue);
        if (verdicts[key] === 'fp') out.push({ item, issue, note, key });
      }
    }
    return out;
  }

  const csvCell = (v) => {
    const s = v === null || v === undefined ? '' : String(v);
    return /[",\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  };

  /** O ghi chu do nguoi go: Excel coi chuoi mo dau bang = + - @ la cong thuc. */
  const plainText = (v) => (/^[=+\-@]/.test(String(v || '')) ? "'" + v : v || '');

  /**
   * Log cho lead: moi case bao nham mot dong (kem ghi chu va link toi frame), cuoi cung la ghi chu chung (khoa '').
   * info = {jobId, origin, taskId, rulesId}.
   */
  function fpLogCsv(info, items, verdicts, notes, uiIds) {
    const rows = [['job', 'frame', 'object_id', 'class', 'issue', 'severity', 'qc_note', 'lead_note', 'link', 'rules_id']];
    for (const c of fpCases(items, verdicts)) {
      const cid = uiIdOf(uiIds, c.item);
      rows.push([info.jobId, c.item.frame, cid === null ? '' : cid, c.item.label, c.issue, c.item.severity, c.note,
                 plainText(notes[c.key]), objectUrl(info.origin, info.taskId, info.jobId, c.item), info.rulesId]);
    }
    if (info.qcRuns > 0) rows.push([info.jobId, '', '', '', 'QC_TIME', '', `${info.qcRuns} lan chay | ${Math.round(info.qcSeconds * 10) / 10} s`, '', '', info.rulesId]);
    if (notes['']) rows.push([info.jobId, '', '', '', 'GENERAL', '', '', plainText(notes['']), '', info.rulesId]);
    return rows.map((r) => r.map(csvCell).join(',')).join('\n') + '\n';
  }

  /** Tach so do / nguong ra khoi ghi chu cua 4 rule cua de: tra ve {metric, observed, ...} hoac null (rule khac: khong doan). */
  function deviationOf(note) {
    const n = String(note || '');
    const num = (x) => Number(x);
    let m = /^LOW_LIDAR_PTS:\s*pts=(\d+)\s*<\s*(\d+)(?:.*?\|\s*d=(\d+)\s*m)?(?:.*?trung vị=(\d+))?/.exec(n);
    if (m) {
      const d = { metric: 'pts', observed: num(m[1]), expected_min: num(m[2]) };
      if (m[3] !== undefined) d.distance_m = num(m[3]);
      if (m[4] !== undefined) d.median = num(m[4]);
      return d;
    }
    m = /^BAD_SIZE:\s*([wlh])=([\d.]+)\s+ngoài\s*\[([\d.]+),\s*([\d.]+)\]/.exec(n);
    if (m) {
      const v = num(m[2]), lo = num(m[3]), hi = num(m[4]);
      return { metric: m[1], observed: v, expected_min: lo, expected_max: hi, direction: v < lo ? 'below' : 'above' };
    }
    m = /^OVERLAP:\s*IoU=([\d.]+),\s*chứa\s+(\d+)%\s+với\s+(\S+)/.exec(n);
    if (m) return { metric: 'IoU', observed: num(m[1]), contain_pct: num(m[2]), partner: m[3] };
    m = /^HEADING_REVERSED:\s*yaw lệch\s+(\d+)°.*?,\s*([\d.]+)\s*m\/s/.exec(n);
    if (m) return { metric: 'yaw_diff_deg', observed: num(m[1]), speed_mps: num(m[2]) };
    return null;
  }

  /** JSON ket qua: moi (box, loai co) mot muc, kem `deviation` (lech ve cai gi) va danh dau bao nham ('fp' / null) va ghi chu cho lead. */
  function verdictJson(jobId, items, verdicts, uiIds, notes) {
    const flags = [];
    for (const it of items) {
      const done = new Set();
      for (const n of it.notes || []) {
        const issue = noteIssue(n);
        if (!issue || done.has(issue)) continue;
        done.add(issue);
        const cid = uiIdOf(uiIds, it);
        flags.push({
          frame: it.frame, object_id: cid === null ? null : cid,
          track_id: it.track_id === null || it.track_id === undefined ? null : it.track_id,
          class: it.label, issue, severity: it.severity,
          verdict: verdicts[verdictKey(it.token, issue)] === 'fp' ? 'fp' : null,
          lead_note: (notes && notes[verdictKey(it.token, issue)]) || null,
          deviation: deviationOf(n), note: n,
        });
      }
    }
    return JSON.stringify({ job: jobId, flags }, null, 2) + '\n';
  }

  /** Viec can lam cho mot ghi chu cua 4 rule cua de (mot cau ngan); null voi rule khac. */
  function actionOf(note, uiIds) {
    const mb = /^MISSING_BOX:\s*(\d+)\/(\d+) model thấy (\S+) ở \(([^)]*)\)/.exec(String(note || ''));
    if (mb) return `Thêm box ${mb[3]} ở (${mb[4]}) • ${mb[1]}/${mb[2]} model thấy`;
    const d = deviationOf(note);
    if (!d) return null;
    if (d.metric === 'pts') return `${d.observed} điểm • Xóa nếu trống`;
    if (d.metric === 'IoU') {
      const m = /^([ts])(\d+)/.exec(d.partner);
      const id = m && uiIds ? uiIds[m[1] === 't' ? 'track' : 'shape'][m[2]] : undefined;
      return `Chồng ${id === undefined ? 'box khác' : '#' + id} • Tách/xóa`;
    }
    if (d.metric === 'yaw_diff_deg') {
      return Math.abs(d.observed - 180) <= 30 ? 'Quay ngược box' : `Xoay theo hướng đi • lệch ${d.observed}°`;
    }
    return `${{ w: 'Rộng', l: 'Dài', h: 'Cao' }[d.metric]} ${d.observed} m • chuẩn ${d.expected_min}–${d.expected_max} m`;
  }

  /** Loai loi chung cua ca nhom (ghi mot lan o dau nhom, khong lap o tung frame); null neu cac muc khac nhau. */
  function commonIssues(items) {
    if (!items.length) return null;
    const sig = (it) => [...it.issues].sort().join();
    return items.every((it) => sig(it) === sig(items[0])) ? items[0].issues : null;
  }

  /**
   * So lieu tong quan cho panel, chi lay tu ket qua QC, danh dau bao nham va nhat ky (khong suy dien them).
   * Dem theo cap (muc, loai co) giong nextStep. todo / warnings: co chua bao nham; fp: co da bao nham.
   * rate: ti le muc co co tren tong so box (box tinh theo tung frame).
   */
  function overview(r, verdicts, events) {
    const rows = new Map();
    let todo = 0, warnings = 0, fp = 0;
    for (const it of r.items) {
      for (const issue of new Set((it.notes || []).map(noteIssue).filter(Boolean))) {
        if (!rows.has(issue)) rows.set(issue, { issue, total: 0, errors: 0, warnings: 0, fp: 0 });
        const row = rows.get(issue);
        row.total++;
        if (it.severity === 'ERROR') row.errors++; else row.warnings++;
        if (verdicts[verdictKey(it.token, issue)] === 'fp') { row.fp++; fp++; }
        else if (it.severity === 'ERROR') todo++;
        else warnings++;
      }
    }
    const cuboids = (r.summary && r.summary.cuboids) || 0;
    const missing = r.items.filter((it) => it.kind === 'missing').length;    // muc thieu box khong phai box da gan
    const boxes = r.items.length - missing;
    const runs = (events || []).filter((e) => e.e === 'run').map((e, i) => ({ run: i + 1, t: e.t, flagged: e.n, seconds: e.s }));
    return { cuboids, flagged: r.items.length, rate: cuboids ? boxes / cuboids : 0, missing, todo, warnings, fp, runs,
             byIssue: [...rows.values()].sort((a, b) => b.errors - a.errors || b.total - a.total || a.issue.localeCompare(b.issue)) };
  }

  /** Ti le kieu Viet Nam: 0,0276 -> "2,8%". */
  function fmtPct(x) {
    if (!x) return '0%';
    if (x * 100 < 0.05) return '<0,1%';
    return (x * 100).toFixed(1).replace('.', ',') + '%';
  }

  /** Viec tiep theo sau khi quet. Chi muc ERROR chua bao nham moi chan: 1 = con loi phai sua (roi quet lai), 2 = nop duoc. */
  function nextStep(items, verdicts) {
    let todo = 0, warnings = 0;
    for (const it of items) {
      for (const issue of new Set((it.notes || []).map(noteIssue).filter(Boolean))) {
        if (it.severity !== 'ERROR') warnings++;
        else if (verdicts[verdictKey(it.token, issue)] !== 'fp') todo++;
      }
    }
    return { step: todo ? 1 : 2, todo, warnings };
  }

  // Chi cho phep service worker goi cac duong dan cua server QC, khong cho content script goi URL tuy y.
  const ALLOWED_PATH = /^\/(health|rules|frames(\/\d+)?|qc|propose|view)(\?.*)?$/;
  function allowedPath(p) {
    return ALLOWED_PATH.test(p || '');
  }

  // Kiem tra dang thu nghiem (trung voi rules.EXPERIMENTAL cua server): panel gan nhan "Thu nghiem"
  const EXPERIMENTAL = new Set(['MISSING_BOX']);
  function isExperimental(issue) {
    return EXPERIMENTAL.has(issue);
  }

  /** Duong dan GET /view cho khung nhin cua muc thieu box (diem LiDAR quanh cho nghi thieu, ban kinh r m). */
  function viewPath(item, r) {
    return `/view?job=${encodeURIComponent(item.job)}&frame=${item.frame}&x=${item.box[0]}&y=${item.box[1]}&r=${r}`;
  }

  /**
   * Khung nhin tu tren xuong, o vuong 2r m quanh (cx, cy), canvas size px. He xe: x ve truoc (ve LEN tren),
   * y sang trai (ve sang TRAI). Tra {scale (px/m), px(x, y) -> [u, v]}.
   */
  function bevMap(cx, cy, r, size) {
    const scale = size / (2 * r);
    return { scale, px: (x, y) => [size / 2 - (y - cy) * scale, size / 2 - (x - cx) * scale] };
  }

  /** 4 goc day box (he xe): truoc-trai, truoc-phai, sau-phai, sau-trai; l doc theo huong yaw. */
  function boxCorners(x, y, l, w, yaw) {
    const c = Math.cos(yaw), s = Math.sin(yaw);
    return [[1, 1], [1, -1], [-1, -1], [-1, 1]].map(([a, b]) => {
      const dx = a * l / 2, dy = b * w / 2;
      return [x + dx * c - dy * s, y + dx * s + dy * c];
    });
  }

  function filterItems(items, f) {
    return items.filter((it) => (!f.severity || it.severity === f.severity) && (!f.issue || it.issues.includes(f.issue)));
  }

  return { SEV_ORDER, parseJobUrl, objectUrl, neededFrames, missingFrames,
           jobKey, frameNames, bytesToBase64, base64ToBytes, pool, runQc, filterItems,
           uiIdMap, uiIdOf, groupByFrame, objectKey, groupByObject, noteIssue, verdictKey, fpCases, fpLogCsv, fmtSeconds, mergeUiIds, pruneItems, resolvedByIssue, eventsCsv, deviationOf, verdictJson, actionOf,
           commonIssues, overview, fmtPct, nextStep, viewPath, bevMap, boxCorners, allowedPath,
           uploadFrames, missingGroup, proposeTrack, writeTrack, csrfToken, isExperimental };
});
