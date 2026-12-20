# HDVIA 1.0 · Dự thảo hợp đồng dữ liệu giao diện thích ứng

Hợp đồng này chuẩn bị kết nối giữa bộ não và **HDVIA Design System 1.0**. Giao diện nhận các phần nội dung theo đối tượng, việc người dùng muốn làm và phạm vi hội thoại. Cùng một đối tượng có thể xuất ra hồ sơ, hướng dẫn, bài thuyết minh hoặc phần liên quan trong một hành trình. Tên màn hình và bố cục PC/Mobile chờ đối chiếu với 11 màn hình trong bản thiết kế gốc đã duyệt. Dự thảo chỉ mô tả dữ liệu và tiêu chí nghiệm thu. [Bàn giao Giai đoạn 1–2](HDVIA_1_0_PHASE1_PHASE2_HANDOFF.md) · [Quy chuẩn kết quả công khai](HDVIA_PUBLIC_RESULT_CONTRACT.md)

## Đường kết nối kế thừa

1. **Nhận và giới hạn yêu cầu.** Luồng hội thoại xác thực phiên, đọc ngữ cảnh có chữ ký, phân giải định danh và chọn ý định chính theo câu hỏi. Chỉ mang theo chủ thể, ngày, chặng hoặc bản nháp trước đó khi tham chiếu đủ rõ và thuộc đúng phiên. Luồng hội thoại có thể định tuyến riêng cho đối tượng mới và giữ nguyên hành trình đã mở. [Hội thoại API](../app.py) · [Phạm vi hội thoại](../chat_context.py) · [Nhận diện đối tượng](../knowledge_recognition.py)
2. **Tạo kết quả có phạm vi.** Bộ não sử dụng tác vụ theo đối tượng, chủ đề, thời kỳ và ràng buộc của yêu cầu. Chuyên gia tri thức, Hành Trình AI, thuyết minh, ảnh và thời tiết tiếp tục dùng đường gọi hiện có. Nội dung chi tiết lấy từ các trường có cấu trúc và bản nháp đã qua điều kiện của chuyên gia. Nội dung đầy đủ và thiếu căn cứ đều giữ liên kết với phần câu hỏi tương ứng. [Lập và tổng hợp tác vụ tri thức](../knowledge_cognition.py) · [Cấu trúc nội dung](../response_structure.py) · [Bộ máy Hành Trình AI](../journey_engine/engine.py) · [Hồ sơ thuyết minh](../tour_briefing.py)
3. **Chiếu ra dữ liệu công khai.** Máy chủ chọn kiểu kết quả và danh sách các phần đủ điều kiện hiển thị. Giao diện dùng kiểu và dữ liệu của từng phần để bố trí, giữ liên kết nguồn, tình trạng xác minh và ghi công. Các ví dụ trong hợp đồng áp dụng cho mọi tên cùng kiểu và phạm vi. [Dữ liệu không gian hành trình hiện có](../journey_workspace_view.py) · [Quy chuẩn kết quả công khai](HDVIA_PUBLIC_RESULT_CONTRACT.md)

## Cấu trúc đề xuất

`adaptive_content` là trường bổ sung **đề xuất**, có hợp đồng riêng và chỉ gồm dữ liệu được phép hiện ra. Máy chủ tạo trường này từ kết quả có cấu trúc. Các loại nội dung là kiểu dữ liệu chung để giao diện có thể tổ hợp, kể cả khi một phản hồi chứa nhiều yêu cầu. Ví dụ thiếu nguồn dưới đây minh họa hợp đồng, chưa xác nhận đã phân giải món ăn ở phiên bản hiện hành.

```json
{
  "schema_version": 1,
  "kind": "FOOD_HISTORY",
  "subjects": [{"type": "FOOD", "label": "Mì Quảng"}],
  "scope": {"action": "FOOD_ORIGIN", "date": null},
  "sections": [{
    "key": "origin",
    "kind": "HISTORY",
    "state": "MISSING",
    "message": "Chưa có đủ căn cứ để xác nhận nguồn gốc của món này."
  }],
  "sources": []
}
```

| Trường | Hợp đồng đề xuất |
| --- | --- |
| `schema_version`, `kind` | Phiên bản dữ liệu và kiểu nội dung chính phục vụ yêu cầu. Kiểu thuộc một tập hữu hạn được hai bên hỗ trợ. Tên đối tượng là dữ liệu đầu vào. |
| `subjects` | Nhãn hiển thị, loại đối tượng và tham chiếu định danh công khai khi đã phân giải. Với tên trùng, chỉ đưa các lựa chọn cần thiết và ngữ cảnh phân biệt. Không gian hành trình giữ thứ tự điểm, kể cả khi điểm xuất hiện lại. |
| `scope` | Hành động được yêu cầu và thông tin lọc cần thiết, thí dụ chủ đề, khoảng thời gian, ngày trong tour, ngày lịch, điểm hoặc chặng. Các thuộc tính người nghe/thời lượng chỉ có khi liên quan tới bài nói. Phiên, quyền và khóa tra cứu được xử lý phía máy chủ. |
| `sections` | Mảng có thứ tự. Mỗi phần có `key`, `kind`, `state`, nội dung theo kiểu và tham chiếu nguồn khi thích hợp. Ví dụ phần nguyên liệu, bước chế biến, mốc tiểu sử, hoạt động trong ngày, cảnh báo hay bài nói. Phần thiếu có thông báo ngắn nếu người dùng đã yêu cầu hoặc cần thông tin để quyết định. |
| `sources` | Nguồn công khai đã qua lọc URL và quyền. Có tên nguồn, URL, mốc công bố hoặc cập nhật nếu đã biết. Ghi công và giấy phép đi cùng ảnh và bản đồ. Phần nào dùng nguồn nào phải xác định được. Tuyên bố hiện hành có khoảng hiệu lực hoặc ngày được đối chiếu. |

Trạng thái áp dụng cho từng phần, gồm thông tin đã đối chiếu, tư liệu tham khảo, ước tính, bản nháp, hồ sơ đã lưu, thiếu căn cứ hoặc mâu thuẫn. Giá trị giờ, giá, khoảng cách và thời lượng chưa xác định giữ `null` hoặc có thông báo ngắn. Mỗi số đo có đơn vị và căn cứ. Mã truy vết, hồ sơ ứng viên, quyền nguồn, khóa, nội dung kiểm thử và thông báo lỗi kỹ thuật ở phía máy chủ. Máy khách hiển thị dữ liệu công khai theo danh sách trường cho phép, kể cả khi lưu hoặc xuất kết quả. [Quy chuẩn kết quả công khai](HDVIA_PUBLIC_RESULT_CONTRACT.md)

## Sáu trường hợp thích ứng

| Yêu cầu | Kiểu và dữ liệu cần trả | Căn cứ và khi thiếu dữ liệu |
| --- | --- | --- |
| **Đại Nội Huế** | `DESTINATION_PROFILE`. Hiện hồ sơ đúng di tích với giới thiệu, các chủ đề đã đối chiếu, thuận tiện tham quan và ảnh đã xác minh khi có. Chọn lịch sử, kiến trúc, dịch vụ hoặc thời tiết theo điều người dùng hỏi tiếp. | Gắn bài viết, ảnh, bản đồ và giờ tham quan đúng định danh. Dữ liệu giá/giờ hiện hành cần nguồn có thẩm quyền còn hiệu lực. Khung giá vé hay giờ chưa xác nhận có trạng thái riêng. |
| **Nguyễn Du** | `PERSON_PROFILE`. Hiện phạm vi tiểu sử, sự nghiệp, tác phẩm, quan hệ và mốc thời gian khi được ghi nhận. Quan hệ với địa danh để ở phần liên quan có căn cứ. | Định danh nhân vật trước khi chọn chi tiết. Nếu người dùng hỏi về đền, khu lưu niệm hoặc phường cùng tên, phân giải một đối tượng địa lý riêng. Mốc hoặc quan hệ mâu thuẫn được ghi rõ phạm vi chưa xác minh. |
| **Cách làm mì Quảng** | `FOOD_PREPARATION`. Cùng định danh món ăn nhưng chọn bước chế biến. Giữ thứ tự, nguyên liệu, lượng và đơn vị, khẩu phần, thời gian theo biến thể nếu nguồn hỗ trợ. | Dùng bằng chứng chế biến và nguyên liệu đúng biến thể. Nếu chỉ có danh sách thành phần thì hiện phần đó, ghi rõ các bước chưa đủ căn cứ. Cách gọi `cách làm` và `cách chế biến` cần đến cùng tác vụ chế biến. |
| **Nguồn gốc mì Quảng** | `FOOD_HISTORY`. Chọn lịch sử và văn hóa ẩm thực, vùng hoặc cộng đồng, câu chuyện, mốc có nguồn và mức độ chắc chắn. | `topic:26/origin` và căn cứ văn hóa đúng món. Tách tư liệu lịch sử, ghi nhận về truyền thống và giai thoại. Khi chỉ biết vùng, giữ mô tả theo phạm vi vùng. Khi thiếu năm, để trống năm. |
| **Thuyết minh về mì Quảng** | `GUIDE_SCRIPT`. Trả bài nháp có mở, thân, kết, căn cứ từng đoạn, nhãn giai thoại, thời lượng, nhóm khách và chế độ kể khi có yêu cầu. | Dùng chuyên gia thuyết minh trên cùng định danh món ăn và chủ đề có căn cứ. Khi thiếu dữ kiện trọng tâm, giữ bản nháp có giới hạn hoặc nêu phần cần bổ sung. Yêu cầu sửa bài trong cùng phiên phải kiểm lại định danh, nguồn và đúng yêu cầu sửa. |
| **Lịch trình nhiều ngày** | `JOURNEY_WORKSPACE`. Hiện ngày → điểm → chặng, lịch gốc hoặc lịch đề xuất, hoạt động, km/phút có căn cứ, dự báo, dịch vụ, cảnh báo, phương án dự phòng và liên kết tư liệu thuyết minh. | Thời tiết đúng ngày và điểm. Kiểm cảnh báo còn hiệu lực. Địa giới đúng chặng và chiều. Giữ lựa chọn loại trừ và phần thời gian chưa rõ. Mỗi phương án thay thế chỉ là đề xuất có điều kiện khi chưa chốt. |

### Kết quả rà soát phiên bản hiện hành

Thăm dò nhận diện, ý định và kế hoạch tra cứu cục bộ trên `ec33f9e` với view tri thức rỗng và chặn socket. Đây là kiểm tra định tuyến, chưa đo mức đầy đủ nội dung.

- `Đại Nội Huế` được phân giải thành di tích `Đại Nội` nhưng ý định cấp đầu là `GENERAL_QA`. Khi chỉ có tên, phép chiếu hồ sơ cần nhìn loại đối tượng và yêu cầu tra cứu, kể cả khi bộ nhận diện ý định trả nhãn chung. `Nguyễn Du` được phân giải thành `PERSON` và có truy vấn `topic:15`.
- Ba cụm về mì Quảng chưa phân giải thành định danh `FOOD` trong registry được thăm dò. Với định danh món ăn giả lập để kiểm riêng tầng lập tác vụ, `Cách làm` vẫn đến `topic:26`, `Cách chế biến` đến `topic:26/food_preparation`, `Nguồn gốc` đến `topic:26/origin`, và `Thuyết minh` chọn hành động `GUIDE_SCRIPT`. Cần kiểm lại định danh món, đồng nghĩa của yêu cầu chế biến và các trường đầu ra có cấu trúc trước khi nghiệm thu ba ví dụ này.
- Ứng viên sau rà soát nhận `cách làm` là yêu cầu chế biến khi món đã có định danh `FOOD`. Ca tách nguồn gốc và chế biến xác nhận hai phần dùng hai nhóm dữ kiện riêng. Định danh mì Quảng trong registry và phép chiếu công khai theo hợp đồng này vẫn cần kiểm định. [Đối chứng giả lập](../qa_candidate_tests/test_specialist_intelligence_holdout.py)
- Câu yêu cầu lập lịch trình ba ngày vào nhánh `ITINERARY`. Dữ liệu của `workspace` hiện hỗ trợ các trường hiển thị chọn lọc, còn nội dung hoạt động, `time_budget` và thuyết minh nằm rải trong kết quả chuyên gia. Phép chiếu thích ứng cần ưu tiên `subjects` cho nhân vật/món ăn và dữ liệu thời tiết đã đối chiếu ngày. `build_unified_view` hiện tạo `entities` chủ yếu từ địa danh, coi danh sách dự báo có dữ liệu là `LIVE` và còn kèm `trace`, nên cần một phép chiếu công khai chọn trường trước khi dùng cho hợp đồng mới. [Tác vụ tri thức](../knowledge_cognition.py) · [Khung tổng hợp hiện hành](../unified_tourism_intelligence_view.py) · [Phép chiếu workspace](../journey_workspace_view.py)

## Ưu tiên, làm rõ và tương thích

- Yêu cầu hiện tại chọn tác vụ chính. Từ khóa địa danh trong câu thuyết minh không biến thành yêu cầu định tuyến. Lịch trình mới mở phạm vi mới. Câu hỏi đủ rõ về ngày trong hành trình đã lưu dùng đúng quyền phiên và ngày. Khi nhiều đối tượng hoặc phạm vi có thể khớp, trả lựa chọn làm rõ trước khi chọn nội dung.
- Cảnh báo chính thức còn hiệu lực được ưu tiên trong phạm vi ngày và điểm liên quan. Giữ lịch gốc, lý do giữ, điều kiện kiểm lại và phương án được phép đề xuất. Dự báo một phần, ngày thiếu số liệu hoặc hết hạn cần nhãn riêng. Một lần đọc thiếu bản tin chưa đủ để xác nhận an toàn.
- Dữ liệu bền vững theo định danh và kỳ. Tiện ích, ảnh, địa giới theo kỳ và giao thông có kiểm tra quyền và hiệu lực riêng. Ảnh chỉ xuất khi qua cổng nhận dạng, URL, giấy phép và ghi công. Lượt xem lại loại dữ liệu đã thu hồi và giữ nhãn lưu trữ cho tư liệu lịch sử còn được phép sử dụng.
- Mở rộng theo cách bổ sung. Client 1.0 tiếp tục đọc các trường hiện có như `answer`, `context_token`, `answer_basis`, `workspace` và `replace_workspace`. Client mới đọc `adaptive_content` khi hỗ trợ đúng phiên bản, dùng câu trả lời hiện có khi trường mới vắng hoặc kiểu chưa được hỗ trợ. Theo dõi riêng các trường của `result` mà client cũ đang sử dụng để bảo toàn hợp đồng khi chuyển sang danh sách trường công khai. [Phản hồi hội thoại](../app.py) · [Quy chuẩn kết quả công khai](HDVIA_PUBLIC_RESULT_CONTRACT.md)

## Kiểm định liên kết hành trình, nguồn và thuyết minh

Các tình huống dưới đây giữ hợp đồng của Giai đoạn 2 khi nối vào giao diện. Thử với fixture đã có trước, sau đó đối chiếu với nguồn thật được cấp quyền khi nghiệm thu đúng giai đoạn. Mỗi kết quả ghi rõ phiên bản, chuỗi định danh theo thứ tự, ngày, phương tiện, nguồn và loại căn cứ.

| Ca kiểm định | Điều kiện đạt |
| --- | --- |
| Tour gốc nhiều ngày có chặng đường bộ, đường thủy và điểm lặp | Các ngày, giờ, điểm và phương án giữ nguyên. Chặng đường bộ đúng hai đầu và chiều mới có đường trên bản đồ. Hai điểm cùng tên hoặc phương tiện khác đường bộ giữ yêu cầu xác nhận. Giờ và km ước tính có nhãn. Hoạt động đồng thời không cộng hai lần và phương án loại trừ không nhập vào tổng. |
| Thiếu, sai chiều, đổi hình học hoặc ngắt một phần nguồn | Ghim đúng định danh hai đầu, dấu băm hình học, bản địa giới theo kỳ và gói tile nếu cấu hình. Giữ thứ tự địa giới, kể cả mã lặp khi quay trở lại. Dữ liệu chưa đối chiếu chỉ ở dạng tham khảo. Hình học hợp lệ nhưng sai hai đầu loại biên nhận tuyến, trạng thái ước tính cục bộ được tách rõ. |
| Cảnh báo ngày 2, dự báo thiếu điểm hoặc sai ngày ở ngày 3 | Bản tin có nguồn và hiệu lực chỉ hiện ở đúng phạm vi. Dự phòng ưu tiên hướng dẫn chính thức, giữ điều kiện cần xác nhận. Ngày thiếu dự báo giữ yêu cầu kiểm lại và không tự chọn dịch vụ thay thế. Giờ mở cửa, khách sạn và thời gian nối chuyến kiểm theo nguồn riêng. |
| Chọn tư liệu thuyết minh theo điểm, theo tuyến và theo đoàn | Khu vực, điểm dừng và dữ kiện lấy đúng đối tượng của ngày/chặng đã chọn. Nguồn, giấy phép và ghi công đóng cùng phần nội dung. Chỉ dùng địa giới đã đối chiếu cho chặng có chứng cứ. Điểm tham khảo gần tuyến và dữ kiện ở hai đầu có nhãn riêng. Giữ phân biệt sự kiện và giai thoại, nhãn bài nháp, người nghe, thời lượng và cách kể. |
| Đổi ngày, rút gói đã duyệt, sửa yêu cầu hoặc dùng phiên khác | Hội thoại tính lại phạm vi ngày và nguồn hiện hành. Địa giới và nguồn của chặng bị rút biến mất khỏi lượt xem lại. Câu hỏi phiên khác hoặc tên trùng yêu cầu làm rõ. Phản hồi công khai và phần xuất tài liệu cùng qua danh sách trường cho phép. |

Ứng viên Giai đoạn 2 đã có kiểm thử API giả lập cho tour nhiều ngày, hai đầu chặng, cảnh báo, dự phòng, nguồn thuyết minh và thu hồi. Để đóng nghiệm thu chuyên ngành, người điều hành đối chiếu từng chặng với một chương trình được cấp quyền và nguồn độc lập. HDV đọc thử, chấm mù độ chính xác, chiều sâu, thời lượng và khả năng dùng lời dẫn. Cần bản thiết kế gốc đã chốt để kiểm từng màn hình PC/Mobile. Phần kiểm nguồn thật, giao diện và vận hành giữ HOLD trong đợt chuẩn bị này. [Kiểm thử luồng Journey và nguồn](../tests/test_phase2_journey_evidence_flow.py) · [Hợp đồng bản đồ và tuyến](HDVIA_1_0_MAP_ROUTE_HANDOFF.md) · [Handoff và cổng chuyên ngành](HDVIA_1_0_PHASE1_PHASE2_HANDOFF.md)
