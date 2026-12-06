"""Community visibility is distinct from consent to use content for AI."""
COMMUNITY_FROM = (
    " FROM knowledge_posts k JOIN users u ON u.id=k.user_id "
    "LEFT JOIN knowledge_policies p ON p.post_id=k.id "
)

def community_filter(role):
    # Published legacy posts retain their original public visibility; explicit
    # policy overrides it. Private posts are accessible only via admin review.
    return (
        "k.status='PUBLISHED' AND COALESCE(p.allow_community,1)=1 "
        "AND (COALESCE(p.visibility,'PUBLIC')='PUBLIC' "
        "OR (p.visibility='GUIDE_ONLY' AND ?='GUIDE') "
        "OR (p.visibility='PARTNER_ONLY' AND ?='PARTNER'))",
        (str(role or "").upper(), str(role or "").upper()),
    )

def community_posts(connection, role, query="", post_id=None):
    where, params = community_filter(role)
    sql = "SELECT k.*,u.name" + COMMUNITY_FROM + " WHERE " + where
    if post_id is not None:
        return connection.execute(sql+" AND k.id=?", (*params,post_id)).fetchone()
    if query:
        sql += " AND (k.title LIKE ? OR k.content LIKE ? OR k.place LIKE ?)"
        params += (f"%{query}%",)*3
    return connection.execute(sql+" ORDER BY k.id DESC LIMIT 100",params).fetchall()
