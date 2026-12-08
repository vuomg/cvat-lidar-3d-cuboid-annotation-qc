# Demo: QC cuboid 3D (4 rule của đề) trên CVAT local

## Chuẩn bị
```powershell
docker compose -f docker-compose.yml -f docker-compose.pilot.yml up -d --build
```
Cần `data/pilot/meta.json` (do `pilot_kit setup` tạo) và `.env.cvat` đã điền.

## Kịch bản (khoảng 5 phút), dùng job 67 (scene-0103, nhóm tool của A1)
Job demo để trình bày thì **không dùng lấy số pilot**; nếu dùng job 67 để demo, A1 làm bù bằng một cảnh khác.

1. **Quy trình:** mở sơ đồ trong [`KE_HOACH.md`](KE_HOACH.md): QC nằm sau khi nộp, trước reviewer.
2. **Gate backend:**
   ```powershell
   python -m cuboidqc.cvat.gate --job 67
   ```
   In quyết định `PASS` / `NEED_REVIEW` và tạo `data/gate/job67.html`. Chỉ đọc, không sửa job.
3. **Báo cáo:** mở file HTML, bấm số frame để nhảy tới CVAT.
4. **Trong CVAT:** mở panel extension, Chạy QC, xem cờ hướng ngược, đánh ✓ / ✗.
5. **Sửa rồi chấm:**
   ```powershell
   python -m cuboidqc.evaluation.pilot_kit review --task "demo2|scene-0103|A1|tool"
   ```
   Lệnh này ghi một vòng vào `rounds.csv`. Trước khi chạy pilot thật, xóa dòng demo trong file đó.

## Đã kiểm ngày 05/12/2026 (chạy gate trên 4 job nhóm tool, ego pose đúng cảnh)
| Job | Cảnh | Box bị gắn cờ |
|---|---|---|
| 61 | scene-0757 | 50 |
| 63 | scene-0061 | 78 |
| 65 | scene-0655 | 59 |
| 67 | scene-0103 | 50 |

Lỗi cấy được gắn cờ: hướng ngược 9/9, kích thước 7/7, chồng nhau 4/4, ít điểm 4/4.

## Phải nói rõ khi demo
- 24/24 là **lỗi cấy nhân tạo**, không phải độ chính xác thực tế.
- Số box bị cờ lớn hơn nhiều số lỗi cấy. Các cờ còn lại **chưa được kiểm**, có thể phần lớn là báo nhầm; vì vậy gate không tự trả bài.
- Chưa tự chạy khi nộp bài (chưa có webhook). Gate được chạy bằng lệnh.
