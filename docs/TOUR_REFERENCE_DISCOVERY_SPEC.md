# HDVIA — Tour Reference Discovery & Independent POI Knowledge

## Purpose

Use public tour itineraries from a curated set of 100 Vietnamese travel-company websites only to discover and record the names of tourism places/POIs mentioned in itineraries. The travel-company pages are discovery references, not HDVIA's knowledge source and not content to reproduce.

HDVIA independently researches, verifies, links, and writes its own destination and guide-narration records from suitable primary, official, scholarly, local-authority, and reputable open sources.

## Strict separation of data

1. `tour_reference_observations`: only the observed place-name string plus HDVIA-generated audit metadata (source locator/domain, company registry ID, observation timestamp, extraction version and status). Do not persist the itinerary title, context, excerpt, page fingerprint, HTML, page text, prices, images, maps, reviews or any other page-derived field.
2. `poi_candidates`: normalized candidate name, aliases, suspected entity type, candidate coordinates/admin area when independently established, and links to observation IDs. A tour mention is not proof that a POI exists, is open, officially recognized, or belongs to a particular commune.
3. `poi_entities`: HDVIA-owned canonical entity ID, canonical name, entity type, coordinates/geometry, current administrative containment, historic names, aliases, and evidence lineage.
4. `poi_knowledge_profiles`: independently researched facts and HDVIA-authored narration, with claim-level source citations, dates, confidence, and publication status.

Never copy tour descriptions, day-by-day itinerary text, prices, images, maps, reviews, or distinctive marketing copy into HDVIA. Respect robots.txt, website terms, rate limits, copyright, and applicable data-protection rules. Prefer public pages and structured feeds/sitemaps; do not bypass authentication, paywalls, or technical access controls.

## Discovery workflow

1. Maintain a reviewed registry of 100 distinct travel-company domains. Record company identity, official domain, source-selection rationale, page discovery status, access policy, last checked time, and whether the company is a licensed operator when independently verified. Do not claim an official "top 100" ranking unless a competent authority publishes that exact ranking.
2. Map each domain's public itinerary/tour pages using sitemap and bounded URL discovery. Do not indiscriminately crawl unrelated pages.
3. Process public page text transiently only to identify place names. Persist only the place-name strings and HDVIA-generated audit metadata. Discard page text, HTML, title, context, snippets, prices, images, maps, reviews and page-derived metadata immediately; do not send them to logs, cache, analytics or the knowledge warehouse.
4. Normalize Vietnamese text, accents, punctuation, common aliases, and spelling variants. Preserve the original observed string.
5. Deduplicate by entity resolution using type, coordinates, locality context, aliases, and evidence. Never merge solely because names match.
6. Resolve collisions among administrative units, POIs, historical names, and attractions with distinct entity types and stable IDs.
7. Treat tour frequency as a discovery/popularity signal only, never as verification or an official ranking.
8. Independently research each candidate through official/local authority records, heritage/park/attraction managers, legal decisions, scholarly references, and reputable open sources.
9. Link a POI to a commune/ward only when supported by official address, coordinates plus authoritative boundaries, or explicit authoritative evidence. Allow multi-commune/spanning POIs and unresolved links.
10. Promote candidates only through existing evidence/governance checks. Candidate observations must never auto-publish knowledge.

## Minimum observation record

- observation_id
- source_company_id and source_domain
- source_url (query and fragment removed; locator only)
- observed_place_name (verbatim)
- normalized_name
- observed_at (HDVIA-generated)
- extraction_version and status

No itinerary title, context, retrieved page fingerprint, HTML, page text, snippets, prices, images, maps, reviews, or other page-derived metadata is permitted in this record.

## Minimum canonical POI record

- poi_id, canonical_name, entity_type
- aliases and historical_names
- latitude/longitude and geometry_status
- admin_unit_ids and containment_evidence
- source_observation_ids (discovery lineage only)
- independent_evidence[] (claim, source, URL/reference, published/checked date)
- verification_status, confidence, last_verified_at
- knowledge_profile_id and publication_status

## Required tests and release criteria

- The same string can resolve to an administrative unit or a POI without record collision.
- A route's tour-page mention creates a candidate observation, not a verified POI.
- Repeated mentions across multiple sites increase discovery frequency but do not increase verification status by themselves.
- Tour itinerary text, pricing, images, and marketing copy are not copied into HDVIA knowledge profiles.
- Each published factual claim has independent evidence and a source timestamp.
- POIs with ambiguous or cross-commune geography remain unresolved/ multi-linked rather than being forced into one commune.
- Deduplication preserves distinct same-name entities in different localities.
- Crawling is bounded, respects access policies, rate limits, and configured cost budgets.
- Coverage dashboard reports domains reviewed, itinerary pages examined, unique place-name observations, candidate POIs, verified POIs, unresolved entities, and communes linked with evidence.

## Operating sequence

Pilot on a small representative set of domains first; validate extraction precision and legal/access boundaries; then expand in controlled batches to 100 domains. Reuse existing HDVIA acquisition, evidence, lineage, and promotion services rather than creating a second knowledge pipeline.


## Implementation boundary — Phase 1 pilot foundation

The code boundary in tour_reference_discovery.py accepts only a list of place-name strings. It rejects dictionaries and other structured payloads, so titles, context, snippets, prices and page text cannot enter the observation record. It currently builds and returns name-only observation rows; it does not persist them, fetch pages, or write knowledge records. The upstream page reader is not yet implemented. When added, it must process page text transiently and discard it immediately; it must not persist, cache, log, or forward page content. The module emits CANDIDATE_OBSERVATION / UNVERIFIED rows, limits one page to 200 names, and deduplicates normalized repeats only within the same source URL.

This is a safe observation-record foundation, not a completed crawler, 100-domain registry, POI canonical registry, or independent research pipeline. The next integration must connect a policy-compliant transient extractor to this name-only boundary and persist observations through the existing lineage/governance architecture. Never route page text through candidate_from_web().

## Audit bổ sung — luồng lấy trang và lưu cache (06/12/2026)

- `data_acquisition.fetch_url()` trả body trang cho caller; đây là primitive dùng chung, không được gọi trong luồng tham khảo tour.
- `candidate_from_web()` trích title/text, tạo digest từ URL + text và chuyển payload vào `LearningPipeline.ingest()`. Endpoint quản trị `/api/v1/data-acquisition/fetch` tiếp tục ghi `item["record"]` vào `warehouse_records`. Đây là đường lưu nội dung trang thật, vì vậy phải bị loại khỏi luồng tour.
- `SmartKnowledgeAcquirer._web_topic()` giữ title/snippet/page_title/extract trong `web_sources`. Hồ sơ Smart Knowledge có thể được lưu vào `smart_knowledge_cache.json` qua luồng self-healing. Không dùng nguồn tour tham khảo làm đầu vào cho `_web_topic()` hoặc cache hồ sơ.
- Đã thấy `app.py` dùng `traceback.print_exc()` ở một luồng xử lý khác; chưa có bằng chứng đây là logger của body tour. Chưa đủ bằng chứng để xác nhận toàn bộ reverse proxy/hosting telemetry không ghi body request/response.
- Header `Cache-Control: no-store` trong `app.py` chỉ áp dụng response của HDVIA; không chứng minh response body của website bên ngoài không bị lưu bởi caller/proxy.
- Dependencies hiện có không chứa thư viện NER chuyên dụng hoặc mô hình nhận diện địa danh offline. Vì vậy chưa thể tuyên bố đã có extractor tự động chính xác. Không gửi toàn văn trang sang dịch vụ AI bên ngoài hoặc API tính phí để bù thiếu này.
- Trạng thái audit: xác định được các đường lưu nội dung cần tránh; chưa hoàn tất kiểm tra log ở hạ tầng hosting; chưa có extractor transient và persistence name-only. Pilot crawler vẫn BLOCKED cho tới khi có extractor nội bộ/được duyệt, kiểm tra robots/điều khoản và test chứng minh body không thoát khỏi bộ nhớ xử lý.


## Quy tắc xử lý candidate trong HDVIA hiện tại — 06/12/2026

Đây là quy tắc an toàn cho giai đoạn tích hợp; không đồng nghĩa pipeline duyệt đã được triển khai.

1. Observation chỉ là bằng chứng rằng một tên xuất hiện trên một trang tham khảo. Nó không chứng minh POI tồn tại, tên là tên chính thức, vị trí, loại hình, tình trạng hoạt động hoặc đơn vị hành chính trực thuộc.
2. Không tạo bản ghi `destinations` mới chỉ từ `observed_place_name`: hợp đồng Core destinations bắt buộc `destination_id`, `slug`, `name`, `admin_id`, `province_code`, `type`, `overview`; observation tên-only không có đủ căn cứ để điền các trường này.
3. Khi có giao diện duyệt, chỉ cho phép người duyệt đối chiếu observation với bản ghi destination/admin đã tồn tại. Tự động gợi ý chỉ được dùng nếu tên chuẩn/alias khớp duy nhất trong tập bản ghi ACTIVE/PUBLISHED; mọi trường hợp 0 hoặc nhiều kết quả phải chuyển UNRESOLVED, không chọn theo thứ tự truy vấn.
4. Người duyệt phải xem tên quan sát, tên chuẩn, mã định danh, tỉnh/thành, nguồn tham chiếu và các kết quả trùng tên; quyết định APPROVE_MATCH / REJECT / NEEDS_REVIEW phải có actor, thời gian, lý do và phiên bản. Duyệt match chỉ bổ sung lineage/corroboration cho entity hiện hữu; không tự thêm mô tả, tọa độ, overview hoặc claim kiến thức.
5. Chỉ lineage được tạo sau quyết định duyệt mới có thể mang trạng thái ACTIVE/PUBLISHED. Observation gốc được giữ như lịch sử candidate; không đổi trạng thái bằng payload do client gửi. Cần transaction nguyên tử và audit bất biến để tránh entity được xác nhận nhưng thiếu lineage hoặc ngược lại.
6. Nguồn phải được xác thực với registry domain đã duyệt: source_company_id phải ánh xạ đúng domain; URL chỉ giữ scheme/host/path, bỏ query/fragment; từ chối domain không có trong registry, redirect ra domain ngoài danh sách và URL có credentials. Chưa có registry được xác minh thì không bật crawler/pilot.
7. Candidate observation không được đưa vào `DataCoreBridge.load_active()`, API data-warehouse công khai, tìm kiếm Hành Trình AI hoặc bất kỳ retrieval path nào trước khi có lineage hợp lệ và trạng thái publish.
8. Không lưu hoặc log body, title, snippet, itinerary, giá, ảnh, review, fingerprint hay nội dung trang. Nếu hosting/proxy telemetry chưa chứng minh không lưu body, tiếp tục giữ fetcher ở trạng thái tắt.

**Trạng thái:** Quy tắc quyết định đã được xác định từ schema Core và các luồng hiện có; route duyệt, registry xác minh domain, lineage promotion và kiểm thử end-to-end vẫn NOT IMPLEMENTED / NOT VERIFIED.
