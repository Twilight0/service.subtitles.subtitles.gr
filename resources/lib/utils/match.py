# -*- coding: utf-8 -*-

'''
    Subtitles.gr Addon
    Author Twilight0

    Which title to ask the sites for, and which of their rows fit the video.

    SPDX-License-Identifier: GPL-3.0-only
    See LICENSES/GPL-3.0-only for more information.
'''

import re
import unicodedata

from urllib.parse import unquote_plus


def _letters(text):

    return sum(1 for i in text if i.isalpha())


def latin(title):

    '''
    The title in plain Latin letters ("Shōgun" is "Shogun"), or an empty text
    when it is not written in them: what is left of "Παράσιτα 2" is no title.
    '''

    plain = unicodedata.normalize('NFKD', title).encode('ascii', 'ignore').decode('ascii')
    plain = ' '.join(plain.split())

    return plain if _letters(plain) * 2 >= _letters(title) else ''


# "S01E01", "s1 e1", "S01E01-E03", "S01E01E02", "1x01", "01x01-02". A codec
# ("5.1x264") or a size ("1920x1080") is not an episode.
_EPISODE = re.compile(
    r'(?<![a-z0-9])s(\d{1,2})[\s._]?e(\d{1,3})(?:[\s._]?-?[\s._]?e(\d{1,3})|-(\d{1,2})(?!\d))?(?!\d)'
    r'|(?<![\d.])(\d{1,2})x(\d{2})(?:-(\d{2}))?(?!\d)', re.I
)


_SPELLED = re.compile(r'season\W*(\d{1,2})\W*episode\W*(\d{1,3})', re.I)


def episodes(name):

    '''[(season, first episode, last episode)] that a name speaks of.'''

    found = []

    for m in _EPISODE.finditer(name):

        season, first = m.group(1) or m.group(5), m.group(2) or m.group(6)
        last = m.group(3) or m.group(4) or m.group(7) or first
        found.append((int(season), int(first), max(int(first), int(last))))

    return found + [(int(s), int(e), int(e)) for s, e in _SPELLED.findall(name)]


def other_episode(name, season, episode):

    '''True when a name speaks of episodes, and not of this one.'''

    found = episodes(name)

    return bool(found) and not any(s == season and a <= episode <= b for s, a, b in found)


def words(text):

    '''The words of a title, so that "Ocean's" and "Oceans", "&" and "and" are the same.'''

    text = re.sub(u"['\u2019`\u00b4]", '', text).replace('&', ' and ')
    text = unicodedata.normalize('NFKD', text)
    text = ''.join(i for i in text if not unicodedata.combining(i))

    return re.findall(r'[^\W_]+', text.lower())


_SMALL = ('the', 'a', 'an', 'and', 'of', 'us', 'uk')


def title_key(title):

    '''The same text for every way a title is written: "The Matrix", "Matrix".'''

    found = words(title)

    return ''.join([i for i in found if i not in ('the', 'a', 'an', 'and')] or found)


def relevant(row, query):

    '''
    True when a row is about the title that was searched for.

    Sites answer with anything that holds the words they were given, so
    "Us (2019)" brings every row with "us" in it. A row has to name every word
    of the title, and the year and episode of the search or none at all.
    '''

    title = re.sub(r'\bS\d{1,2}\s?E\d{1,2}\b.*$', '', query, flags=re.I).strip()
    year = re.search(r'(\()?\b((?:19|20)\d\d)\)?$', title)

    if year and (year.group(1) or year.start()):
        # the last number is the year; any other belongs to the title
        title, year = title[:year.start()].strip(), year.group(2)
    else:
        year = None

    every = words(title)
    wanted = [i for i in every if i not in ('the', 'a', 'an', 'and', 'of')] or every

    if not wanted:
        return False

    have = words(row)

    # "Spider-Man" is also "Spiderman", "S.W.A.T." is "SWAT"
    joined = ''.join(every)
    as_one = re.search(u"\\w[-.'\u2019]\\w", title) and len(joined) > 3 and joined in ''.join(have)

    if not as_one and not set(wanted) <= set(have):
        return False

    years = [i for i in have if re.match(r'(?:19|20)\d\d$', i) and i not in every]

    if year and years and year not in years:
        return False

    asked = episodes(query)

    return not asked or any(
        season == asked[0][0] and first <= asked[0][1] <= last for season, first, last in episodes(row)
    )


def other_show(name, show):

    '''
    True when the words in front of the episode's number hold more than the
    show's name: "House of Cards S01E01" in a search for "House".
    '''

    mark = _EPISODE.search(name)

    if not mark:
        return False

    front = [i for i in words(name[:mark.start()]) if not re.match(r'(?:19|20)\d\d$', i)]
    known = words(show)

    return any(i not in known and i not in _SMALL for i in front) and ''.join(known) != ''.join(front)


_KINDS = {
    'bluray': 'bluray', 'blu': 'bluray', 'bdrip': 'bluray', 'brrip': 'bluray', 'bdremux': 'bluray', 'remux': 'bluray',
    'web': 'web', 'webdl': 'web', 'webrip': 'web', 'hdrip': 'web',
    'hdtv': 'tv', 'pdtv': 'tv', 'dvdrip': 'dvd', 'dvd': 'dvd', 'dvdscr': 'screener', 'cam': 'cam', 'hdcam': 'cam', 'hdts': 'cam'
}
_EDITIONS = ('extended', 'unrated', 'theatrical', 'remastered', 'imax', 'directors', 'uncut')
_GROUPS = {'yify': 'yify', 'yts': 'yify', 'rarbg': 'rarbg', 'etrg': 'etrg', 'psa': 'psa', 'eztv': 'eztv', 'ettv': 'ettv'}
_NOT_GROUPS = ('dl', 'ray', 'rip', 'hd', 'ma', 'greek', 'subs')

# The same group, or the same kind of copy in the same size
FITS = 4


class Release(object):

    '''What a file's name says about the copy: who made it, from what, which cut.'''

    def __init__(self, name):

        name = re.sub(r'\.(?:mkv|mp4|avi|m4v|ts|m2ts|srt|sub|zip|rar)$', '', name.strip(), flags=re.I)
        self.tokens = set(re.split(r'[^a-z0-9]+', name.lower())) - {''}
        self.kinds = {_KINDS[i] for i in self.tokens if i in _KINDS}
        self.editions = {i for i in _EDITIONS if i in self.tokens}
        self.sizes = {i for i in self.tokens if re.match(r'\d{3,4}p$', i)}

        group = re.search(r'-([a-z0-9]{2,})(?:[\s._]*[\[(][^\])]*[\])])*$', name, flags=re.I)
        group = group.group(1).lower() if group else ''
        known = [_GROUPS[i] for i in self.tokens if i in _GROUPS]
        self.group = known[0] if known else ('' if group in _NOT_GROUPS or group in _KINDS else group)

    def __bool__(self):

        return bool(self.group or self.kinds or self.sizes)

    def score(self, name):

        '''How well a subtitle's name fits this copy; 0 says nothing either way.'''

        other = Release(name)
        points = 0

        if self.group and (self.group == other.group or self.group in other.tokens):
            points += 4

        if self.kinds and other.kinds:
            points += 3 if self.kinds & other.kinds else -2

        if self.editions != other.editions:
            # another cut is out of step, whoever made it
            points -= 5

        if self.sizes & other.sizes:
            points += 1

        return points


def playing(address):

    '''
    The release of the video at this address: from the file's name or, when
    that says nothing, from its folder's. Empty for a stream without a name.
    '''

    parts = unquote_plus(str(address).partition('|')[0].partition('?')[0]).replace('\\', '/').rstrip('/').split('/')

    for part in reversed(parts[-2:]):

        release = Release(part)

        if release:
            return release

    return Release('')
