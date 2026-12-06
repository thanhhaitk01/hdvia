from data_core_bridge import DataCoreBridge

def test_destination_alias_ambiguity_requires_consistent_parent():
    bridge=DataCoreBridge(lambda:None)
    graph={"destinations":[
        {"destination_id":"dst:a","name":"Điểm A","aliases":["Suối Tiên","Suối Tiên"],"province_code":"48","province_name":"Thành phố Đà Nẵng"},
        {"destination_id":"dst:b","name":"Điểm B","aliases":["Suối Tiên"],"province_code":"79","province_name":"Thành phố Hồ Chí Minh"}]}
    assert bridge.resolve_destination_ids([{"name":"Suối Tiên"}],graph)==[]
    assert bridge.resolve_destination_ids([{"name":"Suối Tiên","province_code":"48"}],graph)==["dst:a"]
    assert bridge.resolve_destination_ids([{"name":"Suối Tiên","province_code":"48","province_name":"Thành phố Hồ Chí Minh"}],graph)==[]
    assert bridge.resolve_destination_ids([{"name":"Điểm A","province_code":"79"}],graph)==[]

def test_destination_parent_context_and_duplicate_conflict():
    bridge=DataCoreBridge(lambda:None)
    graph={"administrative":[{"admin_id":"adm:48","code":"48","name":"Thành phố Đà Nẵng"}],"destinations":[
        {"destination_id":"dst:a","name":"Điểm A","admin_id":"adm:48"}]}
    assert bridge.resolve_destination_ids([{"place":"Điểm A","province_code":"48"}],graph)==["dst:a"]
    graph["destinations"].append({"destination_id":"dst:a","name":"Điểm A","province_code":"79"})
    assert bridge.resolve_destination_ids([{"name":"Điểm A","province_code":"48"}],graph)==[]
