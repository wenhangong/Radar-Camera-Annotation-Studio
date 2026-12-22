"""Small deterministic training sequence. No external files or real observations."""
import json
from .dataset import Dataset, CAM, RAD, DELTA
from .common import sha

def layout(g):
    dt = int(g) - 31
    return 345 + 3*dt, 863 - 2*dt, 356 + dt, 632 - dt


def picture(g, sensor):
    x, y, a, b = layout(g)
    if sensor == "camera":
        ripples = ''.join(f'<path d="M{i*119%1290} {343+i*73%375}h{15+i%52}" opacity=".{i%4+1}"/>'
                          for i in range(220))
        return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720">
<defs>
<linearGradient id="sky" x2="0" y2="1"><stop stop-color="#7fadc9"/><stop offset="1" stop-color="#f8e6c6"/></linearGradient>
<linearGradient id="sea" x2="0" y2="1"><stop stop-color="#6995a8"/><stop offset="1" stop-color="#18394f"/></linearGradient>
</defs>
<path fill="url(#sky)" d="M0 0h1280v340H0z"/>
<circle cx="1020" cy="127" r="52" fill="#ffefca"/>
<path fill="#749198" d="M0 265l120 15 67-36 125 15 122 42 160-22 135 28 213-60 153 38 185-30v105H0z"/>
<path fill="#405e64" d="M0 273l99 20 57-10 85 12 70 29 260 10 101-26 52 5 190-24 112 18 105-36 149 14v68H0z"/>
<path fill="url(#sea)" d="M0 337h1280v383H0z"/>
<g stroke="#c6e7ed" stroke-width="2">{ripples}</g>
<g transform="translate({x} 310)">
<path d="M0 50h152l-29 30H23z" fill="#e1e9e9"/><path d="M10 63h130l-10 10H17z" fill="#c85a42"/>
<path d="M32 50V26h58l22 24" fill="#f3f5ef"/><path d="M40 43V31h44l13 12" fill="#24495c"/>
<path d="M64 26V0" stroke="#293a47" stroke-width="4"/><path d="M64 0l20 7H64" fill="#da533a"/></g>
<g transform="translate({y} 196)">
<path d="M0 169h111l-17 18H20z" fill="#20354b"/>
<path d="M52 167V0" stroke="#364a5c" stroke-width="3"/><path d="M48 13v144H5zM57 45l47 110H57z" fill="#fffbed"/>
<path d="M48 81v21H22l6-21z" fill="#d1844f"/></g>
<path fill="#fa8a46" d="M665 461h25l-5 12h-15zM675 430h5v31h-5z"/>
</svg>'''.encode()
    rings = ''.join(f'<circle cx="500" cy="500" r="{r}"/>' for r in range(95, 490, 95))
    rays = ''.join(f'<path d="M500 500V22" transform="rotate({deg} 500 500)"/>' for deg in range(0,360,30))
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="1000">
<rect width="1000" height="1000" fill="#091923"/>
<g stroke="#255263" fill="none" stroke-width="1.6">{rings}{rays}</g>
<g stroke="#719575" stroke-width="2" fill="#294947">
<path d="M0 130l110 9 88 95-51 26-11 65-48 21-74-37-14 40zM1000 50l-81 17-44 66-123 34 15 29 65 21 29 53 73 39 15 45 51 24zM0 790l103-65 99 10 82 66-25 34-65 27-44 101v37H0z"/></g>
<path stroke="#e97d66" stroke-width="2.5" d="M500 500V20"/>
<path fill="#9ad7e7" d="M500 478l-12 40 12-10 12 10z"/>
<g fill="#f7be55" stroke="#ff6539" stroke-width="4">
<path d="M{a+5} 266l14-4 9 7-6 7-16-3z"/><path d="M{b+3} 209l10-4 4 7-9 5z"/>
<circle cx="530" cy="381" r="4"/><circle cx="798" cy="706" r="3"/></g>
<g fill="#82aebc" font-family="monospace" font-size="21"><text x="517" y="46">000°</text>
<text x="925" y="492">090°</text><text x="510" y="968">180°</text><text x="21" y="492">270°</text></g></svg>'''.encode()


def demo():
    # The voyage key is part of the snapshot ID used by saved demo journals.
    ds = Dataset("Demo", "Harbour", "M01")
    ds.demo = True
    for i in range(1, 62):
        g = f"{i:04d}"
        x, y, a, b = layout(g)
        time = 1787827176707487384 + i * 10**9
        affine = json.dumps([[1, 0, 0], [0, 1, 0]])
        row = dict(global_id=g, camera_width="1280", camera_height="720", task_id=str(110+i),
                   annotation_id=str(1200+i), original_size="[1000,1000]", output_size="[1000,1000]",
                   forward=affine, inverse=affine, radar_rotation_angle_deg="0", camera_geometry="native",
                   display_version="Synthetic", **{CAM:str(time), RAD:str(time-1250000), DELTA:"-1.25"})
        for sensor in ("camera", "radar"):
            row[sensor+"_sha256"] = sha(picture(g, sensor))
            row[sensor+"_file"] = f"{sensor}/{g}.svg"
        ds.tasks[g] = {"annotations":[{"id":row["annotation_id"]}]}
        regions = [dict(id=cls+"-"+g, cls=cls, box=box, source="synthetic", annotation=row["annotation_id"],
                        percent=[n*100/d for n, d in zip(box, (1280,720,1280,720))])
                   for cls, box in (("boat",[x,310,152,80]), ("sailboat",[y,196,111,187]),
                                    ("seamarks",[665,430,25,43]))]
        ds.add(row, regions, [])
        for region, box in zip(regions, ([a,258,33,23],[b-1,201,23,20])):
            item = dict(id="echo-"+region["id"], box=box, camera=region["id"], cls=region["cls"],
                        track="simulation-"+region["cls"], source="simulation", status="CONFIRMED")
            ds.by_id[g]["candidates"].append(item)
            ds.candidates[g, item["id"]] = item
    return ds.finish()
