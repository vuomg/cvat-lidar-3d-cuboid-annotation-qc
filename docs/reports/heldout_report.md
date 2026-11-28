# Danh gia held-out (cross-validation theo scene)

- 10 scene, 5 fold; moi box test dung dung mot lan (tong 18538 box).
- **trong mau**: profile tinh tu tat ca scene (nhu danh gia truoc day). **held-out**: profile chi tu scene train.
- Cac class it hon 50 mau train dung khoang dinh san (prior) thay vi thong ke, o ca hai che do.
- Chi BAD_SIZE va LOW_LIDAR_PTS phu thuoc profile; ba checker con lai khong bi anh huong.

## Co tren nhan goc (cang nhieu co hon khi held-out = trong mau da che bot bat thuong)

| Checker | trong mau | held-out | chenh |
|---|---|---|---|
| BAD_SIZE | 109 (1%) | 1853 (10%) | +1744 |
| LOW_LIDAR_PTS | 273 (1%) | 484 (3%) | +211 |

## BAD_SIZE held-out theo class (class it vat the that thuong bi co nhieu)

| Class | Bi co | So box | Ty le |
|---|---|---|---|
| movable_object.barrier | 703 | 2323 | 30% |
| movable_object.trafficcone | 222 | 1378 | 16% |
| vehicle.construction | 196 | 196 | 100% |
| vehicle.motorcycle | 195 | 471 | 41% |
| vehicle.truck | 149 | 649 | 23% |
| vehicle.car | 145 | 7619 | 2% |
| static_object.bicycle_rack | 54 | 54 | 100% |
| human.pedestrian.adult | 52 | 4765 | 1% |
| movable_object.pushable_pullable | 41 | 82 | 50% |
| human.pedestrian.construction_worker | 26 | 193 | 13% |

## Recall tren loi tu chen

| Muc loi | trong mau | held-out |
|---|---|---|
| BAD_SIZE x1.0 | 1% (9/1000) | 9% (91/1000) |
| BAD_SIZE x1.15 | 20% (199/1000) | 28% (277/1000) |
| BAD_SIZE x1.3 | 70% (699/1000) | 75% (748/1000) |
| BAD_SIZE x1.6 | 97% (971/1000) | 96% (964/1000) |
| BAD_SIZE x2.0 | 100% (997/1000) | 98% (977/1000) |
| BAD_SIZE x0.7 | 74% (744/1000) | 76% (756/1000) |
| BAD_SIZE x0.5 | 99% (986/1000) | 98% (976/1000) |
| LOW_LIDAR_PTS giu 50% diem | 4% (43/1000) | 6% (60/1000) |
| LOW_LIDAR_PTS giu 25% diem | 19% (187/1000) | 20% (201/1000) |
| LOW_LIDAR_PTS 0 diem | 59% (590/1000) | 59% (589/1000) |

## Tung fold

| Test scene | So box | BAD_SIZE (trong mau / held-out) | LOW_LIDAR_PTS (trong mau / held-out) |
|---|---|---|---|
| 2fc3753772e241f2ab2cd16a784cc680, cc8c0bf57f984915a77078b10eb33198 | 5303 | 15 / 603 | 72 / 241 |
| 325cef682f064c55a255f2625c533b75, d25718445d89453381c659b9c8734939 | 3333 | 9 / 146 | 93 / 108 |
| 6f83169d067343658251f72e1dd17dbc, de7d80a1f5fb4c3e82ce8a4f213b450a | 3767 | 40 / 777 | 28 / 50 |
| bebf5f5b2a674631ab5c88fd1aa9e87a, e233467e827140efa4b42d2b4c435855 | 3329 | 0 / 205 | 53 / 60 |
| c5224b9b454b4ded9b5d2d2634bbda8a, fcbccedd61424f1b85dcbf8f897f9754 | 2806 | 45 / 122 | 27 / 25 |
