"""Export review decisions, confirmed targets, and a restorable journal."""
import io
import zipfile
from .common import encode, sha, csv_bytes
from .revisions import frame_refs
from .store import is_radar, unassigned

def package(contents):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as z:
        for name, value in contents.items():
            z.writestr(name, value)
        z.writestr(
            "checksums.json", encode({name: sha(v) for name, v in contents.items()})
        )
    return out.getvalue()


FIELDS = """dataset voyage member_id global_id task_id annotation_id camera_ns radar_ns delta_ms
camera_region_id class shared_id status camera_xywh_px original_percent original_class camera_size
camera_source radar_size native_size radar_heading_up_xywh radar_native_corners component_ids
source_radar_ids source_tracks identity_source reviewed_by confirmed_at notes snapshot revision""".split()
ISSUES = ["global_id", "region_id", "reason"]


def files(ds, backup):
    state = backup["state"]
    reviewed, confirmed, issues = [], [], []
    for frame in ds.frames:
        g = frame["id"]
        refs = frame_refs(ds, state, g)
        for k, o in state["obs"].items():
            if k.startswith(g+"|@radar:"):
                refs[k[5:]] = dict(cls=state["targets"][o["target"]]["cls"])
        used = set()
        for rid, ref in refs.items():
            o = state["obs"].get(g+"|"+rid, {})
            old = ds.refs[g].get(rid, {})
            status = "UNREVIEWED" if unassigned(o) else o.get("status", "UNREVIEWED")
            boxes = o.get("boxes", [])
            sources = [b["source_id"] for b in boxes if "source_id" in b]
            used.update(sources)
            record = dict(dataset=ds.dataset, voyage=ds.voyage, member_id=ds.member, global_id=g,
                task_id=frame["task"], annotation_id=frame["annotation"], camera_ns=frame["camera"],
                radar_ns=frame["radar"], delta_ms=frame["delta"], camera_region_id="" if is_radar(rid) else rid,
                shared_id=o.get("target", ""), status=status, camera_xywh_px=ref.get("box"),
                original_percent=old.get("percent"), original_class=old.get("cls"), camera_size=frame["cameraSize"],
                camera_source=old.get("source", ref.get("origin")), radar_size=frame["size"],
                native_size=frame["native"], radar_heading_up_xywh=[b["box"] for b in boxes],
                radar_native_corners=[ds.original(g, b["box"]) for b in boxes],
                component_ids=[b["id"] for b in boxes], source_radar_ids=sources,
                source_tracks=[ds.candidates[g,i]["track"] for i in sources],
                identity_source=o.get("identity_source"), reviewed_by=o.get("reviewer"),
                confirmed_at=o.get("confirmed_at"), notes=o.get("notes"), snapshot=ds.snapshot,
                revision=backup["revision"])
            record["class"] = ref["cls"]
            reviewed.append(record)
            if status == "MATCHED":
                confirmed.append(record)
            elif status != "REJECTED":
                issues.append(dict(global_id=g, region_id=rid, reason=status))
        for candidate in frame["candidates"]:
            if candidate["id"] not in used:
                issues.append(dict(global_id=g, region_id=candidate["id"], reason="UNADOPTED"))
        if not refs:
            issues.append(dict(global_id=g, region_id="", reason="NO_OBSERVATIONS"))
        if frame["warning"] or frame["geometry"] != "native":
            issues.append(dict(global_id=g, region_id="", reason=frame["warning"] or "UNVERIFIED_GEOMETRY"))
    return {"annotation_backup.json": encode(dict(backup, dataset=ds.dataset, voyage=ds.voyage,
            frames=ds.frames, coordinates="Camera native XYWH. Radar heading-up XYWH. Native TL TR BR BL.",
            media={g:{k:r[k] for k in ("camera_file","radar_file","camera_sha256","radar_sha256")} for g,r in ds.rows.items()})),
            "confirmed_pairs.csv":csv_bytes(confirmed, FIELDS), "review_status.csv":csv_bytes(reviewed, FIELDS),
            "issues.csv":csv_bytes(issues, ISSUES)}
