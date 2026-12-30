"""Copings, plant grilles, roof lantern and braced gallery display."""
from math import cos, sin, pi, tau
from profiles import band, beam, ledge, turn, pipe, loft
from sections import LANTERN, LEVELS, Elevation


def plant(x,z):
    # Separate plinth, support rails and four vibration isolation feet.
    ledge('lead',x,20.956,z,2.96,.146,4.94,.188,.019,2)
    for sign in (-1,1):
        beam('zinc',x+sign*.96,21.114,z,.198,.19,4.23,.015)
        for end in (-1,1):
            beam('lead',x+sign*.96,21.223,z+end*1.751,.244,.126,.262,.017)
    ledge('cast',x,21.687,z,2.21,.973,3.911,.082,.013,2)
    ledge('zinc',x,22.146,z,2.283,.122,3.974,.116,.017,2)
    band('middle')
    for s in (-1,1):
        f=Elevation(x+s*1.103,z,s*pi/2,3.648)
        f.rail('lead',0,21.672,0,3.684,.743,.032)
        for j in range(6):
            h=21.369+.109*j
            f.sill('zinc',3.641,[(h,.015),(h+.065,.107),(h+.084,.098),(h+.025,.008)])
        for side in (-1,1):
            f.rail('nickel3',1.804*side,21.67,.108,.071,.809,.028)
    for sign in (-1,1):
        dz=z+sign*.903
        turn('lead',x,22.198,dz,[(0,.756),(.026,.76)],32)
        turn('zinc',x,22.228,dz,[(-.016,.121),(.067,.099)],12)
        band('near')
        # Blades only visible from the maintenance side. Stationary in the city.
        for i in range(7):
            a=i*tau/7
            loft('zinc',[[(x+r*cos(a+phi),22.247+dy,dz+r*sin(a+phi))
                          for phi,dy in [(v,0),(v+.325,.031),(v+.325,.049),(v,.018)]]
                         for r,v in [(.08,.02),(.42,.138),(.657,.316)]])
        loft('zinc',[[(x+r*cos(i*tau/28),22.201+dy,dz+r*sin(i*tau/28))
                      for dy,r in [(0,.778),(.135,.778),(.135,.735),(0,.735)]]
                     for i in range(28)],loop=True)
        for r in [.339,.542,.748]:
            pipe('nickel3',[(x+r*cos(i*tau/28),22.337,dz+r*sin(i*tau/28))
                             for i in range(28)],.013,4,True)
        for i in range(3):
            a=i*pi/3
            beam('zinc',x,22.325,dz,1.51,.024,.028,0,1,a)
        band('middle')
    band('base')


def crown():
    plate=LEVELS[-1]
    plate.slab('cast',20.321,.56,1.016,.038)
    plate.moulding('lead',[(20.878,.103),(20.878,.45),(21.429,.45),(21.429,.103)])
    plate.moulding('aged',[(21.415,.058),(21.415,.502),(21.45,.552),
                           (21.514,.517),(21.523,.058)])
    plate.moulding('grazing',[(20.63,1.016),(20.63,1.042),
                              (20.691,1.042),(20.691,1.016)])
    # The retained landscape planters sit at local z -5.08 and -18.92.
    plant(-15.202,-12.28)
    plant(12.527,-12.28)
    for j in range(-5,6):
        beam('zinc',-1+1.996*j,20.89,-12.303,.055,.021,16.71,0)
    LANTERN.slab('aged',24.355,.411,.571,.036)
    LANTERN.moulding('grazing',[(24.582,.57),(24.582,.587),
                                 (24.66,.587),(24.66,.57)])
    LANTERN.moulding('zinc',[(24.755,.116),(24.755,.322),
                              (24.966,.322),(24.966,.116)])
    # The folded standing-seam ridge matches the original height and span.
    ledge('lead',-1,24.912,-12,16.203,.314,6.015,.319,.018,3)
    for side in [-1,1]:
        def skin(material,a,b,v):
            loft(material,[[(x,25.058+h,-12+side*z) for h,z in
                           [(v-.038,0),(v+.65,0),(v-.017,2.867),(v-.107,2.867)]]
                           for x in (a,b)])
        skin('rooflight',-8.779,6.779,0)
        beam('zinc',-1,25.074,-12+side*2.865,15.752,.137,.147)
        for i in range(15):
            x=-8.799+i*15.598/14
            skin('aged' if i%4 else 'nickel3', x-.037, x+.037,.069)
        band('middle')
        for j in range(4):
            v=(j+.436)*.76
            beam('zinc',-1,25.723-.232*v,-12+side*v,15.661,.046,.058,0)
        band('base')
    beam('aged',-1,25.793,-12,15.879,.173,.208,.021)


def exhibition():
    # A deep cased exhibition print, NOT the wall. The original artwork and
    # tenant text are still applied by the runtime to the two recessed faces.
    front=Elevation(0,0,0,6.411)
    front.rail('cast',0,13.235,-2.366,6.713,14.291,4.287,.033)
    for y in (6.931,19.897):
        for n in range(4):
            h=y+(n-1.5)*.125
            front.sill('aged',6.291,[(h,-.274),(h,.129),(h+.076,.129),(h+.083,-.274)])
    front.rail('lead',0,13.28,-1.626,5.916,11.016,5.19,.026)
    front.sill('sand',6.431,[(7.174,-.489),(7.174,.334),(7.385,1.162),
                              (7.498,1.204),(7.498,-.489)])
    for k in (-1,0,1):
        front.sill('aged',.232,[(6.498,-.346),(6.498,.052),(7.401,1.086),
                                 (7.452,-.346)],k*2.523)
    front.casing('ivory',7.447,19.203,6.292,
                 [(0,-1.747),(0,1.012),(.063,1.177),(.234,1.177),
                  (.294,1.102),(.294,-1.747)])
    front.casing('aged',7.688,18.877,5.826,[(0,.862),(0,1.191),
                 (.056,1.234),(.092,1.221),(.218,1.033),(.218,.862)])
    front.casing('grazing',7.816,18.746,5.549,
                 [(0,1.111),(0,1.146),(.027,1.146),(.027,1.111)])
    front.sill('aged',6.636,[(19.171,-.268),(19.171,1.58),(19.232,1.676),
                              (19.333,1.676),(19.413,-.268)])
    for i in range(5):
        front.rail('aged',(i-2)*1.161,19.191,1.395,.669,.112,.197)
        front.rail('grazing',(i-2)*1.161,19.136,1.395,.531,.047,.117)
    for sign in (-1,1):
        front.rail('sand',sign*3.394,13.224,-1.886,.563,13.779,5.199,.074)
        band('middle')
        for j in range(4):
            front.rail('gilt',sign*(3.228+.115*j),13.245,.825,.043,
                       13.344-abs(j-1)*.233,.372,.009)
        band('base')
    # End marquee: the old front sheet now sits inside a rebated fascia.
    south=Elevation(17.338,-12,pi*.5,12.6)
    south.rail('zinc',0,18.1,-.83,12.282,4.463,1.633,.036)
    for side in (-1,1):
        south.stile('sand',5.974*side,15.83,20.333,[
            (-.148,-2.81),(-.148,.061),(.092,.061),(.148,-.026),(.148,-2.81)])
        for j in range(4):
            south.rail('aged',6.163*side,18.087,-.245-j*.323,
                       .083,4.312,.098,.015)
    south.sill('sand',12.427,[(15.778,-2.14),(15.778,.048),(15.826,.238),
                              (15.909,.238),(15.909,-2.14)])
    south.casing('aged',15.905,20.295,12.122,
                 [(0,-.311),(0,.164),(.049,.217),(.087,.217),(.138,-.047),(.138,-.311)])
    south.rail('grazing',0,15.894,.018,11.931,.042,.094)
