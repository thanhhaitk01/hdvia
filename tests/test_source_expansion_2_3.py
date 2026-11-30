from source_expansion_engine import SourceExpansionEngine
from source_registry import SOURCES
from universal_connector_manager import UniversalConnectorManager
class C: CONNECTED={"wikipedia","wikidata"}
def test_source_expansion_distinguishes_connected_and_staged():
    r=SourceExpansionEngine(SOURCES,C()).plan(["HISTORY","CULTURE"])
    assert any(x["id"]=="unesco" and x["action"]=="STAGE_ADAPTER" for x in r["candidates"])
    assert any(x["id"]=="wikipedia" and x["action"]=="USE_NOW" for x in r["candidates"])
