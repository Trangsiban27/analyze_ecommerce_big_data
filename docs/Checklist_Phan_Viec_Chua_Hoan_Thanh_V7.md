# Checklist các phần chưa hoàn thành theo khung báo cáo V7

**Ngày đối chiếu:** 20/12/2026

**Khung chuẩn:** [Cấu trúc báo cáo V7](Cau_Truc_Bao_Cao_Big_Data_Olist_V6_5_Chuong_V7.md)
**Nguồn trạng thái:** [Checklist cải thiện V6](Checklist_Cai_Thien_Do_An_BigData_Olist_V6.md), [ma trận nghiệm thu Big Data](BigData_Acceptance_Matrix_V6.md), [báo cáo tổng hợp kết quả](BAO_CAO_TONG_HOP_KET_QUA_DE_TAI_V6.md), [báo cáo phản biện](BAO_CAO_PHAN_BIEN_V6.md).

## Cách đọc

- **[ ] Còn việc:** chưa có đúng deliverable theo khung V7 hoặc chưa có bằng chứng nghiệm thu tương ứng.
- **[!] Bị chặn:** không thể đóng bằng dữ liệu/quyền hiện có; cần nguồn dữ liệu, xác nhận có thẩm quyền hoặc một vòng đánh giá mới.
- **[~] Tùy chọn:** mục P1/nâng cao; không phải điều kiện để trình bày kết quả hiện hành nếu được nêu rõ là chưa thực hiện.
- `NOT_VERIFIED`, `NOT_RUN`, `NOT_EVALUABLE_YET` và `BLOCKED_REFERENCE` là trạng thái bằng chứng, không được đổi thành PASS chỉ vì đã có mô tả thiết kế.

> **Phạm vi:** checklist này ghi việc còn thiếu so với khung báo cáo V7, kế thừa nội dung nghiên cứu V6. Nhiều kết quả kỹ thuật/nghiên cứu đã có artifact; các mục dưới đây không phủ nhận phần đã hoàn thành. Khung V7 là mục lục hướng dẫn, chưa phải bản báo cáo 5 chương đã biên tập xong.

## Tóm tắt việc còn lại

| Nhóm | Còn lại | Mức độ |
|---|---|---|
| Bản báo cáo | Chuyển nội dung đang nằm trong báo cáo tổng hợp 12 mục và các tài liệu rời thành bản cuối đúng 5 chương V7 | Cần hoàn thiện trước khi gọi bản báo cáo V7 là hoàn tất |
| Chương 2 | Hoàn thiện đối chiếu có nguồn cho đủ P1/P2/P6/P3/P7; để P4 thành nguồn phương pháp temporal riêng | Còn thiếu trong phần tổng hợp báo cáo |
| Chương 3 | Tạo/đưa vào báo cáo 8 sơ đồ lõi; đo parity A_core giữa PySpark và đầu vào ML hoặc ghi `NOT_VERIFIED` | Một phần chưa có evidence thực nghiệm |
| Chương 3 / hệ thống | Mô tả kiến trúc microservice, Docker Compose, Kafka và hai vai trò Redis đúng với implementation | Cấu hình/runtime có; nội dung chưa được đưa vào khung báo cáo |
| Chương 4 | Gắn artifact đúng lineage; nghiệm thu UI cùng run L2 nếu cần; ghi rõ phân tích lỗi nhóm chưa chạy | Một phần chưa có acceptance |
| Chương 5 | Đưa ma trận RQ/H duy nhất vào Chương 5, phân biệt kết luận với bối cảnh đánh giá | Cần hoàn thiện khi gom bản 5 chương |
| Nghiên cứu | Protocol `draft`, test `partially_exposed`, T41 `BLOCKED_REFERENCE`, E19 `NOT_EVALUABLE_YET` | Blocker nghiên cứu, không thể xóa bằng biên tập |

## A. Việc cần hoàn thiện trong bản báo cáo 5 chương

| ID | Chương/mục | Checklist còn lại | Trạng thái hiện tại | Vì sao chưa hoàn thành / điều kiện đóng |
|---|---|---|---|---|
| RPT-01 | Toàn báo cáo | [ ] Biên tập lại thành đúng 5 chương theo khung V7; giữ phụ lục, bảng, nguồn và artifact tham chiếu. | **PARTIAL — nội dung đang phân tán** | `BAO_CAO_TONG_HOP_KET_QUA_DE_TAI_V6.md` hiện có 12 mục lớn; `PROJECT_REPORT.md` và báo cáo phản biện có mục đích khác. Chưa thấy một bản cuối duy nhất theo đúng thứ tự Chương 1–5 của khung V7. Đóng khi có bản báo cáo thống nhất, không nhầm mục lục cấu trúc với nội dung đã viết. |
| RPT-02 | Chương 1 | [ ] Gom bối cảnh, mục tiêu, phạm vi, phương pháp và đóng góp thành 5 mục lớn, độ dài mục tiêu 3–4 trang. | **PARTIAL** | Thông tin có ở báo cáo tổng hợp và đề cương, nhưng chưa được đóng gói theo cấu trúc Chương 1 đã chốt. Cần rút gọn, bỏ lặp lại kết quả thực nghiệm và giữ giới hạn “dự báo tại thời điểm đặt hàng” là framing hồi cứu. |
| RPT-03 | Chương 2 | [ ] Hoàn thiện tổng quan có trích dẫn cho năm công trình review/hài lòng P1/P2/P6/P3/P7; phân nhóm mức độ liên quan và đối chiếu dữ liệu, nhãn, feature, split, metric. [ ] Trình bày P4 riêng như nguồn phương pháp temporal. | **PARTIAL** | Evidence hiện được kiểm tra sâu và trình bày trong báo cáo chủ yếu là P1/P2. Khung V7 yêu cầu đủ năm công trình rộng; P4 không được tính vào nhóm này. Cần xác minh nội dung từng nguồn và trích dẫn theo chuẩn lớp; không suy diễn bài báo dùng Olist hoặc cùng thời điểm dự báo khi nguồn không nói vậy. |
| RPT-04 | Chương 3, Hình 3.1–3.8 | [ ] Tạo và đặt 8 sơ đồ lõi vào Chương 3: ERD; kiến trúc hai nhánh; repair/JOIN an toàn; timeline/feature availability; cohort; quy trình ML; Research prediction/SHAP sequence; sandbox OrderPlaced → AI shadow scoring → Admin. | **NOT_CREATED / chưa thấy trong bản báo cáo** | Khung hiện mới mô tả nội dung cần vẽ; báo cáo tổng hợp chưa nhúng các sơ đồ này. Các hình Chương 7 trong `artifacts/` là biểu đồ kết quả, không thay cho 8 sơ đồ kiến trúc/phương pháp. Đóng khi có sơ đồ thực tế, đúng dataflow và chú thích đường dẫn evidence. |
| RPT-05 | Chương 3 §3.6.5 và Chương 4 §4.3.3 | [ ] Đối chiếu A_core theo từng `order_id` giữa PySpark và đầu vào ML: schema/dtype, thứ tự cột, giá trị/missingness, as-of, cohort và hash. Nếu chưa chạy, ghi nguyên trạng `NOT_VERIFIED`. | **NOT_VERIFIED** | Có bằng chứng chung chín CSV cùng source root, nhưng source root giống nhau không chứng minh cùng feature pipeline. Checklist BD-07 xác nhận chưa có parity A_core per-order. Không được đánh dấu PASS từ sơ đồ, thiết kế hoặc cùng manifest. Muốn đóng bằng PASS cần một lượt so sánh trên cùng nguồn/cohort và artifact log/hash; nếu không, bản cuối phải ghi rõ chưa xác minh. |
| RPT-06 | Chương 4 §4.1–4.11 | [ ] Chuyển kết quả hiện có vào các mục Chương 4, mỗi bảng ghi mẫu số, run/manifest, model/feature version, cách tính metric và trạng thái test. | **PARTIAL — evidence có, chưa gom theo khung** | Baseline, R, Mongo/Spark, E2/E5/E10/E12 và các phân tích khác đã có artifact, nhưng chúng nằm ở nhiều báo cáo/run khác nhau. Cần giữ tách lineage L1 `f356…` và L2 `ca33…`; không mô tả các kết quả từ hai run như một run duy nhất. |
| RPT-07 | Chương 4 §4.6 | [ ] Bổ sung bảng năm công trình P1/P2/P6/P3/P7 và cột khả năng so sánh trực tiếp; giữ P4 ở phần phương pháp temporal. | **PARTIAL** | Bảng hiện trong báo cáo tổng hợp tập trung vào P1/P2/V6. Chưa đủ đối chiếu năm công trình theo khung. Đóng bằng nguồn kiểm chứng được và nêu rõ khác biệt nhãn, timing, cohort, split, metric; không xếp hạng khi không cùng protocol. |
| RPT-08 | Chương 4 §4.10.3 | [ ] Nếu cần ghi nhận nghiệm thu giao diện Research cho lineage L2, chụp/lưu browser evidence trên chính run `ca33…` và nối vào manifest/báo cáo. | **PARTIAL — runtime/API PASS, UI evidence thiếu** | BD-09 xác nhận Research API và Stats API HTTP 200; không có screenshot/browser acceptance cùng lineage L2. UI inspection L1 trước đó không thay thế được evidence L2. Nếu không bổ sung ảnh, phải gọi đây là API/runtime acceptance và ghi UI acceptance chưa được capture. |
| RPT-09 | Chương 5 §5.1.4 | [ ] Lập một ma trận RQ/H duy nhất ở Chương 5: câu hỏi/giả thuyết, kết luận, trạng thái kết luận, evidence/run và bối cảnh evidence. | **PARTIAL — cần hợp nhất** | Kết quả và trạng thái đã có rải rác trong đề cương, báo cáo và tracker. Khung yêu cầu `conclusion_status` tách khỏi `evidence_context`; không dùng `RETROSPECTIVE` thay cho câu trả lời. Cần giữ các trạng thái như `ANSWERED_WITH_LIMITS`, `SUPPORTED`, `NOT_CONFIRMED`, `NOT_EVALUATED`, `NOT_ADJUDICATED` theo đúng evidence. |
| RPT-10 | Chương 5 §5.2–5.4 | [ ] Gom ưu điểm, hạn chế, bài học và hướng phát triển; nói rõ snapshot cố định, test exposed, giới hạn một host, E19/T41 và các kết quả fixture. | **PARTIAL — nội dung đã có ở nhiều tài liệu** | Các caveat có trong báo cáo tổng hợp/ phản biện nhưng chưa được biên tập theo các mục Chương 5 của khung. Đóng khi mọi kết luận trong Chương 5 khớp với kết quả Chương 4 và không nâng fixture thành production/model release. |
| RPT-11 | Chương 3 §3.3.5–3.3.6, §3.10.4; Chương 4 §4.10.4 | [ ] Đưa kiến trúc microservice và triển khai Docker Compose vào báo cáo; phân biệt Kafka event flow, Redis catalog/Analytics cache và Redis checkout lease; dẫn lệnh/health evidence và E13. | **PARTIAL — implementation có, báo cáo chưa phản ánh** | `compose.commerce.yml` có service containers, MongoDB, Kafka, Redis catalog và Redis lock; `docker-compose.yml` có Olist API/Mongo/Redis. Code checkout dùng Redis lease `SET NX PX` với owner-token release và fallback sang Mongo uniqueness. E13 có số đo Redis cache, nhưng Compose chạy local một host; Kafka là demo một broker. Đóng khi nội dung và evidence được đặt đúng mục, giữ giới hạn single-host, không gọi lease là HA lock hoặc benchmark là SLO. |

## B. Blocker nghiên cứu và nghiệm thu

| ID | Hạng mục | Trạng thái | Lý do chưa hoàn thành / bị block | Điều kiện có thể gỡ hoặc cách báo cáo đúng |
|---|---|---|---|---|
| RES-01 | Protocol E1/E8 | **BLOCKED_FOR_INDEPENDENT_CLAIM — `draft`** | Protocol chưa được khóa trước khi test bị xem; các output cũ khiến không thể chứng minh test chưa ảnh hưởng lựa chọn. | Không thể sửa hồi tố để gọi là preregistration. Giữ kết quả hiện tại là `RETROSPECTIVE`; muốn kết luận xác nhận cần cohort/test mới và protocol khóa trước khi mở nhãn. |
| RES-02 | Tính độc lập test | **`partially_exposed`** | Một phần test membership đã trùng hoặc có thể tái dựng từ artifact cũ; lịch sử ai đã xem metric không đủ để chứng minh độc lập. | Dùng test mới chưa bị xem, khóa protocol trước khi chấm. CI hiện tại vẫn mô tả bất định có điều kiện nhưng không khôi phục tính độc lập. |
| RES-03 | T41 — nguồn/thời gian tham chiếu | **`BLOCKED_REFERENCE`** | Chưa có attestation có thẩm quyền xác nhận lịch/timezone nguồn và baseline tham chiếu tương thích. `America/Sao_Paulo` đã được chốt cho bucket cohort tháng, nhưng không xác nhận timezone của timestamp nguồn calendar-naive. | Cần tài liệu từ owner nguồn hoặc reference được phê duyệt và kiểm tra lineage. Trước đó không so trực tiếp lịch của E19 với G0 như đã xác thực. |
| RES-04 | E19 — chất lượng online H=60 | **`NOT_EVALUABLE_YET`** | Olist là snapshot lịch sử cố định, không phát sinh đơn mới; đơn fixture mô phỏng không thể tạo cohort mới có review trưởng thành H=60. Thời hạn đồ án khoảng hai tuần cũng không tạo đủ follow-up 60 ngày. | Chỉ đánh giá khi có luồng dữ liệu thật/được phép, cohort eligible đủ H=60 và review hợp lệ, cùng protocol/reference được chốt. Hiện báo cáo phải ghi “chưa đủ điều kiện đánh giá”, không đưa fixture vào online metric. |
| RES-05 | E1 B_core/S_B P1 và H2 | **`NOT_RUN` / `NOT_ADJUDICATED` trên test** | H2 hiện mới có feasibility trên `val_tune`; chưa có phép thử A/B trên test S_B đủ điều kiện. | Chỉ chạy nếu scope/protocol/data cho phép và mọi lựa chọn được khóa trước khi xem test; nếu không, nêu trạng thái chưa adjudicate. |
| RES-06 | E17 model release | **`NOT_VERIFIED`** | E17/T43 xác nhận technical fixture và flow demo; bundle là `DEVELOPMENT_ONLY`/`TECHNICAL_FIXTURE`, assessment `EXPERIMENTAL`. Chưa nghiệm thu đầy đủ retry/fallback/duplicate/OOD worker paths và online quality. | Chỉ gọi release PASS sau khi có bundle được đánh giá, failure-mode acceptance và gate release tương ứng. Trong báo cáo hiện tại, gọi là prototype/fixture kỹ thuật. |
| RES-07 | A_core PySpark–ML parity | **`NOT_VERIFIED`** | Chưa có parity thực nghiệm per-order; cùng snapshot/hash không chứng minh cùng pipeline feature. | Chạy so sánh cùng contract/cohort theo RPT-05 hoặc giữ `NOT_VERIFIED` và mô tả hai nhánh dữ liệu riêng. |

## C. Mục mở P1/tùy chọn — không phải blocker của phạm vi hiện hành

| ID | Mục | Trạng thái | Vì sao còn mở | Cách xử lý |
|---|---|---|---|---|
| OPT-01 | Phân tích false positive/false negative theo nhóm (BL-04) | **OPEN — P1, chưa chạy** | Chưa có phân tích lỗi riêng theo item, seller, missingness hoặc thời gian; PR/top-K/confusion matrix hiện có không thay thế phân tích này. Test đã `partially_exposed`, nên phát hiện mới không được dùng để retune trên cùng test. | Có thể bỏ khỏi phạm vi nộp nếu ghi rõ chưa chạy; nếu làm, chỉ mô tả hồi cứu và không dùng để chọn lại model. |
| OPT-02 | Tái triển khai phương pháp gần P1 (RW-06) | **OPEN — conditional P1** | Chưa tái triển khai phương pháp paper trên đúng cohort/split/feature contract của V6. | Chỉ làm nếu giảng viên yêu cầu; phải ghi rõ khác biệt và không gọi là reproduction đầy đủ nếu chưa tương đương. |
| OPT-03 | A_core vs B_core paired test trên S_B (RW-07/EX-01) | **OPEN — conditional P1** | Chưa có phép thử A/B trên test S_B; output H2 hiện chỉ là feasibility ở `val_tune`. | Chỉ chạy theo protocol và dữ liệu hợp lệ đã khóa; nếu không, giữ `NOT_RUN`/`NOT_ADJUDICATED`. |
| OPT-04 | UI screenshot cho BD-09/BD-10 | **PARTIAL / NOT_CAPTURED** | API/runtime L2 đã pass nhưng chưa có screenshot UI cùng lineage. Đây là bằng chứng UI riêng, không làm mất kết quả API. | Nếu thời gian/điều kiện staging cho phép thì capture cùng `ca33…`; nếu không, ghi rõ UI screenshot còn thiếu. |

## D. Những giới hạn đã biết, không phải lỗi cần “sửa” trong báo cáo

- Spark và MapReduce được đo trên một host; các scale ×2/×5/×10 là bản sao dữ liệu tổng hợp. Không thể suy ra cluster scale-out hoặc SLA.
- Docker Compose hiện triển khai các service demo trên một host. Redis cache và Redis checkout lease là hai vai trò riêng; không diễn giải Kafka một broker hoặc các container local thành hạ tầng production/HA.
- Payment thật, Kafka/production, deep model mới và prospective E19 H=60 nằm ngoài scope checklist hiện hành.
- Kết quả E2/R/E1 là hồi cứu; liên hệ hồi quy không phải nhân quả; test `partially_exposed` không phải validation độc lập.
- Source root chung giữa Mongo/Spark và ML không có nghĩa Spark clean feature sau mua hàng được dùng trong A_core lúc checkout. Phải giữ ranh giới chống temporal leakage.

## E. Thứ tự hoàn thiện đề xuất

1. Tạo bản báo cáo duy nhất theo đúng 5 chương V7; giữ nội dung khoa học đã có và gắn mỗi bảng với đúng source run.
2. Đưa microservice, Docker Compose, Kafka và phân biệt hai vai trò Redis vào Chương 3; đối chiếu với E13/health evidence ở Chương 4.
3. Vẽ tám sơ đồ lõi và đưa vào Chương 3; trước khi vẽ, chốt đúng hai nhánh dataflow và nhãn trạng thái.
4. Hoàn thiện tổng quan P1/P2/P6/P3/P7 và phần phương pháp temporal P4 theo nguồn kiểm chứng.
5. Hoàn thiện bảng RQ/H ở Chương 5 và đối chiếu lại mọi kết luận với evidence của Chương 4.
6. Chọn có làm các mục P1 hay không; nếu bỏ, giữ trạng thái OPEN/NOT_RUN và ghi ngoài phạm vi bắt buộc.
7. Giữ nguyên các blocker nghiên cứu: protocol `draft`, test `partially_exposed`, T41 `BLOCKED_REFERENCE`, E19 `NOT_EVALUABLE_YET`; không đổi trạng thái bằng biên tập tài liệu.
