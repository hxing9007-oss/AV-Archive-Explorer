"""Blender clay and topology review from the actual source meshes."""
import bpy,sys,math
from pathlib import Path
from mathutils import Vector
here=Path(__file__).resolve().parent
out=here.parents[1]/'data/exports/s1-interior'
out.mkdir(exist_ok=True,parents=True)
level,stem=sys.argv[sys.argv.index('--')+1:]
bpy.ops.wm.open_mainfile(filepath=str(here/(level+'.blend')))
s=bpy.context.scene
s.render.engine='CYCLES'
s.cycles.samples=4;s.cycles.max_bounces=2
s.cycles.use_denoising=True
s.render.resolution_x=1152;s.render.resolution_y=720
s.render.resolution_percentage=100
s.render.image_settings.file_format='PNG'
s.world=bpy.data.worlds.new('Neutral');s.world.color=(.5,.5,.5)
def coord(v):return Vector((v[0],-v[2],v[1]))
cam=bpy.data.cameras.new('Architecture')
o=bpy.data.objects.new('Inspection',cam);s.collection.objects.link(o);s.camera=o
cam.lens=17
def point(pos,target):
    o.location=coord(pos);o.rotation_euler=(coord(target)-o.location).to_track_quat('-Z','Y').to_euler()
high=level=='atrium'
if level=='lounge':point((0,1.6,4.17),(0,1.34,-3))
else:point((.3,2.1,8.3 if high else 7.3),(0,4.25 if high else 2,-1))
for x,z,h,power in [(0,0,10.6 if high else 4,1600),(-5,3,3.8,640),(5,-3,3.8,800),(0,6,3.9,650),(-7,-5,3.7,520),(7,4,3.7,620)]:
    lamp=bpy.data.lights.new('Review','POINT');lamp.energy=power;lamp.shadow_soft_size=1.25
    item=bpy.data.objects.new('Softbox',lamp);s.collection.objects.link(item);item.location=coord((x,h,z))
mat=bpy.data.materials.new('Clay');mat.use_nodes=True
nodes=mat.node_tree.nodes
mat.node_tree.nodes['Principled BSDF'].inputs[0].default_value=(.61,.61,.61,1)
bpy.context.view_layer.material_override=mat
def render(suffix):
    s.render.filepath=str(out/(stem+'-'+suffix+'.png'));bpy.ops.render.render(write_still=True)
render('gray')
wire=nodes.new('ShaderNodeWireframe');wire.use_pixel_size=True;wire.inputs[0].default_value=.7
mix=nodes.new('ShaderNodeMixRGB');mix.inputs[1].default_value=(.65,.67,.71,1);mix.inputs[2].default_value=(.018,.018,.025,1)
mat.node_tree.links.new(wire.outputs[0],mix.inputs[0])
mat.node_tree.links.new(mix.outputs[0],nodes['Principled BSDF'].inputs[0])
if level=='lounge':point((3.09,1.77,3.83),(-1.28,1.2,-2.91))
else:point((4.3,2.25,6.5),(-1,2.45,-2))
render('wire')
