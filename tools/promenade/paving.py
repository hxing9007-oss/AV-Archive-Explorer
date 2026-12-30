"""Honed paving modules. Local X crosses the pavement. Z follows the kerb."""
from math import sin, cos, tau
from random import Random
from profiles import band, beam, loft, ledge, turn, pipe


def flagstone(x,z,w,d,tint,top=.167,cut=.004):
    # The stone has a 4 mm bevel on each edge. Four corners per ring are enough
    # for the flush work. The exposed kerb has a separate, fully rounded profile.
    loft(('Pavior',tint),[[(x+a*(w/2-e),y,z+b*(d/2-e))
                         for a,b in [(1,1),(-1,1),(-1,-1),(1,-1)]]
                         for y,e in [(.141,0),(top-cut,0),(top,cut)]])


def course(x,w,length,seed,rows):
    rnd=Random(seed)
    step=length/rows
    for j in range(rows+1):
        length_m=step*.5 if seed%2 and j in (0,rows) else step
        if j==rows and length_m==step:
            break
        z=-length/2+step*(j if seed%2 else j+.5)
        if length_m!=step:
            z+=length_m*(.5 if j==0 else -.5)
        c=rnd.uniform(.588,.768)
        flagstone(x,z,w-.006,length_m-.006,(c*1.08,c*1.012,c*.955))


def cafe_walk():
    """Centreline X=0 on the existing east kerb. Length is exactly 24 kerbstones."""
    # Underlay, deep shadow joint, dark transverse strips and two bronze reveals.
    length=1.29*24
    band('middle')
    beam('graphite',2.58,.146,0,5.16,.012,length,0)
    for x in (.801,3.831):
        beam('brass',x,.161,0,.016,.012,length,.002)
    band('base')
    for i in range(24):
        z=-length/2+1.29*(i+.5)
        c=.473+.087*sin(i*8)
        ledge(('Pavior',(c,c*1.04,c*1.13)),0,.202,z,.229,.131,1.282,.027,.012,2)
    # Kerb-side facing course. The lower granite gutters follow the existing asphalt.
    band('middle')
    for j in range(48):
        z=(j-23.5)*.645
        flagstone(.234,z,.224,.638,(.228,.252,.285))
        flagstone(.576,z,.441,.638,(.499,.484,.419))
        flagstone(3.757,z,.121,.638,(.171,.182,.206))
    for i in range(5):
        course(.812+(i+.5)*.575,.575,length,i+10,30)
    for i in range(2):
        course(3.841+(i+.5)*.638,.638,length,i+3,27)
    # Three inspection grates, framed in cast iron, with slotted ribs.
    for center in (14.51,23.22,31.93):
        z=center-24.055
        ledge('gasket',-.242,.185,z,.25,.01,.695,.031,.002,2)
        for s in (-1,1):
            beam('patina',-.242+s*.112,.197,z,.026,.021,.674,.004)
            beam('patina',-.242,.197,z+s*.321,.221,.021,.039,.004)
        band('near')
        for j in range(-7,8):
            beam('bronze',-.242,.197,z+.041*j,.205,.027,.019,.003)
        for s in (-1,1):
            for k in (-1,1):
                turn('nickel',-.242+s*.086,.207,z+k*.322,[(0,.008),(.003,.008)],6)
        band('middle')
    band('base')


def library_walk():
    """A narrow inset at the existing tangent to the circular road, outside radius 24."""
    length=28.8
    band('middle')
    beam('graphite',2,.146,0,4,.012,length,0)
    for j in range(36):
        flagstone(.113,(j-17.5)*.8,.209,.793,(.219,.265,.264))
    for k in range(6):
        course(.229+(k+.5)*.63,.63,length,k+6,30)
    for x in (.222,3.381):
        beam('brass',x,.168,0,.016,.006,length,.001)
    for j in (2,3,4):
        x,z=1+sin(j),-17+6.5*j
        turn('patina',x,.166,z,[(0,.718),(.011,.718)],48)
        turn('mulch',x,.174,z,[(0,.37),(.006,.37)],28)
        for s in (-1,1):
            turn('bronze',x+s*.536,.172,z,[(0,.102),(.032,.106),(.044,.083)],16)
            turn('lamp',x+s*.536,.215,z,[(0,.069),(.004,.067)],16)
        band('near')
        for i in range(32):
            a=i*tau/32
            beam('bronze',x+.545*cos(a),.185,z+.545*sin(a),.343,.015,.032,.003,1,-a)
        for r in (.373,.462,.59,.713):
            pipe('bronze' if r<.7 else 'brass',
                 [(x+r*cos(i*tau/48),.189,z+r*sin(i*tau/48)) for i in range(48)],.009,4,True)
        band('middle')
    band('base')
