"""Camera translation regression; run with the game's Python 2.4."""
import os

root = globals().get('C2C_VIEWPORT_TEST_ROOT', os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
source = open(os.path.join(root, 'Assets/Python/EntryPoints/CvAppInterface.py')).read()
start = source.index('def translateViewportCamera(')
end = source.index('\ndef resetCameraZoom(', start)

class Point:
    def __init__(self, x=0, y=0, z=0):
        self.x, self.y, self.z = x, y, z

class Camera:
    def __init__(self, look, offset):
        self.look = Point(*look)
        self.position = Point(look[0]+offset[0], look[1]+offset[1], look[2]+offset[2])
        self.destination = Point(self.position.x, self.position.y, self.position.z)
        self.translations = 0
        self.released = False
    def ReleaseLockedCamera(self):
        self.released = True
    def GetLookAt(self, out):
        out.x, out.y, out.z = self.look.x, self.look.y, self.look.z
    def Translate(self, delta):
        for point in (self.look, self.position, self.destination):
            point.x += delta.x
            point.y += delta.y
            point.z += delta.z
        self.translations += 1

scope = {'NiPoint3': Point, 'CyCamera': lambda: camera}
exec compile(source[start:end], 'centerViewportCamera', 'exec') in scope

cases = (
    ((90, 4770, 80.5), (90, -1350, 80.5)),  # unwrapped ring -> southern pole
    ((90, -6210, 80.5), (90, 1890, 80.5)),  # reverse pole jump
    ((36090, 90, 94), (90, 90, 80.5)),       # wrapped X and terrain height
    ((-1890, 90, 80.5), (90, 90, 94)),      # sea -> land
    ((90, 90, 80.5), (90, 90, 80.5)),       # already centered
)
for look, target in cases:
    for offset in ((170, -3490, 3402), (90, -1507, 979), (75, -800, 440)):
        camera = Camera(look, offset)
        scope['centerViewportCamera'](target)
        assert (camera.look.x, camera.look.y, camera.look.z) == target
        assert (camera.position.x-camera.look.x, camera.position.y-camera.look.y,
                camera.position.z-camera.look.z) == offset
        assert (camera.destination.x, camera.destination.y, camera.destination.z) == (
                camera.position.x, camera.position.y, camera.position.z)
        assert camera.translations == 1
        assert camera.released
print 'PASS Python 2.4: 15 camera jumps preserve camera/target offset and pan destination across ring seams, both poles and terrain heights; no zoom setter'

# Actual northern rebase failures: the old helper added +3060 to a camera
# already one complete 4680-unit ring away from the old plot's local point.
rebases = (
    ((90, 2437.52685546875, 93), (90, -2250, 90, 810, 7200, 4680), (90, 817.52685546875, 93)),
    ((2880.23583984375, 3041.296875, 93), (2970, -1710, 810, 1350, 7200, 4680), (720.23583984375, 1421.296875, 93)),
    # A legitimate translation larger than half the ring must not be shortened.
    ((90, -2242.47314453125, 93), (90, -2250, 90, 810, 7200, 4680), (90, 817.52685546875, 93)),
    # Do not wrap coordinates from a non-wrapping old scene.
    ((25, 2425, 80), (0, 0, 500, -200, 0, 0), (525, 2225, 80)),
)
checked = 0
for look, args, target in rebases:
    for offset in ((170, -3490, 3402), (90, -1507, 979), (75, -800, 440)):
        camera = Camera(look, offset)
        scope['translateViewportCamera'](args)
        assert abs(camera.look.x-target[0]) < 0.00001
        assert abs(camera.look.y-target[1]) < 0.00001
        assert camera.look.z == target[2]
        assert abs(camera.position.x-camera.look.x-offset[0]) < 0.00001
        assert abs(camera.position.y-camera.look.y-offset[1]) < 0.00001
        assert camera.position.z-camera.look.z == offset[2]
        assert camera.translations == 1 and not camera.released
        checked += 1

for width, height in ((7200, 4680), (8640, 6480)):
    for aliasX in xrange(-3, 4):
        for aliasY in xrange(-3, 4):
            oldX, oldY, newX, newY = 270, -990, -1170, 630
            camera = Camera((oldX+12.25+aliasX*width, oldY-47.5+aliasY*height, 94), (90, -1507, 979))
            scope['translateViewportCamera']((oldX, oldY, newX, newY, width, height))
            assert abs(camera.look.x-newX-12.25) < 0.00001
            assert abs(camera.look.y-newY+47.5) < 0.00001
            assert camera.look.z == 94
            assert camera.translations == 1 and not camera.released
            checked += 1
print 'PASS Python 2.4:', checked, 'full scene rebases retain fractional position across positive/negative ring aliases, real polar cases and non-wrapping axes'


# InitGraphics may reset orientation, zoom and the local camera center when
# the native non-wrapping pole changes to/from an interior ring.
class RefreshCamera(Camera):
    def GetCurrentPosition(self): return self.position
    def SetCurrentPosition(self, value): self.position = value
    def GetZoom(self): return self.zoom
    def SetZoom(self, value): self.zoom = value
    def GetBasePitch(self): return self.pitch
    def SetBasePitch(self, value): self.pitch = value
    def GetBaseTurn(self): return self.turn
    def SetBaseTurn(self, value): self.turn = value

for look in ((90, 555.392822, 64), (720.2358, 1421.2969, 93), (90, -2242.4731, 93)):
    camera = RefreshCamera(look, (90, -1507, 979))
    camera.zoom, camera.pitch, camera.turn = .502461493, .17, -.32
    scope['cacheViewportCamera']()
    # Model the host reset, preserving the camera's direction vector separately.
    camera.look = Point(0, 0, 0)
    camera.position = Point(89.9375, -1507.5148, 979.4453)
    camera.destination = Point(89.9375, -1507.5148, 979.4453)
    camera.zoom, camera.pitch, camera.turn = 1.0, 0, 0
    scope['restoreViewportCamera']()
    assert abs(camera.look.x-look[0]) < .00001 and abs(camera.look.y-look[1]) < .00001
    assert camera.look.z == look[2]
    assert (camera.position.x, camera.position.y, camera.position.z) == (look[0]+90, look[1]-1507, look[2]+979)
    assert (camera.zoom, camera.pitch, camera.turn) == (.502461493, .17, -.32)
    assert scope['g_viewportCamera'] is None
    before = camera.translations
    scope['restoreViewportCamera']()
    assert camera.translations == before
print 'PASS Python 2.4: bounds refresh restores fractional camera center, zoom, pitch and turn exactly once'
