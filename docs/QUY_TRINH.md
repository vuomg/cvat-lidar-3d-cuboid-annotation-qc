# Quy trình gán nhãn cuboid 3D và vị trí của bước QC

Bước 1 theo góp ý của mentor: tìm hiểu quy trình chuẩn từ đầu đến cuối, rồi mới thiết kế bước QC.
Tra cứu ngày 04/12/2026, bổ sung 09/12/2026. Mục 1–3 lấy từ tài liệu (nguồn ở cuối, số trong ngoặc vuông). Mục 4 là **đề xuất của nhóm**, chưa được mentor duyệt, chưa chạy thử.

## 1. Quy trình theo tài liệu CVAT [1]

```mermaid
flowchart TD
    A[Tạo Organization / Project / Task<br/>CVAT tự chia job] --> B[Tùy chọn: job ground truth,<br/>hướng dẫn cho annotator, webhook]
    B --> C[Giao job - stage Annotation]
    C --> D[Annotator gán nhãn]
    D --> E[Giao job cho validator - stage Validation]
    E --> F[Validator xem, báo issue]
    F --> G{Cần sửa?}
    G -- Có --> C
    G -- Không --> H[Tùy chọn: xem Analytics]
    H --> I[Export dữ liệu]
```

Stage không phải là role [2]:

| Stage | Được làm gì (theo [2]) |
|---|---|
| Annotation | Công cụ gán nhãn; mặc định không báo được issue |
| Validation | Công cụ QA, báo issue; mặc định không sửa được nhãn |
| Acceptance | Không thêm quyền, chỉ đánh dấu job đã xong |

Review thủ công [3]: validator tạo issue trên frame; người sửa ghi comment và bấm **Resolve** (mở lại bằng **Reopen**); sửa xong thì đổi state sang **Complete**.
"Trả lại" được thực hiện bằng cách giao lại job về stage Annotation [1][3].

### Giới hạn của CVAT với dữ liệu 3D (quan trọng)
- Trang Manual QA ghi: *"The Review mode is not applicable for 3D tasks."* [3]
- Trang Auto QA ghi: *"Quality estimation only supports 2d tasks."* [4] (ground truth / honeypot chấm tự động). Trang này gắn nhãn CVAT Online / Enterprise.
- Honeypot chỉ dùng cho task ảnh, không hỗ trợ track [4].

Nghĩa là với cuboid 3D, theo tài liệu, CVAT **không có sẵn** chấm chất lượng tự động và chế độ Review. Đây là khoảng trống mà bước QC của nhóm có thể lấp.
Chưa thử trên bản CVAT local của nhóm.

## 2. Quy trình của nuScenes [5][6]
- Chọn cảnh, lấy keyframe 2 Hz, gán 23 class kèm attribute và cuboid (x, y, z, rộng, dài, cao, yaw) [6].
- Gán liên tục mọi vật có **ít nhất 1 điểm LiDAR hoặc radar** [5][6].
- Công ty gán nhãn là Scale.ai; nhóm nuTonomy kiểm tra và kiểm soát chất lượng dữ liệu (lời cảm ơn trong [6]).
- Bài báo chỉ viết: *"Using expert annotators and multiple validation steps, we achieve highly accurate annotations."* [6]. **Không mô tả** các bước validation đó.

Quy định trong hướng dẫn annotator [5]:
- Cuboid phải rất khít, không bỏ sót điểm LiDAR; bao cả phần nhô ra, trừ gương chiếu hậu.
- Vật ít điểm: dùng ảnh camera để chắc kích thước đúng.
- Không đặt nhiều hơn một box cho một vật.
- Tự kiểm: xem từng cuboid ở từng frame, điểm nằm trong box và nhìn hợp lý trên ảnh.
- Về hướng chỉ có câu chung "use your best judgment"; không thấy quy trình review của người thứ hai.

## 3. Đối chiếu 4 rule của đề

| Rule của đề | Liên hệ với [5] |
|---|---|
| Quá ít điểm LiDAR | [5] cho phép gán từ 1 điểm LiDAR **hoặc radar**. Ngưỡng cao hơn là của nhóm, nên chỉ nên là cảnh báo |
| Cuboid chồng nhau | Gần với "không đặt nhiều hơn một box cho một vật" |
| Kích thước phi lý theo class | [5] yêu cầu box khít, không đưa bảng kích thước |
| Hướng ngược chiều di chuyển | [5] không có quy tắc riêng |

## 4. Đề xuất: đặt QC vào quy trình (chưa được duyệt)

```mermaid
flowchart TD
    A[Annotator gán nhãn xong, Ctrl+S] --> B[Chạy QC]
    B --> C{Còn lỗi ERROR<br/>chưa xem?}
    C -- Có --> D[Bấm từng lỗi: Đúng hoặc Sai]
    D --> C
    C -- Không --> E{Có lỗi đánh Đúng?}
    E -- Có --> F[Sửa box, Ctrl+S]
    F --> B
    E -- Không --> G[Soát bằng mắt box thiếu]
    G --> H[Đổi state Completed, giao sang stage Validation]
    H --> I[Reviewer chạy QC, xem file xuất cờ Sai, soát mẫu]
    I --> J{Đạt?}
    J -- Không: state Rejected, giao về Annotation, đếm 1 vòng --> A
    J -- Đạt --> K[Stage Acceptance, export]
```

### Người gán, sau khi bấm Chạy QC
1. **Xem từng lỗi** (ERROR trước): bấm dòng để tới box. Lỗi thật đánh `Đúng`, báo nhầm đánh `Sai`.
2. **Sửa** box có lỗi thật trong CVAT, `Ctrl+S`, **Chạy lại QC**. Lặp đến khi không còn lỗi chưa xử lý.
3. **Soát bằng mắt** box còn thiếu: 4 rule không phát hiện được.
4. **Nộp:** *Menu > Change job state > Completed* [3]; owner/maintainer giao job sang stage `Validation` [2][3].
   Nếu có cờ đánh `Sai`, bấm `Xuất` và gửi kèm.

Cảnh báo (WARNING) không bắt buộc xử lý.

### Reviewer
1. Chạy QC lại trên job đã nộp.
2. Đối chiếu file xuất của người gán, xem lại các cờ đánh `Sai`, soát thêm một số frame.
3. Đạt: stage `Acceptance`. Không đạt: state `Rejected`, giao lại stage `Annotation`, tính **một vòng trả lại**.
   Nếu người nhận không dùng extension thì bấm `Ghi vào job` để cờ nằm trong thuộc tính của box.

State của job có bốn giá trị `new`, `in progress`, `rejected`, `completed` [9]; tài liệu không mô tả thao tác trả lại bằng `rejected`, nên quy ước trên là của nhóm.

| Câu hỏi | Đề xuất | Hiện repo đã có? |
|---|---|---|
| QC chạy khi nào | Trước khi nộp, reviewer chạy lại | Chỉ chạy khi người dùng bấm. **Chưa có** bắt buộc |
| Điều kiện nộp | Không còn lỗi ERROR chưa xử lý | Panel nhắc bước tiếp theo, **không chặn** |
| Cờ báo nhầm | Đánh `Sai`, reviewer xem lại | Lưu trong trình duyệt của người gán, **phải xuất file** mới chuyển được; chưa có ô lý do |
| Reviewer báo lỗi ở đâu | Danh sách cờ trong panel (vì Review mode không dùng cho 3D [3]) | Có |
| Đếm vòng trả lại | Mỗi lần giao lại về Annotation | Chỉ có trong bộ pilot (`pilot_kit`) |
| Tự động hóa | Webhook `update:job` gọi server QC khi job đổi trạng thái [7] | **Chưa làm** |

Lưu ý về webhook: [7] chỉ mô tả CVAT gửi HTTP request khi có sự kiện; không nói webhook **chặn** được việc đổi stage. Vì vậy "bắt buộc" phải làm bằng quy định
(reviewer trả lại job chưa chạy QC) hoặc để server phát hiện sau và đưa job về Annotation (chưa kiểm khả thi).

Tool không phát hiện được **thiếu box**, nên reviewer vẫn phải soát phần này bằng mắt.

## 5. Việc tiếp theo
1. Vẽ quy trình **hiện tại** của nhóm (ai gán, ai review, trả lại bằng cách nào, lỗi hay gặp). Tài liệu này chưa có phần đó.
2. Gửi mentor mục 1 và 4 để xác nhận.
3. Thử trên CVAT local: stage/state trên job 3D, Issue có dùng được không, webhook `update:job`.
4. Sau khi được duyệt mới sửa tool; đo bằng pilot ([`PILOT_MINI.md`](PILOT_MINI.md)): người làm tay so với người có tool hỗ trợ.

## Nguồn
1. CVAT, Complete workflow guide for organizations: https://docs.cvat.ai/docs/guides/workflow-org/
2. CVAT, User roles (mục Job Stage): https://docs.cvat.ai/docs/account_management/user-roles/
3. CVAT, Manual QA and Review: https://docs.cvat.ai/docs/qa-analytics/manual-qa/
4. CVAT, Automated QA, Review & Honeypots: https://docs.cvat.ai/docs/qa-analytics/auto-qa/
5. nuScenes annotator instructions: https://github.com/nutonomy/nuscenes-devkit/blob/master/docs/instructions_nuscenes.md
6. Caesar et al., nuScenes: A multimodal dataset for autonomous driving: https://arxiv.org/abs/1903.11027
7. CVAT, Webhooks: https://docs.cvat.ai/docs/administration/community/advanced/webhooks/
8. pixldata, 3D Point Cloud Annotation (kiểm tra bằng script trước, người chỉ xem mục bị cờ): https://pixldata.com/blog/3d-point-cloud-annotation
9. CVAT, Vocabulary (State, Stage): https://docs.cvat.ai/docs/getting_started/vocabulary/

Tài liệu CVAT là bản trực tuyến hiện hành, có thể khác phiên bản CVAT đang chạy ở máy nhóm.
