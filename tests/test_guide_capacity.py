import pytest
from guide_capacity import capacity_reply


@pytest.mark.parametrize("unit", ["nhóm", "tốp", "bàn"])
@pytest.mark.parametrize("total,cap", [(1, 10), (7, 3), (19, 9), (120, 12), (451, 36)])
def test_balanced_minimum(unit, total, cap):
    result = capacity_reply(f"Đoàn {total} người cần mấy {unit}, tối đa {cap} khách mỗi {unit}?")
    n = (total + cap - 1) // cap
    low, remainder = divmod(total, n)
    assert f"ít nhất {n} {unit}" in result and f"{n - remainder} {unit} {low} người" in result
    if remainder:
        assert f"{remainder} {unit} {low+1} người" in result


@pytest.mark.parametrize("q,total,expected", [
    ("Chia nhóm tối đa 8 người thì cần mấy nhóm?", 35, "5 nhóm 7 người"),
    ("Mỗi bàn 9 người, nên đặt mấy bàn?", 19, "1 bàn 7 người và 2 bàn 6 người"),
    ("24 khách, 1 HDV và 1 tài xế cùng ăn. Bàn 8 người, cần bao nhiêu bàn?", 4, "4 bàn cho 26 người"),
    ("Đoàn 39 khách + 2 hướng dẫn viên, 10 người/bàn. Đặt mấy bàn?", None, "5 bàn cho 41 người"),
    ("Đoàn 31 thành viên, mỗi nhóm không quá 6 người. Chia sao?", None, "6 nhóm cho 31 người"),
    ("Tính số bàn cho 22 người thêm 4 khách, mỗi bàn có 8 ghế.", None, "4 bàn cho 26 người"),
])
def test_supported(q, total, expected):
    assert expected in capacity_reply(q, {"guests": total})


@pytest.mark.parametrize("q", [
    "Đoàn 37 khách, 2 HDV. Đặt bao nhiêu bàn 9 người?",
    "Chia 13 khách + 1 tài xế không ăn, mỗi bàn 7 người?",
    "Đoàn 31 người gồm 2 trẻ em, chia nhóm tối đa 6 người",
    "Chia 22 khách, 1 HDV và tài xế, mỗi bàn 8 ghế?",
    "20 khách và 3 trẻ chia nhóm tối đa 8 người",
    "Ngày 12/04, 25 khách mấy bàn 8 người?",
    "5 bàn 6 người đã gồm 2 khách. Cần đặt thêm mấy bàn?",
    "Đoàn 18 khách chia nhóm tối đa 0 người",
    "Đoàn 14 khách chia nhóm từ 4 đến 5 người",
    "Đoàn 13 khách, tổng tiền đặt mấy bàn 9 người?",
    "Chia 12 khách thành nhóm 4 người hoặc 6 người",
    "Đoàn 24 khách chia nhóm tối đa 8 người, một khách bất tỉnh",
    "20 khách chia 3 nhóm và 2 bàn, mỗi bàn tối đa 10 người",
    "21 khách chia nhóm tối đa 6 người, xe 35 chỗ",
    "Chia 0 khách mỗi nhóm 3 người",
    "Chia 21 người mỗi bàn 2.5 khách",
])
def test_declines_ambiguity(q):
    assert capacity_reply(q, {"guests": 15}) is None


def test_spare_seats():
    assert "dư 5 chỗ" in capacity_reply("Đặt mấy bàn cho 43 khách, mỗi bàn 8 người?")
    assert "Vừa đủ chỗ" in capacity_reply("Đặt mấy bàn cho 48 khách, mỗi bàn 8 người?")


@pytest.mark.parametrize("q", [
    "Đoàn -12 khách cần mấy bàn 8 người?",
    "20 khách + 1 lái xe ăn ngoài, chia mấy bàn 10 người?",
    "Cần mấy bàn 8 người cho ít nhất 19 khách?",
])
def test_unbounded_and_negative(q):
    assert capacity_reply(q) is None
