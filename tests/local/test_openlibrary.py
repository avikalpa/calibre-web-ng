import importlib.util, sys, types, unittest
from dataclasses import dataclass, field
from unittest.mock import patch
import requests
@dataclass
class Source:
    id: str
    description: str
    link: str
@dataclass
class Record:
    id: str
    title: str
    authors: list
    url: str
    source: Source
    cover: str = ''
    description: str = ''
    publisher: str = ''
    publishedDate: str = ''
    rating: int = 0
    series: str = ''
    series_index: int = 1
    tags: list = field(default_factory=list)
    languages: list = field(default_factory=list)
    identifiers: dict = field(default_factory=dict)
class Metadata:
    active=True
cps=types.ModuleType('cps'); cps.logger=types.SimpleNamespace(create=lambda:types.SimpleNamespace(warning=lambda *a:None))
sys.modules['cps']=cps
sys.modules['cps.services']=types.ModuleType('cps.services')
m=types.ModuleType('cps.services.Metadata'); m.MetaRecord=Record; m.MetaSourceInfo=Source; m.Metadata=Metadata
sys.modules['cps.services.Metadata']=m
spec=importlib.util.spec_from_file_location('ol',str(__import__('pathlib').Path(__file__).resolve().parents[2] / 'cps' / 'metadata_provider' / 'openlibrary.py'))
ol=importlib.util.module_from_spec(spec); spec.loader.exec_module(ol)
class Tests(unittest.TestCase):
    def test_work_no_fabricated_edition(self):
        r=types.SimpleNamespace(raise_for_status=lambda:None,json=lambda:{'docs':[{'key':'/works/OL1W','title':'The Hobbit','author_name':['J. R. R. Tolkien'],'isbn':['bad'],'publisher':['wrong']},{'key':'javascript:bad','title':'Bad'}]})
        with patch.object(ol.requests,'get',return_value=r): out=ol.OpenLibrary().search('Hobbit')
        self.assertEqual(len(out),1); self.assertEqual(out[0].authors,['J. R. R. Tolkien']); self.assertEqual(out[0].cover,''); self.assertNotIn('isbn',out[0].identifiers); self.assertEqual(out[0].publisher,'')
    def test_error_is_not_empty_search(self):
        with patch.object(ol.requests,'get',side_effect=requests.Timeout()): self.assertIsNone(ol.OpenLibrary().search('Hobbit'))
    def test_malformed_payload(self):
        r=types.SimpleNamespace(raise_for_status=lambda:None,json=lambda:{'docs':None})
        with patch.object(ol.requests,'get',return_value=r): self.assertIsNone(ol.OpenLibrary().search('Hobbit'))
if __name__=='__main__': unittest.main()
