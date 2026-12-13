"""Regression for GPS path outputs. Backend behavior is unchanged."""
from datetime import date
from backend.app.ingest import parse_geojson
from backend.app.qa import check_assets

def feature(kind,geom,accuracy):
    return {'type':'Feature','geometry':geom,'properties':dict(asset_id='gps-test',asset_type=kind,
        survey_method='handheld_gps',accuracy_m=accuracy,surveyed_at='2026-10-10',surveyed_by='synthetic',
        material='RCC',diameter_mm=50,install_year=2020,condition='good')}

def ingest(f):return parse_geojson({'type':'FeatureCollection','features':[f]})[0][0]

def test_closed_gps_tank_preserves_polygon_method_and_worst_accuracy():
    g={'type':'Polygon','coordinates':[[[79.4,13.6],[79.4002,13.6],[79.4002,13.6002],[79.4,13.6]]]}
    a=ingest(feature('tank',g,12))
    assert a['geometry']==g and a['survey_method']=='handheld_gps' and a['accuracy_m']==12
    assert check_assets([a],date(2026,10,10))['gps-test']==['low_accuracy']

def test_open_gps_path_remains_pipeline_not_tank():
    g={'type':'LineString','coordinates':[[79.4,13.6],[79.4002,13.6]]}
    a=ingest(feature('pipeline',g,2))
    assert a['geometry']==g and a['asset_type']=='pipeline' and a['accuracy_m']==2

def test_good_device_accuracy_can_pass_unchanged_qa_but_is_not_cors():
    g={'type':'Polygon','coordinates':[[[79.4,13.6],[79.4002,13.6],[79.4002,13.6002],[79.4,13.6]]]}
    a=ingest(feature('tank',g,.5))
    assert check_assets([a],date(2026,10,10))['gps-test']==[]
    assert a['survey_method']=='handheld_gps'
