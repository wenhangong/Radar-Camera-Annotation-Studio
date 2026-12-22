"""Exercise imports and journal operations with disposable fixtures."""
import csv
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest
import zipfile
import zlib

from studio.common import csv_bytes, encode, sha
from studio.dataset import load, transform
from studio.demo import demo
from studio.export import files, package
from studio.store import Store


def png(w, h):
    def chunk(tag, data):
        return struct.pack(">I", len(data))+tag+data+struct.pack(">I", zlib.crc32(tag+data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B",w,h,8,2,0,0,0))
            + chunk(b"IDAT", zlib.compress(bytes((3*w+1)*h)))+chunk(b"IEND", b""))


class Import(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.tasks, self.timestamps, self.paired = [], [], []
        for g, task, sub in [("0377",389,404), ("0365",377,392)]:
            ns = 1787827176707487384+int(g)*10**9
            pair = dict(member_id="member_01", global_id=g, camera_file=f"camera/{g}.png",
                        radar_file=f"radar/{g}.png", camera_bag_timestamp_ns=str(ns),
                        radar_bag_timestamp_ns=str(ns-1234567), radar_minus_camera_ms="-1.234567")
            data = dict(pair, image="/data/local-files/?d=camera/"+g+".png",
                        paired_image="/data/local-files/?d=radar/"+g+".png")
            obj = dict(id="original-0007", type="rectanglelabels", origin="prediction",
                       original_width=96, original_height=64, image_rotation=0,
                       value=dict(x=10.4,y=4,width=6,height=3.1,rotation=0,rectanglelabels=["boat"]))
            self.tasks.append(dict(id=task, data=data, annotations=[dict(id=sub,task=task,
                was_cancelled=False,result=[obj])], predictions=[{"status":"CONFIRMED"}]))
            self.timestamps.append(dict(pair,label_studio_task_id=str(task),label_studio_annotation_id=str(sub)))
            row = dict(pair,task_id=str(task),annotation_id=str(sub),camera_width=96,camera_height=64,
                camera_file=f"member_01/camera/{g}.png", radar_file=f"member_01/radar_display_heading_up/{g}.png",
                radar_rotation_angle_deg="90", original_size="[96,64]",output_size="[64,96]",
                forward="[[0,-1,64],[1,0,0]]",inverse="[[0,1,0],[-1,0,64]]",camera_geometry="native",
                rotation_status="ready",display_version="red-hdg-display-v2")
            for sensor, dims in [("camera",(96,64)),("radar",(64,96))]:
                out = self.root/row[sensor+"_file"].split("/",1)[1]
                out.parent.mkdir(exist_ok=True)
                raw = png(*dims)
                out.write_bytes(raw)
                row[sensor+"_sha256"] = sha(raw)
            self.paired.append(row)
        self.timestamps.reverse()

    def load(self, voyage="v1"):
        for name, data in [("paired_manifest.csv",self.paired), ("paired_timestamps.csv",self.timestamps)]:
            (self.root/name).write_bytes(csv_bytes(data))
        (self.root/"camera_annotations.json").write_bytes(encode(self.tasks))
        return load(self.root,"test",voyage,"member_01")

    def test_unordered_lossless_and_affine(self):
        ds = self.load()
        self.assertNotEqual(ds.snapshot,self.load("v2").snapshot)
        self.assertEqual([(f["id"],f["task"]) for f in ds.frames],[("0365","377"),("0377","389")])
        self.assertEqual(ds.by_id["0377"]["camera"], "1787827553707487384")
        b = ds.refs["0377"]["original-0007"]
        self.assertEqual(b["source"],"prediction")
        self.assertEqual(b["percent"],[10.4,4,6,3.1])
        corners = ds.original("0377",[10,20,7,4])
        self.assertEqual([transform(ds.by_id["0377"]["forward"],p) for p in corners],
                         [[10,20],[17,20],[17,24],[10,24]])

    def test_duplicate_keys(self):
        self.timestamps.append(self.timestamps[0])
        with self.assertRaises(ValueError):
            self.load()
        self.timestamps.pop()
        self.timestamps[0]["label_studio_task_id"]="389"
        with self.assertRaises(ValueError):
            self.load()
        self.timestamps[0]["label_studio_task_id"]="377"
        result = self.tasks[0]["annotations"][0]["result"]
        result.append(result[0])
        with self.assertRaises(ValueError):
            self.load()

    def test_member_submission_and_choices(self):
        task = self.tasks[0]
        annotation = task["annotations"][0]
        annotation["result"].append(dict(id="choice", type="choices", value={"choices": ["complete"]}))
        self.assertEqual(self.load().by_id["0377"]["choices"], [["complete"]])
        for rec, key, value in [(task["data"], "member_id", "member_02"),
                                (annotation, "was_cancelled", True),
                                (annotation["result"][0]["value"], "rotation", 10),
                                (annotation["result"][0]["value"], "width", 0)]:
            with self.subTest(field=key):
                old = rec[key]
                rec[key] = value
                with self.assertRaises(ValueError):
                    self.load()
                rec[key] = old

    def test_missing_redirect_and_hash(self):
        img=self.root/"camera/0377.png"
        img.unlink()
        with self.assertRaises(ValueError):
            self.load()
        img.symlink_to(self.root/"camera/0365.png")
        with self.assertRaises(ValueError):
            self.load()
        img.unlink()
        img.write_bytes(png(96,64)+b"extra")
        with self.assertRaises(ValueError):
            self.load()

    def test_bad_metadata(self):
        for rec,key,val in [(self.tasks[0]["annotations"][0],"task",377),
                            (self.tasks[0]["data"],"camera_bag_timestamp_ns","12"),
                            (self.paired[0],"inverse","[[0,1,0],[1,0,0]]"),
                            (self.paired[0],"camera_file","../camera/0377.png")]:
            old=rec[key]
            rec[key]=val
            with self.assertRaises(ValueError):
                self.load()
            rec[key]=old


class Journal(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ds=demo()
        self.ds.db=Path(tmp.name)/"test.sqlite3"
        self.store=Store(self.ds)
        self.g="0031"
        self.r="boat-0031"

    def send(self,op,**kwargs):
        arg=dict(frame=self.g,region=self.r,revision=self.store.load()["revision"],
                 snapshot=self.ds.snapshot,op=op)
        arg.update(kwargs)
        return self.store.write(arg)

    @property
    def obs(self):
        return self.store.load()["state"]["obs"][self.g+"|"+self.r]

    def adopt(self):
        return self.send("adopt",candidate="echo-"+self.r,confirm=True)["target"]

    def confirm(self):
        return self.send("batch_confirm",components=[b["id"] for b in self.obs["boxes"]])["batch"]

    def test_no_pair_and_decisions(self):
        self.assertEqual(len(files(self.ds,self.store.load(True))["confirmed_pairs.csv"].splitlines()),1)
        for status in ("MATCHED","CONFIRMED","keep_echo","reviewed_echoes"):
            with self.assertRaises(ValueError):
                self.send("decide",status=status)
        for status in ("UNCERTAIN","NOT_OBSERVED","REJECTED","PENDING"):
            self.send("decide",status=status)
            self.assertEqual(self.obs["status"],status)
        self.adopt()
        self.send("decide",status="UNCERTAIN")
        self.assertFalse(self.confirm()["confirmed"])
        self.assertEqual(self.obs["status"],"UNCERTAIN")
        self.assertEqual(len(self.obs["boxes"]),1)

    def test_group_split_detach_and_relink(self):
        t=self.adopt()
        self.send("group",target=t,box=[440,240,15,12])
        part=self.obs["boxes"][0]["id"]
        self.assertTrue(self.send("batch_confirm",components=[part])["batch"]["issues"])
        self.confirm()
        self.assertEqual(len(files(self.ds,self.store.load(True))["confirmed_pairs.csv"].splitlines()),2)
        self.send("separate",component=part)
        self.assertEqual(self.obs["status"],"PENDING")
        other=next(k[5:] for k in self.store.load()["state"]["obs"] if "@radar:" in k)
        self.send("link",source=other,group=True,confirm=True)
        self.assertEqual(len(self.obs["boxes"]),2)
        self.confirm()
        self.send("unassign",target=t,confirm=True)
        self.assertFalse(self.obs["boxes"])
        self.send("undo")
        self.assertEqual(self.obs["status"],"MATCHED")
        self.send("camera_delete",confirm=True)
        self.assertEqual(next(iter(self.store.load()["state"]["obs"].values()))["status"],"RADAR_ONLY")

    def test_split_each_sensor_does_not_transfer_confirmation(self):
        self.adopt()
        self.confirm()
        old = self.store.load()["state"]
        self.send("split_box", sensor="camera", axis="x", fraction=.4)
        self.assertEqual(self.obs["status"],"PENDING")
        self.assertEqual(len(self.store.load()["state"]["camera"]),2)
        self.send("undo")
        self.assertEqual(self.store.load()["state"], old)
        self.send("split_box", sensor="radar", component=self.obs["boxes"][0]["id"],
                  axis="y", fraction=.6)
        self.assertEqual(self.obs["status"],"PENDING")
        self.assertCountEqual([v["status"] for v in self.store.load()["state"]["obs"].values()],
                              ["PENDING","RADAR_ONLY"])
        self.assertEqual(len(files(self.ds,self.store.load(True))["confirmed_pairs.csv"].splitlines()),1)

    def test_one_to_one_and_replacement(self):
        t=self.adopt()
        self.confirm()
        other=self.send("camera_add",cls="boat",box=[42,80,40,20])["region"]
        with self.assertRaises(ValueError):
            self.send("reuse",region=other,target=t)
        with self.assertRaises(ValueError):
            self.send("adopt",region=other,candidate="echo-"+self.r,confirm=True)
        self.send("reuse",frame="0032",region="boat-0032",target=t)
        self.send("reassign",from_target=t,new_id=True)
        self.assertEqual(self.obs["status"],"PENDING")
        self.confirm()
        self.send("camera_edit",box=[200.2,400.5,110,42])
        self.assertEqual(self.obs["status"],"PENDING")
        self.confirm()
        self.send("delete",target=self.obs["target"],component=self.obs["boxes"][0]["id"])
        self.assertEqual(self.obs["status"],"PENDING")
        self.assertFalse(self.obs["confirmed_at"])

    def test_stale_and_duplicate_delivery(self):
        self.send("note",notes="first",request_id="ack")
        with self.assertRaises(ValueError):
            self.send("note",notes="stale",revision=0)
        self.assertTrue(self.send("note",revision=0,notes="first",request_id="ack")["duplicate"])
        self.assertEqual(self.store.load()["revision"],1)
        self.assertEqual(self.obs["notes"],"first")

    def test_export_recovery(self):
        self.adopt()
        self.confirm()
        self.send("note",notes="observation")
        self.send("undo")
        backup=self.store.load(True)
        with zipfile.ZipFile(io.BytesIO(package(files(self.ds,backup)))) as z:
            self.assertIsNone(z.testzip())
            for name,digest in json.loads(z.read("checksums.json")).items():
                self.assertEqual(sha(z.read(name)),digest)
            data=json.loads(z.read("annotation_backup.json"))
            rows=list(csv.DictReader(io.StringIO(z.read("confirmed_pairs.csv").decode("utf-8-sig"))))
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]["global_id"],self.g)
            self.assertEqual(rows[0]["shared_id"],"001")
            self.assertEqual(len(json.loads(rows[0]["radar_native_corners"])[0]),4)
            self.assertIn(b"UNADOPTED",z.read("issues.csv"))
            self.assertIn(b"UNREVIEWED",z.read("review_status.csv"))
        self.ds.db=self.ds.db.with_name("restored.db")
        self.store=Store(self.ds)
        with self.assertRaises(ValueError):
            self.send("restore",backup={**data,"schema":"wrong"},confirm=True)
        self.send("restore",backup=data,confirm=True)
        self.assertEqual(Store(self.ds).load(True),backup)
        self.send("redo")
        self.assertEqual(self.obs["notes"],"observation")
        self.send("restore",backup=data,confirm=True)
        self.assertEqual(self.obs["notes"],"")
        self.send("undo")
        self.assertEqual(self.obs["notes"],"observation")


if __name__=="__main__":
    unittest.main()
