# -*- coding: utf-8 -*-

'''
    Subtitles.gr Addon
    Author Twilight0

    TvSubtitles.gr provider, the series companion of Subtitles.gr. Searches the
    letter index for the series id, walks the season page to the requested
    episode and returns every greek subtitle listed for it. Archives live on
    greeksubtitles.info, the same backend the movie provider uses.

    SPDX-License-Identifier: GPL-3.0-only
    See LICENSES/GPL-3.0-only for more information.
'''

import re
import sys
import zipfile
import traceback
from contextlib import closing
from difflib import SequenceMatcher
from gzip import GzipFile
from io import BytesIO
from os.path import basename, split as os_split
from urllib.parse import quote, quote_plus, urljoin, urlsplit, parse_qs
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

from resources.lib.utils.tools import Cancelled, pick, cache_method, cache_duration
from resources.lib.utils.transport import fake_user_agent
from tulip import kodi as control
from tulip.cleantitle import replaceHTMLCodes
from tulip.log import log as log_debug
from netclient import Net


_DEAD_ALIASES = ('//tvsubs.greek-subtitles.com', '//tv.greek-subtitles.com')


class _NoRedirect(HTTPRedirectHandler):

    '''Hands redirect responses back to the caller instead of following them.'''

    def http_error_302(self, req, fp, code, msg, headers):

        return fp

    http_error_301 = http_error_303 = http_error_307 = http_error_302


class Tvsubtitlesgr:

    def __init__(self):

        self.list = []
        self.base_link = 'https://www.tvsubtitles.gr'
        self.download_link = 'https://www.greeksubtitles.info'

    @cache_method(cache_duration(440))
    def get(self, query):

        '''
        Greek only: this site lists greek rows alone. Its multi-language
        companion, tvsubtitles.eu, keeps a separate id space whose download
        endpoint does not resolve to the listed subtitle, so nothing there is
        offered rather than handing back the wrong file.
        '''

        query = str(query)

        try:

            title, season, episode = self._split(query)

            if not title:
                return self.list

            timeout = int(control.setting('timeout'))

            series = self._series(title, timeout)

            if not series:
                log_debug('TvSubtitles.gr did not find the series: {0}'.format(title))
                return self.list

            sid, show = series

            episode_url = self._episode_url(sid, season, episode, timeout)

            if not episode_url:
                log_debug('TvSubtitles.gr has no episode S{0}E{1} for {2}'.format(season, episode, show))
                return self.list

            page = self._fetch(episode_url, timeout)

            seen = set()

            for row in re.findall(r'<tr[^>]+on\w+=[\s\S]*?</tr>', page, flags=re.I):

                match = re.search(
                    r'download\.php\?id=(\d+)["\'][^>]*>([\s\S]{0,160}?)</a>', row, flags=re.I
                )

                if not match:
                    continue

                number, name = match.group(1), match.group(2)

                if number in seen:
                    continue

                seen.add(number)

                name = re.sub(r'<[^>]+>', ' ', replaceHTMLCodes(name))
                name = ' '.join(name.split())

                if not name:
                    continue

                plus = re.search(r'class="plus">\s*(\d+)', row, flags=re.I)
                minus = re.search(r'class="minus">\s*(\d+)', row, flags=re.I)

                good = int(plus.group(1)) if plus else 0
                bad = int(minus.group(1)) if minus else 0

                if good + bad:
                    rating = 1 + int(round(4.0 * good / (good + bad)))
                else:
                    rating = 1

                self.list.append(
                    {
                        'name': name,
                        'url': ''.join([self.download_link, '/getp.php?id=', number]),
                        'source': 'tvsubtitlesgr', 'rating': rating, 'title': name, 'downloads': '0'
                    }
                )

        except Cancelled:

            log_debug('TvSubtitles.gr download cancelled by user')


            return

        except Exception as e:

            _, __, tb = sys.exc_info()

            traceback.print_tb(tb)

            log_debug('TvSubtitles.gr failed at get function, reason: ' + str(e))


            return self.list

        return self.list

    @staticmethod
    def _split(query):

        '''Splits 'Title S02E05' or 'Title 2x05' into title, season, episode.'''

        match = re.findall(
            r'^(?P<title>.+?)\s+S(?P<season>\d{1,2})\s?E(?P<episode>\d{1,2})\b', query, flags=re.I
        )

        if not match:
            match = re.findall(
                r'^(?P<title>.+?)\s+(?P<season>\d{1,2})x(?P<episode>\d{1,2})\b', query, flags=re.I
            )

        if not match:
            return None, 0, 0

        return match[0][0], int(match[0][1]), int(match[0][2])

    @staticmethod
    def _title_key(name):

        '''Lowers a series name to a bare comparable token.'''

        name = re.sub(r'<[^>]+>', ' ', replaceHTMLCodes(name))
        name = re.sub(r'\([^)]*\)', ' ', name)
        name = re.sub(r'[^0-9a-z]+', ' ', name.lower())

        return ' '.join(name.split())

    def _fetch(self, url, timeout):

        '''Fetches a page, surviving this host's quirks.

        The site intermittently answers with a 302 to dead aliases
        (tvsubs.greek-subtitles.com, tv.greek-subtitles.com) or with 503s, and
        some shards serve one scheme but not the other, so retries alternate
        https and http before giving up.
        '''

        url = quote(url, safe=':/?&=;%+,@')

        alternate = url.replace('https://', 'http://', 1) if url.startswith('https://') else url.replace('http://', 'https://', 1)

        error = None

        for candidate in (url, alternate, url, alternate):

            try:

                return self._open(candidate, timeout)

            except Exception as e:

                error = e

                control.sleep(700)

        raise error

    def _open(self, url, timeout):

        '''GETs a page, manually following redirects so dead aliases can be repaired.'''

        opener = build_opener(_NoRedirect)

        for _hop in range(4):

            request = Request(url)
            request.add_header('User-Agent', fake_user_agent())
            # The referer follows the host being read: the greek and the
            # multi-language catalogues sit on different domains, and the
            # cross-site referer gets refused.
            request.add_header('Referer', '{0}://{1}/'.format(*urlsplit(url)[:2]))

            # Deliberately no Accept-Encoding: gzip. When asked for gzip this
            # origin sends truncated streams under load.

            response = opener.open(request, timeout=timeout)
            code = getattr(response, 'code', 200)

            if code in (301, 302, 303, 307, 308):

                location = response.headers.get('Location') or ''

                for alias in _DEAD_ALIASES:

                    location = location.replace(alias, '//www.tvsubtitles.gr')

                location = urljoin(url, location)

                if location == url:

                    # The origin's failure mode: a redirect back onto itself
                    # via a dead alias. Nothing to follow; let the caller retry.
                    raise IOError('TvSubtitles.gr degraded (alias redirect)')

                url = location

                continue

            data = response.read()

            if (response.headers.get('Content-Encoding') or '').lower() == 'gzip':

                try:
                    data = GzipFile(fileobj=BytesIO(data)).read()
                except (IOError, EOFError, OSError):

                    # A truncated stream is the origin failing mid-response:
                    # retry instead of parsing binary garbage.
                    raise IOError('TvSubtitles.gr sent a truncated gzip stream')

            return data.decode('utf-8', errors='replace')

        raise IOError('TvSubtitles.gr redirect loop at: ' + url)

    def _series(self, title, timeout, base=None):

        '''Returns (sid, display name) for the closest match on the letter index.'''

        letter = re.search(r'[0-9a-z]', title.lower())

        if not letter:
            return None

        letter = letter.group(0)

        if letter.isdigit():
            letter = '0'

        page = self._fetch(
            '{0}/show_index.php?in={1}'.format(base or self.base_link, letter), timeout
        )

        key = self._title_key(title)

        def display(name):

            '''Drops the year range and the index arrow from an anchor label.'''

            name = re.sub(r'<[^>]+>', ' ', replaceHTMLCodes(name))
            name = re.sub(r'\([^)]*\)', ' ', name)
            name = name.replace(u'»', ' ')

            return ' '.join(name.split())

        best, best_ratio = None, 0.0

        for sid, _season, name in re.findall(
            r'<a[^>]+href=["\']search_series\.php\?id=(\d+)&season=(\d+)["\'][^>]*>([\s\S]{0,140}?)</a>',
            page, flags=re.I
        ):

            candidate = self._title_key(name)

            if not candidate:
                continue

            if candidate == key:
                return int(sid), display(name)

            ratio = SequenceMatcher(None, key, candidate).ratio()

            if ratio > best_ratio:
                best, best_ratio = (int(sid), display(name)), ratio

        if best is not None and best_ratio >= 0.8:

            return best

        return None

    def _episode_url(self, sid, season, episode, timeout):

        '''Finds the greek episode page for one season/episode pair.'''

        base = self.base_link

        page = self._fetch(
            '{0}/search_series.php?id={1}&season={2}'.format(base, sid, season), timeout
        )

        wanted = 'lang=Greek'

        for href in re.findall(
            r'<a[^>]+href=["\']([^"\']*episode_subs\.php\?[^"\']*' + wanted + r'[^"\']*)["\']',
            page, flags=re.I
        ):

            query = parse_qs(urlsplit(replaceHTMLCodes(href)).query)

            try:
                row_season = int(query.get('s', ['0'])[0])
                row_episode = int(query.get('e', ['0'])[0])
            except (KeyError, ValueError, IndexError):
                continue

            if row_season == season and row_episode == episode:
                return urljoin(base + '/', replaceHTMLCodes(href))

        return None

    def download(self, path, url):

        try:

            ids = re.findall(r'[?&]id=(\d+)', url) or re.findall(r'/(\d+)/?$', url)

            if not ids:

                log_debug('TvSubtitles.gr could not tell the download id from: ' + url)

                return

            url = ''.join([self.download_link, '/getp.php?id={0}'.format(ids[-1])])

            url = Net(user_agent=fake_user_agent(), timeout=int(control.setting('timeout'))).http_GET(
                url
            ).get_url()

            req = Request(url)
            req.add_header('User-Agent', fake_user_agent())
            opener = urlopen(req, timeout=int(control.setting('timeout')))
            data = opener.read()
            zip_file = zipfile.ZipFile(BytesIO(data))
            opener.close()
            files = zip_file.namelist()
            files = [i for i in files if i.startswith('subs/')]

            srt = [i for i in files if i.endswith(('.srt', '.sub'))]
            archive = [i for i in files if i.endswith(('.rar', '.zip'))]

            if len(srt) > 0:

                if len(srt) > 1:
                    srt = pick(srt)
                else:
                    srt = srt[0]

                result = zip_file.open(srt).read()

                subtitle = basename(srt)
                subtitle = control.join(path, subtitle)

                with open(subtitle, 'wb') as subFile:
                    subFile.write(result)

                return subtitle

            elif len(archive) > 0:

                if len(archive) > 1:
                    archive = pick(archive)
                else:
                    archive = archive[0]

                result = zip_file.open(archive).read()

                f = control.join(path, os_split(url)[1])

                with open(f, 'wb') as subFile:
                    subFile.write(result)

                dirs, files = control.listDir(path)

                if len(files) == 0:
                    return

                if zipfile.is_zipfile(f):

                    zipped = zipfile.ZipFile(f)
                    zipped.extractall(path)

                if not zipfile.is_zipfile(f):

                    if control.infoLabel('System.Platform.Windows'):
                        uri = "rar://{0}/".format(quote(f))
                    else:
                        uri = "rar://{0}/".format(quote_plus(f))

                    dirs, files = control.listDir(uri)

                else:

                    dirs, files = control.listDir(path)

                if dirs and not zipfile.is_zipfile(f):

                    for dir in dirs:

                        _dirs, _files = control.listDir(control.join(uri, dir))

                        [files.append(control.join(dir, i)) for i in _files]

                        if _dirs:

                            for _dir in _dirs:

                                _dir = control.join(_dir, dir)

                                __dirs, __files = control.listDir(
                                    control.join(uri, _dir)
                                )

                                [files.append(control.join(_dir, i)) for i in __files]

                filenames = [i for i in files if i.endswith(('.srt', '.sub'))]

                filename = pick(filenames)

                if not control.exists(control.join(path, os_split(filename)[0])) and not zipfile.is_zipfile(f):
                    control.makeFiles(control.join(path, os_split(filename)[0]))

                subtitle = control.join(path, filename)

                if not zipfile.is_zipfile(f):

                    with closing(control.openFile(uri + filename)) as fn:

                        try:
                            output = bytes(fn.readBytes())
                        except Exception:
                            output = bytes(fn.read())

                    content = output.decode('utf-16')

                    with closing(control.openFile(subtitle, 'w')) as subFile:
                        subFile.write(bytearray(content.encode('utf-8')))

                fileparts = os_split(subtitle)[1].split('.')
                # noinspection PyTypeChecker
                result = control.join(os_split(subtitle)[0], 'subtitles.' + fileparts[len(fileparts)-1])

                control.rename(subtitle, result)

                return result

        except Cancelled:

            log_debug('TvSubtitles.gr download cancelled by user')


            return

        except Exception as e:

            _, __, tb = sys.exc_info()

            traceback.print_tb(tb)

            log_debug('TvSubtitles.gr subtitle download failed for the following reason: ' + str(e))


            return