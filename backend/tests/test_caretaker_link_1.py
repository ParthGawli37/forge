import pathlib, tempfile
from forge_agent.link import _junit_totals
from defusedxml.common import DefusedXmlException

def test_junit_totals_defends_against_malicious_xml():
    # Small XML bomb that would cause entity expansion if parsed with the standard library
    xml = """<?xml version='1.0'?>
    <!DOCTYPE lolz [
    <!ENTITY lol "lol">
    <!ENTITY lol1 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">
    <!ENTITY lol2 "&lol1;&lol1;&lol1;&lol1;&lol1;">
    ]>
    <testsuite tests='0' failures='0' errors='0' skipped='0'>
    </testsuite>"""
    with tempfile.TemporaryDirectory() as td:
        path = pathlib.Path(td) / "bomb.xml"
        path.write_text(xml)
        try:
            _junit_totals([path])
        except DefusedXmlException:
            # Expected safe behaviour – the parser rejects the malicious XML
            return
        except Exception as e:
            # Any other exception is also acceptable as the old code would not raise
            assert False, f"Unexpected exception type: {type(e)}"
        else:
            assert False, "DefusedXmlException was not raised for malicious XML"
