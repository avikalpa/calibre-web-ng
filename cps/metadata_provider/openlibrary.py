"""Open Library work search for the Calibre-Web metadata picker.

Work records identify a title and authors; they do not identify a particular
edition. Do not assign an arbitrary ISBN, publisher, or date to a book.
"""
import re

import requests

from cps import logger
from cps.services.Metadata import MetaRecord, MetaSourceInfo, Metadata

log = logger.create()


class OpenLibrary(Metadata):
    __name__ = "Open Library"
    __id__ = "openlibrary"
    SEARCH_URL = "https://openlibrary.org/search.json"

    def search(self, query, generic_cover="", locale="en"):
        if not self.active or not query or not query.strip():
            return []
        try:
            response = requests.get(
                self.SEARCH_URL,
                params={"q": query.strip(), "limit": 20,
                        "fields": "key,title,author_name"},
                headers={"User-Agent": "Calibre-Web metadata search"},
                timeout=(5, 15),
            )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict) or not isinstance(payload.get("docs"), list):
                raise ValueError("unexpected Open Library response")
        except (requests.RequestException, ValueError) as exc:
            log.warning("Open Library metadata search failed: %s", exc)
            return None
        result = []
        for item in payload["docs"]:
            if not isinstance(item, dict):
                continue
            key, title = item.get("key"), item.get("title")
            if not isinstance(key, str) or not re.fullmatch(r"/works/OL[0-9]+W", key):
                continue
            if not isinstance(title, str) or not title.strip():
                continue
            authors = item.get("author_name")
            if not isinstance(authors, list):
                authors = []
            authors = [name for name in authors if isinstance(name, str) and name.strip()]
            result.append(MetaRecord(
                id=key.rsplit("/", 1)[-1], title=title.strip(), authors=authors,
                url="https://openlibrary.org" + key,
                source=MetaSourceInfo(id=self.__id__, description=self.__name__,
                                      link="https://openlibrary.org/"),
                cover="", description="", publisher="", publishedDate="",
                rating=0, series="", series_index=1, tags=[], languages=[],
                identifiers={"openlibrary": key.rsplit("/", 1)[-1]},
            ))
        return result
