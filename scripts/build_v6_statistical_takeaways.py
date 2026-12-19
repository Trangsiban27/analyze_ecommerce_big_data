"""Create a concise, lineage-checked summary of three existing R findings."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "artifacts/v6/research/ch4-r-analysis-current-lineage-v2"
OUTPUT = ROOT / "artifacts/v6/research/statistical-takeaways-20261219-v1"
EXPECTED_SOURCE_RUN = "f35607e5ab324790989cc982bf8697b0"
EXPECTED_SOURCE_DIGEST = "c23710de10d605681b5a5b79de68772997be2527cc6431aadd7551dc9c3c7110"
EXPECTED_PROTOCOL = "08c62034c4065008c9d2b3449c054faef6d13b4ef241b9e1c87e066ff5426821"
SELECTED_TERMS = ("multi_seller", "item_count", "state_groupRJ")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> int:
    if OUTPUT.exists():
        raise FileExistsError(f"Refusing to overwrite evidence bundle: {OUTPUT}")

    manifest_path = SOURCE / "manifest.json"
    source_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    lineage = source_manifest["source_lineage"]
    if (
        lineage.get("source_run_id") != EXPECTED_SOURCE_RUN
        or lineage.get("source_manifest_sha256") != EXPECTED_SOURCE_DIGEST
        or source_manifest.get("evaluation_protocol_sha256") != EXPECTED_PROTOCOL
        or source_manifest.get("formal_protocol_lock_status") != "draft"
        or source_manifest.get("test_independence_status") != "partially_exposed"
    ):
        raise RuntimeError("Ch4 R source lineage or retrospective status differs from the expected approved run.")

    source_csv = SOURCE / "e8_r/glm_associations.csv"
    expected_hash = source_manifest["artifact_sha256"].get("e8_r/glm_associations.csv")
    if not expected_hash or sha256(source_csv) != expected_hash:
        raise RuntimeError("GLM source hash does not match the Chapter 4 manifest.")

    with source_csv.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    selected = [row for row in rows if row["dataset_slice"] == "test_S_A" and row["model"] == "R_A" and row["term"] in SELECTED_TERMS]
    by_term = {row["term"]: row for row in selected}
    if set(by_term) != set(SELECTED_TERMS):
        raise RuntimeError(f"Expected all registered summary terms, found {sorted(by_term)}.")
    for row in selected:
        if row["converged"] != "TRUE" or int(row["n_complete"]) != 13558 or int(row["n_clusters"]) != 13418:
            raise RuntimeError(f"Unexpected model completeness or cluster count for {row['term']}.")

    descriptions = {
        "multi_seller": {
            "label_vi": "Đơn có nhiều người bán so với đơn một người bán",
            "interpretation_vi": "Odds low rating được ước lượng cao hơn khoảng 3,59 lần, giữ cố định các biến khác trong R_A.",
            "reference_vi": "single seller",
        },
        "item_count": {
            "label_vi": "Mỗi đơn tăng thêm một mặt hàng",
            "interpretation_vi": "Odds low rating được ước lượng cao hơn khoảng 1,51 lần cho mỗi đơn vị tăng của item_count, giữ cố định các biến khác trong R_A.",
            "reference_vi": "one-unit increase",
        },
        "state_groupRJ": {
            "label_vi": "Nhóm bang RJ so với SP",
            "interpretation_vi": "Odds low rating được ước lượng cao hơn khoảng 1,38 lần so với SP, giữ cố định các biến khác trong R_A.",
            "reference_vi": "SP",
        },
    }
    output_rows: list[dict[str, Any]] = []
    for term in SELECTED_TERMS:
        row = by_term[term]
        output_rows.append({
            "population": row["population"],
            "dataset_slice": row["dataset_slice"],
            "model": row["model"],
            "term": term,
            "finding_vi": descriptions[term]["label_vi"],
            "n_complete": int(row["n_complete"]),
            "n_low_rating": int(row["n_low"]),
            "n_customer_review_clusters": int(row["n_clusters"]),
            "test": "adjusted logistic regression; customer/review-cluster sandwich 95% CI",
            "effect_size": "odds_ratio",
            "odds_ratio": float(row["odds_ratio"]),
            "ci95_lower": float(row["ci95_lower"]),
            "ci95_upper": float(row["ci95_upper"]),
            "reference": descriptions[term]["reference_vi"],
            "interpretation_vi": descriptions[term]["interpretation_vi"],
            "split_version": row["split_version"],
            "H_days": int(row["H_days"]),
            "label_policy_version": row["label_policy_version"],
            "observation_end": row["observation_end"],
        })

    OUTPUT.mkdir(parents=True)
    csv_path = OUTPUT / "statistical_takeaways.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(output_rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(output_rows)

    report = f"""# Ba kết luận thống kê có thể bảo vệ — Chương 4

**Phạm vi:** tóm tắt ba hệ số đã có trong GLM R_A; script này không fit lại mô hình, không thử giả thuyết mới và không chọn ngưỡng/model từ test.
**Lineage:** source run `{lineage['source_run_id']}`, data version `{lineage['source_data_version']}`, source manifest SHA-256 `{lineage['source_manifest_sha256']}`; E1 protocol `{source_manifest['evaluation_protocol_sha256']}`.
**Quần thể:** S_A, H={source_manifest['H_primary_days']} ngày, `{source_manifest['label_policy_version']}`, cutoff proxy `{source_manifest['observation_end']}`. Mẫu GLM có 13.558 đơn đã gắn nhãn, 1.377 nhãn low-rating và 13.418 customer/review clusters.

| Kết luận | n | Mô hình/kiểm định | Effect size | 95% CI |
|---|---:|---|---:|---:|
| Nhiều seller so với một seller | 13.558 | Logistic R_A, cluster-robust | OR 3,592 | [2,651; 4,868] |
| Mỗi đơn vị tăng của item_count | 13.558 | Logistic R_A, cluster-robust | OR 1,514 | [1,380; 1,661] |
| Nhóm RJ so với SP | 13.558 | Logistic R_A, cluster-robust | OR 1,382 | [1,160; 1,648] |

`R_A` điều chỉnh theo `log2(price + 1)`, `log2(freight + 1)`, `item_count`, `multi_seller`, nhóm bang và tháng mua. Khoảng tin cậy dùng sandwich covariance gom cụm theo customer/review, hiệu chỉnh bậc tự do theo số cụm; xem `03_r_analysis/v6_selection_audit.R` và artifact GLM gốc. OR mô tả odds, không phải risk ratio.

## Diễn giải và giới hạn

- Ba hệ số đều có CI không chứa 1 trong phân tích hồi cứu này. Điều đó không chứng minh quan hệ nhân quả và không phải xác nhận dự báo độc lập.
- `multi_seller`, số mặt hàng và bang có thể đồng biến với nhiều đặc tính không quan sát được; không diễn giải OR là tác động khi can thiệp.
- Test đã `partially_exposed`, protocol vẫn `draft`; cutoff là proxy hồi cứu, timezone nguồn chưa được xác minh độc lập.
- `statistical_takeaways.csv` giữ đủ mẫu số, split, horizon, outcome policy và effect/CI để tái trích xuất. Số liệu gốc cùng model specification nằm tại [Ch4 report](../ch4-r-analysis-current-lineage-v2/report.md) và [GLM CSV](../ch4-r-analysis-current-lineage-v2/e8_r/glm_associations.csv).

## Tái tạo gói tóm tắt

Từ root repository:

```bash
./.venv/bin/python scripts/build_v6_statistical_takeaways.py
```

Builder xác minh hash của GLM CSV theo manifest Chương 4 và dừng nếu lineage/status thay đổi. Generated at `{datetime.now(timezone.utc).isoformat(timespec='seconds')}`.
"""
    report_path = OUTPUT / "report.md"
    report_path.write_text(report, encoding="utf-8")
    manifest = {
        "artifact_id": "v6-statistical-takeaways-v1",
        "status": "PASS_SOURCE_HASH_AND_LINEAGE_CHECKS",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_lineage": lineage,
        "evaluation_protocol_sha256": source_manifest["evaluation_protocol_sha256"],
        "source_manifest_sha256": sha256(manifest_path),
        "source_glm_sha256": sha256(source_csv),
        "builder_sha256": sha256(Path(__file__)),
        "output_sha256": {
            "statistical_takeaways.csv": sha256(csv_path),
            "report.md": sha256(report_path),
        },
        "limitations": [
            "Retrospective test is partially exposed; formal protocol is draft.",
            "Associations do not establish causal effects or independent predictive performance.",
            "This builder packages existing GLM output; it does not fit or validate a new model.",
        ],
    }
    write_json(OUTPUT / "manifest.json", manifest)
    print(json.dumps({"status": manifest["status"], "output": str(OUTPUT.relative_to(ROOT)), "findings": len(output_rows)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
