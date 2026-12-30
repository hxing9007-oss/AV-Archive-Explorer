"""版本 9：只增加管理数据，不重写原有作品、演员或来源记录。"""
from __future__ import annotations
import sqlite3

SCHEMA_VERSION=9

SQL='''
CREATE TABLE IF NOT EXISTS actor_profiles(
 actor_id INTEGER PRIMARY KEY REFERENCES actors(id) ON DELETE CASCADE,
 stage_name TEXT NOT NULL DEFAULT '',biography TEXT NOT NULL DEFAULT '',occupation TEXT NOT NULL DEFAULT '',
 activities TEXT NOT NULL DEFAULT '',avatar_url TEXT NOT NULL DEFAULT '',avatar_key TEXT NOT NULL DEFAULT '',
 favorite INTEGER NOT NULL DEFAULT 0,followed INTEGER NOT NULL DEFAULT 0,rating REAL,
 notes TEXT NOT NULL DEFAULT '',status TEXT NOT NULL DEFAULT 'missing',synced_at TEXT,
 source_name TEXT NOT NULL DEFAULT '',source_url TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS public_actor_sources(
 id INTEGER PRIMARY KEY,name TEXT NOT NULL,base_url TEXT NOT NULL,adapter TEXT NOT NULL DEFAULT 'generic',
 kind TEXT NOT NULL DEFAULT 'html',search_template TEXT NOT NULL DEFAULT '',catalog_template TEXT NOT NULL DEFAULT '',
 profile_map TEXT NOT NULL DEFAULT '{}',catalog_map TEXT NOT NULL DEFAULT '{}',items_path TEXT NOT NULL DEFAULT '',
 permitted INTEGER NOT NULL DEFAULT 0,enabled INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS actor_identities(
 actor_id INTEGER NOT NULL REFERENCES actors(id),source_id INTEGER NOT NULL REFERENCES public_actor_sources(id),
 external_id TEXT NOT NULL,profile_url TEXT NOT NULL,payload TEXT NOT NULL,last_checked_at TEXT,
 PRIMARY KEY(source_id,external_id),UNIQUE(source_id,profile_url));
CREATE TABLE IF NOT EXISTS actor_online_works(
 actor_id INTEGER NOT NULL REFERENCES actors(id),source_id INTEGER NOT NULL REFERENCES public_actor_sources(id),
 code TEXT NOT NULL,payload TEXT NOT NULL,first_seen_at TEXT NOT NULL,last_seen_at TEXT NOT NULL,
 PRIMARY KEY(actor_id,source_id,code));
CREATE TABLE IF NOT EXISTS actor_catalog_pages(
 actor_id INTEGER NOT NULL,source_id INTEGER NOT NULL,page INTEGER NOT NULL,payload TEXT NOT NULL,
 fetched_at REAL NOT NULL,expires_at REAL NOT NULL,PRIMARY KEY(actor_id,source_id,page));
CREATE TABLE IF NOT EXISTS review_previews(
 id TEXT PRIMARY KEY,kind TEXT NOT NULL,target TEXT NOT NULL,payload TEXT NOT NULL,
 created_at REAL NOT NULL,expires_at REAL NOT NULL,applied_at TEXT);
CREATE TABLE IF NOT EXISTS actor_notifications(
 id TEXT PRIMARY KEY,actor_id INTEGER NOT NULL REFERENCES actors(id),kind TEXT NOT NULL,payload TEXT NOT NULL,
 created_at TEXT NOT NULL,read_at TEXT);
CREATE TABLE IF NOT EXISTS work_preferences(
 code TEXT PRIMARY KEY REFERENCES works(code) ON DELETE CASCADE,watch_state TEXT NOT NULL DEFAULT '',
 interested INTEGER NOT NULL DEFAULT 0,rating REAL,notes TEXT NOT NULL DEFAULT '',watched_at TEXT,updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS recommendation_feedback(
 id INTEGER PRIMARY KEY,code TEXT NOT NULL REFERENCES works(code),action TEXT NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS saved_searches(id INTEGER PRIMARY KEY,name TEXT NOT NULL,filters TEXT NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS managed_tags(
 name TEXT PRIMARY KEY,category TEXT NOT NULL DEFAULT '未分类',notes TEXT NOT NULL DEFAULT '',
 custom INTEGER NOT NULL DEFAULT 0,archived INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS tag_aliases(alias TEXT PRIMARY KEY,canonical TEXT NOT NULL REFERENCES managed_tags(name));
CREATE TABLE IF NOT EXISTS work_custom_tags(
 code TEXT NOT NULL REFERENCES works(code) ON DELETE CASCADE,name TEXT NOT NULL REFERENCES managed_tags(name),PRIMARY KEY(code,name));
CREATE TABLE IF NOT EXISTS studio_settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rag_documents(
 code TEXT NOT NULL REFERENCES works(code) ON DELETE CASCADE,model TEXT NOT NULL,content_hash TEXT NOT NULL,
 vector BLOB NOT NULL,dimensions INTEGER NOT NULL,updated_at TEXT NOT NULL,PRIMARY KEY(code,model));
CREATE TABLE IF NOT EXISTS search_documents(code TEXT PRIMARY KEY REFERENCES works(code) ON DELETE CASCADE,content_hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS managed_tasks(
 id TEXT PRIMARY KEY,kind TEXT NOT NULL,state TEXT NOT NULL,args TEXT NOT NULL,payload TEXT NOT NULL,
 created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS chat_sessions(id TEXT PRIMARY KEY,title TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS chat_messages(
 id INTEGER PRIMARY KEY,session_id TEXT NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
 role TEXT NOT NULL,content TEXT NOT NULL,payload TEXT NOT NULL DEFAULT '{}',created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS health_reports(id TEXT PRIMARY KEY,payload TEXT NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit_log(
 id INTEGER PRIMARY KEY,action TEXT NOT NULL,entity TEXT NOT NULL,before_json TEXT NOT NULL,after_json TEXT NOT NULL,created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_actor_followed ON actor_profiles(followed,actor_id);
CREATE INDEX IF NOT EXISTS idx_online_actor ON actor_online_works(actor_id,last_seen_at DESC);
CREATE INDEX IF NOT EXISTS idx_task_updated ON managed_tasks(updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_feedback_code ON recommendation_feedback(code);
CREATE INDEX IF NOT EXISTS idx_work_rating ON work_preferences(rating,code);
'''

def init_extension_schema(con):
    con.execute('SAVEPOINT extension9')
    try:
        statement=''
        for line in SQL.splitlines():
            statement+=line+'\n'
            if sqlite3.complete_statement(statement):con.execute(statement);statement=''
        try:con.execute("CREATE VIRTUAL TABLE IF NOT EXISTS work_search USING fts5(code UNINDEXED,body,tokenize='trigram')")
        except sqlite3.OperationalError:con.execute('CREATE VIRTUAL TABLE IF NOT EXISTS work_search USING fts5(code UNINDEXED,body)')
        con.execute('INSERT OR IGNORE INTO managed_tags(name) SELECT DISTINCT name FROM work_terms')
        con.execute('INSERT OR IGNORE INTO actor_profiles(actor_id) SELECT id FROM actors')
        con.execute('RELEASE extension9')
    except BaseException:
        con.execute('ROLLBACK TO extension9');con.execute('RELEASE extension9');raise
