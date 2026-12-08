# Google Maps companion — HDVIA Maps

Status: implemented, disabled by default. No billing configuration or API key created. No paid API enabled.

- Maps URLs: search by selected validated HDVIA coordinates and directions to that point. No key required.
- Maps Embed API: separate on-demand roadmap/satellite iframe; unlimited no-cost requests under the current published policy. Requires Cloud billing and API key, which are not provisioned by HDVIA.
- No Google tiles, geocoding, route computation or Places APIs. No extraction, storage, blending or republishing of Google map content. HDVIA route/coordinate analysis stays independent.

Review before activation:
1. Review the current terms and both Google URL and Embed display on desktop/iOS/Android, in Vietnamese locale, across mainland Vietnam and the East Sea, including Hoàng Sa and Trường Sa at multiple zoom levels. The region parameter alone does not prove acceptable display. External Maps URLs can reflect a user's own locale.
2. Only after successful review set HDVIA_GOOGLE_MAPS_REVIEWED=1. Default unset is disabled.
3. Optional iframe additionally needs HDVIA_GOOGLE_EMBED_REVIEWED=1 and HDVIA_GOOGLE_EMBED_KEY. Use a dedicated browser-visible key restricted to Maps Embed API and exact HDVIA HTTPS referrers; never use a server or OAuth secret. Owner must authorize billing setup separately. Do not enable paid SKUs.
4. User chooses a destination and confirms before sending coordinates to Google; no location collection by HDVIA in this feature. Unset flags to disable. No automatic fallback.

Official references:
https://developers.google.com/maps/documentation/urls/get-started
https://developers.google.com/maps/documentation/embed/usage-and-billing
https://developers.google.com/maps/documentation/embed/quickstart
https://developers.google.com/maps/documentation/embed/embedding-map
