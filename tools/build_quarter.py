"""Blender 4.3, background mode. Author in site metres (east, height, south)."""
import bpy
import bmesh
from math import sin, cos, pi, tau
from pathlib import Path
from collections import defaultdict
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'static/quarter/assets'
OUT.mkdir(exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.scene.unit_settings.system = 'METRIC'
parts = defaultdict(lambda: ([], []))
palette = {
    'Champagne': ((.82,.51,.225), .30,.81),
    'Oxide': ((.078,.068,.062), .44,.66),
    'Travertine': ((.84,.74,.6), .75,.04),
    'Nacre': ((.71,.75,.79), .27,.58),
    'LoggiaGlass': ((.12,.21,.31), .17,.07),
    'Midnight': ((.065,.107,.144), .31,.26),
    'Filament': ((1,.63,.26), .34,.24),
    'Opaline': ((1,.81,.56), .5,.07),
}


def sweep(mat, rows, smooth=False, loop=False):
    # A closed profile along a spine. Authoring Y-up to Blender Z-up.
    verts, faces = parts[(mat, smooth)]
    n, base = len(rows[0]), len(verts)
    for row in rows:
        verts.extend((x, -z, y) for x,y,z in row)
    for j in range(len(rows) if loop else len(rows)-1):
        a = base+j*n
        b = base+((j+1)%len(rows))*n
        for i in range(n):
            h = (i+1)%n
            faces.append((a+i,a+h,b+h,b+i))
    if not loop:
        faces.extend([list(range(base,base+n)),list(range(len(verts)-1,len(verts)-1-n,-1))])


def profile(w,h,bevel=.013):
    e = min(w*.25,h*.25,bevel)
    return [(w-e,h),(-w+e,h),(-w,h-e),(-w,-h+e),(-w+e,-h),
            (w-e,-h),(w,-h+e),(w,h-e)]


def lathe(mat,path,steps=80):
    sweep(mat,[[(r*cos(a),y,r*sin(a)) for r,y in path]
               for a in [i*tau/steps for i in range(steps)]],loop=True)


def build(name):
    for (key,smooth),(verts,faces) in parts.items():
        mesh = bpy.data.meshes.new(key)
        mesh.from_pydata(verts,[],faces)
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces))
        bm.to_mesh(mesh)
        bm.free()
        mesh.update()
        uv = mesh.uv_layers.new()
        for poly in mesh.polygons:
            poly.use_smooth = smooth
            axis = max(range(3),key=lambda i:abs(poly.normal[i]))
            for index in poly.loop_indices:
                p = mesh.vertices[mesh.loops[index].vertex_index].co
                if key == 'LoggiaGlass':
                    from math import atan2
                    x,z=abs(p.x),-p.y
                    along=8*(x-7.72)/11.44 if x<=19.16 else 8+8*atan2(x-19.16,z+57.97)/pi
                    uv.data[index].uv = (along,1-p.z)
                else:
                    uv.data[index].uv = (p[(axis+1)%3],p[(axis+2)%3])
        obj = bpy.data.objects.new(name+'_'+key,mesh)
        bpy.context.collection.objects.link(obj)
        mat = bpy.data.materials.get(key)
        if mat is None:
            mat = bpy.data.materials.new(key)
            mat.use_nodes = True
            color,rough,metal = palette[key]
            node = mat.node_tree.nodes.get('Principled BSDF').inputs
            node['Base Color'].default_value = (*color,1)
            node['Roughness'].default_value = rough
            node['Metallic'].default_value = metal
            if key in ('Filament','Opaline'):
                node['Emission Color'].default_value = (*color,1)
                node['Emission Strength'].default_value = 4 if key == 'Filament' else 2
        mesh.materials.append(mat)
        obj.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(OUT/(name+'.glb')),export_format='GLB',
                              use_selection=True,export_yup=True,export_cameras=False)
    bpy.ops.object.select_all(action='DESELECT')
    parts.clear()


# Equinox. Two twisted leaf castings, separate illuminated inner rim and brushed edge.
lathe('Midnight',[(.06,.69),(.87,.69),(.81,1.16),(.61,1.25),(.42,2.42),(.05,2.42)])
for y,r in [(.91,.85),(1.16,.77),(2.37,.48)]:
    lathe('Champagne',[(r-.12,y),(r,y),(r,y+.065),(r-.12,y+.065)])
lathe('Travertine',[(.26,1.26),(.57,1.26),(.39,2.36),(.26,2.36)])
for i in range(32):
    a=i*tau/32
    sweep('Filament',[[(cos(a+v)*(r+u),y,sin(a+v)*(r+u))
                      for u,v in profile(.02,.026)] for y,r in [(1.24,.61),(2.38,.43)]])
for side in (0,pi):
    for mat,offset,thick in [('Champagne',0,.12),('Filament',-.14,.034),('Nacre',.134,.021)]:
        rows=[]
        for i in range(97):
            t=i/96
            a=side+.16+1.24*(t-.5)
            w=.075+.52*sin(t*pi)**1.25
            r=.074+1.91*sin(pi*t)**.91
            y=2.39+10.05*t
            rows.append([((r+u+offset)*cos(a)-v*sin(a),y,
                          (r+u+offset)*sin(a)+v*cos(a))
                         for u,v in profile(thick,w if mat=='Champagne' else .071)])
        sweep(mat,rows,True)
# Fluted bronze finial and luminous heart.
lathe('Opaline',[(.056,2.34),(.16,6.2),(.061,8.1),(.012,10.9)],32)
for i in range(12):
    a=i*tau/12
    sweep('Champagne',[[(cos(a+v)*(r+u),y,sin(a+v)*(r+u)) for u,v in profile(.014,.074)]
                       for y,r in [(2.35,.083),(6.18,.208),(9.1,.066)]])
build('plaza-equinox')

# Portico. Tapered, double-curved porte-cochère supported by two cast piers.
def canopy(t,s):
    return (t*(7.62+.58*s),5.16+.37*s*s+.24*(1-t*t),-57+s*(4.68-1.25*t*t))


for mat,y,h in [('Oxide',0,.15),('Filament',-.12,.025),('Champagne',.19,.05),
                ('Travertine',.31,.082),('Opaline',.09,.033)]:
    rows=[]
    for i in range(49):
        t=i/24-1
        x,b,z=canopy(t,1)
        rows.append([(x,b+y+v,z+u) for u,v in profile(.1 if mat=='Oxide' else .13,h)])
    sweep(mat,rows)
for i in range(-15,16):
    t=i/15.5
    for mat,level,width,height in [('Midnight',0,.231,.048),('Champagne',-.058,.042,.081),
                                   ('Opaline',-.142,.024,.012)]:
        if mat=='Opaline' and i%3:
            continue
        rows=[]
        for j in range(9):
            x,y,z=canopy(t,j/8)
            rows.append([(x+u,y+level+v,z) for u,v in profile(width,height)])
        sweep(mat,rows)
for side in [-1,1]:
    for i in range(12):
        a=tau*i/12
        rows=[]
        for y,r in [(.23,.47),(.38,.47),(.59,.31),(3.82,.28),(4.42,.39),(5.42,.97)]:
            rows.append([(side*5.59+(r+u)*cos(a+v),y,-54.28+(r+u)*sin(a+v))
                         for u,v in profile(.057,.112)])
        sweep('Champagne' if i%3 else 'Opaline',rows)
    # Inlaid branching transom with a fan of tapered bronze sun rays.
    for i in range(10):
        a=(i+.5)*pi/20
        sweep('Champagne',[[(side*(r*cos(a)+v*sin(a)),9+r*sin(a)-v*cos(a),-56.34+u)
                           for u,v in profile(.048,w)] for r,w in [(1.2,.021),(5.99,.049)]])
for r in [1.19,1.38,4.94,5.69,6.06]:
    sweep('Filament' if r==1.19 else 'Champagne',
          [[((r+v)*cos(a),9+(r+v)*sin(a),-56.31+u) for u,v in profile(.042,.052)]
           for a in [pi*i/48 for i in range(49)]])
build('north-portico')

# A folded silver lantern. Each bay has a satin reveal, a curved
# head and a recessed, luminous jamb. It sits on the existing roof.
def lantern_section(a, depth, y):
    u,v=cos(a),sin(a)
    scale=(abs(u)**4+abs(v)**4)**-.25
    return (u*scale*(5.12+depth),y,-71+v*scale*(4.64+depth))


def make_lantern():
    base, top=58.56,63.86
    for j in range(32):
        t=tau*j/32
        # Narrow re-entrant grooves on four fluted silver elevations.
        for mat,section in [
            ('Midnight', [(-.46,-.085),(.46,-.085),(.46,-.31),(-.46,-.31)]),
            ('Nacre', [(-.395,-.093),(-.39,.036),(-.145,.085),
                       (.12,.212),(.298,.227),(.33,-.11)]),
            ('Champagne',[(.251,-.09),(.315,.29),(.397,.266),(.466,-.089)]),
            ('Opaline' if j%2 else 'Filament',
              [(-.42,-.05),(-.39,.044),(-.356,.025),(-.353,-.054)])]:
            rows=[]
            for y,fold in [(base,0),(59.21,0),(60.46,.106),(61.71,.18),
                           (62.75,.196),(63.44,.17),(63.68,.119)]:
                # Lean slightly as it rises; the taper is in the folded reveal.
                rows.append([lantern_section(t+k*tau/32,r+fold*(1+.37*cos(t*4)),y)
                             for k,r in section])
            sweep(mat,rows)
    for mat,depth,y,width,h in [
        ('Oxide',.07,58.73,.185,.128),('Filament',.225,58.96,.061,.052),
        ('Nacre',.19,63.64,.288,.087),('Opaline',.476,63.704,.025,.036),
        ('Nacre',.23,top-.055,.303,.055)]:
        sweep(mat,[[lantern_section(tau*i/96,depth+u,y+v)
                   for u,v in profile(width,h)] for i in range(96)],loop=True)
    # A recessed, weathered copper roof and drain stand back from the parapet.
    sweep('Oxide',[[lantern_section(tau*i/80,r,y) for r,y in
                  [(-.02,63.22),(-.02,63.39),(-4.07,63.39),(-4.07,63.22)]]
                  for i in range(80)],loop=True)
    for j in range(-4,5):
        sweep('Champagne',[[(u,y+63.53,-71+j*.286+v) for y,v in profile(.064,.104)]
                           for u in [-1.66,1.66]])
    # Two continuous, profiled mullions taper upwards into the silver lantern.
    # Leave the window line open between them to expose the existing glazing.
    course=[(25.21,1.16,-63.94),(34.55,.73,-63.96),(43.27,.54,-63.98),
            (51.4,.54,-63.94),(53.32,.54,-64.17),(55.7,.55,-65.68),(59.7,.56,-65.67)]
    for sign in [-1,1]:
        for mat,r,width,projection in [('Midnight',.19,.177,.34),('Champagne',.072,.414,.36),
                                        ('Nacre',.048,.726,.062)]:
            sweep(mat,[[(sign*(w+u),y,z+projection+v) for u,v in profile(r,width)] for y,w,z in course])
        for j in range(12):
            y=26.06+j*2.089
            w=.338+.022*max(0,11-j)
            sweep('Filament' if j%3!=1 else 'Opaline',[[
                (sign*w+u,h,-63.76+v) for u,v in profile(.053,.088)] for h in [y,y+1.49]])
    build('north-lantern')


make_lantern()

# Second-storey double loggia and rooftop screen, folded around the corner
# of each gallery. The ground-level colonnade below remains walkable.
def wing_arc(t):
    if t <= 1:
        return 7.72+11.44*t, -54.13-.99*cos(t*pi)-.36*t
    a=(t-1)*pi/2
    return 19.16+4.47*sin(a), -57.97+4.47*cos(a)


def wing(t, depth, y, side, lateral=0):
    x,z=wing_arc(t)
    x0,z0=wing_arc(t-.0001)
    x1,z1=wing_arc(t+.0001)
    dx,dz=x1-x0,z1-z0
    L=(dx*dx+dz*dz)**.5
    return side*(x+(lateral*dx-depth*dz)/L),y,z+(lateral*dz+depth*dx)/L


def make_wings():
    for side in [1,-1]:
        # Ceiling and roof construction follow the changing section.
        for mat,base,half,lip in [
            ('Oxide',5.93,.083,.28),('Champagne',6.06,.04,.32),('Filament',6.133,.026,.28),
            ('Midnight',6.28,.105,.22),('Champagne',8.86,.042,.074),
            ('Oxide',9.56,.14,.47),('Opaline',9.73,.026,.47),
            ('Travertine',10.07,.31,.48),('Champagne',10.418,.05,.52),
            ('Midnight',10.51,.05,.38),('Travertine',10.82,.29,.21),
            ('Champagne',11.14,.036,.246)]:
            thick=.15 if base>10.6 or base<9 else .38
            rows=[]
            for i in range(57):
                t=i/28
                rows.append([wing(t,lip-thick+u,base+v,side) for u,v in profile(thick,half)])
            sweep(mat,rows)
        for y in [5.91,9.57]:
            # Loft an actual floor slab back to the stone arcade. Split the
            # return into radial sectors so a miter cannot fold the inside edge.
            rows=[]
            for i in range(57):
                t=i/28
                x,_,z=wing(t,.16,y,side)
                bx,bz=(x,-58.6) if t<=1 else (side*19.16,-58.6)
                rows.append([(x,y,z),(x,y-.16,z),(bx,y-.16,bz),(bx,y,bz)])
            sweep('Oxide',rows)
        for i in range(13):
            t=i/8 if i<8 else 1+(i-8)/4
            for mat,r,w,depth in [('Midnight',-.12,.072,.14),('Champagne',.024,.034,.036)]:
                sweep(mat,[[wing(t,r+u,y,side,v) for u,v in profile(depth,w)] for y in [6.32,9.48]])
            if i not in (0,8,12):
                continue
            for mat,r,w,h in [('Travertine',.025,.31,.35),('Oxide',.38,.159,.05),('Filament',.432,.037,.027)]:
                sweep(mat,[[wing(t,r+u,y,side,v) for u,v in profile(h,w)] for y in [5.8,11.31]])
        # Actual glass ribbon divided into 12 window bays. The original key
        # light and suite atlas are shared by both wings at render time.
        sweep('LoggiaGlass',[[wing(t,u-.165,y,side) for u,y in
              [(.014,6.365),(.014,9.48),(-.014,9.48),(-.014,6.365)]]
              for t in [i/24 for i in range(25)]+[1+i/16 for i in range(1,17)]])
        # End walls enclose the return and join the existing curved corner.
        for x,z,dx,dz in [(7.71,-55.11,0,-3.52),(23.62,-57.97,-1.8,-5.63)]:
            for i in range(6):
                t=(i+.5)/6
                sweep('Travertine',[[(side*(x+dx*(t+v)+u),y,z+dz*(t+v))
                                for u,v in profile(.148,.081)] for y in [5.91,11.19]])
            for k in [-1,1]:
                sweep('Champagne',[[(side*(x+dx*t+k*.106+u),11.21+v,z+dz*t)
                  for u,v in profile(.047,.041)] for t in [0,1]])
        for i in range(12):
            t=(i+.5)/8 if i<8 else 1+(i-7.5)/4
            sweep('Champagne',[[wing(t,u-.61,y,side,v) for u,v in profile(.073,.066)]
                               for y in [10.25,11.43]])
        sweep('Champagne',[[wing(i/28,-.61+u,11.44+v,side) for u,v in profile(.065,.049)]
                          for i in range(57)])
    build('north-loggia')


make_wings()

# Harbour rotunda, slot 4. A copper oculus, curved standing seams, rebated
# stone portal and fan-out canopy. The central datum is the existing drum.
def make_rotunda():
    cx, cz = 39., 32.65

    def polar(r, a, y, j=0):
        return (cx + r*sin(a) + j*cos(a), y, cz + r*cos(a) - j*sin(a))

    def annular(mat, section, t0=0., t1=tau, n=80):
        loop = t1-t0 >= tau-.0001
        sweep(mat, [[polar(r, t0+(t1-t0)*i/n, y) for r,y in section]
                    for i in range(n+(not loop))], loop=loop)

    # A three metre wide graduated, folded metal curb shelters a clerestory.
    annular('Nacre', [(11.84,20.21),(11.99,20.24),(11.99,20.35),
                      (11.91,20.47),(11.72,20.52),(11.72,20.29)])
    annular('Midnight', [(11.96,20.5),(11.96,21.04),(11.81,21.15),
                         (11.4,21.15),(11.39,20.96),(11.72,20.49)])
    annular('Filament', [(11.948,20.49),(11.968,20.51),(11.968,20.57),(11.946,20.57)])
    annular('Champagne', [(11.72,21.11),(11.95,21.07),(11.95,21.18),
                           (11.89,21.23),(11.74,21.23)])
    annular('Nacre', [(11.77,21.17),(11.57,21.25),(10.05,21.17),
                       (10.05,21.02),(11.45,20.94)])
    # Radial rails with short pearl lamps. Avoid any repeated window textures.
    for i in range(40):
        a = i * tau/40
        sweep('Oxide',[[polar(r, a, y+v, u) for u,v in profile(.032,.032)]
                       for r,y in [(10.05,21.18),(11.62,21.26)]])
        if i%4 == 0:
            sweep('Opaline',[[polar(r,a,21.23+.059*(r-10)+v,u) for u,v in profile(.044,.03)]
                             for r in [10.16,11.09]])
    # Raised central lens with canted iris leaves, bronze knuckle and pale diffuser.
    annular('Oxide',[(2.72,23.04),(3.78,22.99),(3.78,23.12),(3.4,23.24),(2.72,23.26)])
    annular('Opaline',[(3.71,23.12),(3.73,23.14),(3.58,23.22),(3.54,23.19)])
    annular('Champagne', [(3.17,23.16),(3.5,23.2),(3.5,23.42),(3.11,23.38)])
    for i in range(24):
        a=i*tau/24
        sweep('Midnight' if i%3 else 'Oxide',[
            [polar(r,a+da,y+dy,j*w) for j,dy in [(-1,.02),(1,.064),(1,-.016),(-1,-.08)]]
            for r,da,y,w in [(1.53,0.,23.36,.207),(2.64,.21,23.44,.356),(3.4,.29,23.4,.448)]])
    annular('Nacre',[(1.39,23.405),(1.71,23.39),(1.74,23.53),(1.4,23.65)])
    annular('Opaline',[(1.4,23.55),(1.41,23.68),(.09,23.8),(.09,23.706)])
    annular('Champagne',[(.035,23.786),(.2,23.77),(.2,23.81),(.04,23.86)],n=22)

    # Paired fins flank the entrance, with fine vertical reveals and fanned soffit ribs.
    for side in (-1,1):
        for i in range(3):
            a=side*(.618+i*.117)
            h=19.99-i*1.22
            sweep('Travertine',[[polar(r+u,a,y,j) for j,u in profile(.37,.516,.061)]
                                 for y,r in [(.21,11.73),(4.94,11.82),(6.33,11.55),(h,11.55)]])
            for j in range(1,6):
                if 3.51*j>h-.5:
                    break
                sweep('Midnight',[[polar((11.76 if j==1 else 11.558)+u,a,y,v)
                                   for v,u in profile(.381,.521,.066)] for y in [3.51*j,3.51*j+.036]])
            for m,dx,b in [('Champagne',-.28,.048),('Oxide',.235,.081),('Filament',.229,.034)]:
                lift=.038 if m=='Filament' else 0.
                sweep(m,[[polar(r+.52+lift+u,a,y,v+side*dx) for v,u in profile(b,.029)]
                         for y,r in [(.24,11.73),(4.94,11.82),(6.33,11.55),(h-.12,11.55)]])
            sweep('Nacre',[[polar(11.55+u,a,y,j) for j,u in profile(.412,.57,.053)]
                            for y in [h-.08,h+.1]])
        for ix in range(2):
            x=side*(3.1+.52*ix)
            for mat,w,b,dz in [('Oxide',.2,.32,0),('Champagne',.125,.046,.337),('Filament',.032,.016,.386)]:
                sweep(mat,[[(cx+x+u*scale,y,44.58+dz+v) for u,v in profile(w,b)]
                           for y,scale in [(.18,1.18),(.6,1),(4.28,1),(5.02,1.36)]])
        for i in range(5):
            x=side*(.92+.29*i)
            sweep('Champagne',[[(cx+x+u,y,44.31+v) for u,v in profile(.018,.096)]
                               for y in [3.76,5.11]])
    # Elliptical folded brass canopy, tapered towards the storefront.
    def hood(t, ratio, y):
        return (cx+6.24*sin(t)*ratio, y, 42.91+4.28*cos(t)*ratio)
    for mat,a,h,d,w in [('Oxide',.59,5.02,1.,.13),('Nacre',.949,5.13,1.,.21),
                        ('Filament',.986,5.34,1.,.047),('Champagne',.58,5.39,1.,.11)]:
        sweep(mat,[[hood(j*.036,r,y) for r,y in [(a,h),(d,h),(d,h+w),(a,h+w)]]
                  for j in range(-40,41)])
    for i in range(-20,21):
        t=i*.068
        sweep('Opaline' if i%5==0 else 'Champagne',[
            [hood(t+u,r,4.98+v) for u,v in profile(.0064,.055)]
            for r in [.51,.974]])
    build('quay-rotunda')


make_rotunda()

# Save a site-aligned editable copy. The GLB roots remain local for placement.
for obj in bpy.context.scene.objects:
    if obj.name.startswith('plaza-'):
        obj.location.y = 23
bpy.context.preferences.filepaths.save_version=0
bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/'tools/quarter-core.blend'),compress=True)
