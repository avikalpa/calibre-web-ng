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
    COVER_URL = "https://covers.openlibrary.org/b/id/{}-L.jpg"
    # Descriptions need one request per work, so only the first few results get one.
    DESCRIBED = 5

    def search(self, query, generic_cover="", locale="en"):
        if not self.active or not query or not query.strip():
            return []
        try:
            response = requests.get(
                self.SEARCH_URL,
                params={"q": query.strip(), "limit": 20,
                        "fields": "key,title,author_name,cover_i,first_publish_year"},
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
            # The work's own cover and first publication year describe the work, not an edition, so they are
            # safe to offer; ISBNs and publishers belong to editions and are still left out.
            cover_id = item.get("cover_i")
            cover = self.COVER_URL.format(cover_id) if isinstance(cover_id, int) and cover_id > 0 else generic_cover
            year = item.get("first_publish_year")
            year = str(year) if isinstance(year, int) and 0 < year < 3000 else ""
            description = self._description(key) if len(result) < self.DESCRIBED else ""
            result.append(MetaRecord(
                id=key.rsplit("/", 1)[-1], title=title.strip(), authors=authors,
                url="https://openlibrary.org" + key,
                source=MetaSourceInfo(id=self.__id__, description=self.__name__,
                                      link="https://openlibrary.org/"),
                cover=cover, description=description, publisher="", publishedDate=year,
                rating=0, series="", series_index=1, tags=[], languages=[],
                identifiers={"openlibrary": key.rsplit("/", 1)[-1]},
            ))
        return result

    @staticmethod
    def _description(key):
        """The work's description, or "" when it has none or the request fails; a missing description must not
        cost the whole search."""
        try:
            response = requests.get("https://openlibrary.org" + key + ".json",
                                    headers={"User-Agent": "Calibre-Web metadata search"}, timeout=(5, 10))
            response.raise_for_status()
            text = response.json().get("description")
        except (requests.RequestException, ValueError, AttributeError):
            return ""
        if isinstance(text, dict):
            text = text.get("value")
        if not isinstance(text, str):
            return ""
        # Open Library descriptions often end in a source note or reference-style links.
        text = re.split(r"\n-{3,}|\(\[source\]", text)[0]
        text = re.sub(r"\[([^\]]+)\]\[\d+\]", r"\1", text)
        return re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text).strip()
