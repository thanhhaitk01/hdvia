import json

import pytest

from test_conversation_issue59 import chat


@pytest.mark.parametrize('lookup', [
    'Ngày xưa tuyến phố nào có chợ ở Hội An?',
    'Hôm nay tại Huế có cho mượn thiết bị thuyết minh không?',
    'Ở Đà Lạt bây giờ có quy định mới về phân loại rác không?',
])
def test_lookup_does_not_replace_saved_work_even_with_token(chat, lookup):
    hd, create_user = chat
    uid, post = create_user('existing-save')
    tour = post('Lập lịch trình tham quan Đà Nẵng 2 ngày.')
    assert tour['replace_workspace'] and len(tour['result']['days']) == 2
    assert tour['result'].get('journey_status') == 'PREPARED'
    original_id = tour['workspace']['journey_id']
    lookup_reply = post(lookup, tour['context_token'])
    assert not lookup_reply['replace_workspace'] and not lookup_reply['result'].get('days')
    assert not lookup_reply['workspace'].get('days') and not lookup_reply['workspace'].get('journey_id')
    c = hd.db()
    try:
        stored = c.execute('SELECT id,result_json FROM journeys WHERE user_id=?', (uid,)).fetchall()
    finally:
        c.close()
    assert len(stored) == 1 and stored[0]['id'] == original_id
    guid = json.loads(stored[0]['result_json'])
    assert len(guid['days']) == 2 and guid.get('journey_status') == 'PREPARED'
    again = post('Ngày 2 đi đâu?', lookup_reply['context_token'])
    assert 'Ngày 2' in again['answer'] and not again['replace_workspace']
