"""Folio. Bronze elliptical heads and a folded, cable-hung bordeaux marquee."""
from math import pi, cos, sin
from profiles import band, beam, ledge, pipe, post, turn, loft
from fronts import glazing, pier, pendant, counter
from books import pile, reading_light, open_pages


def fanlight(a,b):
    c=(a+b)*.5
    height=3.163
    r=(b-a)*.5-.328
    glazing(a,b,'wine',-1,height,True)
    def ellipse(t,offset=0,z=-.053):
        return (c+(r+offset)*cos(t),height+(1.413+offset)*sin(t),z)
    # A solid arched return and a flush carved spandrel. Follow the same curve
    # for the brass ovolo and the bronze glazing stop to avoid cracks.
    angles=[j*pi/32 for j in range(33)]
    loft('walnut',[[ellipse(t,0,-.194),ellipse(t,.009,.041),
                    (c+(r+.009)*cos(t),4.837,.041),(c+r*cos(t),4.837,-.194)]
                   for t in angles])
    loft('wine',[[ellipse(t,u,v) for u,v in
                  [(-.081,-.183),(.029,-.183),(.029,.098),(.014,.116),(-.067,.116),(-.081,.101)]]
                 for t in angles])
    pipe('brass',[ellipse(t,-.051,.112) for t in angles],.018,8)
    for s in (-1,1):
        beam('wine',c+s*(r-.029),1.785,-.011,.113,2.76,.241,.014)
        beam('brass',c+s*(r-.054),1.794,.111,.039,2.791,.046)
        beam('brass',c+s*(r-.036),3.115,.032,.237,.117,.33,.012)
    band('middle')
    pipe('bronze',[ellipse(t,-.53,-.147) for t in angles],.031,8)
    pipe('brass',[ellipse(t,-.128,-.111) for t in angles],.014,6)
    for j in range(1,8):
        t=pi*j/8
        post('bronze',ellipse(t,-.526,-.147),ellipse(t,-.04,-.147),.018,8)
    pipe('strip',[ellipse(t,-.082,-.067) for t in angles],.014,8)
    band('near')
    for j in range(1,12):
        t=pi*j/12
        x,y,z=ellipse(t,-.018,.113)
        post('brass',(x,y,z),(x,y,z+.015),.012,8)
    band('base')


def canopy():
    beam('walnut',0,4.334,-.188,4.14,1.977,.912)
    for s in (-1,1):
        beam('oak',s*1.857,1.869,-1.091,.213,3.379,1.941)
        beam('brass',s*1.791,1.899,-.081,.031,3.044,.172)
    beam('bronze',0,4.456,.147,4.262,1.287,.329,.05,3)
    beam('wine',0,4.456,.302,4.159,1.212,.067,.026)
    for y in (3.889,5.024):
        beam('brass',0,y,.342,4.069,.017,.031,.003)
    # Six narrow glass panels, a sloping ribbed underside, swept ties, stepped rain gutter.
    section=[(-.14,3.496),(1.969,3.339),(2.091,3.364),(2.121,3.431),
             (2.102,3.512),(2.018,3.563),(-.14,3.714)]
    for k in range(7):
        x=(k-3)*.895
        loft('bronze',[[(x1,h,z) for z,h in section] for x1 in [x-.041,x+.041]])
        if k<6:
            loft('wine',[[(u,h,z) for z,h in [(-.051,3.517),(2.03,3.374),(2.03,3.527),(-.051,3.684)]]
                         for u in [x+.037,x+.861]])
            beam('strip',x+.45,3.375,1.914,.712,.018,.024,.004)
    for m,y,z,h,d in [('brass',3.547,2.115,.032,.091),('wine',3.426,2.122,.209,.083),
                       ('brass',3.294,2.121,.055,.096),('strip',3.241,2.109,.017,.049)]:
        beam(m,0,y,z,5.498,h,d)
    for s in (-1,1):
        x=s*2.614
        pipe('bronze',[(x,3.477,1.851),(x,3.655,1.789),(x,4.883,.155),(x,4.9,-.263)],.029,9)
        post('brass',(x,4.86,.166),(x,4.69,.419),.047)
        post('bronze',(x,4.893,-.278),(x,4.893,.153),.115,12)
        # A scroll arm with thick collar and a turned foot.
        band('middle')
        pipe('brass',[(s*2.072,2.951+.498*sin(i*pi/24),.396+.743*(1-cos(i*pi/24)))
                      for i in range(13)],.031,10)
        post('bronze',(s*2.072,2.951,.329),(s*2.072,2.951,.501),.083,12)
        beam('bronze',s*2.072,3.463,1.139,.138,.062,.221)
        band('base')


def print_wall(x,w,index):
    # Print cabinets occupy the outside bays, with separate mounts, light hoods and glazing.
    beam('walnut',x,2.552,-2.067,w,4.56,.132)
    for i in range(17):
        u=x+(i-8)*(w-.147)/17
        beam('oak',u,2.571,-1.937,.039,4.33,.167)
    beam('bronze',x,2.463,-1.768,1.827,2.378,.141)
    beam('linen',x,2.463,-1.678,1.746,2.286,.052)
    beam('brass',x,3.728,-1.563,1.291,.081,.197)
    beam('lamp',x,3.684,-1.547,1.158,.013,.136)
    counter(x,w-.944,.92,'walnut' if index%2 else 'wine')
    band('middle')
    pile(x-.58,.963,-1.102,3+index,index+9)
    if index%2==1:
        reading_light(x+.58,.965,-1.206)
    else:
        pile(x+.412,.963,-1.136,4,index+53)
    band('base')


def folio():
    positions=(2.075,6.96,10.42,14.74)
    for s in (-1,1):
        for i,x in enumerate(positions):
            pier(s*x,i in (0,3))
            if i==0:
                continue
            a,b=sorted([s*positions[i-1],s*x])
            fanlight(a,b)
            if i>1:
                print_wall((a+b)/2,b-a,2*(i-2)+int(s==1))
    canopy()
    beam('oak',0,5.255,.112,29.846,.219,2.12)
    beam('brass',0,5.241,1.175,29.943,.044,.054)
    beam('strip',0,5.139,.963,29.617,.017,.032)
    for k in (-1,1):
        for j in range(3):
            pendant(k*(3.511+j*1.003),-1.089,2.982+.23*(j%2),.167)
    # A low reading desk, opposite the freestanding window bookcase.
    counter(4.517,3.582,1.079,'oak')
    band('middle')
    for i,x in enumerate((3.178,3.704,5.156)):
        pile(x,1.122,-1.129,4+i,14+i)
    reading_light(5.731,1.124,-1.289)
    beam('bronze',4.45,1.19,-1.183,.64,.122,.143,.014)
    band('base')
    open_pages(4.45,1.121,-.913)
