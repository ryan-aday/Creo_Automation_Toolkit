from pathlib import Path
import pytest
from tolstack.examples import generate_demo
from tolstack.geometry import load_step_faces,detect_face_glands,detect_radial_pairs
from tolstack.engine import analyze
import json

@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    return generate_demo(tmp_path_factory.mktemp("step_sample"))


def test_roundtrip_face_colors_and_positioned_assembly(samples):
    faces=load_step_faces(samples["face_gland_step"])
    roles=[f.role for f in faces]
    assert len(faces)==12
    assert roles.count('gland_floor')==1
    assert roles.count('gland_wall')==2
    assert roles.count('mating_seal')==1
    mating=next(f for f in faces if f.role=='mating_seal')
    assert mating.point[2]==pytest.approx(10,abs=1e-4)  # assembled translation


def test_gland_dimensions_from_colored_cylinders(samples):
    glands=detect_face_glands(load_step_faces(samples['face_gland_step']))
    assert len(glands)==1
    assert glands[0]['width_nominal_mm']==pytest.approx(4.70)
    assert glands[0]['height_nominal_mm']==pytest.approx(2.65)
    assert glands[0]['radius_inner_mm']==pytest.approx(14)


def test_coaxial_radial_fixtures(samples):
    faces=load_step_faces(samples['clearance_wall_step'])
    clearance=detect_radial_pairs(faces,'clearance',same_component=False)
    walls=detect_radial_pairs(faces,'critical_wall',same_component=True)
    assert len(clearance)==1
    assert clearance[0]['radial_difference_nominal_mm']==pytest.approx(0.2)
    assert len(walls)==1
    assert walls[0]['radial_difference_nominal_mm']==pytest.approx(1.5)


def test_engine_expected_fail_and_pass(samples):
    config=json.loads(Path(samples['configuration']).read_text())
    seal=analyze(samples['face_gland_step'],config,include_faces=False)
    assert len(seal['findings'])==1
    s=seal['findings'][0]
    assert s['type']=='face_gland'
    assert s['result']['squeeze_pass'] is True
    assert s['result']['fill_pass'] is False
    fixture=analyze(samples['clearance_wall_step'],config,include_faces=False)
    assert len(fixture['findings'])==2
    assert all(x['pass'] for x in fixture['findings'])


def test_stop_without_required_color_roles(samples):
    faces=load_step_faces(samples['clearance_wall_step'])
    assert detect_face_glands(faces)==[]


def test_boolean_interference_is_distinct_from_contact(tmp_path):
    import cadquery as cq
    from tolstack.examples import _write_step
    from tolstack.geometry import measure_assembly_pairs
    a=cq.Workplane("XY").box(10,10,10).val()
    b=cq.Workplane("XY").center(5,0).box(10,10,10).val()
    out=tmp_path/"overlapping_boxes.step"
    _write_step([("BOX_A",a,lambda s:"neutral"),("BOX_B",b,lambda s:"neutral")],out)
    results=measure_assembly_pairs(out)
    assert len(results)==1
    assert results[0]['nominal_condition']=='interference'
    assert results[0]['nominal_overlap_volume_mm3']==pytest.approx(500,abs=1e-4)
    assert results[0]['nominal_min_distance_mm']==pytest.approx(0,abs=1e-6)
    report=analyze(out,{"units":"mm"},include_faces=False)
    assert report['nominal_interference_count']==1
    assert len(report['findings'])==1
    assert report['findings'][0]['pass'] is False


def test_reject_unverified_units(samples):
    with pytest.raises(ValueError,match="millimeters"):
        analyze(samples['face_gland_step'],{"units":"inch"},include_faces=False)
