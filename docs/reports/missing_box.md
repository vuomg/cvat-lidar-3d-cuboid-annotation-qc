# Tìm box thiếu bằng bỏ phiếu của detector

Model: centerpoint_pp, transfusion_l, voxelnext. Ngưỡng tin cậy centerpoint_pp 0.5, transfusion_l 0.5, voxelnext 0.5, cần ≥5 điểm (bỏ lớp sát đất) trong box đề xuất.

- **Bắt được**: với mỗi box GT, giả sử người gán bỏ sót đúng box đó, tool có báo thiếu ở chỗ đó không.
- **Báo nhầm**: đề xuất đủ phiếu trên nhãn GT đầy đủ (không ai bỏ sót), tính trên 100 frame.
- Weight công khai train trên split train của nuScenes; chỉ scene-0103 và scene-0916 thuộc split val. Số trên các cảnh train là lạc quan.
- **Server QC dùng**: mọi model cùng thấy (dòng cuối mỗi bảng), mức Cảnh báo (không chặn nộp).

## Cả 8 cảnh

| Cấu hình | Bắt được: box ≥5 điểm | Bắt được: mọi box | Báo nhầm / 100 frame |
|---|---|---|---|
| chỉ centerpoint_pp | 5139/6268 (82,0%) | 5339/10448 (51,1%) | 48,6 |
| chỉ transfusion_l | 4387/6268 (70,0%) | 4490/10448 (43,0%) | 3,4 |
| chỉ voxelnext | 5233/6268 (83,5%) | 5436/10448 (52,0%) | 38,4 |
| bỏ phiếu ≥1/3 | 5422/6268 (86,5%) | 5641/10448 (54,0%) | 62,5 |
| bỏ phiếu ≥2/3 | 5049/6268 (80,6%) | 5232/10448 (50,1%) | 22,9 |
| bỏ phiếu ≥3/3 | 4225/6268 (67,4%) | 4336/10448 (41,5%) | 2,8 |

## Chỉ cảnh thuộc split val (scene-0103, scene-0916)

| Cấu hình | Bắt được: box ≥5 điểm | Bắt được: mọi box | Báo nhầm / 100 frame |
|---|---|---|---|
| chỉ centerpoint_pp | 1913/2247 (85,1%) | 1966/3748 (52,5%) | 107,4 |
| chỉ transfusion_l | 1653/2247 (73,6%) | 1688/3748 (45,0%) | 11,1 |
| chỉ voxelnext | 1969/2247 (87,6%) | 2039/3748 (54,4%) | 75,3 |
| bỏ phiếu ≥1/3 | 2016/2247 (89,7%) | 2082/3748 (55,5%) | 130,9 |
| bỏ phiếu ≥2/3 | 1909/2247 (85,0%) | 1969/3748 (52,5%) | 53,1 |
| bỏ phiếu ≥3/3 | 1585/2247 (70,5%) | 1619/3748 (43,2%) | 8,6 |

## Chi tiết theo nhóm (bỏ phiếu ≥3/3, cả 8 cảnh)

| Nhóm | Bắt được |
|---|---|
| Barrier | 391/1136 (34,4%) |
| Bus | 119/189 (63,0%) |
| Car | 2257/4926 (45,8%) |
| Construction_vehicle | 72/127 (56,7%) |
| Pedestrian | 1127/3056 (36,9%) |
| Trailer | 43/51 (84,3%) |
| Truck | 222/487 (45,6%) |
| Two_wheels | 105/476 (22,1%) |
| 0 điểm | 9/1595 (0,6%) |
| 1–4 điểm | 102/2585 (3,9%) |
| 5–19 điểm | 1551/2892 (53,6%) |
| ≥20 điểm | 2674/3376 (79,2%) |

## Theo cảnh (bỏ phiếu ≥3/3)

| Cảnh | Bắt được | Báo nhầm |
|---|---|---|
| scene-0061 | 798/2247 (35,5%) | 0 |
| scene-0103 | 642/1556 (41,3%) | 3 |
| scene-0553 | 427/1140 (37,5%) | 0 |
| scene-0655 | 710/1629 (43,6%) | 0 |
| scene-0757 | 196/462 (42,4%) | 0 |
| scene-0796 | 168/441 (38,1%) | 0 |
| scene-0916 | 977/2192 (44,6%) | 4 |
| scene-1100 | 418/781 (53,5%) | 2 |
