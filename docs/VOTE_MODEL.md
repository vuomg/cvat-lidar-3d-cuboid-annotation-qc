# So nhãn với dự đoán của model (vote)

Phần mở rộng **ngoài 4 rule của đề**, chạy bằng lệnh, **chỉ đọc**. Panel extension chưa hiển thị kết quả này.

## Cách chạy
1. Chạy detector trên nuScenes bằng công cụ của nó (ví dụ [OpenPCDet](https://github.com/open-mmlab/OpenPCDet), cần GPU và bộ dữ liệu nuScenes), lấy file kết quả chuẩn nuScenes (`results_nusc.json`). Đổi tên file theo model.
2. So với nhãn:
   ```powershell
   python -m cuboidqc.cvat.vote --job 78 --pred transfusion.json
   python -m cuboidqc.cvat.vote --demo data/demo_scene-0103 --pred transfusion.json centerpoint.json voxelnext.json
   ```
   `--demo` chạy ngoại tuyến và đếm số lỗi cấy được bắt. Chi tiết ghi vào `data/vote/`.

## Gợi ý được đưa ra
| Mã | Điều kiện |
|---|---|
| `MODEL_OFFSET` | quá nửa số model đặt tâm lệch hơn 0,5 m và đồng ý với nhau |
| `MODEL_SIZE` | quá nửa số model thấy một chiều lệch hơn 1,3 lần, cùng hướng |
| `MODEL_HEADING` | quá nửa số model quay ngược (từ 120°); không xét người đi bộ và rào chắn |
| `MODEL_NO_OBJECT` | không model nào thấy vật ở đó |
| box có thể thiếu | quá nửa số model thấy vật trong phạm vi gán nhãn mà không có box |

## Giới hạn
- **Chưa chạy với model thật**: các ngưỡng trên do nhóm đặt, chưa hiệu chỉnh, độ chính xác chưa đo.
- Trong nuScenes mini chỉ `scene-0103` và `scene-0916` thuộc tập val; cảnh khác model đã học nên kết quả đẹp hơn thật.
- Không tìm box trùng (đã có rule `OVERLAP`). Model cùng học một bộ dữ liệu nên hay sai giống nhau.
