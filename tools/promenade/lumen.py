"""Lumen. Streamlined jade marquee, pastry case and a coffee service behind separate glass."""
from math import pi, cos, sin, tau
from profiles import band, beam, ledge, pipe, post, turn, loft
from fronts import pier, counter, pendant, glazing

CHINA=('Display', (.96,.865,.673))
COFFEE=('Display', (.143,.056,.021))
HONEY=('Display', (.719,.311,.061))
BERRY=('Display', (.611,.024,.011))
SAGE=('Display', (.15,.365,.29))
PASTRY=('Display',(.596,.286,.066))
LEAF=('Display',(.091,.19,.046))
GLAZE=('Display',(.114,.026,.009))


def cup(x,y,z,r,mat,side):
    # Hollow foot, glazed lip, contrasting inner glaze and oval ear.
    turn(CHINA,x,y,z,[(0,r*.56),(.012,r*.56),(.022,r*1.37),(.028,r*1.43),(.033,r*1.33)],16)
    turn(mat,x,y,z,[(.033,r*.47),(.048,r*.56),(.066,r*.83),(.111,r),(.124,r*.97)],16)
    turn(COFFEE,x,y,z,[(.124,r*.88),(.126,r*.87)],14)
    pipe(mat,[(x+side*r*(.76+.568*sin(i*pi/8)),y+.082-.028*cos(i*pi/8),z)
              for i in range(9)],.009,6)


def showcase(c):
    counter(c,3.78,1.02,'jade')
    band('middle')
    for sign in (-1,1):
        u=c+sign*1.659
        post('brass',(u,1.05,-.763),(u,1.768,-.763),.021,10)
        beam('patina',u,1.731,-1.068,.055,.067,.789)
        post('brass',(u,1.05,-1.38),(u,1.781,-1.38),.018)
    beam('glass',c,1.396,-.777,3.287,.68,.009,0)
    beam('glass',c,1.762,-1.093,3.337,.012,.754,0)
    beam('brass',c,1.751,-.731,3.343,.043,.037)
    beam('strip',c,1.724,-.756,3.29,.016,.019)
    for j in range(4):
        u=c+(j-1.5)*.773
        turn('brass',u,1.061,-1.117,[(0,.115),(.016,.116),(.043,.042),(.097,.036),(.125,.127)],16)
        turn(CHINA,u,1.18,-1.117,[(0,.128),(.03,.272),(.044,.271)],24)
        if j in (0,2):
            for k in range(5):
                y=1.223+k*.0304
                r=.192 if k%2==0 else .189
                turn((COFFEE if j==0 else PASTRY) if k%2==0 else CHINA,u,y,-1.117,
                     [(0,r),(.031,r)],28)
            turn(GLAZE if j==0 else CHINA,u,1.369,-1.117,[(0,.194),(.021,.198),(.031,.188),(.034,.176)],32)
            band('near')
            # Offset strawberries into the cream border, garnish with a chocolate fan.
            for i in range(8):
                a=tau*i/8
                tip=1.454+.012*sin(3*a)
                bx=u+.136*cos(a)
                bz=-1.117+.136*sin(a)
                turn(CHINA,bx,1.398,bz,[(0,.042),(.018,.037),(.026,.026)],10)
                turn(BERRY,bx,1.409,bz,[(0,.016),(.014,.028),(.035,.022),(tip-1.398,.003)],10)
                for side in (-1,1):
                    post(LEAF,(bx,1.418,bz),(bx+.032*side,1.428,bz-.011),[.009,.001],4)
            for i in range(3):
                beam(GLAZE,u+(i-1)*.031,1.438+i*.017,-1.115,.04,.088+i*.031,.008,.003,1,i*.43)
            for i in range(7):
                a=pi*(i+1)/8
                h=.014+.037*(.5+.5*cos(i*5))
                turn(GLAZE if j==0 else CHINA,u+.193*cos(a),1.388-h,-1.117+.193*sin(a),
                     [(0,.006),(.01,.01),(h,.011)],7)
        else:
            band('near')
            for k in range(6):
                a=k*tau/6
                x=u+.15*cos(a)
                z=-1.117+.15*sin(a)
                turn(PASTRY,x,1.226,z,[(0,.048),(.036,.067),(.052,.064)],14)
                turn(HONEY if j==1 else GLAZE,x,1.272,z,[(0,.065),(.013,.064),(.021,.049)],14)
                # Piped rosette with spiralling flutes.
                loft(CHINA,[[(x+cos(tau*n/14+b)*r*(1+.19*(-1)**n),1.289+h,
                              z+sin(tau*n/14+b)*r*(1+.19*(-1)**n)) for n in range(14)]
                             for b,r,h in [(0,.045,0),(.35,.031,.027),(.76,.017,.046),(1.1,.003,.058)]])
                turn(BERRY if j==1 else GLAZE,x+.021,1.314,z-.017,
                     [(0,.013),(.018,.014),(.027,.007)],7)
        beam('brass',u,1.097,-.852,.166,.098,.012,.002)
        beam(CHINA,u,1.099,-.842,.159,.081,.009,.002)
        beam('patina',u,1.066,-.924,.061,.009,.162,.002)
        band('middle')
    band('base')


def millwork():
    counter(-4.61,3.72,1.066)
    counter(9.72,3.42,.979,'oak')
    for x in (-4.65,4.62,9.67):
        for s in (-1,1):
            pendant(x+s*.994,-1.279,2.738+.08*s,.233)
    band('middle')
    for i in range(3):
        x=-5.88+i*.408
        turn('patina' if i==1 else 'bronze',x,1.109,-1.086,
             [(0,.119),(.016,.132),(.325-i*.042,.132),(.337-i*.042,.109)],16)
        turn('brass',x,1.432-i*.042,-1.086,[(0,.136),(.024,.139),(.036,.128),(.047,.032),(.068,.032)],16)
    for i in range(6):
        u=8.72+.408*i
        turn('jade' if i%2 else CHINA,u,1.02,-1.15,
             [(0,.066),(.025,.105),(.154,.118),(.189,.069),(.25,.064)],14)
        turn('oak',u,1.261,-1.15,[(0,.073),(.038,.073)],12)
    # Tapered, rolled roasted coffee packets in three different kraft stocks.
    for j in range(2):
        for i in range(4):
            u=-4.148+i*.307
            v=-.978-j*.391
            h=1.106
            paper=[CHINA,('Display',(.504,.281,.127)),SAGE][(i+j*2)%3]
            loft(paper,[[(u+du*a,h+y,v+dv*b) for du,dv in
                         ((1,.82),(.87,1),(-.87,1),(-1,.82),(-.83,0),(-1,-.9),(1,-.9),(.83,0))]
                        for y,a,b in [(0,.101,.061),(.017,.114,.076),(.213,.109,.076),
                                      (.297,.124,.011),(.32,.119,.009)]])
            beam(paper,u,h+.315,v+.007,.239,.026,.028,.005)
            beam('brass',u,h+.297,v+.012,.131,.014,.014,.003)
            beam('jade' if i%2 else 'wine',u,h+.126,v+.076,.132,.149,.008,0)
    band('near')
    for i in range(4):
        cup(-5.96+i*.34,1.112,-.806,.079,(CHINA,SAGE,CHINA,CHINA)[i],1 if i%2 else -1)
    for i in range(4):
        cup(8.43+i*.381,1.023,-.839,.089,CHINA,-1)
    band('base')
    # Quiet end bay. The menu and relief sit on a panel well behind the glass.
    beam('jade',-9.68,2.559,-2.033,5.49,4.63,.101)
    beam('walnut',-9.68,2.412,-1.963,2.812,3.348,.076)
    beam('brass',-9.68,2.412,-1.903,2.253,2.894,.052)
    beam('jade',-9.68,2.412,-1.867,2.209,2.855,.046)
    for s in (-1,1):
        x=-9.68+s*1.44
        pendant(x,-1.197,2.54,.161)
        for i in range(7):
            beam('oak',x+s*(.156+i*.124),2.547,-1.89,.069,4.469,.167)
        turn('basalt',x,.419,-1.128,[(0,.214),(.604,.274),(.689,.248)],20)
        turn('brass',x,1.084,-1.128,[(0,.273),(.029,.273)],20)
        band('middle')
        turn(SAGE,x,1.115,-1.128,[(0,.113),(.055,.164),(.253,.221),(.378,.179),(.509,.079),(.613,.092)],24)
        for j in range(6):
            v=-1.151+.068*cos(4*j)
            a=(j-2.5)*.08
            pipe('bronze',[(x,1.684,v),(x+a,2.169,v),(x+1.52*a,2.54+.197*sin(5*j),v+.08)],.006,5)
            for i in range(5):
                post(HONEY,(x+a,2.19+.051*i,v),(x+a+.071*(-1)**i,2.356+.051*i,v+.076),[.023,.003],5)
        band('base')


def cafe():
    for x in (-12.18,-7.15,-2.075,2.075,7.15,12.18):
        pier(x)
    for a,b in [(-12.18,-7.15),(-7.15,-2.075),(2.075,7.15),(7.15,12.18)]:
        glazing(a,b,'jade',1)
    for s in (-1,1):
        beam('walnut',s*1.866,1.833,-1.042,.136,3.275,1.943)
        beam('brass',s*1.794,1.907,-.038,.044,3.107,.081)
    # Centre fascia and a rounded, cantilevered canopy with a swept bronze edge.
    beam('jade',0,4.35,-.181,4.12,1.925,.471)
    beam('jade',0,4.422,.018,5.775,1.074,.365,.037)
    for h in (3.928,4.914):
        beam('brass',0,h,.207,5.714,.022,.04,.004)
    for s in (-1,1):
        pipe('brass',[(s*3.071,3.765,1.361),(s*3.071,3.812,1.355),
                      (s*3.071,4.525,.033)],.023)
        post('bronze',(s*3.071,4.525,-.403),(s*3.071,4.525,.077),.073,12)
    for m,y,w,h,d,r in [('brass',3.799,7.52,.068,2.61,.624),('jade',3.638,7.476,.293,2.57,.606),
                        ('brass',3.481,7.497,.046,2.59,.62),('walnut',3.438,7.221,.064,2.356,.53),
                        ('strip',3.402,7.062,.018,2.205,.472),('oak',3.374,6.988,.061,2.119,.432)]:
        ledge(m,0,y,.661,w,h,d,r,.011,10)
    band('middle')
    for k in range(-14,15):
        beam('walnut',k*.215,3.341,.678,.012,.01,1.904,.002)
        if k%4==0:
            turn('brass',k*.215,3.325,1.339,[(0,.093),(.021,.096)],12)
            turn('lamp',k*.215,3.323,1.339,[(0,.061),(.008,.068)],12)
    band('base')
    beam('oak',0,5.192,.152,24.802,.152,2.11,.018)
    beam('bronze',0,5.22,1.174,24.959,.153,.115)
    beam('strip',0,5.117,1.038,24.67,.027,.048)
    for j in range(-5,6):
        if j:
            turn('lamp',j*2.2,5.112,.69,[(0,.071),(.019,.079)],12)
    millwork()
    showcase(4.647)
