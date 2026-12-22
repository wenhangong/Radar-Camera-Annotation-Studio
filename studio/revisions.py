"""Non-destructive camera revisions. Native IDs and pixels never change in Dataset."""

import math
import re
import uuid
from .common import require

CLASSES = ("ship", "boat", "sailboat", "seamarks", "unknown", "jetski")


def current(ds, s, g, rid):
    b = s.get("camera", {}).get(g + "|" + rid, ds.refs[g].get(rid))
    return b if b and not b.get("deleted") else None


def frame_refs(ds, s, g):
    result = ds.refs[g].copy()
    for key, b in s.get("camera", {}).items():
        if key.startswith(g + "|"):
            if b.get("deleted"):
                result.pop(b["id"], None)
            else:
                result[b["id"]] = b
    return result


def submission(ds, g):
    return next(
        (
            a
            for a in ds.tasks[g].get("annotations", [])
            if not a.get("was_cancelled") and not a.get("cancelled")
        ),
        None,
    )


def check_revision(ds, key, b):
    g, r = key.split("|", 1)
    require(
        g in ds.refs and b["id"] == r and b["cls"] in CLASSES, "Invalid camera region"
    )
    src = ds.refs[g].get(r)
    require(
        (src and b["origin"] == "modified")
        or (not src and b["origin"] == "added" and re.fullmatch("cam_[a-f0-9]{32}", r)),
        "Invalid camera source",
    )
    require(
        b["annotation"] == (submission(ds, g) or {}).get("id")
        and b["created"]
        and b["updated"]
        and b["reviewer"]
        and type(b["deleted"]) is bool,
        "Incomplete camera provenance",
    )
    W, H = ds.by_id[g]["cameraSize"]
    box = b["box"]
    require(
        isinstance(box, list)
        and len(box) == 4
        and all(type(n) in (float, int) and math.isfinite(n) for n in box),
        "Invalid camera rectangle",
    )
    x, y, w, h = box
    require(
        (src and box == src["box"])
        or (
            min(x, y) >= 0 and min(w, h) > 0 and x + w <= W + 1e-8 and y + h <= H + 1e-8
        ),
        "Camera box must be inside the original image",
    )


def revise(ds, s, p, now, pending):
    g, op = p["frame"], p["op"]
    rid = p["region"] = "cam_" + uuid.uuid4().hex if op == "camera_add" else p["region"]
    key = g + "|" + rid
    old = current(ds, s, g, rid)
    require(op == "camera_add" or old, "Select a current camera box")
    b = dict(
        old
        or dict(id=rid, annotation=(submission(ds, g) or {}).get("id"), origin="added")
    )
    b.setdefault("origin", "modified")
    b.setdefault("created", now)
    b.update(reviewer=ds.reviewer, updated=now, deleted=op == "camera_delete")
    obs = s["obs"]
    o = obs.get(key)
    t = o["target"] if o else ""
    if b["deleted"]:
        if o:
            require(
                not (o["boxes"] or t) or p.get("confirm") is True,
                "Confirm detaching this camera observation. Radar boxes will be kept.",
            )
            del obs[key]
            if o["boxes"]:
                pending(o)
                o.update(
                    status="RADAR_ONLY",
                    detached_from=rid,
                    reviewer=ds.reviewer,
                    updated=now,
                    identity_source="human_corrected",
                )
                obs[g + "|@radar:" + uuid.uuid4().hex] = o
    else:
        for field in ("cls", "box"):
            if field in p:
                b[field] = p[field]
        check_revision(ds, key, b)
        if old and all(b[k] == old[k] for k in ("cls", "box")):
            return t
        s["empty"].pop(g, None)
        if o:
            pending(o)
            o.update(
                reviewer=ds.reviewer, updated=now, review_reason="Camera corrected"
            )
            # A local edit must never reclassify other observations in a track.
            if t and b["cls"] != old["cls"]:
                others = [k for k, v in obs.items() if k != key and v["target"] == t]
                if all(
                    not k[5:].startswith("@radar:")
                    and current(ds, s, k[:4], k[5:])["cls"] == b["cls"]
                    for k in others
                ):
                    s["targets"][t]["cls"] = b["cls"]
    s["camera"][key] = b
    return t
