# Pilot nhỏ: đo số vòng bị trả lại và IoU 3D

Mục tiêu: có **số đo thật đầu tiên** cho đề N2-04C (làm tay so với làm có tool), với 4 người và 8 cảnh nuScenes.
Bản đầy đủ: [`PILOT.md`](PILOT.md). Bộ công cụ: `python -m cuboidqc.evaluation.pilot_kit`.

## Thiết kế
- **Task = một cảnh nuScenes đã bị cấy lỗi** (`data/demo_scene-*`): quay ngược, sai kích thước, box trùng, box ma, **dịch box**.
  Lỗi dịch box **không thuộc 4 rule của đề**, được giữ lại để pilot không thiên vị tool.
- **Hai nhóm:** `baseline` (không dùng tool) và `tool` (dùng extension). Mỗi cảnh được làm ở cả hai nhóm bởi hai người khác nhau (8 cặp, 16 task, mỗi người 2 + 2).
- **Reviewer tự động** so với nhãn gốc. Trả lại nếu còn lỗi cấy chưa sửa (IoU 3D có hướng < 0,7), còn box thừa, hoặc box đúng bị làm hỏng (< 0,5).
- Reviewer **chỉ nói còn bao nhiêu box sai**, không chỉ frame hay đối tượng.
- **Không giới hạn số lần nộp.** Bị trả lại thì sửa tiếp và nộp lại cho tới khi được nhận. Task chưa được nhận không vào bảng so sánh;
  `report` liệt kê riêng các task đó kèm số lần đã nộp, để không âm thầm bỏ task của nhóm làm chậm.

## Đo gì
| Chỉ số | Ghi chú |
|---|---|
| Số vòng bị trả lại | Từ 0, không có trần |
| IoU 3D lần nộp đầu | Trên mọi box (`pilot_log.csv`) và riêng box bị cấy lỗi (`pilot_log_err.csv`) |
| Lỗi còn sót ở lần nộp đầu | Tách riêng loại 4 rule kiểm và loại ngoài 4 rule |
| Box đúng bị làm hỏng | Cho thấy cờ báo nhầm có khiến người làm sửa sai không |
| Thời gian label | Từ `start` tới lần nộp đầu và tới lúc xong |

## Chia nhóm (đã chốt trong repo)
[`configs/pilot_plan.csv`](../configs/pilot_plan.csv): 8 cảnh, 16 task, `A1`..`A4` là nhãn (thay bằng tên thật khi làm).
Mỗi cảnh được làm ở **cả hai nhóm** bởi hai người khác nhau; mỗi người có 2 task baseline và 2 task tool.
Tạo lại: `pilot_kit plan --annotators A1,A2,A3,A4 --scenes <8 cảnh> --prefix pilot3 --out configs/pilot_plan.csv` (cùng `--seed` cho cùng kết quả).

## Chuẩn bị
Cần **tài khoản CVAT** để tool tự tạo task: sao chép `.env.cvat.example` thành `.env.cvat` và tự điền `CVAT_USER`, `CVAT_PASS` (hoặc `CVAT_TOKEN`);
file này đã nằm trong `.gitignore`, không commit, và Claude / tool không hỏi hay ghi mật khẩu. Tạo các cảnh còn thiếu bằng
`python -m cuboidqc.cvat.demo --dataroot <nuScenes> --scene scene-XXXX --out data/demo_scene-XXXX`
(8 cảnh: 0061, 0103, 0553, 0655, 0757, 0796, 0916, 1100). Rồi:

```powershell
python -m cuboidqc.evaluation.pilot_kit setup --plan configs/pilot_plan.csv     # tự tạo 16 task trong project cuboid-qc-demo, in link từng người
docker compose -f docker-compose.yml -f docker-compose.pilot.yml up -d --build  # server QC với ego pose của các cảnh
```

`setup` kiểm dữ liệu cảnh trước khi động tới CVAT, chạy lại an toàn (task còn thì bỏ qua, task đã bị xóa trên CVAT thì tạo lại).
Chạy lại từ đầu: đổi `--prefix` và xóa `data/pilot/rounds.csv`, `data/pilot/started.json`.

## Đo thời gian
| Thời gian | Cách đo | Ghi chú |
|---|---|---|
| **Thời gian label** | `pilot_kit start --task "<tên task>"` khi bắt đầu; `review` ghi giờ mỗi lần nộp | Báo cáo hai số: tới lần nộp đầu và tới lúc xong. **Quên `start` thì task thiếu thời gian** |
| **Thời gian QC của người dùng** | Panel hiện thời gian mỗi lần Chạy QC (`1558 box • 6,2 s`) và cộng dồn theo job | `Log cho lead` > `Lưu log` có dòng `QC_TIME` (số lần, tổng giây) |
| **Thời gian QC của máy** | `pilot_kit qctime` | Đo đọc nhãn + point cloud + tính trên mọi task, ghi `data/pilot/qc_time.csv` |

Thời gian label của nhóm tool **đã gồm** thời gian chạy QC và xem cờ: đó chính là chi phí thật của việc dùng tool.
Bấm giờ bằng tay nên sai số cỡ vài chục giây; đừng so sánh chênh lệch dưới 1 phút.

## Nhật ký thao tác (tool yếu ở đâu)
Extension ghi nhật ký trong trình duyệt: mỗi lần Chạy QC (thời gian, số cờ từng loại), cờ nào **đã biến mất sau khi sửa hoặc xóa**, cờ bị `Báo nhầm`,
mục đã bấm xem, mục bị bỏ vì box đã xóa. Cuối buổi: `Log cho lead` > **`Lưu nhật ký`** được `nhat_ky_job<số>.csv`. Gom các file rồi:

```powershell
python -m cuboidqc.evaluation.usage_report nhat_ky_job*.csv --out data/pilot/usage_report.md
```

Bảng theo từng loại cờ: số cờ lần chạy đầu, tỉ lệ báo nhầm, tỉ lệ đã xử lý, số lần bấm xem, thời gian QC, kèm nhận xét gợi ý (rule báo nhầm nhiều, rule bị bỏ qua).
Đây là **hành vi**, không phải độ chính xác: cờ không bị đánh dấu chưa chắc đúng, cờ biến mất chưa chắc đã sửa đúng.

## Mỗi người làm
1. Mở đúng job của mình (xem `configs/pilot_plan.csv`). **Bấm giờ:** `pilot_kit start --task "<tên task>"`.
2. **baseline:** soát và sửa bằng mắt, không mở panel QC. **tool:** bấm Chạy QC, sửa box, cờ sai thì bấm `Báo nhầm`.
3. Lưu trong CVAT (Ctrl+S), rồi nộp: `pilot_kit review --task "<tên task>"`.
   Muốn làm lại một task từ đầu: `pilot_kit reset --task "<tên task>"` (ghi đè nhãn trên job bằng nhãn gốc có lỗi chèn, xóa giờ bắt đầu và các vòng đã chấm của task đó; mọi chỉnh sửa đang có sẽ mất).
4. Bị trả lại thì tìm tiếp và nộp lại. Mỗi lần nộp đều được ghi, nên không nộp thử.

Không mở thư mục `data/` trong lúc làm (có đáp án trong `injected.json`).

## Xem kết quả
```powershell
python -m cuboidqc.evaluation.pilot_kit report --plan configs/pilot_plan.csv
```

## Giới hạn (phải nói rõ khi báo cáo)
- Lỗi là **lỗi cấy**, không phải lỗi gán nhãn tự nhiên. Kết quả chỉ nói về việc tìm và sửa lỗi cấy.
- **Reviewer tự động** với ngưỡng do nhóm đặt (0,7 và 0,5), không phải reviewer người.
- **8 cặp vẫn là mẫu nhỏ:** chỉ phát hiện được chênh lệch lớn và nhất quán.
- Người làm trong nhóm biết trước có những loại lỗi nào; người ngoài sẽ cho số khác.
- Khác biệt giữa người và hiệu ứng học chưa được kiểm soát.
- Ngưỡng ít điểm LiDAR của bộ `n2_04c` (0,05) được chọn trên chính 8 cảnh này (231 xuống 67 lượt cờ, vẫn bắt đủ 8/8 box ma,
  tổng lỗi cấy bắt được 15 xuống 12), nên kết quả của tool trên các cảnh này đẹp hơn trên dữ liệu mới.
