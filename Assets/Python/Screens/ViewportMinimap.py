"""Draw the active map independently of the local 3D viewport."""

import struct
import time
import math

from CvPythonExtensions import CyArtFileMgr, CyEngine, CyGlobalContext, CyInterface, HitTestTypes, WidgetTypes, Win32


MAP = "ViewportMinimapMap"
OUTLINE = "ViewportMinimapOutline"
CLICK = "ViewportMinimapClick"
BACKGROUND = "ViewportMinimapBackground"
WATER_FOG_FLAG = 0x8000


def fitMap(frame, mapWidth, mapHeight):
	left, top, width, height = frame
	drawWidth = min(width, max(1, height * mapWidth // mapHeight))
	return (left + (width - drawWidth) // 2, top, drawWidth, height)


def sampleIndex(index, sourceSize, targetSize):
	if sourceSize <= 1:
		return (targetSize - 1) // 2
	last = sourceSize - 1
	return (index * (targetSize - 1) + last // 2) // last


def plotAtPoint(rect, width, height, mouseX, mouseY):
	left, top, drawWidth, drawHeight = rect
	x, y = mouseX - left, mouseY - top
	if 0 <= x < drawWidth and 0 <= y < drawHeight:
		return (sampleIndex(x, drawWidth, width), height - 1 - sampleIndex(y, drawHeight, height))


def projectPlot(rect, width, height, x, y):
	left, top, drawWidth, drawHeight = rect
	return (left + sampleIndex(x, width, drawWidth),
		top + sampleIndex(height - 1 - y, height, drawHeight))


def viewportRectangles(rect, width, height, originX, originY, spanX, spanY):
	"""Return each screen rectangle for a viewport, including across map seams."""
	left, top, drawWidth, drawHeight = rect

	def ranges(origin, span, length):
		if span >= length:
			return [(0, length)]
		end = origin + span
		if end > length:
			return [(origin, length), (0, end - length)]
		return [(origin, end)]

	return [(left + x0 * drawWidth // width, top + (height - y1) * drawHeight // height,
		left + (x1 * drawWidth + width - 1) // width - 1,
		top + ((height - y0) * drawHeight + height - 1) // height - 1)
		for x0, x1 in ranges(originX, spanX, width)
		for y0, y1 in ranges(originY, spanY, height)]


def cameraRectangles(rect, width, height, bounds, wrapX, wrapY):
	if bounds is None:
		return []
	def ranges(lo, hi, size, wraps):
		if not wraps:
			lo, hi = max(0.0, lo), min(float(size), hi)
			if lo >= hi: return []
			return [(lo, hi)]
		span = hi - lo
		if span <= 0: return []
		if span >= size: return [(0, size)]
		lo %= size
		if lo + span > size: return [(lo, size), (0, lo + span - size)]
		return [(lo, lo + span)]
	left, top, drawWidth, drawHeight = rect
	result = []
	for x0, x1 in ranges(bounds[0], bounds[2], width, wrapX):
		for y0, y1 in ranges(bounds[1], bounds[3], height, wrapY):
			a = min(drawWidth - 1, int(math.floor(x0 * drawWidth / width)))
			b = min(drawHeight - 1, int(math.floor((height - y1) * drawHeight / height)))
			c = max(a, min(drawWidth - 1, int(math.ceil(x1 * drawWidth / width)) - 1))
			d = max(b, min(drawHeight - 1, int(math.ceil((height - y0) * drawHeight / height)) - 1))
			result.append((left + a, top + b, left + c, top + d))
	return result


class ViewportMinimap:
	def __init__(self):
		self.gc = CyGlobalContext()
		self.frame = None
		self.rect = None
		self.context = None
		self.visible = False
		self.pixels = None
		self.rows = {}
		self.waterShades = {}
		self.outline = None
		self.camera = None
		self.lineCount = 0
		self.edgeCount = 0
		self.pending = None
		self.refreshAt = 0.0
		self.refreshOutlineAt = 0.0
		self.cameraBounds = None
		self.cameraStamp = None
		self.sampleCameraAt = 0.0
		self.hiddenSelectionCursor = None
		self.renderEpoch = None
		self.retryAt = 0.0

	def updateSelectionCursor(self):
		if not Win32.isRenderWindowReady():
			return
		game = self.gc.getGame()
		if not game.isFinalInitialized():
			return
		mapId = game.getCurrentMap()
		hide = False
		if mapId >= 0:
			world = self.gc.getMapByIndex(mapId)
			# Do not restore the old circle while its scene is being replaced.
			if world.isMidSwitch() or world.hasPendingMinimapNavigation():
				return
			unit = CyInterface().getHeadSelectedUnit()
			hide = (world.viewportsEnabled() and unit
				and not world.isInViewport(unit.getX(), unit.getY()))
		engine = CyEngine()
		if hide:
			if self.hiddenSelectionCursor is None:
				self.hiddenSelectionCursor = engine.getSelectionCursorVisibility()
			if engine.getSelectionCursorVisibility():
				engine.setSelectionCursorVisibility(False)
		elif self.hiddenSelectionCursor is not None:
			# A native return-to-unit click may restore the visibility flag before
			# the replacement scene has its selection circle. Force a visibility
			# transition once on return, rather than relying on an already-true flag.
			if self.hiddenSelectionCursor:
				engine.setSelectionCursorVisibility(False)
			engine.setSelectionCursorVisibility(self.hiddenSelectionCursor)
			self.hiddenSelectionCursor = None

	def configure(self, screen, frame):
		if self.rect:
			for name in (CLICK, OUTLINE, MAP, BACKGROUND):
				screen.deleteWidget(name)
		self.rect = self.context = self.pending = None
		self.cameraBounds = self.cameraStamp = None
		self.sampleCameraAt = 0.0
		self.refreshAt = 0.0
		self.frame = frame
		self.visible = False

	def hide(self, screen):
		if self.visible:
			for name in (CLICK, OUTLINE, MAP, BACKGROUND):
				screen.hide(name)
			self.visible = False

	def create(self, screen, rect):
		self.rect = rect
		self.pixels = self.outline = self.camera = None
		self.rows = {}
		self.waterShades = {}
		self.lineCount = 0
		self.edgeCount = 0
		self.refreshOutlineAt = 0.0
		x, y, width, height = rect
		art = CyArtFileMgr()
		black = art.getInterfaceArtInfo("INTERFACE_BLACK").getPath()
		transparent = art.getInterfaceArtInfo("INTERFACE_BUTTON_NULL").getPath()
		frameX, frameY, frameWidth, frameHeight = self.frame
		screen.addDDSGFC(BACKGROUND, black, frameX, frameY, frameWidth, frameHeight,
			WidgetTypes.WIDGET_GENERAL, -1, -1)
		screen.addDrawControl(MAP, transparent, x, y, width, height, WidgetTypes.WIDGET_GENERAL, -1, -1)
		screen.addDrawControl(OUTLINE, transparent, x, y, width, height, WidgetTypes.WIDGET_GENERAL, -1, -1)
		# Mark the full map even where the northernmost rows are entirely black.
		edge = self.gc.getInfoTypeForString("COLOR_DARK_GREY")
		right, bottom = width - 1, height - 1
		screen.addLineGFC(MAP, "ViewportMinimapNorth", 0, 0, right, 0, edge)
		screen.addLineGFC(MAP, "ViewportMinimapSouth", 0, bottom, right, bottom, edge)
		screen.addLineGFC(MAP, "ViewportMinimapWest", 0, 0, 0, bottom, edge)
		screen.addLineGFC(MAP, "ViewportMinimapEast", right, 0, right, bottom, edge)
		for name in (BACKGROUND, MAP, OUTLINE):
			screen.setHitTest(name, HitTestTypes.HITTEST_NOHIT)
		screen.setImageButton(CLICK, transparent, frameX, frameY, frameWidth, frameHeight,
			WidgetTypes.WIDGET_GENERAL, -1, -1)
		screen.setHitTest(CLICK, HitTestTypes.HITTEST_SOLID)
		for name in (CLICK, OUTLINE, MAP, BACKGROUND):
			screen.hide(name)

	def update(self, screen, show):
		if not Win32.isRenderWindowReady():
			return
		epoch = Win32.getRenderWindowEpoch()
		if epoch != self.renderEpoch:
			self.renderEpoch = epoch
			self.visible = False
			self.refreshAt = self.refreshOutlineAt = self.sampleCameraAt = 0.0
			self.cameraBounds = self.cameraStamp = None
		if time.clock() < self.retryAt:
			return
		try:
			self.updateReady(screen, show)
		except RuntimeError:
			# A failed native widget call must not abort core HUD initialization.
			# Recreate the partial overlay on a later ready frame, outside this call.
			self.visible = False
			self.context = None
			self.retryAt = time.clock() + 0.25
			print("ViewportMinimap: native UI call failed; retrying after HUD recovery")

	def updateReady(self, screen, show):
		if not self.frame or not show:
			self.hide(screen)
			return
		game = self.gc.getGame()
		mapId = game.getCurrentMap()
		team = game.getActiveTeam()
		if mapId < 0 or team < 0:
			self.hide(screen)
			return
		world = self.gc.getMapByIndex(mapId)
		# Scene setup pumps redraw callbacks before the native HUD is ready.
		if world.isMidSwitch():
			return
		if not world.plotsInitialized() or not world.viewportsEnabled():
			self.hide(screen)
			return
		width, height = world.getGridWidth(), world.getGridHeight()
		if width <= 0 or height <= 0:
			self.hide(screen)
			return
		context = (mapId, team, width, height)
		if context != self.context:
			frame = self.frame
			self.configure(screen, frame)
			# Geometry depends only on the full map and HUD frame.
			self.create(screen, fitMap(frame, width, height))
			self.context = context
		now = time.clock()
		if now >= self.refreshAt:
			data = world.getViewportMinimapColors(team)
			self.refreshAt = now + 0.5
			if len(data) != 2 * width * height:
				self.hide(screen)
				return
			if data != self.pixels:
				self.drawRaster(screen, width, height, data)
				self.pixels = data
		if self.pixels is None:
			return
		if self.pending and (now >= self.pending[2] and not world.hasPendingMinimapNavigation()):
			self.pending = None
		if now >= self.refreshOutlineAt and not world.isMidSwitch():
			self.drawOutline(screen, world, width, height)
			self.refreshOutlineAt = now + 0.1
		if not self.visible:
			for name in (BACKGROUND, MAP, OUTLINE, CLICK):
				screen.moveToFront(name)
				screen.show(name)
			self.visible = True

	def drawRaster(self, screen, width, height, data):
		drawWidth, drawHeight = self.rect[2:]
		colors = struct.unpack("<%dH" % (width * height), data)
		black = self.gc.getInfoTypeForString("COLOR_BLACK")
		city = self.gc.getInfoTypeForString("COLOR_WHITE")
		fogCity = self.gc.getInfoTypeForString("COLOR_LIGHT_GREY")
		# addLineGFC ignores palette alpha in the EXE. Opaque 50%-blue textures
		# retain water hue without black scanlines or changing the XML palette.
		coast = self.gc.getInfoTypeForString("COLOR_STEELBLUE_4")
		# Keep city markers even when multiple plots share a HUD pixel.
		markers = {}
		for index, color in enumerate(colors):
			if color == city or color == fogCity:
				x, y = projectPlot((0, 0, drawWidth, drawHeight), width, height, index % width, index // width)
				key = (x, y)
				if color == city or key not in markers:
					markers[key] = color
		columns = [sampleIndex(x, drawWidth, width) for x in xrange(drawWidth)]
		for y in xrange(drawHeight):
			base = (height - 1 - sampleIndex(y, drawHeight, height)) * width
			row = tuple(markers.get((x, y), colors[base + columns[x]]) for x in xrange(drawWidth))
			prior, count = self.rows.get(y, (None, 0))
			if row == prior:
				continue
			prefix = "ViewportMinimapRow%dRun" % y
			for i in xrange(count):
				screen.removeLineGFC(MAP, prefix + str(i))
			for i in xrange(self.waterShades.get(y, 0)):
				screen.deleteWidget(prefix + "Shade" + str(i))
			start = count = shades = 0
			while start < drawWidth:
				color = row[start]
				end = start + 1
				while end < drawWidth and row[end] == color:
					end += 1
				if color != black:
					screen.addLineGFC(MAP, prefix + str(count), start, y, end, y, color & ~WATER_FOG_FLAG)
					count += 1
					if color & WATER_FOG_FLAG:
						texture = "Ocean"
						if (color & ~WATER_FOG_FLAG) == coast:
							texture = "Coast"
						name = prefix + "Shade" + str(shades)
						screen.addDDSGFCAt(name, MAP, "Art/Interface/ViewportMinimap/WaterFog" + texture + ".dds",
							start, y, end - start, 1, WidgetTypes.WIDGET_GENERAL, -1, -1, False)
						screen.setHitTest(name, HitTestTypes.HITTEST_NOHIT)
						shades += 1
				start = end
			self.rows[y] = (row, count)
			self.waterShades[y] = shades

	def sampleCamera(self):
		if not Win32.isRenderWindowReady():
			return
		if not self.visible or self.context is None:
			return
		now = time.clock()
		if now < self.sampleCameraAt:
			return
		self.sampleCameraAt = now + 0.1
		game = self.gc.getGame()
		if (game.getCurrentMap(), game.getActiveTeam()) != self.context[:2]:
			self.cameraBounds = self.cameraStamp = None
			return
		world = self.gc.getMapByIndex(self.context[0])
		self.cameraBounds = None
		if hasattr(world, "getMinimapCameraBounds"):
			bounds = tuple(world.getMinimapCameraBounds())
			if len(bounds) == 4:
				self.cameraBounds = bounds
		self.cameraStamp = tuple(world.getViewportMinimapView()[:4])

	def drawOutline(self, screen, world, width, height):
		x, y, spanX, spanY, cameraX, cameraY = world.getViewportMinimapView()
		bounds = self.cameraBounds
		if self.cameraStamp != (x, y, spanX, spanY):
			bounds = None
		self.drawCamera(screen, width, height, cameraX, cameraY)
		drawWidth, drawHeight = self.rect[2:]
		raster = (0, 0, drawWidth, drawHeight)
		outline = (bounds, self.pending)
		if self.outline == outline:
			return
		self.outline = outline
		for i in xrange(self.lineCount):
			screen.removeLineGFC(OUTLINE, "ViewportMinimapOutlineLine%d" % i)
		for i in xrange(self.edgeCount):
			screen.deleteWidget("ViewportMinimapOutlineEdge%d" % i)
		self.edgeCount = 0
		lines = []
		left, top = self.rect[:2]
		white = self.gc.getInfoTypeForString("COLOR_WHITE")
		for x0, y0, x1, y1 in cameraRectangles(self.rect, width, height, bounds, world.isWrapX(), world.isWrapY()):
			x0, y0, x1, y1 = x0 - left, y0 - top, x1 - left, y1 - top
			lines.extend([(x0, y0, x1, y0, white), (x1, y0, x1, y1, white),
				(x1, y1, x0, y1, white), (x0, y1, x0, y0, white)])
			# Line palette alpha is ignored by the EXE; a translucent DDS gives
			# the white core a softer inner edge without enlarging the footprint.
			if x1 - x0 >= 3 and y1 - y0 >= 3:
				edges = [(x0 + 1, y0 + 1, x1 - x0 - 1, 1),
					(x0 + 1, y1 - 1, x1 - x0 - 1, 1)]
				if y1 - y0 >= 4:
					edges.extend([(x0 + 1, y0 + 2, 1, y1 - y0 - 3),
						(x1 - 1, y0 + 2, 1, y1 - y0 - 3)])
				for edgeX, edgeY, edgeWidth, edgeHeight in edges:
					name = "ViewportMinimapOutlineEdge%d" % self.edgeCount
					screen.addDDSGFCAt(name, OUTLINE, "Art/Interface/ViewportMinimap/CameraEdge.dds",
						edgeX, edgeY, edgeWidth, edgeHeight, WidgetTypes.WIDGET_GENERAL, -1, -1, False)
					screen.setHitTest(name, HitTestTypes.HITTEST_NOHIT)
					self.edgeCount += 1

		if self.pending:
			x, y = projectPlot(raster, width, height, self.pending[0], self.pending[1])
			yellow = self.gc.getInfoTypeForString("COLOR_YELLOW")
			lines.extend([(max(0, x - 3), y, min(drawWidth - 1, x + 3), y, yellow),
				(x, max(0, y - 3), x, min(drawHeight - 1, y + 3), yellow)])
		for i, (x0, y0, x1, y1, color) in enumerate(lines):
			screen.addLineGFC(OUTLINE, "ViewportMinimapOutlineLine%d" % i, x0, y0, x1, y1, color)
		self.lineCount = len(lines)

	def drawCamera(self, screen, width, height, x, y):
		drawWidth, drawHeight = self.rect[2:]
		camera = None
		if x >= 0 and 0 <= y < height:
			camera = projectPlot((0, 0, drawWidth, drawHeight), width, height, x, y)
		if camera == self.camera:
			return
		if self.camera is not None:
			screen.removeLineGFC(OUTLINE, "ViewportMinimapCameraX")
			screen.removeLineGFC(OUTLINE, "ViewportMinimapCameraY")
		self.camera = camera
		if camera is not None:
			x, y = camera
			color = self.gc.getInfoTypeForString("COLOR_WHITE")
			screen.addLineGFC(OUTLINE, "ViewportMinimapCameraX", max(0, x - 2), y, min(drawWidth - 1, x + 2), y, color)
			screen.addLineGFC(OUTLINE, "ViewportMinimapCameraY", x, max(0, y - 2), x, min(drawHeight - 1, y + 2), color)

	def click(self, screen, x, y):
		if not self.visible:
			return 0
		game = self.gc.getGame()
		mapId, team, width, height = self.context
		if mapId != game.getCurrentMap() or team != game.getActiveTeam():
			return 0
		target = plotAtPoint(self.rect, width, height, x, y)
		if target is None:
			return 1
		world = self.gc.getMapByIndex(mapId)
		if world.navigateFromMinimap(*target):
			self.pending = (target[0], target[1], time.clock() + 0.5)
			self.drawOutline(screen, world, width, height)
		return 1
