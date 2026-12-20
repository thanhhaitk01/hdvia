# HDVIA source admissibility, 20 December 2026

The `fb97b556` registry has **50 source IDs** and **15 ordinary connector IDs**. Its legacy policy labels are 12 automatic, 8 limited, 29 discovery/review and 1 manual. The deduplicated reference catalogue has 54 held locators. The exact-location policy file has 11 rows: six noncommercial-service holds, three open-data import candidates, one limited service and one asset-level review. Six separately listed hosts and their subdomains are blocked from automatic collection. Each exact-location row grants zero collection, claim-verification and publication permissions. The repository contains prior scoped approvals and receipts for particular operations. The registry count does not measure approved production integrations.

## Source ranking

Rank 1 is a competent primary record for its exact subject and period. Rank 2 is structured or attributable evidence that still requires source-specific verification. Rank 3 supplies discovery, model output, or asset metadata with material limitations. Rank 4 is manual or blocked for automatic collection. Ranks apply to the use in the table. The numeric values are the existing registry routing weights.

| Registry ID | Rank / weight | Use and current boundary |
| --- | --- | --- |
| `vn_government_province_directory` | 1 / .97 | Government directory for province-to-portal bindings. Fixed rotation lane retains links, with its own scope and access checks. |
| `vn_nso_admin_history` | 1 / .97 | Administrative codes and dated units. Bind legal effective dates, version and exact level. Discovery/review. |
| `vn_designated_monuments` | 1 / .97 | Issuing authority for designation decisions. Require the exact decision, subject and historical territory. Discovery/review. |
| `vn_intangible_heritage_inventory` | 1 / .97 | Register for dated designations. Existing narrow retained-data authority lane covers recorded metadata. Publisher category, present territory and operating status need separate evidence. |
| `vietnam_heritage_database` | 1 / .97 | Competent publisher for its specific record. Record, date, scope and rights require review. |
| `vietnam_statistics_yearbooks` | 1 / .97 | Official dated statistical definitions and values. Preserve administrative vintage and reporting year. Discovery/review. |
| `vietnam_admin_boundary_portal` | 1 / .97 | Candidate official boundary reference. Check actual effective dataset and written API access scope. |
| `vietnam_spatial_data_portal` | 1 / .97 | Candidate official spatial dataset. Version, rights, scope and actual endpoint remain held. |
| `vietnam_basemap_portal` | 1 / .97 | Official cartographic reference. Dataset terms, vintage and release review are required. |
| `vietnam_official_weather_bulletins` | 1 / .97 | Vietnamese weather and warning authority. Verify issue/expiry, units and exact locality. RSS/product automation remains held. |
| `vietnam_disaster_monitoring` | 1 / .97 | Published hazard notice for the named extent and effective period. Missing data establishes no safety conclusion. |
| `vietnam_landslide_flood_warning` | 1 / .97 | Official warning evidence for its exact locality and times. Operational connector and reuse remain held. |
| `unesco_world_heritage_list` | 1 / .97 | Primary UNESCO inscription and criteria for the named property. World Heritage Centre syndication and asset terms apply. |
| `unesco` | 2 / .98 | Dataset-specific UNESCO Datahub candidate. Shares lineage with World Heritage Centre. No ordinary connector or catalog-wide license was verified. |
| `vn_state_archives` | 2 / .97 | Primary records may rank 1 once exact item, access, transcription and rights are checked. |
| `vn_vietphap_archives` | 2 / .97 | Archival finding aid, with the same source family as the state archives. Review actual record. |
| `vn_national_history_museum` | 2 / .97 | Issuer for its own inventory and provenance records. Verify item, custody date and image rights. |
| `vn_national_library` | 2 / .97 | Catalogue and edition metadata. Rights and authorship attach to the individual item. |
| `vn_hannom_library` | 2 / .97 | Catalogue and manuscript lead in the national-library family. Verify translation and edition. |
| `vn_institute_history` | 2 / .97 | Institutional scholarship. Check author, method, publication and underlying primary documents. |
| `vn_ethnology_religion_institute` | 2 / .97 | Scoped and dated research. Verify the claim and community scope against the actual study. |
| `wikidata` | 2 / .96 | CC0 structured entities, qualifiers and references. Reconcile identity and original evidence; file links carry their own terms. |
| `openstreetmap` | 2 / .90 | Contributions support mapped feature candidates under ODbL. The ordinary search adapter calls public Nominatim, whose service policy applies separately. |
| `overpass_osm` | 2 / .90 | Bounded POI discovery from the same OSM data family. Public instance limits and ODbL apply. |
| `geonames` | 2 / .88 | Alternate place identifiers and coordinates. Review exact dataset/foreign licenses and web service account terms. No ordinary connector. |
| `rest_countries` | 2 / .82 | General country metadata. Existing adapter targets a particular API version whose continued service terms remain unverified. |
| `open_data_tourism` | 3 / .98 | Official tourism portal/resource lead. Confirm exact dataset and license before use. No ordinary connector. |
| `vietnam_tourism_platform` | 3 / .98 | Institutional destination and media discovery. Record and asset rights require separate review. |
| `vietnam_tourism_database` | 3 / .97 | Official directory with published and self-registered entries. Verify operator, exact property, current status and date independently. |
| `vn_cmap_cultural_map` | 3 / .97 | Candidate cultural event and place catalogue. Verify occurrence, exact entity, access and reuse. |
| `vn_moit_locality_directory` | 3 / .97 | Leads for local economic and craft reporting. Review linked publisher and precise claim. |
| `vietnam_cultural_atlas` | 3 / .97 | Cultural discovery. Review exact identity, dates, provenance and each asset. |
| `met_norway_locationforecast` | 3 / .97 | Model forecast with documented access conditions. HDVIA has an offline preview; no live adapter grant. |
| `open_meteo` | 3 / .95 | Model forecast with a free-service noncommercial restriction. Data attribution and hosted product use require separate review. |
| `open_meteo_geocoding` | 3 / .95 | Coordinate and name matching candidates; separately verify service use and exact identity. |
| `open_meteo_air_quality` | 3 / .94 | Model air-quality data with the same service restriction. Preserve timestamps, scale and units. |
| `open_meteo_marine` | 3 / .94 | Marine model data with the same service restriction. Keep forecast geography and official warning authority explicit. |
| `wikimedia_commons` | 3 / .94 | File metadata discovery. Confirm each file’s identity, uploader/creator rights and license before publication. |
| `wikipedia` | 3 / .92 | Attributable article and reference discovery. Check exact revision, original citation and text reuse scope. |
| `wikimedia_vi` | 3 / .92 | Legacy alias of the same Vietnamese Wikipedia endpoint. Counts as the same source family. |
| `osrm` | 3 / .92 | Route estimates depend on the map and profile. Public demo access, attribution and current road conditions require separate review. |
| `openverse` | 3 / .90 | Media search metadata. Verify original hosting page, rights and attribution; Wikimedia-origin hits share lineage with Wikimedia. |
| `nominatim_osm` | 3 / .90 | Public geocoder for bounded lookups. Recurring/systematic workloads have separate restrictions. Same OSM data family. |
| `crossref_scholarly_metadata` | 3 / .90 | Bibliographic index and DOI resolution. Scope to metadata; publisher and article rights govern full text. |
| `wikivoyage` | 3 / .88 | Attributable collaborative guide. Verify operational details and exact revision; Wikimedia lineage and text/asset license requirements apply. |
| `opentripmap` | 3 / .82 | Keyed POI discovery. Dataset ODbL tag does not establish API entitlement or media rights. |
| `traveltype` | 3 / .78 | Dataset discovery only. Document license and source lineage require review. |
| `sunrise_sunset` | 3 / .70 | Computed times, bounded free API and required visible attribution. Verify local date and timezone. |
| `google_cse` | 3 / .65 | Explicit opt-in search metadata. Credential and spend review apply; target document access is separate. |
| `khamphadisan` | 4 / .72 | Manual place-name leads only under repository policy. Article text, photography and automated acquisition are held. |

| Host blocked from automatic collection | Rank | Reason |
| --- | --- | --- |
| `vietnam.travel` | 4 | Vietnam tourism portal grants personal noncommercial viewing and restricts scraping, republication and modification without written consent. Its industry resource pack is noncommercial and unmodified with specified credit. [Portal terms](https://vietnam.travel/term-conditions/) · [Resource terms](https://vietnam.travel/things-to-do/vietnam-resources-travel-industry/) |
| `booking.com` | 4 | Customer terms require prior express written permission for automated use of the platform. [Booking terms](https://www.booking.com/content/terms.html) |
| `agoda.com` | 4 | Platform terms restrict extraction and require express written permission for automated access or copying. Listed travel prices are dynamic. [Agoda terms](https://www.agoda.com/info/termsofuse.html) |
| `tripadvisor.com` | 4 | Published terms restrict automated extraction and redistribution absent permission. Reviews are market leads. [Tripadvisor terms](https://tripadvisor.mediaroom.com/us-terms-of-use) |
| `vietravel.com` | 4 | Existing market-source block. A privacy page was available; automated collection and content-reuse grants were unverified. |
| `saigontourist.net` | 4 | Existing market-source block. The public homepage was available; automated collection and content-reuse grants were unverified. |

## Provider terms and remaining evidence

- **Vietnamese government and tourism**. Official authority is bound to the publisher, record, date and jurisdiction. A directory link, the ability to view a record, or permissive robots rules supplies no license to copy, transform, or publish an article or asset. Government and tourism catalogues stay in their existing discovery or fixed reviewed scopes pending the exact dataset/access decision. [Government province directory](https://chinhphu.vn/thong-tin-tinh-thanh) · [Government digital data decree record](https://vanban.chinhphu.vn/?pageid=27160&docid=199754) · [Vietnam tourism database](https://csdl.vietnamtourism.gov.vn/)
- **Weather**. NCHMF offers its RSS feeds without charge to individuals and nonprofits, requires attribution and reserves the right to require cessation. Open-Meteo limits its free hosted APIs to noncommercial use; CC BY 4.0 data conditions are separate. MET Norway’s forecast data licensing permits reuse under published conditions. Its service requires an identifying client, responsible caching and conditional requests, credit with a license link and change indication where applicable. Each forecast's time, area, units and model output scope remain part of the review. [NCHMF RSS terms](https://nchmf.gov.vn/Kttvsite/vi-VN/1/homerss.html) · [Open-Meteo terms](https://open-meteo.com/en/terms) · [MET Norway terms](https://api.met.no/doc/TermsOfService) · [Forecast documentation](https://api.met.no/weatherapi/locationforecast/2.0/documentation) · [MET Norway license](https://api.met.no/doc/License)
- **UNESCO**. Datahub availability signals candidate datasets. Check the exact dataset’s terms before importing or publishing. The World Heritage Centre requires written permission for specified noncommercial syndication, prohibits scraping material outside the syndication offer, and distinguishes publisher materials from third-party assets. Check each property’s media and attribution obligations separately. [UNESCO Datahub](https://data.unesco.org/pages/home/) · [World Heritage Centre terms](https://whc.unesco.org/en/disclaimer/) · [Syndication](https://whc.unesco.org/en/syndication/)
- **Wikimedia**. The API policy requires identification, provider throttling compliance and compliance with content licenses on republication. For Wikipedia and Wikivoyage text, verify the article revision and applicable license, credit contributors, mark modifications and apply share-alike terms when distributing adaptations. Wikidata CC0 applies to structured namespaces and does not clear linked works. Commons requires file-specific checks for attribution, license, derivative conditions and additional rights. [API policy](https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_API_Usage_Guidelines) · [Wikimedia terms](https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use) · [Wikivoyage copyleft](https://en.wikivoyage.org/wiki/Wikivoyage:Copyleft) · [Wikidata licensing](https://www.wikidata.org/wiki/Wikidata:Licensing) · [Commons reuse](https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia/en)
- **Openverse**. Use its documented API and limits. Its terms prohibit scraping the catalog and require respect for original host terms. The catalog does not verify each license or generated attribution. Match the original asset and creator, determine whether commercial use and edits are permitted, and check derivative and credit conditions and third-party rights before any publication. [Openverse service terms](https://docs.openverse.org/terms_of_service.html) · [About Openverse](https://openverse.org/about) · [API throttling](https://docs.openverse.org/api/reference/authentication_and_throttling.html)
- **OSM ecosystem**. ODbL requires attribution and can impose share-alike on distributed adapted databases. Nominatim public API limits are application-wide, require identification and caching, and forbid systematic queries. Its periodic-job treatment and four-per-minute limit for regularly run scripts apply even when an individual request is bounded. HDVIA has multiple callers, so independent process sleeps supply no proof of combined compliance. A route demo or third-party API needs its own current usage and attribution review. [OSM data terms](https://www.openstreetmap.org/copyright/en) · [Public Nominatim policy](https://operations.osmfoundation.org/policies/nominatim/) · [OSRM demo policy](https://github.com/Project-OSRM/osrm-backend/wiki/Api-usage-policy)

Policy pages were consulted as read-only references. HDVIA collection, operational writes, data import, derivative publication and media approval were outside this review. The national tourism database home page closed the connection during the direct check, so its page-specific access and reuse terms remain unverified. Exact future release needs a reviewed publisher/dataset scope and allowed service purpose, an enforceable budget and access policy, publisher and field provenance, and a separate publication decision.
