import pytest
from fastapi.testclient import TestClient
from helpers import alignable_rows, csv_text

from scripts.seed_demo import seed
from src.config.database import Base, engine
from src.main import app

ANALYST = 'analyst@demo.local'
ADMIN = 'admin@demo.local'
VIEWER = 'viewer@demo.local'


@pytest.fixture()
def client():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    seed()
    with TestClient(app) as test_client:
        yield test_client


def login(client, email):
    response = client.post('/api/auth/login', json={'email': email, 'password': 'Demo-2611!'})
    assert response.status_code == 200, response.text
    return {'Authorization': f"Bearer {response.json()['access_token']}"}


def import_alignable_dataset(client, headers, name='20261126-字盘首件交班.csv'):
    response = client.post('/api/datasets', json={'name': name, 'csv': csv_text(alignable_rows())}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()['id']


def approved_run(client, dataset_id, label):
    analyst = login(client, ANALYST)
    response = client.post('/api/runs', json={'label': label, 'dataset_id': dataset_id, 'settings': {}}, headers=analyst)
    assert response.status_code == 201, response.text
    run_id = response.json()['id']
    admin = login(client, ADMIN)
    response = client.post(f'/api/runs/{run_id}/review', json={'decision': 'approved', 'note': '复核通过'}, headers=admin)
    assert response.status_code == 201, response.text
    return run_id


def issue_booklet(client, run_id, expect=201):
    analyst = login(client, ANALYST)
    response = client.post(f'/api/runs/{run_id}/booklet', headers=analyst)
    assert response.status_code == expect, response.text
    return response.json()


def review_booklet(client, booklet_id, decision='approved'):
    admin = login(client, ADMIN)
    return client.post(f'/api/booklets/{booklet_id}/review',
                       json={'decision': decision, 'note': '复核用料比例'}, headers=admin)


def test_issue_requires_approved_run(client):
    analyst = login(client, ANALYST)
    dataset_id = import_alignable_dataset(client, analyst)
    response = client.post('/api/runs', json={'label': '未复核运行', 'dataset_id': dataset_id, 'settings': {}}, headers=analyst)
    run_id = response.json()['id']
    response = client.post(f'/api/runs/{run_id}/booklet', headers=analyst)
    assert response.status_code == 409
    admin = login(client, ADMIN)
    client.post(f'/api/runs/{run_id}/review', json={'decision': 'rejected', 'note': '退回重算'}, headers=admin)
    response = client.post(f'/api/runs/{run_id}/booklet', headers=analyst)
    assert response.status_code == 409


def test_issue_is_idempotent_per_run(client):
    analyst = login(client, ANALYST)
    run_id = approved_run(client, import_alignable_dataset(client, analyst), '出册运行')
    first = issue_booklet(client, run_id)
    assert first['version'] == 1
    assert first['decision'] is None
    response = client.post(f'/api/runs/{run_id}/booklet', headers=analyst)
    assert response.status_code == 200
    assert response.json()['id'] == first['id']
    assert response.json()['version'] == 1
    booklets = client.get('/api/booklets', headers=analyst).json()
    assert len(booklets) == 1


def test_demo_dataset_cannot_align_after_material_change(client):
    analyst = login(client, ANALYST)
    datasets = client.get('/api/datasets', headers=analyst).json()
    demo = next(dataset for dataset in datasets if dataset['name'].startswith('20261125'))
    run_id = approved_run(client, demo['id'], '换料后的出册尝试')
    response = client.post(f'/api/runs/{run_id}/booklet', headers=analyst)
    assert response.status_code == 422
    assert '一批也对不齐，本次不出册' in response.json()['detail']
    assert client.get('/api/booklets', headers=analyst).json() == []


def test_booklet_lifecycle_with_concurrent_correction(client):
    analyst = login(client, ANALYST)
    viewer = login(client, VIEWER)
    run_id = approved_run(client, import_alignable_dataset(client, analyst), '首版出册')
    first = issue_booklet(client, run_id)
    assert first['version'] == 1

    # 复核通过前不能领册
    response = client.post('/api/booklets/claim', headers=viewer)
    assert response.status_code == 409
    assert review_booklet(client, first['id']).status_code == 201

    # 领册登记，重试不重复登记
    response = client.post('/api/booklets/claim', headers=viewer)
    assert response.status_code == 201
    claim = response.json()
    assert claim['version'] == 1
    response = client.post('/api/booklets/claim', headers=viewer)
    assert response.status_code == 200
    assert response.json()['created_at'] == claim['created_at']

    # 领册后可下载；未领册的角色不能下载
    response = client.get(f"/api/booklets/{first['id']}/export/booklet_roster", headers=viewer)
    assert response.status_code == 200
    assert 'DP-P01-01' in response.text
    response = client.get(f"/api/booklets/{first['id']}/export/booklet_roster", headers=analyst)
    assert response.status_code == 409

    # 待检批更正：新台账、新运行、出新版
    corrected = import_alignable_dataset(client, analyst, name='20261126-字盘首件交班-更正.csv')
    second_run = approved_run(client, corrected, '更正后出册')
    second = issue_booklet(client, second_run)
    assert second['version'] == 2

    # 先领到的还能下载原册；其余人等新版复核
    response = client.get(f"/api/booklets/{first['id']}/export/booklet_roster", headers=viewer)
    assert response.status_code == 200
    response = client.post('/api/booklets/claim', headers=analyst)
    assert response.status_code == 409
    assert '复核' in response.json()['detail']

    # 新版复核通过后，其余人登记领新版
    assert review_booklet(client, second['id']).status_code == 201
    response = client.post('/api/booklets/claim', headers=analyst)
    assert response.status_code == 201
    assert response.json()['version'] == 2
    response = client.get(f"/api/booklets/{second['id']}/export/booklet_codebook", headers=analyst)
    assert response.status_code == 200
    # 原领册人也可登记新版，原册依旧可下载
    response = client.post('/api/booklets/claim', headers=viewer)
    assert response.status_code == 201
    assert response.json()['version'] == 2
    response = client.get(f"/api/booklets/{first['id']}/export/booklet_batches", headers=viewer)
    assert response.status_code == 200

    booklets = client.get('/api/booklets', headers=viewer).json()
    assert [entry['version'] for entry in booklets] == [2, 1]


def test_permissions_and_visibility(client):
    analyst = login(client, ANALYST)
    viewer = login(client, VIEWER)
    response = client.post('/api/booklets/claim', headers=viewer)
    assert response.status_code == 404
    response = client.post('/api/booklets/claim')
    assert response.status_code == 401

    run_id = approved_run(client, import_alignable_dataset(client, analyst), '权限检查')
    response = client.post(f'/api/runs/{run_id}/booklet', headers=viewer)
    assert response.status_code == 403
    booklet = issue_booklet(client, run_id)

    # 未复核的版本对印刷班不可见
    assert client.get('/api/booklets', headers=viewer).json() == []
    assert client.get(f"/api/booklets/{booklet['id']}", headers=viewer).status_code == 404
    assert client.get(f"/api/booklets/{booklet['id']}", headers=analyst).status_code == 200

    # 复核需要负责人权限，且仅可复核一次
    response = review_booklet(client, booklet['id'])
    assert response.status_code == 201
    assert review_booklet(client, booklet['id']).status_code == 409
    response = client.post(f"/api/booklets/{booklet['id']}/review",
                           json={'decision': 'approved', 'note': '越权复核'}, headers=analyst)
    assert response.status_code == 403

    # 复核后印刷班可见并领册，重试不重复登记
    assert [entry['id'] for entry in client.get('/api/booklets', headers=viewer).json()] == [booklet['id']]
    detail = client.get(f"/api/booklets/{booklet['id']}", headers=viewer).json()
    assert detail['claimed'] is False
    assert client.post('/api/booklets/claim', headers=viewer).status_code == 201
    detail = client.get(f"/api/booklets/{booklet['id']}", headers=viewer).json()
    assert detail['claimed'] is True
    assert detail['result']['metrics']['留用件数'] == 12
