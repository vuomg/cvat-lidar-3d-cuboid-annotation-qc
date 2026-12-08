# Pilot nhỏ: đo số vòng bị trả lại và IoU 3D (chạy được trong một buổi)

> **Cập nhật 05/12/2026:** pilot chỉ giữ lỗi thuộc 4 rule của đề (lỗi dịch box được trả về như gốc); ego pose theo từng cảnh (`docker-compose.pilot.yml`);
> 4 người, 4 cảnh, 8 task: `pilot_kit plan --annotators A1,A2,A3,A4 --scenes scene-0061,scene-0103,scene-0655,scene-0757 --prefix demo2`, rồi `setup`.
> Chạy server bằng `docker compose -f docker-compose.yml -f docker-compose.pilot.yml up -d --build`. Xem [`DEMO.md`](DEMO.md). Các mục dưới nói 2 người / 6 cảnh / demo overlay là bản cũ.


Mục tiêu: có **số đo thật đầu tiên** cho hai chỉ số của đề N2-04C (baseline → pilot) với 2 người và 6 cảnh nuScenes. Đây là bản rút gọn của
[`PILOT.md`](PILOT.md) (thiết kế đầy đủ, ~63 task mỗi nhóm). Bộ công cụ: `python -m cuboidqc.evaluation.pilot_kit`.

## Thiết kế
- **Task = một cảnh demo nuScenes đã bị chèn lỗi** (`data/demo_scene-*`, mỗi cảnh có 7–9 lỗi: hướng lật, kích thước, dịch box, box trùng, box ma).
  Annotator **sửa** task trong CVAT cho đến khi hết lỗi.
- **Hai nhóm:** `baseline` (không dùng tool) và `tool` (dùng extension QC). Mỗi cảnh được làm ở **cả hai nhóm bởi hai người khác nhau** (ghép cặp theo cảnh);
  mỗi người làm 3 task baseline và 3 task tool (`plan` đảm bảo cân bằng).
- **Reviewer tự động** so với bản gold (nhãn gốc trước khi chèn lỗi). Task bị **trả lại** nếu còn lỗi chưa sửa (IoU 3D có hướng < 0,7), còn box ma / box trùng chưa xóa,
  hoặc làm hỏng box đúng (IoU 3D có hướng < 0,5). **Số vòng bị trả lại** = số lần bị trả trước khi được nhận.
- **IoU 3D** = trung bình IoU 3D **có hướng** (0 nếu yaw lệch quá 90°) so với gold, của **lần nộp đầu tiên** (trước khi reviewer góp ý). Báo cáo hai bản:
  trên **mọi box** (`pilot_log.csv`) và chỉ trên **các box bị chèn lỗi** (`pilot_log_err.csv`, nhạy hơn vì hầu hết box vốn đúng).

## Chuẩn bị (đã làm một lần)
```powershell
# điền CVAT_USER + CVAT_PASS vào .env.cvat (xem SETUP.md), bật server QC demo:
docker compose -f docker-compose.yml -f docker-compose.demo.yml up -d --no-build
python -m cuboidqc.evaluation.pilot_kit plan --annotators A1,A2        # đổi A1,A2 thành tên thật; ghi data/pilot/plan.csv
python -m cuboidqc.evaluation.pilot_kit setup                          # tạo 12 task trong project cuboid-qc-demo
```
`plan.csv` cho biết ai làm cảnh nào ở nhóm nào; link job in ra khi chạy `setup` (cũng có trong `data/pilot/tasks.json`).
Muốn làm lại từ đầu: xóa `data/pilot/` và chạy lại `plan`, `setup` (task cũ trong project demo cần xóa tay hoặc chạy `cvat.setup --recreate`).

## Quy trình cho từng annotator
1. Mở job của mình (đúng người, đúng nhóm trong `plan.csv`). Có thể bấm giờ: `pilot_kit start --task "pilot|scene-0655|A1|baseline"`.
2. **Nhóm baseline:** sửa bằng mắt như thường lệ, **không mở panel QC** (đóng panel, không bấm Chạy QC).
   **Nhóm tool:** bấm **Chạy QC** trong panel, xử lý các cờ (✓ ✗ để ghi nhận cờ đúng / nhầm), sửa box trong CVAT.
3. **Lưu job trong CVAT (Ctrl+S)**, rồi báo nộp:
   `python -m cuboidqc.evaluation.pilot_kit review --task "pilot|scene-0655|A1|baseline"`
4. Nếu bị **TRẢ LẠI**, lệnh in danh sách (frame, đối tượng #ID, lý do). Sửa rồi nộp lại (lặp bước 3). Khi **NHẬN**, task xong.
   Lần nộp đầu tiên và mọi lần sau đều được ghi vào `data/pilot/rounds.csv`: không nộp thử.

## Xem kết quả
```powershell
python -m cuboidqc.evaluation.pilot_kit report
```
In bảng so sánh hai nhóm (trung bình, chênh lệch ghép cặp, khoảng tin cậy 95%, p-value hoán vị) cho cả hai bản IoU, và ghi `data/pilot/pilot_result.md`.

## Giới hạn (phải nói rõ khi báo cáo)
- Lỗi là **lỗi chèn nhân tạo**, không phải lỗi gán nhãn tự nhiên; kết quả chỉ nói tool giúp **tìm và sửa lỗi chèn** nhanh hơn / đầy đủ hơn, không chứng minh giảm vòng trả lại trong sản xuất.
- **Reviewer tự động** dùng gold và ngưỡng do nhóm đặt (0,7 và 0,5), không phải reviewer người.
- **Mẫu rất nhỏ** (6 cặp, 2 người): khoảng tin cậy sẽ rộng; chỉ dùng để thấy xu hướng, không kết luận mạnh.
- Mỗi cảnh được hai người khác nhau làm, nên khác biệt giữa người có thể lẫn vào khác biệt giữa nhóm; hiệu ứng học / Hawthorne chưa kiểm soát.
- Tool chỉ gợi ý: người ở nhóm tool vẫn phải tự sửa; thời gian (`minutes`) là tùy chọn và thô.
