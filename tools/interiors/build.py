"""Build one S1 floor at a time with Blender 4.3 in background mode.
Use right-handed Three.js coordinates in metres. Blender receives (x,-z,y).
"""
import bpy, math, random, sys, json
from pathlib import Path
from collections import defaultdict
from math import sin, cos, pi, atan2, hypot
from mathutils import Vector
from mathutils.bvhtree import BVHTree

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
OUT=ROOT/'static/quarter/assets/interiors'
OUT.mkdir(parents=True,exist_ok=True)
args=sys.argv[sys.argv.index('--')+1:]
floor=args[0]
rng=random.Random(3152)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene
# Albedo, metalness, roughness, self-illumination intensity.
palette={
 'Ivory':('dfcfb7',.04,.36,0),'Onyx':('28242b',.17,.27,0),'Vein':('aba096',.12,.22,0),
 'Gold':('d0a267',.8,.24,0),'Bronze':('705040',.7,.34,0),'Ink':('171621',.42,.33,0),
 'Oak':('81523a',.05,.52,0),'Pearl':('fff2df',.06,.36,0),'Linen':('bfada0',0,.79,0),
 'Wine':('702338',0,.53,0),'Sage':('405744',0,.61,0),'Moss':('719267',0,.63,0),
 'Glass':('6886aa',.25,.17,0),'Window':('1b223c',.45,.17,0),
 'Strip':('ffcc83',.05,.27,2.5),'Lumen':('fff1d7',.03,.22,3.2),'Iris':('bfacff',.1,.19,1.8),
 'Petal':('ed9da1',0,.64,0),'Blush':('ffd0ca',0,.65,0),'Smoke':('464353',.21,.44,0)}
def linear(s):
    return tuple((int(s[k:k+2],16)/255)**2.2 for k in (0,2,4))
mats={}
for name,(color,metal,rough,power) in palette.items():
    m=bpy.data.materials.new(name);m.use_nodes=True
    node=m.node_tree.nodes.get('Principled BSDF')
    m.diffuse_color=(*linear(color),1)
    node.inputs['Base Color'].default_value=m.diffuse_color
    node.inputs['Metallic'].default_value=metal
    node.inputs['Roughness'].default_value=rough
    if power:
        node.inputs['Emission Color'].default_value=m.diffuse_color
        node.inputs['Emission Strength'].default_value=power
    mats[name]=m
parts=defaultdict(lambda:([],[]))
def emit(m,pts,faces,b=0):
    verts,polys=parts[(m,b)]
    start=len(verts)
    verts.extend((x,-z,y) for x,y,z in pts)
    polys.extend(tuple(start+i for i in f) for f in faces)
# Loop from left near to right near to right far: counterclockwise viewed from above.
def prism(m,loop,y,h,b=0):
    n=len(loop)
    pts=[(x,y+dy,z) for dy in (-h/2,h/2) for x,z in loop]
    faces=[tuple(reversed(range(n))),tuple(range(n,2*n))]
    faces.extend((i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n))
    emit(m,pts,faces,b)
def box(m,x,y,z,w,h,d,b=0,a=0):
    c,s=cos(a),sin(a)
    prism(m,[(x+i*w*c/2+j*d*s/2,z-i*w*s/2+j*d*c/2) for i,j in [(-1,1),(1,1),(1,-1),(-1,-1)]],y,h,b)
def cyl(m,x,y,z,r,h,n=32,b=0,rz=None):
    prism(m,[(x+r*sin(i*2*pi/n),z+(rz or r)*cos(i*2*pi/n)) for i in range(n)],y,h,b)
def arc(m,x,y,z,r,w,h,start=0,end=2*pi,n=64,b=0):
    # Swept annular profiles with independent solid edges and end caps.
    pts=[];faces=[]
    circle=abs(end-start-2*pi)<.00001
    for i in range(n if circle else n+1):
        a=start+(end-start)*i/n
        for dr,dy in [(-w/2,-h/2),(w/2,-h/2),(w/2,h/2),(-w/2,h/2)]:
            pts.append((x+(r+dr)*sin(a),y+dy,z+(r+dr)*cos(a)))
    for i in range(n):
        off=4*i; nxt=((i+1)*4)%len(pts)
        for j in range(4):
            k=(j+1)%4
            faces.append((off+j,nxt+j,nxt+k,off+k))
    if not circle:faces.extend([(0,1,2,3),(-1+len(pts),len(pts)-2,len(pts)-3,len(pts)-4)])
    emit(m,pts,faces,b)
def beam(m,p,q,r,n=8,r2=None):
    p,q=Vector(p),Vector(q);v=(q-p).normalized()
    u=v.orthogonal().normalized();t=v.cross(u)
    pts=[a+(u*cos(i*2*pi/n)+t*sin(i*2*pi/n))*s for a,s in [(p,r),(q,r if r2 is None else r2)] for i in range(n)]
    emit(m,pts,[tuple(reversed(range(n))),tuple(range(n,2*n))]+[(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)])
def sign(text,x,y,z,size,mat='Lumen',a=0):
    curve=bpy.data.curves.new('Lettering','FONT');curve.body=text;curve.align_x='CENTER';curve.align_y='CENTER'
    curve.size=size;curve.extrude=.022;curve.bevel_depth=.004;curve.bevel_resolution=1;curve.resolution_u=6
    obj=bpy.data.objects.new('Lettering',curve);scene.collection.objects.link(obj)
    obj.location=(x,-z,y);obj.rotation_euler=(pi/2,0,a);curve.materials.append(mats[mat])
    bpy.context.view_layer.objects.active=obj;obj.select_set(True)
    bpy.ops.object.convert(target='MESH');obj.select_set(False)

def shell(w,d,h):
    box('Vein',0,-.16,0,w*2+.4,.32,d*2+.4)
    box('Ivory',0,h+.15,0,w*2+.4,.3,d*2+.4)
    for side in (-1,1):
        box('Ivory',side*(w+.16),h/2,0,.32,h,d*2)
        box('Ivory',0,h/2,side*(d+.16),w*2+.4,h,.32)
        for z in [-d+.2,d-.2]:
            box('Bronze',side*w*.5,.09,z,w,.18,.05)
        box('Bronze',side*(w-.1),.09,0,.08,.18,d*2)
    for side in (-1,1):
        box('Ink',side*.91,1.66,d-.085,1.81,3.32,.15,.025)
        box('Window',side*.91,1.66,d-.19,1.63,3.12,.06,.015)
        box('Gold',side*.17,1.4,d-.28,.052,.98,.11,.012)
    box('Gold',0,3.39,d-.16,4,.13,.32,.02)
    sign('E X I T',0,3.72,d-.32,.23,'Gold',pi)

def plant(x,z,scale=1,tree=False):
    s=scale
    for mat,y,r,h in [('Ink',.07,.53,.14),('Gold',.17,.55,.05),('Bronze',.49,.54,.6),('Gold',.795,.56,.035),('Ink',.81,.495,.035)]:
        cyl(mat,x,y*s,z,r*s,h*s,32,.008)
    # Each blade has two curled surfaces that meet along its midrib.
    for i in range(54):
        a=i*2.4;slope=i/54
        r=s*(.13+.87*slope)*rng.uniform(.73,1.1)
        u=Vector((cos(a),0,sin(a)));v=Vector((-sin(a),0,cos(a)))
        p=Vector((x,.811*s,z))+u*rng.uniform(.03,.37)*s
        height=s*rng.uniform(1.25,2.05)*(1.05-slope*.67)*(.42 if tree else 1)
        width=s*rng.uniform(.044,.125)
        points=[];polys=[]
        for j in range(7):
            t=j/6
            centre=p+u*r*t*t+Vector((0,height*(t+.24*sin(pi*t))-.37*r*t**5,0))
            d=width*(.015+sin(pi*t)**.7)
            points.extend([centre-v*d,centre+u*.26*d+Vector((0,d*.23,0)),centre+v*d])
            if j:
                k=3*j
                polys.extend([(k-3,k-2,k+1,k),(k-2,k-1,k+2,k+1)])
        emit(rng.choice(['Sage','Moss','Sage']),points,polys)
    if not tree:return
    base=Vector((x,.81*s,z));fork=base+Vector((.09,1.06,-.1))*s
    beam('Oak',base,fork,.12*s,10,.085*s)
    for i in range(9):
        a=i*2.4
        elbow=fork+Vector((cos(a)*.54,rng.uniform(.33,.86),sin(a)*.54))*s
        beam('Oak',fork,elbow,.061*s,7,.028*s)
        for j in range(5):
            t=a+rng.uniform(-1,1)
            end=elbow+Vector((cos(t)*rng.uniform(.26,.74),rng.uniform(.19,.82),sin(t)*rng.uniform(.26,.74)))*s
            beam('Oak',elbow,end,.021*s,5,.008*s)
            # Five separate shallow cups around each blossom's centre.
            for k in range(66):
                c=end+Vector((rng.gauss(0,.175),rng.gauss(0,.143),rng.gauss(0,.19)))*s
                rad=s*rng.uniform(.025,.074)
                n=Vector((rng.uniform(-1,1),rng.uniform(-1,1),rng.uniform(-1,1))).normalized()
                u=n.orthogonal().normalized();v=n.cross(u)
                pts=[c]
                for j in range(10):
                    a=j*pi/5
                    pts.append(c+((u*cos(a)+v*sin(a))*(1 if j%2 else .52)+n*(.37 if j%2 else .14))*rad)
                emit(rng.choice(['Blush','Petal','Blush','Pearl']),pts,[(0,i+1,(i+1)%10+1) for i in range(10)])

def lift(x,z,no=1):
    box('Ink',x,1.9,z,3.36,3.8,.4,.04)
    for side in (-1,1):
        box('Gold',x+side*1.32,1.63,z+.24,.12,3.26,.16,.018)
        box('Bronze',x+side*.62,1.58,z+.223,1.21,3.16,.046,.01)
        for dx in [.09,1.125]:
            box('Gold',x+side*dx,1.56,z+.257,.018,3.06,.02)
        box('Strip',x+side*1.52,1.76,z+.22,.026,3.41,.028)
    box('Gold',x,3.23,z+.22,2.73,.102,.17,.015)
    box('Ink',x+1.83,1.25,z+.15,.243,.52,.18,.02)
    box('Lumen',x+1.83,1.26,z+.25,.094,.094,.015)
    sign('L I F T     /     0'+str(no),x,3.52,z+.252,.168)

def stair(x,z):
    for i in range(25):
        y=.18*(i+1);u=z-.32*i
        box('Ivory',x,y-.09,u,2.52,.18,.33,.012)
        box('Bronze',x,y-.025,u+.162,2.51,.041,.024)
        if i%2==0:box('Strip',x,y-.074,u+.161,2.34,.031,.02)
        if i%3==0:
            for s in [-1,1]:
                box('Gold',x+s*1.215,y+.52,u,.04,1.04,.04)
    for s in [-1,1]:
        for dy,r,m in [(1.04,.048,'Gold'),(.25,.018,'Bronze'),(.55,.018,'Bronze'),(.83,.018,'Bronze'),(-.17,.125,'Bronze')]:
            beam(m,(x+s*1.215,dy+.18,z),(x+s*1.215,dy+4.5,z-7.68),r,10)

def featureLighting():
    # Stepped circular skylight, independently modelled cable and crystal drops.
    for y,r,w,h,m in [(13.22,4.48,.4,.39,'Ivory'),(13.02,4.44,.22,.055,'Strip'),(13.25,3.95,.08,.4,'Gold'),
                      (13.28,3.65,.19,.44,'Onyx'),(13.06,3.63,.07,.045,'Lumen'),
                      (12.4,2.43,.09,.12,'Gold'),(12.32,2.42,.08,.05,'Strip'),(11.8,1.97,.1,.12,'Gold')]:
        arc(m,0,y,-1.2,r,w,h,n=96)
    for i in range(106):
        a=i*2.4;r=.37+1.67*(i/106)**.5
        x,z=r*cos(a),-1.2+r*sin(a)
        end=4.55+1.9*(r-.37)+.58*sin(a*3)+rng.uniform(-.31,.31)
        beam('Gold',(x,13.4,z),(x,end,z),.007,4)
        beam('Iris' if i%3 else 'Strip',(x,end,z),(x,end+.98+rng.random(),z),.019,5)
        beam('Lumen',(x,end-.14,z),(x,end+.04,z),.006,5,.051)
    for i in range(4):
        arc('Strip',0,12.97,-1.2,2.6+i*.16,.033,.03,n=96)

def label_frame(x,y,z,w,h,a=0):
    # Front glass is reserved for the runtime photograph or engraved text.
    def panel(name,u,v,t,width,height,depth,bevel=0):
        box(name,x+u*cos(a)+t*sin(a),y+v,z+t*cos(a)-u*sin(a),width,height,depth,bevel,a)
    panel('Ink',0,0,-.096,w+.22,h+.22,.185,.034)
    panel('Gold',0,0,.004,w+.141,h+.141,.023,.006)
    panel('Onyx',0,0,.024,w+.092,h+.092,.026)
    for side in [-1,1]:
        panel('Strip',side*(w/2+.02),0,.043,.016,h+.021,.015)
        panel('Gold',0,side*(h/2+.013),.041,w+.054,.021,.024)

def kiosk(x,z,a):
    cyl('Ink',x,.08,z,.49,.16,36,.024)
    cyl('Strip',x,.163,z,.426,.021,36)
    box('Gold',x,.51,z,.36,.71,.25,.03,a)
    box('Onyx',x,.52,z,.31,.65,.28,.022,a)
    label_frame(x,1.54,z,.84,1.22,a)

def sofa(x,z,a,width=3.4):
    def piece(m,u,y,v,w,h,d,b):
        box(m,x+u*cos(a)+v*sin(a),y,z-u*sin(a)+v*cos(a),w,h,d,b,a)
    piece('Bronze',0,.15,0,width-.25,.24,.79,.065)
    piece('Oak',0,.29,0,width,.18,1.03,.072)
    for i in range(3):
        u=(i-1)*(width-.36)/3
        piece('Linen',u,.47,.09,(width-.395)/3,.23,.84,.098)
        piece('Linen',u,.75,-.34,(width-.38)/3,.72,.27,.108)
    for side in [-1,1]:
        piece('Linen',side*(width/2-.098),.544,0,.208,.52,1.014,.09)
        piece('Gold',side*(width/2-.098),.728,.46,.207,.012,.084,.004)

def low_table(x,z):
    for y,r,h,m in [(.04,.44,.08,'Bronze'),(.23,.207,.38,'Gold'),(.416,.75,.051,'Gold'),(.455,.73,.047,'Onyx')]:
        cyl(m,x,y,z,r,h,40,.012)
    for j in range(3):
        box('Wine' if j%2 else 'Oak',x-.22,.504+.055*j,z,.39,.052,.32,.01,.18*j)
        box('Pearl',x-.219,.504+.055*j,z,.39,.04,.325,.006,.18*j)
    cyl('Gold',x+.32,.57,z,.081,.19,16)
    cyl('Lumen',x+.32,.709,z,.119,.14,16,.03)

def crown(x,y,z):
    sign('S',x-.35,y,z,1.74,'Lumen')
    box('Lumen',x+.381,y,z,.201,1.08,.065,.012)
    box('Lumen',x+.38,y-.47,z,.61,.161,.066,.018)
    beam('Lumen',(x+.034,y+.31,z),(x+.369,y+.46,z),.094,10)
    for j in range(4):
        a=j*pi/2
        beam('Strip',(x+.877,y+.33,z),(x+.877+cos(a)*.171,y+.33+sin(a)*.171,z),.047,6,.004)

def atrium():
    shell(16,9.6,13.5)
    # Open horseshoe galleries. The two ends curve toward the vestibule.
    for y in [4.5,9]:
        for r,w,h,dy,m in [(7.72,3.66,.46,0,'Ivory'),(5.9,.078,.085,-.13,'Gold'),(5.87,.045,.062,-.04,'Strip'),
                           (5.93,.11,.076,.215,'Bronze'),(5.955,.025,1,.73,'Glass'),
                           (5.95,.088,.07,1.26,'Gold'),(5.93,.032,.035,1.2,'Lumen')]:
            arc(m,0,y+dy,.35,r,w,h,1.19,2*pi-1.19,96)
        for j in range(18):
            a=1.31+j*(2*pi-2.62)/17
            for m,r,dy,rad,h in [('Bronze',7.08,-.24,.143,.048),('Lumen',7.08,-.269,.107,.022)]:
                cyl(m,r*sin(a),y+dy,.35+r*cos(a),rad,h,16)
        for i in range(25):
            a=1.19+i*(2*pi-2.38)/24
            cyl('Bronze',5.957*sin(a),y+.736,.35+5.957*cos(a),.028,1.04,8)
        for side in [-1,1]:
            x=side*11
            for yoff,h,m in [(0,.45,'Ivory'),(-.12,.052,'Strip'),(.775,1.05,'Glass'),(1.3,.052,'Gold')]:
                w=5.8 if m=='Ivory' else .06
                box(m,side*(8.8 if m=='Ivory' else 5.93),y+yoff,6.08,w,h,6.93,.01)
            for z in [3,4.5,6,7.5,9]:
                box('Gold',side*5.94,y+.77,z,.052,1.04,.053)
            box('Ivory',side*14.2,y,0,3.6,.46,19.2)
            box('Ivory',side*9.9,y,-7.1,6.2,.46,5)
            if side<0 or y>5:box('Ivory',side*10.15,y,0,4.5,.46,10)
        box('Ivory',0,y,-8.88,16,.46,1.46)
        for x in [-13,-10,-7,0,7,10,13]:
            cyl('Lumen',x,y-.26,-6.8,.12,.045,16)
    # Full-height fluted supports with articulated collars.
    for side in [-1,1]:
        for z in [-5.5,.1,6.4]:
            x=side*(6.98 if z>0 else 7.6)
            cyl('Onyx',x,6.75,z,.49,13.5,48)
            for j in range(20):
                a=j*pi/10
                cyl('Gold' if j%5==0 else 'Bronze',x+.493*sin(a),6.75,z+.493*cos(a),.027,13.45,6)
            for base in [0,4.5,9]:
                for y,r,h,m in [(.18,.61,.36,'Ivory'),(.38,.575,.066,'Gold'),(.45,.53,.058,'Strip'),(4.06,.55,.095,'Gold'),(4.23,.63,.13,'Ivory')]:
                    cyl(m,x,base+y,z,r,h,40,.012)
    # Faceted bronze curtain wall behind the open gallery.
    for j in range(21):
        a=1.32+j*(2*pi-2.64)/20
        for dy in [4.5,9]:
            x,z=9.28*sin(a),.35+9.28*cos(a)
            box('Window',x,dy+2.24,z,1.67,4.08,.12,0,a)
            for edge in [.17,.23,3.6]:
                box('Bronze',x-.086*sin(a),dy+edge,z-.086*cos(a),1.67,.042,.08,0,a)
            if j%4==1:
                box('Onyx',x-.1*sin(a),dy+1.97,z-.1*cos(a),1.16,2.42,.055,.02,a)
                box('Gold',x-.14*sin(a),dy+1.97,z-.14*cos(a),1.02,2.28,.038,0,a)
                box('Oak',x-.17*sin(a),dy+1.97,z-.17*cos(a),.97,2.21,.05,0,a)
                for k in range(8):
                    t=-.42+.12*k
                    box('Bronze' if k%3 else 'Strip',x-.21*sin(a)+t*cos(a),dy+2,z-.21*cos(a)-t*sin(a),.018,1.73-.56*sin(k*.64),.024,0,a)
            box('Gold',x+.84*cos(a),dy+2.24,z-.84*sin(a),.047,4.12,.18,0,a)
            box('Bronze',x,dy+2.67,z,1.71,.055,.16,0,a)
            if j%2==0:box('Strip',x,dy+3.96,z,1.64,.07,.18,0,a)
    for i,x in enumerate([-12.4,-8.2,8.2,12.4]):
        lift(x,-9.24,i+1)
    for side in [-1,1]:
        for i in range(13):
            z=-8.4+1.41*i
            box('Oak',side*15.81,2.12,z,.3,4.17,1.37)
            box('Gold',side*15.63,2.17,z,.12,4.02,.035)
        for i in range(7):
            x=side*(2.65+i*2.06)
            box('Window',x,2.12,9.4,2.01,4.24,.14)
            box('Bronze',x+side,2.12,9.27,.069,4.24,.18)
        plant(side*5.22,2.92,1.12 if side<0 else .94,side<0)
        plant(side*5.95,-5.35,.9)
    stair(10.98,3.05)
    # Curved back-lit onyx brand wall and nested fluted brass sides.
    for i in range(-30,31):
        x=i*.168
        z=-6.64+.048*x*x
        box('Oak' if abs(i)>21 else 'Onyx',x,2.14,z,.174,4.28,.24,.009,-.096*x)
        if abs(i)>21:box('Gold' if i%4 else 'Strip',x,2.14,z+.143,.042,4.1,.065)
    box('Onyx',0,2.37,-5.96,6.4,3.74,.17,.06)
    for side in [-1,1]:
        box('Gold',3.24*side,2.3,-5.84,.045,3.95,.075)
        box('Strip',3.33*side,2.3,-5.91,.035,3.85,.035)
    crown(0,2.91,-5.82)
    sign('N O . 1    S T Y L E',0,2.1,-5.8,.295,'Strip')
    for r,y,h,m in [(2.91,.092,.17,'Onyx'),(2.95,.17,.045,'Strip'),(3,.23,.07,'Gold'),(3,.651,.78,'Ivory'),(3.04,1.062,.043,'Strip'),(3.1,1.133,.094,'Gold'),(3.085,1.2,.056,'Onyx')]:
        cyl(m,0,y,-1.8,r,h,96,.012,r*.48)
    for side in [-1,1]:
        x=side*1.74
        box('Bronze',x,1.25,-1.72,.48,.036,.25,.01)
        box('Ink',x,1.42,-1.72,.07,.34,.07)
        box('Ink',x,1.61,-1.72,.68,.408,.065,.02,side*.25)
        box('Gold',x,1.58,-1.678,.095,.026,.018)
    for r in [3.62,3.78,4.81]:
        arc('Strip' if r==3.62 else 'Gold',0,.009,-1.8,r,.038,.014,n=112)
    label_frame(0,1.51,-5.79,4.6,.54)
    # The tall portrait is backed by a free-standing gold-trimmed pier.
    for side in [-1,1]:
        a=-side*.43
        x,z=side*5.04,-2.2
        box('Onyx',x,2.07,z-.18,2.37,4.14,.47,.052,a)
        box('Gold',x,.19,z,2.46,.38,.76,.045,a)
        label_frame(x,2.13,z+.18,1.94,3.17,a)
        box('Strip',x,4.04,z,2.34,.059,.68,.01,a)
    kiosk(8.57,3.72,-1.14)
    for z in [-2.6,3.14]:
        sofa(-13.92,z,pi/2)
        low_table(-11.85,z)
    plant(-14.23,.28,.9)
    for k in range(16):
        a=k*pi/8
        beam('Gold',(-15.5,2.5,.25),(-15.5,2.5+1.14*sin(a),.25+1.14*cos(a)),.041,6,.019)
    for i in range(5):
        r=.42+i*.136
        for j in range(40):
            beam('Strip' if i==2 else 'Gold',(-15.42,2.5+r*sin(j*pi/20),.25+r*cos(j*pi/20)),(-15.42,2.5+r*sin((j+1)*pi/20),.25+r*cos((j+1)*pi/20)),.024)
    # Inlaid warm light at the ceiling edge, with a dark service slot.
    for side in [-1,1]:
        for z in [-7.6,-4.6,-1.6,1.4,4.4,7.4]:
            if side==1 and abs(z)<5:continue
            box('Onyx',side*12.33,4.22,z,5.62,.1,2.9,.025)
            for x in [10.04,14.66]:
                box('Strip',side*x,4.16,z,.047,.045,2.9)
    featureLighting()
slots=[]
def slot(x,y,z,w,h,a=0,**metadata):
    slots.append(dict(x=x,y=y,z=z,w=w,h=h,a=a,**metadata))
    label_frame(x,y,z,w,h,a)
    # A shallow, ribbed brass insert remains visible when a case is vacant.
    for i in range(-13,14):
        u=i*w/28
        length=h*(.44+.36*sin(i*pi/13)**2)
        box('Gold' if i%4==0 else 'Bronze',x+u*cos(a)+.042*sin(a),y,
            z-u*sin(a)+.042*cos(a),.014,length,.006,0,a)

def cabinet(x,z,a,number):
    def local(u,v):
        return x+u*cos(a)+v*sin(a),z+v*cos(a)-u*sin(a)
    def part(m,u,y,v,w,h,d,b=0):
        xx,zz=local(u,v)
        box(m,xx,y,zz,w,h,d,b,a)
    part('Onyx',0,2.16,-.4,2.952,4.32,.61,.055)
    for dy,dep,ht,mat in [(0.12,1.02,.23,'Bronze'),(.251,1.04,.04,'Strip'),(.47,.92,.42,'Oak'),
                            (.71,.98,.064,'Gold'),(.758,1.02,.044,'Onyx'),(3.37,.8,.07,'Bronze'),
                            (3.55,.93,.29,'Oak'),(3.73,1.05,.042,'Strip'),(3.85,1.1,.15,'Onyx')]:
        part(mat,0,dy,-.16,2.967,ht,dep,.01)
    for s in [-1,1]:
        part('Bronze',s*1.412,2.04,.014,.12,3.84,.29,.026)
        part('Gold',s*1.41,2.04,.155,.05,3.7,.026)
        part('Glass',s*1.23,2.02,.136,.017,2.39,.39)
        part('Gold',s*1.23,.86,.22,.029,.14,.24)
        for i in range(5):
            part('Gold',s*(1.342-i*.063),.463,.303,.021,.34,.027)
    for i in range(8):
        part('Bronze',0,3.97+i*.039,-.083,2.73,.014,.085)
    for i in range(-1,2):
        xx,zz=local(i*.88,.23)
        cyl('Ink',xx,3.35,zz,.073,.122,16)
        cyl('Lumen',xx,3.286,zz,.061,.013,16)
    # A physical ledge under glass, with an engraved catalogue label.
    part('Glass',0,1.224,.186,2.43,.021,.47)
    part('Gold',0,1.209,.416,2.46,.031,.022)
    part('Ink',0,1.01,.234,2.33,.323,.162,.018)
    for s in [-1,1]:
        part('Gold',s*1.051,1.01,.32,.019,.231,.018)
    slot(x,2.25,z,2.18,1.55,a,caption=[*local(0,.326),1.01])
    xx,zz=local(0,.321)
    sign('%02d'%number,xx,.485,zz,.207,'Gold',a)

def works():
    shell(10.8,7.92,5.7)
    # A concave row of four bronze vitrines and two perpendicular bays.
    for i,x in enumerate([-4.52,-1.54,1.54,4.52]):
        cabinet(x,-5.97+.041*x*x,-.079*x,i+1)
    for side in [1,-1]:
        for i,z in enumerate([-4.75,-1.55,1.65,4.85]):
            cabinet(side*8.88,z,-side*pi/2,5+i+(4 if side<0 else 0))
        for z in [-6.4,-3.15,.05,3.25,6.45]:
            cyl('Onyx',side*9.04,2.77,z,.156,5.54,20)
            for dy in [.21,4.24,5.28]:
                cyl('Gold',side*9.04,dy,z,.219,.146,20,.009)
        for i in range(2):
            x=side*(6.4+i*.29)
            box('Gold',x,2.35,-6.38,.064,4.62,.09)
        plant(side*6.93,-6.38,.93)
        box('Oak',side*5.95,2.05,7.74,7.96,4.1,.3,.036)
        for i in range(18):
            box('Bronze',side*(2.28+i*.423),2.1,7.535,.052,4.18,.088)
        # Low reading alcoves with illuminated inset skirting.
        sofa(3.13*side,2.47,pi,2.62)
        box('Gold',3.13*side,.26,3.036,2.42,.034,.027)
        box('Oak',3.13*side,.661,3.02,2.62,.82,.09,.038)
        box('Strip',3.13*side,1.059,3.055,2.46,.015,.027)
        for r,y,h,m in [(7.74,.013,.023,'Gold'),(7.82,.013,.023,'Gold'),(8.03,.014,.021,'Bronze')]:
            box(m,side*r,y,0,.029,h,13.5)
    # Inlaid, suspended coved ceiling broken up by a ribbed lantern vault.
    for i in range(-10,11):
        x=i*.94
        box('Ink',x,5.61,0,.926,.18,15.8)
        box('Gold',x-.456,5.474,0,.035,.088,15.78)
    for z in [-6.88,-3.66,-.44,2.78,6]:
        for i in range(27):
            a=pi*i/27;c=pi*(i+1)/27
            def arch(t):return (10.66*cos(t),4.33+1.061*sin(t),z)
            beam('Bronze',arch(a),arch(c),.104,8)
            beam('Strip',Vector(arch(a))+Vector((0,-.091,0)),Vector(arch(c))+Vector((0,-.091,0)),.026,6)
    for r,y,h,w,m in [(3.035,4.9,.26,.25,'Onyx'),(3.075,4.764,.051,.096,'Gold'),(2.88,4.773,.09,.08,'Strip'),
                      (2.6,4.85,.11,.07,'Gold'),(2.32,4.67,.037,.043,'Lumen')]:
        arc(m,0,y,.5,r,w,h,n=96)
    for i in range(36):
        a=i*pi/18
        x,z=2.68*cos(a),.5+2.68*sin(a)
        cyl('Bronze',x,5.07,z,.024,.8,8)
        cyl('Lumen',x,4.61,z,.036,.16,8)
    box('Onyx',0,4.76,-6.44,12.34,1.01,.35,.045)
    sign('W O R K S      /      0 2',0,4.77,-6.227,.438,'Strip')
    for x in [-4.15,4.15]:box('Gold',x,4.75,-6.223,3.1,.023,.053)
    for x in [-6.3,6.3]:
        box('Gold',x,1.988,7.498,3.34,3.976,.2,.034)
        box('Onyx',x,1.988,7.374,3.18,3.777,.08)
        sign('S 1',x,2.16,7.26,.88,'Lumen',pi)
        sign('N O . 1   S T Y L E',x,1.48,7.264,.158,'Gold',pi)

def gallery():
    """A radial portrait salon. The glass lantern is open to the entry."""
    shell(9.3,9.3,6.6)
    # Recessed stone bands and fluted bronze ribs around seventeen wall bays.
    start,end=.47,2*pi-.47
    for y,r,w,h,m in [(2.85,8.84,.41,5.7,'Smoke'),(.15,8.2,.82,.3,'Onyx'),
                      (.323,8.2,.74,.041,'Gold'),(.42,8.26,.64,.17,'Ink'),
                      (.522,8.31,.64,.045,'Iris'),(4.25,8.32,1.2,.38,'Onyx'),
                      (4.071,7.72,.04,.05,'Gold'),(4.48,8.18,1.08,.063,'Iris'),
                      (5.63,7.86,2.22,.4,'Ink'),(5.48,6.75,.05,.09,'Gold'),
                      (5.32,6.83,.08,.035,'Lumen')]:
        arc(m,0,y,0,r,w,h,start,end,140)
    for side in [-1,1]:
        x=side*2.8
        plant(x,7.9,.94)
        for i in range(9):
            box('Onyx',side*(2.17+i*.27),3.02,9.14,.26,6.04,.24,.018)
            box('Gold',side*(2.17+i*.27),2.64,9.01,.026,5.1,.062)
        box('Onyx',side*3.91,2.86,8.21,.24,5.72,2.51,.018)
        box('Strip',side*3.81,2.86,7,.066,5,.059)
    for i in range(18):
        t=.47+i*pi/10
        for j in range(-3,4):
            a=t+j*.006
            r=8.17+.06*abs(j)
            x,z=r*sin(a),r*cos(a)
            cyl('Bronze' if j else 'Gold',x,2.28,z,.034 if j else .05,3.61,8)
        x,z=8.15*sin(t),8.15*cos(t)
        for y in [.632,3.926]:
            cyl('Gold',x,y,z,.212,.11,16)
        cyl('Lumen',8.02*sin(t),2.26,8.02*cos(t),.024,1.64,8)
        for y,r in [(4.06,7.79),(5.4,7.1)]:
            cyl('Ink',r*sin(t),y,r*cos(t),.12,.14,16)
            cyl('Strip',r*sin(t),y-.08,r*cos(t),.082,.032,16)
    # The central portrait sits inside a cleft glass enclosure. Both the
    # suspension cables and the full-depth nested dais are physical elements.
    for y,r,h,m in [(.08,2.25,.16,'Onyx'),(.158,2.247,.022,'Gold'),
                    (.212,2.11,.086,'Smoke'),(.274,2.034,.05,'Iris'),
                    (.339,2.048,.069,'Gold'),(.429,1.955,.11,'Onyx'),
                    (.503,1.629,.048,'Strip'),(.567,1.673,.074,'Bronze'),
                    (.719,1.55,.23,'Ink'),(.851,1.595,.033,'Gold')]:
        cyl(m,0,y,0,r,h,96,.012)
    for y,r,w,h,m in [(2.6,1.565,.016,3.51,'Glass'),(.915,1.56,.044,.06,'Iris'),
                      (4.18,1.56,.048,.031,'Iris'),(4.265,1.565,.046,.06,'Gold')]:
        arc(m,0,y,0,r,w,h,.885,2*pi-.885,68)
    for k in range(28):
        a=.89+(2*pi-1.78)*k/27
        x,z=1.556*sin(a),1.556*cos(a)
        cyl('Gold' if k%3 else 'Iris',x,2.6,z,.011 if k%3 else .017,3.48,6)
    for x in [-.73,.73]:
        box('Bronze',x,2.55,-.155,.12,3.43,.21,.019)
    box('Onyx',0,2.45,-.14,2.01,3.23,.14,.045)
    sign('S 1',0,2.57,-.239,.711,'Gold',pi)
    sign('P O R T R A I T S',0,1.97,-.239,.134,'Iris',pi)
    slot(0,2.46,.046,1.81,2.78,hero=True)
    for index in range(17):
        a=(index-8)*pi/10
        def part(m,u,y,r,w,h,d,b=0):
            box(m,u*cos(a)-r*sin(a),y,-r*cos(a)-u*sin(a),w,h,d,b,a)
        part('Onyx',0,2.27,8.53,2.31,3.57,.28,.029)
        part('Bronze',0,2.316,8.283,1.88,2.56,.19,.026)
        for s in [-1,1]:
            part('Gold',s*.991,2.32,8.361,.024,2.84,.057)
        part('Gold',0,.84,8.09,1.62,.093,.57,.018)
        part('Glass',0,.911,8.09,1.52,.042,.5)
        part('Strip',0,3.944,8.15,1.86,.049,.117)
        slot(-8*sin(a),2.297,-8*cos(a),1.504,2.25,a)
    # A coffered crown: brass rays, tiered disk and two rings of lamp drops.
    cyl('Ink',0,6.428,0,9.28,.32,112)
    for i in range(60):
        a=i*pi/30
        box('Bronze',4.74*sin(a),6.14,4.74*cos(a),.061,.23,5.29,0,a)
        if i%3==0:
            cyl('Gold',3.2*sin(a),5.46,3.2*cos(a),.013,1.48,6)
            cyl('Iris',3.2*sin(a),4.804,3.2*cos(a),.038,.46,10)
    for y,r,w,h,m in [(5.8,5.97,.63,.35,'Onyx'),(5.63,5.68,.076,.052,'Strip'),
                      (5.526,5.26,.063,.061,'Gold'),(5.3,3.5,.13,.25,'Gold'),
                      (5.17,3.495,.09,.045,'Iris'),(4.72,2.35,.147,.116,'Bronze'),
                      (4.63,2.345,.077,.053,'Lumen'),(4.49,1.904,.097,.17,'Gold'),
                      (4.406,1.903,.088,.027,'Iris'),(4.38,1.546,.19,.067,'Onyx'),
                      (4.331,1.504,.045,.037,'Strip')]:
        arc(m,0,y,0,r,w,h,n=108)
    for i in range(12):
        a=i*pi/6
        for r,level in [(1.903,4.49),(2.35,4.72),(3.5,5.3)]:
            cyl('Bronze',r*sin(a),(6.38+level)/2,r*cos(a),.012,6.38-level,6)
    for r,m in [(2.59,'Gold'),(2.68,'Gold'),(3.6,'Iris'),(6.98,'Gold'),(7.19,'Gold')]:
        arc(m,0,.009,0,r,.025,.016,n=128)
    sign('P O R T R A I T S     /     0 3',0,4.92,-8.038,.374,'Strip')

def codex_case(x,z,a,kind,number):
    """Walnut document press, brass lattice and a row of leather bindings."""
    def part(m,u,y,v,w,h,d,b=0):
        box(m,x+u*cos(a)+v*sin(a),y,z+v*cos(a)-u*sin(a),w,h,d,b,a)
    part('Oak',0,1.69,-.426,1.615,3.38,.447,.019)
    for y,t,w,h,d,m in [(.097,.03,1.625,.19,1.24,'Onyx'),(.22,.04,1.603,.035,1.215,'Strip'),
                        (.464,-.031,1.49,.45,1.035,'Oak'),(.73,.039,1.61,.076,1.22,'Bronze'),
                        (.814,.065,1.54,.066,1.165,'Onyx'),(.879,.066,1.49,.032,1.114,'Gold'),
                        (2.44,.044,1.608,.071,.81,'Gold'),(2.505,.014,1.59,.041,.76,'Oak'),
                        (3.21,.015,1.628,.099,.95,'Oak'),(3.291,.036,1.609,.034,.97,'Strip')]:
        part(m,0,y,t,w,h,d,.009)
    for s in [-1,1]:
        part('Gold',s*.702,2.028,.139,.045,2.297,.05)
        part('Glass',s*.682,1.656,.171,.016,1.524,.58)
        part('Bronze',s*.701,1.654,.49,.038,1.531,.041)
        part('Bronze',s*.709,2.823,.01,.064,.598,.591)
        part('Gold',s*.339,.452,.501,.065,.065,.037,.012)
    for i in range(11):
        u=(i-5)*.115
        h=.41+.123*rng.random()
        m=rng.choice(['Wine','Smoke','Ink','Oak','Onyx'])
        part(m,u,2.53+h/2,.123,.103,h,.36)
        for v in [.09,.137,h-.069]:
            part('Gold',u,2.53+v,.306,.1,.014,.013)
    part('Lumen',0,2.389,.28,1.125,.033,.065)
    part('Bronze',0,1.013,.333,1.21,.052,.414)
    part('Glass',0,1.049,.327,1.169,.035,.389)
    slot(x,1.717,z,1.121,1.085,a,kind=kind,number=number)

def history():
    """Chronology drawn in perspective, between a pair of book galleries."""
    shell(11.4,8.7,5.85)
    for i in range(-8,9):
        x=i*1.267
        box('Oak',x,2.804,-8.44,1.249,5.608,.43,.02)
        box('Gold',x-.608,2.812,-8.205,.032,5.3,.075)
    # A continuous marble plinth with a glass guard. The client constructs
    # solid 3D columns from actual date counts above the brass datum.
    for m,y,z,w,h,d in [('Ink',.088,-6.881,16.79,.172,1.63),('Strip',.189,-6.88,16.73,.039,1.58),
                        ('Onyx',.595,-6.942,16.67,.775,1.465),('Gold',.986,-6.89,16.752,.052,1.571),
                        ('Ink',1.062,-6.918,16.823,.097,1.591),('Strip',1.118,-6.881,16.52,.021,1.517),
                        ('Onyx',2.268,-7.864,16.924,2.365,.418),('Bronze',3.627,-7.8,17.79,.311,.953),
                        ('Strip',3.485,-7.402,17.465,.047,.245),('Onyx',4.18,-7.73,17.89,.81,.574)]:
        box(m,0,y,z,w,h,d,.014)
    sign('S 1     /     C H R O N O L O G Y     0 4',0,4.162,-7.367,.364,'Strip')
    for i in range(-40,41):
        box('Gold',i*.205,1.314,-7.618,.024,.125 if i%5 else .268,.036)
    for y in [1.54,1.991,2.442,2.893,3.344]:
        box('Bronze',0,y,-7.632,16.54,.026,.037)
    for side in [-1,1]:
        x=side*9.12
        for i in range(13):
            z=-6.05+i*1.116
            box('Oak',x,2.46,z,.762,4.92,1.102,.021)
            box('Gold',x-side*.42,2.46,z-.492,.085,4.78,.055)
        for i in range(8):
            codex_case(side*8.296,-4.258+i*1.647,-side*pi/2,'series' if side>0 else 'prefix',i)
        for m,y,r,h,d in [('Bronze',3.558,8.284,.46,.8),('Gold',3.796,8.227,.068,1.04),
                          ('Onyx',4.161,8.271,.676,.97),('Strip',4.536,8.261,.046,1.02),
                          ('Oak',4.77,8.222,.372,1.353)]:
            box(m,r*side,y,1.479,d,h,13.445,.013)
        for offset in [-2.78,3.477]:
            sign('S E R I E S' if side>0 else 'P R E F I X',side*7.733,4.147,1.26+offset,.304,'Strip',-side*pi/2)
        # Reading islands with a book and an amber lamp on a low table.
        sofa(side*4.49,1.589,pi,2.858)
        low_table(side*4.49,-.047)
        plant(side*3.67,7.32,.91)
        plant(side*7.46,-5.48,.78)
        for x in [2.14,4.894,7.648]:
            box('Oak',side*x,2.358,8.561,.284,4.716,.261,.018)
            box('Gold',side*x,2.366,8.423,.18,4.638,.025)
        for i in range(2):
            x=side*(3.497+i*2.766)
            box('Onyx',x,2.264,8.563,2.394,4.589,.179,.02)
            box('Strip',x,4.457,8.425,2.33,.035,.028)
            for j in range(11):
                box('Bronze',x+(j-5)*.195,2.441,8.421,.037,3.17-.917*cos(j*.6),.071)
        box('Gold',side*3.72,4.18,-7.417,.928,.035,.062)
        box('Gold',side*6.134,4.18,-7.413,3.711,.039,.053)
        for r in [2.458,2.56,6.733]:
            box('Gold',side*r,.007,.78,.032,.013,14.777)
    # A folded coffer ceiling supported by eight solid transverse trusses.
    box('Onyx',0,5.743,0,18.57,.197,17.48)
    for i in range(8):
        z=-7.602+2.106*i
        for s in [-1,1]:
            for dy,r,mat in [(0,.153,'Oak'),(-.137,.033,'Gold'),(-.2,.024,'Strip')]:
                beam(mat,(0,5.454+dy,z),(s*8.839,4.866+dy,z),r,8)
        box('Bronze',0,5.338,z,.794,.214,.432,.028)
        if i%2==0:
            for s in [-1,1]:
                beam('Gold',(s*.682,5.33,z),(s*.682,4.806,z),.023)
            box('Gold',0,4.737,z,2.058,.141,.49,.021)
            box('Lumen',0,4.647,z,1.964,.091,.439,.028)
    for i in range(-15,16):
        x=i*.527
        box('Bronze',x,5.591-.069*abs(x),0,.057,.116,17.321)
    for side in [-1,1]:
        for i in [3.1,3.28,6.341,6.521]:
            box('Strip',side*i,5.442-.069*i,0,.042,.063,17.231)
    for m,y in [('Gold',.011),('Bronze',.009)]:
        box(m,0,y,-5.492-3.7*y,14.081,.012,.021)

def scope(x,z):
    """Brass terrestrial telescope with an alt-azimuth mount."""
    for i in range(3):
        a=2*pi*i/3
        foot=(x+sin(a)*.504,.06,z+cos(a)*.504)
        apex=(x+.08*sin(a),1.256,z+.08*cos(a))
        beam('Ink',(foot[0],0,foot[2]),foot,.062)
        beam('Oak',foot,apex,.037,9,.056)
        for offset in [.06,.75,.96]:
            beam('Gold',Vector(foot).lerp(Vector(apex),offset),Vector(foot).lerp(Vector(apex),offset+.036),.061,9)
        beam('Gold',Vector(foot).lerp(Vector(apex),.28),(x,.49,z),.015)
    cyl('Bronze',x,1.254,z,.179,.122,24,.013)
    cyl('Gold',x,1.379,z,.083,.164,24,.012)
    beam('Gold',(x-.178,1.474,z),(x+.178,1.474,z),.081,16)
    def lens(t):return x-.441*t,1.525-.242*t,z-.866*t
    for m,lo,hi,r in [('Onyx',-.528,-.21,.059),('Gold',-.217,.2,.098),
                      ('Bronze',.198,.555,.125),('Gold',.53,.643,.142),
                      ('Window',.638,.647,.115),('Gold',-.554,-.499,.064),
                      ('Window',-.56,-.555,.05),('Gold',-.355,-.31,.072)]:
        beam(m,lens(lo),lens(hi),r,28)

def floor_lamp(x,z):
    for y,r,h,m in [(.04,.264,.078,'Bronze'),(.089,.188,.033,'Gold'),(.871,.026,1.58,'Gold'),
                    (1.546,.345,.037,'Gold'),(1.753,.341,.377,'Lumen'),(1.964,.35,.038,'Bronze')]:
        cyl(m,x,y,z,r,h,32,.008)
    for i in range(20):
        a=i*pi/10
        cyl('Gold',x+.342*sin(a),1.76,z+.342*cos(a),.008,.376,6)

def lounge():
    """Top glazed bay in the 15 by 14 metre crown of the original S1 tower."""
    # North wall has a real opening, with glass, recessed tracks and a guard rail.
    box('Oak',0,-.122,0,13.56,.244,12.8)
    box('Ivory',0,3.259,0,13.56,.218,12.82)
    for i in range(-16,17):
        box('Bronze',i*.401,.0045,0,.007,.009,12.715)
        for j in range(4):
            box('Bronze',i*.401,.0045,-5.73+3.571*j+((i+16)%3)*.7,.401,.009,.008)
    for x in [-5.96,-3.62,-1.24,1.24,3.62,5.96]:
        box('Ink',x,1.56,-6.21,.127,3.12,.247,.014)
        box('Gold',x,1.56,-6.076,.046,3.12,.028,.006)
    for x in [-4.79,-2.43,0,2.43,4.79]:
        box('Glass',x,1.546,-6.23,2.404,2.91,.018)
    for y,h,d,m in [(3.028,.231,.416,'Onyx'),(2.914,.041,.32,'Gold'),
                     (.109,.216,.433,'Onyx'),(.23,.025,.421,'Gold'),(.302,.11,.162,'Ink')]:
        box(m,0,y,-6.177,12.294,h,d,.012)
    for i in range(-7,8):
        box('Bronze',i*.784,.561,-5.781,.043,1.11,.046)
    for y in [.109,1.043]:
        box('Gold',0,y,-5.775,11.164,.042,.064,.01)
    box('Glass',0,.559,-5.769,10.987,.925,.016)
    box('Onyx',0,1.101,-5.742,11.244,.071,.154,.024)
    for side in [-1,1]:
        box('Ivory',side*6.67,1.556,0,.26,3.125,12.75)
        box('Oak',side*6.41,1.556,-6.145,.903,3.128,.492)
        box('Oak',side*3.311,1.556,6.216,6.622,3.128,.261)
        for i in range(11):
            x=side*(5.647+.082*i)
            box('Linen',x,1.595,-5.936,.096,3.09,.204+.077*sin(i*1.46),.041,.06*i*side)
        box('Gold',side*6.068,1.33,-5.78,.882,.151,.087,.013)
        # Floor-to-ceiling panelled walnut walls, with slim brass reveals.
        for i in range(11):
            z=-5.392+i*1.075
            box('Oak',side*6.48,1.53,z,.164,3.061,1.064,.008)
            box('Bronze',side*6.37,1.53,z+.462,.073,3.016,.05)
        for z in [-3.861,.401,4.654]:
            box('Bronze',side*6.363,1.69,z,.16,1.569,.36,.032)
            box('Strip',side*6.235,1.75,z,.12,1.324,.121,.033)
        for v in [-1,1]:
            for m,y,u,h,w in [('Ink',3.024,5.974,.275,.675),('Gold',2.88,5.718,.046,.074),('Strip',2.85,5.739,.024,.022)]:
                if v>0:box(m,side*u,y,0,w,h,12.38,.009)
                else:box(m,0,y,side*u,11.67,h,w,.009)
        for i in range(5):
            x=side*(1.119+i*1.021)
            for z in [-4.866,-.122,4.44]:
                cyl('Bronze',x,3.087,z,.088,.081,16)
                cyl('Lumen',x,3.039,z,.063,.022,16)
        for r,m in [(.599,'Onyx'),(.62,'Gold'),(.642,'Strip')]:
            arc(m,side*4.1,2.744,.212,r,.02,.056,n=48)
        for i in range(3):
            a=i*pi*2/3
            cyl('Bronze',side*4.1+.6*sin(a),2.92,.212+.6*cos(a),.008,.36,6)
        # Lounge suites are set back to keep a broad, open promenade at the window.
        sofa(side*4.972,-.65,-side*pi/2,3.354)
        sofa(side*3.859,1.694,pi,2.842)
        low_table(side*3.191,-.341)
        floor_lamp(side*5.566,1.902)
        plant(side*5.169,-4.616,.896)
        plant(side*5.538,4.999,.739)
        box('Smoke',side*3.993,.017,-.241,4.108,.022,4.884,.007)
        for s in [-1,1]:
            for k in range(3):
                box('Bronze',side*3.993+s*(1.86+.052*k),.033,-.241,.025,.009,4.604)
                box('Bronze',side*3.993,.033,-.241+s*(2.254+.04*k),3.956,.009,.016)
        for x,z in [(side*4.729,.51),(side*4.908,-1.79),(side*4.91,1.773)]:
            box('Wine',x,.791,z,.46,.444,.347,.124,.44)
        box('Bronze',side*.721,1.348,6.003,1.429,2.696,.116,.012)
        for dx in [.074,1.385]:
            box('Gold',side*dx,1.353,5.935,.034,2.704,.027)
        box('Strip',side*1.502,1.353,5.95,.036,2.704,.044)
        box('Onyx',side*3.361,1.49,5.965,2.789,2.978,.191,.044)
        for k in range(12):
            box('Bronze',side*(1.97+k*.251),1.459,5.845,.041,2.883,.04)
    sign('L I F T     /     0 5',0,2.851,5.918,.178,'Strip',pi)
    # An illuminated collection case and a small brass astrolabe.
    label_frame(-3.361,1.627,5.673,2.338,1.783,pi)
    sign('C O L L E C T I O N',-3.361,2.761,5.712,.136,'Gold',pi)
    for k in range(16):
        a=k*pi/8
        for r in [.78,.864,.896]:
            def p(t):return (3.361+r*sin(t),1.62+r*cos(t),5.782)
            for j in range(3):
                beam('Strip' if r==.864 else 'Gold',p(a+j*pi/24),p(a+(j+1)*pi/24),.017,6)
        beam('Gold',(3.361+.494*sin(a),1.62+.494*cos(a),5.74),(3.361+.713*sin(a),1.62+.713*cos(a),5.74),.013)
    for t in [-.422,.885]:
        beam('Gold',(3.361,1.62,5.704),(3.361+.561*sin(t),1.62+.561*cos(t),5.704),.034,7,.011)
    scope(2.069,-4.133)

def finish():
    solids=[o for o in scene.objects if o.type=='MESH' and o.data.materials[0].name not in ('Glass','Lumen','Iris','Strip')]
    points=[];faces=[]
    for obj in solids:
        verts=obj.data.vertices
        offset=len(points)
        points.extend(obj.matrix_world@v.co for v in verts)
        faces.extend(tuple(offset+i for i in f.vertices) for f in obj.data.polygons)
    bvh=BVHTree.FromPolygons(points,faces)
    for obj in solids:
        m=obj.data;name=m.materials[0].name
        if name in ('Ivory','Onyx','Oak','Vein','Linen'):
            uv=m.uv_layers.new(name='UVMap')
            for f in m.polygons:
                drop=max(range(3),key=lambda k:abs(f.normal[k]))
                axes=[j for j in range(3) if j!=drop]
                for i in f.loop_indices:
                    p=m.vertices[m.loops[i].vertex_index].co
                    uv.data[i].uv=(p[axes[0]]/3,p[axes[1]]/3)
        if name in ('Petal','Blush','Sage','Moss'):continue
        ao=m.color_attributes.new(name='occlusion',type='FLOAT_COLOR',domain='POINT')
        for v in m.vertices:
            n=v.normal.normalized()
            p=obj.matrix_world@v.co+n*.012
            u=n.orthogonal().normalized();t=n.cross(u)
            occ=0
            for j in range(6):
                d=(n*.77+u*cos(j*pi/3)+t*sin(j*pi/3)).normalized()
                hit=bvh.ray_cast(p,d,1.45)[3]
                if hit is not None:occ+=1-hit/1.45
            a=max(.19,1-.127*occ)
            ao.data[v.index].color=(a,a,a,1)
        m.color_attributes.active_color=ao

def export():
    bpy.context.preferences.filepaths.save_version=0
    if slots:
        (OUT/(floor+'.json')).write_text(json.dumps(slots,indent=1),encoding='utf-8')
    for (name,b),(verts,faces) in parts.items():
        mesh=bpy.data.meshes.new(name)
        mesh.from_pydata(verts,[],faces);mesh.update()
        obj=bpy.data.objects.new(name,mesh);scene.collection.objects.link(obj);mesh.materials.append(mats[name])
        if b:
            mod=obj.modifiers.new('Milled edges','BEVEL');mod.width=b;mod.segments=2;mod.limit_method='ANGLE';mod.angle_limit=.56
            bpy.context.view_layer.objects.active=obj
            bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.context.view_layer.update()
    finish()
    bpy.ops.wm.save_as_mainfile(filepath=str(HERE/(floor+'.blend')),compress=True)
    bpy.ops.export_scene.gltf(filepath=str(OUT/(floor+'.glb')),export_format='GLB',export_yup=True,export_animations=False,export_cameras=False,export_lights=False,export_vertex_color='ACTIVE')
    print('MODEL',floor,sum(len(p.vertices)-2 for obj in scene.objects if obj.type=='MESH' for p in obj.data.polygons))
globals()[floor]()
export()
