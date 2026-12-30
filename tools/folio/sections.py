"""Folio, lot 3. All dimensions are metres in the local Y-up shopfront frame.

Origin at the original threshold. X points down the block, +Z towards the
plaza. The shared exporter converts to Blender coordinates for editing.
"""
from math import cos, sin, pi, atan2, hypot
from dataclasses import dataclass
from profiles import PALETTE, FINISH, contour, beam, loft, band, mesh

# The runtime maps these few slots to existing local PBR inputs. The clocked
# bays vary in tint but share GPU programs and material bindings.
PALETTE.update({
    'Limestone': ((1, 1, 1), .78, .03),
    'Concrete': ((1, 1, 1), .94, .02),
    'Brass': ((1, 1, 1), .34, .83),
    'Millwork': ((1, 1, 1), .61, .03),
    'Glazing': ((.37, .54, .64), .125, .04),
    'Lining': ((1, 1, 1), .86, 0),
    'Frit': ((1, 1, 1), .31, .34),
    'Cove': ((1, 1, 1), .47, .02),
})
FINISH.update({
    'ivory': ('Limestone', (.93, .85, .735)),
    'sand': ('Limestone', (.79, .66, .495)),
    'chalk': ('Limestone', (.98, .945, .879)),
    'cast': ('Concrete', (.464, .473, .51)),
    'lead': ('Concrete', (.088, .098, .118)),
    'reveal': ('Concrete', (.059, .058, .061)),
    'teak': ('Millwork', (.885, .634, .412)),
    'cedar': ('Millwork', (.481, .264, .153)),
    'cabinet': ('Millwork', (.815, .318, .206)),
    'gilt': ('Brass', (.856, .539, .228)),
    'aged': ('Brass', (.417, .249, .136)),
    'zinc': ('Brass', (.159, .169, .192)),
    'mullion': ('Brass', (.098, .075, .067)),
    'leather': ('Brass', (.255, .053, .061)),
    'gasket3': ('Brass', (.022, .022, .027)),
    'nickel3': ('Brass', (.531, .54, .56)),
    'insulated': ('Glazing', (.739, .887, 1)),
    'reed': ('Frit', (.131, .171, .208)),
    'rooflight': ('Frit', (.189, .265, .349)),
    'tungsten': ('Cove', (1, .575, .263)),
    'grazing': ('Cove', (.53, .264, .103)),
    'dial': ('Cove', (.954, .726, .391)),
})


@dataclass(frozen=True)
class Elevation:
    """A wall chord including the outside normal, suitable for curved corners."""
    x: float
    z: float
    angle: float
    width: float

    def xyz(self, u, y, v):
        c, s = cos(self.angle), sin(self.angle)
        return self.x + c*u + s*v, y, self.z - s*u + c*v

    def rail(self, finish, u, y, v, width, height, depth, edge=0):
        beam(finish, *self.xyz(u, y, v), width, height, depth, edge, 1, self.angle)

    def sill(self, finish, span, section, center=0):
        """Extrude a rebated or sloped section in (height, projection)."""
        loft(finish, [[self.xyz(u, y, v) for y, v in section]
                      for u in (center-span/2, center+span/2)])

    def stile(self, finish, u, y0, y1, section):
        loft(finish, [[self.xyz(u+t, y, v) for t, v in section] for y in (y0, y1)])

    def casing(self, finish, lo, hi, w, rebates, center=0):
        """Sweep a continuous section with mitred corners, leaving a through hole."""
        loft(finish, [[self.xyz(center + side*(w/2-inset), h + direction*inset, depth)
                       for inset, depth in rebates] for side, h, direction in
                      [(-1, lo, 1), (1, lo, 1), (1, hi, -1), (-1, hi, -1)]], loop=True)


@dataclass(frozen=True)
class Plate:
    width: float
    depth: float
    radius: float
    x: float = 0
    z: float = -11
    arcs: int = 5

    def ring(self, height, overhang):
        return [(self.x+x, height, self.z+z)
                for x, z in contour(self.width+2*overhang, self.depth+2*overhang,
                                    self.radius+overhang, self.arcs)]

    def moulding(self, finish, section):
        # Closed annulus, including the underside and the inside reveal.
        rings = [self.ring(h, offset) for h, offset in section]
        loft(finish, list(zip(*rings)), loop=True)

    def slab(self, finish, bottom, height, overhang=0, edge=0):
        rings = [(bottom, overhang-edge), (bottom+height, overhang-edge)]
        if edge:
            rings[1:1] = [(bottom+edge, overhang), (bottom+height-edge, overhang)]
        loft(finish, [self.ring(y, size) for y, size in rings])

    def chords(self, long, short):
        """Split the tangents evenly, with one independent bay per arc chord."""
        points = self.ring(0, 0)
        number = 0
        for a, b in zip(points, points[1:]+points[:1]):
            dx, dz = b[0]-a[0], b[2]-a[2]
            angle = atan2(-dz, dx)
            if abs(dz) < .001:
                kind = 'front' if dx < 0 else 'rear'
                count = long
            elif abs(dx) < .001:
                kind = 'left' if dz < 0 else 'right'
                count = short
            else:
                kind, count = 'curve', 1
            # The contour is counterclockwise in (x,z). Take the outward normal.
            for i in range(count):
                k = (i+.5)/count
                yield number, kind, i, Elevation(a[0]+k*dx, a[2]+k*dz,
                                                 angle+pi, hypot(dx,dz)/count)
                number += 1


PODIUM = Plate(40, 22, 5, arcs=4)
LEVELS = [
    Plate(39.70, 21.90, 4.2),
    Plate(38.30, 20.80, 3.8, -.18, -11.43),
    Plate(36.00, 18.50, 3.4, -.90, -11.96),
    Plate(34.80, 17.00, 3.3, -1.44, -12.27)
]
LANTERN = Plate(22, 9.5, 3.6, -1, -12, arcs=4)
