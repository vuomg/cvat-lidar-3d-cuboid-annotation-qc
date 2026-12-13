"""Kiem tra dot bien (mutation): pha code co chu dich, test suite phai bat duoc.

  python tests/mutation_check.py
Chay tren BAN SAO cua thu muc du an, khong sua file that.
"""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

MUTATIONS = [
    ("cuboidqc/core/qc.py", "return math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))",
     "return math.atan2(2 * (w * z - x * y), 1 - 2 * (y * y + z * z))", "dau cua yaw_of"),
    ("cuboidqc/core/qc.py", "dz = min(za1, zb1) - max(za0, zb0)", "dz = 1.0", "bo qua chong theo truc z"),
    ("cuboidqc/core/qc.py", "if diff >= math.radians(HEADING_FLIP_DEG):", "if diff > math.radians(HEADING_FLIP_DEG) + 0.5:",
     "nguong huong lech"),
    ("cuboidqc/core/qc.py", "if n >= thr:\n        return None", "if n > thr:\n        return None", "bien nguong LiDAR (>= thanh >)"),
    ("cuboidqc/core/qc.py", "if med < MIN_EXPECTED_MEDIAN:", "if False:", "bo dieu kien trung vi qua thap"),
    ("cuboidqc/core/boxfit.py", "m &= (owner == -1) | (owner == idx)", "pass", "bo loc diem cua box khac"),
    ("cuboidqc/core/boxfit.py", "P[:, 2] >= cz - h / 2 + GROUND_CLEAR", "P[:, 2] >= cz - h / 2 - 5", "bo loc mat dat"),
    ("cuboidqc/core/boxfit.py", "if res[\"compact\"] < qc.FIT_MIN_COMPACT:", "if False:", "bo loc do gon (tuong / le duong)"),
    ("cuboidqc/cvat/adapter.py", "rz = c[\"yaw_sign\"] * (yaw - c[\"yaw_offset\"])", "rz = yaw - c[\"yaw_offset\"]", "dau yaw trong quy uoc CVAT"),
    ("cuboidqc/cvat/adapter.py", "qmul(ego_q, rotation)", "qmul(rotation, ego_q)", "thu tu nhan quaternion ego"),
    ("cuboidqc/cvat/adapter.py", "lst.sort(key=lambda x: refs[x[\"token\"]][\"frame\"])", "pass", "sap xep track theo frame"),
    ("cuboidqc/cvat/runner.py", "vel_yaw - ego_yaw.get(fr, 0.0)", "vel_yaw", "goi y huong khong tru yaw cua ego"),
    ("cuboidqc/core/fixes.py", "if len(others) < min_others:\n        return None", "if len(others) < 0:\n        return None", "resize theo track khong can du frame"),
    ("cuboidqc/server/app.py", "return bool(token) and hmac.compare_digest(given.encode(), token.encode())", "return True", "server: bo xac thuc token"),
    ("cuboidqc/server/app.py", "if missing and not req.get(\"allow_missing\"):", "if False:", "server: bo bao thieu frame"),
    ("cuboidqc/server/app.py", "if origin and origin in allow_origins:", "if origin:", "server: CORS mo cho moi origin"),
    ("cuboidqc/server/app.py", "while self.size > self.max_bytes and len(self.data) > 1:", "while False:", "server: cache khong gioi han"),
    ("extension/lib.js", "if (s.type === 'cuboid' && !s.outside) used.add(s.frame);\n    for", "if (s.type === 'cuboid') used.add(s.frame);\n    for", "JS: frame can nap (bo outside)"),
    ("extension/lib.js", "while (failed === null) {", "while (true) {", "JS: pool tiep tuc sau khi co loi"),
    ("extension/lib.js", "let i = (ann.tags || []).length;", "let i = 0;", "JS: ID CVAT khong dem tags"),
    ("extension/lib.js", "for (const t of ann.tracks || []) { i++;", "for (const t of ann.tracks || []) { i += 2;", "JS: ID CVAT cua track sai"),
    ("extension/lib.js", "return [...by.keys()].sort((a, b) => a - b)", "return [...by.keys()]", "JS: nhom frame khong sap tang dan"),
    ("extension/lib.js", "return new Array(start).fill('').concat", "return new Array(0).fill('').concat", "JS: dem ten frame khi job bat dau > 0"),
    ("cuboidqc/core/fixes.py", "if abs(diff_deg - 180) <= 30:", "if abs(diff_deg - 180) <= -1:", "goi y lat 180"),
    # --- luat theo guideline ---
    ("cuboidqc/core/qc.py", "return [i for i in range(1, n) if bad(i) and not (i >= 2 and spike(i - 1))]", "return [i for i in range(1, n) if bad(i)]", "guideline: mui nhon bi bao hai lan"),
    ("cuboidqc/core/qc.py", "if round(span) > MAX_OCCLUDED_FRAMES:", "if round(span) >= MAX_OCCLUDED_FRAMES:", "guideline: bien che > 6 frame"),
    ("cuboidqc/core/qc.py", "if d > limit + SCOPE_MARGIN_M:", "if d > limit:", "guideline: sai so pham vi"),
    ("cuboidqc/core/qc.py", "if SIZE_SOURCE == \"guideline\" and guideline.size_range_wlh(cat):", "if False:", "guideline: khong dung bang kich thuoc"),
    ("cuboidqc/core/qc.py", "if RIDER_INSIDE_BOX and (g1, g2) in RIDER_PAIRS:\n            continue", "if False:\n            continue", "guideline: nguoi ngoi tren xe van duoc coi la cap hop le"),
    ("cuboidqc/core/guideline.py", "        l, w = w, l\n", "        pass\n", "guideline: barrier hoan doi canh dai/ngan"),
    ("cuboidqc/core/guideline.py", "pad = lambda r: (r[0] * (1 - tol), r[1] * (1 + tol))", "pad = lambda r: r", "guideline: sai so cho phep +-5%/10%"),
    ("cuboidqc/core/fixes.py", "\"kind\": \"resize\", \"basis\": \"track_lock\"", "\"kind\": \"resize\", \"basis\": \"track\"", "guideline: khoa kich thuoc bi tu dong ap dung"),
    ("cuboidqc/cvat/runner.py", "r[1] in job[\"refs\"] and r[3] not in off]", "r[1] in job[\"refs\"]]", "luat: checker da tat van hien trong ket qua"),
    ("cuboidqc/core/rules.py", "if not out[lo] < out[hi]:", "if out[lo] > out[hi]:", "luat: nguong canh bao bang nguong loi duoc chap nhan"),
    ("cuboidqc/core/rules.py", "if not (lo <= v <= hi):", "if not (lo <= v):", "luat: khong kiem can tren"),
    ("cuboidqc/core/rules.py", "if isinstance(v, bool) or not isinstance(v, (int, float)):", "if not isinstance(v, (int, float)):", "luat: true duoc chap nhan nhu so"),
    ("cuboidqc/core/rules.py", "\"off\": sorted(self.disabled), ", "", "luat: ma phien ban khong tinh checker da tat"),
    ("cuboidqc/cvat/runner.py", "if g and src == \"guideline\":", "if False:", "luat: sua guideline.json khong co hieu luc"),
    ("cuboidqc/server/app.py", "if p.get(\"config\"):", "if False:", "bo luat: doi bo luat khong ap config"),
    ("cuboidqc/core/qc.py", "check_heading(anns_motion or anns, cats, sample_ts) if motion_valid else []", "check_heading(anns_motion or anns, cats, sample_ts)", "he ego: van bao HEADING_REVERSED khi khong co ego pose"),
    ("cuboidqc/cvat/runner.py", "motion_valid=job[\"anns_global\"] is not None", "motion_valid=True", "he ego: runner khong truyen motion_valid"),
    ("cuboidqc/core/qc.py", "(not items[i][0].get(\"occluded\", False), pts[i], -d(items[i][0]), -i)", "(pts[i], -d(items[i][0]), -i)", "khoa size: keyframe chuan khong uu tien box khong bi che"),
    ("cuboidqc/core/qc.py", "if BAD_SIZE_REFERENCE_ONLY and a[\"token\"] in non_ref:", "if False:", "khoa size: BAD_SIZE van bao ca frame khong phai keyframe chuan"),
    ("cuboidqc/core/qc.py", "        if majority:", "        if False:", "khoa size: keyframe chuan lech da so van khang dinh ERROR"),
    ("cuboidqc/core/qc.py", "return max(range(len(items)), key=lambda i: (not items", "return min(range(len(items)), key=lambda i: (not items", "khoa size: chon keyframe it diem nhat lam moc"),
    ("cuboidqc/server/app.py", "if headers.get(\"X-QC-Client\") != CLIENT_ID:", "if False:", "no-auth: khong doi header rieng cua extension"),
    ("cuboidqc/server/app.py", "if _host_name(headers.get(\"Host\") or \"\") not in LOCAL_HOSTS:", "if False:", "no-auth: khong kiem Host (DNS rebinding)"),
    ("cuboidqc/server/app.py", "return origin is None or origin.startswith((\"chrome-extension://\", \"moz-extension://\"))", "return True", "no-auth: nhan ca Origin cua trang web"),
    ("cuboidqc/core/rules.py", "return self.disabled != self.default_disabled or current_values() != self.defaults", "return bool(self.disabled) or current_values() != self.defaults", "bo luat: checker tat san bi coi la da chinh"),
    ("cuboidqc/core/rules.py", "sorted(self.default_disabled ^ toggled)", "sorted(toggled)", "bo luat: nap lai file bo qua checker tat san cua bo luat"),
    ("cuboidqc/server/app.py", "self.ruleset.rebase(pid, self.preset_disabled, self.preset_frame)", "self.ruleset.rebase(pid, (), self.preset_frame)", "bo luat: doi bo luat khong ap checker tat san"),
    ("cuboidqc/core/fixes.py", "        if fit:             #", "        if False:             #", "box khop class khac van bi goi y keo ve kich thuoc class hien tai"),
    ("cuboidqc/cvat/adapter.py", "qmul(quat_from_yaw(-phi), rotation)", "rotation", "he toa do: khong xoay huong sang he xe"),
    ("cuboidqc/cvat/adapter.py", "c, s = math.cos(-phi), math.sin(-phi)", "c, s = math.cos(phi), math.sin(phi)", "he toa do: xoay vi tri sai chieu"),
    ("cuboidqc/server/app.py", "frame_front_deg=rulemod.FRONT_ANGLE[self.ruleset.frame[\"front_axis\"]])", "frame_front_deg=0.0)", "he toa do: bo qua thiet lap mui xe"),
    ("cuboidqc/cvat/runner.py", "job = ca.load_job(annotations, labels_by_id, frames, convention=convention)", "job = ca.load_job(annotations, labels_by_id, frames)", "he toa do: runner khong truyen quy uoc"),
    ("cuboidqc/core/rules.py", "if out[\"front_axis\"] not in FRONT_ANGLE:", "if False:", "he toa do: chap nhan truc mui xe khong hop le"),
    ("cuboidqc/core/ground.py", "if abs(gap) <= qc.GROUND_TOL_M:", "if abs(gap) <= qc.GROUND_TOL_M + 1:", "day box: bo qua sai so cho phep"),
    ("cuboidqc/core/ground.py", "return (\"ERROR\" if abs(gap) > qc.GROUND_ERR_M else \"WARNING\"), info", "return \"WARNING\", info", "day box: khong bao ERROR khi lech lon"),
    ("cuboidqc/core/ground.py", "bottom = a[\"translation\"][2] - a[\"size\"][2] / 2", "bottom = a[\"translation\"][2] + a[\"size\"][2] / 2", "day box: tinh nham day thanh dinh"),
    ("cuboidqc/core/ground.py", "np.percentile(low, 90) - np.percentile(low, 10) > qc.GROUND_FLAT_M", "np.percentile(low, 90) - np.percentile(low, 10) > 99", "day box: van ket luan tren mat dat gap ghenh"),
    ("cuboidqc/core/ground.py", "np.abs(z_all - prior_z) <= qc.GROUND_WINDOW_M", "np.abs(z_all - prior_z) <= 99", "day box: khong loc diem dat theo do cao thiet lap"),
    ("cuboidqc/server/app.py", "qcrules.GROUND_Z = self.ruleset.frame[\"ground_z\"]", "pass", "day box: khong dung do cao mat dat da thiet lap"),
    ("cuboidqc/server/app.py", "gs[\"skipped\"] / total > 0.5", "gs[\"skipped\"] / total > 2", "day box: im lang khi bo qua phan lon box"),
    ("cuboidqc/core/ground.py", "if int(np.sum(z_all < prior_z - qc.GROUND_WINDOW_M)) >= qc.GROUND_MIN_PTS:", "if False:", "day box: z thiet lap sai van doan mat dat (bao chim nham)"),
    ("cuboidqc/core/ground.py", "        if qc.GROUND_AUTO:", "        if False:", "day box: khong uoc luong mat dat tu point cloud"),
    ("cuboidqc/server/app.py", "if abs(zmed - qcrules.GROUND_Z) > 0.5:", "if abs(zmed - qcrules.GROUND_Z) > 99:", "day box: khong bao z mat dat thuc te khac thiet lap"),
    ("cuboidqc/core/boxfit.py", "if res[\"above_best\"] >= qc.FIT_ABOVE_PTS and res[\"above_best\"] > 3 * res[\"above_cur\"] + 5:", "if False:", "box_offset: van bao khi cho de nghi dich toi nam duoi tuong"),
    ("cuboidqc/core/boxfit.py", "above_best = int(((np.abs(ua - du) <= l / 2) & (np.abs(va - dv) <= w / 2)).sum())", "above_best = 0", "box_offset: khong dem diem cao hon noc o cho de nghi"),
    ("cuboidqc/core/boxfit.py", "(P[:, 2] > top + 0.3)", "(P[:, 2] > top - 99)", "box_offset: dem ca diem cua chinh xe la ket cau cao"),
    ("extension/lib.js", "return /[\",\\n\\r]/.test(s) ? '\"' + s.replace(/\"/g, '\"\"') + '\"' : s;", "return s;", "JS: CSV khong escape dau phay / ngoac kep"),
    ("cuboidqc/evaluation/pilot_kit.py", "keep = [r for r in rows if r[\"task\"] != a.task]", "keep = []", "pilot: reset xoa vong cham cua task khac"),
    ("cuboidqc/evaluation/pilot_kit.py", "need = ACCEPT_INJECTED if (key, frame) in bad_shape else ACCEPT_UNCHANGED", "need = ACCEPT_UNCHANGED", "pilot: loi chen chua sua van duoc nhan (nguong box dung)"),
    ("cuboidqc/evaluation/pilot_kit.py", "if qc.angle_diff(qc.yaw_of(g[\"rotation\"]), qc.yaw_of(c[\"rotation\"])) > math.pi / 2:", "if False:", "pilot: IoU khong phan biet box bi lat 180 do"),
    ("cuboidqc/evaluation/pilot_kit.py", "\"rounds_returned\": first_ok if first_ok is not None else len(rs)", "\"rounds_returned\": (first_ok + 1) if first_ok is not None else len(rs)", "pilot: dem sai so vong bi tra lai"),
    ("cuboidqc/core/fixes.py", "if out.get(k, {}).get(\"kind\") != \"delete\":", "if True:", "fix: cap chong nhau sau ghi de goi y xoa box trung"),
    ('cuboidqc/evaluation/pilot_kit.py', 'return neutral, injected\n', 'return neutral, [i for i in injected if i["expect_issue"] in PILOT_ISSUES]\n', 'pilot: bo loi ngoai 4 rule (thien vi tool)'),
    ('cuboidqc/evaluation/pilot_kit.py', ', "done": first_ok is not None}', ', "done": True}', 'pilot: task chua duoc nhan van vao bang so sanh'),
    ('cuboidqc/evaluation/pilot_kit.py', 'for p in plan_rows if not (p["task"] in stats and stats[p["task"]]["done"])]', 'for p in plan_rows if p["task"] not in stats]', 'pilot: task nop roi chua nhan bi bo khoi danh sach chua xong'),
    ('cuboidqc/evaluation/pilot_kit.py', 'if rel == "injected.json":', 'if False:', 'pilot: goi cho nguoi lam de lo dap an'),
    ('cuboidqc/evaluation/pilot_kit.py', 'if r["annotator"] == a.annotator]', 'if True]', 'pilot: goi chua task cua nguoi khac'),
    ('cuboidqc/evaluation/pilot_kit.py', 'if task in started and float(started[task]) != float(t):', 'if False:', 'pilot: gop de ghi de gio bat dau'),
    ('cuboidqc/evaluation/pilot_kit.py', 'k = (r["task"], r["round"])', 'k = (r["task"], r["round"], src)', 'pilot: gop lai nhan doi lan nop'),
    ('cuboidqc/evaluation/pilot_kit.py', '"rule" if found in PILOT_ISSUES else "other"', '"rule"', 'pilot: khong tach loi ngoai 4 rule'),
    ('cuboidqc/evaluation/pilot_kit.py', 'if len(set(names)) != len(names):', 'if False:', 'pilot: trung ten frame khong bi chan'),
    ('cuboidqc/server/app.py', 'rulemod.set_value(key, value)', 'pass', 'bo luat: bo qua nguong rieng cua preset'),
    ('cuboidqc/evaluation/pilot_kit.py', 'if a.task in d:', 'if False:', 'pilot: bam gio lan hai ghi de gio bat dau'),
    ('cuboidqc/evaluation/pilot_kit.py', 'total = round(max(0.0, (s["t_last"] - t0) / 60.0), 1)', 'total = minutes', 'pilot: thoi gian tong chi tinh toi lan nop dau'),
    ('extension/lib.js', 'if (info.qcRuns > 0) rows.push', 'if (false) rows.push', 'JS: log khong ghi thoi gian QC'),
    ('extension/lib.js', "if (s < 0.05) return '<0,1 s';", "if (false) return '<0,1 s';", 'JS: thoi gian QC qua ngan hien 0,0 s'),
    ('cuboidqc/evaluation/pilot_kit.py', 'if c.job_exists(tasks[r["task"]]["job_id"]):', 'if True:', 'pilot: task da xoa tren CVAT van bi bo qua'),
    ('extension/lib.js', 'if (!base) return fresh;', 'return fresh;', 'JS: ID doi tuong tinh lai theo vi tri sau khi xoa box'),
    ('extension/lib.js', 'return !!t && (t.shapes || []).some((s) => s.frame === it.frame && !s.outside);', 'return !!t;', 'JS: box da xoa van con muc QC'),
    ('cuboidqc/evaluation/usage_report.py', 'elif e == "flag" and _run_of(r) == first:', 'elif e == "flag":', 'usage: dem co o moi lan chay thay vi lan dau'),
    ('cuboidqc/evaluation/usage_report.py', '(marked.add if e == "fp" else marked.discard)(key)', 'marked.add(key)', 'usage: bo danh dau bao nham van tinh'),
    ('cuboidqc/cvat/gate.py', 'if not has_pose:', 'if False:', 'gate: thieu ego pose van PASS'),
    ('cuboidqc/cvat/gate.py', 'return all(n in have for n in names if n)', 'return True', 'gate: coi nhu du ego pose'),
    ('cuboidqc/cvat/gate.py', 'res = cj.run(client, job_id, None, meta if pose else None, preset=PRESET)', 'res = cj.run(client, job_id, None, meta if pose else None)', 'gate: khong dung bo luat cua de'),
    ("extension/lib.js", "else if (verdicts[verdictKey(it.token, issue)] !== 'fp') todo++;", "else todo++;", "JS: co bao nham van chan viec nop"),
    ("extension/lib.js", "if (verdicts[key] === 'fp') out.push", "if (verdicts[key]) out.push", "JS: log lay ca co khong phai bao nham"),
    ("extension/lib.js", "(/^[=+\-@]/.test(String(v || '')) ? \"'\" + v : v || '')", "(v || '')", "JS: ghi chu thanh cong thuc Excel"),
    ("extension/lib.js", "if (verdicts[verdictKey(it.token, issue)] === 'fp') { row.fp++; fp++; }", "if (false) { row.fp++; fp++; }", "JS: tong quan dem co bao nham vao can sua"),
    ("extension/lib.js", "rate: cuboids ? boxes / cuboids : 0", "rate: boxes / cuboids", "JS: ti le box co co NaN khi job rong"),
    ("extension/lib.js", "if (it.kind === 'missing') return true;", "", "JS: dong bo bo mat muc thieu box"),
    ("extension/lib.js", "const boxes = r.items.length - missing;", "const boxes = r.items.length;", "JS: muc thieu box tinh vao ti le box co co"),
    ("cuboidqc/core/missing.py", "box = dict(a, **{k: a[k] + r * (b[k] - a[k]) for k in (\"x\", \"y\", \"z\")})", "box = a",
     "box thieu: khong noi suy vi tri giua keyframe"),
    ("cuboidqc/core/missing.py", "if s.get(\"outside\"):\n                continue\n            nxt", "nxt", "box thieu: keyframe outside van che"),
    ("cuboidqc/core/missing.py", "if used[j] or m in members:", "if used[j]:", "box thieu: mot model bo nhieu phieu"),
    ("cuboidqc/core/missing.py", "min_votes = min(MIN_VOTES if min_votes is None else min_votes, len(dets_by_model))",
     "min_votes = MIN_VOTES if min_votes is None else min_votes", "box thieu: so phieu can vuot so model -> khong bao gi bao"),
    ("cuboidqc/core/missing.py", "min_pts = MIN_PTS if min_pts is None else min_pts", "min_pts = 5 if min_pts is None else min_pts",
     "box thieu: bo qua so diem chinh trong the Luat"),
    ("cuboidqc/core/rules.py", "    return v[sub] if sub else v", "    return v", "luat: doc ca dict thay vi nguong cua mot model"),
    ("cuboidqc/core/missing.py", "P = P[(np.abs(P[:, 0] - x) <= r) & (np.abs(P[:, 1] - y) <= r)]", "P = P[np.abs(P[:, 0] - x) <= r]",
     "khung nhin: chi cat theo x"),
    ("cuboidqc/server/app.py", '"near": missing.near_boxes(boxes.get(r["frame"], []), x, y)', '"near": []',
     "khung nhin: khong gui box da gan xung quanh"),
    ("extension/lib.js", "px: (x, y) => [size / 2 - (y - cy) * scale,", "px: (x, y) => [size / 2 + (y - cy) * scale,",
     "khung nhin: lat trai phai"),
    ("extension/lib.js", "return [x + dx * c - dy * s, y + dx * s + dy * c];", "return [x + dx * c + dy * s, y + dx * s + dy * c];",
     "khung nhin: xoay goc box sai"),
    ("extension/lib.js", r"|qc|propose|view)(\?.*)?$/;", r"|qc|propose|view)(\?.*)?/;", "service worker: cho duong dan bat dau bang ten hop le"),
    ("cuboidqc/core/missing.py", "        if abs(d) > math.pi / 2:", "        if False:", "them box: khong giu mot chieu mui xe"),
    ("cuboidqc/core/missing.py", "    if shapes[-1][\"frame\"] + 1 < n_frames:", "    if False:", "them box: track keo toi het job"),
    ("cuboidqc/core/missing.py", "l, w, h = (float(np.median([it[\"box\"][k] for it in rows])) for k in (3, 4, 5))",
     "l, w, h = (float(rows[0][\"box\"][k]) for k in (3, 4, 5))", "them box: kich thuoc lay frame dau thay vi trung vi"),
    ("cuboidqc/server/app.py", 'return {"ok": not any(i["severity"] == "ERROR" for i in mine),', 'return {"ok": True,',
     "them box: van cho ghi khi QC bao loi"),
    ("cuboidqc/server/app.py", "qcrules.DISABLED_CHECKS = user_off - set(PROPOSE_CHECKS)", "qcrules.DISABLED_CHECKS = user_off",
     "them box: QC truoc khi ghi theo luat dang tat"),
    ("cuboidqc/server/app.py", "            finally:\n                qcrules.DISABLED_CHECKS = user_off", "            finally:\n                pass",
     "them box: bat luat cho QC truoc khi ghi roi khong tra lai"),
    ("extension/lib.js", "if (attempt) throw new Error(`Server vẫn thiếu point cloud", "if (attempt > 5) throw new Error(`Server vẫn thiếu point cloud",
     "them box: hoi lai server mai khi thieu frame"),
    ("extension/lib.js", "return m ? decodeURIComponent(m[1]) : '';", "return m ? m[1] : '';", "them box: ma CSRF chua giai ma"),
    ("extension/lib.js", "return EXPERIMENTAL.has(issue);", "return true;", "nhan thu nghiem: gan cho moi kiem tra"),
    ("cuboidqc/server/app.py", "        rulemod.reset_module_defaults()", "        pass",
     "luat: doi bo luat van giu tham so box thieu da chinh"),
    ("cuboidqc/core/missing.py", "if c[\"votes\"] < min_votes or covered(c, boxes):", "if covered(c, boxes):", "box thieu: bo nguong so phieu"),
    ("cuboidqc/core/missing.py", " or _inside_footprint(c[\"x\"], c[\"y\"], b):\n            return True", ":\n            return True",
     "box thieu: tam trong box dai (bus) van bao thieu"),
    ("cuboidqc/core/missing.py", "& (dz >= -c[\"h\"] / 2 + GROUND_SKIP_M))", "& (dz >= -c[\"h\"] / 2))", "box thieu: dem ca diem mat dat"),
    ("cuboidqc/evaluation/run_detector.py", "yaw = (b[6] + yaw0 + math.pi)", "yaw = (b[6] + math.pi)", "detector: quen xoay huong LiDAR -> ego"),
]


def main():
    survived = []
    for fname, old, new, label in MUTATIONS:
        with tempfile.TemporaryDirectory() as tmp:
            dst = os.path.join(tmp, "p")
            shutil.copytree(ROOT, dst, ignore=shutil.ignore_patterns("data", "__pycache__", "node_modules", ".qc_token", ".cvat_login.xml"))
            path = os.path.join(dst, fname)
            with open(path, encoding="utf-8") as f:
                src = f.read()
            if old not in src:
                print("?? khong tim thay doan can pha: %s / %s" % (fname, label))
                survived.append(label + " (khong ap dung duoc)")
                continue
            with open(path, "w", encoding="utf-8") as f:
                f.write(src.replace(old, new, 1))
            if fname.endswith(".js"):
                cmd = ["node", "--test", "extension/test/lib.test.js"]
            else:
                cmd = [sys.executable, "-m", "unittest", "discover", "-s", "tests"]
            r = subprocess.run(cmd, cwd=dst, capture_output=True, text=True, shell=(os.name == "nt" and cmd[0] == "node"))
            killed = r.returncode != 0
            print("%s  %s" % ("BI BAT   " if killed else "SONG SOT ", label))
            if not killed:
                survived.append(label)
    print("\n%d/%d dot bien bi test bat" % (len(MUTATIONS) - len(survived), len(MUTATIONS)))
    sys.exit(1 if survived else 0)


if __name__ == "__main__":
    main()
