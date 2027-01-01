# -*- coding: utf-8 -*-

'''
    Subtitles.gr Addon
    Author Twilight0

    Downloading a file and getting the subtitle out of it, for every provider.

    SPDX-License-Identifier: GPL-3.0-only
    See LICENSES/GPL-3.0-only for more information.
'''

import hashlib
import re
import zipfile

from http.client import HTTPException
from io import BytesIO
from urllib.error import HTTPError
from urllib.parse import quote

from resources.lib.utils.tools import pick
from tulip import kodi as control
from tulip.log import log as log_debug


# The kinds Kodi can show. The first group wins when an archive holds both.
TEXT_SUBS = ('.srt', '.sub')
STYLED_SUBS = ('.ass', '.ssa')

# Answers that can be different a moment later. A missing file (404) is not.
PASSING_ERRORS = (403, 408, 500, 502, 503, 504)
PAUSE = 2000


class NotASubtitle(Exception):

    '''Raised when a site answers with something that holds no subtitle.'''


def is_page(data):

    '''True when a site sent a web page (an error, a check) instead of a file.'''

    start = data[:1000].lstrip(b'\xef\xbb\xbf \t\r\n').lower()

    return start.startswith((b'<!doctype', b'<html', b'<head', b'<?xml'))


def fetch(read, only_dropped=False):

    '''
    Calls read() and returns what it gives, with one more try after a short
    pause when the site refused, timed out or sent a web page: one bad answer
    should not cost the user the download.

    only_dropped is for the pages that lead to the file. They are web pages, and
    a refusal (403) there is not asked about twice.
    '''

    for last in (False, True):

        try:

            data = read()

            if only_dropped or not is_page(data):
                return data

            problem = NotASubtitle('the site sent a web page instead of the file')

        except HTTPError as e:

            if e.code not in PASSING_ERRORS or (only_dropped and e.code == 403):
                raise

            problem = e

        except (HTTPException, OSError) as e:

            # URLError, timeouts and dropped connections are all OSErrors
            problem = e

        if last:
            raise problem

        log_debug('Download failed, trying once more: {0}'.format(problem))
        control.sleep(PAUSE)


def steady(read):

    '''fetch() for a page on the way to the file.'''

    return fetch(read, only_dropped=True)


def subtitles(names):

    '''The subtitle files among these names, whatever case they are written in.'''

    names = [
        i for i in names
        if '__MACOSX' not in i and not _base(i).startswith('.')
    ]

    return [i for i in names if i.lower().endswith(TEXT_SUBS)] or [
        i for i in names if i.lower().endswith(STYLED_SUBS)
    ]


def _base(name):

    return name.replace('\\', '/').rpartition('/')[2]


def to_utf8(data):

    '''
    Older Greek subtitles are in windows-1253, which Kodi shows as strange
    letters unless it is set to Greek. Anything already in Unicode, or not
    Greek, is left alone.
    '''

    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        return data

    try:
        data.decode('utf-8')
        return data
    except UnicodeDecodeError:
        pass

    text = data.decode('cp1253', errors='replace')
    letters = [i for i in text if i.isalpha()]
    greek = [i for i in letters if '\u0370' <= i <= '\u03ff']

    # English and French texts hold a few such bytes too: they stay as they are
    return text.encode('utf-8') if len(greek) * 4 > len(letters) else data


def _text_kind(data):

    '''The extension for a file that is the subtitle itself, or None.'''

    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        start = data[:2000].decode('utf-16', errors='replace')
    else:
        start = data[:1000].decode('latin-1').lstrip('\xef\xbb\xbf')

    if '[Script Info]' in start:
        return '.ass'

    if '-->' in start:
        return '.srt'

    return '.sub' if re.match(r'\s*\{\d+\}\{\d+\}', start) else None


def save(path, name, data):

    '''
    Writes the subtitle straight into path. Only the file's own name is used: a
    folder in an archive is not needed, and a name made to point elsewhere
    cannot leave path.
    '''

    target = control.join(path, re.sub(r'[\\/:*?"<>|]', '_', _base(name)))

    with open(target, 'wb') as subFile:
        subFile.write(to_utf8(data))

    return target


def unzip(path, data, nested=True):

    '''Saves the subtitle the user wants out of a zip and returns its address.'''

    archive = zipfile.ZipFile(BytesIO(data))
    subs = subtitles(archive.namelist())

    if subs:

        chosen = pick(subs)

        return save(path, chosen, archive.read(chosen))

    inner = [i for i in archive.namelist() if i.lower().endswith(('.zip', '.rar'))]

    if not inner or not nested:
        raise NotASubtitle('no subtitles inside archive')

    data = archive.read(pick(inner))

    return unzip(path, data, nested=False) if zipfile.is_zipfile(BytesIO(data)) else unrar(path, data)


def _inside(address, folder='', depth=0):

    '''Every file in an archive Kodi can list, by its path in there.'''

    folders, names = control.listDir(address + folder)
    found = [folder + i for i in names]

    if depth < 3:
        for i in folders:
            found += _inside(address, folder + i.strip('/') + '/', depth + 1)

    return found


def unrar(path, data):

    '''
    Saves the subtitle out of a rar. Python cannot read one and Kodi's Extract
    only knows zips, so it goes through whichever of Kodi's own add-ons is
    there: vfs.rar or vfs.libarchive.
    '''

    # Kodi remembers an archive's contents by its address, so each has its own
    f = control.join(path, '{0}.rar'.format(hashlib.md5(data).hexdigest()))

    with open(f, 'wb') as subFile:
        subFile.write(data)

    try:

        for scheme in ('rar', 'archive'):

            address = '{0}://{1}/'.format(scheme, quote(f, safe=''))

            try:
                subs = subtitles(_inside(address))
            except Exception as e:
                log_debug('{0} could not be listed: {1}'.format(scheme, e))
                continue

            if not subs:
                continue

            chosen = pick(subs)
            source = control.openFile(address + chosen)

            try:
                return save(path, chosen, bytes(source.readBytes()))
            finally:
                source.close()

    finally:

        control.deleteFile(f)

    raise NotASubtitle('Kodi could not open the archive; a rar needs vfs.rar or vfs.libarchive')


def unpack(path, filename, data):

    '''The subtitle in a downloaded file: a zip, a rar or the text itself.'''

    if is_page(data):
        raise NotASubtitle('the site sent a web page instead of the file')

    if zipfile.is_zipfile(BytesIO(data)):
        return unzip(path, data)

    # a rar that is not compressed reads like the subtitle in it
    kind = None if data.startswith(b'Rar!') else _text_kind(data)

    if kind:
        return save(path, re.sub(r'\.\w{3}$', '', filename) + kind, data)

    return unrar(path, data)
