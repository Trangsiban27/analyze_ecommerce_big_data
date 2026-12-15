# G2 / T28 — kiểm tra release manifest cho bundle đã đánh giá

**Ngày:** 2026-12-15 (Asia/Ho_Chi_Minh)  
**Loại bằng chứng:** regression kỹ thuật trên bundle synthetic

## Khoảng trống trước thay đổi

Commerce scoring API xác minh digest của bốn artifact model và chỉ yêu cầu `protocol_manifest_sha256` khác rỗng khi metadata khai báo `EVALUATED_V6`. Nó chưa đọc protocol manifest thật, chưa kiểm tra trạng thái khóa, và chưa yêu cầu log T11/T12/T21/T22. Metadata có thể vì vậy tự khai một evidence level cao hơn các file nghiệm thu hỗ trợ.

## Gate được thêm

Bundle `EVALUATED_V6` chỉ được load khi:

1. Có `protocol_manifest.json` và `release_manifest.json`; SHA-256 của từng file khớp với `protocol_manifest_sha256` và `release_manifest_sha256` trong metadata.
2. Protocol có `protocol_lock_status=locked_for_test`.
3. Release manifest khớp `model_id`, protocol hash và SHA-256 của `model.json`, `preprocess.json`, `threshold.json`.
4. T11, T12, T21 và T22 đều có `status=PASS`; mỗi log tồn tại bên trong thư mục bundle và SHA-256 khớp manifest. Đường dẫn tuyệt đối, `..` và đường dẫn thoát qua symlink bị từ chối.

Bundle hash cấu hình tiếp tục khóa `metadata.json` và bốn artifact chuẩn. `TECHNICAL_FIXTURE` không cần release manifest và giữ nguyên luồng mô phỏng hiện tại.

Release manifest có dạng:

```json
{
  "model_id": "<metadata.model_id>",
  "protocol_manifest_sha256": "<metadata.protocol_manifest_sha256>",
  "artifacts_sha256": {
    "model.json": "<sha256>",
    "preprocess.json": "<sha256>",
    "threshold.json": "<sha256>"
  },
  "gates": {
    "T11": {"status": "PASS", "path": "evidence/T11.log", "sha256": "<sha256>"},
    "T12": {"status": "PASS", "path": "evidence/T12.log", "sha256": "<sha256>"},
    "T21": {"status": "PASS", "path": "evidence/T21.log", "sha256": "<sha256>"},
    "T22": {"status": "PASS", "path": "evidence/T22.log", "sha256": "<sha256>"}
  }
}
```

`metadata.json` phải mang SHA-256 của cả `protocol_manifest.json` và `release_manifest.json`; `COMMERCE_RISK_BUNDLE_SHA256` vẫn pin bundle bốn artifact chuẩn.

## Kiểm chứng

`api/tests/test_commerce_risk.py`: **11 passed**, 1 cảnh báo deprecation. Một bundle synthetic đủ sidecar được chấp nhận; tám biến thể thiếu gate, gate FAIL, protocol chưa khóa, path traversal hoặc protocol/release/artifact/evidence hash sai đều trả status `INVALID` và từ chối chấm điểm bằng `BUNDLE_MISMATCH`.

Trong lúc chạy suite, một test cũ gắn `RJ` với `OOD_GEO`; `RJ` là bang hợp lệ của Brazil và transformer có bucket `other`, nên fixture được sửa sang mã bang không hợp lệ `XX`.

## Trạng thái release hiện tại

Repository chưa có bundle `EVALUATED_V6` cùng release manifest/log T11/T12/T21/T22. Bundle G1 hiện là `DEVELOPMENT_ONLY` với protocol `draft`, do đó không đủ điều kiện qua gate. Đây là thay đổi cơ chế fail-closed, không phải bằng chứng T28 đã PASS trên bundle thật. Không có thay đổi model đang phục vụ hoặc dữ liệu Mongo.
