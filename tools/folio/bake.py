"""Static proximity shading on the tint channel. No extra atlas or runtime pass."""
from math import tau, cos, sin, sqrt
import bpy
import bmesh
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def bake_contact(parts):
    vertices, faces, spans = [], [], []
    for (tier, slot), (verts, polys, colors) in parts.items():
        if slot in {'Glazing','Cove'}:
            continue
        offset = len(vertices)
        vertices.extend(verts)
        faces.extend(tuple(i+offset for i in poly) for poly in polys)
        spans.append((slot,offset,colors))
    # Use the same normals as the assembled, exported version of the solids.
    data = bpy.data.meshes.new('Temporary occluders')
    data.from_pydata(vertices,[],faces)
    bm = bmesh.new()
    bm.from_mesh(data)
    bpy.data.meshes.remove(data)
    bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces))
    bm.normal_update()
    assert all(edge.is_manifold for edge in bm.edges)
    assert len(bm.verts) == len(vertices)
    bm.verts.ensure_lookup_table()
    tree = BVHTree.FromBMesh(bm)
    # Deterministic cosine-weighted hemisphere. Limit hits to adjacent trim;
    # broad sky light and directional illumination stay in the city shader.
    count = 22
    rays = []
    for i in range(count):
        t = (i+.5)/count
        a = tau*i*.61803398875
        rays.append(Vector((sqrt(t)*cos(a),sqrt(t)*sin(a),sqrt(1-t))))
    z = Vector((0,0,1))
    for slot,offset,colors in spans:
        radius = {'Binding':.23,'Millwork':.76,'Brass':.46}.get(slot,1.09)
        for i,rgb in enumerate(colors):
            v = bm.verts[i+offset]
            if v.normal.length_squared < .9:
                continue
            origin = v.co + v.normal*.003
            basis = z.rotation_difference(v.normal)
            occ = 0
            for ray in rays:
                direction = basis @ ray
                _,normal,_,distance = tree.ray_cast(origin,direction,radius)
                if distance is not None and normal.dot(direction)<0:
                    occ += 1 - (distance/radius)**.76
            scale = .29 + .71 * (1-occ/count)**2.3
            colors[i] = tuple(channel*scale for channel in rgb)
    bm.free()
