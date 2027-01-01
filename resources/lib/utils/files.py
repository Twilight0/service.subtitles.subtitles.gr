# -*- coding: utf-8 -*-

'''
    Subtitles.gr Addon
    Author Twilight0

    Downloading a file and getting the subtitle out of it, for every provider.

    SPDX-License-Identifier: GPL-3.0-only
    See LICENSES/GPL-3.0-only for more information.
'''

import re
import zipfile

from http.client import HTTPException
from io import BytesIO
from os.path import split as os_split
from urllib.error import HTTPError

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


def fetch(read):

    '''
    Calls read() and returns its bytes, with one more try after a short pause
    when the site refused, timed out or sent a web page: one bad answer should
    not cost the user the download.
    '''

    for last in (False, True):

        try:

            data = read()

            if not is_page(data):
                return data

            problem = NotASubtitle('the site sent a web page instead of the file')

        except HTTPError as e:

            if e.code not in PASSING_ERRORS:
                raise

            problem = e

        except (HTTPException, OSError) as e:

            # URLError, timeouts and dropped connections are all OSErrors
            problem = e

        if last:
            raise problem

        log_debug('Download failed, trying once more: {0}'.format(problem))
        control.sleep(PAUSE)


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


def unzip(path, data, nested=True):

    '''
    Saves the subtitle the user wants out of a zip, straight into path, and
    returns its address. Only the file's own name is used: a folder inside the
    zip is not needed, and a name made to point elsewhere cannot leave path.
    '''

    archive = zipfile.ZipFile(BytesIO(data))
    subs = subtitles(archive.namelist())

    if not subs:

        inner = [i for i in archive.namelist() if i.lower().endswith('.zip')]

        if not inner or not nested:
            raise NotASubtitle('no subtitles inside archive')

        return unzip(path, archive.read(pick(inner)), nested=False)

    chosen = pick(subs)
    target = control.join(path, re.sub(r'[\\/:*?"<>|]', '_', _base(chosen)))

    with open(target, 'wb') as subFile:
        subFile.write(archive.read(chosen))

    return target


def unpack(path, filename, data):

    '''The subtitle in a downloaded file: a zip, a rar (Kodi unpacks it) or the text itself.'''

    if is_page(data):
        raise NotASubtitle('the site sent a web page instead of the file')

    if zipfile.is_zipfile(BytesIO(data)):
        return unzip(path, data)

    if b'-->' in data[:1000]:

        target = control.join(path, re.sub(r'\.\w{3}$', '', filename) + '.srt')

        with open(target, 'wb') as subFile:
            subFile.write(data)

        return target

    f = control.join(path, filename)

    with open(f, 'wb') as subFile:
        subFile.write(data)

    control.execute('Extract("{0}","{1}")'.format(f, path))

    for _i in range(0, 10):

        if subtitles(control.listDir(path)[1]):
            break

        control.sleep(1000)

    found = subtitles(control.listDir(path)[1])

    if not found:
        raise NotASubtitle('Kodi could not unpack the archive')

    chosen = pick(found)
    control.deleteFile(f)

    return control.join(path, os_split(chosen)[1])
