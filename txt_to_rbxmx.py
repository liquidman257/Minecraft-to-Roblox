# txt_to_rbxmx.py
# Usage:
#   python txt_to_rbxmx_greedy.py <in_txt> [--out OUT] [--model NAME] [--max-parts N]
#
# Arguments:
#   in_txt          Input text file exported from world_to_txt.py (e.g. "map.txt").
#
# Options:
#   --out OUT       Output Roblox .rbxmx file. If omitted, defaults to same basename
#                   as <in_txt> but with .rbxmx extension (e.g. "map.rbxmx").
#
#   --model NAME    Name of the root Folder in the .rbxmx. If omitted, defaults to
#                   the basename of <in_txt> (without extension).
#
#   --max-parts N   Integer limit on number of parts to emit. Script stops once
#                   this threshold is reached. Useful to preview huge worlds
#                   without generating millions of parts.
#
# Notes:
#   • Output uses a single Material/BrickColor/Color3 for all parts.
#   • SCALE and ORIGIN globals at top of file control the size and offset
#     of the Roblox export.
#
# Example:
#   python txt_to_rbxmx_greedy.py map.txt --out castle.rbxmx --model CastleMap --max-parts 50000


from __future__ import annotations
import argparse, os, html, tempfile, shutil
from collections import OrderedDict, defaultdict
from typing import Optional

# ---------- Global style ----------
SCALE: float = 3.0
ORIGIN: tuple[float, float, float] = (0.0, 0.0, 0.0)

# Roblox material token (string as shown in Studio, e.g. "SmoothPlastic", "Glass", "Wood", ...)
MATERIAL: str = "Concrete"

# Either set a BrickColor id and/or a Color3. Both are allowed; Color3 wins visually.
BRICKCOLOR_ID: Optional[int] = 100          # e.g. 194 (Medium stone grey) or None to skip BRICKCOLOR_ID
COLOR_RGB: Optional[tuple[int,int,int]] = None  # e.g. (255,255,255) or None to skip Color3

# ---------- Roblox streaming writer ----------
class StreamingRbxWriter:
    def __init__(self, fp, model_name:str):
        self.fp = fp
        self.ref = 0
        w = self.fp.write
        w('<?xml version="1.0" encoding="utf-8"?>\n')
        w('<roblox version="4">\n')
        w('  <Meta name="ExplicitAutoJoints">true</Meta>\n')
        w('  <External>null</External>\n  <External>nil</External>\n')
        self._open_root_folder(model_name)

    def _next_ref(self)->str:
        self.ref += 1
        return f"RBX{self.ref}"

    def _open_root_folder(self, name:str):
        w = self.fp.write
        w(f'  <Item class="Folder" referent="{self._next_ref()}">\n')
        w('    <Properties>\n')
        w(f'      <string name="Name">{html.escape(name)}</string>\n')
        w('    </Properties>\n')

    def _write_part_core(self, name, px,py,pz, sx,sy,sz,
                         material, brickcolor_id, color_rgb):
        w = self.fp.write
        w('      <Properties>\n')
        w('        <bool name="Anchored">true</bool>\n')
        w('        <CoordinateFrame name="CFrame">\n')
        w(f'          <X>{px}</X><Y>{py}</Y><Z>{pz}</Z>\n')
        w('          <R00>1</R00><R01>0</R01><R02>0</R02>\n')
        w('          <R10>0</R10><R11>1</R11><R12>0</R12>\n')
        w('          <R20>0</R20><R21>0</R21><R22>1</R22>\n')
        w('        </CoordinateFrame>\n')
        w('        <Vector3 name="Size">')
        w(f'<X>{sx}</X><Y>{sy}</Y><Z>{sz}</Z>')
        w('</Vector3>\n')
        if material:
            w(f'        <token name="Material">Enum.Material.{html.escape(material)}</token>\n')
        if brickcolor_id is not None:
            w(f'        <BrickColor name="BrickColor">{int(brickcolor_id)}</BrickColor>\n')
        if color_rgb is not None:
            r,g,b = color_rgb
            w('        <Color3 name="Color">')
            w(f'<R>{r/255.0:.6f}</R><G>{g/255.0:.6f}</G><B>{b/255.0:.6f}</B>')
            w('</Color3>\n')
        w(f'        <string name="Name">{html.escape(name)}</string>\n')
        w('      </Properties>\n')

    def write_box(self, name:str, px,py,pz, sx,sy,sz,
                  material: Optional[str],
                  brickcolor_id: Optional[int],
                  color_rgb: Optional[tuple[int,int,int]],
                  meta: list[tuple[str,str]]|None=None,
                  children: list[dict]|None=None):
        """
        Writes a Part. If `children` is provided, they are written as child Parts of this Part.
        Each child dict expects: {name, px,py,pz, sx,sy,sz}
        """
        w = self.fp.write
        # Parent part
        w(f'    <Item class="Part" referent="{self._next_ref()}">\n')
        self._write_part_core(name, px,py,pz, sx,sy,sz, material, brickcolor_id, color_rgb)

        # meta StringValues
        if meta:
            for k,v in meta:
                w(f'      <Item class="StringValue" referent="{self._next_ref()}">\n')
                w('        <Properties>\n')
                w(f'          <string name="Name">{html.escape(k)}</string>\n')
                w(f'          <string name="Value">{html.escape(v)}</string>\n')
                w('        </Properties>\n')
                w('      </Item>\n')

        # child Parts (connection arms etc.)
        if children:
            for ch in children:
                ch_name = ch["name"]
                ch_px, ch_py, ch_pz = ch["px"], ch["py"], ch["pz"]
                ch_sx, ch_sy, ch_sz = ch["sx"], ch["sy"], ch["sz"]
                w(f'      <Item class="Part" referent="{self._next_ref()}">\n')
                self._write_part_core(ch_name, ch_px, ch_py, ch_pz,
                                      ch_sx, ch_sy, ch_sz, material, brickcolor_id, color_rgb)
                w('      </Item>\n')

        # close parent
        w('    </Item>\n')

    def close(self):
        self.fp.write('  </Item>\n</roblox>\n')

# ---------- Helpers ----------
def normalize_bid(bid:str)->str:
    return bid[10:] if bid.startswith("universal_") else bid

def parse_kv(kv:str)->dict[str,str]:
    out: dict[str,str] = {}
    kv = kv.strip()
    if not kv: return out
    for pair in kv.split("&"):
        if not pair: continue
        if "=" in pair:
            k,v = pair.split("=",1)
            out[k.strip()] = v.strip()
        else:
            out[pair.strip()] = "true"
    return out

def make_name(bid:str, props_or_kv)->str:
    """
    Name convention: <material-or-color>_<id-tail>
    Example: id=minecraft:fence, props=material=oak&west=true -> 'oak_fence'
    If neither material nor color is present -> 'fence'
    """
    base_tail = normalize_bid(bid).split(":",1)[-1]
    if isinstance(props_or_kv, str):
        props = parse_kv(props_or_kv)
    else:
        props = dict(props_or_kv)
    prefix = props.get("material") or props.get("color")
    return f"{prefix}_{base_tail}" if prefix else base_tail

# Non-cube classifier
NON_CUBE_KEYWORDS = (
    "stairs","slab","fence","wall","pane","bars","ladder","vine","door","trapdoor",
    "torch","rail","carpet","snow","button","pressure_plate","lever","sea_pickle",
    "flower","tall_grass","grass","seagrass","kelp","candle","banner","bell","chain",
    "lantern","end_rod","skull","head","sign","campfire","coral","coral_fan","bamboo",
    "sugar_cane","mushroom","cocoa","brewing_stand","cauldron","enchanting_table",
    "anvil","barrel","hopper","lectern","observer","repeater","comparator","piston",
    "sticky_piston","dispenser","dropper","note_block","jukebox","scaffolding",
    "structure_void","light"
)

def is_full_cube(bid:str)->bool:
    name = normalize_bid(bid).split(":",1)[-1]
    if name == "stairs" or name.endswith("_stairs"):
        return False
    for k in NON_CUBE_KEYWORDS:
        if k in name:
            return False
    return True

def face_axis_sign(facing:str)->tuple[str,int]:
    if facing == "north": return ("z",-1)
    if facing == "south": return ("z", 1)
    if facing == "west":  return ("x",-1)
    if facing == "east":  return ("x", 1)
    return ("z",1)

# ---------- Non-cube emitters ----------
def emit_ladder(w:StreamingRbxWriter, bid, px,py,pz, S, props, meta):
    name = make_name(bid, props)
    t = max(0.2, S*0.05)
    f = props.get("facing","north")
    if f in ("east","west"):
        sign = -1 if f=="east" else 1
        x = px + sign*(S/2 - t/2)
        w.write_box(name, x, py, pz, t, S, S, MATERIAL, BRICKCOLOR_ID, COLOR_RGB, meta)
    else:
        sign = -1 if f=="south" else 1
        z = pz + sign*(S/2 - t/2)
        w.write_box(name, px, py, z, S, S, t, MATERIAL, BRICKCOLOR_ID, COLOR_RGB, meta)

def emit_vines(w, bid, px,py,pz, S, props, meta):
    name = make_name(bid, props)
    t = max(0.2, S*0.05)
    # Each face vine becomes a thin child under a center parent for consistency
    children = []
    if props.get("east","false")=="true":
        children.append({"name": name+"-E", "px": px+(S/2-t/2), "py": py, "pz": pz, "sx": t, "sy": S, "sz": S})
    if props.get("west","false")=="true":
        children.append({"name": name+"-W", "px": px-(S/2-t/2), "py": py, "pz": pz, "sx": t, "sy": S, "sz": S})
    if props.get("south","false")=="true":
        children.append({"name": name+"-S", "px": px, "py": py, "pz": pz+(S/2-t/2), "sx": S, "sy": S, "sz": t})
    if props.get("north","false")=="true":
        children.append({"name": name+"-N", "px": px, "py": py, "pz": pz-(S/2-t/2), "sx": S, "sy": S, "sz": t})
    # Parent is a minimal rod (could be invisible if desired; keep tiny)
    rod_t = min(t, 0.2)
    w.write_box(name, px, py, pz, rod_t, rod_t, rod_t, MATERIAL, BRICKCOLOR_ID, COLOR_RGB, meta, children if children else None)

def emit_slab(w, bid, px,py,pz, S, props, meta):
    name = make_name(bid, props)
    t = props.get("type","bottom")
    if t=="double":
        w.write_box(name, px, py, pz, S, S, S, MATERIAL, BRICKCOLOR_ID, COLOR_RGB, meta)
    else:
        h = S/2
        yoff = (-S/4) if t=="bottom" else (S/4)
        w.write_box(name, px, py+yoff, pz, S, h, S, MATERIAL, BRICKCOLOR_ID, COLOR_RGB, meta)

def emit_stairs_simple(w, bid, px,py,pz, S, props, meta):
    # One single part for stairs
    name = make_name(bid, props)
    w.write_box(name, px, py, pz, S, S, S, MATERIAL, BRICKCOLOR_ID, COLOR_RGB, meta)

def emit_pane_fence_like(w, bid, px,py,pz, S, props, meta, core_r=0.20, arm_r=0.15):
    """
    Center rod is the parent Part; connection arms (to N/E/S/W) are child Parts.
    """
    base_name = make_name(bid, props)
    ct = max(0.2, S*core_r)
    at = max(0.2, S*arm_r)
    half = S/2

    children = []
    # East/West arms: extend along X (length=half), thin in Z (at)
    if props.get("east","false")=="true":
        children.append({"name": base_name+"-E", "px": px+half/2, "py": py, "pz": pz, "sx": half, "sy": S, "sz": at})
    if props.get("west","false")=="true":
        children.append({"name": base_name+"-W", "px": px-half/2, "py": py, "pz": pz, "sx": half, "sy": S, "sz": at})
    # North/South arms: extend along Z (length=half), thin in X (at)
    if props.get("south","false")=="true":
        children.append({"name": base_name+"-S", "px": px, "py": py, "pz": pz+half/2, "sx": at, "sy": S, "sz": half})
    if props.get("north","false")=="true":
        children.append({"name": base_name+"-N", "px": px, "py": py, "pz": pz-half/2, "sx": at, "sy": S, "sz": half})

    # Parent center rod
    w.write_box(base_name, px, py, pz, ct, S, ct, MATERIAL, BRICKCOLOR_ID, COLOR_RGB, meta,
                children if children else None)

def dispatch_misc(w, bid, px,py,pz, S, props, meta):
    bnorm = normalize_bid(bid)
    name = bnorm.split(":",1)[-1]
    if "ladder" in name:
        emit_ladder(w, bid, px,py,pz, S, props, meta)
    elif "vine" in name:
        emit_vines(w, bid, px,py,pz, S, props, meta)
    elif "slab" in name:
        emit_slab(w, bid, px,py,pz, S, props, meta)
    elif name == "stairs" or name.endswith("_stairs"):
        emit_stairs_simple(w, bid, px,py,pz, S, props, meta)
    elif "iron_bars" in name:
        emit_pane_fence_like(w, bid, px,py,pz, S, props, meta, 0.20, 0.15)
    elif "pane" in name or "fence" in name or "wall" in name:
        emit_pane_fence_like(w, bid, px,py,pz, S, props, meta, 0.25, 0.20)
    else:
        # default non-cube
        name2 = make_name(bid, props)
        w.write_box(name2, px, py, pz, S, S, S, MATERIAL, BRICKCOLOR_ID, COLOR_RGB, meta)

# ---------- Chunk spooling ----------
class LRUFileCache:
    def __init__(self, limit:int):
        self.limit = limit
        self.od: OrderedDict[tuple[int,int], object] = OrderedDict()
    def get(self, key:tuple[int,int], path:str):
        f = self.od.get(key)
        if f is not None:
            self.od.move_to_end(key)
            return f
        f = open(path, "a", encoding="utf-8")
        self.od[key] = f
        if len(self.od) > self.limit:
            k, fh = self.od.popitem(last=False)
            fh.close()
        return f
    def close_all(self):
        for _, fh in self.od.items():
            try: fh.close()
            except: pass
        self.od.clear()

def spool_by_chunk(in_txt:str) -> tuple[str, dict[tuple[int,int],str]]:
    tmpdir = tempfile.mkdtemp(prefix="greedy_chunks_")
    files: dict[tuple[int,int],str] = {}
    cache = LRUFileCache(limit=128)
    with open(in_txt, "r", encoding="utf-8") as src:
        for raw in src:
            if not raw or raw.startswith("#"): continue
            line = raw.strip()
            if not line: continue
            if line.endswith(";"): line = line[:-1]
            parts = (line.split(",", 4) + [""])[:5]
            try:
                x = int(parts[0]); z = int(parts[2])
            except ValueError:
                continue
            cx = x // 16 if x >= 0 else -((-x-1)//16 + 1)
            cz = z // 16 if z >= 0 else -((-z-1)//16 + 1)
            key = (cx, cz)
            path = files.get(key)
            if path is None:
                path = os.path.join(tmpdir, f"c_{cx}_{cz}.txt")
                files[key] = path
            cache.get(key, path).write(f"{line}\n")
    cache.close_all()
    return tmpdir, files

# ---------- Greedy meshing per chunk ----------
def greedy_rects_2d(grid: list[list[str|None]]) -> list[tuple[int,int,int,int,str]]:
    W = 16; H = 16
    visited = [[False]*W for _ in range(H)]
    rects = []
    for z0 in range(H):
        for x0 in range(W):
            if visited[z0][x0]: continue
            token = grid[z0][x0]
            if token is None:
                visited[z0][x0] = True
                continue
            dx = 1
            while x0+dx < W and not visited[z0][x0+dx] and grid[z0][x0+dx] == token:
                dx += 1
            dz = 1
            cont = True
            while z0+dz < H and cont:
                for x in range(x0, x0+dx):
                    if visited[z0+dz][x] or grid[z0+dz][x] != token:
                        cont = False
                        break
                if cont: dz += 1
            for zz in range(z0, z0+dz):
                for xx in range(x0, x0+dx):
                    visited[zz][xx] = True
            rects.append((x0, z0, dx, dz, token))
    return rects

def process_chunk_file(path:str, cx:int, cz:int, w:StreamingRbxWriter,
                       S:float, ox:float, oy:float, oz:float,
                       max_parts:int|None, count_ref:list[int]):
    ymap: dict[int, dict[tuple[int,int], str]] = defaultdict(dict)
    misc: list[tuple[int,int,int,str,str]] = []
    with open(path, "r", encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line: continue
            parts = (line.split(",", 4) + [""])[:5]
            x = int(parts[0]); y = int(parts[1]); z = int(parts[2])
            bid = parts[3]; kv = parts[4]
            token = f"{bid}||{kv}"
            if is_full_cube(bid):
                lx = x - cx*16; lz = z - cz*16
                if 0 <= lx < 16 and 0 <= lz < 16:
                    ymap[y][(lx,lz)] = token
            else:
                misc.append((x,y,z,bid,kv))

    ys = sorted(ymap.keys())
    prev_active: dict[tuple[int,int,int,int,str], dict] = {}

    def flush_rect(key, rec):
        x0,z0,dx,dz,token = key
        start_y = rec["start_y"]; last_y = rec["last_y"]
        y_blocks = last_y - start_y + 1
        bid, kv = token.split("||",1)
        props = parse_kv(kv)
        wx0 = cx*16 + x0; wz0 = cz*16 + z0
        px = ox + (wx0 + dx/2) * S
        py = oy + (start_y + y_blocks/2) * S
        pz = oz + (wz0 + dz/2) * S
        sx = dx*S; sy = y_blocks*S; sz = dz*S
        name = make_name(bid, props)
        meta = [("MC_BlockId", bid), ("MC_Props", kv)]
        w.write_box(name, px, py, pz, sx, sy, sz, MATERIAL, BRICKCOLOR_ID, COLOR_RGB, meta)
        count_ref[0] += 1

    for y in ys:
        grid = [[None]*16 for _ in range(16)]
        for (lx,lz), tok in ymap[y].items():
            grid[lz][lx] = tok
        rects = greedy_rects_2d(grid)
        curr_active: dict[tuple[int,int,int,int,str], dict] = {}
        for x0,z0,dx,dz,token in rects:
            key = (x0,z0,dx,dz,token)
            if key in prev_active:
                rec = prev_active[key]; rec["last_y"] = y
                curr_active[key] = rec
            else:
                curr_active[key] = {"start_y": y, "last_y": y}
        for key, rec in list(prev_active.items()):
            if key not in curr_active:
                flush_rect(key, rec)
                if max_parts and count_ref[0] >= max_parts: return
        prev_active = curr_active
    for key, rec in prev_active.items():
        flush_rect(key, rec)
        if max_parts and count_ref[0] >= max_parts: return

    # Non-cubes
    for x,y,z,bid,kv in misc:
        props = parse_kv(kv)
        px = ox + (x + 0.5) * S
        py = oy + (y + 0.5) * S
        pz = oz + (z + 0.5) * S
        meta = [("MC_BlockId", bid), ("MC_Props", kv)]
        dispatch_misc(w, bid, px,py,pz, S, props, meta)
        count_ref[0] += 1
        if max_parts and count_ref[0] >= max_parts: return

# ---------- Driver ----------
def run(in_txt:str, out_rbxmx:str|None, model_name:str|None, max_parts:int|None):
    S = SCALE
    ox,oy,oz = ORIGIN
    out_path = out_rbxmx or (os.path.splitext(in_txt)[0] + ".rbxmx")
    model = model_name or os.path.splitext(os.path.basename(in_txt))[0]
    tmpdir, files = spool_by_chunk(in_txt)
    count = [0]
    try:
        with open(out_path, "w", encoding="utf-8") as outfp:
            writer = StreamingRbxWriter(outfp, model_name=model)
            for (cx,cz) in sorted(files.keys()):
                process_chunk_file(files[(cx,cz)], cx, cz, writer, S, ox, oy, oz, max_parts, count)
                if max_parts and count[0] >= max_parts:
                    break
            writer.close()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    print(f"[ok] wrote {out_path} with {count[0]} parts")

def parse_args():
    p = argparse.ArgumentParser(description="Greedy mesh map.txt to .rbxmx with a single material/color")
    p.add_argument("in_txt", help="Input export text file")
    p.add_argument("--out", default=None, help="Optional output .rbxmx path (default: same basename)")
    p.add_argument("--model", default=None, help="Optional root Folder name (default: basename)")
    p.add_argument("--max-parts", type=int, default=None)
    return p.parse_args()

if __name__ == "__main__":
    a = parse_args()
    run(a.in_txt, a.out, a.model, a.max_parts)
