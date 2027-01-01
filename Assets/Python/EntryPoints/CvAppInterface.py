# Sid Meier's Civilization 4
# Copyright Firaxis Games 2005
#
# CvAppInterface.py
#
# These functions are App Entry Points from C++
# WARNING: These function names should not be changed
# WARNING: These functions can not be placed into a class
#
# No other modules should import this
#
# DONT ADD ANY MORE IMPORTS HERE - Moose
from CvPythonExtensions import *

def AddSign(argsList):
	import EventSigns
	EventSigns.addSign(argsList[0], argsList[1], argsList[2])

def updateCameraSigns(argsList):
	import EventSigns
	EventSigns.updateCameraSigns(*argsList)

def RemoveSign(argsList):
	import EventSigns
	CyEngine().removeSign(argsList[0], argsList[1])
	# Guard gSavedSigns like EventSigns.addSign() does; it is populated at BUG core-init so this is
	# defensive symmetry rather than a currently-reachable case.
	if EventSigns.gSavedSigns is not None:
		EventSigns.gSavedSigns.removeSign(argsList[0], argsList[1])

def initBUG():
	import BugInit
	BugInit.init()

def getAutoSaveUserDirectory():
	import SystemPaths
	return SystemPaths.userDir

# don't make this an event - Moose
def init():
	import sys
	import CvUtil
	sys.stderr = CvUtil.RedirectError()
	sys.excepthook = CvUtil.myExceptHook
	sys.stdout = CvUtil.RedirectDebug()

def onSave():
	import cPickle
	import CvEventInterface
	# if the tutorial is active, it will save out the Shown Messages list
	# Tuple convention is (eventType, <event args>, bDbg, bMultiPlayer, bAlt, bCtrl, bShift, bAllowCheats):
	# BugEventManager.handleEvent peels the trailing 6 as context flags (argsList[-6:]) and dispatches
	# argsList[1:-6]. With no event args that is eventType + 6 flags = 7 elements; one short and the
	# event name itself leaks into self.bDbg.
	return cPickle.dumps(CvEventInterface.onEvent(('OnSave', 0, 0, 0, 0, 0, 0)))

def onLoad(argsList):
	import CvEventInterface
	# The OnLoad event drives load-time reinitialization - onLoadGame (WorldBuilder setLoadedGame,
	# dawn-of-man popups, freePromotions, gameStart) plus ~10 other modules - so it must fire on every
	# load. The pickle in argsList[0] is only the optional custom save payload: decode it when present,
	# but a missing or corrupt blob must drop just the payload, never skip the OnLoad lifecycle.
	data = ""
	if argsList[0]:
		import cPickle
		try:
			data = cPickle.loads(argsList[0])
		except:
			# Corrupt, truncated or foreign-mod-version blob: log and fall back to an empty payload
			# instead of letting UnpicklingError/EOFError escape this DLL entry point.
			import BugUtil
			BugUtil.error("CvAppInterface.onLoad - could not unpickle OnLoad save data; ignoring it")
			data = ""
	# (eventType, dataArg, bDbg, bMultiPlayer, bAlt, bCtrl, bShift, bAllowCheats) = 8 elements;
	# handleEvent dispatches argsList[1:-6], so dataArg needs all 6 trailing flags after it.
	CvEventInterface.onEvent(('OnLoad', data, 0, 0, 0, 0, 0, 0))

# Toffer - This one is called right before the map is seen when starting an new game or loading a save from the main menu.
#	Not called when loading a save from within an active game.
#	Called later than the OnLoad event, but earlier than the GameStart event.
def preGameStart():
	# The "PreGameStart" BUG event is intentionally not fired: the fireEvent call is disabled and no
	# handler is registered for it anywhere in the tree, so firing it would be a no-op. This app entry
	# point just shows the main interface.
	import CvScreensInterface
	CvScreensInterface.showMainInterface()

def recalculateModifiers():
	import CvRandomEventInterface
	CvRandomEventInterface.recalculateModifiers()
	import NativePromotions
	NativePromotions.recalculateModifiers()

def enableNativePromotionsFromLegacySave():
	import NativePromotions
	NativePromotions.enableFromLegacySave()

def onPbemSend(argsList):
	import smtplib, MimeWriter, base64, StringIO

	szToAddr = argsList[0]
	szFromAddr = argsList[1]
	szSubject = argsList[2]
	szPath = argsList[3]
	szFilename = argsList[4]
	szHost = argsList[5]
	szUser = argsList[6]
	szPassword = argsList[7]

	print 'sending e-mail'
	print 'To:', szToAddr
	print 'From:', szFromAddr
	print 'Subject:', szSubject
	print 'Path:', szPath
	print 'File:', szFilename
	print 'Server:', szHost
	print 'User:', szUser

	if not szFromAddr or not szHost:
		print 'host or address empty'
		return 1

	message = StringIO.StringIO()
	writer = MimeWriter.MimeWriter(message)

	writer.addheader('To', szToAddr)
	writer.addheader('From', szFromAddr)
	writer.addheader('Subject', szSubject)
	writer.addheader('MIME-Version', '1.0')
	writer.startmultipartbody('mixed')

	part = writer.nextpart()
	body = part.startbody('text/plain')
	body.write('CIV4 PBEM save attached')

	part = writer.nextpart()
	part.addheader('Content-Transfer-Encoding', 'base64')
	szStartBody = "application/CivBeyondSwordSave; name=%s" % szFilename
	body = part.startbody(szStartBody)
	base64.encode(open(szPath+szFilename, 'rb'), body)

	# finish off
	writer.lastpart()

	# send the mail
	try:
		smtp = smtplib.SMTP(szHost)
		if len(szUser) > 0:
			smtp.login(szUser, szPassword)
		smtp.sendmail(szFromAddr, szToAddr, message.getvalue())
		smtp.quit()
	except smtplib.SMTPAuthenticationError, e:
		CyInterface().addImmediateMessage("Authentication Error: The server didn't accept the username/password combination provided.", "")
		CyInterface().addImmediateMessage("Error %d: %s" % (e.smtp_code, e.smtp_error), "")
		return 1
	except smtplib.SMTPHeloError, e:
		CyInterface().addImmediateMessage("The server refused our HELO reply.", "")
		CyInterface().addImmediateMessage("Error %d: %s" % (e.smtp_code, e.smtp_error), "")
		return 1
	except smtplib.SMTPConnectError, e:
		CyInterface().addImmediateMessage("Error establishing connection.", "")
		CyInterface().addImmediateMessage("Error %d: %s" % (e.smtp_code, e.smtp_error), "")
		return 1
	except smtplib.SMTPDataError, e:
		CyInterface().addImmediateMessage("The SMTP server didn't accept the data.", "")
		CyInterface().addImmediateMessage("Error %d: %s" % (e.smtp_code, e.smtp_error), "")
		return 1
	except smtplib.SMTPRecipientsRefused, e:
		CyInterface().addImmediateMessage("All recipient addresses refused.", "")
		return 1
	except smtplib.SMTPSenderRefused, e:
		CyInterface().addImmediateMessage("Sender address refused.", "")
		CyInterface().addImmediateMessage("Error %d: %s" % (e.smtp_code, e.smtp_error), "")
		return 1
	except smtplib.SMTPResponseException, e:
		CyInterface().addImmediateMessage("Error %d: %s" % (e.smtp_code, e.smtp_error), "")
		return 1
	except smtplib.SMTPServerDisconnected:
		CyInterface().addImmediateMessage("Not connected to any SMTP server", "")
		return 1
	except:
		return 1
	return 0


g_options = None
def getOption(id):
	global g_options
	if g_options is None:
		import BugOptions
		g_options = BugOptions.g_options
	return g_options.getOption(id)

def getOptionBOOL(argsList):
	id, default = argsList
	try:
		option = getOption(id)
		return bool(option.getValue())
	except:
		return default

def getOptionINT(argsList):
	id, default = argsList
	try:
		option = getOption(id)
		return int(option.getValue())
	except:
		return default

def gameExitSave():
	import AutoSave
	AutoSave.autoSave("[Exit]")

def getGlobeCameraZoom():
	return int(CyCamera().GetZoom() * 1000)

g_cameraZoom = None
def cacheCameraZoom():
	global g_cameraZoom
	g_cameraZoom = CyCamera().GetZoom()

def resetCameraZoom():
	if g_cameraZoom is not None:
		CyCamera().SetZoom(g_cameraZoom)

# Referenced by the BtS exe.
def getConsoleMacro(argsList): return ""
