# Khảo sát quy trình quản lý chất lượng gán nhãn và kế hoạch làm (N2-04C)

Lập ngày 04/12/2026. Bổ sung cho [`QUY_TRINH.md`](QUY_TRINH.md) (quy trình CVAT và nuScenes).

**Cách đọc nguồn:** số dòng (d.) là dòng trong bản text `pdftotext` lưu ở `data/survey/process/<id>.txt` (không commit).
Chỉ đọc **các mục về quy trình và QA**, không đọc toàn văn. Không bài nào đo riêng quy trình QC cho cuboid 3D.

## 1. Nguồn nói gì

| # | Nguồn | Loại | Trích | Dùng cho |
|---|---|---|---|---|
| S1 | Klie, Eckart de Castilho, Gurevych, *Analyzing Dataset Annotation Quality Management in the Wild* ([arXiv 2307.08153](https://arxiv.org/abs/2307.08153)) | Tổng quan, đăng ở Computational Linguistics; ngành NLP | d.91-142: lập kế hoạch → gán theo **đợt** → đánh giá chất lượng → đạt thì chốt, không đạt thì sửa / đào tạo lại / sửa guideline; nên làm **pilot** trước; thêm bước validation sau gán. d.215-229: trả lại cho annotator sửa; phản hồi; **kiểm lỗi tự động bằng luật** ("it is possible to write checks that automatically find issues and sometimes even correct them"). d.576-608: cấy mẫu đối chứng (control instances), kiểm tay, ước lượng tỷ lệ lỗi thường cần ít nhất 500 mẫu | Khung quy trình chính |
| S2 | Tseng, Stent, Maida, *Best Practices for Managing Data Annotation Projects* ([arXiv 2009.11654](https://arxiv.org/abs/2009.11654)) | Hướng dẫn thực hành (Bloomberg) | d.211-216: pilot ngắn để thử guideline; một người giữ guideline. d.261, 338-344: lấy mẫu ngẫu nhiên để QA, thống nhất tỷ lệ kiểm từ đầu, tăng giảm theo tỷ lệ lỗi; công cụ nên hỗ trợ phản hồi và theo dõi chất lượng | Review, lấy mẫu, phản hồi |
| S3 | *The ApolloScape Open Dataset* ([arXiv 1803.06184](https://arxiv.org/abs/1803.06184)) | Bộ dữ liệu lái xe tự động, có nhãn 3D | d.475-476: đào tạo bằng hướng dẫn, qua **bài kiểm tra** mới được gán; sau gán có **review** bởi người có kinh nghiệm, kiểm cả độ phủ và tính nhất quán theo thời gian; **qua hai reviewer** mới được nhận | Ví dụ thật của ngành |
| S4 | *RE for AI in Practice: Managing Data Annotation Requirements for AI Autonomous Driving Systems* ([arXiv 2511.15859](https://arxiv.org/abs/2511.15859)) | Phỏng vấn chuyên gia | d.130: vòng Plan-Do-Check-Act cho guideline; d.140: tự động hóa chỉ **hỗ trợ**, không thay người; d.154: quản lý phiên bản yêu cầu gán nhãn; d.158: đào tạo, kiểm có hệ thống, tiêu chí rõ | Quản lý guideline và luật |
| S5 | *Position: Early-Stage Quality Assurance in Annotation Pipelines Is More Cost-Effective Than Late-Stage Validation* ([arXiv 2605.15714](https://arxiv.org/abs/2605.15714)) | Bài **quan điểm**, mô hình lý thuyết | d.95-140: ba điểm chạy QA: T0 (sau pre-label), T1 (sau nộp, trước review), T2 (sau review). d.216-219: nếu tỷ lệ phát hiện như nhau thì thời điểm không đổi tỷ lệ lỗi cuối, chỉ đổi chi phí. d.365: giả thuyết "kiểm sớm rẻ hơn" **chưa được kiểm chứng** | Đặt tên điểm chạy QC; câu hỏi để đo |

Chưa đọc: ISO/IEC 5259-4:2024 (phần gán nhãn của bộ chuẩn chất lượng dữ liệu cho ML, [trang ISO](https://www.iso.org/standard/81093.html)); tiêu chuẩn phải mua, chỉ biết phạm vi qua kết quả tìm kiếm.
Tìm kiếm không thấy chuẩn ngành nào quy định ngưỡng nghiệm thu cho cuboid 3D, và không thấy thí nghiệm nào đo "QC tự động trước review làm giảm số vòng trả lại" trên cuboid 3D.

## 2. Quy trình rút ra

```mermaid
flowchart TD
    P[Lập kế hoạch: guideline, luật QC có phiên bản] --> T[Đào tạo + bài kiểm tra]
    T --> PI[Pilot nhỏ]
    PI --> B[Gán một đợt]
    B --> Q1[T1: QC tự động trước khi nộp]
    Q1 --> FIX[Annotator xử lý cờ]
    FIX --> R[Reviewer: xem cờ + lấy mẫu soát tay]
    R --> D{Đợt đạt?}
    D -- Không --> RW[Trả lại / phản hồi / đào tạo lại / sửa guideline]
    RW --> B
    D -- Đạt --> ACC[Nghiệm thu, export]
    ACC --> M[Đo: tỷ lệ lỗi, số vòng, cờ đúng/nhầm]
    M --> P
```

| Thành phần | Nguồn | Repo hiện có |
|---|---|---|
| Guideline và luật có phiên bản | S2, S4 | Bộ luật có id (`rules_id`), ghi vào ghi chú cờ |
| Đào tạo, bài kiểm tra | S1, S3 | Chưa có |
| Pilot | S1, S2 | `pilot_kit` (chưa ai chạy) |
| Kiểm tự động bằng luật | S1, S5 | Có: 4 kiểm tra của đề |
| Review của người | S1, S3, S4 | Có ✓/✗ cho cờ; chưa có bước review bắt buộc |
| Lấy mẫu soát tay (bắt lỗi tool không thấy, ví dụ thiếu box) | S2 | Chưa có |
| Trả lại, phản hồi | S1, S2 | Chỉ đếm vòng trong pilot |
| Đo tỷ lệ lỗi | S1 | Có precision của cờ; chưa đo lỗi lọt |

## 3. Kế hoạch làm (4 người)

Tên người và hạn cuối chưa có, nên ghi theo vai và theo tuần.

| Tuần | Việc | Ai | Xong khi |
|---|---|---|---|
| 1 | Vẽ quy trình hiện tại; gửi mentor sơ đồ mục 2 và câu hỏi (baseline, luật, dữ liệu) | N1, N2 | Mentor xác nhận bằng văn bản |
| 1 | Thử trên CVAT local với job 3D: stage, state, Issue, webhook `update:job` | N3 | Bảng "dùng được / không", có ảnh |
| 1 | Viết guideline ngắn 1–2 trang cho pilot (4 rule, ngưỡng, tiêu chí trả lại), ghi phiên bản | N4 | Cả nhóm đọc, thống nhất |
| 2 | Chia lại pilot cho 4 người; đào tạo + 1 task thử không tính số | Cả nhóm | Mỗi người qua task thử |
| 2 | Chạy pilot: người làm tay so với người có tool hỗ trợ | Cả nhóm | `rounds.csv` đủ 8 task |
| 2 | Review tay cờ trên job demo, đánh ✓/✗ (mục tiêu ≥ 50 cờ) | N1, N2 | CSV precision theo từng rule |
| 3 | Sửa tool theo kết quả: điều kiện nộp, ô lý do cho cờ ✗, báo cáo cho reviewer | N3 | Test qua, mentor xem demo |
| 3 | Soát tay một mẫu job đã qua QC để đếm lỗi lọt | N4 | Số lỗi lọt theo loại |
| 4 | Báo cáo: quy trình trước/sau, số đo, giới hạn; slide | Cả nhóm | Nộp |

### Chỉ số
| Chỉ số | Cách đo | Vai trò |
|---|---|---|
| Số vòng bị trả lại | Pilot, hai nhóm | Chỉ số của đề |
| IoU 3D trước/sau | So với gold, lần nộp đầu | Chỉ số của đề |
| Precision của cờ | ✓/✗ | Biết rule nào đáng giữ |
| Lỗi lọt | Soát tay mẫu sau QC | Biết tool bỏ sót gì |
| Thời gian mỗi task | `pilot_kit start` | Tham khảo |

### Rủi ro
- Mẫu pilot rất nhỏ (4 người), chỉ thấy xu hướng. S1 khuyên ước lượng tỷ lệ lỗi thường cần ≥ 500 mẫu.
- Lỗi trong pilot là lỗi cấy nhân tạo.
- CVAT không có Review mode cho 3D (xem `QUY_TRINH.md`), nên bước review dựa vào panel của tool; chưa thử Issue trên 3D.
- Không có bằng chứng sẵn rằng kiểm sớm giảm vòng trả lại (S5): đó là **giả thuyết pilot cần đo**, không được viết như kết luận.
