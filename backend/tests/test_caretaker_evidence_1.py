import pytest
from testforge.defects.evidence import PNG_SIGNATURE, EvidenceError, classify

def test_png_incomplete_ihdr_raises():
    # PNG signature + length (13) + IHDR chunk type, but no IHDR data (width/height)
    data = PNG_SIGNATURE + b"\x00\x00\x00\x0d" + b"IHDR"
    with pytest.raises(EvidenceError):
        classify("test.png", data)
