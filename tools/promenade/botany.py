"""A compact vase-form street zelkova. Shared geometry for the two existing basins."""
import random
from math import sin, cos, pi, tau
from mathutils import Vector
from profiles import mesh, pipe, band, loft


def zelkova():
    rng=random.Random(16219)
    up=Vector((0,1,0))
    def lateral(a):
        return Vector((cos(a),0,sin(a)))

    def bezier(a,b,c,d,n):
        return [a*(1-t)**3+b*(3*t*(1-t)**2)+c*(3*t*t*(1-t))+d*t**3
                for t in [i/n for i in range(n+1)]]

    def bough(start,tip,delta,base,end,n=6,k=8):
        length=tip-start
        curve=bezier(start,start+.33*length+delta,tip-.25*length-delta*.53,tip,n)
        radii=[base*(1-t)**.87+end*t for t in [i/n for i in range(n+1)]]
        pipe('bark',curve,radii,k)
        return curve

    def blade(stem,axis,across,r,light):
        # Broad serrated point, creased midrib, unequal shoulders.
        u=axis*r
        v=across*(.24*r)
        lower=stem+u*.47
        mid=lower+up*.014
        points=[stem,lower-v,mid,lower+v,stem+u-up*.013,stem+u*.72-v*.68,stem+u*.72+v*.68]
        tint=(.058*light,.126*light,.028*light)
        mesh(('Leaf',tint),points,[(0,1,2),(2,3,0),(1,5,4,2),(2,4,6,3)])

    def spray(start,angle,pitch,w,k):
        axis=lateral(angle)*cos(pitch)+up*sin(pitch)
        side=lateral(angle+pi/2)
        # A bent 3 x 3 cutout with positive depth and alpha-tested gaps.
        verts=[]
        for j in range(3):
            for i in range(3):
                u=(i-1)*.5
                t=j*.5
                verts.append(start + side*(u*w)+axis*((t-.071)*w)+up*(.168*w*(1-3*u*u)*sin(pi*t)))
        factor=(.28+.38*k)*rng.uniform(.67,1.23)
        tint=(.916*factor,1.04*factor,.731*factor)
        mesh(('Twig',tint),verts,[(i,i+1,i+4,i+3) for i in (0,1,3,4)])

    rings=[]
    for j in range(15):
        t=j/14
        y=.491+1.819*t
        ring=[]
        center=Vector((.104*sin(t*4.1),y,.087*t+.055*sin(t*5.7)))
        for i in range(21):
            a=tau*i/21
            flare=(1-t)**13*(.174+.089*sin(a*6))
            r=.174-.055*t+.049*t**8+flare+.009*sin(a*3+t*5)+.008*sin(a*5+t)
            ring.append(center+lateral(a+.132*sin(t*5))*r)
        rings.append(ring)
    loft('bark',rings)
    for i in range(6):
        a=tau*i/6
        pipe('bark',[lateral(a)*r+up*h for r,h in [(.085,.949),(.157,.683),(.34,.545),(.497,.498)]],
             [.072,.087,.056,.017],9)
    # Each of the leaders grows into an asymmetric crown. The top stays porous.
    for i in range(7):
        phase=i*2.399+.25*rng.random()
        dz=lateral(phase)
        perp=lateral(phase+pi/2)
        rise=.37 if i==6 else rng.uniform(.936,1.716)
        start=center-up*rng.uniform(.04,.324)
        tip=start+dz*rise+up*((3.844 if i==6 else 3.12)-rise*.25+rng.uniform(-.31,.406))
        stem=bough(start,tip,-dz*.166+perp*.219+up*.14,.101 if i==6 else .081,.014,10,11)
        for j in range(6):
            a=phase+(-1)**j*(.57+rng.random())
            root=stem[j+3]
            r=rng.uniform(.518,1.014)
            elbow=lateral(a)
            to=root+elbow*r+up*rng.uniform(.52,1.022)
            cane=bough(root,to,up*.126+perp*.163,.035-.0026*j,.009,5,7)
            for k in range(5):
                a2=a+k*2.396+rng.uniform(-.26,.35)
                b=cane[min(4,k+1)]
                e=b+lateral(a2)*rng.uniform(.246,.503)+up*rng.uniform(.062,.482)
                band('middle')
                bough(b,e,perp*.067,.012,.003,3,5)
                band('base')
                for n in range(2):
                    spray(e.lerp(b,.269),a2+n*1.498,rng.uniform(.336,1.36),
                          rng.uniform(.762,1.187),min(1,(e.y-2.3)*.29))
                # Keep the lower and outer branch tips legible at arm's length.
                band('near')
                for n in range(2):
                    az=a2+(.72 if n else -.61)
                    p=e+lateral(az)*.361+up*(.052+.221*n)
                    pipe('bark',[e,p],[.005,.002],4)
                    for l in range(6):
                        side=1 if l%2 else -1
                        u=az+side*(.78+rng.uniform(-.23,.48))
                        v=(lateral(u)+up*rng.uniform(-.24,.95)).normalized()
                        blade(e.lerp(p,.17+l*.166),v,lateral(u+pi/2),rng.uniform(.083,.16),
                              rng.uniform(.57,1.29))
                band('base')
