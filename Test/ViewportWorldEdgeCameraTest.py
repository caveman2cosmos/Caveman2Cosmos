"""Execute the actual camera clamp on ring aliases and all four world edges."""
import os
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
source = open(os.path.join(root, 'Assets/Python/EntryPoints/CvAppInterface.py')).read()
start = source.index('g_worldEdgeCamera = None')
end = source.index('\ng_viewportCamera = None', start)
class Point:
    def __init__(self, x=0, y=0, z=0): self.x, self.y, self.z = x, y, z
class Camera:
    def __init__(self, x, y):
        self.look = Point(x, y, 94)
        self.position = Point(x+90, y-1507, 1073)
        self.destination = Point(x+90, y-1507, 1073)
        self.translations = 0
    def GetLookAt(self, out): out.x, out.y, out.z = self.look.x, self.look.y, self.look.z
    def Translate(self, delta):
        for p in (self.look, self.position, self.destination):
            p.x += delta.x
            p.y += delta.y
            p.z += delta.z
        self.translations += 1
scope = {'NiPoint3': Point, 'CyCamera': lambda: camera}
exec compile(source[start:end], 'clampViewportWorldCamera', 'exec') in scope
checked = 0
for edgeX, edgeY in ((-1,0),(1,0),(0,-1),(0,1),(-1,-1),(1,1)):
    for aliasX in xrange(-2,3):
        for aliasY in xrange(-2,3):
            x, y = 0.0, 0.0
            if edgeX > 0: x = 7020.0
            if edgeY > 0: y = 4500.0
            camera = Camera(x+aliasX*7200, y+aliasY*4680)
            args = (0.0,0.0,7200.0,4680.0,40,26,edgeX,edgeY,True)
            scope['clampViewportWorldCamera'](args)
            # Sustained outward movement, including an overshoot greater than a tile.
            for i in xrange(10):
                camera.Translate(Point(edgeX*300.0,edgeY*300.0,0))
                scope['clampViewportWorldCamera'](args[:-1]+(False,))
                assert abs(camera.look.x-(x+aliasX*7200)) < .00001
                assert abs(camera.look.y-(y+aliasY*4680)) < .00001
                assert camera.position.x-camera.look.x == 90
                assert camera.position.y-camera.look.y == -1507
                assert camera.position.z-camera.look.z == 979
            # Inward movement must immediately leave the stop.
            camera.Translate(Point(-edgeX*90.0,-edgeY*90.0,0))
            scope['clampViewportWorldCamera'](args[:-1]+(False,))
            assert abs(camera.look.x-(x+aliasX*7200-edgeX*90)) < .00001
            assert abs(camera.look.y-(y+aliasY*4680-edgeY*90)) < .00001
            checked += 1
camera = Camera(123,456)
scope['clampViewportWorldCamera']((0,0,7200.,4680.,40,26,0,0,False))
assert camera.translations == 0 and scope['g_worldEdgeCamera'] is None
print 'PASS Python 2.4:', checked, 'edge/corner/alias cases; sustained stop, inward departure, eye/target offsets and wrapped axes untouched'

# A moving camera must not lap the loaded render ring while a slow seam keeps
# the next strip queued. Use both axes/directions, periodic aliases, and real
# ring-slot remapping between delayed two-row/column admissions.
for axis, tiles, guard in ((0,40,11),(1,26,5)):
    for direction in (-1,1):
        for alias in (-2,0,2):
            scope['g_worldEdgeCamera'] = None
            firstSlot = 0
            origin = 100
            period = tiles * 180.0
            camera = Camera(20*180.0,13*180.0)
            if axis == 0: camera.Translate(Point(alias*period,0,0))
            else: camera.Translate(Point(0,alias*period,0))
            previousWorld = origin + tiles / 2.0
            for frame in xrange(160):
                camera.Translate(Point((axis == 0)*direction*900.0, (axis == 1)*direction*900.0,0))
                first = firstSlot * 180.0
                if axis == 0:
                    args = (first,0,7200.,4680.,40,26,0,0,False,guard,-1)
                else:
                    args = (0,first,7200.,4680.,40,26,0,0,False,-1,guard)
                scope['clampViewportWorldCamera'](args)
                raw = camera.look.x
                if axis: raw = camera.look.y
                distance = ((raw-first+90.0) % period-90.0)/180.0
                assert guard-.00001 <= distance <= tiles-1-guard+.00001
                world = origin + distance
                # A periodic alias of the same model would jump by an entire
                # resident size. Guarded movement stays ordered instead.
                assert direction*(world-previousWorld) >= -.00001
                previousWorld = world
                # Three frames of seam work, then admit a strip. Moving the
                # ring does not move the camera or its actual world target.
                if frame % 4 == 3:
                    delta = direction*2
                    origin += delta
                    firstSlot = (firstSlot+delta) % tiles
                    first = firstSlot*180.0
                    updated = list(args)
                    updated[axis] = first
                    scope['clampViewportWorldCamera'](tuple(updated))
                    raw = camera.look.x
                    if axis: raw = camera.look.y
                    distance = ((raw-first+90.0) % period-90.0)/180.0
                    assert abs(origin+distance-world) < .00001
                assert camera.position.x-camera.look.x == 90
                assert camera.position.y-camera.look.y == -1507
                assert camera.position.z-camera.look.z == 979
print 'PASS Python 2.4: 1920 fast-scroll frames, both axes/directions, delayed strip admission, repeated ring turns and aliases; no camera lap or world-target jump'
