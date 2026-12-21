# SPDX-License-Identifier: MIT
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from scrapy.http import HtmlResponse
from image_alt_coverage_delta import compare, inventory, run


def example(root):
    root.mkdir(parents=True,exist_ok=True)
    for filename, html in {
        'before.html':'<img id="hero" src="/hero.webp" alt="Oak chair"><img id="detail" src="/detail.webp"><img src="/flourish.svg" alt="" role="presentation"><img id="swatch" src="/swatch.webp" alt="">',
        'after.html':'<img id="hero" src="/hero.webp"><img id="detail" src="/detail.webp" alt="Side view of the chair"><img src="/flourish.svg" alt="" role="presentation"><img id="swatch" src="/swatch.webp" alt=" "><img id="new" src="/new.webp">',
        'listing.html':'<img src="/products.webp" alt="Oak furniture collection">'
    }.items(): (root/filename).write_text('<!doctype html><main>'+html+'</main>',encoding='utf-8')
    def capture(p):return {'status':200,'html':p}
    manifest=root/'manifest.json'; manifest.write_text(json.dumps([
        {'page':'https://catalog.example/chair', 'template':'product','before':capture('before.html'),'after':capture('after.html')},
        {'page':'https://catalog.example/shop', 'template':'listing','before':capture('listing.html'),'after':{'status':503}}
    ],indent=2),encoding='utf-8');return manifest


def read(text): return inventory(HtmlResponse('https://a.example/products/',body=text.encode(),encoding='utf-8'))


class AltDelta(unittest.TestCase):
    def test_distinguishes_missing_blank_hint_and_description(self):
        images=read('<img src="a" role="none"><img src="b" alt=" \t "><img src="c" role="presentation" alt=""><img src="d" alt="&amp; table">')
        self.assertEqual([r['state'] for r in images],['missing','blank','decorative_hint','described']);self.assertEqual(images[3]['alt'],'& table')

    def test_marker_survives_asset_swap_and_relative_path_is_resolved(self):
        a=read('<img data-audit-key="card" src="img.png#one" alt="Chair">'); b=read('<img data-audit-key="card" src="../flat.png">')
        self.assertEqual(a[0]['asset'],'https://a.example/products/img.png');self.assertEqual(compare(a,b)[0]['change'],'regression')

    def test_duplicate_and_unidentifiable_are_ambiguous(self):
        a=read('<img src="/repeat.png"><img src="/repeat.png" alt=""><img src="data:image/png;base64,NONE">');b=read('<img src="/repeat.png">')
        self.assertEqual([r['change'] for r in compare(a,b)],['ambiguous_match','ambiguous_match'])

    def test_unknown_capture_never_counts_as_removal(self):
        with TemporaryDirectory() as t:
            manifest=example(Path(t));out=run(manifest)
            self.assertEqual(out['templates']['listing']['unknown_pages'],1);self.assertEqual(sum(out['templates']['listing']['before'].values()),0)
            self.assertNotIn('changes',out['pages'][1]);self.assertEqual(out['pages'][1]['unknown']['after'],'saved status is not 200')
            (Path(t)/'after.html').unlink();self.assertEqual(run(manifest)['pages'][0]['unknown']['after'],'HTML could not be read')

    def test_cli_summary_for_local_snapshots(self):
        with TemporaryDirectory() as t:
            manifest=example(Path(t));cli=Path(__file__).with_name('image_alt_coverage_delta.py')
            result=subprocess.run([sys.executable,str(cli),str(manifest)],check=True,capture_output=True)
            data=json.loads(result.stdout); p=data['templates']['product']
            self.assertEqual(p['before'],dict(missing=1,blank=1,decorative_hint=1,described=1))
            self.assertEqual(p['after'],dict(missing=2,blank=1,decorative_hint=1,described=1))
            self.assertEqual(p['changes'],dict(regression=1,resolved_attribute=1,introduced=1,content_changed=1,unchanged=1))

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--example':example(Path(sys.argv[2]))
    else:unittest.main()
