import os
import tempfile

_DB_DIR = tempfile.mkdtemp(prefix='booklet-api-tests-')
os.environ['DATABASE_URL'] = f'sqlite:///{_DB_DIR}/test.db'
os.environ['SEED_DEMO'] = 'false'
