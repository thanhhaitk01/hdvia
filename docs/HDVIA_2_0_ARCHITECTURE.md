# HDVIA 2.0 Architecture

HDVIA 2.0 adds an intelligence layer around the existing application rather than replacing the approved UI.

### Core stores
- `data/acquisition/`: candidates and learning state
- `data/warehouse/`: entities, knowledge, media, graph, memory
- `data/lineage/`: provenance ledger
- `data/system/`: manifest and workflow states

### Core engines
- Entity Registry
- Knowledge Graph
- Source Trust
- Conflict Resolution
- Knowledge Memory
- Media Intelligence
- Journey Reasoning
- Self-QA
- Knowledge Coverage

### Safety model
Automatic acquisition produces references/candidates. Curated records are protected. Every promotion path retains source and confidence metadata.

### Runtime API
- `GET /api/hdvia/intelligence/health`
- `POST /api/hdvia/intelligence/analyze`

These endpoints are additive and do not alter existing UI routes.
