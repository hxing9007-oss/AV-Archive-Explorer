"""Rebuild only the lot 3 shell GLB. Never overwrite the shared components."""
import bpy
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.dont_write_bytecode=True
sys.path[:0]=[str(HERE),str(HERE.parent/'promenade')]
from profiles import build, parts, material_for
from bake import bake_contact
from storeys import body
from portico import street_level
from roof import crown, exhibition

bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene
scene.unit_settings.system='METRIC'
scene.name='Folio | Architectural assembly'
output=ROOT/'static/quarter/assets/folio'
output.mkdir(parents=True,exist_ok=True)

# Closed IGUs are separate from their gaskets and from the backing of each bay.
for slot in ('Glazing','Cove'):
    m=material_for(slot)
    sockets=m.node_tree.nodes.get('Principled BSDF').inputs
    if slot=='Glazing':
        sockets['Alpha'].default_value=.38
    else:
        sockets['Emission Color'].default_value=(1,.58,.26,1)
        sockets['Emission Strength'].default_value=1.2

for make in [body,street_level,crown,exhibition]:
    first=sum(len(v[0]) for v in parts.values())
    make()
    print(make.__name__, 'vertices',sum(len(v[0]) for v in parts.values())-first)
bake_contact(parts)
build(output,'folio-house',(0,0,0))
(output/'folio-house.glb').replace(output/'house.glb')

# Assemble the same unmodified modules the app mounts on the threshold.
# Their offsets in the street kit's source .blend are for display only.
for name,x in [('threshold',0),('folio-vault',0),('folio-shelf',-4.5175)]:
    bpy.ops.object.select_all(action='DESELECT')
    bpy.ops.import_scene.gltf(filepath=str(output.parent/'promenade'/(name+'.glb')))
    collection=bpy.data.collections.new(name)
    scene.collection.children.link(collection)
    for obj in list(bpy.context.selected_objects):
        if obj.parent is None:
            obj.location.x+=x
        for original in list(obj.users_collection):
            original.objects.unlink(obj)
        collection.objects.link(obj)

bpy.ops.object.select_all(action='DESELECT')
bpy.context.view_layer.update()
bpy.context.preferences.filepaths.save_version=0
bpy.ops.wm.save_as_mainfile(filepath=str(HERE/'folio.blend'),compress=True)
