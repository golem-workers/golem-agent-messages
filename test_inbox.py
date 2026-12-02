import os
import tempfile
import threading
import unittest
from inbox import Store, Conflict


class QueueTest(unittest.TestCase):
    def test_restart_and_duplicate_signals(self):
        with tempfile.TemporaryDirectory() as d:
            s = Store(os.path.join(d,'inbox.sqlite'))
            lost = s.enqueue('owner','interrupted')
            self.assertEqual(s.claim()['id'],lost)
            mid = s.enqueue('key:1','hi',idem='one')
            self.assertEqual(mid,s.enqueue('key:1','hi',idem='one'))
            with self.assertRaises(Conflict):
                s.enqueue('key:1','other',idem='one')
            s = Store(s.path)
            stop = threading.Event()
            seen = []
            def handler(row):
                seen.append(row['id'])
                stop.set()
                return 'answered','hello'
            s.wake.set()
            s.wake.set()
            s.run(handler,stop)
            self.assertEqual(seen,[mid])
            self.assertEqual(s.get(mid)['status'],'answered')
            self.assertEqual(s.get(lost)['status'],'unknown')
            self.assertIsNone(s.claim())
