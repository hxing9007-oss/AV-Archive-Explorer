"""Recessed casements, stepped floor plates, crown and stone blades."""
from math import pi, cos
from profiles import band, loft, ledge, turn
from sections import Elevation, LEVELS, LANTERN, PODIUM

WARMTH = [
    (.011, .023, .055), (.023, .037, .068), (.073, .092, .134),
    (.153, .081, .062), (.52, .283, .124), (.947, .647, .337),
    (.16, .101, .092), (.804, .463, .212)
]


def upper_return(face,y,number,level,light,pattern):
    """Short reveal behind the corner glass, terminating within the window bay."""
    w=face.width
    # A cut curtain follows the head track, with a real return to the liner.
    # The corner panel is narrower on its inside radius than the outer chord.
    span=w*.643
    if pattern%4 in (0,1):
        for j in range(2):
            u=(.17-.34*j)*w
            fold=[(u+span*(i/12-.253),-.932+.052*cos(i*pi)+.0014*(i-3)**2)
                  for i in range(7)]
            fold.extend([(fold[-1][0],-1.067),(fold[0][0],-1.067)])
            shade=WARMTH[light]
            cloth=tuple(.054+c*.86 for c in shade)
            face.stile(('Lining',cloth),0,y+.811,y+3.28,fold)
    elif light>=3 and pattern%4==2 and level<4:
        # The bracket, downrod and stepped brass cap sit in front of the lining.
        height=y+2.261+.169*(number%3)
        face.rail('aged',0,(height+y+3.32)/2,-.738,.023,y+3.32-height,.023)
        x,h,z=face.xyz(0,height,-.738)
        turn('aged',x,h,z,[(0,.143),(.029,.143),(.086,.047)],10)
        turn('tungsten',x,h,z,[(-.205,.053),(-.115,.139),(.001,.138)],10)
    # An inner handrail with stanchions, recessed from the continuous IGU.
    if level in (0,2):
        face.rail('aged',0,y+1.434,-.59,w*.885,.046,.056)
        for s in (-1,1):
            face.rail('mullion',s*w*.356,y+.951,-.59,.032,.969,.038)


def window(face, y, level, number, curve, kind):
    w = face.width
    # Distinct mullion, drip, clear opening, gasket and glass depths.
    pattern = (number*23 + level*13 + number//3*7 + level*number) % 31
    light = ((number//2)*13+level*5+number//7) % 8
    if level == 0 and light < 2 and number % 4:
        light += 4
    if curve and level in (1,2) and number%5 == 2:
        light=7
    if level == 4:
        light = [2, 5, 5, 4, 6, 1, 3][number % 7]
    a = .048 if curve else .089
    left = w/2
    foot, head = y+.81, y+3.30
    # Chords are mitred at each outward corner. The spandrel and back of each
    # bay are closed separately; no continuous glass shell above this sill.
    band('base')
    face.rail(('Lining', WARMTH[light]), 0, y+2.01, -1.255,
              w*(.83 if curve else 1.017), 2.82, .106)
    face.rail('insulated', 0, (foot+head)/2, -.328, w-2*a, head-foot, .032)
    face.sill('sand' if level < 4 else 'aged', w+.021, [
        (y+.475, -.462), (y+.475, .042), (foot-.062, .042),
        (foot, -.009), (foot, -.462)])
    face.stile('mullion', -left, y+.501, y+3.39,
               [(-a,-.451), (-a,.044), (a,.044), (a,-.451)])
    # Mitred bronze casing with a recessed retainer and a 32 mm glazed unit.
    # The through-opening stays open even with the glass removed.
    band('middle')
    face.casing('aged', foot-.023, head+.024, w-2*a+.028,
                [(0,-.387), (0,-.108), (.032,-.092), (.079,-.092),
                 (.079,-.291), (.103,-.291), (.103,-.387)])
    face.sill('gilt', w-.026, [(foot-.036,-.026), (foot-.041,.173),
                               (foot+.007,.192), (foot+.034,.144), (foot+.049,-.233),
                               (foot-.011,-.233)])
    # Transoms vary in height and split position rather than stamping the same
    # rectangular mullion grid on all four storeys.
    transom = y + (2.727 if level in (0, 2) else 2.897)
    if level != 4 and pattern % 6:
        face.rail('mullion', 0, transom, -.237, w-2*a, .074, .174)
    if not curve and (w > 2.36 or (w > 1.72 and pattern % 3 == 0)):
        u = [0, .138, -.147, .058][pattern % 4]*w
        face.rail('aged', u, y+2.044, -.235, .072, 2.496, .174)
    if not curve and kind!='front' and pattern % 4 == 0 and level < 4:
        for j in range(4):
            v = (j-1.5)*.072
            face.stile('aged', -left+v, foot-.144, head+.011,
                       [(-.034,.025), (.017,.014), (.047,.228), (-.013,.187)])
    elif not curve and kind!='front':
        face.rail('ivory' if level < 4 else 'zinc', -left, y+1.915, .097,
                  .213, 2.853, .224)
    # Physical reveals, fabric returns, soffit channels and the occasional blind.
    # Outside a bay the rest of the building is closed by the floor and core.
    if not curve:
        face.rail('reveal', -left, y+1.969, -.839, .081, 2.792, .858)
    if light in (4, 5, 7) or (not curve and pattern % 5 == 0):
        # A recessed aperture under an attached pelmet. Offset to the glass
        # side of the curtain track so the folded fabric never cuts the lamp.
        face.rail('mullion',0,head-.048,-.617,w*.844,.173,.227)
        face.rail('grazing',0,head-.139,-.636,w*.742,.017,.091)
    if curve:
        upper_return(face,y,number,level,light,pattern)
    elif pattern % 5 in (0, 2, 4):
        length = (.26+.082*(pattern % 4))*w
        sign = 1 if pattern % 2 else -1
        folds = [face.xyz(sign*(w*.456-length*i/10), h,
                          -.842+.052*cos(i*pi)+.0012*(i-5)**2) for h in (foot+.083,head)
                 for i in range(11)]
        edge = [face.xyz(sign*(w*.456-length*i/10), h, -.923)
                for h in (foot+.083,head) for i in (10,0)]
        cloth = (min(.91,WARMTH[light][0]*1.12+.086),
                 WARMTH[light][1]*.84+.05, WARMTH[light][2]*.69+.03)
        loft(('Lining',cloth), [folds[:11]+edge[:2], folds[11:]+edge[2:]])
    elif pattern % 5 == 3:
        drop = .39 + .142*(pattern % 8)
        face.rail(('Lining',(.175,.148,.116)), 0, head-drop/2, -.846,
                  w-.177, drop, .027)
        face.rail('mullion', 0, head-drop, -.846, w-.187, .042, .046)
    band('near')
    if not curve and kind == 'front':
        # Inset gasket at the insulated unit. The dark lip is outside the
        # reflector and the horizontal capping casts a real ledge shadow.
        face.casing('gasket3', foot+.069, head-.069, w-2*a-.155,
                    [(0,-.317),(0,-.262),(.023,-.262),(.023,-.317)])
        if pattern % 6:
            face.rail('gilt', 0, transom-.023, -.131, w-2*a, .017, .054)
        # The anodised return sits between the stone cill and the sash.
        face.sill('zinc',w-2*a-.028,[(foot+.007,-.153),(foot+.007,.028),
                                      (foot+.063,.025),(foot+.084,-.126)])
    band('base')


def front_openings(section, y, level):
    # The six stone webs and the central print tower occupy solid wall, not
    # glazing. Align individual jambs with the bearing faces, including the
    # final narrower return where the fourth setback meets the outside blade.
    run=section.width*.5-section.radius
    z=section.z+section.depth*.5
    for s in (-1,1):
        outer=run+s*section.x
        openings=[(3.594,6.142),(7.796,9.064),(10.736,12.004),(13.669,outer)]
        for idx,(lo,hi) in enumerate(openings):
            if hi-lo<.24:
                continue
            face=Elevation(s*(lo+hi)*.5,z,0,hi-lo)
            number=(4-idx if s>0 else 7+idx)
            window(face,y,level,number,False,'front')
            # Unlike a regular curtain wall the other stile is not supplied
            # by the next window: each opening terminates against stone.
            face.stile('mullion',face.width*.5,y+.501,y+3.39,
                       [(-.089,-.453),(-.089,.046),(.089,.046),(.089,-.453)])


def gallery(section, y, level):
    # The next slab steps in. A second lid closes the top of the lower bays
    # and forms the actual roof of the setback, independent of the camera.
    section.slab('cast', y-.008, .385, .683 if level < 4 else .343)
    section.slab('sand', y+3.276, .274, .112)
    section.moulding('aged', [(y+3.298,-.04),(y+3.298,.139),
                               (y+3.365,.153),(y+3.392,-.04)])
    section.moulding('ivory' if level < 4 else 'aged',
                     [(y,.235), (y,.716), (y+.074,.846),
                      (y+.335,.846), (y+.386,.804), (y+.386,.235)])
    section.moulding('zinc', [(y+.386,-.45), (y+.386,.776),
                              (y+.55,.776), (y+.55,-.45)])
    section.moulding('grazing', [(y+.393,.776), (y+.393,.787),
                                (y+.434,.787), (y+.434,.776)])
    band('middle')
    section.moulding('aged', [(y+.531,.542), (y+.531,.81), (y+.581,.84),
                              (y+.61,.82), (y+.61,.542)])
    band('base')
    long, short = [(12, 5), (12, 5), (11, 4), (10, 4), (6, 1)][level]
    for number, kind, i, face in section.chords(long, short):
        if kind!='front' or level==4:
            window(face, y, level, number, kind=='curve', kind)
    if level<4:
        front_openings(section,y,level)


def flank(face, side, skin, end):
    """Veneer courses return round the two arrises, with a recessed flute.

    Each stone segment dies into the smooth backing. The angled ribs and their
    brass inserts have different depths so they occlude one another obliquely.
    """
    lip = skin-.126
    cross = [(.787,lip),(.831,lip),(.901,lip-.072),(.901,lip-.237),
             (.812,lip-.296),(.812,lip-.461),(.886,lip-.516),
             (.886,-4.928),(.811,-5.35),(.789,-5.35)]
    # Return through the support web. Keep the shadow joint physically open.
    def course(h, bevel):
        return [face.xyz(side*(x-bevel),h,z) for x,z in cross]
    start = 6.078
    while start < end-.142:
        stop = min(start+1.775,end-.142)
        if stop-start < .12:
            break
        loft('ivory', [course(start,.023),course(start+.021,0),
                       course(stop-.039,0),course(stop-.023,.019)])
        start=stop
    face.stile('aged',0,6.118,end-.169,
               [(side*t,lip+z) for t,z in
                [(.792,-.274),(.848,-.312),(.848,-.442),(.792,-.481)]])
    face.stile('gilt',0,6.147,end-.195,
               [(side*t,lip+z) for t,z in
                [(.838,-.341),(.868,-.366),(.868,-.399),(.838,-.413)]])
    # Cap the exposed ends of the longer floors, leaving the corners legible.
    for j in range(1,4):
        h=6.092+j*3.55
        face.rail('aged',side*.881,h,-2.036,.043,.047,3.936)


def blades():
    # Three pairs of progressively higher stone blades abut the original
    # footprint. Uniform core, stepped brass shoes, chamfers and fluted jambs.
    for side in (-1, 1):
        for j in range(3):
            x, end = side*(12.84-2.94*j), 24.60-1.61*j
            skin = .676 + (2-j)*.133
            face = Elevation(x, 0, 0, 1.69)
            height = end-5.376
            face.stile('sand', 0, 5.374, end-.132,
                       [(-.69,-5.67), (-.803,-5.26), (-.803,skin-.11),
                        (-.729,skin), (.729,skin), (.803,skin-.11),
                        (.803,-5.26), (.69,-5.67)])
            face.stile('mullion', 0, 6.119, end-.127,
                       [(-.384,skin-.021),(-.303,skin+.127),(.303,skin+.127),(.384,skin-.021)])
            face.rail('grazing', 0, 5.827+height/2, skin+.142, .065, height-1.57, .042)
            ledge('ivory', x, end-.093, (skin-5.67)*.5, 1.744,.196,skin+5.79,.166,.022,2)
            band('middle')
            for offset in [-1,1]:
                flank(face,offset,skin,end)
                face.stile('chalk', .581*offset, 5.979, end-.167, [
                    (-.196,skin-.081),(-.196,skin+.099),(-.167,skin+.161),
                    (.118,skin+.161),(.196,skin+.089),(.196,skin-.081)])
                face.rail('aged', .292*offset, 5.827+height/2, skin+.157,
                          .069, height-1.42, .141,.015)
                for d in (.136, .209):
                    face.rail('gilt', d*offset, 5.827+height/2, skin+.192,
                              .034, height-1.43,.173)
            # Per-storey stone joints wrap around each flank.
            for n in range(1,6):
                y = 6.053+n*3.55
                if y > end-.281:
                    break
                for off in [-1,1]:
                    face.rail('aged', .588*off, y, skin+.155, .363,.039,.039)
            band('base')


def body():
    PODIUM.slab('cedar',5.369,.171,1.13,.025)
    PODIUM.slab('aged',5.54,.305,1.287,.031)
    PODIUM.slab('cast',5.844,.276,.712)
    PODIUM.moulding('grazing',[(5.441,1.13),(5.441,1.159),(5.492,1.159),(5.492,1.13)])
    for level, section in enumerate(LEVELS):
        gallery(section,6.12+level*3.55,level)
    blades()
    gallery(LANTERN,20.87,4)
