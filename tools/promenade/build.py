"""Run from Blender 4.3.2 with --factory-startup --background --python-exit-code 1."""
from pathlib import Path
import sys
import bpy

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.dont_write_bytecode=True
sys.path.insert(0,str(HERE))
from profiles import build
from fronts import threshold
from lumen import cafe
from street import street_light, garden_seat, library_bed
from botany import zelkova
from paving import cafe_walk, library_walk
from folio import folio
from books import books

output=ROOT/'static/quarter/assets/promenade'
output.mkdir(exist_ok=True,parents=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.scene.unit_settings.system='METRIC'

for name,fn,offset in [
    ('threshold',threshold,(0,6,0)),
    ('lumen-arc',cafe,(0,0,0)),
    ('quay-light',street_light,(-10,6,0)),
    ('garden-seat',garden_seat,(-6,6,0)),
    ('zelkova',zelkova,(6,6,0)),
    ('quay-walk',cafe_walk,(17,0,0)),
    ('folio-vault',folio,(0,-7,0)),
    ('folio-shelf',books,(-4.5175,-7,0)),
    ('folio-walk',library_walk,(24,0,0)),
    ('folio-bed',library_bed,(0,-12,0)),
]:
    fn()
    build(output,name,offset)

bpy.context.preferences.filepaths.save_version=0
bpy.ops.wm.save_as_mainfile(filepath=str(HERE/'promenade.blend'), compress=True)
