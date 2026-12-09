const DEFAULTS = { serverUrl: 'http://127.0.0.1:1836', token: '' };
const $ = (id) => document.getElementById(id);

function show(msg, cls) {
  const el = $('status');
  el.textContent = msg;
  el.className = cls || '';
}

const OLD_DEFAULT_URL = 'http://127.0.0.1:8766';       // cong cu cua ban truoc: tu doi sang cong moi

async function load() {
  const cfg = await chrome.storage.local.get(DEFAULTS);
  let migrated = false;
  if (cfg.serverUrl === OLD_DEFAULT_URL) {
    cfg.serverUrl = DEFAULTS.serverUrl;
    await chrome.storage.local.set({ serverUrl: cfg.serverUrl });
    migrated = true;
  }
  $('serverUrl').value = cfg.serverUrl;
  $('token').value = cfg.token;
  if (migrated) show('Đã tự đổi địa chỉ cũ (cổng 8766) sang ' + cfg.serverUrl + '.', 'ok');
  await check(migrated);                                 // tu kiem khi mo trang: dia chi / token con dung khong
}

/** Dan token tu clipboard (nut bam), luu va kiem tra luon. Neu trinh duyet chan thi dan bang Ctrl+V. */
async function pasteToken() {
  let text = '';
  try { text = await navigator.clipboard.readText(); } catch (e) { /* bi chan */ }
  const t = cleanToken(text);
  if (!/^[A-Za-z0-9_-]{16,}$/.test(t)) {
    return show('Clipboard không có token hợp lệ. Chạy scripts/copy_token.ps1 rồi thử lại, hoặc dán bằng Ctrl+V vào ô Token.', 'bad');
  }
  $('token').value = t;
  await test();
}

/** Chap nhan token dan thua: khoang trang, xuong dong, dau nhay, hoac ca dong "Token : xxx". */
function cleanToken(raw) {
  const m = String(raw || '').match(/[A-Za-z0-9_-]{16,}/g);
  return m ? m[m.length - 1] : String(raw || '').trim();
}

async function save() {
  const serverUrl = $('serverUrl').value.trim() || DEFAULTS.serverUrl;
  if (!/^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?\/?$/.test(serverUrl)) {
    show('Địa chỉ phải là http://127.0.0.1:PORT hoặc http://localhost:PORT (server chỉ chạy trên máy này).', 'bad');
    return false;
  }
  await chrome.storage.local.set({ serverUrl, token: cleanToken($('token').value) });
  show('Đã lưu.', 'ok');
  return true;
}

async function test() {
  if (!(await save())) return;
  await check(false);
}

async function check(keepMsg) {
  if (!keepMsg) show('Đang kiểm tra...');
  const h = await chrome.runtime.sendMessage({ type: 'qc-call', method: 'GET', path: '/health' });
  if (h.networkError) return show(h.networkError, 'bad');
  if (h.status !== 200) return show('Server trả về HTTP ' + h.status, 'bad');
  const noAuth = h.json.auth === false;                  // server chay --no-auth: khong can token
  if (!noAuth && !$('token').value.trim()) {
    return show('Server yêu cầu token. Chạy scripts/copy_token.ps1 rồi bấm "Dán token từ clipboard" (hoặc chạy server với --no-auth).', 'bad');
  }
  const f = await chrome.runtime.sendMessage({ type: 'qc-call', method: 'GET', path: '/frames?job=ping' });
  if (f.status === 401) return show('Server chạy (phiên bản ' + h.json.version + ') nhưng TOKEN SAI hoặc đã cũ (server được tạo lại). Chạy scripts/copy_token.ps1, bấm "Dán token từ clipboard".', 'bad');
  if (f.status !== 200) return show('Server trả về HTTP ' + f.status + ' khi kiểm tra token.', 'bad');
  show('Kết nối tốt' + (noAuth ? ' (server không yêu cầu token)' : '') + '. Server QC phiên bản ' + h.json.version + ', ' + h.json.classes.length + ' class tham chiếu.' +
       (h.json.meta_frames ? '\nCó ego pose cho ' + h.json.meta_frames + ' frame.' : '\nKhông có ego pose: bỏ qua kiểm tra hướng ngược.'), 'ok');
  showRules();
}

async function showRules() {
  const el = $('rules');
  const r = await chrome.runtime.sendMessage({ type: 'qc-call', method: 'GET', path: '/rules' });
  if (!r || r.status !== 200) { el.textContent = ''; return; }
  const R = r.json;
  const preset = (R.presets || []).find((p) => p.id === R.preset);
  const off = new Set(R.disabled || []);                 // tat trong bo luat dang dung (vd. n2_04c chi bat 4 kiem tra)
  const lines = ['Luật đang áp dụng (chỉ xem; sửa trong panel QC, tab Luật)',
    'Bộ luật: ' + (preset ? preset.name : 'tùy chỉnh') + (R.modified ? ' (đã chỉnh)' : '') + ' · Profile: ' + R.profile + ' · Ngưỡng: ' + R.config,
    'Nguồn kích thước: ' + (R.size_source === 'guideline' ? 'bảng guideline 4.3 ± sai số' : 'thống kê dữ liệu'), ''];
  const on = R.checks.filter((c) => !off.has(c.id) && c.enabled);
  lines.push('Đang bật (' + on.length + '/' + R.checks.length + ')');
  for (const c of R.checks) {
    const why = off.has(c.id) ? ' [tắt trong bộ luật]' : c.enabled ? '' : ' [tắt: cần ego pose]';
    lines.push((why ? '✖ ' : '✔ ') + c.name + ' (' + c.id + '): ' + c.rule + why);
  }
  el.textContent = lines.join('\n');
}

$('save').addEventListener('click', save);
$('test').addEventListener('click', test);
$('paste').addEventListener('click', pasteToken);
load();
