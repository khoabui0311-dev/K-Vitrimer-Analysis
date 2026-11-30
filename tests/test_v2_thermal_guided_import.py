"""Synthetic native table acceptance for the sample-linked DMA/DSC workspace."""
from io import BytesIO
import hashlib
import math
from tempfile import TemporaryDirectory
from unittest.mock import patch
from openpyxl import Workbook
from fastapi.testclient import TestClient
from vitrifit2.api import app


def measurement(client, technique, method):
    p=client.post("/api/projects",json={"name":"Synthetic"}).raise_for_status().json()["id"]
    s=client.post(f"/api/projects/{p}/samples",json={"name":"Synthetic"}).raise_for_status().json()["id"]
    spec=client.post(f"/api/v2/samples/{s}/specimens",json={"label":"Synthetic"}).raise_for_status().json()["id"]
    return client.post(f"/api/v2/specimens/{spec}/measurements",json={"technique":technique,"method":method}).raise_for_status().json()["id"]


def _run_thermal_guided_import():
    wb=Workbook()
    wb.active.title="Metadata"
    wb.active.append(["Synthetic workbook"])
    ws=wb.create_sheet("Heating")
    ws.append(["Temperature","Temperature","E prime","E double prime","Other"])
    ws.append(["C","C","MPa","MPa","note"])
    ws.append(["sample A","sample B","sample A","sample A","notes"])
    for t in range(20,141):
        ep=10**(3-2/(1+math.exp(-(t-80)/5)))
        ws.append([t,200+t,ep,ep*(.1+.3*math.exp(-((t-80)/9)**2)), "unmapped"])
    ws.append(["END"])
    buf=BytesIO();wb.save(buf);raw=buf.getvalue()
    with TestClient(app) as c:
        mid=measurement(c,"DMA","temperature_ramp")
        base=f"/api/v2/measurements/{mid}/thermal/workspace"
        up=c.post(base+"/files",files={"file":("synthetic.xlsx",raw)}).raise_for_status().json()
        assert up["kind"]==".xlsx" and up["sheets"]==["Metadata","Heating"]
        fid=up["file_id"]
        assert up["sha256"]==hashlib.sha256(raw).hexdigest()
        assert c.get(f"/api/v2/files/{fid}/raw").content==raw
        inspect=c.post(base+"/inspect",json={"file_id":fid,"sheet":"Heating","delimiter":",","from_row":1}).raise_for_status().json()
        assert inspect["column_count"]==5 and inspect["last_row"]==125
        assert inspect["preview"][0]["cells"][:2]==["Temperature","Temperature"]
        layout=dict(kind=".xlsx",sheet="Heating",first_row=4,last_row=124,delimiter=",",decimal_mark=".")
        body=dict(file_id=fid,columns={"temperature_c":"1","storage_modulus":"3","loss_modulus":"4"},layout=layout,reversal_threshold_c=5)
        tr=c.post(base+"/trace",json=body).raise_for_status().json()
        assert tr["trace"]["temperature_c"]==list(range(20,141)) and tr["csv_line"]==list(range(4,125))
        save={**body,"window":{"row_start":0,"row_end":120,"direction":"heating"},"modulus_unit":"MPa"}
        rec=c.post(base+"/analyses",json=save).raise_for_status().json()
        assert rec["config"]["layout"]==layout and rec["source_sha256"]==up["sha256"]
        assert c.get(f"/api/v2/thermal/workspace/analyses/{rec['analysis_id']}/verify").json()["reproduced"]
        for bad in [{"sheet":"Metadata"},{"sheet":"missing"},{"last_row":125},{"first_row":3},{"kind":".csv"},{"first_row":True},{"first_row":5.2}]:
            assert c.post(base+"/trace",json={**body,"layout":{**layout,**bad}}).status_code==422,bad
        assert c.post(base+"/trace",json={**body,"columns":{**body["columns"],"loss_modulus":"3"}}).status_code==422
        # DSC semicolon + decimal comma, multiple metadata rows, untouched original file.
        mid=measurement(c,"DSC","calorimetry")
        base=f"/api/v2/measurements/{mid}/thermal/workspace"
        raw=("Instrument export\r\nT;heat;note\r\nC;W/g;\r\n"+"\r\n".join(
            f"{t};{str(round(1+0.5/(1+math.exp(-(t-70)/4)),6)).replace('.',',')};ok" for t in range(20,121))+"\r\nEND\r\n").encode()
        up=c.post(base+"/files",files={"file":("synthetic.csv",raw)}).raise_for_status().json()
        layout=dict(kind=".csv",sheet=None,first_row=4,last_row=104,delimiter=";",decimal_mark=",")
        body=dict(file_id=up["file_id"],columns={"temperature_c":"1","heat_flow":"2"},layout=layout,reversal_threshold_c=5)
        tr=c.post(base+"/trace",json=body).raise_for_status().json()
        assert tr["trace"]["temperature_c"]==list(range(20,121))
        assert tr["csv_line"]==list(range(4,105))
        rec=c.post(base+"/analyses",json={**body,"heat_flow_unit":"W/g","window":{"row_start":0,"row_end":100,"direction":"heating"}}).raise_for_status().json()
        assert c.get(f"/api/v2/thermal/workspace/analyses/{rec['analysis_id']}/verify").json()["reproduced"]
        assert c.get(f"/api/v2/files/{up['file_id']}/raw").content==raw
        assert c.post(base+"/trace",json={**body,"layout":{**layout,"decimal_mark":"."}}).status_code==422
        # Windows-1252 export with physical leading blank rows and accent metadata.
        encoded=("\r\n\r\nInstrument;Température\r\nT;q\r\n"+"\r\n".join(
            f"{t};{str(round(1+0.5/(1+math.exp(-(t-70)/4)),6)).replace('.',',')}" for t in range(20,121))+"\r\n").encode("cp1252")
        up=c.post(base+"/files",files={"file":("synthetic-encoded.csv",encoded)}).raise_for_status().json()
        assert up["encodings"]==["windows-1252"] and not up["encoding_ambiguous"]
        fid=up["file_id"]
        inspect={"file_id":fid,"sheet":None,"delimiter":";","from_row":1,"encoding":"windows-1252"}
        prev=c.post(base+"/inspect",json=inspect).raise_for_status().json()
        assert prev["preview"][:3]==[{"row":1,"cells":[]},{"row":2,"cells":[]},{"row":3,"cells":["Instrument","Température"]}]
        assert prev["last_row"]==105
        layout=dict(kind=".csv",sheet=None,first_row=5,last_row=105,delimiter=";",decimal_mark=",",encoding="windows-1252")
        body=dict(file_id=fid,columns={"temperature_c":"1","heat_flow":"2"},layout=layout,reversal_threshold_c=5)
        tr=c.post(base+"/trace",json=body).raise_for_status().json()
        assert tr["csv_line"]==list(range(5,106)) and tr["trace"]["temperature_c"]==list(range(20,121))
        rec=c.post(base+"/analyses",json={**body,"heat_flow_unit":"W/g","window":{"row_start":0,"row_end":100,"direction":"heating"}}).raise_for_status().json()
        assert rec["config"]["layout"]==layout
        assert c.get(f"/api/v2/thermal/workspace/analyses/{rec['analysis_id']}/verify").json()["reproduced"]
        assert c.get(f"/api/v2/files/{fid}/raw").content==encoded
        assert c.post(base+"/inspect",json={**inspect,"encoding":"utf-8-sig"}).status_code==422
        for bad in ["utf-8-sig","latin-1",None]:
            assert c.post(base+"/trace",json={**body,"layout":{**layout,"encoding":bad}}).status_code==422
        assert c.post(base+"/trace",json={**body,"layout":{k:v for k,v in layout.items() if k!="encoding"}}).status_code==422
        for invalid in (b"\x81",b"\xff\xfea\x00",b"\r\n\r\n",b"\x00"):
            assert c.post(base+"/files",files={"file":("invalid.txt",invalid)}).status_code==422
        blank_utf=b"\n\nT,q\n20,1\n21,2\n22,3\n"
        up=c.post(base+"/files",files={"file":("blank-first.csv",blank_utf)}).raise_for_status().json()
        assert up["encodings"]==["utf-8-sig","windows-1252"]
        assert not up["encoding_ambiguous"]
        utf8 = encoded.decode("cp1252").encode("utf-8")
        up=c.post(base+"/files",files={"file":("synthetic-utf8.csv",utf8)}).raise_for_status().json()
        assert up["encoding_ambiguous"]
        prev=c.post(base+"/inspect",json={**inspect,"file_id":up["file_id"]}).raise_for_status().json()
        assert any("also decodes as UTF-8" in w for w in prev["warnings"])
        assert not c.post(base+"/inspect",json={**inspect,"file_id":up["file_id"],"encoding":"utf-8-sig"}).raise_for_status().json()["warnings"]
        # Legacy CSV mapping remains intact with no layout.
        raw=b"T,q\n20,1\n21,1.1\n22,1.2\n23,1.3\n24,1.4\n"
        fid=c.post(base+"/files",files={"file":("legacy.csv",raw)}).raise_for_status().json()["file_id"]
        tr=c.post(base+"/trace",json={"file_id":fid,"columns":{"temperature_c":"T","heat_flow":"q"},"reversal_threshold_c":5}).raise_for_status().json()
        assert tr["csv_line"]==[2,3,4,5,6]
    print("PASS native workbook and locale text: preview, mapping, raw bytes, analysis, verification and legacy CSV")


def test_thermal_guided_import():
    with TemporaryDirectory() as tmp, patch.dict("os.environ", {"VITRIFIT2_DATA_DIR":tmp}):
        _run_thermal_guided_import()


if __name__=="__main__":
    test_thermal_guided_import()
