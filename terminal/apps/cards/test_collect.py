import unittest
from collect import render,sample


class Cards(unittest.TestCase):
    def test_update(self):
        doc=sample()
        doc['messages'].append({'dataModelUpdate':{'surfaceId':'panel','contents':[{'key':'time','valueString':'12:00'}]}})
        rows=render(doc)['rows']
        self.assertEqual([v['kind'] for v in rows],['text','card','refresh'])
        self.assertEqual(rows[0]['label'],'12:00')

    def test_fallback(self):
        for replacement in [{'Image':{}},{'Card':{'child':'root'}},{'Button':{'action':{'name':'exec'},'child':'label'}},{'Text':{'text':{'path':'/unknown'}}}]:
            doc=sample();doc['messages'][0]['surfaceUpdate']['components'][1]['component']=replacement
            self.assertEqual(render(doc),dict(summary=doc['summary'],rows=[],fallback=True))

    def test_bounds(self):
        doc=sample();doc['messages'][0]['surfaceUpdate']['components'][0]['component']['Column']['children']['explicitList']*=3
        self.assertTrue(render(doc)['fallback'])
        doc=sample();doc['messages'][1]['dataModelUpdate']['contents'][0]['valueString']='X'*21
        self.assertTrue(render(doc)['fallback'])
