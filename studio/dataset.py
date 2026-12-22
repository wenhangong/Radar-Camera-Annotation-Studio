"""Read paired exports and validate image geometry without modifying the inputs."""
import json
import math
import re
import struct
from decimal import Decimal
from pathlib import Path
from .common import encode, index, read, require, rows, sha

def boxes(t, row):
    submitted = [
        a
        for a in t.get("annotations", [])
        if not a.get("was_cancelled") and not a.get("cancelled")
    ]
    require(
        len(submitted) <= 1,
        "Multiple submissions require adjudication for " + row["global_id"],
    )
    w, h = int(row["camera_width"]), int(row["camera_height"])
    result = []
    for a in submitted:
        for r in a.get("result", []):
            if r.get("type") != "rectanglelabels":
                continue
            v = r["value"]
            (cls,) = v["rectanglelabels"]
            require(isinstance(cls, str) and cls, "Invalid source class")
            require(all(type(v[k]) in (int, float) and math.isfinite(v[k])
                        for k in ("x", "y", "width", "height")), "Invalid source rectangle")
            require(
                r.get("original_width", w) == w
                and r.get("original_height", h) == h
                and not r.get("image_rotation", 0)
                and not v.get("rotation", 0),
                "Invalid source transform",
            )
            xywh = [
                float(v[k]) * scale / 100
                for k, scale in zip(("x", "y", "width", "height"), (w, h, w, h))
            ]
            x, y, b, d = xywh
            require(
                min(x, y) >= -0.02
                and min(b, d) > 0
                and x + b <= w + 0.02
                and y + d <= h + 0.02,
                "Invalid region " + row["global_id"],
            )
            result.append(dict(id=r["id"], annotation=a["id"], cls=cls, box=xywh))
    index(result, lambda b: b["id"])
    return result, submitted


CAM = "camera_bag_timestamp_ns"
RAD = "radar_bag_timestamp_ns"
DELTA = "radar_minus_camera_ms"
VERSION = "radar-camera-studio/1"


def safe(root, name):
    """Only literal, regular files. Reject redirected ancestors as well."""
    path = root / name
    require(path.is_relative_to(root) and path.resolve() == path and path.is_file(),
            f"Missing or redirected file: {name}")
    return path


def transform(matrix, point):
    x, y = point
    return [a*x + b*y + c for a, b, c in matrix]


def inverse(matrix):
    (a, b, c), (d, e, f) = matrix
    det = a*e - b*d
    require(abs(det) > 1e-10, "Singular radar transform")
    return [[e/det, -b/det, (b*f-e*c)/det], [-d/det, a/det, (d*c-a*f)/det]]


def assignment(root, times):
    """Assignment PNGs already include the rotation described by transform_2x3."""
    cams, rads = [index(rows(safe(root, s + "_manifest.csv"))) for s in ("camera", "radar")]
    result = {}
    for g, t in times.items():
        c, r = cams[g], rads[g]
        for s, m in (("camera", c), ("radar", r)):
            require(m["file"] == t[s+"_file"] and m["member_id"] == t["member_id"]
                    and m["bag_timestamp_ns"] == t[s+"_bag_timestamp_ns"]
                    and m["source_message_id"] == t[s+"_message_id"]
                    and m["header_timestamp_ns"] == t[s+"_header_timestamp_ns"],
                    "Assignment mismatch " + g)
        f = json.loads(r["transform_2x3"])
        require(r["rotation_angle_deg"] == t["radar_rotation_angle_deg"]
                and r["heading_status"] == t["heading_status"], "Heading mismatch " + g)
        result[g] = dict(t, camera_width=c["width"], camera_height=c["height"],
            task_id=t["label_studio_task_id"], annotation_id=t["label_studio_annotation_id"],
            display_version="assignment", rotation_status="ready", camera_geometry="native",
            camera_sha256=c["png_sha256"], radar_sha256=r["png_sha256"],
            original_size="[1920,1080]", output_size=json.dumps([int(r["width"]), int(r["height"])]),
            forward=r["transform_2x3"], inverse=json.dumps(inverse(f)))
    return result


def submitted(task, t, r):
    g = t["global_id"]
    d = task["data"]
    require(all(d[k] == t[k] for k in ("global_id", "member_id", CAM, RAD, DELTA,
                                         "camera_file", "radar_file"))
            and all(d[k] == t[k] for k in d.keys() & t.keys()), "Task metadata mismatch " + g)
    require(all(t[k] == r[k] for k in ("member_id", "global_id", CAM, RAD, DELTA)),
            "Manifest mismatch " + g)
    for s, field in (("camera", "image"), ("radar", "paired_image")):
        name = f"{s}/{g}.png"
        require(t[s+"_file"] == name and d[field] == "/data/local-files/?d=" + name,
                "Image key mismatch " + g)
        for suffix in ("_message_id", "_header_timestamp_ns"):
            k = s + suffix
            if k in r:
                require(t[k] == r[k], "Sensor metadata mismatch " + g)
    require(t[CAM].isdecimal() and t[RAD].isdecimal()
            and Decimal(t[DELTA]) * 1000000 == int(t[RAD]) - int(t[CAM]),
            "Timestamp mismatch " + g)
    regions, subs = boxes(task, r)
    require(len(subs) == 1, "Expected a submitted annotation " + g)
    sub = subs[0]
    require(str(task["id"]) == t["label_studio_task_id"] == r["task_id"]
            and str(sub["id"]) == t["label_studio_annotation_id"] == r["annotation_id"]
            and sub["task"] == task["id"] and task["id"] is not None and sub["id"] is not None,
            "Task or submission mismatch " + g)
    items = index(sub["result"], lambda x: x["id"])
    require(all(isinstance(k, str) and k and "|" not in k and not k.startswith("@")
                for k in items), "Invalid region ID")
    require(all(i["type"] in ("choices", "rectanglelabels") for i in items.values()),
            "Unsupported geometry " + g)
    require(len(regions) == int(r.get("camera_boxes", len(regions))), "Region count mismatch " + g)
    for b in regions:
        item = items[b["id"]]
        b.update(percent=[item["value"][k] for k in ("x", "y", "width", "height")],
                 source=item.get("origin", "submitted"), annotation=str(sub["id"]))
    return regions, [i["value"]["choices"] for i in items.values() if i["type"] == "choices"]


class Dataset:
    def __init__(self, dataset, voyage, member):
        self.dataset, self.voyage, self.member = dataset, voyage, member
        self.reviewer = "personal"
        self.rows, self.refs, self.tasks, self.by_id = {}, {}, {}, {}
        self.paths, self.candidates = {}, {}
        self.demo = False

    def add(self, r, regions, choices):
        g = r["global_id"]
        size, native = [json.loads(r[k]) for k in ("output_size", "original_size")]
        camera = [int(r["camera_width"]), int(r["camera_height"])]
        for dims in (size, native, camera):
            require(len(dims) == 2 and all(type(n) is int and 0 < n <= 32768 for n in dims),
                    "Invalid image dimensions " + g)
        forward, inv = [json.loads(r[k]) for k in ("forward", "inverse")]
        expected = inverse(forward)
        require(math.isfinite(float(r["radar_rotation_angle_deg"])), "Invalid heading " + g)
        require(len(inv) == 2 and all(len(row) == 3 for row in inv)
                and all(abs(u-v) < 1e-7 for a, b in zip(inv, expected) for u, v in zip(a, b)),
                "Inconsistent affine " + g)
        self.rows[g] = r
        self.refs[g] = index(regions, lambda b: b["id"])
        self.by_id[g] = dict(id=g, camera=r[CAM], radar=r[RAD], delta=r[DELTA],
            task=r["task_id"], annotation=r["annotation_id"], regions=regions, choices=choices,
            cameraSize=camera, size=size, native=native, forward=forward, inverse=inv,
            geometry=r["camera_geometry"], status=r.get("camera_status", "submitted" if regions else "submitted_empty"),
            display=r.get("display_version") or "heading-up-v1", heading=r.get("heading_status", ""),
            warning=r.get("display_review", ""), angle=r["radar_rotation_angle_deg"],
            ready=True, candidates=[])

    def finish(self):
        self.frames = sorted(self.by_id.values(), key=lambda f: (int(f["camera"]), f["id"]))
        require(self.frames, "Empty selection")
        self.snapshot = sha(encode([VERSION, self.dataset, self.voyage, self.member, self.frames,
            [[self.rows[f["id"]][s+"_sha256"] for s in ("camera", "radar")] for f in self.frames]]))
        return self

    def image(self, g, sensor):
        if self.demo:
            from .demo import picture
            return picture(g, sensor)
        root, name = self.paths[g, sensor]
        raw = safe(root, name).read_bytes()
        f = self.by_id[g]
        dims = f["size" if sensor == "radar" else "cameraSize"]
        require(raw[:8] == b"\x89PNG\r\n\x1a\n" and raw[12:16] == b"IHDR"
                and list(struct.unpack(">II", raw[16:24])) == dims
                and sha(raw) == self.rows[g][sensor + "_sha256"], "Image mismatch " + g)
        return raw

    def proposals(self, records):
        from .store import check_rect
        seen = set()
        for row in records:
            g = row["frame_id"]
            if g not in self.rows or not row["radar_region_id"]:
                continue
            r = self.rows[g]
            for k, field in (("member_id","member_id"), ("camera_timestamp_ns",CAM),
                             ("radar_timestamp_ns",RAD), ("task_id","task_id"),
                             ("camera_file","camera_file"), ("radar_file","radar_file")):
                require(row[k] == r[field], "Proposal source mismatch " + g)
            rid = row["camera_region_id"]
            require(not rid or (rid in self.refs[g] and row["camera_source_annotation_id"] == r["annotation_id"]),
                    "Proposal region mismatch " + g)
            require(row.get("delta_ms",r[DELTA]) == r[DELTA], "Proposal time difference mismatch")
            for key, field in (("camera_message_id","camera_message_id"),("radar_message_id","radar_message_id"),
                               ("radar_frame_in_message","frame_in_message")):
                if field in r and key in row:
                    require(row[key] == r[field], "Proposal message mismatch " + g)
            ident = row["radar_region_id"]
            require(ident not in seen, "Duplicate radar ID " + ident)
            seen.add(ident)
            box = json.loads(row["radar_bbox_heading_up"])
            check_rect(self, g, box)
            corners = json.loads(row["radar_native_coordinates"])
            require(len(corners) == 4 and all(math.dist(a, b) < .002 for a, b in
                    zip(corners, self.original(g, box))), "Proposal coordinate mismatch " + g)
            proposal = dict(id=ident, box=box, camera=rid, cls=row["class"],
                track=row["target_id"], source=row["identity_source"], status=row["status"],
                revision=row["revision"], snapshot=row["snapshot"])
            self.by_id[g]["candidates"].append(proposal)
            self.candidates[g, ident] = proposal

    def original(self, g, rect):
        a, b = json.loads(self.rows[g]["inverse"])
        x, y, w, h = rect
        return [
            [a[0] * i + a[1] * j + a[2], b[0] * i + b[1] * j + b[2]]
            for i, j in [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
        ]

    def empty_status(self, g):
        return self.by_id[g]["status"]


def load(root, dataset, voyage, member, media=None, matches=None, span=None):
    """One explicit namespace per server. Input folders are always read-only."""
    require(all(re.fullmatch(r"[a-zA-Z0-9_.-]{1,80}", v) and v not in (".", "..")
                for v in (dataset, voyage, member)), "Invalid dataset, voyage or member")
    ds = Dataset(dataset, voyage, member)
    root = Path(root).absolute()
    media = Path(media).absolute() if media else root
    tasks = index(read(safe(root, "camera_annotations.json")), lambda t: t["data"]["global_id"])
    times = index(rows(safe(root, "paired_timestamps.csv")))
    paired = (root / "paired_manifest.csv").exists()
    manifest = index(rows(safe(root, "paired_manifest.csv"))) if paired else assignment(media, times)
    require(tasks.keys() == times.keys() == manifest.keys(), "Incomplete source keys")
    for field in ("label_studio_task_id", "label_studio_annotation_id"):
        index(times.values(), lambda r: r[field])
    require(len({r.get("display_version") for r in manifest.values()}) == 1, "Mixed displays")
    if span:
        require(re.fullmatch(r"[0-9]{4}:[0-9]{4}", span), "Expected NNNN:NNNN")
        lo, hi = span.split(":")
    for g, t in times.items():
        require(re.fullmatch("[0-9]{4}", g) and t["member_id"] == member, "Wrong member or frame key")
        if span and not lo <= g <= hi:
            continue
        r = manifest[g]
        for k, v in (("dataset",dataset), ("voyage",voyage)):
            require(all(x.get(k, v) == v for x in (t, r, tasks[g]["data"])), "Wrong " + k)
        regions, choices = submitted(tasks[g], t, r)
        require(r["rotation_status"] == "ready", "Missing heading-up image " + g)
        directory = {"red-hdg-display-v2":"radar_display_heading_up",
                     "":"radar_original_heading_up", "assignment":"radar"}[r.get("display_version", "")]
        for s, folder, base in (("camera","camera",media), ("radar",directory,root if paired else media)):
            name = f"{folder}/{g}.png"
            require(r[s+"_file"] == (member + "/" if paired else "") + name, "Wrong media name " + g)
            ds.paths[g, s] = base, name
        ds.tasks[g] = {"annotations":[{"id":r["annotation_id"]}]}
        ds.add(r, regions, choices)
        for sensor in ("camera", "radar"):
            ds.image(g, sensor)
    if matches:
        path = Path(matches).absolute()
        require(path.suffix.lower() == ".csv", "Select a CSV file with radar suggestions")
        ds.proposals(rows(safe(path.parent, path.name)))
    return ds.finish()
