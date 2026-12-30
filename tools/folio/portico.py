"""Pedestrian side: west arcade, vestibule, bent corner vitrines and raised sign."""
from math import pi, tau, sin, cos
from random import Random
from profiles import band, mesh, pipe, loft, turn
from sections import PODIUM, Elevation


def inscription():
    """Cast FOLIO with bracketed serifs. Only the small tenant line is ink."""
    # Every letter has a physical side and stands 46 mm off the enamel panel.
    board = Elevation(0, 0, 0, 4.09)
    board.casing('gilt', 3.932, 4.981, 4.01, [
        (0, .326), (0, .374), (.018, .383), (.036, .376), (.036, .326)])
    board.rail('gilt', 0,4.255,.35,2.634,.017,.038,.003)
    board.casing('aged',3.944,4.238,2.98,[(0,.323),(0,.352),(.022,.352),(.022,.323)])
    def relief(x,shape):
        # Solid bronze returns support a recessed opal insert. Sides stay
        # dark enough to read the cast depth below the canopy.
        loft('gilt',[[(x+u,4.369+v,z) for u,v in shape] for z in (.38,.48)])
        loft('dial',[[(x+.966*u,4.627+.974*(v-.258),z)
                      for u,v in shape] for z in (.479,.488)])
    for index, x in enumerate((-1.371, -.712, .0, .631, 1.263)):
        if index in (1,4):
            # Both loops have open counters and independent returns.
            def oval(finish,section):
                loft(finish,[[(x+rx*cos(i*tau/32),4.627+ry*sin(i*tau/32),z)
                              for rx,ry,z in section] for i in range(32)],loop=True)
            oval('gilt',[(.247,.276,.38),(.247,.276,.472),(.241,.27,.48),
                         (.172,.234,.48),(.166,.228,.472),(.166,.228,.38)])
            oval('dial',[(.239,.268,.478),(.239,.268,.488),
                         (.174,.236,.488),(.174,.236,.478)])
            for side in (-1,1):
                board.rail('aged',x+side*.208,4.627,.361,.029,.044,.073)
            continue
        if index==0:
            outline=[(-.204,0),(.05,0),(.05,.025),(-.031,.049),(-.031,.243),
                     (.101,.243),(.123,.192),(.153,.192),(.153,.352),(.121,.352),
                     (.101,.293),(-.031,.293),(-.031,.469),(.167,.469),(.205,.38),
                     (.238,.38),(.226,.517),(-.204,.517),(-.204,.489),
                     (-.134,.468),(-.134,.051),(-.204,.026)]
        elif index==2:
            outline=[(-.213,0),(.223,0),(.244,.139),(.214,.139),(.154,.047),
                     (-.043,.047),(-.043,.467),(.031,.488),(.031,.517),
                     (-.213,.517),(-.213,.488),(-.143,.467),(-.143,.051),(-.213,.026)]
        else:
            outline=[(-.136,0),(.136,0),(.136,.028),(.049,.05),(.049,.467),
                     (.136,.489),(.136,.517),(-.136,.517),(-.136,.489),
                     (-.049,.467),(-.049,.05),(-.136,.028)]
        relief(x,outline)
        board.rail('aged', x if index==3 else x-.086,4.612,.355,.052,.127,.088)
        if index in (0,2):
            board.rail('aged',x-.086,4.778,.36,.036,.043,.076)


def arch(center, base, width, rise, depth, step, z, finish, count=22):
    loft(finish, [[(center+(.5*width+edge)*cos(a*pi/count),
                    base+(rise+edge)*sin(a*pi/count),z+d)
                   for edge,d in [(0,0),(step,0),(step,depth),(0,depth)]]
                  for a in range(count+1)])


def vestibule():
    # A sealed 3.5 m vestibule. No walkable interior and no indoor panorama.
    wall=Elevation(0, 0, 0, 3.84)
    wall.rail('lead',0,.22,-2.82,3.91,.153,3.93)
    for i in range(3):
        for j in range(5):
            wall.rail('ivory' if (i+j)%2 else 'sand',(i-1)*1.115,.304,-.998-.711*j,
                      1.109,.027,.705,.005)
    wall.rail('cedar',0,3.384,-2.63,3.89,.181,4.23)
    for sx in (-1,1):
        # Panelled returns and set-in base rail. The arched light is at the
        # far end of the vestibule, not on the moving entrance leaves.
        jamb=Elevation(sx*1.669,-2.016,-sx*pi/2,2.14)
        jamb.rail('cedar',0,.697,.02,2.193,.774,.095)
        jamb.rail('aged',0,1.092,.078,2.189,.064,.118,.008)
        jamb.rail('gilt',0,1.105,.137,2.199,.024,.016)
        for idx in range(2):
            x=(-.5+idx)*.958
            jamb.casing('aged',1.306,2.917,.703,[(0,.003),(0,.062),(.054,.062),(.054,.003)],x)
            jamb.rail('cedar',x,2.106,.006,.606,1.524,.064)
            jamb.casing('gilt',1.39,2.831,.549,[(0,.023),(0,.052),(.013,.052),(.013,.023)],x)
            jamb.casing('aged',.424,.982,.702,[(0,.049),(0,.091),(.038,.096),(.038,.049)],x)
        wall.rail('teak',sx*1.777,1.901,-2.860,.163,3.21,3.81)
        wall.rail('gilt',sx*1.691,.552,-2.84,.061,.034,3.83)
        for j in range(4):
            z=-.916-.958*j
            wall.rail('aged',sx*1.614,1.774,z,.152,2.98,.126,.015)
            wall.rail('grazing',sx*1.533,1.912,z,.035,2.43,.047)
        wall.rail('cedar',sx*1.482,1.872,-3.63,.473,3.13,1.17)
        wall.rail('aged',sx*1.238,1.287,-3.09,.115,2.015,.162,.014)
        wall.rail('tungsten',sx*1.169,1.43,-3.054,.035,1.717,.053)
        wall.rail('ivory',sx*1.446,.467,-3.065,.513,.272,.268,.011)
    # The upper and lower lights are distinct from both sets of glass.
    wall.rail(('Lining',(.312,.117,.049)),0,1.88,-4.653,3.899,3.221,.132)
    for i in range(-6,7):
        width=.031 if i else .071
        wall.rail('cedar',i*.245,1.852,-4.49,width,3.3,.217)
    wall.rail('insulated',0,1.763,-3.208,2.43,2.891,.024)
    wall.rail('aged',0,1.364,-3.152,.064,2.154,.11)
    wall.rail('gilt',0,2.324,-3.122,2.49,.083,.181,.011)
    wall.rail('teak',0,.542,-3.171,2.46,.446,.092)
    arch(0,2.308,2.292,.713,.301,.124,-3.306,'teak')
    arch(0,2.308,2.301,.719,.042,.041,-3.013,'gilt')
    arch(0,2.308,2.198,.665,.054,.028,-3.169,'grazing')
    band('middle')
    for n in range(1,8):
        a=n*pi/8
        pipe('aged',[(0,2.31,-3.146),(1.148*cos(a),2.317+.712*sin(a),-3.146)],.016,6)
    for side in [-1,1]:
        wall.rail('gilt',side*.144,1.358,-3.044,.033,.814,.07,.006)
        for h in (.99,1.726):
            wall.rail('aged',side*.144,h,-3.134,.042,.042,.178,.007)
    for i in range(5):
        z=-.668-.562*i
        wall.rail('aged',0,3.277,z,3.493,.088,.122,.009)
        if i in [1,3]:
            wall.rail('grazing',0,3.224,z,3.076,.026,.052)
    turn('aged',0,3.274,-1.834,[(-.263,.012),(-.04,.012),(-.023,.078),(0,.078)],12)
    turn('dial',0,2.869,-1.834,[(-.103,.118),(-.032,.258),(.066,.273),(.159,.121)],24)
    turn('aged',0,2.869,-1.834,[(-.048,.267),(-.014,.269)],24)
    band('near')
    # A real ribbed rainhood liner and hinge shoes directly above the visitor.
    for j in range(6):
        for k in (-1,0,1):
            u=(j-2.5)*.895+k*.191
            loft('gilt' if k==0 else 'aged',
                 [[(x,y,z) for y,z in [(3.475,.013),(3.323,1.944),
                                        (3.389,1.944),(3.536,.013)]]
                  for x in [u-.019,u+.019]])
    for sign in (-1,1):
        for y in (1.15,2.72):
            wall.rail('aged',sign*1.103,y,-.411,.123,.138,.079,.008)
    band('base')


BOOKS=[(.266,.079,.053),(.024,.065,.094),(.583,.413,.303),
       (.067,.062,.091),(.315,.137,.079),(.841,.635,.431),(.115,.021,.031),
       (.107,.184,.151),(.255,.279,.235),(.193,.328,.387)]
PAPER=('Lining',(.416,.318,.223))


def volume(rng, face, x, foot, z, width, h, tint):
    """One folded cloth spine, using the existing foil atlas for type only."""
    r=width*.5
    length=rng.uniform(.188,.254)
    section=[(-1,-length),(-1,-.013),(-.74,-.003),(.05,.002),
             (.74,-.003),(1,-.013),(1,-length)]
    n=len(section)
    edition=rng.randrange(16)
    points,uv,colours=[],[],[]
    for y in [0,h]:
        for i,(t,v) in enumerate(section):
            shade=(.6 if not y else 1)*[.36,.48,.85,.97,.93,.46,.36][i]
            colours.append(tuple(c*shade for c in tint))
            points.append(face.xyz(x+t*r,foot+y,z+v))
            # Unwrap both sides and caps into the unprinted atlas gutter.
            # Neither the top faces nor the long edges collapse to a UV line.
            u=[-.497,-.477,-.353,.024,.353,.477,.497][i]
            inset=[.004,.025,.031,.036,.031,.025,.004][i]
            uv.append(((edition%8+.5+u)/8,(1-edition//8+(1-inset if y else inset))/2))
    polygons=[(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)]
    polygons.extend([tuple(reversed(range(n))),tuple(range(n,2*n))])
    mesh(('Binding',colours),points,polygons,uv)


def stack(rng,face,x,foot,z,n,scale=1):
    for j in range(n):
        w=rng.uniform(.279,.409)*scale
        h=rng.uniform(.038,.073)*scale
        u=x+rng.uniform(-.021,.021)
        mat=('Millwork',rng.choice(BOOKS))
        face.rail(mat,u,foot+h/2,z,w,h,.275)
        face.rail(PAPER,u,foot+h/2,z+.104,w-.016,h-.013,.074)
        foot+=h


def window_back():
    rng=Random(1943)
    # The rear books have their own bindings. Leave real space behind the
    # freestanding display case rather than spanning the openings with an image.
    for side in [-1,1]:
        c=side*4.5175
        face=Elevation(c,0,0,4.54)
        face.rail('cedar',0,2.574,-2.287,4.979,4.829,.185)
        for i in range(5):
            x=(i-2)*1.051
            face.rail('teak',x,2.561,-2.102,.083,4.395,.322,.008)
            face.rail('aged',x,2.778,-1.918,.024,3.562,.053)
        for j in range(4):
            y=1.452+j*.679
            face.rail('cedar',0,y,-2.021,4.37,.073,.41,.007)
            face.rail('gilt',0,y-.018,-1.81,4.303,.014,.023)
            face.rail('grazing',0,y+.629,-1.884,4.091,.023,.048)
            band('middle')
            for k in range(4):
                u=(k-1.5)*1.051
                if (j+k*side)%5==0:
                    stack(rng,face,u-.163,y+.037,-2.037,4+j%2)
                    x=u+.076
                else:
                    x=u-.45
                stop=u+rng.uniform(.193,.438)
                while x<stop-.027:
                    shade=rng.choice(BOOKS)
                    h=rng.uniform(.207,.431)
                    for n in range(rng.randint(1,4)):
                        w=min(u+.466-x,rng.uniform(.033,.086))
                        volume(rng,face,x+w*.5,y+.036,rng.uniform(-1.91,-1.843),
                               w,h+rng.uniform(-.007,.007),shade)
                        x+=w+.004
                face.rail('aged',min(x+.009,u+.467),y+.13,-2.018,.014,.194,.196)
            band('base')
        face.rail('aged',0,4.456,-1.997,4.461,.553,.395,.026)
        for s in (-1,1):
            face.rail('teak',s*2.186,2.611,-2.076,.153,4.643,.407,.012)


def vitrine(face, number, width, arc):
    """Freestanding slender vitrines; no panoramic lining or image of a room."""
    rng=Random(734+number)
    w=face.width
    # Reverse the flutes across adjacent bays and stagger the exposed exhibits.
    if number%3:
        for j in range(7):
            x=(j-3)*width*.127
            face.stile('cedar',x,1.018,4.826,[(-.044,-1.857),(.027,-1.857),
                                               (.008,-1.627),(-.067,-1.643)])
        stack(rng,face,w*.134,1.039,-1.024,3+number%3,.95)
        u=-w*.13
        if number%2:
            # Tall standing volume held by a recessed brass book stand.
            face.rail('aged',u,1.159,-1.012,.181,.246,.257,.015)
            face.rail('cedar',u,1.499,-1.034,.429,.591,.157,.016)
            face.casing('gilt',1.238,1.763,.386,
                        [(0,-.961),(0,-.935),(.013,-.935),(.013,-.961)],u)
            for k in range(3):
                face.rail('gilt',u,1.662-k*.045,-.95,.246-.055*k,.017,.022)
            face.rail('aged',u,1.219,-.929,.486,.049,.163,.008)
        else:
            # Turned glaze on a circular foot, with a separate gilt lip.
            x,y,z=face.xyz(u,1.038,-1)
            turn('reed',x,y,z,[(0,.126),(.052,.104),(.151,.186),(.319,.168),
                               (.451,.084),(.542,.079),(.566,.103)],14)
            turn('gilt',x,y,z,[(.538,.094),(.554,.113),(.569,.113)],14)
    else:
        face.casing('aged',1.072,3.853,width*.737,
                    [(0,-1.825),(.031,-1.661),(.091,-1.661),(.091,-1.825)])
        for j in range(2):
            hi=1.634+j*.607
            face.rail('teak',0,hi,-1.472,width*.8,.059,.518)
            face.rail('grazing',0,hi-.026,-1.231,width*.62,.031,.032)
            vol=BOOKS[(j+number)%len(BOOKS)]
            for k in range(5 if arc else 8):
                u=-width*.282+.079*k
                volume(rng,face,u,hi+.03,-1.298,.074,.322-.056*j,vol)
            stack(rng,face,.16*width,hi+.03,-1.416,2+j,.87)
        face.rail('tungsten',0,3.716,-1.552,.653,.046,.218)
    if not arc:
        # A thin bent brass return above the bay and suspended opal bowl.
        loft('aged',[[face.xyz((width*.356+r)*cos(k*pi/14),
                                 2.437+(.996+r)*sin(k*pi/14),v)
                        for r,v in [(0,-1.433),(.053,-1.433),(.053,-1.348),(0,-1.348)]]
                       for k in range(15)])
        for sign in (-1,1):
            post=sign*(width*.356+.026)
            face.rail('aged',post,1.728,-1.389,.055,1.431,.087)
            face.rail('gilt',post,1.073,-1.349,.111,.082,.161,.013)
        x,y,z=face.xyz(0,3.07,-1.061)
        face.rail('aged',0,4.041,-1.061,.027,1.948,.027)
        turn('aged',x,y,z,[(-.098,.279),(-.033,.251),(.054,.130),(.091,.049)],14)
        turn('dial',x,y,z,[(-.176,.09),(-.152,.205),(-.098,.26)],14)


def returns():
    # The previous end walls used one panorama wrapped round a cylinder.
    # Each bent glass panel now has its own rails, rebate, head and display.
    PODIUM.slab('lead',.143,.126,-.209,.016)
    for number, kind, i, face in PODIUM.chords(9,4):
        if kind=='front':
            continue
        w=face.width
        arc=kind=='curve'
        face.rail('sand',-w/2,2.848,-.091,.344,5.016,.504,.023)
        face.rail('aged',-w/2,2.876,.177,.173,4.971,.081,.012)
        face.rail('insulated',0,2.312,-.298,w-.215,3.453,.022)
        face.rail('insulated',0,4.499,-.362,w-.215,.864,.022)
        face.casing('mullion',.521,4.996,w-.102,
                    [(0,-.405),(0,-.069),(.092,-.069),(.092,-.405)])
        face.sill('lead',w+.043,[(.253,.012),(.511,.012),(.588,-.044),
                                (.588,-1.886),(.253,-1.886)])
        face.rail('aged',0,4.008,-.181,w,.131,.256,.011)
        face.rail('teak',0,5.172,-.644,w+.014,.429,1.416)
        face.rail('aged',0,4.919,-.944,w*.903,.123,.309)
        face.rail('grazing',0,4.852,-.942,w*.834,.032,.153)
        width=w*(.801 if arc else 1.06)
        face.rail(('Lining',[(.086,.053,.042),(.462,.283,.147),(.229,.117,.069)][number%3]),
                  0,2.496,-1.877,width,4.796,.102)
        face.rail('cedar',0,.758,-1.007,w*.758,.415,.643)
        face.rail('ivory',0,.987,-1.007,w*.791,.103,.711)
        if not arc:
            face.rail('teak',w/2,2.647,-1.118,.135,4.671,1.426)
        band('middle')
        face.rail('gilt',0,3.99,-.049,w,.033,.061,.004)
        face.rail('gilt',0,.583,.014,w-.026,.072,.081)
        face.rail('grazing',-w/2,2.867,.218,.038,4.157,.042)
        if (number % 3 == 1 or not arc):
            face.rail('aged',w*.067,2.281,-.178,.079,3.414,.235,.004)
        vitrine(face,number,width,arc)
        band('base')


def street_level():
    returns()
    inscription()
    vestibule()
    window_back()
