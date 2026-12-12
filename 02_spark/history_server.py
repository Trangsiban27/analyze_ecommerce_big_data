"""Launch Apache Spark History Server (Option 2) over `./spark-events`."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pyspark

SPARK_DIR = Path(__file__).resolve().parent
if str(SPARK_DIR) not in sys.path:
    sys.path.insert(0, str(SPARK_DIR))

from spark_session import configure_java_runtime, resolve_spark_event_log_dir  # noqa: E402


def build_history_conf_text(
    *,
    log_dir: Path,
    port: int,
    update_interval_seconds: int = 5,
) -> str:
    """Build `spark-defaults.conf` content safe for paths containing spaces."""
    return (
        f"spark.history.fs.logDirectory {log_dir}\n"
        f"spark.history.ui.port {port}\n"
        f"spark.history.fs.update.interval {update_interval_seconds}s\n"
    )


def resolve_spark_class_bin() -> Path:
    """Locate `spark-class` bundled inside the active PySpark package."""
    spark_class = Path(pyspark.__file__).resolve().parent / "bin" / "spark-class"
    if not spark_class.is_file():
        raise FileNotFoundError(
            f"Không tìm thấy spark-class trong PySpark tại {spark_class}."
        )
    return spark_class


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run Apache Spark History Server reading local Spark event logs."
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("SPARK_HISTORY_PORT", "18080")),
        help="Web UI port for Spark History Server (default: 18080)",
    )
    parser.add_argument(
        "--log-dir",
        type=Path,
        default=None,
        help="Directory containing Spark event logs (default: ./spark-events)",
    )
    args = parser.parse_args()

    if args.log_dir is not None:
        log_dir = args.log_dir.expanduser().resolve()
        log_dir.mkdir(parents=True, exist_ok=True)
    else:
        log_dir = resolve_spark_event_log_dir(create=True)

    configure_java_runtime()
    spark_class = resolve_spark_class_bin()

    with tempfile.TemporaryDirectory(prefix="olist_spark_history_") as tmp_dir:
        conf_dir = Path(tmp_dir)
        (conf_dir / "spark-defaults.conf").write_text(
            build_history_conf_text(log_dir=log_dir, port=args.port),
            encoding="utf-8",
        )
        env = os.environ.copy()
        env["SPARK_CONF_DIR"] = str(conf_dir)
        env["SPARK_NO_DAEMONIZE"] = "true"

        print(
            f"Starting Spark History Server on http://127.0.0.1:{args.port} "
            f"(logDir={log_dir})",
            flush=True,
        )
        proc = subprocess.run(
            [str(spark_class), "org.apache.spark.deploy.history.HistoryServer"],
            env=env,
            check=False,
        )
        return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
