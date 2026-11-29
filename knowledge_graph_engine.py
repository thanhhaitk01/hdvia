"""Relationship graph for tourism entities."""
from __future__ import annotations
from pathlib import Path
import json
class KnowledgeGraph:
    def __init__(self, root):
        self.path=Path(root)/"data"/"warehouse"/"knowledge_graph.json"
        self.data=self._load()
    def _load(self):
        try:return json.loads(self.path.read_text(encoding="utf8"))
        except Exception:return {"version":"2.0.0","nodes":[],"edges":[]}
    def link(self,source,target,relation,confidence=.5):
        edge={"source":source,"target":target,"relation":relation,"confidence":max(0,min(1,float(confidence)))}
        if edge not in self.data["edges"]: self.data["edges"].append(edge)
        self.data["version"]="2.0.0"; self.path.parent.mkdir(parents=True,exist_ok=True)
        self.path.write_text(json.dumps(self.data,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
        return edge
