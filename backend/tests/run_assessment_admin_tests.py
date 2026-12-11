"""Run assessment regression tests in a new, empty PostgreSQL database."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4
import psycopg2
from psycopg2 import sql

root=Path(__file__).resolve().parents[2]
name='assessment_admin_test_'+uuid4().hex
base='postgresql://track_children:track_children_dev@localhost:5433/'
admin=psycopg2.connect(base+'postgres',connect_timeout=5);admin.autocommit=True
try:
 with admin.cursor() as cur:cur.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
 with psycopg2.connect(base+name) as db:
  with db.cursor() as cur:
   cur.execute('''CREATE SCHEMA admin;CREATE SCHEMA child;CREATE SCHEMA account;CREATE SCHEMA criteria;
    CREATE TABLE admin.admin_users(id uuid PRIMARY KEY,full_name text,email text);
    CREATE TABLE child.children(id uuid PRIMARY KEY);
    CREATE TABLE account.users(id uuid PRIMARY KEY);
    CREATE TABLE criteria.developmental_domains(
      id serial PRIMARY KEY, code text UNIQUE NOT NULL, name text NOT NULL, sort_order int NOT NULL);
    INSERT INTO criteria.developmental_domains(code,name,sort_order) VALUES
      ('gross_motor','Vận động thô',1), ('fine_motor','Vận động tinh',2),
      ('language','Ngôn ngữ',3), ('cognitive','Nhận thức',4),
      ('social_emotional','Xã hội – Cảm xúc',5);
    CREATE TABLE admin.admin_audit_logs(id bigserial PRIMARY KEY,admin_user_id uuid REFERENCES admin.admin_users(id),
     action text,entity_type text,entity_id text,before_data jsonb,after_data jsonb,created_at timestamptz DEFAULT now());''')
   for prefix in ('021_','029_','037_'):
    cur.execute(next((root/'backend/migrations').glob(prefix+'*.sql')).read_text(encoding='utf-8-sig'))
 env={**os.environ,'ASSESSMENT_TEST_DATABASE_URL':base+name,'PYTHONPATH':os.pathsep.join([str(root/'backend'),str(root)])}
 tests=sys.argv[1:] or ['backend/tests/test_assessment_admin.py','backend/tests/test_assessment_mobile.py','backend/tests/test_assessment_live_http.py','backend/tests/test_assessment_openapi.py']
 tests=[str(root/path) if path.startswith('backend/tests/') else path for path in tests]
 with TemporaryDirectory() as directory:
  result=subprocess.run([sys.executable,'-m','pytest',*tests,'-q','-p','no:cacheprovider'],cwd=directory,env=env)
 sys.exit(result.returncode)
finally:
 with admin.cursor() as cur:
  cur.execute('SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s',(name,))
  cur.execute(sql.SQL('DROP DATABASE IF EXISTS {}').format(sql.Identifier(name)))
 admin.close()
