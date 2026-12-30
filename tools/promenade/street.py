"""Street furniture authored about the ground anchors of the existing eastern walk."""
from math import tau, pi, cos, sin
from profiles import band, beam, ledge, pipe, post, turn, loft, contour, mesh


def street_light():
    turn('patina',0,0,0,[(.147,.195),(.171,.207),(.209,.198),(.232,.163),(.311,.149),
                        (.352,.141),(.401,.121),(.839,.091),(.913,.074),(3.398,.047),(3.487,.117)],24)
    for h,r in [(.21,.196),(.376,.138),(.86,.095),(2.346,.069),(3.37,.066)]:
        turn('brass',0,h,0,[(-.014,r),(-.009,r+.002),(.009,r+.002),(.014,r)],16)
    turn('bronze',0,3.446,0,[(0,.079),(.089,.196),(.124,.216),(.151,.216),(.159,.183)],28)
    turn('lamp',0,3.581,0,[(0,.138),(.038,.159),(.374,.159),(.442,.149)],28)
    turn('patina',0,4,0,[(0,.183),(.021,.238),(.04,.238),(.061,.19),(.122,.112),
                         (.142,.056),(.159,.038),(.174,.022)],32)
    band('middle')
    for i in range(6):
        a=tau*i/6
        post('bronze',(.177*cos(a),3.584,.177*sin(a)),(.177*cos(a),4.03,.177*sin(a)),.012)
    for h in (3.625,3.981):
        turn('brass',0,h,0,[(0,.193),(.017,.193)],20)
    band('near')
    for j in range(10):
        a=tau*j/10
        post('bronze',(.128*cos(a),.366,.128*sin(a)),(.094*cos(a),.841,.094*sin(a)),.011,6)
    for i in (-1,1):
        for j in (-1,1):
            turn('nickel',i*.108,.204,j*.108,[(0,.018),(.024,.018)],6)
    band('base')


def garden_seat():
    # A rounded continuous planter, recessed seat and laminated curved end brackets.
    for m,y,h,w,d,r in [('basalt',.232,.18,4.053,2.351,.865),('bronze',.334,.053,4.16,2.397,.914),
                        ('stone',.425,.144,4.227,2.538,1.014),('strip',.326,.014,4.174,2.426,.962),
                        ('mulch',.488,.028,3.978,2.198,.909)]:
        ledge(m,0,y,0,w,h,d,r,.008,10)
    for i in range(7):
        z=.687+i*.088
        y=.563+.041*((i-3)/3)**2
        beam('oak',0,y,z,2.33,.056,.08,.009,2)
    for i in range(4):
        beam('walnut',0,.751+.098*i,.61-.022*i,2.31,.091,.047,.009,2)
    for s in (-1,1):
        u=s*1.009
        spine=[(.47,1.079),(.519,1.079),(.52,.717),(.552,.646),(.636,.586),(1.04,.489),(1.105,.471)]
        loft('patina',[[(u+x,y,z+v) for x,v in contour(.076,.061,.009)] for y,z in spine])
        beam('patina',u,.501,.903,.079,.095,.461,.011)
        for v in (.747,1.114):
            turn('bronze',u,.474,v,[(0,.092),(.038,.085),(.046,.051)],16)
        pipe('bronze',[(u,.548,1.215),(u,.72,1.179),(u,.761,1.116),(u,.775,1.043),
                       (u,.778,.739),(u,.794,.63)],.022,12)
        beam('oak',u,.799,.961,.074,.035,.374,.011,3)
        band('near')
        for j in range(4):
            post('brass',(u,.751+.098*j,.612-.022*j),(u,.751+.098*j,.639-.022*j),.011,8)
        for j in range(7):
            turn('brass',u,.59+.041*((j-3)/3)**2,.687+.088*j,[(0,.009),(.003,.009)],8)
        band('base')
    # Two shielded grazing lights are sunk into the actual stone coping.
    for s in (-1,1):
        turn('patina',s*1.548,.509,-.12,[(0,.142),(.022,.137),(.031,.112)],20)
        turn('lamp',s*1.548,.54,-.12,[(0,.089),(.004,.09)],16)
    planting(False)


def library_bed():
    # Slim book-end beds with two cast collars and a lower planting profile.
    for m,y,h,w,d,r in [('basalt',.221,.164,5.073,1.56,.709),('bronze',.32,.036,5.145,1.644,.745),
                        ('strip',.343,.012,5.153,1.653,.749),('stone',.389,.079,5.193,1.716,.773),
                        ('mulch',.45,.071,4.895,1.416,.679)]:
        ledge(m,0,y,0,w,h,d,r,.007,9)
    for x in (-2.143,2.143):
        turn('bronze',x,.483,0,[(0,.112),(.05,.092),(.076,.06)],16)
        turn('lamp',x,.554,0,[(0,.055),(.009,.048)],16)
    planting(True)


def planting(narrow):
    band('middle')
    # Folded strap leaves, fountain grass panicles and small agapanthus heads.
    import random
    rng=random.Random(781 if narrow else 5861)
    def leaf(x,y,z,a,w,h,r,green):
        points=[]
        # True pointed tips share one vertex. Tiny petals need one bend only.
        segments=2 if h<.05 else 3
        gradient=[]
        for j in range(segments+1):
            t=j/segments
            width=w*(.34+.77*sin((t*.82+.111)*pi))
            for k in ((0,) if j==segments else (-1,1)):
                px=x+r*t*t*cos(a)-k*width*sin(a)
                pz=z+r*t*t*sin(a)+k*width*cos(a)
                points.append((px,y+h*t*(1.93-1.17*t)+k*width*sin(a*2),pz))
                gradient.append(tuple(v*(.17+.93*t) for v in green))
        end=2*segments
        mesh(('Leaf',gradient),points,[(i,i+1,i+3,i+2) for i in range(0,end-2,2)]
             +[(end-2,end-1,end)])
    for i in range(114):
        a=rng.random()*tau
        x=rng.uniform(-1.85,1.85)
        z=rng.uniform(-.982,.408 if abs(x)<1.17 else .817)
        if narrow:
            x*=1.215
            z=rng.uniform(-.583,.583)
            if abs(x)>2 and (abs(z)<.194 or abs(z)>.443):
                continue
        elif max(abs(x)-1,0)**2+max(abs(z)-.155,0)**2>.83 or (abs(abs(x)-1.548)**2+(z+.12)**2<.037):
            continue
        h=rng.uniform(.194,.492)+(.38*max(0,1-abs(z)*1.97) if narrow else 0)
        for j in range(12):
            g=rng.uniform(.047,.172)
            leaf(x,.481,z,j*2.4+a,rng.uniform(.009,.023),h*rng.uniform(.71,1.31),
                 rng.uniform(.098,.319),(.36*g,g,.38*g))
        if i%4!=0:
            continue
        tip=(x+.133*cos(a),.82+rng.uniform(.06,.351)+(.39 if narrow else 0),z+.118*sin(a))
        post(('Leaf',(.079,.119,.026)),(x,.48,z),tip,.004,4)
        band('near')
        for k in range(14):
            direction=2.4*k
            x1=tip[0]+.073*cos(direction)
            z1=tip[2]+.073*sin(direction)
            h=tip[1]+.068*sin(k*.45)
            post(('Leaf',(.112,.172,.051)),tip,(x1,h,z1),.002,4)
            for j in range(3):
                leaf(x1,h,z1,2.094*j,.012,.038,.021,(.24,.131,.419) if i%3 else (.601,.427,.361))
        band('middle')
    # Several shades of rounded gravel between the clumps, above the mulch.
    band('near')
    for i in range(0 if narrow else 384):
        x,z=rng.uniform(-1.9,1.9),rng.uniform(-1.056,1.056)
        if max(0,abs(x)-1.073)**2+max(0,abs(z)-.19)**2>.771:
            continue
        r=rng.uniform(.017,.056)
        v=rng.uniform(.41,1.2)
        c=('Loam',(.53*v,.411*v,.286*v))
        # Only the crown of a stone embedded in the mulch is visible.
        rim=[(x+r*cos(j*tau/5),.497,z+r*.641*sin(j*tau/5)) for j in range(5)]
        peak=[(x+r*.41*cos(j*tau/3),.506+.41*r,z+r*.31*sin(j*tau/3)) for j in range(3)]
        mesh(c,rim+peak,[(0,5,1),(1,5,6),(1,6,2),(2,6,3),(3,6,7),(3,7,4),
                         (4,7,5),(4,5,0),(5,7,6)])
    band('base')
