import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts/verify'))
from accept import ready
from summarize import summarize

class Monitor(unittest.TestCase):
    def test_health_and_staleness(self):
        data=[dict(at=t) for t in (100,115,130)]
        for row in data:
            for name in ['baidu','cloudflare','google','youtube']:
                row['www.'+name+'.com']=['200','0.007','1.21']
        self.assertTrue(ready(data,140))
        self.assertFalse(ready(data,180))
        self.assertFalse(ready(data[:2],120))
        data[1]['www.google.com']=['000','0','7.000']
        self.assertTrue(ready(data,140))
        self.assertEqual(summarize(data)['www.google.com']['errors'],1)
        data[1]['www.cloudflare.com']=['500','0','0.100']
        self.assertFalse(ready(data,140))
        self.assertFalse(ready([data[0]]*3,100))
