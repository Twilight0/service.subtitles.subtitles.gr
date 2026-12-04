# -*- coding: utf-8 -*-
"""
Kodi environment mock and harness for the Subtitles.gr test suite.

Everything real is real: tulip, netclient, parsers (domparsers), unicache
(pickled) and fuzzywuzzy are loaded from the local libraries repository, so
the provider code under test is the code that ships. Only Kodi's own C
bindings are mocked, because they do not exist outside Kodi.
"""

import os
import sys
import types
import tempfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

# tulip.init reads sys.argv, which belongs to the test runner here.
tulip_init = types.ModuleType('tulip.init')
tulip_init.syshandle = 1
tulip_init.sysaddon = 'service.subtitles.subtitles.gr'
tulip_init.params = {'action': None}
tulip_init.__all__ = ['syshandle', 'sysaddon', 'params']
sys.modules['tulip.init'] = tulip_init

TEST_PROFILE = os.path.join(tempfile.gettempdir(), 'subtitles_gr_test_profile')
os.makedirs(os.path.join(TEST_PROFILE, 'cache'), exist_ok=True)

TEST_TEMP = os.path.join(tempfile.gettempdir(), 'subtitles_gr_test_temp')
os.makedirs(TEST_TEMP, exist_ok=True)


def make_mod(name, **attrs):

    module = types.ModuleType(name)
    module.__all__ = list(attrs.keys())

    for key, value in attrs.items():
        setattr(module, key, value)

    return module


class MockStat:

    '''The cache layer asks the file system about its cache files.'''

    def __init__(self, path):

        self.path = path

    def st_mtime(self):

        try:
            return os.path.getmtime(self.path)
        except Exception:
            return 0

    def st_size(self):

        try:
            return os.path.getsize(self.path)
        except Exception:
            return 0


class MockAddon:

    '''A Kodi add-on whose settings can be seeded by the tests.'''

    DEFAULTS = {
        'timeout': '30',
        'sorting': '',
        'cache': 'true',
        'queries': 'false',
        'translate': 'false',
        'keep_subs': 'false',
        'subtitles': 'true',
        'tvsubtitlesgr': 'true',
        'subztv': 'true',
        's4f': 'true',
        's4f_series': 'true',
        'yifi': 'true',
        'tvsubs': 'true',
        'moviesubs': 'true',
        'subdl': 'true',
        'addic7ed': 'true',
        'sync_probability': '80',
        's4f.session': '',
        's4f.capture_token': '',
        's4f.capture_port': '',
    }

    def __init__(self, id=None):

        self.id = id or 'service.subtitles.subtitles.gr'
        self._settings = dict(self.DEFAULTS)

    def getAddonInfo(self, attr):

        if attr == 'version':
            return '4.4.0'
        if attr == 'name':
            return 'Subtitles.gr'
        if attr == 'path':
            return REPO_ROOT
        if attr == 'profile':
            return TEST_PROFILE
        if attr == 'id':
            return self.id

        return '/tmp'

    def getSetting(self, key):
        return self._settings.get(key, '')

    def setSetting(self, key, value):
        self._settings[key] = str(value)

    def getLocalizedString(self, id):
        return 'str_{0}'.format(id)


def _translate_special_path(path):

    if not isinstance(path, str):
        return path

    if path.startswith('special://temp'):
        return path.replace('special://temp', TEST_TEMP, 1)
    if path.startswith('special://profile') or path.startswith('special://masterprofile'):
        return path.replace('special://profile', TEST_PROFILE, 1).replace(
            'special://masterprofile', TEST_PROFILE, 1)
    if path.startswith('special://home'):
        return path.replace('special://home', os.path.dirname(REPO_ROOT), 1)

    return path


sys.modules['xbmc'] = make_mod(
    'xbmc',
    LOGINFO=1, LOGERROR=2, LOGWARNING=3, LOGNOTICE=4, LOGDEBUG=5,
    log=lambda *a, **k: None,
    translatePath=_translate_special_path,
    getInfoLabel=lambda label: 'Greek' if 'Language' in label else '',
    getCondVisibility=lambda condition: True,
    executeJSONRPC=lambda command: '{}',
    Keyboard=object,
    sleep=lambda ms: None,
    executebuiltin=lambda *a: None,
    getSkinDir=lambda: 'skin.estuary',
    Player=object,
    Monitor=lambda: make_mod('Monitor', waitForAbort=lambda seconds: False,
                             abortRequested=lambda: False),
    getCleanMovieTitle=lambda title: title,
    getRegion=lambda region: '',
    VideoStreamDetail=object,
)

class MockWindowXMLDialog:

    '''Base class for the add-on's own window dialogs.'''

    def __init__(self, *args, **kwargs):

        self.closed = False

    def doModal(self):
        return None

    def show(self):
        return None

    def close(self):
        return None

    def getControl(self, control_id):
        raise RuntimeError('no controls outside Kodi')

    def setProperty(self, key, value):
        return None

    def getProperty(self, key):
        return ''


sys.modules['xbmcgui'] = make_mod(
    'xbmcgui',
    Dialog=lambda: make_mod(
        'Dialog',
        notification=lambda *a, **k: None,
        ok=lambda *a, **k: None,
        select=lambda *a, **k: -1,
        browse=lambda *a, **k: '',
        browseSingle=lambda *a, **k: '',
    ),
    DialogProgress=lambda: make_mod('DialogProgress', create=lambda *a, **k: None,
                                     update=lambda *a, **k: None, iscanceled=lambda: False),
    DialogProgressBG=lambda: make_mod('DialogProgressBG'),
    Window=lambda id: make_mod('Window', getProperty=lambda k: '', setProperty=lambda k, v: None),
    WindowDialog=lambda: make_mod('WindowDialog'),
    WindowXMLDialog=MockWindowXMLDialog,
    ControlButton=object,
    ControlImage=object,
    ControlLabel=object,
    ControlEdit=object,
    INPUT_ALPHANUM=0,
    INPUT_PASSWORD=1,
    ALPHANUM_HIDE_INPUT=2,
    INPUT_DATE=3,
    INPUT_TIME=4,
    PASSWORD_VERIFY=1,
    ListItem=lambda *a, **k: make_mod(
        'ListItem',
        setProperty=lambda *a: None,
        setInfo=lambda *a: None,
        setArt=lambda *a: None,
    ),
)

sys.modules['xbmcplugin'] = make_mod(
    'xbmcplugin',
    addDirectoryItem=lambda *a, **k: True,
    addDirectoryItems=lambda *a, **k: True,
    endOfDirectory=lambda *a, **k: True,
    setContent=lambda *a, **k: None,
    setProperty=lambda *a, **k: None,
    setPluginCategory=lambda *a, **k: None,
    setResolvedUrl=lambda *a, **k: None,
    addSortMethod=lambda *a, **k: None,
)

sys.modules['xbmcvfs'] = make_mod(
    'xbmcvfs',
    File=open,
    Stat=MockStat,
    mkdir=lambda path: os.makedirs(path, exist_ok=True),
    mkdirs=lambda path: os.makedirs(path, exist_ok=True),
    delete=lambda path: None,
    rmdir=lambda path: None,
    listdir=lambda path: ([], []),
    exists=os.path.exists,
    copy=lambda *a: True,
    rename=os.rename,
    makeLegalFilename=lambda name: name,
    translatePath=_translate_special_path,
)

sys.modules['xbmcaddon'] = make_mod('xbmcaddon', Addon=MockAddon)

# Real dependencies, from the local libraries repository.
LIBS = '/home/twilight/Development/repository.twilight0.libs/addons_dir'

ADDON_PATHS = [
    os.path.join(LIBS, 'script.module.tulip', 'resources', 'lib'),
    os.path.join(LIBS, 'script.module.netclient', 'resources', 'lib'),
    os.path.join(LIBS, 'script.module.parsers', 'resources', 'lib'),
    os.path.join(LIBS, 'script.module.unicache', 'resources', 'lib'),
    os.path.join(LIBS, 'script.module.fuzzywuzzy', 'resources', 'lib'),
]

for path in ADDON_PATHS:

    if os.path.exists(path) and path not in sys.path:
        sys.path.insert(0, path)


def provider(name):
    '''Returns a fresh provider instance by its module attribute name.'''

    from resources.lib.providers import (
        addic7ed, moviesubs, s4f, subdl, subtitlesgr, subztv, tvsubtitlesgr, tvsubs, yifi
    )

    modules = {
        'addic7ed': addic7ed.Addic7ed,
        'moviesubs': moviesubs.Moviesubs,
        's4f': s4f.S4f,
        'subdl': subdl.Subdl,
        'subtitlesgr': subtitlesgr.Subtitlesgr,
        'subztv': subztv.Subztv,
        'tvsubtitlesgr': tvsubtitlesgr.Tvsubtitlesgr,
        'tvsubs': tvsubs.Tvsubs,
        'yifi': yifi.Yifi,
    }

    return modules[name]()


def wait(seconds=1.0):

    '''Small sleep, for sites that dislike bursts of requests.'''

    import time

    time.sleep(seconds)
