# Hướng dẫn làm pilot: có tool và không tool

Dành cho người **làm task** trong pilot (A1–A4) và người **chạy pilot**. Mục đích: so cùng một công việc làm **không** dùng tool (baseline) và **có** dùng tool QC, rồi báo cáo số liệu.
Thiết kế và giới hạn nằm ở [PILOT_MINI.md](PILOT_MINI.md); quy trình QC trong panel ở [QUY_TRINH.md](QUY_TRINH.md).
Hướng dẫn từng bước cho người làm task (từ lúc clone repo): [HUONG_DAN_THANH_VIEN.md](HUONG_DAN_THANH_VIEN.md).

## Điều kiện chung của hai nhóm
- Cùng dữ liệu: cảnh nuScenes đã chèn sẵn lỗi (8 cảnh, có sổ ghi lỗi). Không ai được biết trước vị trí lỗi.
- Cùng guideline V1, cùng bộ luật `n2_04c` (4 kiểm tra của đề).
- Mỗi cảnh do **hai người khác nhau** làm, mỗi người một nhóm. Mỗi người có 2 task baseline và 2 task tool, ở 4 cảnh khác nhau (8 cặp, 16 task).
- Cùng reviewer tự động: so với nhãn gốc bằng IoU 3D có hướng (ngưỡng 0,7 và 0,5). Reviewer **chỉ nói còn bao nhiêu box sai**, không chỉ box nào.
- **Nộp không giới hạn số lần**: bị trả lại thì sửa tiếp rồi nộp lại cho tới khi được nhận. Mọi lần nộp đều được ghi lại, nên không nộp thử.

## Chuẩn bị: mỗi người chạy CVAT trên máy mình (cách đang dùng)
Mỗi thành viên cài CVAT và tool trên máy riêng, tự tạo task và tự chấm. Người chạy pilot chỉ gửi dữ liệu đi và gom kết quả về.
Từng bước phía thành viên nằm ở [HUONG_DAN_THANH_VIEN.md](HUONG_DAN_THANH_VIEN.md).

1. Tạo cho mỗi người một gói gồm các cảnh của người đó và kế hoạch riêng:
   ```powershell
   foreach ($p in "A1","A2","A3","A4") { python -m cuboidqc.evaluation.pilot_kit bundle --annotator $p --plan configs/pilot_plan.csv }
   ```
   Kết quả là `data\bundles\pilot_A1.zip` … `pilot_A4.zip`. Gói chỉ có cảnh của người đó (khoảng 22 MB mỗi cảnh).
   Sổ lỗi chèn được lưu thành `injected.key` thay vì `injected.json`.
2. Gửi riêng cho từng người file zip của họ, kèm link tới `docs/HUONG_DAN_THANH_VIEN.md`.
3. Khi mọi người làm xong, mỗi người gửi lại `ketqua_<mã>.zip` (tạo bằng `pilot_kit pack`) và các file log CSV của panel.
   Chép các zip vào `data\` rồi gộp. PowerShell không tự mở rộng `*`, nên phải ghi đủ tên file:
   ```powershell
   python -m cuboidqc.evaluation.pilot_kit merge data/ketqua_A1.zip data/ketqua_A2.zip data/ketqua_A3.zip data/ketqua_A4.zip
   ```
   Gộp lại nhiều lần vẫn an toàn. Nếu hai nguồn ghi khác nhau cho cùng một task, lệnh dừng và **không** ghi gì.
   Sau đó chạy `report` như ở mục [Lấy số liệu](#lấy-số-liệu-người-chạy-pilot).

**Giới hạn cần ghi trong báo cáo:** đáp án nằm trên máy người làm. `injected.key` chỉ bị **làm rối** (nén và mã base64), không được mã hóa,
nên người làm có thể tự giải nếu cố ý. Pilot dựa vào việc mọi người cam kết không mở file này.

## Chuẩn bị: một CVAT dùng chung (khi mọi người cùng truy cập được một máy)
1. Bật CVAT (`http://localhost:8080`) và server QC:
   ```powershell
   docker compose -f docker-compose.yml -f docker-compose.pilot.yml up -d --build
   ```
2. Điền tài khoản CVAT vào `.env.cvat` (xem `.env.cvat.example`). Không dán mật khẩu vào chat hay commit.
3. Tạo task trên CVAT từ kế hoạch đã chốt và in link cho từng người:
   ```powershell
   python -m cuboidqc.evaluation.pilot_kit setup --plan configs/pilot_plan.csv
   ```
   Chạy lại lệnh này an toàn: task còn thì bỏ qua, task bị xóa thì tạo lại.
4. Mỗi người cài extension một lần: Edge → `edge://extensions` → bật Developer mode → **Load unpacked** → thư mục `extension\`. Đăng nhập CVAT trong Edge.
   Người nhóm **baseline nên tắt extension** cho đến hết task.

## Việc của người làm: nhóm baseline (không tool)
1. Mở link task của mình. **Bấm giờ ngay:**
   ```powershell
   python -m cuboidqc.evaluation.pilot_kit start --task "<tên task>"
   ```
   Quên bước này thì task thiếu thời gian và bị loại khỏi phần "phút".
2. Rà soát và sửa nhãn bằng mắt. Không mở panel QC.
3. Lưu trong CVAT (Ctrl+S), rồi nộp:
   ```powershell
   python -m cuboidqc.evaluation.pilot_kit review --task "<tên task>"
   ```
4. Kết quả là **NHẬN** hoặc **TRẢ LẠI, còn N box sai**. Bị trả lại thì sửa tiếp, lưu, nộp lại. Không giới hạn số lần.

## Việc của người làm: nhóm tool
1. Mở link task, bấm giờ như trên (`start`).
2. Label/rà soát như nhóm baseline.
3. **Trước khi nộp, chạy QC** trong panel. Đồng hồ QC trong panel chạy riêng.
4. Xử lý từng cờ: bấm vào cờ để viewer nhảy tới box, rồi tự sửa hoặc xóa box trong CVAT. Tool **chỉ liệt kê và gợi ý, không sửa hộ**.
   - Cờ thấy sai thì bấm **Báo nhầm** và ghi chú ngắn cho lead.
   - Cờ đã sửa hoặc box đã xóa sẽ tự biến khỏi danh sách.
5. Chạy QC lại cho tới khi hết cờ cần xử lý, lưu (Ctrl+S) rồi nộp bằng `review` như nhóm baseline.
6. Cuối task: bấm **Lưu log (.csv)** trong panel để lưu các cờ "Báo nhầm" kèm ghi chú, gửi cho người chạy pilot.

Thời gian label của nhóm tool **đã gồm** thời gian chạy QC và xem cờ: đó là chi phí thật của việc dùng tool.

## Làm lại một task
```powershell
python -m cuboidqc.evaluation.pilot_kit reset --task "<tên task>"
```
Lệnh này **ghi đè nhãn trên job bằng nhãn gốc có lỗi chèn**, xóa giờ bắt đầu và các vòng đã chấm của task đó. Mọi chỉnh sửa đang có sẽ mất. Task khác không bị ảnh hưởng.
Dùng khi làm thử, hoặc khi hai người cần dùng chung một job thử.

## Thử trước khi chạy pilot thật
Bản thử dùng một job riêng (task 74, job 78), chạy theo từng người và từng nhóm:
```powershell
python data/workflow_test/run.py start  A2 tool        # người A2, nhóm có tool
python data/workflow_test/run.py review A2 tool
python data/workflow_test/run.py reset  A2 tool        # làm lại từ đầu (ghi đè nhãn)
python data/workflow_test/run.py start  A3 baseline
python data/workflow_test/run.py links                 # link của mọi (người, nhóm)
python data/workflow_test/run.py report
```
Số liệu của bản thử nằm trong `data/workflow_test/`, tách khỏi `data/pilot/`.

## Lấy số liệu (người chạy pilot)
```powershell
python -m cuboidqc.evaluation.pilot_kit report --plan configs/pilot_plan.csv   # bảng so sánh hai nhóm
python -m cuboidqc.evaluation.pilot_kit qctime                                 # thời gian chạy QC của máy
python -m cuboidqc.evaluation.usage_report <log1.csv> <log2.csv> ...            # rule nào hay bị Báo nhầm
```
`qctime` đo trên các task có trong CVAT của máy đang chạy lệnh. Khi mỗi người dùng máy riêng, người chạy pilot cần tự `setup` các task trên máy mình rồi mới đo.
Số đo được là thời gian máy, không phụ thuộc người làm.

| Số | Nhóm baseline | Nhóm tool | Ghi chú |
|---|---|---|---|
| Lỗi sót ở lần nộp đầu (4 rule) | có | có | chỉ số chính |
| IoU 3D trên box bị chèn lỗi, lần nộp đầu | có | có | chỉ số chính |
| Phút label (nhóm tool gồm cả QC) | có | có | chi phí thật |
| Số vòng trả về | có | có | chỉ số phụ, n nhỏ |
| Phút QC, số cờ, tỷ lệ Báo nhầm | không | có | chỉ có ở nhóm tool |

Task **chưa được nhận** không vào bảng so sánh mà được báo riêng là chưa xong.

## Khi viết báo cáo
- Nói **"bằng chứng sơ bộ trên 8 cảnh"**, không nói "chứng minh". 8 cặp vẫn là mẫu nhỏ: chỉ thấy được chênh lệch lớn và nhất quán.
- Ghi rõ giới hạn: người làm là nhóm tác giả và biết trước các loại lỗi; reviewer là tự động; lỗi chèn khác lỗi thật của annotator; nhãn nuScenes khác quy ước guideline.
- Số recall của tool trên lỗi chèn (đo bằng `python -m cuboidqc.evaluation.nuscenes`) độc lập với người, nên báo riêng với số pilot.
- Chưa có số precision do người duyệt: chưa ai gán nhãn "lỗi thật / báo nhầm" trên mẫu cờ.
