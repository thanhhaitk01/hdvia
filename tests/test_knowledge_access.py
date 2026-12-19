import sqlite3
from knowledge_access import community_posts

def test_visibility_and_search_and_detail_share_same_rules():
    db=sqlite3.connect(":memory:")
    db.executescript("""
        CREATE TABLE users(id INTEGER PRIMARY KEY,name TEXT);
        CREATE TABLE knowledge_posts(id INTEGER PRIMARY KEY,user_id INTEGER,title TEXT,content TEXT,place TEXT,status TEXT);
        CREATE TABLE knowledge_policies(post_id INTEGER PRIMARY KEY,visibility TEXT,allow_ai INTEGER,allow_community INTEGER);
        INSERT INTO users VALUES(1,'Guide');
    """)
    for i in range(1,8):
        db.execute("INSERT INTO knowledge_posts VALUES(?,1,'topic','details','place',?)",(i,'PENDING_REVIEW' if i==7 else 'PUBLISHED'))
    db.executemany("INSERT INTO knowledge_policies VALUES(?,?,?,?)",[(2,'PUBLIC',0,1),(3,'GUIDE_ONLY',0,1),(4,'PARTNER_ONLY',0,1),(5,'PRIVATE',1,1),(6,'PUBLIC',1,0)])
    for role,visible in [('USER',{1,2}),('GUIDE',{1,2,3}),('PARTNER',{1,2,4}),('ADMIN',{1,2})]:
        assert {r[0] for r in community_posts(db,role)}==visible
        assert {r[0] for r in community_posts(db,role,'topic')}==visible
        assert {i for i in range(1,8) if community_posts(db,role,post_id=i)}==visible
    db.close()

def test_routes_apply_shared_policy_without_raw_chat_audit():
    from pathlib import Path
    source=(Path(__file__).resolve().parents[1]/'app.py').read_text(encoding='utf-8')
    listing = source.split("def knowledge():", 1)[1].split("def knowledge_write():", 1)[0]
    assert 'role = effective_role(current_user())' in listing
    assert 'community_posts(c, role, q)' in listing
    assert 'community_posts(c,effective_role(current_user()),post_id=post_id)' in source
    assert 'log(user["id"], "CHAT_MESSAGE", "CONVERSATION", None, message[:240])' not in source
