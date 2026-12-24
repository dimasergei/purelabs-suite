import run_headless
from seo_engine.ruo_content import generate_ruo_copy


def test_headless_entrypoint_imports():
    assert callable(run_headless.main)


def test_ruo_copy_has_no_medical_claims():
    copy = generate_ruo_copy("https://www.moleculedept.com/lab-reports", "PURE")
    assert "Research Use Only" in copy
    assert "no medical, therapeutic, diagnostic or human-use claims" in copy
