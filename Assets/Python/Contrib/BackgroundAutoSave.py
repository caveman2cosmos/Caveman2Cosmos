"""Native V4 autosaves: immutable capture, bounded FIFO, one zlib worker."""
import os
import time
import subprocess
import struct

_bridge = None
_worker = None
_session = None
_sequence = 0
_unavailable = False
_reported = False
_ini_cache = None
_last_stats = None
QUEUE_CAPACITY = 4


def _report(message):
    global _reported
    print u'Background autosave: ' + unicode(message)
    if not _reported:
        _reported = True
        from CvPythonExtensions import CyInterface
        CyInterface().addImmediateMessage(unicode(message), '')


def _settings():
    global _ini_cache
    import ConfigParser
    import SystemPaths
    if not hasattr(SystemPaths, 'userDir'):
        SystemPaths.init()
    user = SystemPaths.userDir
    if not isinstance(user, unicode):
        user = user.decode('utf-8')
    path = os.path.join(user, 'CivilizationIV.ini')
    stamp = os.path.getmtime(path)
    if _ini_cache is None or _ini_cache[:2] != (path, stamp):
        config = ConfigParser.ConfigParser()
        config.read(path)
        section = None
        for name in config.sections():
            if config.has_option(name, 'AutoSaveInterval') and config.has_option(name, 'MaxAutoSaves'):
                section = name
                break
        if section is None:
            raise RuntimeError('Native autosave settings were not found')
        _ini_cache = (path, stamp, config.getint(section, 'AutoSaveInterval'),
                      config.getint(section, 'MaxAutoSaves'))
    return user, _ini_cache[2], _ini_cache[3]


def _pending():
    return [name for name in os.listdir(_session) if name.endswith('.job')]


def _healthy():
    if _worker.poll() is not None:
        raise RuntimeError('The save worker stopped; pending snapshots remain in ' + _session)
    if [name for name in os.listdir(_session) if name.endswith('.failed')]:
        raise RuntimeError('A background save failed; previous save preserved, snapshot retained in ' + _session)


def poll(argsList):
    global _unavailable
    if _worker is not None and not _unavailable:
        try:
            _healthy()
        except Exception, error:
            _unavailable = True
            _report(unicode(error))


def _start(directory):
    global _bridge, _session, _worker
    import imp
    import SystemPaths
    import tempfile
    module = os.path.join(SystemPaths.modDir, 'Assets', 'Python', 'Contrib', '_c2c_background_save.pyd')
    _bridge = imp.load_dynamic('_c2c_background_save', module)
    _bridge.install()
    module_dir, engine = _bridge.paths()
    runtime = os.path.abspath(os.path.join(module_dir, '..', '..', 'BackgroundAutoSave'))
    codec = os.path.join(engine, 'zlib12.dll')
    if not os.path.isfile(codec):
        codec = os.path.join(engine, 'zlib1.dll')
    stamp = time.strftime('%Y%m%d-%H%M%S') + '-%d-%d' % (os.getpid(), int(time.clock()*1000))
    # V4 snapshots can exceed a gigabyte. Keep transport on the local temp
    # volume rather than uploading raw spools from a OneDrive save directory.
    _session = tempfile.mkdtemp(prefix='C2C-AutoSave-' + stamp + '-')
    if not isinstance(_session, unicode):
        _session = _session.decode('mbcs')
    output = open(os.path.join(_session, 'worker.log'), 'ab')
    input_file = open(os.devnull, 'rb')
    env = os.environ.copy()
    env['PATH'] = engine.encode('mbcs') + os.pathsep + env.get('PATH', '')
    try:
        _worker = subprocess.Popen([os.path.join(runtime, 'C2CBackgroundSave.exe'),
            _session, str(os.getpid()), codec], stdin=input_file, stdout=output, stderr=output,
            creationflags=0x08004000, env=env)
    finally:
        output.close()
        input_file.close()
    deadline = time.clock() + 15
    while not os.path.isfile(os.path.join(_session, 'ready')):
        _healthy()
        if time.clock() > deadline:
            raise RuntimeError('The background save worker did not start')
        time.sleep(.01)
    ready = open(os.path.join(_session, 'ready'), 'rb')
    try:
        version = ready.read()
    finally:
        ready.close()
    if version != struct.pack('<I', _bridge.protocol_version()):
        raise RuntimeError('Background save bridge and worker protocol versions differ')
    import CvEventInterface
    CvEventInterface.getEventManager().addEventHandler('gameUpdate', poll)


def _submit(game, output, turn, keep):
    global _sequence, _last_stats
    # Backpressure, never replacement/drop: the executing job remains counted.
    while len(_pending()) >= QUEUE_CAPACITY:
        _healthy()
        time.sleep(.01)
    _healthy()
    _sequence += 1
    prefix = os.path.join(_session, '%010d' % _sequence)
    shell = prefix + '.shell'
    _bridge.begin(prefix)
    accepted = False
    try:
        game.saveGame(shell.encode('utf-8'))
        stats = _bridge.finish(shell, output, keep, turn)
        accepted = True
        _last_stats = stats
    finally:
        if not accepted:
            _bridge.abort()
            if os.path.isfile(shell):
                os.remove(shell)


def autoSave(initial):
    global _unavailable
    from CvPythonExtensions import CyGlobalContext, CyGameTextMgr
    game = CyGlobalContext().getGame()
    if _unavailable or game.isGameMultiPlayer():
        return False
    try:
        user, interval, keep = _settings()
        turn = game.getGameTurn()
        if interval <= 0 or keep <= 0 or (not initial and turn % interval):
            return True
        directory = os.path.join(user, 'Saves', 'single', 'auto')
        if not os.path.isdir(directory):
            os.makedirs(directory)
        if _worker is None:
            _start(directory)
        date = CyGameTextMgr().getTimeStr(turn, True)
        for char in u'<>:"/\\|?*\r\n':
            date = date.replace(char, u'_')
        prefix = 'AutoSave_'
        if initial:
            prefix += 'Initial_'
        output = os.path.join(directory, prefix + unicode(turn) + u' - ' + date + u'.CivBeyondSwordSave')
        rotation = keep
        if initial:
            rotation = 0
        _submit(game, output, turn, rotation)
        return True
    except Exception, error:
        _unavailable = True
        _report('Using native autosaves. ' + unicode(error))
        return False
