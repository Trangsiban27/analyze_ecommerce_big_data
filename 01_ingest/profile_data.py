"""Profile CSV tables and export a tidy report for the Streamlit app."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd


PROJECT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = PROJECT_DIR / "dataset"
DEFAULT_REPORT_PATH = PROJECT_DIR / "profile_report.csv"

# Natural keys for the Olist CSV tables. Geolocation has no declared primary
# key, so its complete row is used to identify exact duplicate records.
KEY_COLUMNS: dict[str, tuple[str, ...]] = {
    "olist_customers_dataset.csv": ("customer_id",),
    "olist_geolocation_dataset.csv": (
        "geolocation_zip_code_prefix",
        "geolocation_lat",
        "geolocation_lng",
        "geolocation_city",
        "geolocation_state",
    ),
    "olist_order_items_dataset.csv": ("order_id", "order_item_id"),
    "olist_order_payments_dataset.csv": ("order_id", "payment_sequential"),
    "olist_order_reviews_dataset.csv": ("review_id",),
    "olist_orders_dataset.csv": ("order_id",),
    "olist_products_dataset.csv": ("product_id",),
    "olist_sellers_dataset.csv": ("seller_id",),
    "product_category_name_translation.csv": ("product_category_name",),
}

# Geographic extremes of Brazil, including Fernando de Noronha. This bounding
# box detects impossible coordinates but is not an exact border polygon test.
BRAZIL_BOUNDS = {
    "latitude_min": -33.75,
    "latitude_max": 5.27,
    "longitude_min": -73.99,
    "longitude_max": -32.39,
}

REPORT_COLUMNS = (
    "generated_at",
    "table",
    "check_type",
    "metric",
    "description",
    "column",
    "value",
    "denominator",
    "percentage",
    "status",
    "details",
)


def make_record(
    table: str,
    check_type: str,
    metric: str,
    description: str,
    column: str = "",
    value: int | None = None,
    denominator: int | None = None,
    status: str | None = None,
    details: str = "",
) -> dict[str, object]:
    percentage = (
        round(value / denominator * 100, 2)
        if value is not None and denominator
        else None
    )
    if status is None:
        if check_type == "summary":
            status = "info"
        elif value is None:
            status = "not_available"
        else:
            status = "anomaly" if value > 0 else "ok"

    return {
        "table": table,
        "check_type": check_type,
        "metric": metric,
        "description": description,
        "column": column,
        "value": value,
        "denominator": denominator,
        "percentage": percentage,
        "status": status,
        "details": details,
    }


def duplicate_key_rows(
    frame: pd.DataFrame, key_columns: tuple[str, ...]
) -> tuple[int | None, int | None, str | None]:
    """Count duplicate rows beyond the first, excluding rows with null keys."""
    missing_columns = [column for column in key_columns if column not in frame.columns]
    if missing_columns:
        return None, None, f"thiếu cột khóa: {', '.join(missing_columns)}"

    valid_keys = frame.loc[:, list(key_columns)].dropna()
    return int(valid_keys.duplicated(keep="first").sum()), len(valid_keys), None


def order_anomalies(frame: pd.DataFrame, table: str) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    delivered_columns = {"order_status", "order_delivered_customer_date"}
    missing = sorted(delivered_columns - set(frame.columns))
    if missing:
        records.append(
            make_record(
                table,
                "anomaly",
                "delivered_missing_delivery_date",
                "Đơn delivered thiếu ngày giao",
                "order_status, order_delivered_customer_date",
                status="not_available",
                details=f"Thiếu cột: {', '.join(missing)}",
            )
        )
    else:
        status = frame["order_status"].astype("string").str.strip().str.lower()
        delivered = status.eq("delivered").fillna(False)
        delivered_count = int(delivered.sum())
        missing_date_count = int(
            frame.loc[delivered, "order_delivered_customer_date"].isna().sum()
        )
        records.append(
            make_record(
                table,
                "anomaly",
                "delivered_missing_delivery_date",
                "Đơn delivered thiếu ngày giao",
                "order_delivered_customer_date",
                missing_date_count,
                delivered_count,
                details="Tỷ lệ tính trên số đơn có trạng thái delivered.",
            )
        )

    date_columns = {"order_purchase_timestamp", "order_delivered_customer_date"}
    missing = sorted(date_columns - set(frame.columns))
    if missing:
        records.append(
            make_record(
                table,
                "anomaly",
                "delivery_before_purchase",
                "Ngày giao sớm hơn ngày đặt",
                "order_purchase_timestamp, order_delivered_customer_date",
                status="not_available",
                details=f"Thiếu cột: {', '.join(missing)}",
            )
        )
    else:
        purchase_date = pd.to_datetime(
            frame["order_purchase_timestamp"], errors="coerce", utc=True
        )
        delivery_date = pd.to_datetime(
            frame["order_delivered_customer_date"], errors="coerce", utc=True
        )
        comparable = purchase_date.notna() & delivery_date.notna()
        early = comparable & (delivery_date < purchase_date)
        records.append(
            make_record(
                table,
                "anomaly",
                "delivery_before_purchase",
                "Ngày giao sớm hơn ngày đặt",
                "order_purchase_timestamp, order_delivered_customer_date",
                int(early.sum()),
                int(comparable.sum()),
                details="Chỉ so sánh các dòng có cả hai ngày hợp lệ.",
            )
        )
    return records


def review_anomalies(frame: pd.DataFrame, table: str) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    if "review_id" not in frame.columns:
        records.append(
            make_record(
                table,
                "anomaly",
                "duplicate_review_id_rows",
                "Dòng review trùng review_id",
                "review_id",
                status="not_available",
                details="Thiếu cột review_id.",
            )
        )
    else:
        duplicates, valid_count, error = duplicate_key_rows(frame, ("review_id",))
        records.append(
            make_record(
                table,
                "anomaly",
                "duplicate_review_id_rows",
                "Dòng review trùng review_id",
                "review_id",
                duplicates,
                valid_count,
                status="not_available" if error else None,
                details=error or "Đếm dòng lặp sau lần xuất hiện đầu; bỏ qua review_id null.",
            )
        )

    required = {"order_id", "review_id"}
    missing = sorted(required - set(frame.columns))
    if missing:
        records.append(
            make_record(
                table,
                "anomaly",
                "orders_with_multiple_reviews",
                "Đơn có nhiều review_id khác nhau",
                "order_id, review_id",
                status="not_available",
                details=f"Thiếu cột: {', '.join(missing)}",
            )
        )
    else:
        valid_reviews = frame.dropna(subset=["order_id", "review_id"])
        reviews_per_order = valid_reviews.groupby("order_id")["review_id"].nunique()
        multiple_count = int((reviews_per_order > 1).sum())
        records.append(
            make_record(
                table,
                "anomaly",
                "orders_with_multiple_reviews",
                "Đơn có nhiều review_id khác nhau",
                "order_id, review_id",
                multiple_count,
                int(reviews_per_order.size),
                details="Đếm đơn có hơn một review_id khác nhau; bỏ qua khóa null.",
            )
        )
    return records


def geolocation_anomalies(frame: pd.DataFrame, table: str) -> list[dict[str, object]]:
    latitude_column = "geolocation_lat"
    longitude_column = "geolocation_lng"
    missing = sorted({latitude_column, longitude_column} - set(frame.columns))
    if missing:
        return [
            make_record(
                table,
                "anomaly",
                "coordinates_outside_brazil_bounds",
                "Tọa độ ngoài khung giới hạn Brazil",
                f"{latitude_column}, {longitude_column}",
                status="not_available",
                details=f"Thiếu cột: {', '.join(missing)}",
            )
        ]

    latitude = pd.to_numeric(frame[latitude_column], errors="coerce")
    longitude = pd.to_numeric(frame[longitude_column], errors="coerce")
    provided = frame[latitude_column].notna() & frame[longitude_column].notna()
    numeric = latitude.notna() & longitude.notna()
    within_bounds = (
        latitude.between(BRAZIL_BOUNDS["latitude_min"], BRAZIL_BOUNDS["latitude_max"])
        & longitude.between(
            BRAZIL_BOUNDS["longitude_min"], BRAZIL_BOUNDS["longitude_max"]
        )
    )
    outside_count = int((provided & (~numeric | ~within_bounds)).sum())
    provided_count = int(provided.sum())
    return [
        make_record(
            table,
            "anomaly",
            "coordinates_outside_brazil_bounds",
            "Tọa độ ngoài khung giới hạn Brazil",
            f"{latitude_column}, {longitude_column}",
            outside_count,
            provided_count,
            details=(
                "Bounding box: latitude [-33.75, 5.27], longitude [-73.99, -32.39]. "
                "Đây không phải phép kiểm tra chính xác theo đa giác biên giới."
            ),
        )
    ]


def product_anomalies(frame: pd.DataFrame, table: str) -> list[dict[str, object]]:
    column = "product_category_name"
    if column not in frame.columns:
        return [
            make_record(
                table,
                "anomaly",
                "products_missing_category",
                "Sản phẩm thiếu danh mục",
                column,
                status="not_available",
                details=f"Thiếu cột {column}.",
            )
        ]

    category = frame[column].astype("string").str.strip()
    missing = category.isna() | category.eq("").fillna(False)
    count = int(missing.sum())
    return [
        make_record(
            table,
            "anomaly",
            "products_missing_category",
            "Sản phẩm thiếu danh mục",
            column,
            count,
            len(frame),
            details="Tính cả giá trị null và chuỗi rỗng.",
        )
    ]


def anomaly_records(csv_path: Path, frame: pd.DataFrame) -> list[dict[str, object]]:
    table = csv_path.stem
    if csv_path.name == "olist_orders_dataset.csv":
        return order_anomalies(frame, table)
    if csv_path.name == "olist_order_reviews_dataset.csv":
        return review_anomalies(frame, table)
    if csv_path.name == "olist_geolocation_dataset.csv":
        return geolocation_anomalies(frame, table)
    if csv_path.name == "olist_products_dataset.csv":
        return product_anomalies(frame, table)
    return [
        make_record(
            table,
            "anomaly",
            "custom_checks",
            "Kiểm tra bất thường riêng",
            status="not_configured",
            details="Chưa cấu hình kiểm tra bất thường riêng cho bảng này.",
        )
    ]


def profile_table(csv_path: Path) -> list[dict[str, object]]:
    frame = pd.read_csv(csv_path, low_memory=False)
    table = csv_path.stem
    row_count = len(frame)
    records: list[dict[str, object]] = [
        make_record(
            table,
            "summary",
            "row_count",
            "Số dòng",
            value=row_count,
            details=csv_path.name,
        )
    ]

    print(f"\n=== {csv_path.name} ===")
    print(f"Số dòng: {row_count:,}")
    print("Tỷ lệ null từng cột:")
    for column in frame.columns:
        null_count = int(frame[column].isna().sum())
        records.append(
            make_record(
                table,
                "null_rate",
                "null_count",
                "Giá trị null",
                column,
                null_count,
                row_count,
            )
        )
        null_ratio = null_count / row_count * 100 if row_count else 0.0
        print(f"  {column}: {null_count:,}/{row_count:,} ({null_ratio:.2f}%)")

    key_columns = KEY_COLUMNS.get(csv_path.name)
    if key_columns is None:
        records.append(
            make_record(
                table,
                "duplicate_key",
                "duplicate_key_rows",
                "Dòng trùng khóa",
                status="not_configured",
                details="Chưa cấu hình khóa cho bảng này.",
            )
        )
    else:
        duplicates, valid_count, error = duplicate_key_rows(frame, key_columns)
        key_name = ", ".join(key_columns)
        detail = (
            error
            or "Đếm dòng lặp sau lần xuất hiện đầu; bỏ qua dòng có khóa null."
        )
        if csv_path.name == "olist_geolocation_dataset.csv":
            detail += " Dùng toàn bộ dòng để phát hiện bản ghi địa lý trùng chính xác."
        records.append(
            make_record(
                table,
                "duplicate_key",
                "duplicate_key_rows",
                "Dòng trùng khóa",
                key_name,
                duplicates,
                valid_count,
                status="not_available" if error else None,
                details=detail,
            )
        )
        display_value = "không tính được" if error else f"{duplicates:,}"
        print(f"Số dòng trùng khóa ({key_name}): {display_value}")

    checks = anomaly_records(csv_path, frame)
    records.extend(checks)
    print("Kiểm tra bất thường:")
    for check in checks:
        value = check["value"]
        denominator = check["denominator"]
        if value is None:
            print(f"  {check['description']}: không tính được")
        elif denominator:
            print(f"  {check['description']}: {value:,}/{denominator:,}")
        else:
            print(f"  {check['description']}: {value:,}")

    return records


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Thống kê chất lượng dữ liệu và xuất profile_report.csv."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help=f"Thư mục CSV (mặc định: {DEFAULT_DATA_DIR})",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_REPORT_PATH,
        help=f"Đường dẫn báo cáo CSV (mặc định: {DEFAULT_REPORT_PATH})",
    )
    args = parser.parse_args()

    if not args.data_dir.is_dir():
        parser.error(f"Không tìm thấy thư mục dữ liệu: {args.data_dir}")

    csv_files = sorted(args.data_dir.glob("*.csv"))
    if not csv_files:
        parser.error(f"Không tìm thấy file CSV trong: {args.data_dir}")

    records: list[dict[str, object]] = []
    for csv_path in csv_files:
        records.extend(profile_table(csv_path))

    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for record in records:
        record["generated_at"] = generated_at

    output_path = args.output.resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame.from_records(records, columns=REPORT_COLUMNS).to_csv(
        output_path, index=False, encoding="utf-8-sig"
    )
    print(f"\nĐã xuất {len(records):,} chỉ số vào: {output_path}")


if __name__ == "__main__":
    main()
