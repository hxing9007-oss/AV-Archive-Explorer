from dataclasses import dataclass, field
import re
import unicodedata


def category_flags(genres: list[str]) -> tuple[bool,bool]:
    text='\n'.join(unicodedata.normalize('NFKC',genre) for genre in genres)
    solo=bool(re.search(r'单体作品|單體作品|単体作品',text))
    compilation=bool(re.search(r'合集|合辑|合輯|精选集|精選集|精选作品|精選作品|総集編|總集編|总集编|作品集|ベスト|オムニバス|\bbest\b|\bcompilation\b|\bomnibus\b',text,re.I))
    return solo,compilation


@dataclass
class Work:
    code: str
    title: str
    cover_url: str
    detail_url: str
    source: str = 'javbus'
    release_date: str = ''
    large_cover_url: str = ''
    duration: str = ''
    series: str = ''
    studio: str = ''
    genres: list[str] = field(default_factory=list)
    detail_complete: bool = False
    cast_count: int | None = None
    has_solo_tag: bool = False
    has_compilation_tag: bool = False
    description: str = ''
    director: str = ''
    publisher: str = ''
    performers: list[str] = field(default_factory=list)


@dataclass
class Profile:
    name: str
    url: str
    source: str


@dataclass
class Listing:
    works: list[Work]
    next_url: str | None
    total_pages: int = 1


@dataclass
class LookupResult:
    work: Work
    actors: list[Profile]
