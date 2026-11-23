import math
import pytest
from tolstack.intervals import Interval, StackTerm, worst_case_stack,rss_stack
from tolstack.seals import evaluate_face_gland
from tolstack.colors import PALETTE,classify


def test_asymmetric_subtraction_and_signed_terms():
    assert Interval(10,11)-Interval(3,4)==Interval(6,8)
    a=StackTerm("positive",10,1,2,1)
    b=StackTerm("negative",4,0.2,0.5,-1)
    # [9,12] + [-4.5,-3.8] = [4.5,8.2]
    out=worst_case_stack(0,[a,b])
    assert out.low==pytest.approx(4.5)
    assert out.high==pytest.approx(8.2)


def test_rss_only_independent_normals():
    terms=[StackTerm("a",0,0.3,0.3),StackTerm("b",0,0.4,0.4)]
    r=rss_stack(2.5,terms)
    assert r['sigma']==pytest.approx(math.hypot(.3,.4)/3)
    assert r['upper_3sigma']==pytest.approx(3.0)


def test_gland_nominal_and_extremes():
    d=Interval(3.43,3.63)
    h=Interval(2.57,2.73)
    g=Interval(4.60,4.80)
    result=evaluate_face_gland(d,h,g)
    assert result.squeeze_min_pct==pytest.approx(100*(1-2.73/3.43))
    assert result.squeeze_max_pct==pytest.approx(100*(1-2.57/3.63))
    assert result.fill_max_pct==pytest.approx(100*math.pi*3.63**2/(4*2.57*4.60))
    assert result.squeeze_pass is True
    assert result.fill_pass is False


def test_no_contact_warning_and_input_check():
    r=evaluate_face_gland(Interval(2.9,3.1),Interval(3.2,3.5),Interval(4,5))
    assert r.squeeze_min_pct<0
    assert any("Zero-contact" in w for w in r.warnings)
    with pytest.raises(ValueError):
        evaluate_face_gland(Interval(0,1),Interval(1,2),Interval(1,2))


def test_color_palette():
    assert classify(PALETTE['gland_floor'])=='gland_floor'
    assert classify(None)=='uncolored'
    assert classify((0.,0.,0.))=='unknown_color'
