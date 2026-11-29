# HDVIA 2.0 — Pre-2.0 → 2.0 Roadmap

## Nguyên tắc
- Giữ nguyên UI Unified UI + Permissions đã chốt.
- Không tự thay đổi cấu trúc module hiển thị nếu không có phê duyệt.
- Dữ liệu tự động phải có provenance, confidence, fingerprint và trạng thái.
- Curated/verified data không bị autonomous learning ghi đè.
- File/nguồn thiếu không làm sập toàn bộ pipeline.
- Continuous learning là học dữ liệu/tri thức; không giả định retraining mô hình nền.

## Chuỗi phát triển
1. 1.90.4 — Data Contract & Manifest
2. 1.90.5 — Entity Registry
3. 1.90.6 — Knowledge Graph
4. 1.90.7 — Deep Knowledge Acquisition
5. 1.90.8 — Knowledge Validation
6. 1.90.9 — Change Detection
7. 1.91.0 — Media Intelligence
8. 1.91.1 — Image Quality & Entity Matching
9. 1.91.2 — Journey AI Fusion
10. 1.91.3 — Live Web Fallback
11. 1.91.4 — Weather Intelligence
12. 1.91.5 — Route Intelligence
13. 1.91.6 — Plan B Engine
14. 1.91.7 — Tour Guide Intelligence
15. 1.91.8 — Vietnam Local Knowledge
16. 1.91.9 — Travel Entity Resolution
17. 1.92.0 — Knowledge Memory
18. 1.92.1 — Source Trust Engine
19. 1.92.2 — Conflict Resolution
20. 1.92.3 — Self-QA Engine
21. 1.92.4 — Journey QA
22. 1.93.0 — Knowledge Coverage Expansion
23. 1.94.0 — Autonomous Acquisition 2
24. 1.95.0 — AI Tourism Reasoning
25. 1.96.0 — Personalized HDV AI
26. 1.97.0 — Real-world QA Hardened
27. 1.98.0 — Production Hardening
28. 1.99.0 — Pre-2.0 Freeze
29. 2.0.0 — HDVIA Tourism Intelligence Platform

## 2.0 architecture
External evidence
→ Acquisition
→ Entity Resolution
→ Validation
→ Knowledge/Media Fusion
→ Memory + Lineage
→ Coverage/Gap Detection
→ Journey Reasoning
→ Self-QA
→ User-facing AI

## 2.0 acceptance gates
- Entity identity is stable and auditable.
- Knowledge records carry source/provenance/confidence.
- Conflicts are surfaced, not silently overwritten.
- Media records are linked to entities.
- Missing knowledge creates bounded acquisition tasks.
- Weather/route/knowledge can be fused into journey analysis.
- Plan B is evidence-driven and does not invent conditions.
- Autonomous workflows are isolated and resilient.
- Curated records remain protected.
- Release QA passes with no bundled secrets or build artifacts.

## Không nằm trong phạm vi tự động
- Không tự sửa UI đã chốt.
- Không tự cấp quyền VERIFIED.
- Không tự biến dữ liệu chưa xác thực thành dữ liệu được con người chứng nhận.
- Không retrain model nền chỉ vì có dữ liệu mới.
