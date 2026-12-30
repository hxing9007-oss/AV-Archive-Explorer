"""Shared millwork. The storefronts meet the existing sill at Y=.14 and soffit at 5.37."""
from math import pi, cos, sin
from profiles import band, beam, ledge, pipe, post, turn, loft, contour


def threshold():
    # A recessed pair of framed 1.08 m leaves with sidelights and tangent pull handles.
    for i in range(2):
        ledge('basalt',0,.182+.081*i,.17-.22*i,4.36-.15*i,.088,1.91-.45*i,.134,.011)
        beam('brass',0,.194+i*.081,1.126-.445*i,4.05,.014,.011,.002)
    beam('patina',0,.314,-.038,2.38,.022,.71,.005)
    beam('brass',0,.328,-.423,3.61,.034,.092,.008)
    beam('walnut',0,.269,-1.37,4.15,.066,1.61)
    for s in (-1,1):
        beam('graphite',s*1.769,1.89,-.416,.142,3.21,.65,.013)
        beam('brass',s*1.724,1.91,-.087,.041,3.18,.02)
        for p in (.033,1.05,1.14,1.697):
            beam('patina',s*p,1.835,-.492,.061,3.02,.096)
        beam('glass',s*.532,1.835,-.51,.994,2.966,.014,0)
        beam('glass',s*1.421,1.835,-.502,.53,2.967,.012,0)
        beam('bronze',s*.543,.486,-.472,1.081,.291,.065)
        for y in (.642,2.94,3.321):
            beam('patina',s*.854,y,-.491,1.71,.063,.103)
        beam('brass',s*.84,2.966,-.43,1.68,.015,.026,.003)
        band('middle')
        for h in (.98,1.99):
            post('brass',(s*.199,h,-.532),(s*.199,h,-.338),.033,12)
            post('bronze',(s*.199,h,-.508),(s*.199,h,-.47),.054,16)
            post('brass',(s*.199,h,-.374),(s*.199,h,-.312),.037,14)
        grip=[(s*.199,.904,-.383),(s*.199,.948,-.34)]
        for j in range(12):
            a=j/11
            grip.append((s*(.199+.075*sin(a*pi)),.98+1.01*a,-.322+.042*sin(a*pi)))
        grip.extend([(s*.199,2.022,-.34),(s*.199,2.066,-.383)])
        pipe('brass',grip,.022,12)
        band('near')
        for p in (.033,1.05,1.697):
            beam('brass',s*p,1.82,-.441,.018,2.997,.01,.002)
        for h in (.71,1.77,2.687):
            turn('brass',s*1.079,h,-.438,[(0,.019),(.014,.023),(.107,.023),(.12,.019)],10)
        for h in (1.145,1.169):
            beam('nickel',s*.537,h,-.499,.935,.005,.002,0)
        beam('brass',s*.536,.59,-.438,1.02,.013,.008,.002)
        band('base')
    beam('walnut',0,3.382,-.28,3.6,.108,.68)
    beam('strip',0,3.317,-.154,3.23,.019,.024,.004)
    band('near')
    for j in range(17):
        beam('nickel',0,.326,.272-.039*j,2.33,.006,.011,0)
    band('base')


def sconce(x,y,z):
    band('middle')
    beam('bronze',x,y,z,.148,1.134,.049,.02)
    turn('lamp',x,y,z+.128,[(-.39,.049),(-.384,.069),(.384,.069),(.39,.049)],16)
    for s in (-1,1):
        h=y+.413*s
        beam('patina',x,h,z+.06,.133,.064,.17)
        turn('brass',x,h,z+.128,[(-.041,.074),(-.034,.083),(.034,.083),(.041,.074)],16)
    band('near')
    for dx in (-.055,.055):
        post('bronze',(x+dx,y-.4,z+.166),(x+dx,y+.4,z+.166),.007,6)
    band('base')


def glazing(a,b,colour,side,top=3.36,fanlight=False):
    # A recessed slab, canted upper stops, separate low-iron panes and a back-lit clerestory.
    w,c=b-a,(a+b)/2
    beam('basalt',c,.28,-.97,w,.27,2.1,.017)
    beam('brass',c,.421,-.054,w,.039,.215)
    beam('glass',c,(top+.403)/2,-.226,w-.05,top-.403,.016,0)
    beam('glass',c,(4.82+top)/2,-.274,w-.05,4.82-top,.014,0)
    beam(colour,c,4.984,-.245,w,.471,.253,.014)
    beam('bronze',c,4.778,-.037,w,.109,.362,.012)
    beam('strip',c,4.711,-.036,w-.25,.015,.038,.003)
    beam('patina',c,top,-.177,w,.119,.158,.013)
    beam('brass',c,top+.014,-.086,w,.027,.061,.005)
    beam('walnut',c,4.765,-1.141,w,.09,1.83)
    beam('oak',c,.388,-1.227,w,.075,1.692)
    # Offset mullions keep the display centre open and do not cross the door.
    for i in (-1,1):
        u=c+i*w*(.376 if fanlight else .313)
        extent=top-.391 if fanlight else 4.322
        beam('patina',u,.389+extent/2,-.163,.067,extent,.173)
        beam('brass',u,.389+extent/2,-.072,.024,extent+.026,.017,.003)
    band('middle')
    for i in range(0 if fanlight else 11):
        x=c+side*(i-5)*w/11
        beam('bronze',x,(4.68+top)*.5,-.317,.022,4.68-top,.043,.002)
    for edge in (a+.107,b-.107):
        beam('walnut',edge,2.542,-1.14,.087,4.31,1.804)
    band('base')


def pier(x,marble=True):
    # Stacked veneers separated by shadow joints and a narrow folded metal spine.
    beam('graphite',x,2.748,-.287,.55,5.238,1.184,.021)
    ledge('basalt',x,.384,.105,.72,.496,.759,.073,.012,3)
    ledge('bronze',x,.652,.094,.71,.054,.75,.061,.008,3)
    for i in range(5):
        ledge('stone' if marble else 'walnut',x,1.108+.87*i,.041,.64,.861,.757,.057,.007,3)
    ledge('brass',x,5.058,.027,.719,.058,.823,.063,.008,3)
    ledge('basalt',x,5.23,.026,.78,.286,.87,.074,.013,4)
    band('middle')
    for s in (-1,1):
        beam('bronze',x+s*.239,2.851,.423,.029,4.339,.037,.004)
        beam('graphite',x+s*.327,2.824,-.087,.054,4.293,.372)
    band('base')
    sconce(x,2.39,.432)


def counter(c,w,high,finish='walnut'):
    # Foot recess, bookmatched plinth, radiused counter and concealed light.
    beam('patina',c,.471,-1.216,w-.18,.179,.828)
    ledge(finish,c,(high+.49)/2,-1.173,w,high-.49,.913,.078,.012)
    ledge('brass',c,high-.037,-1.173,w+.027,.041,.931,.085,.006)
    ledge('cream',c,high,-1.17,w+.114,.083,1.039,.107,.011)
    band('middle')
    beam('strip',c,high-.07,-.693,w-.19,.019,.036)
    band('near')
    for j in range(int(w/.127)):
        beam('bronze',c-w*.5+.129+.125*j,(high+.467)*.5,-.714,.018,high-.61,.043,.004)
    band('base')


def pendant(x,z,h,r):
    band('middle')
    post('patina',(x,h+.12,z),(x,4.759,z),.012)
    turn('brass',x,h,z,[(.002,r),(.038,r*.973),(.093,r*.838),(.19,r*.47),(.21,.044),(.28,.04)],24)
    turn('lamp',x,h,z,[(-.071,.044),(-.049,.091),(-.014,.123),(.002,r*.94)],20)
    band('base')
