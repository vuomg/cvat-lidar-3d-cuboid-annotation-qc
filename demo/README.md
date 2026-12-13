# Cảnh demo: nuScenes scene-0103

Một cảnh đã cài lỗi sẵn để thử tool mà **không cần tải nuScenes**: 40 frame point cloud (`frames/*.pcd`), nhãn
(`annotations.json`, `labels.json`), ego pose (`meta.json`) và đáp án (`injected.json`).

## Chạy thử

Cần CVAT chạy local, file `.env.cvat` đã điền và extension đã nạp (xem [SETUP.md](../SETUP.md) mục 3 và 5).

```powershell
python -m cuboidqc.cvat.setup --demo demo/scene-0103
docker compose -f docker-compose.yml -f docker-compose.scene0103.yml up -d --build
```

Mở job in ra ở cuối lệnh đầu rồi bấm **QC** → **Chạy QC**.

Nếu lệnh đầu báo project `cuboid-qc-demo` đã tồn tại: thêm `--recreate` sẽ **xóa project đó cùng mọi task bên trong**
rồi tạo lại. Đừng dùng nếu trong đó còn việc bạn muốn giữ.

## Kết quả mong đợi (luật mặc định)

1558 cuboid, 43 bị cờ. Trong đó đủ 7 lỗi cài thử thuộc 4 kiểm tra của đề:

| Lỗi cài thử | Frame | Cờ |
|---|---|---|
| Xe quay ngược | 7, 8, 9 | `HEADING_REVERSED` |
| Ô tô sai kích thước | 2 | `BAD_SIZE` |
| Người đi bộ sai kích thước | 14 | `BAD_SIZE` |
| Box vẽ trùng | 38 | `OVERLAP` |
| Box không có vật | 28 | `LOW_LIDAR_PTS` |

Các cờ còn lại nằm trên nhãn nuScenes gốc (phần lớn là `BAD_SIZE`, lặp qua nhiều frame). `injected.json` còn có 2 box bị
dịch vị trí; 4 kiểm tra mặc định không nhằm bắt loại này.

## Nguồn dữ liệu

Trích và chuyển đổi từ **nuScenes v1.0-mini** © Motional, có sửa nhãn (chèn lỗi). Chỉ dùng cho mục đích **phi thương mại**,
theo [điều khoản sử dụng của nuScenes](https://www.nuscenes.org/terms-of-use)
(CC BY-NC-SA 4.0). Dữ liệu trong thư mục này không thuộc giấy phép của mã nguồn.

Caesar và cộng sự, *nuScenes: A multimodal dataset for autonomous driving*, CVPR 2020
([arXiv:1903.11027](https://arxiv.org/abs/1903.11027)).
