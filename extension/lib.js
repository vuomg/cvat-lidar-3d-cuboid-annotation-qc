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

  function csrfFromCookie(cookie) {
    const m = (cookie || '').split(';').map((s) => s.trim()).find((s) => s.startsWith('csrftoken='));
    return m ? decodeURIComponent(m.slice('csrftoken='.length)) : '';
  }

  /** Lien ket toi dung frame va chon dung doi tuong trong CVAT (serverID + type). */
  function objectUrl(origin, taskId, jobId, item) {
    const isTrack = item.kind === 'track';
    const id = isTrack ? item.track_id : item.shape_id;
    let url = `${origin}/tasks/${taskId}/jobs/${jobId}?frame=${item.frame}`;
    if (id !== null && id !== undefined) url += `&serverID=${id}&type=${isTrack ? 'track' : 'shape'}`;
    return url;
  }

  function isEmptyBody(b) {
    return !b || !((b.shapes && b.shapes.length) || (b.tracks && b.tracks.length) || (b.tags && b.tags.length));
  }

  /** Cac buoc PATCH can lam, theo thu tu an toan: xoa goi y cu -> cap nhat co -> tao goi y moi. */
  function planSteps(plan) {
    return ['delete', 'update', 'create'].filter((a) => !isEmptyBody(plan[a])).map((a) => ({ action: a, body: plan[a] }));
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
   * opts        : {jobId, origin, apply, policy, onProgress(msg)}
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
    let done = 0;
    await pool(todo, 4, async (idx) => {
      const bytes = await cvat.getBytes(`/api/jobs/${jobId}/data?type=frame&quality=original&number=${idx}`);
      const r = await server.call('PUT', `/frames/${idx}?job=${encodeURIComponent(key)}`, { bytes });
      if (r.status !== 200) throw new Error(`Nạp frame ${idx} thất bại: ${r.json && r.json.error ? r.json.error : r.status}`);
      done++;
      say(`Nạp point cloud ${done}/${todo.length}...`);
    });

    const body = { job: key, annotations: ann, labels, frame_names: names, apply: !!opts.apply,
                   apply_policy: opts.policy || 'conservative' };
    say('Server đang chạy QC...');
    let res = await server.call('POST', '/qc', { json: body });
    if (res.status === 200 && res.json.missing_frames && res.json.missing_frames.length) {
      throw new Error(`Server vẫn thiếu point cloud của frame: ${res.json.missing_frames.join(', ')}`);
    }
    if (res.status !== 200) throw new Error(`Server QC: ${res.json && res.json.error ? res.json.error : 'HTTP ' + res.status}`);
    return { result: res.json, meta, annotations: ann, labels, uploaded: todo.length };
  }

  /** Thuc hien ke hoach ghi nguoc bang PATCH. Dung o buoc loi dau tien va bao ro buoc nao. */
  async function applyPlan(cvat, jobId, plan, onProgress) {
    const steps = planSteps(plan);
    const done = [];
    for (const s of steps) {
      if (onProgress) onProgress(`Ghi vào CVAT: ${s.action}...`);
      try {
        await cvat.patchJson(`/api/jobs/${jobId}/annotations?action=${s.action}`, s.body);
      } catch (e) {
        const err = new Error(`Ghi vào CVAT thất bại ở bước "${s.action}" (đã xong: ${done.join(', ') || 'không'}): ${e.message}`);
        err.done = done;
        throw err;
      }
      done.push(s.action);
    }
    return done;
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

  /** Khoang tin cay Wilson 95% cho ty le k/n (giong cuboidqc/evaluation/precision.py); null khi n = 0. */
  function wilson(k, n) {
    if (n <= 0) return null;
    const z = 1.96, p = k / n, d = 1 + (z * z) / n;
    const c = (p + (z * z) / (2 * n)) / d;
    const h = (z * Math.sqrt((p * (1 - p)) / n + (z * z) / (4 * n * n))) / d;
    return [k === 0 ? 0 : Math.max(0, c - h), k === n ? 1 : Math.min(1, c + h)];
  }

  /** Ten loai co o dau mot ghi chu ("BOX_OFFSET: dich ..."); null neu khong co. */
  function noteIssue(note) {
    const m = /^([A-Z][A-Z_]+):/.exec(String(note || ''));
    return m ? m[1] : null;
  }

  const verdictKey = (token, issue) => token + '|' + issue;

  /** Tong ket duyet co: moi (box, loai co) mot phan quyet 'ok' (co that) hoac 'fp' (bao nham). Chua duyet thi khong tinh vao ty le. */
  function verdictSummary(items, verdicts) {
    const by = new Map();
    let yes = 0, no = 0, total = 0;
    for (const it of items) {
      const seen = new Set();
      for (const n of it.notes || []) {
        const issue = noteIssue(n);
        if (!issue || seen.has(issue)) continue;
        seen.add(issue);
        total++;
        const e = by.get(issue) || { issue, yes: 0, no: 0, total: 0 };
        e.total++;
        const v = verdicts[verdictKey(it.token, issue)];
        if (v === 'ok') { e.yes++; yes++; } else if (v === 'fp') { e.no++; no++; }
        by.set(issue, e);
      }
    }
    const issues = [...by.values()].sort((a, b) => a.issue.localeCompare(b.issue)).map((e) => {
      const n = e.yes + e.no;
      return { ...e, n, p: n ? e.yes / n : null, ci: wilson(e.yes, n) };
    });
    return { issues, yes, no, total, reviewed: yes + no };
  }

  const csvCell = (v) => {
    const s = v === null || v === undefined ? '' : String(v);
    return /[",\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  };

  /** CSV ket qua duyet: moi dong mot (box, loai co), kem phan quyet (ok / fp / de trong neu chua duyet). */
  function verdictCsv(jobId, items, verdicts, uiIds) {
    const rows = [['job', 'frame', 'object_id', 'track_id', 'class', 'issue', 'severity', 'verdict', 'note']];
    for (const it of items) {
      const done = new Set();
      for (const n of it.notes || []) {
        const issue = noteIssue(n);
        if (!issue || done.has(issue)) continue;
        done.add(issue);
        const cid = uiIdOf(uiIds, it);
        rows.push([jobId, it.frame, cid === null ? '' : cid, it.track_id === null || it.track_id === undefined ? '' : it.track_id,
                   it.label, issue, it.severity, verdicts[verdictKey(it.token, issue)] || '', n]);
      }
    }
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

  /** JSON ket qua: moi (box, loai co) mot muc, kem `deviation` (lech ve cai gi) va phan quyet (ok / fp / null neu chua duyet). */
  function verdictJson(jobId, items, verdicts, uiIds) {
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
          verdict: verdicts[verdictKey(it.token, issue)] || null,
          deviation: deviationOf(n), note: n,
        });
      }
    }
    return JSON.stringify({ job: jobId, flags }, null, 2) + '\n';
  }

  /** Viec can lam cho mot ghi chu cua 4 rule cua de (mot cau ngan); null voi rule khac. */
  function actionOf(note, uiIds) {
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

  /** Dong tom tat o chan panel. */
  function footText(r) {
    return `${r.summary.flagged} mục xem \u2022 +${r.stats.suggestions} box gợi ý`;
  }

  /** Viec tiep theo sau khi quet. Chi muc ERROR moi chan: 1 = con loi chua xem, 2 = con loi that phai sua roi quet lai, 3 = nop duoc. */
  function nextStep(items, verdicts) {
    let todo = 0, fix = 0, warnings = 0;
    for (const it of items) {
      for (const issue of new Set((it.notes || []).map(noteIssue).filter(Boolean))) {
        const v = verdicts[verdictKey(it.token, issue)];
        if (it.severity !== 'ERROR') warnings++;
        else if (v === 'ok') fix++;
        else if (v !== 'fp') todo++;
      }
    }
    return { step: todo ? 1 : fix ? 2 : 3, todo, fix, warnings };
  }

  function filterItems(items, f) {
    return items.filter((it) => (!f.severity || it.severity === f.severity) && (!f.issue || it.issues.includes(f.issue)));
  }

  return { SEV_ORDER, parseJobUrl, csrfFromCookie, objectUrl, isEmptyBody, planSteps, neededFrames, missingFrames,
           jobKey, frameNames, bytesToBase64, base64ToBytes, pool, runQc, applyPlan, filterItems,
           uiIdMap, uiIdOf, groupByFrame, objectKey, groupByObject, wilson, noteIssue, verdictKey, verdictSummary, verdictCsv, deviationOf, verdictJson, actionOf,
           commonIssues, footText, nextStep };
});
