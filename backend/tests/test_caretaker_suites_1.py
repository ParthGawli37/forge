import os
import zipfile
from pathlib import Path
from forge_agent.suites import SuiteResult, pack_results, SuiteError

def test_pack_results_missing_file(tmp_path: Path):
    # Create a temporary result file and then delete it
    existing = tmp_path / "good.xml"
    existing.write_text("<testsuite></testsuite>")
    missing = tmp_path / "missing.xml"
    missing.write_text("<testsuite></testsuite>")
    # Delete the missing file before packing
    missing.unlink()

    result = SuiteResult(exit_code=0, files=[existing, missing])
    target = tmp_path / "out.zip"
    # Should not raise, and missing file should be recorded in result.skipped
    count = pack_results(result, tmp_path, target)
    assert count == 1
    assert any("missing.xml" in msg for msg in result.skipped)
    # Verify the zip contains only the existing file
    with zipfile.ZipFile(target, "r") as z:
        names = z.namelist()
        assert "good.xml" in names
        assert "missing.xml" not in names
