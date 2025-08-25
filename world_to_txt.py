# world_to_txt.py
# pip install --upgrade amulet-core
# Usage:
#   python world_to_txt.py <world_path> <out_txt> [--dim DIM] [--include-fluids] [--only-blocks BLOCKS]
#
# Arguments:
#   world_path       Path to the Minecraft world folder (e.g. "C:\Users\me\AppData\Roaming\.minecraft\saves\World1").
#   out_txt          Output text file name (e.g. "map.txt").
#
# Options:
#   --dim DIM        Which dimension to export. Default is "minecraft:overworld".
#                    Common values: "minecraft:overworld", "minecraft:the_nether", "minecraft:the_end".
#
#   --include-fluids Include water and lava in the export (normally skipped).
#
#   --only-blocks    Comma-separated list of block IDs to export.
#                    Example: --only-blocks "minecraft:stone,minecraft:oak_log"
#                    If omitted, all non-air, non-skipped blocks are exported.
#
# Example:
#   python world_to_txt.py "C:\path\to\World" out.txt --dim minecraft:the_nether --include-fluids



from __future__ import annotations
import argparse, os, sys
from typing import Tuple, Set
import amulet  # amulet-core





UNIVERSAL_PREFIX = "universal_"

def normalize_bid(bid: str) -> str:
    return bid[len(UNIVERSAL_PREFIX):] if bid.startswith(UNIVERSAL_PREFIX) else bid


AIR = {"minecraft:air", "minecraft:cave_air", "minecraft:void_air"}
FLUID = {"minecraft:water","minecraft:flowing_water","minecraft:lava","minecraft:flowing_lava"}
SKIP = {"minecraft:barrier"}

def is_air(bid:str)->bool: return bid in AIR
def is_skip(bid:str, include_fluids:bool)->bool:
    return (bid in SKIP) or (not include_fluids and bid in FLUID)

def export_to_txt(world_path:str, out_txt:str, dim:str, include_fluids:bool, only_blocks:Set[str]|None):
    lvl = amulet.load_level(world_path)
    count = 0
    with open(out_txt, "w", encoding="utf-8") as f:
        f.write("# format: x,y,z,block_id,kv_pairs;  kv_pairs like k=v&k2=v2  (empty if none)\n")
        f.write(f"# world={os.path.basename(os.path.normpath(world_path))} dim={dim}\n")
        try:
            for cx, cz in lvl.all_chunk_coords(dim):
                try:
                    ch = lvl.get_chunk(cx, cz, dim)
                except Exception:
                    continue
                for sy in range(-8, 24): 
                    sub = ch.blocks.get_sub_chunk(sy)
                    if sub is None: continue
                    base_y = sy*16
                    for dy in range(16):
                        y = base_y+dy
                        for dx in range(16):
                            for dz in range(16):
                                try:
                                    b = ch.get_block(dx, y, dz)
                                except Exception:
                                    continue
                                raw = getattr(b, "namespaced_name", None) or str(b)
                                bid = normalize_bid(raw)
                                if is_air(bid): continue
                                if only_blocks and bid not in only_blocks: continue
                                if is_skip(bid, include_fluids): continue
                                props = getattr(b, "properties", None) or {}
                                kv = "&".join(f"{k}={props[k]}" for k in sorted(props)) if props else ""
                                wx = cx*16 + dx
                                wz = cz*16 + dz
                                f.write(f"{wx},{y},{wz},{bid},{kv};\n")
                                count += 1
        finally:
            lvl.close()
    print(f"[ok] wrote {out_txt} with {count} blocks")

def parse_args():
    p = argparse.ArgumentParser(description="Export Minecraft blocks to a flat text file.")
    p.add_argument("world_path")
    p.add_argument("out_txt")
    p.add_argument("--dim", default="minecraft:overworld")
    p.add_argument("--include-fluids", action="store_true")
    p.add_argument("--only-blocks", default="")
    return p.parse_args()

if __name__ == "__main__":
    a = parse_args()
    allow = {s.strip() for s in a.only_blocks.split(",") if s.strip()} or None
    export_to_txt(a.world_path, a.out_txt, a.dim, a.include_fluids, allow)
