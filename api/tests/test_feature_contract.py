"""API serving must fail closed on bundles containing forbidden A features."""

from pathlib import Path
import sys

API_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = API_ROOT.parent
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.ml.predictor import load_serving_bundle  # noqa: E402


def test_legacy_a_bundle_with_payment_features_is_not_servable() -> None:
    bundle_path = PROJECT_ROOT / "04_ml" / "models" / "xgb_scenario_a_m0_clean"
    assert bundle_path.is_dir()
    assert load_serving_bundle(bundle_path) is None
