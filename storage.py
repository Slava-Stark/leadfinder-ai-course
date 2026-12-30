"""Shared schema and connections for the service and the one-way local importer."""
from contextlib import contextmanager
import sqlite3

TABLES = {
    'lf_runs': 'id TEXT PRIMARY KEY, created TEXT, status TEXT, payload TEXT',
    'lf_quota': 'day TEXT PRIMARY KEY, used INTEGER',
    'lf_feedback': 'url TEXT PRIMARY KEY, payload TEXT',
    'lf_calls': 'id TEXT PRIMARY KEY, payload TEXT',
    'lf_documents': 'id TEXT PRIMARY KEY, payload TEXT',
    'lf_done': 'id TEXT PRIMARY KEY',
}

def postgres(url):
    import psycopg
    from psycopg.conninfo import conninfo_to_dict
    opts=conninfo_to_dict(url)
    if not opts.get('host') or not opts.get('dbname'):
        raise ValueError('Specify PostgreSQL host and database')
    if opts['host'] not in ('127.0.0.1','localhost','::1'):
        if opts.get('sslmode') not in ('verify-ca','verify-full'):
            opts['sslmode']='require'
    if opts.get('port')=='6543':
        raise ValueError('Use Session pooler on port 5432')
    opts.update(connect_timeout=8,prepare_threshold=None,application_name='LeadFinder')
    return psycopg.connect(**opts)

@contextmanager
def connection(url):
    conn=postgres(url) if url else sqlite3.connect('leads.sqlite',timeout=8)
    try:
        with conn:
            yield lambda sql,args=():conn.execute(sql.replace('?','%s') if url else sql,args)
    finally:
        conn.close()

def init(sql,cloud):
    if cloud:
        sql('SELECT pg_advisory_xact_lock(6472311)')
    for name,columns in TABLES.items():
        sql(f'CREATE TABLE IF NOT EXISTS {name} ({columns})')
        if cloud:
            sql(f'ALTER TABLE {name} ENABLE ROW LEVEL SECURITY')
            sql(f'REVOKE ALL ON TABLE {name} FROM PUBLIC')
            for role in ('anon','authenticated'):
                if sql('SELECT 1 FROM pg_roles WHERE rolname=?',(role,)).fetchone():
                    sql(f'REVOKE ALL ON TABLE {name} FROM {role}')
    sql('CREATE INDEX IF NOT EXISTS lf_runs_created ON lf_runs(created DESC)')
    sql('CREATE INDEX IF NOT EXISTS lf_runs_status ON lf_runs(status)')

@contextmanager
def job_lock(url):
    """Session pooler releases this lock automatically even on process termination."""
    if not url:
        yield True
        return
    with postgres(url) as conn:
        conn.autocommit=True
        acquired=conn.execute('SELECT pg_try_advisory_lock(6472312)').fetchone()[0]
        try:
            yield acquired
        finally:
            if acquired:
                conn.execute('SELECT pg_advisory_unlock(6472312)')
