"""Render the exported meshes through the camera measured in the Windows build.

Blender 4.3.2, background mode. Arguments after -- are Three.js camera JSON,
an output directory, comma-separated pose keys, width, samples and passes.
No textures or viewport images are loaded. The wire shader reads triangle edges.
"""
import bpy
import json
import sys
from pathlib import Path
from math import radians
from mathutils import Quaternion, Matrix, Vector

ROOT=Path(__file__).resolve().parents[2]
ASSETS=ROOT/'static/quarter/assets'
source, output, names, size, samples, passes = sys.argv[sys.argv.index('--')+1:]
poses=json.loads(Path(source).read_text('utf8'))['scenes']
folder=Path(output)
folder.mkdir(exist_ok=True,parents=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene
scene.unit_settings.system='METRIC'

for model,offset in [('folio/house',0),('promenade/threshold',0),
                     ('promenade/folio-vault',0),('promenade/folio-shelf',-4.5175)]:
    bpy.ops.object.select_all(action='DESELECT')
    bpy.ops.import_scene.gltf(filepath=str(ASSETS/(model+'.glb')))
    for o in bpy.context.selected_objects:
        if o.parent is None:
            o.location.x+=offset

bpy.context.view_layer.update()
objects=[o for o in scene.objects if o.type=='MESH']
triangles=sum(len(o.data.polygons) for o in objects)
assert all(len(face.vertices)==3 for o in objects for face in o.data.polygons)
bounds=[o.matrix_world @ Vector(c) for o in objects for c in o.bound_box]
glazing={o for o in objects if o.active_material.name.split('.')[0] in {'Glazing','Pane'}}
assert len(glazing)>=3
scene.render.engine='CYCLES'
scene.cycles.device='CPU'
scene.cycles.samples=int(samples)
scene.cycles.max_bounces=2
scene.cycles.diffuse_bounces=1
scene.cycles.seed=37
scene.render.resolution_percentage=100
scene.render.resolution_x=int(size)
scene.render.resolution_y=round(int(size)*9/16)
scene.render.image_settings.file_format='PNG'
scene.render.image_settings.color_mode='RGB'
scene.render.film_transparent=False
scene.view_settings.view_transform='AgX'
scene.view_settings.look='AgX - Medium High Contrast'
world=scene.world=bpy.data.worlds.new('Neutral studio')
world.use_nodes=True
bg=world.node_tree.nodes.get('Background')
# A darker studio backdrop still illuminates the object with a neutral sky.
path=world.node_tree.nodes.new('ShaderNodeLightPath')
back=world.node_tree.nodes.new('ShaderNodeMixRGB')
back.inputs[1].default_value=(.53,.53,.53,1)
world.node_tree.links.new(path.outputs['Is Camera Ray'],back.inputs[0])
world.node_tree.links.new(back.outputs[0],bg.inputs['Color'])
bg.inputs['Strength'].default_value=.416
target=Vector((0,10,10))


def source_light(kind, location, power, size):
    lamp=bpy.data.lights.new('Studio light',kind)
    lamp.energy=power
    if kind=='SUN':
        lamp.angle=radians(size)
    else:
        lamp.shape='DISK'
        lamp.size=size
    o=bpy.data.objects.new('Studio light',lamp)
    scene.collection.objects.link(o)
    o.location=location
    o.rotation_euler=(target-Vector(location)).to_track_quat('-Z','Y').to_euler()


source_light('SUN',(-26,-14,38),2.35,9)
source_light('AREA',(24,-9,22),4400,14)
source_light('AREA',(1,19,31),7000,12)
# Neutral fill under the deep hood, plus the reveal when glazing is hidden.
def soft_fill(x,y,z,watts,radius):
    lamp=bpy.data.lights.new('Neutral reveal fill','POINT')
    lamp.energy=watts
    lamp.shadow_soft_size=radius
    o=bpy.data.objects.new('Neutral reveal fill',lamp)
    scene.collection.objects.link(o)
    o.location=(x,-z,y)


soft_fill(.22,2.45,2.83,53,1.03)
soft_fill(.16,2.39,-1.89,64,.61)
for x in (-4.52,4.52):
    soft_fill(x,2.69,-.755,27,.58)

gray=bpy.data.materials.new('Neutral clay | all surfaces including glass')
gray.use_nodes=True
clay=gray.node_tree.nodes.get('Principled BSDF')
clay.inputs['Base Color'].default_value=(.51,.51,.51,1)
clay.inputs['Roughness'].default_value=.83
lines=bpy.data.materials.new('Exported triangle edges')
lines.use_nodes=True
tree=lines.node_tree
tree.nodes.clear()
edge=tree.nodes.new('ShaderNodeWireframe')
edge.use_pixel_size=True
edge.inputs['Size'].default_value=.62
ink=tree.nodes.new('ShaderNodeMixRGB')
ink.inputs[1].default_value=(.072,.109,.154,1)
ink.inputs[2].default_value=(.892,.966,1.036,1)
emission=tree.nodes.new('ShaderNodeEmission')
output_node=tree.nodes.new('ShaderNodeOutputMaterial')
tree.links.new(edge.outputs[0],ink.inputs[0])
tree.links.new(ink.outputs[0],emission.inputs[0])
tree.links.new(emission.outputs[0],output_node.inputs[0])

camera=bpy.data.cameras.new('Three perspective')
cam=bpy.data.objects.new('Matched camera',camera)
scene.collection.objects.link(cam)
scene.camera=cam
camera.sensor_fit='HORIZONTAL'
camera.sensor_width=36
# Three world --> local street front --> Blender. Both cameras look down -Z.
from_world=Matrix(((0,0,1,23),(1,0,0,-28),(0,1,0,0),(0,0,0,1)))
report={'cameraFile':Path(source).name,'objects':len(objects),'triangles':triangles,
        'resolution':[scene.render.resolution_x,scene.render.resolution_y],
        'engine':'Blender Cycles','textureNodes':0,'cameras':{},
        'passes':passes.split(','),'openPassHides':sorted(o.name for o in glazing)}
for name in names.split(','):
    info=poses['film-'+name]
    x,y,z,w=info['rotation']
    world_camera=Matrix.Translation(Vector(info['position'])) @ Quaternion((w,x,y,z)).to_matrix().to_4x4()
    cam.matrix_world=from_world @ world_camera
    proj=info['projection']
    camera.lens=camera.sensor_width*proj[0]/2
    camera.shift_x=proj[8]/2
    camera.shift_y=proj[9]/(2*info['aspect'])
    camera.clip_start=proj[14]/(proj[10]-1)
    camera.clip_end=proj[14]/(proj[10]+1)
    bpy.context.view_layer.update()
    op=cam.calc_matrix_camera(bpy.context.evaluated_depsgraph_get(),
                             x=scene.render.resolution_x,y=scene.render.resolution_y)
    expected=Matrix([proj[i:i+4] for i in range(0,16,4)]).transposed()
    delta=max(abs(op[i][j]-expected[i][j]) for i in range(4) for j in range(4))
    assert delta < .00001,(name,delta)
    transform=from_world.inverted() @ cam.matrix_world
    pose_error=max(abs(transform[i][j]-world_camera[i][j]) for i in range(4) for j in range(4))
    assert pose_error < .00001,(name,pose_error)
    # Compare actual pixel projections of the imported object bounds.
    px=0.
    for point in bounds:
        a=op @ cam.matrix_world.inverted() @ point.to_4d()
        b=expected @ world_camera.inverted() @ from_world.inverted() @ point.to_4d()
        if a.w < .2 or abs(a.x)>a.w or abs(a.y)>a.w:
            continue
        px=max(px,abs(a.x/a.w-b.x/b.w)*scene.render.resolution_x*.5,
               abs(a.y/a.w-b.y/b.w)*scene.render.resolution_y*.5)
    report['cameras'][name]={'position':info['position'],'rotation':info['rotation'],
        'fov':info['fov'],'shiftY':camera.shift_y,'lens':camera.lens,'poseMaxError':pose_error,
        'projectionMaxError':delta,'visibleBoundsPixelError':px}
    for mode in passes.split(','):
        assert mode in ('clay','wire','open')
        wire=mode=='wire'
        scene.cycles.use_denoising=not wire
        scene.cycles.use_adaptive_sampling=not wire
        back.inputs[2].default_value=(.017,.028,.041,1) if wire else (.125,.149,.174,1)
        for obj in objects:
            obj.hide_render=mode=='open' and obj in glazing
            obj.data.materials.clear()
            obj.data.materials.append(lines if wire else gray)
        assert len({o.active_material for o in objects})==1
        scene.render.filepath=str(folder/(name+'-'+mode+'.png'))
        bpy.ops.render.render(write_still=True)
        print('Saved',name,mode,delta,px,flush=True)
    (folder/'cameras.json').write_text(json.dumps(report,indent=2),'utf8')
