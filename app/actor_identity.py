"""Reversible group membership. Actor credits always retain their original owner."""
from .studio_common import StudioError, audit, require_confirmation


def install(con):
    con.executescript("""
        BEGIN IMMEDIATE;
        CREATE TABLE IF NOT EXISTS actor_fusions (
            member_id INTEGER PRIMARY KEY REFERENCES actors(id) ON DELETE CASCADE,
            primary_id INTEGER NOT NULL REFERENCES actors(id) ON DELETE CASCADE,
            CHECK(member_id<>primary_id)
        );
        CREATE INDEX IF NOT EXISTS ix_actor_fusions_primary ON actor_fusions(primary_id);
        CREATE TABLE IF NOT EXISTS actor_fusion_display (
            actor_id INTEGER PRIMARY KEY REFERENCES actors(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            portrait_id INTEGER NOT NULL REFERENCES actors(id) ON DELETE CASCADE
        );
        CREATE VIEW IF NOT EXISTS actor_identity_map AS
            SELECT a.id AS member_id,COALESCE(f.primary_id,a.id) AS actor_id
            FROM actors a LEFT JOIN actor_fusions f ON f.member_id=a.id;
        CREATE VIEW IF NOT EXISTS identity_works AS
            SELECT DISTINCT COALESCE(f.primary_id,aw.actor_id) AS actor_id,aw.code
            FROM actor_works aw LEFT JOIN actor_fusions f ON f.member_id=aw.actor_id;
        CREATE VIEW IF NOT EXISTS identity_names AS
            SELECT m.actor_id,a.name,a.name_zh,a.name_ja,a.custom_name,
                   COALESCE(p.stage_name,'') AS stage_name,COALESCE(al.alias,'') AS alias
            FROM actor_identity_map m JOIN actors a ON a.id=m.member_id
            LEFT JOIN actor_profiles p ON p.actor_id=a.id LEFT JOIN actor_aliases al ON al.actor_id=a.id;
        COMMIT;
    """)


def primary(con, actor_id):
    row = con.execute('SELECT primary_id FROM actor_fusions WHERE member_id=?', (actor_id,)).fetchone()
    return row[0] if row else actor_id


def members(con, actor_id):
    root = primary(con, actor_id)
    return [root, *(row[0] for row in con.execute(
        'SELECT member_id FROM actor_fusions WHERE primary_id=? ORDER BY member_id', (root,)))]


def display(con, actor_id):
    return con.execute('SELECT name,portrait_id FROM actor_fusion_display WHERE actor_id=?', (actor_id,)).fetchone()


def describe(con, actor_id):
    root = primary(con, actor_id)
    preference = display(con, root)
    group = []
    for member in members(con, root):
        row = con.execute("""SELECT a.id,COALESCE(NULLIF(a.custom_name,''),NULLIF(p.stage_name,''),
            NULLIF(a.name_zh,''),a.name) AS name, COALESCE(p.avatar_key,'')<>'' AS has_avatar,
            (SELECT COUNT(*) FROM actor_works w WHERE w.actor_id=a.id) AS work_count
            FROM actors a LEFT JOIN actor_profiles p ON p.actor_id=a.id WHERE a.id=?""", (member,)).fetchone()
        if not row:
            raise StudioError('演员不存在',404)
        source_ids = [dict(item) for item in con.execute("""SELECT source,external_id FROM metadata_actor_identities
            WHERE actor_id=? UNION SELECT s.adapter,i.external_id FROM actor_identities i
            JOIN public_actor_sources s ON s.id=i.source_id WHERE i.actor_id=? AND i.external_id<>'' ORDER BY 1,2""",
            (member,member))]
        group.append({**dict(row),'source_ids':source_ids})
    return {'id':root,'name':preference['name'] if preference else group[0]['name'],
            'portrait_id':preference['portrait_id'] if preference else root,'members':group}


def change(con, actor_id, *, add=(), remove=(), name='', portrait_id=None, confirmed=False):
    require_confirmation(confirmed)
    con.execute('BEGIN IMMEDIATE')
    root = primary(con, actor_id)
    if root != actor_id:
        raise StudioError('请从融合后的主档案操作',409)
    before = describe(con, root)
    current = {item['id'] for item in before['members']}
    roots = {primary(con, item) for item in add}
    if root in remove or not set(remove) <= current or (add and remove):
        raise StudioError('请选择有效的关联艺名',422)
    for other in roots:
        current.update(members(con,other))
    for item in current:
        row = con.execute('SELECT deleted_at FROM actors WHERE id=?', (item,)).fetchone()
        if not row or row[0]:
            raise StudioError('待融合演员已删除或不存在',409)
    keep = current.difference(remove)
    shown = name.strip() or (before['name'] if len(before['members'])>1 else '')
    if len(shown)>150:
        raise StudioError('显示名称最多 150 字',422)
    portrait = portrait_id if portrait_id is not None else before['portrait_id']
    if portrait not in keep:
        if portrait_id is not None:
            raise StudioError('头像必须来自保留的演员档案',422)
        portrait = root
    con.executemany('DELETE FROM actor_fusions WHERE member_id=?', [(item,) for item in sorted(current)])
    con.executemany('INSERT INTO actor_fusions VALUES(?,?)', [(item,root) for item in sorted(keep-{root})])
    con.executemany('DELETE FROM actor_fusion_display WHERE actor_id=?', [(item,) for item in sorted(current)])
    if len(keep)>1:
        con.execute('INSERT INTO actor_fusion_display VALUES(?,?,?)', (root,shown or before['members'][0]['name'],portrait))
    after = describe(con, root)
    audit(con,'actor.fusion',root,before=before,after=after)
    return after
