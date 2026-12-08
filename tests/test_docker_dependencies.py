from pathlib import Path


def test_dashboard_image_includes_stable_api_scipy_dependency():
    requirements = Path("deploy/dashboard/requirements.txt").read_text(encoding="utf-8")
    packages = {
        line.split(">=", 1)[0].split("==", 1)[0].strip().lower()
        for line in requirements.splitlines()
        if line.strip() and not line.startswith("#")
    }
    metrics = Path("foundf/metrics.py").read_text(encoding="utf-8")
    assert "from scipy.stats import rankdata" in metrics
    assert "scipy" in packages
