"""Transactional per-member annotation journal. Imported camera results remain immutable."""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import math
import re
import sqlite3
import uuid
from .common import encode, require
from .dataset import VERSION

from .revisions import current, frame_refs, revise, check_revision

DECISIONS = {
    "MATCHED",
    "CAMERA_ONLY",
    "RADAR_NOT_DISTINGUISHABLE",
    "RADAR_NOT_VISIBLE",
    "AMBIGUOUS",
    "UNCERTAIN",
    "REVIEW_LATER",
    "REJECTED",
    "NOT_OBSERVED",
    "PENDING",
    "RADAR_ONLY",
}
NEGATIVE = {"CAMERA_ONLY", "RADAR_NOT_DISTINGUISHABLE", "RADAR_NOT_VISIBLE"}
RESOLVED = NEGATIVE | {"MATCHED", "REJECTED"}
TABLES = ("targets", "obs", "empty", "camera")


def now():
    return datetime.now(timezone.utc).isoformat()


def initial():
    return dict(targets={}, obs={}, empty={}, camera={}, next_id=1)


def diff(a, b):
    return [
        [t, k, a[t].get(k), b[t].get(k)]
        for t in TABLES
        for k in sorted(a[t].keys() | b[t].keys())
        if a[t].get(k) != b[t].get(k)
    ]


def apply(state, delta, inverse=False):
    for table, key, old, new in delta:
        value = old if inverse else new
        if value is None:
            state[table].pop(key, None)
        else:
            state[table][key] = value


def is_radar(r):
    return r.startswith("@radar:")


def unassigned(o):
    return (
        o.get("identity_source") == "manual_unassigned"
        and o.get("status") == "PENDING"
        and not o.get("target")
        and not o.get("boxes")
    )


def check_rect(ds, g, box):
    require(ds.by_id[g]["ready"], "No verified heading-up image")
    require(
        isinstance(box, list)
        and len(box) == 4
        and all(type(v) in (float, int) and math.isfinite(v) for v in box),
        "Invalid radar rectangle",
    )
    x, y, w, h = box
    W, H = ds.by_id[g]["size"]
    require(
        x >= 0 and y >= 0 and w >= 1 and h >= 1 and x + w <= W and y + h <= H,
        "Box outside image or smaller than one pixel",
    )
    corners = ds.original(g, box)
    width, height = ds.by_id[g]["native"]
    require(
        all(-0.5 <= a <= width and -0.5 <= b <= height for a, b in corners),
        "Keep the entire box inside the original radar image",
    )


def validate(ds, state):
    state.setdefault("camera", {})
    require(
        set(state) == set(TABLES) | {"next_id"} and type(state["next_id"]) == int,
        "Invalid backup structure",
    )
    for key, b in state["camera"].items():
        check_revision(ds, key, b)
    used = set()
    ids = set()
    regions = set()
    adopted = set()
    for t, target in state["targets"].items():
        if target.get("physical_id"):
            require(
                re.fullmatch(r"P[0-9]{3,8}", target["physical_id"]),
                "Invalid physical alias",
            )
        require(
            re.fullmatch(r"[0-9]{3,8}", t)
            and 0 < int(t) < state["next_id"]
            and f"{int(t):03d}" == t
            and isinstance(target["ended"], bool)
            and isinstance(target["cls"], str),
            "Bad target",
        )
    for key, o in state["obs"].items():
        g, r = key.split("|", 1)
        require(
            g in ds.refs and (current(ds, state, g, r) or is_radar(r)),
            "Unknown camera region",
        )
        require(
            (o["status"] == "RADAR_ONLY" or (is_radar(r) and o["status"] in {"UNCERTAIN", "NOT_OBSERVED", "REJECTED"})) == is_radar(r),
            "Unlinked radar status mismatch",
        )
        if is_radar(r):
            require(o["boxes"] and o["target"], "Missing radar component")
        t = o["target"]
        status = o["status"]
        require(
            status in DECISIONS
            and isinstance(o["notes"], str)
            and len(o["notes"]) <= 2000,
            "Bad decision",
        )
        require(o["reviewer"] and o["created"] and o["updated"], "Missing provenance")
        if t:
            require(
                t in state["targets"]
                and (
                    is_radar(r)
                    or state["targets"][t]["cls"] == current(ds, state, g, r)["cls"]
                    or (
                        key in state["camera"]
                        and status == "PENDING"
                        and o.get("review_reason")
                    )
                ),
                "Target class does not agree with the source",
            )
            require(
                not state["targets"][t].get("merged_into"),
                "An archived duplicate ID cannot be assigned",
            )
            require(
                (g, t) not in used,
                "This target is already assigned to a different camera box here",
            )
            used.add((g, t))
        if o["boxes"]:
            require(
                t and status not in NEGATIVE,
                "Remove radar boxes before choosing an absence",
            )
        if status == "MATCHED":
            require(eligible(ds, g, o), "No explicit human association")
            require(
                t and o["boxes"] and o.get("confirmed_by") and o.get("confirmed_at"),
                "Draw a radar box and explicitly confirm",
            )
        require(
            len(o["boxes"]) <= 1 or o.get("grouped") is True,
            "Group multiple returns explicitly",
        )
        for b in o["boxes"]:
            check_rect(ds, g, b["box"])
            require(b.get("origin") in {"drawn", "adopted"}, "Unknown component source")
            if b["origin"] == "adopted":
                source = (g, b["source_id"])
                require(source in ds.candidates and source not in adopted, "Candidate already linked")
                adopted.add(source)
            loc = (g, tuple(b["box"]))
            require(
                loc not in regions and b["id"] not in ids,
                "Radar component already in use",
            )
            regions.add(loc)
            ids.add(b["id"])
    for g in state["empty"]:
        require(
            g in ds.rows
            and not frame_refs(ds, state, g)
            and (ds.empty_status(g) == "submitted_empty" or bool(ds.refs[g])),
            "Only explicitly empty submissions may be checked as empty",
        )


def eligible(ds, g, o):
    return (ds.by_id[g]["geometry"] == "native" and o.get("linked_by") == ds.reviewer
            and o.get("identity_source") in {"manual", "human_corrected"}
            and not o.get("proposal") and o["boxes"] and o["target"])


def pending(o):
    o.update(status="PENDING", confirmed_at=None, confirmed_by=None)
    o.pop("independent_review", None)
    o.pop("confirmation_mode", None)


def target_class(ds, s, g, r, o):
    if is_radar(r):
        return s["targets"][o["target"]]["cls"]
    return current(ds, s, g, r)["cls"]


def action(ds, s, p):
    g, r, op = p["frame"], p.get("region", ""), p["op"]
    require(g in ds.rows, "Unknown frame")
    key = g + "|" + r
    obs, targets = s["obs"], s["targets"]
    t = p.get("target", "")
    time = now()

    def create(cls):
        ident = f"{s['next_id']:03d}"
        s["next_id"] += 1
        targets[ident] = dict(cls=cls, ended=False, created=time)
        return ident

    def touch(o):
        o.update(updated=time, reviewer=ds.reviewer)

    def transfer(o, to):
        o["identity_source"] = "human_corrected" if o.get("target") else "manual"
        o.pop("suggestion", None)
        o.pop("review_reason", None)
        o["target"] = to
        if not is_radar(r):
            pending(o)
        touch(o)

    if op == "split_box":
        camera = p["sensor"] == "camera"
        require(camera or p["sensor"] == "radar", "Select a sensor")
        if camera:
            item = current(ds, s, g, r)
        else:
            item = next((b for b in obs[key]["boxes"] if b["id"] == p["component"]), None)
        require(item and p["axis"] in ("x", "y"), "Select a current box and cut axis")
        frac = p["fraction"]
        require(type(frac) in (float, int) and 0 < frac < 1, "Cut must be inside the box")
        axis = 0 if p["axis"] == "x" else 1
        left, right = item["box"].copy(), item["box"].copy()
        left[axis+2] *= frac
        right[axis] += left[axis+2]
        right[axis+2] -= left[axis+2]
        if camera:
            t = revise(ds, s, dict(frame=g, region=r, op="camera_edit", box=left), time, pending)
            revise(ds, s, dict(frame=g, op="camera_add", box=right, cls=item["cls"]), time, pending)
        else:
            o = obs[key]
            t = o["target"]
            item["box"] = left
            if not is_radar(r):
                pending(o)
            touch(o)
            part = dict(id="R" + uuid.uuid4().hex, origin="drawn", split_from=item["id"], box=right)
            obs[g + "|@radar:" + uuid.uuid4().hex] = dict(
                target=create(targets[t]["cls"]), status="RADAR_ONLY", identity_source="manual",
                reviewer=ds.reviewer, boxes=[part], created=time, updated=time, notes="")
        validate(ds, s)
        return t
    if op in ("camera_add", "camera_edit", "camera_delete"):
        t = revise(ds, s, p, time, pending)
        validate(ds, s)
        return t
    if op in ("link", "adopt"):
        ref = current(ds, s, g, r)
        require(ref and p.get("confirm") is True, "Select a camera and explicitly link")
        dest = obs.get(key)
        if op == "adopt":
            proposal = ds.candidates[g, p["candidate"]]
            parts = [dict(id="R" + uuid.uuid4().hex, origin="adopted",
                          source_id=proposal["id"], box=proposal["box"])]
        else:
            require(is_radar(p["source"]), "Choose a detached radar group")
            source = obs.pop(g + "|" + p["source"])
            parts = source["boxes"]
        if not dest:
            dest = obs[key] = dict(target="", status="PENDING", created=time, boxes=[], notes="")
        require(not dest["boxes"] or p.get("group") is True, "Confirm grouping")
        if not dest["target"]:
            if op == "link" and targets[source["target"]]["cls"] == ref["cls"]:
                dest["target"] = source["target"]
            else:
                dest["target"] = create(ref["cls"])
        t = dest["target"]
        dest["boxes"].extend(parts)
        pending(dest)
        dest.update(grouped=len(dest["boxes"]) > 1, identity_source="manual", linked_by=ds.reviewer)
        touch(dest)
    elif op == "separate":
        o = obs[key]
        require(len(o["boxes"]) > 1, "Choose a group of components")
        part = next((b for b in o["boxes"] if b["id"] == p["component"]), None)
        require(part, "Unknown component")
        o["boxes"].remove(part)
        o["grouped"] = len(o["boxes"]) > 1
        if not is_radar(r):
            pending(o)
        touch(o)
        t = o["target"]
        obs[g + "|@radar:" + uuid.uuid4().hex] = dict(
            target=create(targets[t]["cls"]), status="RADAR_ONLY", identity_source="manual",
            reviewer=ds.reviewer, boxes=[part], created=time, updated=time, notes="")
    elif op == "unassign":
        o = obs.get(key)
        require(
            current(ds, s, g, r) and o and t and o["target"] == t,
            "Reselect the assigned camera observation",
        )
        require(
            o["status"] != "MATCHED" or p.get("confirm") is True,
            "Confirm unlinking this matched pair",
        )
        if o["boxes"]:
            # Keep all components together under their original radar ID.
            pending(o)
            o.update(
                status="RADAR_ONLY", detached_from=r, review_reason="Pair unassigned"
            )
            touch(o)
            obs[g + "|@radar:" + uuid.uuid4().hex] = o
        # An explicit empty assignment also protects the region from proposal imports.
        t = ""
        obs[key] = dict(
            target=t,
            status="PENDING",
            boxes=[],
            notes=o["notes"],
            created=o["created"],
            identity_source="manual_unassigned",
        )
        touch(obs[key])
    elif op == "reassign":
        o = obs[key]
        source = o["target"]
        require(
            source and p.get("from_target") == source,
            "Reselect the current observation",
        )
        if p.get("new_id") is True:
            t = create(target_class(ds, s, g, r, o))
        else:
            require(
                t != source and t in targets and not targets[t].get("merged_into"),
                "Choose a different ID",
            )
            require(
                targets[t]["cls"] == target_class(ds, s, g, r, o),
                "Choose an ID of the same class",
            )
            targets[t]["ended"] = False
        transfer(o, t)
    elif op == "draw_only":
        if not t:
            require(
                p.get("cls")
                in ("unknown", "boat", "sailboat", "ship", "jetski", "seamarks"),
                "Choose a class",
            )
            t = create(p["cls"])
        require(t in targets and not targets[t]["ended"], "Choose an active ID")
        key = g + "|@radar:" + uuid.uuid4().hex
        obs[key] = dict(
            target=t,
            status="RADAR_ONLY",
            identity_source="manual",
            notes="",
            created=time,
            reviewer=ds.reviewer,
            updated=time,
            boxes=[dict(id="R" + uuid.uuid4().hex, origin="drawn", box=p["box"])],
        )
    else:
        require(
            current(ds, s, g, r)
            or (
                is_radar(r) and key in obs and op in ("group", "edit", "delete", "note", "decide", "radar_class")
            ),
            "Select a camera box first",
        )
        ref = current(ds, s, g, r)
        o = obs.setdefault(
            key, dict(target="", status="PENDING", boxes=[], notes="", created=time)
        )
        if op in ("new", "continue", "change", "reuse"):
            if op == "reuse":
                require(
                    t in targets and not targets[t].get("merged_into"),
                    "Choose an existing track",
                )
                targets[t]["ended"] = False
            if op == "new":
                require(not o["target"], "Use Change ID to start a new track here")
                t = create(ref["cls"])
            require(
                t in targets and not targets[t]["ended"],
                "Choose or resume an active target",
            )
            require(
                not o["target"] or t == o["target"] or op == "change",
                "Use Change ID to reassign this observation",
            )
            if t != o["target"]:
                transfer(o, t)
        elif op == "radar_class":
            from .revisions import CLASSES
            require(is_radar(r) and p["cls"] in CLASSES, "Choose a radar-only observation")
            t = create(p["cls"])
            o.update(target=t, status="RADAR_ONLY")
        elif op in ("draw", "group", "edit", "delete"):
            if not o["target"] and op == "draw":
                require(
                    not t,
                    "Use the explicit ID control first",
                )
                t = create(ref["cls"])
                transfer(o, t)
            require(
                o["target"] and o["target"] == t,
                "Target changed. Reselect the camera box.",
            )
            if op in ("draw", "group"):
                require(
                    (op == "group") == bool(o["boxes"]),
                    "Use Add component to group another echo",
                )
                if not is_radar(r):
                    o["linked_by"] = ds.reviewer
                o["boxes"].append(dict(id="R" + uuid.uuid4().hex, origin="drawn", box=p["box"]))
                o["grouped"] = len(o["boxes"]) > 1
            else:
                found = next((b for b in o["boxes"] if b["id"] == p["component"]), None)
                require(found, "Select a radar rectangle")
                if op == "edit":
                    found["box"] = p["box"]
                else:
                    o["boxes"].remove(found)
                    o["grouped"] = len(o["boxes"]) > 1
            if is_radar(r):
                if not o["boxes"]:
                    del obs[key]
            else:
                pending(o)
        elif op == "decide":
            status = p["status"]
            allowed = ({"UNCERTAIN", "NOT_OBSERVED", "REJECTED", "RADAR_ONLY"} if is_radar(r)
                       else DECISIONS - {"MATCHED", "RADAR_ONLY"})
            require(status in allowed, "Use explicit pair confirmation")
            pending(o)
            o["status"] = status
        elif op != "note":
            raise ValueError("Unknown action")
        if "notes" in p:
            o["notes"] = p["notes"]
        touch(o)
        t = o["target"]
    if key in obs:
        obs[key].setdefault(
            "identity_source",
            "manual" if obs[key].get("created") == time else "manual_legacy",
        )
    validate(ds, s)
    return t


def batch_confirm(ds, state, p):
    """Apply the normal decision path per complete observation, in one journal entry."""
    g = p["frame"]
    ids = p["components"]
    require(
        isinstance(ids, list) and ids and all(isinstance(i, str) for i in ids),
        "Select saved radar components",
    )
    requested = set(ids)
    require(len(ids) == len(requested), "Duplicate selection")
    known = set()
    centers = []
    for key, o in state["obs"].items():
        if key.startswith(g + "|"):
            for box in o["boxes"]:
                x, y, w, h = box["box"]
                centers.append((key, x + w / 2, y + h / 2))
    result = dict(confirmed=[], skipped=[], issues=[])
    for key, o in state["obs"].items():
        if not key.startswith(g + "|"):
            continue
        group = {b["id"] for b in o["boxes"]}
        if not requested & group:
            continue
        known.update(group)
        rid, target = key.split("|", 1)[1], o["target"]
        if o["status"] == "MATCHED":
            result["skipped"].append(target)
            continue
        saved = o.copy()
        try:
            require(o["status"] == "PENDING", o["status"])
            require(group <= requested, "select the whole group")
            for component in o["boxes"]:
                x, y, w, h = component["box"]
                require(
                    not any(
                        k != key and x <= u <= x + w and y <= v <= y + h
                        for k, u, v in centers
                    ),
                    "overlapping targets",
                )
            require(eligible(ds, g, o), "link manually first")
            b = current(ds, state, g, rid)
            require(b and target and target in state["targets"], "missing camera or ID")
            require(ds.by_id[g]["geometry"] == "native", "unverified camera geometry")
            x, y, w, h = b["box"]
            W, H = ds.by_id[g]["cameraSize"]
            require(
                min(x, y) >= 0
                and min(w, h) > 0
                and x + w <= W + 1e-8
                and y + h <= H + 1e-8,
                "invalid camera geometry",
            )
            require(state["targets"][target]["cls"] == b["cls"], "check changed class and ID")
            time = now()
            o.update(status="MATCHED", confirmed_by=ds.reviewer, confirmed_at=time,
                     reviewer=ds.reviewer, updated=time, confirmation_mode="manual")
            o.pop("review_reason", None)
            result["confirmed"].append(target)
        except ValueError as exc:
            state["obs"][key] = saved
            result["issues"].append(f"{target or 'unassigned'} ({exc})")
    require(requested <= known, "Selection changed or belongs to another frame")
    return result


class Store:
    def __init__(self, ds):
        self.ds = ds
        ds.db.parent.mkdir(exist_ok=True, parents=True)
        with self.transaction() as con:
            con.execute(
                "CREATE TABLE IF NOT EXISTS work (snapshot TEXT PRIMARY KEY, rev INTEGER, data TEXT, undo TEXT, redo TEXT, cursor TEXT)"
            )
            con.execute(
                "CREATE TABLE IF NOT EXISTS journal (rev INTEGER PRIMARY KEY, at TEXT, reviewer TEXT, op TEXT, frame TEXT, delta TEXT)"
            )
            con.execute("CREATE TABLE IF NOT EXISTS receipts (id TEXT PRIMARY KEY, rev INTEGER)")
            con.execute(
                "INSERT INTO work SELECT ?,0,?,'[]','[]','{}' WHERE NOT EXISTS(SELECT 1 FROM work)",
                (ds.snapshot, encode(initial())),
            )
            require(
                con.execute("SELECT snapshot FROM work").fetchone()[0] == ds.snapshot,
                "Different member or source version. Choose another database.",
            )
            validate(ds, self.get(con)["state"])

    @contextmanager
    def transaction(self):
        con = sqlite3.connect(self.ds.db, timeout=12)
        con.row_factory = sqlite3.Row
        try:
            with con:
                con.execute("BEGIN IMMEDIATE")
                yield con
        finally:
            con.close()

    def get(self, con, history=False):
        row = con.execute("SELECT * FROM work").fetchone()
        result = dict(
            schema=VERSION,
            snapshot=self.ds.snapshot,
            member=self.ds.member,
            revision=row["rev"],
            state=json.loads(row["data"]),
            cursor=json.loads(row["cursor"]),
            undo=bool(json.loads(row["undo"])),
            redo=bool(json.loads(row["redo"])),
        )
        result["state"].setdefault("camera", {})
        if history:
            result["stacks"] = {k: json.loads(row[k]) for k in ("undo", "redo")}
            result["journal"] = [
                dict(x) for x in con.execute("SELECT * FROM journal ORDER BY rev")
            ]
        return result

    def load(self, history=False):
        with self.transaction() as con:
            return self.get(con, history)

    def write(self, p):
        with self.transaction() as con:
            token = p.get("request_id")
            if token:
                require(isinstance(token, str) and len(token) <= 64, "Invalid request ID")
                if con.execute("SELECT rev FROM receipts WHERE id=?", (token,)).fetchone():
                    return {"duplicate": True}
            saved = self._write(con, p)
            if token:
                con.execute("INSERT INTO receipts VALUES (?,?)", (token, saved["revision"]))
            return saved

    def _write(self, con, p):
        row = con.execute("SELECT * FROM work").fetchone()
        require(
            p.get("revision") == row["rev"]
            and p.get("snapshot") == self.ds.snapshot,
            "Changed in another window. Reload before editing.",
        )
        require(p.get("frame") in self.ds.rows, "Unknown frame")
        op = p["op"]
        if op == "cursor":
            con.execute(
                "UPDATE work SET cursor=?",
                (
                    encode(
                        {
                            k: p.get(k, "")
                            for k in ("frame", "region", "target", "mode", "locked")
                        }
                    ),
                ),
            )
            return {"ok": True, "revision": row["rev"]}
        s = json.loads(row["data"])
        before = json.loads(row["data"])
        for state in (s, before):
            state.setdefault("camera", {})
        undo = json.loads(row["undo"])
        redo = json.loads(row["redo"])
        t = None
        batch = None
        if op in ("undo", "redo"):
            stack, other = (undo, redo) if op == "undo" else (redo, undo)
            require(stack, "No more revisions")
            rev = stack.pop()
            delta = json.loads(
                con.execute(
                    "SELECT delta FROM journal WHERE rev=?", (rev,)
                ).fetchone()[0]
            )
            apply(s, delta, op == "undo")
            other.append(rev)
        else:
            if op == "restore":
                backup = p["backup"]
                require(
                    backup["schema"] == VERSION
                    and backup["snapshot"] == self.ds.snapshot
                    and backup["member"] == self.ds.member,
                    "Backup belongs to a different dataset",
                )
                require(p.get("confirm") is True, "Confirm import first")
                s = backup["state"]
                s.setdefault("camera", {})
                validate(self.ds, s)
                # Preserve the full history and undo stack when restoring a fresh installation.
                if row["rev"] == 0 and "stacks" in backup:
                    replay = initial()
                    for n, event in enumerate(backup["journal"], start=1):
                        require(
                            event["rev"] == n and event["frame"] in self.ds.rows,
                            "Invalid history",
                        )
                        changeset = json.loads(event["delta"])
                        for tab, key, old, new in changeset:
                            require(
                                tab in TABLES and replay[tab].get(key) == old,
                                "Broken revision sequence",
                            )
                        apply(replay, changeset)
                        con.execute(
                            "INSERT INTO journal VALUES (?,?,?,?,?,?)",
                            tuple(
                                event[k]
                                for k in (
                                    "rev",
                                    "at",
                                    "reviewer",
                                    "op",
                                    "frame",
                                    "delta",
                                )
                            ),
                        )
                    undo, redo = (backup["stacks"][k] for k in ("undo", "redo"))
                    require(
                        all(
                            isinstance(n, int) and 1 <= n <= backup["revision"]
                            for n in undo + redo
                        ),
                        "Invalid undo stack",
                    )
                    require(
                        backup["revision"] == len(backup["journal"])
                        and not diff(replay, s),
                        "Backup history mismatch",
                    )
                    con.execute(
                        "UPDATE work SET data=?,rev=?,undo=?,redo=?,cursor=?",
                        (
                            encode(s),
                            backup["revision"],
                            encode(undo),
                            encode(redo),
                            encode(backup["cursor"]),
                        ),
                    )
                    return dict(
                        revision=backup["revision"],
                        changes=diff(before, s),
                        target=None,
                        undo=bool(undo),
                        redo=bool(redo),
                    )
                s["next_id"] = max(s["next_id"], before["next_id"])
            elif op == "batch_confirm":
                batch = batch_confirm(self.ds, s, p)
            else:
                t = action(self.ds, s, p)
            undo.append(row["rev"] + 1)
            redo = []
        validate(self.ds, s)
        changes = diff(before, s)
        if not changes:
            undo, redo = json.loads(row["undo"]), json.loads(row["redo"])
        if changes:
            con.execute(
                "INSERT INTO journal VALUES (?,?,?,?,?,?)",
                (
                    row["rev"] + 1,
                    now(),
                    self.ds.reviewer,
                    op,
                    p["frame"],
                    encode(changes).decode(),
                ),
            )
            con.execute(
                "UPDATE work SET data=?,rev=rev+1,undo=?,redo=?,cursor=?",
                (
                    encode(s),
                    encode(undo),
                    encode(redo),
                    encode(
                        dict(
                            frame=p["frame"],
                            region=p.get("region", ""),
                            target=t if t is not None else p.get("target", ""),
                            mode=p.get("mode", "frame"),
                            locked=p.get("locked", True),
                        )
                    ),
                ),
            )
        if op == "restore":
            con.execute(
                "UPDATE work SET cursor=?", (encode(backup.get("cursor", {})),)
            )
        return dict(
            batch=batch,
            revision=row["rev"] + bool(changes),
            region=p.get("region", ""),
            changes=changes,
            target=t,
            undo=bool(undo),
            redo=bool(redo),
        )
