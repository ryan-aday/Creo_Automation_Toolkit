"""API contract smoke tests with a mock CREOSON client; NOT live Creo tests."""
import json
import shutil
import sys
import types
from pathlib import Path
from tolstack.creo import export_active_from_creo,import_step_into_creo
from tolstack.examples import generate_demo


class FakeClient:
    def __init__(self, **kwargs):
        self.kwargs=kwargs
        self.import_args=None
        self.export_args=None
    def connect(self):
        self.connected=True
    def file_get_active(self):
        return {"file":"TEST_FIXTURE.ASM"}
    def dimension_list_detail(self,file_):
        return [{"name":"d0","value":10.0,"tol_plus":0.1,"tol_minus":0.1}]
    def geometry_get_surfaces(self,file_):
        return [{"surface_id":7,"area":1.0}]
    def interface_export_file(self,kind,**kwargs):
        self.export_args=(kind,kwargs)
        directory=Path(kwargs["dirname"])
        directory.mkdir(exist_ok=True,parents=True)
        (directory/kwargs["filename"]).write_bytes(b"mock step output")
        return {"dirname":str(directory),"filename":kwargs["filename"]}
    def interface_import_file(self,**kwargs):
        self.import_args=kwargs
        return "MY_DEMO.ASM"


def test_mock_creopyson_calls(monkeypatch,tmp_path):
    instances=[]
    def new_client(**kwargs):
        c=FakeClient(**kwargs)
        instances.append(c)
        return c
    monkeypatch.setitem(sys.modules,"creopyson",types.SimpleNamespace(Client=new_client))
    result=export_active_from_creo(tmp_path/"export",host="127.0.0.1",port=9056)
    assert result["model"]=="TEST_FIXTURE.ASM"
    assert instances[0].kwargs=={"ip_adress":"127.0.0.1","port":9056}
    assert instances[0].export_args[0]=="STEP"
    meta=json.loads(Path(result["metadata"]).read_text())
    assert meta["creo_dim_details"][0]["name"]=="d0"
    assert meta["creo_surfaces"][0]["surface_id"]==7
    src=tmp_path/"input.step"
    src.write_text("mock import")
    imported=import_step_into_creo(src,model_name="MY_DEMO")
    assert imported["imported_creo_model"]=="MY_DEMO.ASM"
    assert instances[1].import_args["new_model_type"]=="asm"
