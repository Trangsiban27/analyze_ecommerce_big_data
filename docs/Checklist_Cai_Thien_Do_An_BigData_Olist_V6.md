# Theo dõi thực hiện checklist cải thiện đồ án Olist V6

**Bản gốc:** `~/Downloads/Checklist_Cai_Thien_Do_An_BigData_Olist_V6.md` (giữ nguyên; không chỉnh sửa file Downloads).
**Cập nhật trạng thái:** 20/12/2026 · **Đối chiếu:** repository hiện tại, Đề cương V6 và artifact đã lưu.
**Phụ trách cập nhật checklist:** agent `checklist_tracker`; implementation do agent chính xử lý.

> Checklist V6 ban đầu được giữ nguyên ở phần sau; checklist external sau review 20/12 được mirror thành bảng riêng ngay bên dưới. Bảng trạng thái phân biệt “đã có số liệu/code”, “đã có đúng deliverable”, và “đã có acceptance trong phạm vi fixture”. `DONE` không đồng nghĩa giảng viên đã tái chạy độc lập; `PARTIAL` nghĩa là evidence liên quan có nhưng thiếu đầu ra/gói bàn giao cụ thể; `OPEN` nghĩa chưa tìm thấy bằng chứng đạt yêu cầu hoặc chủ động chưa chạy.

## Tổng quan 03 yêu cầu giảng viên

| Yêu cầu | Trạng thái hiện tại | Căn cứ và phần còn thiếu |
|---|---|---|
| 1. So sánh mô hình đề xuất với 2–3 baseline | **DONE (retrospective reporting scope)** | Bảng canonical A01/A02 [Baseline_Comparison_V6_Final.md](Baseline_Comparison_V6_Final.md) và [CSV](baseline_comparison_final.csv) dùng E1 cùng cohort/run: RF AP `0,18263`, XGBoost `0,18037`; ΔAP XGB−RF `−0,002251`, paired cluster-bootstrap 95% CI `[−0,008565; +0,004362]` từ [current-ca33 report](../artifacts/v6/research/baseline-comparison-repaired-ca33-20261220-v1/report.md). Constant train-prior Brier `0,09134` thấp hơn các model đã hiệu chỉnh trong run này. CI chưa điều chỉnh multiple comparisons; protocol vẫn `draft`, test `partially_exposed`; đây không phải independent validation. |
| 2. So sánh nghiên cứu cùng chủ đề | **DONE (bounded full-text comparison)** | Có [evidence matrix P1/P2/V6](../artifacts/v6/research/e6-literature-crosswalk-v2/related_work_evidence_matrix.md), bảng kết quả và thảo luận. P1 đã đối chiếu publisher; toàn văn P2 hiện truy cập được tại [ScienceDirect](https://www.sciencedirect.com/science/article/pii/S2590005626004765): §1 mô tả retrospective transaction-stage classification có `order_status`, không phải pre-delivery/early-warning. Bài không nêu clock-level prediction timestamp; không suy diễn thời điểm đó. Quartile không ghi nếu thiếu hệ/năm/category xếp hạng có thẩm quyền. |
| 3. Chứng minh triển khai Big Data | **DONE (bounded same-lineage technical demonstration)** | [BD-09 report](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/report.md) and [acceptance](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/acceptance.json) verify Mongo approval, Spark repair/features/read models, E1/E8, and authenticated Research/stats APIs against the same source run `ca33f828ff3540c19b26aa22150a56ef`, version `1`, manifest digest `a03b0cd7895e2d928bb5602615c3f056eb597f1c9d0a0238c51bb7d752b3d1b5`. **Dataflow boundary:** Spark repair → features → read models feed stats APIs; the exact checked-in raw CSV snapshot → checkout-time A_core/E8 → Research API. All 9 CSV hashes match Mongo manifest. A_core/E8 intentionally do not consume post-purchase clean features, avoiding temporal leakage. Protocol `draft`, test `partially_exposed`; no independent, prospective, scale-out, or staging-browser screenshot claim. |

## Checklist sau review 20/12/2026 — tracker external

**Nguồn checklist:** `~/Downloads/Checklist_Cai_Thien_De_Tai_Olist_V6_Sau_Review_2026-12-20.md` (đọc để đối chiếu; bản Downloads giữ nguyên). Bảng dưới đây là trạng thái cho các ID của checklist external này; một số ID trùng tên nhưng khác nghĩa với checklist V6 cũ bên dưới. Cụ thể, checklist external dùng **BD-06** cho sơ đồ hai nhánh/A05 và **BD-08** cho ba kết luận R/A04. Không diễn giải `DONE` thành nghiệm thu độc lập.

**Research status vẫn:** `NOT_READY_FOR_FINAL_EVALUATION`, `protocol=draft`, `test=partially_exposed`, E19 `NOT_EVALUABLE_YET`, T41 `BLOCKED_REFERENCE`. P1/P2, local benchmark và same-lineage runtime chỉ được đánh dấu hoàn tất trong scope đã đo/tài liệu hóa.

### A. Baseline

| ID | Trạng thái | Evidence trong repository | Caveat / việc còn lại |
|---|---|---|---|
| BL-00 | **DONE (retrospective comparison)** | [Baseline final](Baseline_Comparison_V6_Final.md), [CSV](baseline_comparison_final.csv): LR, RF, Spark GBT, XGBoost và constant train-prior cùng E1 test. | Cùng `S_A`, H=60, n=13.558; protocol `draft`, test `partially_exposed`. |
| BL-00b | **DONE (XGB–LR paired cluster bootstrap)** | [Current-ca33 paired bootstrap](../artifacts/v6/research/baseline-comparison-repaired-ca33-20261220-v1/pairwise_cluster_bootstrap.csv): ΔAP +0,007893; CI 95% [−0,002858; +0,018314], 1.000 draws, seed 42, 13.418 connected clusters. | CI contains 0; no superiority conclusion. |
| BL-00c | **DONE (train-only constant prior)** | [Baseline report](Baseline_Comparison_V6_Final.md) records `p_train=1.563/14.096=0,11088252`; E1 metrics/manifest confirm test labels were not model inputs. | Retrospective test Brier is a descriptive score, not independent calibration validation. |
| BL-01 | **DONE (paired current-lineage bootstrap)** | [Bootstrap report](../artifacts/v6/research/baseline-comparison-repaired-ca33-20261220-v1/report.md), [RF CSV](../artifacts/v6/research/baseline-comparison-repaired-ca33-20261220-v1/xgb_vs_rf_bootstrap.csv), [JSON](../artifacts/v6/research/baseline-comparison-repaired-ca33-20261220-v1/pairwise_cluster_bootstrap.json), [builder](../scripts/build_v6_xgb_rf_cluster_bootstrap.py). Same 13.558 IDs/labels, 13.418 connected clusters, 1.000 paired draws, seed 42; XGB−RF ΔAP −0,002251, CI [−0,008565; +0,004362]. | Stored predictions only; no refit/tuning. CI contains 0; test partially exposed. |
| BL-02 | **DONE (same-test consolidated table)** | [A01/A02 final comparison](Baseline_Comparison_V6_Final.md) and [CSV](baseline_comparison_final.csv) include n, positive count/prevalence, AP, ROC-AUC, Precision@5%, Recall@5%, raw/calibrated Brier, thresholded F1, model IDs, split/version and ΔAP vs each learned baseline. | Constant has no meaningful top-5% rank because of ties; shown N/A, not assigned arbitrary order. |
| BL-03 | **DONE (bounded explanation)** | [A01/A02](Baseline_Comparison_V6_Final.md) gives the 150–300-word answer; the main report §6.1–6.2 now says RF has the top AP/AUC point estimates and constant has lower test Brier than calibrated models. | No claim XGBoost wins overall or beats constant on Brier; no independent validation. |
| BL-04 | **OPEN (P1, not run)** | No dedicated false-positive/false-negative subgroup analysis was found for item/seller/missingness/time groups. Existing PR/top-K/confusion outputs are not the requested subgroup error analysis. | Optional retrospective description only; don't use discoveries to retune on the same test. |

### B. Related work

| ID | Trạng thái | Evidence trong repository | Caveat / việc còn lại |
|---|---|---|---|
| RW-00 | **DONE (source matrix)** | [P1/P2/V6 evidence matrix](../artifacts/v6/research/e6-literature-crosswalk-v2/related_work_evidence_matrix.md) records target, timing, feature contract, split, sample, models, metrics and publisher evidence. | No P1/P2 model reimplementation. |
| RW-01 | **DONE (bounded source review)** | Evidence matrix cites P1 publisher sections/tables and P2 full text §§1–3/Tables 10/13; [final report §6.4](BAO_CAO_TONG_HOP_KET_QUA_DE_TAI_V6.md) contains source-backed comparison. | P2 exact clock-level as-of timestamp is unspecified by the paper; do not infer it. |
| RW-02 | **DONE (published-results table in report)** | [Final report §6.4](BAO_CAO_TONG_HOP_KET_QUA_DE_TAI_V6.md) includes P1, P2 and V6 rows, target/timing, population/split, scores, comparability and publisher links. | PR-AUC is not assumed identical to AP; P2 threshold recall/F1 differs from V6 Recall@5%. |
| RW-03 | **DONE (bounded discussion)** | Final report §6.4 discusses information unavailable at order time, differences in labels/features/split/metrics, and the course-project contribution without claiming novelty. | Cross-study numbers are descriptive, not a direct head-to-head. |
| RW-04 | **OPEN (conditional P1, no reimplementation)** | The checklist makes this conditional on instructor expectation for an experiment under the same protocol. | Keep open unless requested; paper numbers are not treated as results run on V6 test. |

### C. Big Data, research flow and prototype

| ID | Trạng thái | Evidence trong repository | Caveat / việc còn lại |
|---|---|---|---|
| BD-01 | **DONE (Mongo read-only demo)** | [MongoDB guide](mongodb_demo.md), [Mongo report/query JSON](../artifacts/v6/research/mongodb-demo-20261219-v5/report.md), and [A04 matrix](BigData_Acceptance_Matrix_V6.md) document M1–M3, indexes, `explain` and rerun command. | One local observation per explain; no SLA or source timezone claim. |
| BD-02 | **DONE (repair evidence/count scope)** | [Repair examples v5](../artifacts/v6/research/repair-examples-20261219-v5/report.md) and [E2 report](../artifacts/v6/research/e2-retrospective-h60-approved-f35607e5ab324790989cc982bf8697b0-v2/report.md) show raw→repair→clean policies/counts and model comparison. | Examples are redacted aggregates. E2 does not show repair always improves AP; refit asymmetry is disclosed. |
| BD-03 | **DONE (Q1–Q7 local acceptance)** | [Spark commands](spark_demo_commands.md), [Spark report](../artifacts/v6/research/spark-demo-bd09-20261219T094500Z/report.md), [acceptance record](../artifacts/v6/research/spark-demo-bd09-20261219T094500Z/acceptance.json); 7/7 query outputs match pandas, 18/18 checks. | `local[2]`, one Docker host; Q3–Q6 descriptive post-outcome aggregates. |
| BD-04 | **DONE (repeated local benchmark)** | [E10/E12 normalized summary](../artifacts/v6/research/bigdata-benchmark-summary-20261219-v2/report.md), [E10 v2](../artifacts/v6/research/e10-repeated-current-20261219-v2/report.md), [E12 repeated](../artifacts/v6/research/e12-repeated-20261219-v1/report.md); 12 logical CPU, 24 GiB, `local[*]`, 3 repetitions and 120 E12 median cells/360 timings. | One host; synthetic scale; no scale-out/SLA claim. |
| BD-05 | **DONE (documentation scope)** | [MapReduce defense notes](MapReduce_Defense_Notes.md) explains J1–J4, Map/Shuffle/Reduce, Combiner/partition and local limitation against the code. | Runtime remains one host, not cluster evidence. |
| BD-06 / A05 | **DONE (two-branch architecture/feature availability)** | [Source lineage and feature availability](source_lineage_and_feature_availability_V6.md), final report §4, and [BD-09 acceptance](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/report.md) show Spark→features→read models→stats APIs versus raw snapshot→checkout-time A_core/E1/E8→Research API; nine CSV hashes match Mongo manifest. | Same source root does not mean Spark post-purchase features trained E1. This is the intentional leakage boundary. |
| BD-07 | **OPEN (P1, not run)** | No per-order PySpark A_core parity run against G1 was found. | Keep optional; if done, compare columns/order-level values on approved snapshot and exclude post-checkout information. |
| BD-08 / A04 | **DONE (three retrospective R results)** | [A04 matrix](BigData_Acceptance_Matrix_V6.md) and [statistical takeaways](../artifacts/v6/research/statistical-takeaways-20261219-v1/report.md) report GLM formula/outcome/controls/reference/scaling, n, OR and cluster-robust CI for `multi_seller`, `item_count`, and RJ vs SP. | Association only; protocol draft, test partially exposed. This BD-08 is the external checklist ID, not the older tracker row. |
| BD-09 / A08 | **PARTIAL (runtime/API pass; UI screenshot NOT_CAPTURED)** | [Reproduce demo guide](Reproduce_Demo_V6.md) distinguishes L1/L2, commands, lineage IDs, API acceptance and fallback; [same-lineage report](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/report.md) gives repair/features/read-model/API evidence and the A_core branch boundary. | Current-run API/runtime evidence exists. No same-lineage L2 browser screenshot was captured, so the complete demo acceptance bundle remains partial; do not call it browser acceptance. |
| BD-10 | **PARTIAL / NOT_CAPTURED (P1 screenshot)** | [A04 matrix](BigData_Acceptance_Matrix_V6.md) notes L1 route visual inspection but no saved screenshot/status and no UI capture for L2 `ca33…`. | Capture a browser artifact on the same L2 source/run only if completing this P1; older L1 view is not substitute. |

### D. Report corrections and optional experiments

| ID | Trạng thái | Evidence trong repository | Caveat / việc còn lại |
|---|---|---|---|
| RP-01 | **DONE (scientific wording correction)** | [Final report §6.2](BAO_CAO_TONG_HOP_KET_QUA_DE_TAI_V6.md) now correctly says the XGBoost−Logistic AP CI `[-0,002858; +0,018314]` contains 0; V6 Chapter 8 and defense report agree. | No claim H1 confirmed. |
| RP-02 | **DONE (cohort flow with reason counts)** | [Final report §3.2](BAO_CAO_TONG_HOP_KET_QUA_DE_TAI_V6.md), [cohort CSV](cohort_flow_h60.csv), E1 [`cohort_coverage.csv`](../artifacts/v6/research/e1-retrospective-h60-repaired-ca33f828ff3540c19b26aa22150a56ef-v1/results/cohort_coverage.csv), and Figure 7.11. 25,844→13,868→13,558; 310 mature exclusions = 214 delivery unobserved + 11 delivered after H + 85 missing review. | Do not attribute all 310 to missing reviews. |
| RP-03 | **DONE (descriptive E5 wording)** | [Final report §6.2](BAO_CAO_TONG_HOP_KET_QUA_DE_TAI_V6.md) records AP 0,2517 vs 0,1804, 70,39% overlap and different cohorts/maturity/size; [E5 report](../artifacts/v6/research/e5-retrospective-h60-v2/report.md). | Does not attribute the full gap to temporal decay or call the splits independent. |
| RP-04 | **DONE (scope labels adjacent to results)** | Final report §§1, 6 and 9 labels results retrospective; model section records `protocol=draft`, `test=partially_exposed`, and states no independent validation. | Preserve labels in future figures/slides. |
| RP-05 | **DONE (population/missing-label caveat)** | Final report §3.2 defines S_A and states no valid review within H is not labeled good; cohort flow gives denominators. | Results apply to eligible S_A, not all orders. |
| RP-06 | **DONE (progress estimate moved to appendix)** | Final report §9 points to [Appendix A](BAO_CAO_TONG_HOP_KET_QUA_DE_TAI_V6.md#phụ-lục-a-tiến-độ-nội-bộ-không-phải-kết-quả-khoa-học) for the internal ~94% estimate. | Not a scientific quality score or acceptance percentage. |
| RP-07 | **DONE (non-causal interpretation)** | Final report §6.3 and [R takeaways](../artifacts/v6/research/statistical-takeaways-20261219-v1/report.md) describe adjusted OR associations, not causal effects. | Retrospective selected cohort only. |
| EX-01 | **OPEN (P1, not run)** | Same S_B A_core vs B_core paired experiment was not found. | Requires protocol-valid paired test and cluster CI; do not claim independent if exposed. |
| EX-02 | **DONE (bounded E2/E14 interpretation)** | Final report §6.2 and E2/E14 artifacts document metric trade-offs and snapshot assumptions. | No retuning or causal claim. |
| EX-03 | **N/A (out of scope by checklist)** | Live payment, Kafka, prospective E19 H=60 quality, physical Spark cluster and new deep model are explicitly out of project grading scope. | Do not start these before required P0; E19 stays `NOT_EVALUABLE_YET`. |

### E. Deliverables and three instructor criteria

| Deliverable / gate | Trạng thái | Repository destination |
|---|---|---|
| A01 final baseline comparison | **DONE** | [Baseline_Comparison_V6_Final.md](Baseline_Comparison_V6_Final.md) + [baseline_comparison_final.csv](baseline_comparison_final.csv) |
| A02 paired XGB–RF bootstrap | **DONE** | [Current-lineage report](../artifacts/v6/research/baseline-comparison-repaired-ca33-20261220-v1/report.md), CSV/JSON and builder |
| A03 related-work comparison | **DONE** | [Final report §6.4](BAO_CAO_TONG_HOP_KET_QUA_DE_TAI_V6.md), [evidence matrix](../artifacts/v6/research/e6-literature-crosswalk-v2/related_work_evidence_matrix.md) |
| A04 Big Data acceptance matrix | **DONE (bounded/runtime scope)** | [BigData_Acceptance_Matrix_V6.md](BigData_Acceptance_Matrix_V6.md) |
| A05 source lineage / feature availability | **DONE (architecture scope)** | [source_lineage_and_feature_availability_V6.md](source_lineage_and_feature_availability_V6.md) |
| A06 cohort flow | **DONE** | [cohort_flow_h60.csv](cohort_flow_h60.csv), final report §3.2, Figure 7.11 |
| A07 report corrections | **DONE (current report)** | [BAO_CAO_TONG_HOP_KET_QUA_DE_TAI_V6.md](BAO_CAO_TONG_HOP_KET_QUA_DE_TAI_V6.md), including H1/E5/cohort/caveats |
| A08 reproduce demo | **PARTIAL (API/artifact guide done; current UI screenshot NOT_CAPTURED)** | [Reproduce_Demo_V6.md](Reproduce_Demo_V6.md); L2 API PASS, L2 browser screenshot absent |
| G1 baseline | **DONE (retrospective, common cohort)** | A01/A02 table and paired bootstrap; RF AP is higher by point estimate; differences/CIs interpreted without superiority claim. |
| G2 related work | **DONE (bounded publisher evidence)** | P1/P2 method/results table and discussion in final report; no direct head-to-head claim. |
| G3 Big Data | **PARTIAL (technical/API evidence complete; current-lineage UI screenshot NOT_CAPTURED)** | A04/A05/A08 cover Mongo/PySpark/R/MapReduce/repair/benchmarks/API; no screenshot for L2 Research UI. |
| G4 scientific correctness | **DONE (document scope)** | H1 wording corrected; cohort flow/E5/retrospective and non-causal caveats included. |

**Điều kiện giữ nguyên:** Status trong mục external này đánh giá artifact/tài liệu đã lưu ngày 20/12/2026, không chứng nhận kiểm định độc lập. `BD-10` và phần UI của `A08/G3` vẫn `PARTIAL/NOT_CAPTURED`; BL-04, RW-04, BD-07, EX-01 vẫn `OPEN` theo phạm vi P1/điều kiện. Nghiên cứu tiếp tục `NOT_READY_FOR_FINAL_EVALUATION` với protocol `draft`, test `partially_exposed`.

## Trạng thái chi tiết theo ID

### B. So sánh XGBoost với baseline

| ID | Trạng thái | Evidence hiện có | Phần còn thiếu để đóng |
|---|---|---|---|
| BL-01 | **DONE** | Script [build_v6_baseline_comparison.py](../scripts/build_v6_baseline_comparison.py) tái tính point metrics từ per-order E1 predictions, kiểm tra prediction/R-code hashes. [baseline_comparison_v6.csv](../artifacts/v6/research/baseline-comparison-v6/baseline_comparison_v6.csv) và [report](../artifacts/v6/research/baseline-comparison-v6/report.md) có XGB−LR/RF/GBT, cohort n=13.558, prevalence, H, split, model IDs, ΔAP/ROC-AUC/Recall@5%/Brier và CI. | Đóng về deliverable; khi diễn giải phải giữ caveat: retrospective, protocol `draft`, test `partially_exposed`; AP pairwise CI unadjusted; DeLong CI/p không cluster-adjusted. |
| BL-02 | **DONE (retrospective CI)** | [xgb_vs_rf_paired_ci.csv](../artifacts/v6/research/baseline-comparison-v6/xgb_vs_rf_paired_ci.csv) cùng `run_metadata.json`; ΔAP XGB−RF full cohort `-0,002251`, paired customer/review-component bootstrap 95% CI `[-0,008358; +0,004287]`, 1.000 reps, seed 42, 13.418 clusters. CI chứa 0, nên không khẳng định khác biệt. | Không cần tính lại cho checklist; không dùng CI này làm bằng chứng độc lập hoặc chọn lại model theo test đã xem. |
| BL-03 | **DONE (discussion scope)** | V6 §7.2.1, [PROJECT_REPORT](PROJECT_REPORT.md), [báo cáo phản biện §8](BAO_CAO_PHAN_BIEN_V6.md#841-vì-sao-dùng-xgboost-nếu-random-forest-ap-cao-hơn) giải thích vì sao không nhận XGBoost là model thắng; có so sánh, cohort/feature caveat và giới hạn test exposure. | Giữ cách diễn giải trung tính; không tuyên bố XGB kém do một nguyên nhân riêng nếu chưa có thí nghiệm xác nhận nguyên nhân đó. |
| BL-04 | **DONE (reporting scope)** | Bảng [§7.2.1 V6](../spec/De_Cuong_Nghien_Cuu_Olist_V6.md) và [baseline report](../artifacts/v6/research/baseline-comparison-v6/report.md) ghi n, prevalence, H, S_A, cutoff proxy, model IDs, point metrics, CI và trạng thái retrospective. | Trước bảo vệ, dùng đúng bảng/caveat trong slides; không mở rộng thành validation online. |
| BL-05 | **DONE** | [Chương 7 figure bundle](../artifacts/v6/research/chapter-7-figures-20261218-v1/report.md): PR curve, top-K, reliability/calibration, confusion matrices cùng test; AP khớp canonical E1. | Khi nộp, dùng đúng hình đã gắn caveat retrospective; không diễn giải như live performance. |
| BL-06 | **DONE (bounded retrospective calibration comparison)** | [Report](../artifacts/v6/research/bl06-constant-brier-baseline-20261219-v1/report.md), [acceptance](../artifacts/v6/research/bl06-constant-brier-baseline-20261219-v1/acceptance.json), [CSV](../artifacts/v6/research/bl06-constant-brier-baseline-20261219-v1/brier_comparison.csv) và [builder](../scripts/build_v6_constant_brier_baseline.py) xác minh G1 constant `p_train=1.563/14.096=0,11088252`, khớp prior đã lưu; Brier trên test 13.558 đơn là `0,09133532`. Tất cả raw/calibrated model Brier được tính lại và khớp E1; test labels chỉ dùng để chấm điểm hồi cứu, không fit baseline. | Deliverable đóng trong phạm vi so sánh retrospective. Hằng số có test Brier thấp hơn các Brier đã hiệu chỉnh trong run này; đây là mô tả trên test `partially_exposed`, không phải independent validation hay căn cứ tune/chọn model. Protocol vẫn `draft`. |

### C. So sánh nghiên cứu cùng chủ đề

| ID | Trạng thái | Evidence hiện có | Phần còn thiếu để đóng |
|---|---|---|---|
| RW-01 | **DONE (bounded full-text scope)** | P1 được đối chiếu trực tiếp tại publisher; toàn văn [P2 ScienceDirect](https://www.sciencedirect.com/science/article/pii/S2590005626004765) đã xem: §1 mô tả retrospective transaction-stage task và giữ `order_status`; Methods ghi stratified 80:20, SMOTE chỉ trên train; Table 10 có test N=21.690; §3.2/Table 13 báo GRU-LSTM dissatisfied ROC-AUC 0,5625, PR-AUC/AP 0,2308 và prevalence 0,1539. [Evidence matrix](../artifacts/v6/research/e6-literature-crosswalk-v2/related_work_evidence_matrix.md) vẫn là crosswalk P1/P2/V6. | Toàn văn không nêu exact clock-level as-of timestamp. Ghi rõ “không được xác định trong bài”; không gán P2 thành real-time, pre-delivery hoặc early-warning. Đây là giới hạn của nguồn, không phải thông tin cần tự suy ra. |
| RW-02 | **DONE (bounded full-text source review)** | [Evidence matrix](../artifacts/v6/research/e6-literature-crosswalk-v2/related_work_evidence_matrix.md) có dataset/sample, target, timing, feature availability, split/resampling, model/metric và limitations cho P1/P2/V6; P2 được đối chiếu bổ sung với [full text](https://www.sciencedirect.com/science/article/pii/S2590005626004765). | P2 là retrospective transaction-stage classification, có `order_status`; bài không xác định clock-level prediction timestamp. Không diễn giải thành forecast tại checkout hoặc cảnh báo sớm. |
| RW-03 | **DONE (published-vs-V6 comparison)** | [Evidence matrix §2](../artifacts/v6/research/e6-literature-crosswalk-v2/related_work_evidence_matrix.md) và bảng kết quả dưới đây đặt P1/P2/V6 cạnh nhau; bổ sung P2 full-text §3.2/Table 13 metrics và Table 10 test sample. | P2 dùng stratified random 80:20, retrospective features và metric/class setup khác V6. Không kết luận thắng/thua; PR-AUC/AP P2 không mặc định đồng nhất với V6 AP. |
| RW-04 | **DONE (bounded full-text discussion)** | [Evidence matrix §3](../artifacts/v6/research/e6-literature-crosswalk-v2/related_work_evidence_matrix.md) thảo luận tương đồng/khác biệt; P2 full text §1 xác nhận transaction-stage task và `order_status`, còn §3.2/Table 13 nêu kết quả class-specific. | Giữ diễn giải học thuật, không khẳng định superiority, novelty, causal explanation hay independent validation. P2 exact as-of timestamp không được bài báo xác định. |
| RW-05 | **DONE (bibliographic identity)** | Evidence matrix §1 và V6 §1.3 ghi title, author, journal, year, DOI của P1/P2 đã đối chiếu publisher metadata/pages. | Không ghi quartile; chưa có nguồn xếp hạng có thẩm quyền đồng thời nêu hệ (SJR/JCR), năm và category. Kiểm tra format bibliography theo mẫu lớp trước khi nộp vẫn là bước biên tập cuối. |
| RW-06 | **OPEN (P1)** | Chưa thấy tái triển khai phương pháp P1 trên đúng cohort V6. Đây là nâng cao, checklist cho phép bỏ nếu không bắt buộc. | Thực hiện chỉ khi giảng viên yêu cầu; ghi rõ khác biệt và không gọi reproduction đầy đủ khi thiết kế khác. |
| RW-07 | **OPEN (P1)** | H2 hiện có [development feasibility](../artifacts/v6/research/h2-development-sb-approved-f35607e5ab324790989cc982bf8697b0-v3/report.md) trên `val_tune`; E1 A/B P1 trên test `S_B` là `NOT_RUN`. | Chỉ chạy nếu data/protocol/scope hợp lệ được chốt trước; kết quả hiện tại không phải test A/B và H2 vẫn `NOT_ADJUDICATED`. |

### D. Yêu cầu Big Data

| ID | Trạng thái | Evidence hiện có | Phần còn thiếu để đóng |
|---|---|---|---|
| BD-01 | **DONE (read-only demo scope)** | [Hướng dẫn `mongodb_demo.md`](mongodb_demo.md), [runner](../scripts/build_v6_mongodb_demo.py) và [Mongo demo v5](../artifacts/v6/research/mongodb-demo-20261219-v5/report.md) ghi ba pipeline M1–M3, kết quả aggregate, index/`executionStats`, manifest và lineage. Principal `analytics_service`; chỉ chạy khi registry `READY/APPROVED` và không có writer lock. | Hoàn tất deliverable demo 2–3 query và explain. Execution time chỉ là một local observation, không phải benchmark/SLA; timestamp không xác nhận timezone nguồn. |
| BD-02 | **DONE (redacted examples/count reconciliation)** | [Repair examples v5](../artifacts/v6/research/repair-examples-20261219-v5/report.md) và CSV có ba raw pattern → policy → clean result; counts active-generation khớp E9: 8/99.441, 1.359/99.441, 610/32.951. Report minh họa `repair_log` thuộc active generation; không mô tả là append-only. Manifest ghi read-only, không ghi MongoDB; không chứa record identifiers. | Hoàn tất ví dụ minh họa và affected counts; đây là evidence của quy tắc/count, không chứng minh repair làm tăng hiệu năng dự báo. |
| BD-03 | **DONE (Q1–Q7 local demo scope)** | [Hướng dẫn chạy](spark_demo_commands.md) có môi trường/lệnh; [Spark demo report](../artifacts/v6/research/spark-demo-20261219-v2/report.md), [console log](../artifacts/v6/research/spark-demo-20261219-v2/run.log), acceptance và 7 CSV ghi `PASS_QUERY_SCOPE`, cả 7 query khớp pandas, 18/18 checks. Q1/Q4/Q7 được chỉ rõ làm đầu ra trình chiếu. | Hoàn tất lệnh chạy và output hiện hành. Chạy trên một Docker host `local[2]`, không chứng minh cluster scale-out; Q3–Q6 là thống kê hậu nghiệm; T41 còn `BLOCKED_REFERENCE`. |
| BD-04 | **DONE (repeated current-lineage local benchmark scope)** | [E10/E12 summary v2](../artifacts/v6/research/bigdata-benchmark-summary-20261219-v2/report.md), [128-row comparison CSV](../artifacts/v6/research/bigdata-benchmark-summary-20261219-v2/benchmark_comparison.csv), [acceptance](../artifacts/v6/research/bigdata-benchmark-summary-20261219-v2/acceptance.json) và [manifest](../artifacts/v6/research/bigdata-benchmark-summary-20261219-v2/manifest.json) ghi cùng approved source/repair/feature lineage, 12 CPU, 24 GiB, một host. E10 có 3 lần đo/engine/scale và parity ×1/×2/×5/×10; E12 có 120 median cells, 360 timing rows, 3 lần/cell, parity cả 3 lượt ở ×1 và 256 partitions. Runtime E10 đã được hiệu chỉnh theo metadata thành Spark `local[*]` trên macOS; E12 dùng local workers 1/2/4. | Hoàn tất trong phạm vi benchmark hồi cứu một host. E10/E12 giải bài toán khác nhau nên không so trực tiếp thời gian; ×2/×5/×10 là synthetic load; không kết luận scale-out, fault tolerance hay SLA production. |
| BD-05 | **DONE (documentation scope)** | [Ghi chú bảo vệ MapReduce](MapReduce_Defense_Notes.md) đối chiếu J1–J4, MR-Py/MR-MP, RDD `reduceByKey`, DataFrame `groupBy().agg()`, combiner/partition và giải thích chính xác giới hạn `local[*]` trên một host. Các mô tả chính khớp hành vi trong [`python_mr.py`](../mapreduce/python_mr.py) và [`mapreduce_rdd.py`](../02_spark/mapreduce_rdd.py). | Đã có nội dung chuẩn bị bảo vệ; runtime vẫn chỉ là local/one-host, không được mô tả thành benchmark cụm nhiều node. |
| BD-06 | **DONE (bounded retrospective summary)** | [Báo cáo kết luận thống kê](../artifacts/v6/research/statistical-takeaways-20261219-v1/report.md), [CSV](../artifacts/v6/research/statistical-takeaways-20261219-v1/statistical_takeaways.csv) và [manifest](../artifacts/v6/research/statistical-takeaways-20261219-v1/manifest.json) đóng gói ba ước lượng logistic R_A có CI cluster-robust: `multi_seller` OR 3,592 [2,651; 4,868], `item_count` OR 1,514 [1,380; 1,661], RJ so với SP OR 1,382 [1,160; 1,648]. Mỗi kết luận ghi n, effect size, cohort/split/horizon và lineage; [builder](../scripts/build_v6_statistical_takeaways.py) xác minh hash GLM Ch4 và lineage nguồn/protocol, không fit lại model. | Deliverable hoàn tất trong phạm vi báo cáo hồi cứu. Odds ratio là liên hệ, không chứng minh nhân quả hay hiệu năng dự báo độc lập; protocol vẫn `draft`, test `partially_exposed`. |
| BD-07 | **DONE (artifact scope)** | [Ch4 current-lineage report](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/report.md) ghim hashes input/code/output, sessionInfo, cohort/split và lệnh chạy. Fresh [E1 replay](../artifacts/v6/research/e1-retrospective-h60-approved-ca33f828ff3540c19b26aa22150a56ef-v2/results/retrospective_run.json) and [E8 manifest](../artifacts/v6/research/e8-retrospective-h60-approved-ca33f828ff3540c19b26aa22150a56ef-v2/e8_manifest.json) also share the newly approved source lineage; this does not establish a Spark repair/features bridge. | Demo trước lớp cần dùng cùng run/version và lưu log; không được đổi trạng thái protocol/test. |
| BD-08 | **DONE** | [PROJECT_REPORT E2](PROJECT_REPORT.md#22-e2-so-sánh-các-nhánh-xử-lý-dữ-liệu) giải thích Raw/R1/R1+R2, CI và lý do không kết luận repair gây cải thiện. | Giữ đúng caveat khi đưa vào slide. |
| BD-09 | **DONE (bounded same-lineage technical demonstration)** | [Same-lineage report](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/report.md) and [acceptance](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/acceptance.json): approved source `ca33f828ff3540c19b26aa22150a56ef`, version `1`, digest `a03b0cd7895e2d928bb5602615c3f056eb597f1c9d0a0238c51bb7d752b3d1b5`, `RAW_DATASET / REPAIRED / APPROVED`; two Admin audit approvals. Spark repair PASS: `repair_run_id=599820c54450430f9cf79860f95a361d`, counts `clean_orders=99,441`, `clean_products=32,951`, `clean_sellers=3,095`, `clean_geo_zip=19,011`, `clean_geo_city=6,343`, `repair_log=16`. Feature PASS: `feature_run_id=53e11c2b7b8b4d2fb4a3f3ea8807a43d`, 96,478 rows. Precompute PASS: `precompute_run_id=85a99376df1645a18b33aab6616b0c60`, read models `orders_view=96,478`, `route_matrix=410`, `agg_sellers=2,970`, `geo_grid=1,264`. | **Dataflow boundary:** checkout-time A_core/E8 reads the checked-in raw CSV snapshot (all 9 hashes match Mongo manifest); it intentionally does not consume post-purchase clean features to avoid temporal leakage. Spark repair → features → precompute/read models feed stats APIs. The raw snapshot → E1/E8 artifacts feed the Research API; the two branches share the approved source run/version/hash but Spark features are not predictors for E1/E8. Research API: HTTP 200, `available=true`, 1 item, `input_hashes_verified=true`; stats overview/timeseries: HTTP 200 with matching `source_generation`. Four earlier repair failures were superseded by this successful host repair. No independent/prospective/scale-out claim or staging-browser screenshot; protocol `draft`, test `partially_exposed`. |
| BD-10 | **DONE (technical fixture)** | [G2 serving parity](../artifacts/v6/research/g2-serving-parity-current-20261218-v1/report.md), [T43](../artifacts/v6/commerce/t43-risk-fixture-runs/24835c29-50c4-42f8-9dcc-cbb6beba45f8/test_report_v1.json), E17 ghi bundle hash, model ID, score/calibration/SHAP reconciliation. | Chỉ xác nhận technical/development fixture; không gọi `EVALUATED_V6`, model release hoặc online quality. |
| BD-11 | **DONE (mapping scope)** | V6 §6.2/§6.5 có ma trận test và ánh xạ yêu cầu môn học → chương/evidence/status; [báo cáo phản biện](BAO_CAO_PHAN_BIEN_V6.md) có traceability. | Dùng đúng status scope hiện tại khi xuất bản/slide. |
| BD-12 | **DONE (same-lineage reproduction scope)** | [Hướng dẫn tái lập Chương 4](Reproduce_Chapter_4_R.md), [run mới](../artifacts/v6/research/ch4-r-reproduction-20261219-v1/report.md), [acceptance report](../artifacts/v6/research/ch4-reproduction-acceptance-20261219-v1/report.md), [environment snapshot](../artifacts/v6/research/ch4-r-repro-environment-20261219-v1/environment.json) và [package manifest](../artifacts/v6/research/ch4-r-repro-environment-20261219-v1/manifest.json) cung cấp lệnh, Python/R versions, dependency hashes, seed 42, lineage và expected tolerance. Acceptance xác nhận input/code hashes và sample counts khớp; cả 28 metric có max absolute diff 0.0 (tolerance 0.0001). | Hoàn tất tái lập kỹ thuật trên cùng historical snapshot. Đây không phải independent validation; formal protocol vẫn `draft` và test `partially_exposed`. |
| BD-13 | **DONE** | [PROJECT_REPORT](PROJECT_REPORT.md), [báo cáo phản biện](BAO_CAO_PHAN_BIEN_V6.md), E1/Ch7 gắn retrospective, `S_A`, H=60, test `partially_exposed` và limits. | Giữ những labels này trên mọi bảng/slide kết quả. |

### F. Kiểm tra cuối trước bảo vệ

| Mục | Trạng thái | Ghi chú |
|---|---|---|
| Có 2–3 baseline trên cùng cohort/test | **DONE** | E1 có LR/RF/Spark GBT so với XGB trên cùng S_A; test hồi cứu. |
| Có paired Δmetric/CI và giải thích RF AP cao hơn | **DONE (retrospective scope)** | Baseline table/CI và thảo luận đã có; AP pairwise intervals unadjusted, ROC-AUC DeLong không cluster-adjusted; test `partially_exposed`. |
| Có tối thiểu 2 paper cùng chủ đề và source comparison | **DONE (bounded full-text scope)** | Có [evidence matrix](../artifacts/v6/research/e6-literature-crosswalk-v2/related_work_evidence_matrix.md), bảng method/results P1–P2–V6 và thảo luận. P1 đã đối chiếu trực tiếp; P2 [full text ScienceDirect](https://www.sciencedirect.com/science/article/pii/S2590005626004765) đã kiểm, gồm §1, Methods, §3.2/Table 13. Exact clock-level timestamp không được bài nêu; không suy diễn. |
| Cảnh báo khác protocol không so ngang | **DONE** | Đã ghi trong V6/report/chốt phản biện. |
| Demo/log MongoDB, Spark, R, repair, ML, dashboard | **DONE (bounded same-lineage technical/API scope)** | [BD-09 run](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/report.md) verifies Mongo approvals, Spark repair/features/read models → stats APIs, and raw snapshot → E1/E8 → Research API for one shared source run/version/hash. The exact nine raw file hashes match Mongo manifest; A_core/E8 intentionally do not consume post-purchase clean features to avoid temporal leakage. Four prior repair failures were superseded by the successful host run. No staging-browser screenshot, independent/prospective validation, or scale-out claim. |
| MapReduce parity và local limitation | **DONE (bounded benchmark evidence)** | [E10/E12 comparison v2](../artifacts/v6/research/bigdata-benchmark-summary-20261219-v2/report.md) ghi E12 120 median cells ×3 lần đo, parity PASS ×1 trong cả ba lượt; ×2/×5 chỉ timing. E10/E12 khác workload, một host, không phải bằng chứng cluster scale-out. |
| Kết luận hypothesis status | **DONE** | H1 chưa xác nhận, H2 chưa adjudicate, v.v. ghi tại V6 Ch8. |
| Retrospective/S_A/exposure caveat | **DONE** | Đã được ghi trong report/spec/artifact. |
| Tái chạy ít nhất một experiment bằng README/environment/seed | **DONE (same-lineage technical reproduction)** | [Hướng dẫn tái lập Chương 4](Reproduce_Chapter_4_R.md), [environment snapshot](../artifacts/v6/research/ch4-r-repro-environment-20261219-v1/environment.json) và [acceptance](../artifacts/v6/research/ch4-reproduction-acceptance-20261219-v1/report.md) ghi lệnh, phiên bản, seed, lineage và tolerance; lượt chạy mới khớp cả 28 metric với sai lệch tối đa 0.0. Đây là tái lập cùng snapshot, không phải đánh giá độc lập. |
| Slides ưu tiên Big Data | **DONE (editable draft created; visual review complete)** | Bản trình bày **Bảo vệ Đồ án Big Data Olist V6** có 15 slide, ưu tiên MongoDB/PySpark/R/ML và các giới hạn; đã được rà soát trực quan trong Spaces: [mở slide deck](https://chatgpt.com/space/page_c163231687cc81919f78aef9a39b74ab). Deck nằm trong Spaces, không phải file slide trong repository; cần giữ caveat và cập nhật lần cuối trước khi nộp. |

## Hướng cập nhật trong lúc triển khai

- Mỗi khi agent chính hoàn tất một mục, cập nhật đúng hàng ID bằng status, artifact path, commit/evidence mới và caveat.
- Chỉ chuyển `PARTIAL/OPEN` thành `DONE` khi deliverable cụ thể trong checklist đã tồn tại và có thể truy cập; code/spec/design đơn thuần không thay thế runtime evidence khi checklist yêu cầu chạy.
- Giữ nguyên protocol `draft`, test `partially_exposed`, T41 `BLOCKED_REFERENCE`, E19 `NOT_EVALUABLE_YET`; không hạ H, không chọn model theo test đã xem và không dùng synthetic fixture làm online metrics.
- Bản gốc dưới đây được giữ nguyên làm nội dung/định nghĩa checklist.

---

# CHECKLIST CẢI THIỆN ĐỒ ÁN CUỐI KỲ BIG DATA — OLIST V6

> **Mục tiêu:** Hoàn thiện đồ án cuối kỳ trình độ thạc sĩ theo đúng **03 yêu cầu của giảng viên**: (1) so sánh mô hình đề xuất với 2–3 baseline; (2) so sánh với các mô hình/nghiên cứu cùng chủ đề; (3) chứng minh đã triển khai đầy đủ yêu cầu Big Data được giao.
>
> **Phạm vi:** Đồ án học thuật, không yêu cầu production, thanh toán thật, nhiều node Spark thực, hay công bố Q1/Q2.
>
> **Nguồn đối chiếu:** `De_Cuong_Nghien_Cuu_Olist_V6.md`, `BAO_CAO_PHAN_BIEN_V6.md` và publisher full text khi truy cập được (19/12/2026). Các ô `[x]` bên dưới nghĩa là **đã có evidence trong repository/nguồn đã kiểm**, chưa đồng nghĩa được người phản biện độc lập tái chạy.
>
> **Quy ước ưu tiên:** **P0 = phải hoàn thiện trước bảo vệ** · **P1 = nên làm nếu còn nguồn lực**. Không sửa giao thức hay chọn mô hình dựa trên kết quả test đã xem; kết quả V6 liên quan giữ nhãn `RETROSPECTIVE` khi test `partially_exposed`.

---

## A. BẢNG TỔNG HỢP 03 YÊU CẦU CỦA GIẢNG VIÊN

| Yêu cầu | Hiện trạng theo báo cáo V6 | Mức đáp ứng | Việc quan trọng nhất còn thiếu |
|---|---|---|---|
| **1. So sánh với 2–3 baseline** | LR, RF, Spark GBT so với XGB; paired table, cluster-bootstrap và DeLong được tổng hợp | **DONE trong phạm vi retrospective** | Dùng đúng caveat: AP CI unadjusted, DeLong iid, protocol `draft`, test `partially_exposed`; không phải independent validation |
| **2. So sánh các mô hình cùng chủ đề** | Có matrix phương pháp và kết quả P1/P2/V6, kèm đối chiếu full text P2 và caveat so ngang | **DONE (bounded full-text scope)** | P2 §1 xác định retrospective transaction-stage với `order_status`; bài không nêu exact clock-level timestamp. RW-06/07 là mở rộng P1 có điều kiện; quartile không gắn khi thiếu nguồn authoritative. |
| **3. Triển khai đủ yêu cầu Big Data** | Same-lineage run proves Mongo approval, Spark repair/features/read models, E1/E8 lineage, and authenticated Research/stats API data acceptance for source `ca33f828...` / version `1` / manifest digest `a03b0cd...` | **DONE (bounded same-lineage technical demonstration)** | [BD-09 report](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/report.md): Spark → read models/stats API; raw snapshot → checkout-time A_core/E8 → Research API. All branches share the source run/version/hash; all 9 raw CSV hashes match Mongo manifest. A_core/E8 intentionally omit post-purchase clean features to avoid temporal leakage. Four earlier repair failures were superseded by successful host repair. No staging-browser screenshot, independent/prospective validation, or scale-out claim. |

---

## B. YÊU CẦU 1 — XGBOOST SO VỚI 2–3 BASELINE

### B1. Những nội dung đã làm

- [x] Chọn đủ **03 baseline**: Logistic Regression (LR), Random Forest (RF), Spark Gradient-Boosted Trees (GBT).
- [x] Huấn luyện và báo cáo XGBoost cùng ba baseline trên E1 với **quần thể S_A** và temporal split.
- [x] Báo cáo ROC-AUC, Average Precision (AP), Precision@5%, Recall@5% và Brier.
- [x] Có constant-probability Brier baseline fit trên prevalence của train và đánh giá độ không chắc chắn XGBoost–LR. BL-06: xác suất hằng `0,11088252`, Brier test `0,09133532`; prevalence test chỉ dùng mô tả/chấm điểm, không fit baseline.
- [x] Ghi nhận công khai Random Forest có AP cao hơn XGBoost trong lần đo hồi cứu.

**Số liệu E1 để đưa vào báo cáo/slides:**

| Mô hình | ROC-AUC | AP (chính) | Precision@5% | Recall@5% | Brier sau hiệu chỉnh |
|---|---:|---:|---:|---:|---:|
| Logistic Regression | 0,5851 | 0,1725 | 0,2655 | 0,1307 | 0,0953 |
| Random Forest | **0,5939** | **0,1826** | **0,2861** | **0,1409** | 0,0945 |
| Spark GBT | 0,5867 | 0,1715 | **0,2861** | **0,1409** | 0,0935 |
| **XGBoost** | 0,5878 | 0,1804 | 0,2758 | 0,1358 | **0,0934** |

**Điều kiện báo cáo:** E1 sử dụng **13.558 đơn S_A**, **1.377 nhãn dương**, prevalence **0,1016**, horizon **H=60 ngày**; test `partially_exposed`. AP của constant score trên test tương đương prevalence; không dùng kết quả này như xác nhận độc lập hay hiệu năng trên mọi đơn mới.

### B2. Checklist cần cải thiện

- [x] **[P0 · BL-01]** Lập bảng chênh lệch cho từng cặp **XGB–LR, XGB–RF, XGB–GBT**: ΔAP, ΔROC-AUC, ΔRecall@5%, ΔBrier, cùng cỡ mẫu. **DONE — [CSV/report](../artifacts/v6/research/baseline-comparison-v6/report.md); AP pairwise CI unadjusted, DeLong iid not cluster-adjusted, results retrospective.**
  - **Đầu ra:** `baseline_comparison_v6.csv` và một bảng tóm tắt trong Chương 7.
  - **Đạt khi:** các chênh lệch có thể tính lại từ prediction theo từng `order_id`; ghi rõ metric, quần thể, H, model IDs.
- [x] **[P0 · BL-02]** Thực hiện **paired cluster bootstrap cho ΔAP(XGB−RF)** trên cùng danh sách đơn; báo CI 95% và đơn vị cluster được chọn (ví dụ customer/review dependency). **DONE — ΔAP XGB−RF -0,002251; CI [-0,008358,+0,004287], 1,000 reps, seed 42, 13,418 connected customer/review clusters; test partially_exposed.**
  - **Đầu ra:** `xgb_vs_rf_paired_ci.csv`, script và log/seed.
  - **Đạt khi:** báo giá trị ΔAP và CI, kết luận đúng kể cả CI chứa 0.
- [x] **[P0 · BL-03]** Viết một tiểu mục **"Vì sao XGBoost không có AP cao nhất?"**, phân tích hạn chế của tín hiệu `A_core` tại checkout, mất cân bằng lớp, selection bias, feature availability và lỗi dự báo. **DONE trong phạm vi evidence discussion — V6 §7.2.1 và [báo cáo phản biện](BAO_CAO_PHAN_BIEN_V6.md#841-vì-sao-dùng-xgboost-nếu-random-forest-ap-cao-hơn); không suy đoán nguyên nhân chưa kiểm chứng.**
  - **Đầu ra:** 1–2 trang thảo luận, có số liệu minh chứng; không suy luận nguyên nhân nếu thiếu thí nghiệm kiểm chứng.
  - **Đạt khi:** giải thích được vì sao vẫn lấy XGBoost làm mô hình nghiên cứu mà **không** khẳng định nó tốt nhất.
- [x] **[P0 · BL-04]** Chuẩn hóa bảng/biểu đồ kết quả với **n, tỷ lệ positive, H, split, `RETROSPECTIVE`, AP, CI và model_id**. **DONE — [bảng §7.2.1 V6](../spec/De_Cuong_Nghien_Cuu_Olist_V6.md) và [baseline report](../artifacts/v6/research/baseline-comparison-v6/report.md), có n/prevalence/H/split/RETROSPECTIVE/CI/model IDs.**
  - **Đầu ra:** Bảng E1 chuẩn và caption đầy đủ.
  - **Đạt khi:** không có biểu đồ chỉ ghi Accuracy hoặc bỏ qua điều kiện cohort/test.
- [x] **[P1 · BL-05]** Có PR curves trên **cùng test**, confusion matrices và calibration plots cho 4 mô hình. **DONE — [Chapter 7 figure bundle](../artifacts/v6/research/chapter-7-figures-20261218-v1/report.md);** AP khớp E1 canonical. Dùng với caveat retrospective/`partially_exposed`.
- [x] **[P1 · BL-06]** Dùng constant-probability baseline fit chỉ trên train để so Brier trên test. **DONE — [report/acceptance/CSV](../artifacts/v6/research/bl06-constant-brier-baseline-20261219-v1/report.md);** `p_train=1.563/14.096=0,11088252`; test Brier `0,09133532`; mọi model Brier tính lại khớp E1. Kết quả test hồi cứu `partially_exposed`, protocol `draft`; không dùng để tune/chọn model.

**Điều kiện đóng yêu cầu 1:** Có **01 bảng kết quả thống nhất**, **01 bảng so sánh cặp và CI**, **01 phần giải thích thất bại/giới hạn của XGBoost**. Không cần thêm mô hình baseline thứ tư hay cố tối ưu để XGBoost thắng.

---

## C. YÊU CẦU 2 — SO SÁNH VỚI CÁC MÔ HÌNH/NGHIÊN CỨU CÙNG CHỦ ĐỀ

### C1. Tài liệu ưu tiên

| ID | Tài liệu | Mức liên quan và cách dùng |
|---|---|---|
| **P1** | Madane & Azeroual (2026). *Value, Risk, and Recoverability: An Interpretable Order-Level Prioritization Framework for Service Recovery in E-Commerce*. DOI: `10.3390/digital6030057` | **Trực tiếp nhất:** Olist, low-rating risk, at-order/in-fulfillment, temporal evaluation; dùng đối chiếu giao thức và kết quả |
| **P2** | Orman (2026). *Hybrid deep learning for e-commerce customer satisfaction classification*. DOI: `10.1016/j.array.2026.101153` | Cùng Olist và nhãn 1–2 vs 3–5; nhưng phân chia, feature thời điểm và phương pháp khác |
| **P3** | Xu (2026). *An ensemble multi-modal cross-attention model for e-commerce customer satisfaction prediction*. DOI: `10.1007/s44163-026-02317-6` | Tài liệu mở rộng; có tín hiệu hồi cứu/đa phương thức, không dùng để tuyên bố so ngang trực tiếp với `A_core` |

**Hai loại so sánh phải phân biệt:**

1. **Đối chiếu kết quả công bố (literature comparison):** đặt số liệu và phương pháp của mỗi bài cạnh nhau, nhưng ghi rõ khác biệt task/nhãn/feature/split/metric. **Không** kết luận thắng/thua nếu giao thức khác nhau.
2. **So sánh cùng giao thức (reimplementation):** tự triển khai một mô hình/hướng phương pháp từ paper trên **chính cohort, split, allowlist, metric V6**. Chỉ khi đó mới có thể so sánh trực tiếp trong phạm vi thí nghiệm; báo mức độ tái lập tương đương phương pháp gốc.

### C2. Checklist cần cải thiện

- [x] Đã có tổng quan P1–P5 trong đề cương V6 và xác định ít nhất P1/P2 liên quan trực tiếp.
- [x] **[P0 · RW-01]** Đối chiếu phương pháp P1/P2 từ publisher source và toàn văn P2, ghi nhãn, sample, feature, split, metric và thời điểm dự báo trong giới hạn tài liệu. **DONE (bounded full-text scope) — [P2 ScienceDirect](https://www.sciencedirect.com/science/article/pii/S2590005626004765), §1, Methods, §3.2/Tables 10/13.** P2 xác định là retrospective transaction-stage có `order_status`; exact clock-level as-of timestamp không được bài nêu và không suy diễn.
- [x] **[P0 · RW-02]** Tạo **bảng Related Work Comparison** cho ít nhất P1, P2 và đồ án V6. **DONE — [evidence matrix](../artifacts/v6/research/e6-literature-crosswalk-v2/related_work_evidence_matrix.md);** ghi rõ P2 timing là transaction-stage hồi cứu, không có clock-level timestamp.
  - **Cột bắt buộc:** Paper, dataset, sample, target label, thời điểm dự báo, feature availability, split, model, metric, hạn chế so sánh.
  - **Đạt khi:** mỗi thông tin quan trọng có nguồn gốc truy vết.
- [x] **[P0 · RW-03]** Tạo bảng **Published Results vs Our Results** có metric thực tế của paper và của V6, **ghi chú không so ngang khi khác giao thức**. **DONE — [evidence matrix §2](../artifacts/v6/research/e6-literature-crosswalk-v2/related_work_evidence_matrix.md), P2 full-text §3.2/Table 13;** không claim so ngang.
  - **Đạt khi:** trích đúng bảng metric của paper, không nhầm PR-AUC (trapezoidal) với AP (average precision), không so Accuracy với AP.
- [x] **[P0 · RW-04]** Viết **phần thảo luận 1–2 trang**: mức độ tương đồng với P1/P2, lý do kết quả V6 thấp/cao, vai trò feature tại checkout và giới hạn xác nhận độc lập. **DONE — [evidence matrix §3](../artifacts/v6/research/e6-literature-crosswalk-v2/related_work_evidence_matrix.md);** discussion cập nhật theo full-text P2 và không suy diễn timestamp mà bài không nêu.
  - **Đạt khi:** nêu rõ đóng góp là pipeline Big Data có kiểm toán và đánh giá hồi cứu có kiểm soát; không tuyên bố tính mới của XGBoost/Olist.
- [x] **[P0 · RW-05]** Kiểm tra DOI, tên bài/tác giả/tạp chí/năm và thông tin thư mục cơ bản. **DONE — publisher metadata/identity trong [evidence matrix §1](../artifacts/v6/research/e6-literature-crosswalk-v2/related_work_evidence_matrix.md) và V6 §1.3.** Không ghi quartile khi thiếu hệ/năm/category có thẩm quyền; kiểm tra format theo mẫu lớp là bước biên tập cuối.
- [ ] **[P1 · RW-06]** Nếu còn thời gian, tái triển khai **một phương pháp gần P1** trên chính cohort/split/feature-tier V6; báo chi tiết những phần khác với paper và không gọi là reproduction hoàn chỉnh khi còn khác biệt.
- [ ] **[P1 · RW-07]** Hoàn thiện phép thử **A_core vs B_core trên cùng `S_B` test**, báo ΔAP, CI và nhãn hồi cứu để đối chiếu chiều hướng với P1. Kết quả hiện có tại `val_tune` chỉ là development feasibility.

**Mẫu bảng kết quả paper (điền sau khi kiểm tra nguồn gốc):**

| Paper / đồ án | Task & nhãn | Thời điểm dự báo | Split | Metric 1 | Metric 2 | So sánh trực tiếp với V6? |
|---|---|---|---|---|---|---|
| Madane & Azeroual P1 | Low rating | At-order | Temporal theo bài | ROC-AUC 0,611 | PR-AUC 0,181 | **Không**: khác cohort/split/maturity/exposure; P1 PR-AUC không đồng nhất mặc định với V6 AP. |
| [Orman P2](https://www.sciencedirect.com/science/article/pii/S2590005626004765) | Satisfaction 1–2 vs 3–5 | Retrospective transaction-stage; `order_status` retained; exact clock-level as-of timestamp not specified | Stratified random 80:20; test N=21.690; SMOTE train-only | GRU-LSTM dissatisfied: ROC-AUC 0,5625; prevalence 0,1539 | PR-AUC/AP 0,2308; precision 0,7603; recall 0,1435; F1 0,2414 | **Không**; split/features/metric differ; full text does not establish an early-warning timestamp |
| Olist V6 XGBoost | Low rating 1–2 vs 3–5 | `A_core` checkout | Temporal, H=60, exposed | ROC-AUC 0,5878 | AP 0,1804 | Chỉ trực tiếp khi cùng protocol |

**Điều kiện đóng yêu cầu 2:** Có **01 bảng tổng quan phương pháp**, **01 bảng số liệu đối chiếu có caveat**, **01 phần thảo luận học thuật**. Phép tái triển khai P1 là P1 nâng cao, trừ khi giảng viên nói rõ phải *chạy lại mô hình của paper*.

---

## D. YÊU CẦU 3 — TRIỂN KHAI VÀ CHỨNG MINH ĐỦ PHẦN BIG DATA

### D1. MongoDB và chất lượng dữ liệu

- [x] Đã nạp bộ dữ liệu Olist nhiều bảng, trên 5.000 records; báo cáo ghi 99.441 order documents.
- [x] Có raw/clean/read model; kiểm tra khóa `order_id`, cardinality, tổng tiền hàng/ship/payment.
- [x] Có bước aggregate child arrays riêng trước JOIN để tránh nhân dòng.
- [x] Có acceptance crosswalk Chương 2: 18/18 gate trong phạm vi đã báo cáo.
- [x] **[P0 · BD-01]** Đóng gói **02–03 truy vấn MongoDB minh họa** (lọc, nhóm, index), đầu ra, `explain`/execution stats nếu phù hợp. **DONE (read-only demo) — [Mongo demo v5](../artifacts/v6/research/mongodb-demo-20261219-v5/report.md), [runner](../scripts/build_v6_mongodb_demo.py), [guide](mongodb_demo.md);** timings are local observations, not SLA.
  - **Đầu ra:** `mongodb_demo.md`, script truy vấn, ảnh/log kết quả.
- [x] **[P0 · BD-02]** Chọn 2–3 trường hợp **dữ liệu lỗi** tiêu biểu, chỉ rõ raw → repair → clean, chính sách sửa và số bản ghi ảnh hưởng. **DONE (redacted examples) — [repair examples v5](../artifacts/v6/research/repair-examples-20261219-v5/report.md);** counts match E9 active generation; examples do not claim model performance gain.
  - **Đầu ra:** bảng `quality_repair_examples.csv` và sơ đồ data flow.

### D2. PySpark, MapReduce và benchmark

- [x] Đã chạy Q1–Q7 và đối soát kết quả với pandas.
- [x] Có J1–J4, bốn engine xử lý; parity J1–J4 được báo ở quy mô gốc ×1.
- [x] Đã đo E10 Spark/pandas và E12 MapReduce trong `local` mode.
- [x] **[P0 · BD-03]** Chuẩn bị **lệnh chạy trực tiếp** ít nhất 03 truy vấn PySpark (ưu tiên Q1, Q4, Q7) và chứng minh output đúng. **DONE (local demo) — [commands](spark_demo_commands.md), [report](../artifacts/v6/research/spark-demo-20261219-v2/report.md), [run.log](../artifacts/v6/research/spark-demo-20261219-v2/run.log);** Q1–Q7 pass 18/18 on one host.
  - **Đầu ra:** `spark_demo_commands.md`, source/script, log và output.
- [x] **[P0 · BD-04]** Chuẩn hóa **bảng benchmark**: workload, parity, cấu hình CPU/RAM, partitions, số lần đo, median và giới hạn chỉ một host. **DONE trong phạm vi benchmark local lặp lại — [E10/E12 v2](../artifacts/v6/research/bigdata-benchmark-summary-20261219-v2/report.md);** E10/E12 tasks differ; no cross-task timing comparison or scale-out claim.
  - **Đầu ra:** bảng E10/E12 trong Chương 7.
  - **Lưu ý:** Spark chậm hơn pandas trong workload gốc không phải lỗi; không gọi bản nhân dữ liệu là thử nghiệm scale-out.
- [x] **[P1 · BD-05]** Chuẩn bị giải thích Map–Shuffle–Reduce, Combiner, partition, RDD vs DataFrame và `local[*]` với cluster. **DONE trong phạm vi tài liệu — [MapReduce defense notes](MapReduce_Defense_Notes.md);** runtime remains one-host, not cluster evidence.

### D3. Phân tích thống kê R

- [x] Đã có bảng/hình mô tả, kiểm định, GLM, effect size và CI.
- [x] Đã có đầu ra `sessionInfo`/manifest theo báo cáo.
- [x] **[P0 · BD-06]** Chọn **03 kết luận thống kê** quan trọng, mỗi kết luận kèm n, effect size, CI và nhận xét không nhân quả. **DONE trong phạm vi báo cáo hồi cứu — [takeaways](../artifacts/v6/research/statistical-takeaways-20261219-v1/report.md);** association is not causation.
  - **Gợi ý:** `multi_seller`, `delivery_weeks`, một phân nhóm state/category (cần kiểm tra đúng output nguồn).
- [x] **[P0 · BD-07]** Chứng minh bảng R lấy từ **đúng cohort/split/feature/label version** tương ứng với ML; không ghép số liệu khác lineage. **DONE trong phạm vi bridge/reproduction cùng lineage — [Ch4 report](../artifacts/v6/research/ch4-r-analysis-current-lineage-v2/report.md), [bridge v2](../artifacts/v6/research/bd09-spark-ml-r-bridge-20261219-v2/report.md);** frozen XGBoost/R_A parity passes, not independent evaluation.
  - **Đầu ra:** `r_reproducibility.md`, input hash, output table, `sessionInfo.txt`.

### D4. ML, repair, prototype và đánh giá

- [x] Có các thí nghiệm E1, E2, E3, E5, E10, E11, E12, E14, E15 và nhiều artifact hồi cứu.
- [x] Có mô hình XGBoost và giao diện Research; Commerce sandbox chỉ dùng làm minh họa nếu cần.
- [x] **[P0 · BD-08]** Giải thích đúng **E2 Raw/R1/R1+R2**: dữ liệu được kiểm toán/sửa nhưng AP không tăng rõ; không khẳng định repair cải thiện mô hình. **DONE — [PROJECT_REPORT §2.2](PROJECT_REPORT.md#22-e2-so-sánh-các-nhánh-xử-lý-dữ-liệu).**
- [x] **[P0 · BD-09] DONE (bounded same-lineage technical demonstration).** [BD-09 report](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/report.md) and [acceptance](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/acceptance.json) verify two Admin approvals, Spark repair/feature/read-model runs, E1/E8, Research API `200 / available=true / input_hashes_verified=true`, and stats APIs `200` under one approved source run/version/hash. Spark outputs feed read models/stats APIs; the checked-in raw snapshot feeds checkout-time A_core/E8 and Research API, with all 9 CSV hashes matching Mongo manifest. The four prior failed repair attempts were superseded by the successful host repair. No staging-browser screenshot or independent/prospective/scale-out claim. |
- [x] **[P0 · BD-10]** Xác minh **score, calibration, SHAP và API dùng cùng model bundle**. **DONE trong phạm vi technical fixture — [G2 serving parity](../artifacts/v6/research/g2-serving-parity-current-20261218-v1/report.md), [T43](../artifacts/v6/commerce/t43-risk-fixture-runs/24835c29-50c4-42f8-9dcc-cbb6beba45f8/test_report_v1.json), E17;** không gọi là model release/online quality.
- [x] **[P0 · BD-11]** Tạo **ma trận nghiệm thu** yêu cầu môn học → script/API → artifact → status/evidence. **DONE (mapping scope) — [checklist status matrix](#trạng-thái-chi-tiết-theo-id), V6 §6.2/§6.5 và [báo cáo phản biện](BAO_CAO_PHAN_BIEN_V6.md).**
- [x] **[P0 · BD-12]** Chuẩn hóa một ví dụ **tái lập thí nghiệm**: environment/dependencies, seed, data version, command, expected output và tolerance. **DONE (same-lineage reproduction) — [guide](Reproduce_Chapter_4_R.md), [acceptance](../artifacts/v6/research/ch4-reproduction-acceptance-20261219-v1/report.md);** 28 metrics max diff 0.0.
- [x] **[P0 · BD-13]** Gắn `RETROSPECTIVE`, `partially_exposed`, `S_A`, H=60 và giới hạn suy rộng vào các bảng kết quả hiện có. **DONE — [PROJECT_REPORT](PROJECT_REPORT.md), [báo cáo phản biện](BAO_CAO_PHAN_BIEN_V6.md), V6 E1/Ch7;** deck draft trong Spaces đã được tạo và rà trực quan; giữ nguyên các caveat khi hoàn thiện/nộp slide.

**Điều kiện đóng yêu cầu 3:** Giảng viên có thể xem hoặc chạy lại tối thiểu **01 quy trình đủ MongoDB + PySpark + R + ML**, kiểm chứng một số câu truy vấn/repair/benchmark, và đối chiếu được kết quả với source code.

---

## E. ƯU TIÊN VÀ TRẠNG THÁI HIỆN TẠI

| Thứ tự | ID | Nhiệm vụ | Mức ưu tiên | Trạng thái hiện tại | Sản phẩm bàn giao / phần còn mở |
|---:|---|---|---|---|---|
| 1 | RW-01–RW-04 | So sánh P1/P2: phương pháp, metric và thảo luận | **P0** | **DONE (bounded full-text scope)** | [Evidence matrix](../artifacts/v6/research/e6-literature-crosswalk-v2/related_work_evidence_matrix.md) và P2 full text; bài không nêu exact clock-level as-of timestamp. |
| 2 | BL-01–BL-04 | XGB vs LR/RF/GBT: Δmetric, CI, giải thích | **P0** | **DONE (retrospective reporting scope)** | `baseline_comparison_v6.csv`, paired CI và discussion. |
| 3 | BD-01–BD-04 | Đối soát MongoDB, Spark demo, benchmark | **P0** | **DONE trong phạm vi read-only/local** | Log và bảng nghiệm thu; không claim multi-node scale-out. |
| 4 | BD-06–BD-07 | Chốt 3 kết luận R trên đúng cohort | **P0** | **DONE (bounded retrospective/reproduction)** | Bảng R, `sessionInfo` và cùng-lineage acceptance. |
| 5 | BD-08–BD-13 | Repair, demo, parity, tái lập và giới hạn | **P0** | **DONE (bounded technical demonstration; no independent validation)** | BD-09 same-lineage acceptance passes. Dataflow is split: Spark outputs feed read models/stats API; raw snapshot feeds checkout-time A_core/E8 and Research API. BD-08, BD-10–BD-13 are complete in their stated scopes. |
| 6 | RW-05 | Kiểm tra trích dẫn DOI và thuật ngữ paper | **P0** | **DONE (bibliographic identity scope)** | DOI/title/author/journal/year verified; quartile không ghi khi thiếu authoritative system/year/category. |
| 7 | RW-06/RW-07 | Tái triển khai paper / A–B trên S_B | **P1** | **OPEN, conditional** | Chỉ thực hiện nếu giảng viên yêu cầu và protocol/scope cho phép. |
| 8 | BL-05/BL-06/BD-05 | Hình ML, calibration baseline, MapReduce kiến thức | **P1** | **DONE (bounded artifact/documentation scope)** | Hình, constant Brier baseline và MapReduce notes. |

**P0 còn mở:** Không còn mục P0 trong phạm vi technical demonstration đã nghiệm thu. [BD-09 same-lineage acceptance](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/acceptance.json) passes Mongo approvals, Spark repair/features/read models, E1/E8, authenticated Research API and stats APIs for one source run/version/hash. Dataflow boundary: Spark repair → features → read models feed stats APIs; the exact raw snapshot → checkout-time A_core/E8 → Research API. All nine CSV hashes match the Mongo manifest; E1/E8 intentionally avoid post-purchase clean features to prevent temporal leakage. The previous four failed repair attempts are superseded by the successful host repair. No staging-browser screenshot, independent/prospective validation or scale-out claim. RW-01 is closed in bounded full-text scope; RW-06/07 remain conditional P1.

### Bộ tệp nên nộp cùng báo cáo

```text
submission/
  report.pdf                          # Báo cáo cuối kỳ, trích dẫn/định nghĩa đúng
  slides.pdf                          # Slide bảo vệ
  README.md                           # Hướng dẫn tái lập
  evidence/
    baseline_comparison_v6.csv
    xgb_vs_rf_paired_ci.csv
    related_work_evidence_matrix.md
    mongodb_demo.md
    spark_demo_commands.md
    r_reproducibility.md
    quality_repair_examples.csv
    acceptance_matrix.csv
    experiment_manifest.json
    demo_logs/
  figures/
    pr_curves.png
    data_pipeline.png
    cohort_flow.png
```

*Cây thư mục trên là đề xuất bàn giao, không khẳng định các tệp đã tồn tại. Chỉ tạo các tệp thật sự cần theo yêu cầu nộp của giảng viên.*

---

## F. KIỂM TRA CUỐI TRƯỚC KHI BẢO VỆ

- [x] Có 2–3 baseline trên cùng nhãn/cohort/test với XGBoost (E1 `S_A`, temporal split; retrospective).
- [x] Có bảng Δmetric/CI và giải thích RF có AP nhỉnh hơn XGB; giữ CI/exposure caveats.
- [x] Có ít nhất 02 paper cùng chủ đề và đối chiếu publisher/source: P1 trực tiếp; P2 full text §1, Methods, §3.2/Tables 10/13. P2 exact clock-level timestamp không được nêu và không suy diễn.
- [x] Có cảnh báo **khác giao thức thì không thể tuyên bố thắng/thua trực tiếp** trong V6/evidence matrix.
- [x] Có same-lineage technical run trong [BD-09 report](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/report.md) và [acceptance](../artifacts/v6/research/bd09-same-lineage-run-20261220-v1/acceptance.json). Spark repair/features/read models feed stats APIs; the raw CSV snapshot feeds checkout-time A_core/E8 and the Research API. All nine file hashes match the Mongo manifest. Four earlier failed repair attempts were superseded by the successful host repair. No staging-browser screenshot; protocol remains `draft`, test `partially_exposed`; no independent/prospective/scale-out claim.
- [x] Có MapReduce/benchmark parity và ghi hạ tầng `local`; chỉ một host, không phải scale-out.
- [x] Có trạng thái từng giả thuyết (supported / not supported / not evaluated / not adjudicated) và báo cáo hạn chế.
- [x] Kết quả hồi cứu gắn `partially_exposed`, quần thể `S_A`, H=60 và giới hạn suy rộng.
- [x] Có thể tái chạy ít nhất một thực nghiệm bằng guide + lệnh + environment + seed (Chương 4 reproduction).
- [x] Draft slide deck thể hiện đóng góp Big Data, ưu tiên MongoDB/PySpark/R/ML và nêu giới hạn; [15 slide, đã rà trực quan trong Spaces](https://chatgpt.com/space/page_c163231687cc81919f78aef9a39b74ab). Đây là draft editable, không tự đổi research readiness.

### Kết luận định hướng

**Không cần thêm thuật toán mới, baseline thứ tư hay website production.** The bounded same-lineage technical demonstration passes. Spark repair → features → read models feed stats APIs; the exact checked-in raw CSV snapshot → checkout-time A_core/E8 → Research API, with all nine hashes matching the approved Mongo manifest. A_core/E8 omit post-purchase clean features to avoid temporal leakage. Four earlier failed repairs were superseded by the successful host repair. No staging-browser screenshot or independent/prospective/scale-out claim; protocol remains `draft`, test `partially_exposed`. RW-06/07 remain conditional on instructor need and protocol/scope.

---

**Trạng thái tài liệu:** CHECKLIST / chưa đánh dấu hoàn tất các hạng mục đang chờ thực hiện.
