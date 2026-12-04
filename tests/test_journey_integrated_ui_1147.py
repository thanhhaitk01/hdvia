from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
HTML=(ROOT/'templates/journey.html').read_text(encoding='utf-8')
BASE=(ROOT/'templates/base.html').read_text(encoding='utf-8')


def test_integrated_journey_timeline_surface():
    for token in ('THÔNG TIN TÍCH HỢP TRONG HÀNH TRÌNH','journey-timeline','journey-place-intel',
                  'Điểm nổi bật','Văn hóa','Lịch sử','Ẩm thực','journey-risk-list','journey-backup-list'):
        assert token in HTML


def test_integrated_journey_styles_are_loaded():
    assert 'hdvia-journey-unified.css' in BASE
    assert (ROOT/'static/hdvia-journey-unified.css').exists()
