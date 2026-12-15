# V6 E1/E7 · Đánh giá hồi cứu A_core với H = 60 ngày

Kết quả thuộc lần chạy hồi cứu dùng mốc theo dõi cuối ngày 02/09/2018 theo đồng hồ CSV. Giao thức V6 chính thức vẫn ở `draft`. Cửa sổ mua là `[01/05/2018, 01/09/2018)` và giữ nguyên audit `partially_exposed` từ G0. Trước khi dựng nhãn test, năm mô hình đã tái tạo được điểm development. XGBoost dùng đúng booster, bộ biến đổi và tham số Platt đã xuất ở G1. [Giao thức niêm phong](evaluation_protocol.json) · [Lineage và hash đầu ra](results/retrospective_run.json)

## Mẫu đánh giá

Trong 25.844 đơn của cửa sổ đề xuất, 13.868 đơn đủ 60 ngày theo dõi tại mốc chính. Có 13.558 đơn giao và nhận review hợp lệ trong H, trong đó 1.377 đơn có điểm 1–2 sao. Các metric dưới đây dùng mẫu số là 13.558 đơn có nhãn. [Phân rã cohort](results/cohort_coverage.csv)

| Mô hình | AP | ROC-AUC | Recall top 5% | Brier sau calibration |
|---|---:|---:|---:|---:|
| Hằng theo prevalence train | 0,1016 | 0,5000 | 5,30% | 0,0913 |
| Logistic Regression | 0,1725 | 0,5851 | 13,07% | 0,0953 |
| Random Forest | 0,1826 | 0,5939 | 14,09% | 0,0945 |
| Spark GBT | 0,1715 | 0,5867 | 14,09% | 0,0935 |
| XGBoost | 0,1804 | 0,5878 | 13,58% | 0,0934 |

Random Forest có AP cao nhất trong lần chạy này. Chênh lệch AP của XGBoost so với Logistic Regression là **+0,0079**, với CI 95% **[−0,0029; +0,0183]** từ 1.000 lần paired bootstrap theo cụm. Khoảng này vẫn chứa 0. Tại top 5%, XGBoost xếp 187 đơn 1–2 sao trong 678 vị trí đầu. Baseline hằng có Brier thấp nhất trên cohort này. [Metric](results/test_metrics.csv) · [Top-K](results/top_k.csv) · [Bootstrap](results/paired_cluster_bootstrap.csv) · [Biểu bảng calibration](results/reliability.csv)

Khi lùi mốc quan sát bảy ngày, có 12.219 đơn đủ nhãn. AP của Random Forest và XGBoost lần lượt là 0,1899 và 0,1893. Cohort thay đổi theo mốc quan sát, nên chênh lệch giữa hai kịch bản cần đọc cùng bảng coverage. [Kết quả theo từng mốc](results/test_metrics.csv)
