"""Run from daemon with python3 -B -m unittest test_card_catalog."""
from copy import deepcopy
import json
from pathlib import Path
import runpy
import unittest

from card_catalog import project
from sources import pack

TERMINAL = Path(__file__).resolve().parents[1] / 'terminal'


def example(name='demo'):
    return json.loads((TERMINAL / 'examples/a2ui' / (name + '.json')).read_bytes())


def components(doc):
    return doc['messages'][0]['surfaceUpdate']['components']


def component(doc, key):
    node = next(n for n in components(doc) if n['id'] == key)
    return next(iter(node['component'].values()))


class Catalog(unittest.TestCase):
    def test_demo(self):
        doc = example()
        original = deepcopy(doc)
        result = project(doc)
        pack(result)
        self.assertEqual(result['summary'], doc['summary'])
        self.assertEqual(result['rows'], [
            dict(id='volume', kind='slider', label='音量', value=35, action='set_volume'),
            dict(id='power', kind='switch', label='电源', value=True, action='set_power'),
            dict(id='mode', kind='selector', label='模式', value=1, options=['音乐','人声','影院'], action='set_mode'),
            dict(id='battery', kind='progress', label='电量', value=76),
            dict(id='apply', kind='button', label='应用设置', action='apply'),
            dict(id='note', kind='text', label='模拟音响'),
            dict(id='info', kind='card', label='演示事件不会控制真实设备'),
        ])
        result['rows'][2]['options'].clear()
        self.assertEqual(doc, original)

    def test_legacy(self):
        old = runpy.run_path(str(TERMINAL / 'apps/cards/collect.py'))
        for doc in (old['sample'](), example('status')):
            with self.subTest(summary=doc['summary']):
                rows = project(doc)['rows']
                self.assertEqual(rows[-1]['action'], 'refresh')
                self.assertEqual([dict(kind=r['kind'], label=r['label']) for r in rows], old['render'](doc)['rows'])
        self.assertEqual(rows[-1]['label'], '重新读取')

    def test_binding_updates_and_literals(self):
        doc = example()
        component(doc, 'volume')['label'] = {'path': '/name'}
        component(doc, 'power')['value'] = {'literalBoolean': False}
        doc['messages'].append({'dataModelUpdate': {'surfaceId': 'panel', 'contents': [
            {'key': 'name', 'valueString': '音量' * 4}, {'key': 'volume', 'valueNumber': 0},
            {'key': 'mode', 'valueNumber': 3}]}})
        rows = project(doc)['rows']
        self.assertEqual(rows[0]['label'], '音量' * 4)
        self.assertEqual(rows[0]['value'], 0)
        self.assertIs(rows[1]['value'], False)
        self.assertEqual(rows[2]['value'], 3)
        component(doc, 'volume')['value'] = {'literalNumber': 100}
        self.assertEqual(project(doc)['rows'][0]['value'], 100)

    def test_invalid_controls(self):
        cases = [
            ('volume', 'value', {'literalNumber': v}) for v in (True, -1, 101, 9.5, '20', None)
        ] + [('mode', 'options', opts) for opts in ([], ['单'], ['A'] * 5, ['A',''], ['A','字' * 5], [1,2], 'AB')]
        cases += [
            ('volume', 'label', {'literalString': '字' * 9}), ('volume', 'value', {'path':'/missing'}),
            ('power', 'value', {'literalBoolean': 1}), ('power', 'value', {'path':'/volume'}),
            ('mode', 'value', {'literalNumber': 0}), ('mode', 'value', {'literalNumber': 4}),
            ('battery', 'value', {'literalNumber': 101}), ('battery', 'action', {'name':'save'}),
            ('caption', 'text', {'literalString': '字' * 9}), ('note', 'text', {'literalString': 'x\n'}),
            ('volume', 'label', {'literalString':'x', 'path':'/meter'}), ('mode', 'action', {'name':'refresh'}),
            ('apply', 'action', {'name':'apply', 'script':'anything'}), ('apply', 'child', 'power'),
            ('volume', 'url', 'https://example.org'), ('power', 'action', {'name':'a;id'}),
            ('apply', 'action', {'name':'a' * 17}), ('note', 'text', {'literalString': '字' * 21}),
        ]
        for key, field, value in cases:
            with self.subTest(key=key, field=field, value=value):
                doc = example()
                component(doc, key)[field] = value
                with self.assertRaises(ValueError):
                    project(doc)

    def test_types_and_budget(self):
        for doc in (None, {}, (), example() | {'script':'x'}, example() | {'summary':'\ud800'},
                    example() | {'summary':'字' * 21}, example() | {'summary':'x' * 16385},
                    example() | {'messages': [None]}, example() | {'messages': [{}] * 13}):
            with self.assertRaises(ValueError):
                project(doc)
        for invalid in ('1alpha', 'a.b', 'x' * 17, '中文', [], None):
            doc = example()
            components(doc)[0]['id'] = invalid
            with self.assertRaises(ValueError):
                project(doc)

    def test_tree(self):
        for refs in (['root'], ['note', 'note'], ['unknown'], [], ['info'], 'note'):
            doc = example()
            component(doc, 'details')['children']['explicitList'] = refs
            with self.assertRaises(ValueError):
                project(doc)
        doc = example()
        components(doc).append(components(doc)[1])
        with self.assertRaises(ValueError):
            project(doc)
        doc = example()
        components(doc)[1]['component'] = {'Script': {}}
        with self.assertRaises(ValueError):
            project(doc)
        doc = example()
        component(doc, 'details')['children']['explicitList'] = ['more']
        components(doc).append({'id':'more', 'component':{'List':{'children':{'explicitList':['note', 'info']}}}})
        with self.assertRaises(ValueError):
            project(doc)

    def test_row_limit(self):
        doc = example()
        for i in range(6):
            key = 'extra-' + str(i)
            components(doc).append({'id':key, 'component':{'Text':{'text':{'literalString':'字' * 20}}}})
            component(doc, 'root')['children']['explicitList'].append(key)
            if i == 4:
                self.assertEqual(len(project(doc)['rows']), 12)
                pack(project(doc))
        with self.assertRaises(ValueError):
            project(doc)
