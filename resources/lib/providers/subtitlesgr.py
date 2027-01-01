# -*- coding: utf-8 -*-

'''
    Subtitles.gr Addon
    Author Twilight0

    SPDX-License-Identifier: GPL-3.0-only
    See LICENSES/GPL-3.0-only for more information.
'''

from resources.lib.utils.files import fetch, unpack
from resources.lib.utils.match import relevant
from resources.lib.utils.tools import Cancelled, cache_duration, cache_method, failed, randomagent
import re, sys, traceback
from tulip import kodi as control
from netclient import Net
from domparsers import parseDOM
from tulip.cleantitle import replaceHTMLCodes
from tulip.log import log as log_debug
from urllib.parse import unquote_plus, quote_plus
from urllib.request import urlopen, Request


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

            failed('subtitlesgr', e)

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
    def _relevant(result, query):

        return relevant(result, query)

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

            req = Request(url)
            req.add_header('User-Agent', randomagent())

            return unpack(path, 'subtitle.zip', fetch(
                lambda: urlopen(req, timeout=int(control.setting('timeout'))).read()
            ))

        except Cancelled:

            log_debug('Subtitlesgr download cancelled by user')

            raise

        except Exception as e:

            _, __, tb = sys.exc_info()

            traceback.print_tb(tb)

            log_debug('Subtitles.gr subtitle download failed for the following reason: ' + str(e))

            return
