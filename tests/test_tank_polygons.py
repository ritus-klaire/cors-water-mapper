from copy import deepcopy
from datetime import date
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from backend.app.ingest import parse_geojson, normalize_asset
from backend.app.qa import check_assets
from backend.app.main import app, store
from backend.app.store import MemoryStore

RING = [[79.4,13.6],[79.4002,13.6],[79.4002,13.6002],[79.4,13.6002],[79.4,13.6]]
POLYGON = {'type':'Polygon','coordinates':[RING]}

def props(kind='tank', rid='T-area'):
    return dict(asset_id=rid,asset_type=kind,survey_method='dgps',accuracy_m=.4,
                surveyed_at='2026-10-09',surveyed_by='test',material='RCC',
                install_year=2020,diameter_mm=50,condition='good',notes='Tank footprint')

def collection(g,kind='tank',rid='T-area'):
    return {'type':'FeatureCollection','features':[{'type':'Feature','geometry':deepcopy(g),'properties':props(kind,rid)}]}

@pytest.mark.parametrize('g', [POLYGON, {'type':'Point','coordinates':[79.4,13.6]},
                                  {'type':'MultiPolygon','coordinates':[POLYGON['coordinates']]}])
def test_tank_geometry_accepts_point_polygon_and_single_multipolygon(g):
    assets,edges=parse_geojson(collection(g))
    assert assets[0]['geometry']['type']==('Polygon' if g['type']=='MultiPolygon' else g['type'])
    assert assets[0]['notes']=='Tank footprint' and not edges

@pytest.mark.parametrize('kind',['source','pump','meter','valve','pipeline'])
@pytest.mark.parametrize('g',[POLYGON,{'type':'MultiPolygon','coordinates':[POLYGON['coordinates']]}])
def test_non_tanks_reject_areas(kind,g):
    with pytest.raises(ValueError): parse_geojson(collection(g,kind))

def test_multipart_tank_is_rejected_without_dropping_parts():
    g={'type':'MultiPolygon','coordinates':[POLYGON['coordinates'],POLYGON['coordinates']]}
    with pytest.raises(ValueError,match='single-part'): parse_geojson(collection(g))

@pytest.mark.parametrize('ring',[
    RING[:-1], # not closed
    [[0,0],[1,1],[2,2],[0,0]], # zero area
    [[0,0],[1,1],[0,1],[1,0],[0,0]], # self intersection
    [[0,0],[0,0],[1,1],[0,0]], # too few distinct corners
    [[181,0],[181,1],[179,1],[181,0]], # longitude out of range
    [[0,0],[1,float('nan')],[1,1],[0,0]],
    [[0,0,2],[1,0,2],[1,1,2],[0,0,2]],
])
def test_invalid_rings_rejected(ring):
    with pytest.raises(ValueError): parse_geojson(collection({'type':'Polygon','coordinates':[ring]}))

def test_hole_and_centroid_respect_area():
    g={'type':'Polygon','coordinates':[
        [[0,0],[4,0],[4,4],[0,4],[0,0]],
        [[2,1],[3,1],[3,2],[2,2],[2,1]],
    ]}
    asset=normalize_asset(props(rid='hole'),g)
    # centroid of 16 square units minus an offset 1-square-unit hole
    p=normalize_asset(props(rid='center'),{'type':'Point','coordinates':[29.5/15,30.5/15]})
    f=check_assets([asset,p],date(2026,10,9))
    assert 'duplicate_point' in f['hole'] and 'duplicate_point' in f['center']


def test_centroid_duplicates_point_and_different_ring_order():
    area=normalize_asset(props(rid='area'),POLYGON)
    rev=normalize_asset(props(rid='reversed'),{'type':'Polygon','coordinates':[list(reversed(RING))]})
    near=normalize_asset(props(rid='near'),{'type':'Point','coordinates':[79.4001,13.6001]})
    far=normalize_asset(props(rid='far'),{'type':'Point','coordinates':[79.401,13.601]})
    other=normalize_asset(props('valve','valve'),near['geometry'])
    line=normalize_asset(props('pipeline','line'),{'type':'LineString','coordinates':RING[:2]})
    flags=check_assets([area,rev,near,far,other,line],date(2026,10,9))
    for rid in ['area','reversed','near']: assert flags[rid]==['duplicate_point']
    for rid in ['far','valve','line']: assert flags[rid]==[]


def test_attributes_old_and_accuracy_rules_unchanged_for_polygon():
    a=normalize_asset({**props(),'material':None,'surveyed_at':'2020-01-01','accuracy_m':12},POLYGON)
    assert check_assets([a],date(2026,10,9))['T-area']==['missing_attributes','survey_old','low_accuracy']


def test_memory_bbox_flattens_polygon_rings():
    a=normalize_asset(props(),POLYGON);m=MemoryStore();m.upsert([a],[])
    assert len(m.query(bbox=[79.40005,13.60005,79.40015,13.60015]))==1
    assert not m.query(bbox=[80,14,81,15])


def test_polygon_api_sync_retry_filters_and_roles():
    store.clear();admin=TestClient(app)
    assert admin.post('/auth/login',json={'username':'admin','password':'correct-horse-battery'}).status_code==200
    admin.post('/auth/users',json={'username':'polygoncollect','password':'collector-password-1','role':'collector'})
    collector=TestClient(app)
    assert collector.post('/auth/login',json={'username':'polygoncollect','password':'collector-password-1'}).status_code==200
    for _ in range(2):
        r=collector.post('/ingest/geojson',json=collection(POLYGON))
        assert r.status_code==200 and r.json()['assets_ingested']==1
    assert len(store.all_assets())==1
    row=admin.get('/assets/T-area').json()
    assert row['geometry']['type']=='Polygon' and row['properties']['quality_flag']=='ok'
    assert admin.get('/assets?asset_type=tank&flagged=false&bbox=79.4,13.6,79.5,13.7').json()['features'][0]['id']=='T-area'
    assert admin.get('/assets/summary?asset_type=tank').json()['by_type']=={'tank':1}
    assert collector.post('/ingest/geojson',json=collection(POLYGON,'source')).status_code==422
    assert TestClient(app).post('/ingest/geojson',json=collection(POLYGON)).status_code==401
    admin.post('/auth/users',json={'username':'polygonview','password':'viewer-password-1','role':'viewer'})
    viewer=TestClient(app);viewer.post('/auth/login',json={'username':'polygonview','password':'viewer-password-1'})
    assert viewer.post('/ingest/geojson',json=collection(POLYGON)).status_code==403


def test_migration_keeps_named_per_type_constraint():
    sql=(Path(__file__).resolve().parents[1]/'db/migrations/004_tank_polygons.sql').read_text()
    assert 'BEGIN;' in sql and 'COMMIT;' in sql
    assert 'ADD CONSTRAINT geom_type_matches CHECK' in sql
    assert "ST_SRID(geom) = 4326" in sql and "GeometryType(geom) = 'POLYGON'" in sql

@pytest.mark.parametrize('body',[{}, {'type':'FeatureCollection','features':[None]},
    {'type':'FeatureCollection','features':[{'type':'Feature','properties':{},'geometry':None}]}])
def test_bad_geojson_is_validation_error(body):
    with pytest.raises(ValueError): parse_geojson(body)


def test_real_postgis_constraint_and_srid_when_test_db_is_available():
    """Optional: TEST_DATABASE_URL must name a disposable local PostGIS test DB.
    Uses a temp assets table and rolls back; no production table/data is touched.
    """
    import os
    dsn=os.environ.get('TEST_DATABASE_URL')
    if not dsn: pytest.skip('No disposable local PostGIS TEST_DATABASE_URL configured')
    import psycopg2
    migration=(Path(__file__).resolve().parents[1]/'db/migrations/004_tank_polygons.sql').read_text()
    # Keep the test in its own rollback transaction; the shipped migration remains transactional.
    migration=migration.replace('BEGIN;','').replace('COMMIT;','')
    with psycopg2.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT postgis_version()")
            cur.execute("""CREATE TEMP TABLE assets (
                asset_type text NOT NULL, geom geometry(Geometry,4326) NOT NULL,
                CONSTRAINT geom_type_matches CHECK (
                    (asset_type='pipeline' AND GeometryType(geom)='LINESTRING') OR
                    (asset_type<>'pipeline' AND GeometryType(geom)='POINT'))
            ) ON COMMIT DROP""")
            cur.execute("INSERT INTO assets VALUES ('tank', ST_GeomFromText('POINT(79.4 13.6)',4326))")
            cur.execute(migration)
            good=[('tank','POINT(79.4 13.6)'),('tank','POLYGON((0 0,1 0,1 1,0 0))'),
                  ('pipeline','LINESTRING(0 0,1 1)'),('valve','POINT(0 0)')]
            for kind,wkt in good:
                cur.execute('INSERT INTO assets VALUES (%s,ST_GeomFromText(%s,4326))',(kind,wkt))
            bad=[('pipeline','POINT(0 0)'),('valve','POLYGON((0 0,1 0,1 1,0 0))'),
                 ('source','LINESTRING(0 0,1 1)'),('tank','LINESTRING(0 0,1 1)'),
                 ('tank','POLYGON((0 0,1 1,0 1,1 0,0 0))')]
            for kind,wkt in bad:
                cur.execute('SAVEPOINT invalid_shape')
                with pytest.raises(psycopg2.errors.CheckViolation):
                    cur.execute('INSERT INTO assets VALUES (%s,ST_GeomFromText(%s,4326))',(kind,wkt))
                cur.execute('ROLLBACK TO SAVEPOINT invalid_shape')
            cur.execute('SAVEPOINT wrong_srid')
            with pytest.raises(psycopg2.Error):
                cur.execute("INSERT INTO assets VALUES ('tank',ST_GeomFromText('POINT(0 0)',3857))")
            cur.execute('ROLLBACK TO SAVEPOINT wrong_srid')
        conn.rollback()
