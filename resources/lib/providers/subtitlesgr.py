# -*- coding: utf-8 -*-

'''
    Subtitles.gr Addon
    Author Twilight0

    SPDX-License-Identifier: GPL-3.0-only
    See LICENSES/GPL-3.0-only for more information.
'''

from contextlib import closing
from os.path import basename, split as os_split
from resources.lib.utils.tools import Cancelled, pick, cache_method, cache_duration, randomagent
import zipfile, re, sys, traceback, unicodedata
from tulip import kodi as control
from netclient import Net
from domparsers import parseDOM
from tulip.cleantitle import replaceHTMLCodes
from tulip.log import log as log_debug
from urllib.parse import unquote_plus, quote_plus, quote
from urllib.request import urlopen, Request
from io import BytesIO


# Words too common to prove a result is about the right title.
_STOPWORDS = frozenset(('the', 'a', 'an', 'of', 'and'))


class Subtitlesgr:

    def __init__(self):

        self.list = []
        self.base_link = 'https://gr.greek-subtitles.com'
        self.download_link = 'https://www.greeksubtitles.info'

    @cache_method(cache_duration(440))
    def get(self, query, language='greek'):

        '''
        language picks the rows to keep: the site tags each one with a flag,
        'el' for Greek and 'en' for English. English rows are what the
        translation fallback works from.
        '''

        query = str(query)

        flag = u'flags/en.gif' if language == 'english' else u'flags/el.gif'

        try:

            # Only undo percent-encoding when there actually is some. The old
            # blanket re.sub stripped every %XX run, which deleted whole Greek
            # titles: 'Ελλάδα (2020)' reached the site as '2020' and came back
            # with fifty films that had nothing to do with it.
            if '%' in query:
                query = unquote_plus(query)

            query = ' '.join(query.split())

            url = ''.join([self.base_link, '/search.php?name={0}'.format(quote_plus(query))])

            result = Net(user_agent=randomagent(), timeout=int(control.setting('timeout'))).http_GET(
                url
            ).nodecode(True).content

            if isinstance(result, bytes):
                result = self._decode(result)

            items = parseDOM(result, 'tr', attrs={'on.+?': '.+?'})

            if not items:
                log_debug('Subtitles.gr did not provide any results')
                return

        except Cancelled:

            log_debug('Subtitlesgr download cancelled by user')


            return

        except Exception as e:

            _, __, tb = sys.exc_info()

            traceback.print_tb(tb)

            log_debug('Subtitles.gr failed at get function, reason: ' + str(e))

            return

        for item in items:

            try:

                if flag not in item:

                    continue

                try:
                    downloads = parseDOM(item, 'td', attrs={'class': 'latest_downloads'})[0].strip()
                except:
                    downloads = '0'

                downloads = re.sub('[^0-9]', '', downloads)

                name = parseDOM(item, 'a', attrs={'onclick': 'runme.+?'})[0]
                name = ' '.join(re.sub('<.+?>', '', name).split())
                name = replaceHTMLCodes(name)
                # Rows with no title at all exist on the site (the search
                # answers Greek queries with them); they are not results.
                if not name:
                    continue
                # The site's search is a loose substring match, so a short
                # title ("Us") drags in half the catalogue. Keep only rows
                # that actually name the title asked for.
                if not self._relevant(name, query):
                    continue
                # The site's uploader name is not carried into the label: the
                # add-on tags results by source instead, consistently with the
                # other providers.
                label = u'{0} [{1} DLs]'.format(name, downloads)

                url = parseDOM(item, 'a', ret='href', attrs={'onclick': 'runme.+?'})[0]
                url = url.split('"')[0].split('\'')[0].split(' ')[0]
                url = replaceHTMLCodes(url)

                rating = self._rating(downloads)

                self.list.append(
                    {
                        'name': label, 'url': url, 'source': 'subtitlesgr', 'rating': rating, 'title': name,
                        'downloads': downloads
                    }
                )

            except Cancelled:

                log_debug('Subtitlesgr download cancelled by user')


                return

            except Exception as e:

                _, __, tb = sys.exc_info()

                traceback.print_tb(tb)

                log_debug('Subtitles.gr failed at self.list formation function, reason: ' + str(e))

                return

        # The same release is uploaded again and again, so identical names
        # arrive several times over. One row each, keeping the most downloaded.
        unique = {}

        for item in self.list:

            key = item['title'].lower().strip()

            if key not in unique or int(item['downloads']) > int(unique[key]['downloads']):
                unique[key] = item

        return list(unique.values())

    @staticmethod
    def _decode(raw):

        '''
        Decodes a page the way it declares itself.

        subs4-style pages are iso-8859-7 and say so in their meta tag; reading
        them as UTF-8 turns every Greek title into replacement characters.
        '''

        match = re.search(rb'charset=["\']?([\w-]+)', raw[:2048], flags=re.I)

        candidates = []

        if match:
            candidates.append(match.group(1).decode('ascii', 'ignore'))

        candidates.extend(['utf-8', 'iso-8859-7', 'windows-1253'])

        for encoding in candidates:

            try:
                return raw.decode(encoding, 'strict')
            except (UnicodeDecodeError, LookupError):
                continue

        return raw.decode('utf-8', 'replace')

    @staticmethod
    def _words(text):

        '''Splits into lowercase tokens, accents folded, digits kept.'''

        text = unicodedata.normalize('NFKD', str(text))
        text = ''.join(c for c in text if not unicodedata.combining(c))
        text = re.sub(r'[^\w]+', ' ', text.lower(), flags=re.UNICODE)

        return [w for w in text.split() if w]

    @classmethod
    def _relevant(cls, result, query):

        '''
        True when a result row is about the title that was searched for.

        The site answers with anything containing the words it was given, so
        'Us (2019)' returns every row with "us" in it. A row has to name every
        word of the query title, and carry the queried year or no year at all.
        Episode queries additionally have to name that episode.
        '''

        year = re.search(r'\b((?:19|20)\d{2})\b', query)

        episode = re.search(r'\bS(\d{1,2})\s?E(\d{1,2})\b', query, flags=re.I)

        title = re.sub(r'\bS\d{1,2}\s?E\d{1,2}\b', ' ', query, flags=re.I)
        title = re.sub(r'\b(?:19|20)\d{2}\b', ' ', title)
        title = re.sub(r'[()\[\]]', ' ', title)

        wanted = [w for w in cls._words(title) if w not in _STOPWORDS]

        have = cls._words(result)

        if not wanted:
            return True

        found = set(have)

        if not all(word in found for word in wanted):
            return False

        if year:

            years = [w for w in have if re.match(r'^(?:19|20)\d{2}$', w)]

            # A row without a year still passes: plenty of them omit it.
            if years and year.group(1) not in years:
                return False

        if episode:

            season, number = int(episode.group(1)), int(episode.group(2))

            flat = re.sub(r'[^0-9a-z]', '', ''.join(have))

            markers = (
                's{0:02d}e{1:02d}'.format(season, number),
                '{0}x{1:02d}'.format(season, number),
                '{0:02d}x{1:02d}'.format(season, number),
                'season{0:02d}episode{1:02d}'.format(season, number),
            )

            if not any(marker in flat for marker in markers):
                return False

        return True

    def _rating(self, downloads):

        try:

            rating = int(downloads)

        except:

            rating = 0

        if rating < 100:
            rating = 1
        elif 100 <= rating < 200:
            rating = 2
        elif 200 <= rating < 300:
            rating = 3
        elif 300 <= rating < 400:
            rating = 4
        elif rating >= 400:
            rating = 5

        return rating

    def download(self, path, url):

        try:

            url = re.findall(r'/(\d+)/', url + '/', re.I)[-1]
            url = ''.join([self.download_link, '/getp.php?id={0}'.format(url)])

            url = Net(user_agent=randomagent(), timeout=int(control.setting('timeout'))).http_GET(
                url
            ).get_url()

            req = Request(url)
            req.add_header('User-Agent', randomagent())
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

            log_debug('Subtitlesgr download cancelled by user')


            return

        except Exception as e:

            _, __, tb = sys.exc_info()

            traceback.print_tb(tb)

            log_debug('Subtitles.gr subtitle download failed for the following reason: ' + str(e))

            return
