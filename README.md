# cvat-lidar-3d-cuboid-annotation-qc

> **Quality control for 3D LiDAR cuboid annotations.** Detects wrong heading, size, position offset, duplicate boxes and
> boxes with too few LiDAR points; suggests fixes; integrates with [CVAT](https://github.com/cvat-ai/cvat) through a browser
> extension. Developed and tested on nuScenes (project N2-04C: *QC cuboid 3D*).
> Keywords: CVAT, LiDAR, point cloud, 3D cuboid, annotation quality, label error detection, nuScenes.

Công cụ kiểm tra chất lượng nhãn **cuboid 3D** trên point cloud LiDAR: tìm box sai hướng, sai kích thước, chồng nhau hoặc quá ít
điểm, gợi ý sửa, và dùng trực tiếp trong CVAT (nút **QC** do extension thêm vào trang job). Tool **chỉ đánh dấu và gợi ý**, không sửa hay xoá box nào:
người làm tự sửa trong CVAT. Ngoại lệ duy nhất: nút **Thêm box vào CVAT** ở mục thiếu box (thêm một track mới sau khi người dùng xác nhận).

**Phạm vi dữ liệu: nuScenes.** Mọi số đo, ngưỡng mặc định (`configs/profile_nuscenes.json`, `config_nuscenes.json`), dữ liệu demo và pilot đều
dựng từ **nuScenes v1.0-mini** (8 class quy về taxonomy của guideline, ego pose có sẵn). Dữ liệu khác (ví dụ VinFast) chỉ là tùy chọn
ngoài phạm vi đề, chưa được đo.

**Cài đặt và chạy:** xem [`SETUP.md`](SETUP.md). **Guideline:** [`docs/GUIDELINE_COVERAGE.md`](docs/GUIDELINE_COVERAGE.md) (đối chiếu với guideline V1), [`docs/GUIDELINE_PILOT.md`](docs/GUIDELINE_PILOT.md) (guideline dùng trong pilot). **Trạng thái:** chạy được từ đầu đến cuối trên CVAT 2.81.1 và nuScenes Mini;
chưa có pilot với annotator thật (xem [Giới hạn](#giới-hạn-quan-trọng)).

## Đúng yêu cầu đề tài N2-04C

Đề yêu cầu *"đánh dấu cuboid có quá ít điểm LiDAR bên trong, kích thước phi lý theo class, cuboid chồng nhau, hướng ngược chiều di chuyển"*,
trên **dữ liệu nuScenes**, đo bằng **số vòng bị trả lại** và **IoU 3D** trước/sau khi dùng tool (baseline → pilot). Bộ luật **mặc định `n2_04c`** của repo
bật đúng bốn kiểm tra đó:

| Yêu cầu của đề | Checker mặc định |
|---|---|
| Quá ít điểm LiDAR bên trong | `LOW_LIDAR_PTS` |
| Kích thước phi lý theo class | `BAD_SIZE` |
| Cuboid chồng nhau | `OVERLAP` |
| Hướng ngược chiều di chuyển | `HEADING_REVERSED` (cần ego pose, nuScenes có sẵn) |

Các kiểm tra còn lại bên dưới (`BOX_OFFSET`, khóa kích thước theo track, yaw nhảy, phạm vi, che quá lâu, đáy chạm đất) là **phần mở rộng**,
tắt sẵn trong bộ mặc định và bật thêm được trong form "Luật đang áp dụng". Bộ `vinfast_test` ("Test data VinFast", bảng kích thước theo guideline docx)
và hệ trục riêng của dữ liệu VinFast là **tùy chọn ngoài phạm vi của đề**; việc xử lý dữ liệu VinFast do nhóm làm riêng.
Hai chỉ số của đề (vòng bị trả lại, IoU 3D) đo bằng **pilot nhỏ** ([`docs/PILOT_MINI.md`](docs/PILOT_MINI.md): 4 người, 8 cảnh nuScenes có lỗi chèn, 16 task,
reviewer tự động; mỗi người chạy CVAT trên máy mình). Cách chạy: [`docs/HUONG_DAN_PILOT.md`](docs/HUONG_DAN_PILOT.md) (người chạy pilot),
[`docs/HUONG_DAN_THANH_VIEN.md`](docs/HUONG_DAN_THANH_VIEN.md) (người làm task). **Chưa có số đo thật** cho đến khi nhóm chạy pilot.

## Các checker

| Issue | Phát hiện |
|---|---|
| `LOW_LIDAR_PTS` | Quá ít điểm LiDAR so với class và khoảng cách (box bị che nhiều chỉ là `INFO`) |
| `BAD_SIZE` | Kích thước ngoài khoảng P1–P99 của class (hoặc khoảng định sẵn khi ít mẫu) |
| `OVERLAP` | IoU 3D hoặc tỉ lệ chứa nhau vượt ngưỡng (có danh sách cặp class hợp lệ, ví dụ người + xe đạp) |
| `HEADING_REVERSED` | Hướng box lệch ≥ 120° so với hướng di chuyển (cần ego pose) |
| `BOX_OFFSET` (mở rộng) | Dịch box ±1,5 m thấy chỗ chứa nhiều điểm hơn hẳn, bỏ điểm của box khác và vật dài như tường (cần numpy) |

Mỗi cờ có mức `ERROR` / `WARNING`, ghi chú lý do và (nếu có) **gợi ý sửa**: lật hướng, kích thước theo trung vị của track hoặc
của class, dịch box.

### Luật theo guideline gán nhãn (3D Cuboid Annotation Guideline V1)
Không thuộc bộ mặc định `n2_04c`: các luật này nằm trong bộ `vinfast_test` (chọn trong extension hoặc `--preset`).
Đối chiếu từng hạng mục reviewer trong [`docs/GUIDELINE_COVERAGE.md`](docs/GUIDELINE_COVERAGE.md).

| Issue | Luật guideline | Phát hiện |
|---|---|---|
| `BAD_SIZE` | Bảng kích thước tham chiếu 4.3, sai số ±5% (xe) / ±10% (người, xe hai bánh, rào) | Ngoài khoảng của bảng (Barrier: cạnh dài ngang hướng) |
| `TRACK_SIZE_DRIFT` | Khóa kích thước trong track ±5%, theo keyframe dày điểm nhất | Một chiều lệch >5% (>10% là ERROR) |
| `YAW_JUMP` | Yaw đổi mượt, không nhảy 180° | Yaw nhảy ≥60° giữa hai keyframe liền nhau |
| `LONG_OCCLUSION` | Che >6 keyframe thì kết thúc track, tạo track mới | Đoạn `occluded` dài hơn 6 frame |
| `OUT_OF_SCOPE` | Phạm vi vẽ: xe ≤50 m, người và xe hai bánh ≤40 m, rào ≤30 m | Box xa hơn phạm vi (+2 m) |
| `OVERLAP` | Người ngồi trên xe nằm **trong** box `Two_wheels` | Pedestrian chồng Two_wheels là lỗi (`RIDER_INSIDE_BOX`) |

Ngưỡng 60°, 150°, vận tốc theo class và 10% (ERROR) là **heuristic của tool**, guideline không nêu. Chưa đo precision/recall của các luật này trên
nhãn thật; chưa có checker cho "track_id không tái sử dụng". Đã có `BOX_GROUND` cho "đáy box chạm đường" (ngưỡng của tool, chưa kiểm chứng).

## Workflow và pipeline

### 1. Workflow gán nhãn có QC (tool nằm ở đâu)
Chỉ số của đề tài: **số vòng bị trả lại** và **IoU 3D của nhãn so với chuẩn**. Baseline là quy trình không có bước "Chạy QC".

```mermaid
flowchart LR
    A["Annotator gán nhãn<br/>trong CVAT"] --> B["Chạy QC trước khi nộp<br/>(nút QC)"]
    B --> C["Sửa lỗi bị cờ,<br/>cờ sai thì Báo nhầm kèm ghi chú"]
    C --> D["Nộp task"]
    D --> E{"Reviewer duyệt"}
    E -->|"Còn lỗi"| F["Trả lại<br/>(+1 vòng bị trả lại)"]
    F --> A
    E -->|"Đạt"| G["Nhận<br/>(đo IoU 3D so với chuẩn)"]
```

### 2. Pipeline kỹ thuật của tool
Từ nhãn và point cloud đến cờ, gợi ý sửa, và quyết định của người. Log "báo nhầm" quay lại để xem rule nào hay cờ sai (`usage_report`).

```mermaid
flowchart TB
    N["nuScenes<br/>JSON + .pcd.bin"] --> P
    V["Job CVAT 3D<br/>nhãn + .pcd"] --> P
    P["Chuẩn hóa + đặc trưng<br/>số điểm, vận tốc, IoU 3D"]
    P --> C["4 checker của đề<br/>+ checker mở rộng (tắt sẵn)<br/>ERROR / WARNING / INFO"]
    C --> X["Gợi ý sửa<br/>hướng, kích thước, dịch box"]
    X --> EXT["Extension CVAT<br/>(hoặc gate: báo cáo HTML)"]
    EXT --> H{"Người<br/>quyết định"}
    H -->|"Đúng lỗi"| FIX["Sửa trong CVAT,<br/>rồi QC lại"]
    H -->|"Báo nhầm"| DEC["Log báo nhầm (CSV)<br/>gửi lead, phân tích"]
```

### 3. Kiến trúc khi dùng trong CVAT
Extension đọc bằng phiên đăng nhập sẵn có của trình duyệt và chỉ ghi một việc: thêm track mới khi người dùng bấm **Thêm box vào CVAT**
(PATCH `?action=create`, kèm mã CSRF trong cookie; không sửa / xoá box có sẵn). Server QC chỉ tính toán và không có quyền vào CVAT.

```mermaid
flowchart LR
    subgraph BR["Trình duyệt Chrome hoặc Edge"]
        CV["Trang job CVAT"]
        EX["Extension<br/>content script + service worker"]
        CV --- EX
    end
    SV["Server QC local<br/>127.0.0.1:1836<br/>(mặc định không cần token)"]
    CS["CVAT server<br/>localhost:8080"]
    EX -->|"đọc nhãn và point cloud<br/>(phiên đăng nhập của bạn)"| CS
    EX -->|"nhãn + point cloud"| SV
    SV -->|"danh sách lỗi"| EX
```

### 4. Pipeline đánh giá
`nuScenes` là nhãn tham chiếu nhưng **không có nhãn "box nào là lỗi"**, nên recall đo trên lỗi tự chèn, còn precision chỉ có cận dưới.

```mermaid
flowchart LR
    G["Nhãn nuScenes (GT)"] --> I["Chèn lỗi giả<br/>nhiều mức nặng nhẹ"]
    G --> Q0["Chạy QC trên nhãn gốc"]
    I --> Q1["Chạy QC"]
    Q1 --> RC["Recall theo loại<br/>và mức lỗi"]
    Q0 --> PR["Cờ trên nhãn gốc<br/>= cận dưới của precision"]
    RC --> PL["Pilot: số vòng trả lại và IoU 3D<br/>(làm tay so với có tool)"]
```

Quy trình QC (gate sau khi nộp, trước reviewer): [`docs/QUY_TRINH.md`](docs/QUY_TRINH.md).

## Cấu trúc repo

```
cvat-lidar-3d-cuboid-annotation-qc/
├── cuboidqc/                  # package Python
│   ├── paths.py               # mọi đường dẫn mặc định ở một chỗ
│   ├── core/                  # qc (checker), boxfit, fixes, lidar, pcdio, qcprofile, missing (box thiếu)
│   ├── cvat/                  # adapter, client REST, runner (phân tích một job, chỉ đọc), gate, setup, demo, calibrate
│   ├── server/app.py          # server QC local cho extension
│   └── evaluation/            # đánh giá trên lỗi chèn, held-out, quét ngưỡng, demo quét so với GT, chạy detector + đo box thiếu, bộ công cụ pilot
├── extension/                 # extension trình duyệt (Manifest V3) + test JS
├── scripts/                   # demo.ps1, save_login.ps1, start_server.ps1, copy_token.ps1, run_server.py, make_synthetic.py, run_detectors.ps1
├── configs/                   # presets/ (n2_04c mặc định, vinfast_test), profile*.json (thống kê),
│                              # config*.json (ngưỡng), guideline.json, pilot_plan.csv (kế hoạch pilot đã chốt)
├── docs/                      # hướng dẫn pilot, guideline pilot, đối chiếu guideline, quy trình, reports/
├── tests/                     # 482 test Python + kiểm tra đột biến (130 đột biến)
├── Dockerfile, docker-compose.yml, docker-compose.pilot.yml   # server QC (bản pilot: bộ n2_04c + ego pose của cảnh + kết quả detector)
├── docker/detector/           # image GPU chạy detector 3D (OpenPCDet) cho kiểm tra thiếu box
└── data/                      # sinh ra khi chạy (demo, log, báo cáo); không đưa vào git
```

## Dùng nhanh

```powershell
pip install -r requirements.txt

# 1) QC trên nuScenes (không cần CVAT)
python -m cuboidqc.core.qc --dataroot <thư mục nuScenes> --version v1.0-mini

# 2) Trong CVAT: chạy server QC bằng Docker, nạp thư mục extension vào Chrome/Edge, bấm QC trong job
docker compose up -d --build        # chỉ mở ở 127.0.0.1:1836, mặc định không cần token

# 3) Pilot: người chạy tạo gói cho từng người, thành viên làm trên CVAT của mình, rồi gom kết quả
python -m cuboidqc.evaluation.pilot_kit bundle --annotator A1 --plan configs/pilot_plan.csv
python -m cuboidqc.evaluation.pilot_kit merge data/ketqua_A1.zip data/ketqua_A2.zip ...
python -m cuboidqc.evaluation.pilot_kit report --plan configs/pilot_plan.csv
```

Chi tiết từng bước, cách nạp extension và xử lý sự cố: [`SETUP.md`](SETUP.md). Cách dùng extension và danh sách kiểm tra thủ công:
[`extension/README.md`](extension/README.md).

## Kết quả đã đo (và độ tin cậy)

> Bảng dưới đo lại ngày 13/12 bằng `python -m cuboidqc.evaluation.nuscenes` với bộ mặc định `n2_04c` (kích thước theo thống kê nuScenes,
> ngưỡng ít điểm LiDAR 0,05). Với bộ `vinfast_test` (trước đây tên `guideline_v1`), cờ `BAD_SIZE` trên nhãn nuScenes nhiều hơn rõ rệt,
> vì nuScenes không gán nhãn theo guideline này; xem `docs/GUIDELINE_COVERAGE.md`.

Mọi con số dưới đây đo trên **lỗi tự chèn vào nhãn nuScenes Mini** (nhãn người, nhưng không có nhãn "box nào là lỗi"), nên
độ chính xác thật (precision) **chưa biết**; precision nêu là **cận dưới** (mọi cờ trên nhãn gốc đều tính là báo nhầm).

| Checker | Bắt lỗi chèn | Cờ trên nhãn gốc (cận dưới precision) |
|---|---|---|
| Hướng ngược | 100% từ lệch ≥ 135°; 37% ở 120°; 0% ở 90° | 1 box (~100%) |
| Box chồng | 100% | 48 box (88%) |
| Kích thước | ×1,6 trở lên 97–100%; ×1,3 chỉ 19%; ×1,15 không bắt được | 590 box (26%) |
| Box lệch vị trí (mở rộng, tắt sẵn) | 47–72% | 194 box (37%) |
| Ít điểm LiDAR | 0 điểm 100%; còn 10% số điểm chỉ 2% | 64 box (44%) |

Báo cáo đầy đủ: [`docs/reports/`](docs/reports/).

**Demo quét so với đáp án trên 8 cảnh pilot** ([`docs/reports/scan_vs_gt.md`](docs/reports/scan_vs_gt.md), bộ mặc định `n2_04c`,
đúng đường phân tích của extension, đo lại được bằng `python -m cuboidqc.evaluation.scan_vs_gt`):
- Bắt **49/49** lỗi chèn thuộc 4 kiểm tra của đề (hướng ngược, kích thước, box trùng, box ma).
- 15 box lệch vị trí không nằm trong 4 kiểm tra đó (`BOX_OFFSET` tắt): 6 vẫn có cờ nhờ kiểm tra khác, 9 bị sót.
- Cờ trên box nuScenes gốc: 162/10.464 box (2%), là cận trên của báo nhầm.
- Quét mất vài giây mỗi cảnh trên máy cá nhân.
- Bản HTML `data/scan_vs_gt.html` (sinh cùng lệnh trên, không commit, mở bằng trình duyệt) có trình phát từng frame như video,
  xem 2D hoặc 3D, bật/tắt từng lớp: GT (đáp án), lỗi chèn, tool bắt (cờ + bắt/sót), box khác; kèm ảnh nhìn từ trên xuống cho từng lỗi chèn.
- Lỗi chèn ở mức rõ, và ngưỡng ít điểm đã chỉnh trên chính các cảnh này, nên con số có thể lạc quan.

**Tìm box thiếu bằng bỏ phiếu detector — thử nghiệm** (panel gắn nhãn **Thử nghiệm**; [`docs/reports/missing_box.md`](docs/reports/missing_box.md)). 4 kiểm tra trên chỉ xét
box đã gán. `MISSING_BOX` báo khi **cả 3 detector 3D** (OpenPCDet, weight nuScenes: TransFusion-L, VoxelNeXt, CenterPoint-PointPillar)
cùng thấy một vật có ≥5 điểm (bỏ lớp sát đất) mà chưa có box nào ở gần; mức **Cảnh báo**, không chặn nộp.
- Đo kiểu leave-one-out: lần lượt giả sử từng box GT bị bỏ sót, tool có báo thiếu ở đó không; báo nhầm đếm trên nhãn đầy đủ.
  Ngưỡng tin cậy **0,5 cho cả 3 model**. Trên 2 cảnh model **chưa thấy** (scene-0103, scene-0916): bắt **70,5%** box thiếu có ≥5 điểm,
  **8,6 báo nhầm / 100 frame** (khoảng 3–4 mục / job 40 frame). Ngưỡng cũ 0,3 / 0,3 / 0,4: 83% nhưng 36 báo nhầm / 100 frame;
  0,6: 55% mà báo nhầm không giảm thêm. Cho ≥2/3 model (0,5): 85% nhưng 53 báo nhầm / 100 frame. 6 cảnh còn lại nằm trong split
  train của weight nên số ở đó lạc quan. Số báo nhầm trên val ở 0,5 chỉ còn 7 lần nên dao động nhiều.
- TransFusion-L một mình (0,5) bắt 73,6% / 11,1 báo nhầm trên val; bỏ phiếu 3/3 ít báo nhầm hơn và vật cả 3 model cùng thấy hiếm khi là rác.
- Box <5 điểm (khoảng 40% box GT) không bắt được theo thiết kế; nhóm yếu nhất là xe 2 bánh, rào, người (31–43% trên mọi box).
- Báo nhầm còn lại: khoảng một nửa không có nhãn nuScenes nào trong 2,5 m (rào, người: vật thật chưa gán hoặc model nhầm,
  chưa xem tay), phần lớn số còn lại là đám đông (box model lệch 0,6–2,5 m so với người đã gán).
- Kiểm đầu-cuối trên server Docker: bỏ cả 3 track xe khỏi job scene-0103 → cả 3 bị báo, mỗi xe gom thành một nhóm qua các frame.
- Tham số (số model phải cùng thấy, ngưỡng tin cậy từng model, số điểm, khoảng cách coi là đã có box) chỉnh được trong thẻ **Luật**.
  Bấm một mục thiếu box: panel hiện khung nhìn từ trên xuống 24×24 m quanh chỗ đó (điểm LiDAR, box đề xuất, box đã gán, xe).
- Nút **Thêm box vào CVAT**: server dựng một track từ box của model cho cả nhóm (kích thước trung vị giữ cố định, mũi xe một chiều,
  keyframe outside sau frame cuối), **chạy QC trên track đó** cùng nhãn hiện tại, luôn gồm 4 kiểm tra của đề dù đang tắt trong thẻ Luật; có Lỗi (ví dụ chồng box có sẵn) thì không cho thêm.
  Người dùng xác nhận (sau khi lưu job) thì extension thêm track vào job và tải lại trang. Box do model đoán: vẫn phải kiểm và chỉnh.
- Chạy model: image `docker/detector` (dùng lại image GPU có sẵn, thêm nvcc 12.4, spconv, OpenPCDet) và `scripts/run_detectors.ps1`;
  kết quả vào `data/detections/`, server đọc bằng `--detections` (đã gắn trong `docker-compose.pilot.yml`). Frame của job nối với
  kết quả model qua `sample_token` trong `meta.json`.

**Trên CVAT thật** (scene-0553, 1.142 cuboid, 9 lỗi chèn): bắt **9/9**, 27 cuboid bị cờ; IoU 3D của các box lỗi **0,12 → 0,89**
khi áp dụng gợi ý (đo bằng chức năng tự áp dụng, nay đã bỏ).

**Vì sao tool không tự sửa.** Khi còn chức năng tự áp dụng, gợi ý dịch box làm hỏng nhãn đúng (118 mẫu trên nhãn đúng, chỉ 5% còn gần
nhãn gốc); trên 7 scene nuScenes, áp dụng mọi gợi ý làm hỏng 4–75 box đúng mỗi scene. Vì vậy chức năng này đã bị bỏ: tool chỉ đánh dấu và gợi ý,
người làm quyết định và tự sửa.

## Giới hạn quan trọng
- **Chưa có người thật dùng**: không biết cờ nào là lỗi thật của nhãn; chưa có pilot với annotator và reviewer.
- **Lỗi tự chèn dễ hơn lỗi thật**; `profile.json` tính từ toàn bộ 10 scene Mini (gồm cả scene dùng để đánh giá), nên số liệu
  `BAD_SIZE` và `LOW_LIDAR_PTS` ở bảng trên là **trong mẫu và lạc quan**. Đo held-out (5 fold, mỗi lần 2 scene test, profile chỉ từ 8 scene
  còn lại; [`docs/reports/heldout_report.md`](docs/reports/heldout_report.md)): cờ trên nhãn gốc tăng rõ (`BAD_SIZE` 3% trong mẫu, 8% held-out;
  `LOW_LIDAR_PTS` 1% và 3%), recall trên lỗi chèn gần như không đổi. Chưa kết luận được bao nhiêu cờ này là báo nhầm thật.
- **Quy tắc đếm theo track:** chỉ dùng thống kê từ dữ liệu khi class có đủ box **và** đủ vật thể (`MIN_TRACKS_FOR_STATS` = 30), vì box cùng track
  gần như giống hệt nhau. Kết quả lẫn lộn: held-out giảm 1853 → 1549 cờ `BAD_SIZE` (không đổi ở `barrier`, `trafficcone`, `car`: đó là khác biệt giữa scene,
  không phải thiếu mẫu), nhưng cờ trong mẫu tăng 109 → 590 box vì class ít vật thể quay về khoảng định sẵn (`PRIOR_SIZE`) do tôi đặt tay và quá chặt
  (truck, bus). **Bảng "Kết quả đã đo" đã đo lại theo quy tắc này; `configs/profile.json` thì chưa tính lại.**
  Với dữ liệu của nhóm nên **tính lại profile** từ nhãn đã duyệt.
- Cờ kích thước, lệch vị trí và ít điểm LiDAR có cận dưới precision thấp (26–44%): nhiều cờ có thể là nhiễu.
- Kiểm tra hướng ngược cần **ego pose** (không có trong CVAT thô); hướng "phía trước" giả định là +x.
- Chỉ thử trên nuScenes Mini, CVAT 2.81.1; extension trên CVAT thật chưa kiểm hết (xem [`extension/README.md`](extension/README.md)).
- Mô phỏng pilot trong [`docs/reports/`](docs/reports/) dựa trên giả định, không phải thực nghiệm.
- Pilot nhỏ: người làm là nhóm tác giả và biết trước các loại lỗi; reviewer chấm tự động theo nhãn nuScenes (khác quy ước guideline V1);
  đáp án (`injected.key`) nằm trên máy người làm và chỉ bị làm rối, không mã hóa; ngưỡng ít điểm LiDAR chọn trên chính 8 cảnh pilot.

## Tài liệu
| File | Nội dung |
|---|---|
| [`SETUP.md`](SETUP.md) | Cài đặt, chạy server, nạp extension, demo trên CVAT, xử lý sự cố |
| [`extension/README.md`](extension/README.md) | Cách dùng extension, bảo mật, giới hạn, danh sách kiểm tra thủ công |
| [`docs/GUIDELINE_COVERAGE.md`](docs/GUIDELINE_COVERAGE.md) | Đối chiếu từng hạng mục reviewer của guideline với checker, quy ước đã suy ra cần xác nhận |
| [`docs/QUY_TRINH.md`](docs/QUY_TRINH.md) | Quy trình QC trong dây chuyền gán nhãn |
| [`docs/REFERENCES.md`](docs/REFERENCES.md) | Bài báo tham khảo, bài nào ảnh hưởng phần nào, đã áp dụng đến đâu |
| [`docs/CVAT_CALIBRATION.md`](docs/CVAT_CALIBRATION.md) | Quy ước cuboid của CVAT (thứ tự scale, chiều quay) đã kiểm chứng |
| [`docs/PILOT_MINI.md`](docs/PILOT_MINI.md) | Thiết kế pilot nhỏ (4 người, 8 cảnh, 16 task) và giới hạn |
| [`docs/HUONG_DAN_PILOT.md`](docs/HUONG_DAN_PILOT.md) | Người chạy pilot: tạo gói cho từng người, gom kết quả, báo cáo |
| [`docs/HUONG_DAN_THANH_VIEN.md`](docs/HUONG_DAN_THANH_VIEN.md) | Người làm task: từng bước từ `git clone` đến nộp và gửi kết quả |
| [`docs/GUIDELINE_PILOT.md`](docs/GUIDELINE_PILOT.md) | Guideline dùng trong pilot: guideline V1 cộng các điểm khác do chấm theo nhãn nuScenes |
| [`docs/reports/`](docs/reports/) | Báo cáo đánh giá, đo ảnh hưởng của gợi ý sửa, mô phỏng pilot |

## Kiểm thử
```powershell
python -W error::ResourceWarning -m unittest discover -s tests   # 482 test (hình học, checker, gợi ý sửa, CVAT, server)
node --test extension/test/lib.test.js extension/test/syntax.test.js   # 56 test JS (logic extension)
python tests/mutation_check.py                                   # phá code có chủ đích: 130 đột biến, test phải bắt hết
```

## Giấy phép
**Chưa chọn giấy phép**: cần thêm file `LICENSE` trước khi công khai. Dữ liệu nuScenes tuân theo điều khoản riêng của nuScenes
(phi thương mại); `configs/profile.json` chỉ chứa thống kê tính từ nuScenes, không chứa dữ liệu gốc.
