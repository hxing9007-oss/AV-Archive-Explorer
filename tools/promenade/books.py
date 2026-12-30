"""Window furniture for the bookshop. Book dimensions, including bindings, in metres."""
from math import cos, sin, pi
from random import Random
from profiles import beam, ledge, post, band, loft, turn, pipe, mesh
from fronts import counter

PAPER=('Display',(.823,.706,.485))
INK=('Display',(.032,.034,.054))
CLOTH=[(.308,.073,.043),(.027,.076,.109),(.093,.181,.19),(.683,.498,.237),
       (.671,.594,.44),(.092,.021,.046),(.653,.226,.097),(.119,.129,.179),
       (.449,.521,.478),(.078,.149,.115),(.179,.226,.311)]


def binding(rng,x,h,z,w,height,colour):
    # The cloth folds round a rounded spine, with a set-back page block
    # and a gold line tangent to the crown. Keep paper edges just inside.
    size=w*.5
    d=.212+rng.uniform(-.016,.036)
    a=rng.uniform(-.048,.048)
    def at(u,y,v):
        return (x+u*cos(a)+v*sin(a),y+h,z+v*cos(a)-u*sin(a))
    section=[(-size,-d),(-size,-.014),(-size*.97,-.006),(-size*.68,.001),
             (0,.004),(size*.74,.001),(size*.97,-.006),(size,-.014),(size,-d)]
    n=len(section)
    number=rng.randrange(16)
    points,uv,colours=[],[],[]
    # One atlas cell per spine. Edge tints give the cloth a rounded shoulder
    # and darken the contact with the shelf without per-book shadow maps.
    for j,y in enumerate((0,.032,height-.014,height)):
        for i,(u,v) in enumerate(section):
            points.append(at(u,y,v))
            shade=[.43,.89,1,.74][j]*[.54,.43,.59,.88,1,.92,.56,.43,.57][i]
            colours.append(tuple(c*shade for c in colour))
            uv.append(((number%8+.5+.48*u/size)/8,(1-number//8+.024+.952*y/height)/2))
    faces=[(n*j+i,n*j+(i+1)%n,n*(j+1)+(i+1)%n,n*(j+1)+i) for j in range(3) for i in range(n)]
    mesh(('Binding',colours),points,faces,uv)
    band('near')
    cap=[at(u,height+.001,v) for u,v in [(-size+.003,-.017),(size-.003,-.017),
                                         (size-.003,-d+.005),(-size+.003,-d+.005)]]
    mesh(PAPER,cap,[(3,2,1,0)])
    # Fine bands on the special editions are raised above the cloth.
    if rng.random()<.47:
        for offset in (.032,.041):
            beam('brass',x,h+offset,z+.004,w*.841,.004,.003,0)
    band('middle')


def pile(x,y,z,n,seed):
    rng=Random(seed)
    for k in range(n):
        w=rng.uniform(.268,.397)
        d=rng.uniform(.182,.264)
        a=rng.uniform(-.17,.17)
        h=rng.uniform(.029,.068)
        cloth=('Display',rng.choice(CLOTH))
        for level in (.003,h-.003):
            beam(cloth,x,y+level,z,w,.006,d,.001,1,a)
        beam(PAPER,x,y+h*.5,z,w-.014,h-.011,d-.014,.003,1,a)
        beam(cloth,x-.5*(w-.004)*cos(a),y+h*.5,z+.5*(w-.004)*sin(a),.009,h,d,.002,1,a)
        y+=h


def books():
    # Mounted at the centre of a single bay. Three clear display openings have
    # their own forward lip and receive printed jackets from graphics.js.
    rng=Random(4117)
    counter(0,3.746,.861,'wine')
    for x in (-1.627,1.627):
        beam('walnut',x,1.827,-1.183,.084,1.969,.533)
        beam('brass',x,1.821,-.906,.023,1.943,.022,.003)
    for i in range(4):
        y=.939+.504*i
        beam('oak',0,y,-1.209,3.265,.057,.539)
        beam('brass',0,y-.009,-.931,3.212,.021,.017,.003)
        beam('strip',0,y-.031,-1.011,3.181,.012,.029,.002)
    for x in (-.543,.543):
        beam('bronze',x,1.817,-1.245,.043,1.861,.424)
    band('middle')
    for level in range(3):
        h=.968+.504*level
        for j in range(3):
            if level==1:
                # Separate, square-spined, silk-wrapped art folios, facing out.
                x=(j-1)*1.079
                beam('patina',x,h+.053,-1.156,.324,.103,.261)
                beam(PAPER,x,h+.202,-1.091,.268,.385,.07)
                beam('wine',x,h+.204,-1.049,.29,.406,.018)
                beam('brass',x,h+.018,-1.022,.324,.031,.038,.004)
                continue
            c=(j-1)*1.079
            x=c-.481
            if (j+level)%3==0:
                pile(x+.213,h,-1.213,5,level+17)
                x+=.437
            while x<c+.422:
                height=rng.uniform(.163,.393)
                shade=rng.choice(CLOTH)
                for k in range(rng.randint(1,4)):
                    w=rng.uniform(.028,.069)
                    if x+w>c+.461:
                        break
                    z=rng.uniform(-1.119,-1.044)
                    binding(rng,x+w*.5,h,z,w,height,shade)
                    x+=w+.002
                if x>c+.392:
                    break
            beam('patina',x+.017,h+.103,-1.186,.014,.206,.167,.002)
    band('base')


def reading_light(x,y,z):
    # Articulated library lamp with a flared linen diffuser and rolled rim.
    turn('bronze',x,y,z,[(0,.169),(.023,.176),(.037,.123),(.068,.077)],20)
    pipe('brass',[(x,y+.025,z),(x,y+.519,z),(x,y+.54,z+.021),
                  (x,y+.56,z+.064),(x,y+.561,z+.163)],.017,9)
    turn('brass',x,y+.537,z+.16,[(0,.038),(.031,.05),(.072,.033)],12)
    turn('lamp',x,y+.379,z+.16,[(0,.179),(.014,.19),(.158,.092)],20)
    for v,r in [(.383,.196),(.535,.101)]:
        turn('bronze',x,y+v,z+.16,[(0,r),(.012,r)],20)


def open_pages(x,h,z):
    # Bound landscape album with a shallow curved gutter. Two facing leaves
    # receive real paper edges, an illustrated block and indented copy.
    band('middle')
    for s in (-1,1):
        def point(t,v,lift=0):
            return (x+s*(.004+.338*t), h+.039+.049*sin(t*pi*.824)+v*.43+lift,z-v)
        for layer in range(5):
            y=-.012*(4-layer)
            mat='wine' if layer==0 else PAPER
            loft(mat,[[point(i/12,v,y+delta) for v,delta in
                        [(0,-.011),(.31,-.011),(.31,0),(0,0)]] for i in range(13)])
        band('near')
        def block(a,b,c,d,mat):
            n=9
            points=[point(a+(b-a)*i/n,v,.0026) for i in range(n+1) for v in (c,d)]
            faces=[(i,i+2,i+3,i+1) if s==1 else (i+1,i+3,i+2,i) for i in range(0,2*n,2)]
            mesh(mat,points,faces)
        block(.119,.846,.218,.276,('Display',CLOTH[2 if s<0 else 6]))
        for j in range(9):
            block(.139,.77+.057*sin(2*j),.046+.016*j,.05+.016*j,INK)
        band('middle')
    band('base')
