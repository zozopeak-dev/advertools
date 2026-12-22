import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from structured_data_coverage_delta import compare


P={'@id':'#p','@type':'Product','offers':{'@id':'#o'}}
O={'@id':'#o','@type':'https://schema.org/Offer','price':0}

def save(path, blocks):
    path.write_text('<!doctype html><title>Demo</title>'+''.join(
        '<script type="application/ld+json">'+(x if isinstance(x,str) else json.dumps(x))+'</script>' for x in blocks),encoding='utf8')
    return dict(status=200,html_file=path.name)


def demo(root):
    root.mkdir(parents=True,exist_ok=True)
    baseline=save(root/'before.html',[{'@graph':[P,O]}])
    orphan=save(root/'orphan.html',[{'@id':'#p','@type':'Product'},O])
    broken=save(root/'broken.html',[{'@id':'#p','@type':'Product'},'{not finished'])
    restored=save(root/'restored.html',[P,O])
    rows=[dict(code=code,product_id='#p',before=baseline,after=after) for code,after in
          [('DISCONNECTED',orphan),('MALFORMED',broken),('UNAVAILABLE',dict(orphan,status=503)),('RESTORED',restored)]]
    (root/'capture.json').write_text(json.dumps(rows,indent=2),encoding='utf8')
    return rows


class Coverage(unittest.TestCase):
    def setUp(self):
        t=TemporaryDirectory(); self.addCleanup(t.cleanup); self.root=Path(t.name)
        self.rows=demo(self.root)

    def test_orphan_is_not_a_product_offer(self):
        r=compare(self.rows[0],self.root)
        self.assertEqual(r['delta'],dict(product='retained',linked_offer='lost'))

    def test_uncertain_and_restored(self):
        r=[compare(row,self.root) for row in self.rows[1:]]
        self.assertEqual([x['delta']['linked_offer'] for x in r],['unknown','unknown','retained'])
        self.assertEqual([x['after']['malformed_blocks'] for x in r],[1,None,0])

    def test_inline_offer_and_unrelated_product(self):
        fix=save(self.root/'inline.html',[[{'@id':'#q','@type':'Product','offers':{'@type':'Offer'}},
                {'@id':'#p','@type':['Thing','Product'],'offers':{'@type':'Offer','price':0}}]])
        r=compare(dict(self.rows[0],before=self.rows[0]['after'],after=fix),self.root)
        self.assertEqual(r['delta'],dict(product='retained',linked_offer='gained'))
        self.assertEqual(compare(dict(self.rows[0],product_id='#else'),self.root)['delta']['linked_offer'],'missing_both')

    def test_known_present_survives_another_bad_block(self):
        after=save(self.root/'partly_bad.html',[P,O,'{bad'])
        r=compare(dict(self.rows[0],after=after),self.root)
        self.assertEqual(r['after'],dict(product='present',linked_offer='present',malformed_blocks=1))

    def test_unknown_body_and_no_escape(self):
        row=self.rows[0];self.assertEqual(compare(dict(row,after=dict(status=200,html_file='missing')),self.root)['delta']['product'],'unknown')
        with self.assertRaises(ValueError):
            compare(dict(row,after=dict(status=200,html_file='../else')),self.root)


if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--demo':demo(Path(sys.argv[2]))
    else:unittest.main()
