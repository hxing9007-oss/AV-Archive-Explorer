"""Small Blender shopfront kit. Local metres: X along the shop, Y up, Z to the street."""
import bpy
import bmesh
from collections import defaultdict
from math import pi, cos, sin, tau
from mathutils import Vector

# Base colours are linear. Tints share a material and are stored as vertex colours.
PALETTE = {
    'Alloy':    ((1, 1, 1), .31, .82),
    'Coat':     ((1, 1, 1), .49, .21),
    'Ashlar':   ((1, 1, 1), .72, .035),
    'Joinery':  ((1, 1, 1), .48, .01),
    'Light':    ((1, 1, 1), .41, 0),
    'Display':  ((1, 1, 1), .57, 0),
    'Binding':  ((1, 1, 1), .67, .02),
    'Pane':     ((.16, .31, .39), .11, 0),
    'Cambium':  ((.61, .53, .44), .91, 0),
    'Leaf':     ((1, 1, 1), .84, 0),
    'Twig':     ((1, 1, 1), .89, 0),
    'Mineral':  ((1, 1, 1), .82, .01),
    'Pavior':   ((1, 1, 1), .91, .02),
    'Loam':     ((1, 1, 1), .98, 0),
}
FINISH = {
    'brass': ('Alloy', (.74, .424, .159)),
    'bronze': ('Alloy', (.276, .129, .062)),
    'nickel': ('Alloy', (.54, .56, .53)),
    'patina': ('Alloy', (.064, .09, .098)),
    'graphite': ('Coat', (.025, .033, .046)),
    'gasket': ('Coat', (.009, .012, .015)),
    'jade': ('Coat', (.018, .083, .071)),
    'wine': ('Coat', (.18, .037, .043)),
    'linen': ('Coat', (.81, .66, .47)),
    'stone': ('Ashlar', (.85, .85, .9)),
    'cream': ('Ashlar', (.98, .95, .94)),
    'basalt': ('Mineral', (.083, .105, .135)),
    'cement': ('Mineral', (.52, .53, .58)),
    'oak': ('Joinery', (.97, .91, .8)),
    'walnut': ('Joinery', (.57, .41, .27)),
    'lamp': ('Light', (1, .61, .268)),
    'strip': ('Light', (.86, .38, .102)),
    'glass': ('Pane', (1, 1, 1)),
    'bark': ('Cambium', (.85, .86, .87)),
    'mulch': ('Loam', (.33, .214, .13)),
}
parts = defaultdict(lambda: ([], [], []))
bark_uv = defaultdict(dict)
print_uv = defaultdict(dict)
layer = 'base'


def band(tier):
    global layer
    assert tier in ('base', 'middle', 'near')
    layer = tier


def mesh(finish, points, faces, uv=None):
    material, colour = FINISH[finish] if isinstance(finish, str) else finish
    vertices, polygons, tints = parts[(layer, material)]
    idx = len(vertices)
    if uv is not None:
        assert len(uv)==len(points)
        print_uv[layer,material].update((idx+i,coord) for i,coord in enumerate(uv))
    vertices.extend((x, -z, y) for x,y,z in points)
    if isinstance(colour, list):
        assert len(colour) == len(points)
        tints.extend(colour)
    else:
        tints.extend([colour] * len(points))
    polygons.extend(tuple(idx+i for i in face) for face in faces)


def loft(m, rings, loop=False, caps=True, opened=False):
    n = len(rings[0])
    assert n >= 2 and all(len(r) == n for r in rings)
    if m=='bark':
        # Axial metres along the curved branch and a continuous angular U.
        # Keep a full wrap at the trunk and less than a wrap on thin shoots.
        first=len(parts[layer,'Cambium'][0])
        previous=None
        v=(first*.367)%1
        for j,ring in enumerate(rings):
            centre=sum(map(Vector,ring),Vector())/n
            if previous is not None:
                v+=(centre-previous).length
            else:
                width=1.0 if n==21 else max(.16,tau*(Vector(ring[0])-centre).length)
            previous=centre
            for i in range(n):
                bark_uv[layer][first+j*n+i]=(i/n,v,width)
    faces = []
    for j in range(len(rings) if loop else len(rings)-1):
        a, b = j*n, ((j+1) % len(rings))*n
        for i in range(n-int(opened)):
            k = (i+1) % n
            faces.append((a+i, a+k, b+k, b+i))
    if not loop and caps:
        faces.extend([tuple(reversed(range(n))), tuple(range(n*(len(rings)-1), n*len(rings)))])
    mesh(m, [p for ring in rings for p in ring], faces)


def contour(w, d, radius, segments=1):
    x,z = w*.5, d*.5
    r = min(radius, x*.97, z*.97)
    if r <= .0001:
        return [(x,z), (-x,z), (-x,-z), (x,-z)]
    pts = []
    for j,(u,v) in enumerate([(1,1),(-1,1),(-1,-1),(1,-1)]):
        for i in range(segments+1):
            a = (j+i/segments)*pi/2
            pts.append((u*(x-r)+r*cos(a),v*(z-r)+r*sin(a)))
    return pts


def beam(m, x,y,z, w,h,d, b=.008, arc=1, yaw=0):
    # Mill the long edges only. End caps sit within adjoining stiles or spandrels.
    a = max(range(3), key=lambda i: (w,h,d)[i])
    u,v = ((h,d),(w,d),(w,h))[a]
    shape = contour(u,v,b,arc)
    def point(i,j,k):
        p,q,r = ((k,i,j),(i,k,j),(i,j,k))[a]
        return (x+p*cos(yaw)+r*sin(yaw), y+q, z+r*cos(yaw)-p*sin(yaw))
    loft(m, [[point(i,j,k) for i,j in shape] for k in (-(w,h,d)[a]*.5,(w,h,d)[a]*.5)])


def ledge(m, x,y,z, w,h,d, radius=.06, bevel=.008, n=4):
    # Rounded slab with a real bevel on both horizontal edges.
    bevel=min(bevel,h*.4,radius*.48)
    profile = [(-h/2,bevel),(-h/2+bevel,0),(h/2-bevel,0),(h/2,bevel)] if bevel else [(-h/2,0),(h/2,0)]
    loft(m,[[(x+u,y+t,z+v) for u,v in contour(w-2*e,d-2*e,radius-e,n)] for t,e in profile])


def turn(m, x,y,z, profile, n=16):
    loft(m, [[(x+r*cos(tau*i/n),y+dy,z+r*sin(tau*i/n)) for i in range(n)] for dy,r in profile])


def pipe(m, points, radius, n=8, closed=False):
    # Parallel transport avoids spinning the section round a bent pull or a branch.
    spine = list(map(Vector,points))
    axis = None
    slices=[]
    for j,p in enumerate(spine):
        t = (spine[(j+1)%len(spine) if closed else min(j+1,len(spine)-1)] -
             spine[j-1 if closed else max(0,j-1)]).normalized()
        if axis is None:
            axis = t.orthogonal().normalized()
        side = t.cross(axis).normalized()
        axis = side.cross(t).normalized()
        r = radius[j] if isinstance(radius,list) else radius
        slices.append([p+axis*(r*cos(tau*i/n))+side*(r*sin(tau*i/n)) for i in range(n)])
    # The thin shoots terminate inside adjoining branches and blossoms.
    # Omit buried end caps only on those sections, keeping the trunk closed.
    shoot=(m=='bark' and n<=7) or (isinstance(m,tuple) and m[0]=='Leaf')
    loft(m, slices, closed, caps=not shoot)


def post(m,a,b,r,n=8):
    pipe(m,[a,b],r,n)


def material_for(key):
    mat = bpy.data.materials.get(key)
    if mat:
        return mat
    mat = bpy.data.materials.new(key)
    mat.use_nodes = True
    colour,roughness,metal = PALETTE[key]
    node = mat.node_tree.nodes.get('Principled BSDF').inputs
    node['Base Color'].default_value = (*colour,1)
    node['Roughness'].default_value = roughness
    node['Metallic'].default_value = metal
    if key=='Light':
        node['Emission Color'].default_value = (1,.48,.18,1)
        node['Emission Strength'].default_value = 3.2
    if key=='Pane':
        node['Alpha'].default_value = .32
    if key in ('Leaf','Twig'):
        mat.use_backface_culling = False
    return mat


def build(output, name, offset):
    group=bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(group)
    objects=[]
    for (tier,key),(verts,faces,tints) in parts.items():
        label=f'{name}_{tier}_{key}'
        data=bpy.data.meshes.new(label)
        data.from_pydata(verts,[],faces)
        if key not in ('Leaf','Twig'):
            bm=bmesh.new()
            bm.from_mesh(data)
            bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces))
            for edge in bm.edges:
                edge.smooth=edge.is_manifold and edge.calc_face_angle() < .72
            bm.to_mesh(data)
            bm.free()
        data.update()
        assert len(data.vertices)==len(tints)
        colours=data.color_attributes.new(name='Tint', type='BYTE_COLOR',domain='POINT')
        colours.data.foreach_set('color',[v for color in tints for v in (*color,1)])
        data.color_attributes.active_color_index=0
        uv=data.uv_layers.new()
        for face in data.polygons:
            face.use_smooth=True
            axis=max(range(3),key=lambda a:abs(face.normal[a]))
            seam=False
            if key=='Cambium':
                around=[bark_uv[tier][k][0] for k in face.vertices]
                seam=len(around)<=4 and max(around)-min(around)>.5
            for i in face.loop_indices:
                x,z,y = data.vertices[data.loops[i].vertex_index].co
                # Keep timber vertical and stone at metre scale, including the returns.
                u,v = ((-z,y),(x,y),(x,-z))[axis]
                if key=='Twig':
                    index=data.loops[i].vertex_index%9
                    u,v=(index%3)*.5,(index//3)*.5
                if key=='Cambium':
                    u,v,width=bark_uv[tier][data.loops[i].vertex_index]
                    u=(u+int(seam and u<.5))*width
                if key=='Binding':
                    u,v=print_uv[tier,key][data.loops[i].vertex_index]
                if key=='Loam':
                    u,v=x*4.7,z*4.7
                if key=='Pavior':
                    u,v=u*1.673,v*1.673
                uv.data[i].uv=(u,1-v)
        data.materials.append(material_for(key))
        obj=bpy.data.objects.new(label,data)
        group.objects.link(obj)
        obj.select_set(True)
        objects.append(obj)
    bpy.ops.export_scene.gltf(filepath=str(output/(name+'.glb')), export_format='GLB',
                              use_selection=True, export_yup=True, export_cameras=False,
                              export_vertex_color='ACTIVE', export_all_vertex_colors=False,
                              export_extras=False, export_animations=False)
    for obj in objects:
        obj.select_set(False)
        obj.location=offset
    parts.clear()
    bark_uv.clear()
    print_uv.clear()
    band('base')
