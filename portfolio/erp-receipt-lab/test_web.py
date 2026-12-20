"""End-to-end tests of HTML form routes, escaping and persistence."""
import tempfile
from pathlib import Path
import re
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen
from urllib.parse import urlencode

from web_app import make_server

class WebFlow(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/'workflow.sqlite3'
        self.start()
    def start(self):
        self.server=make_server(self.db,0)
        self.worker=Thread(target=self.server.serve_forever,kwargs={'poll_interval':.02},daemon=True)
        self.worker.start()
        self.addCleanup(self.stop,self.server,self.worker)
        self.url=f'http://127.0.0.1:{self.server.server_port}'
        _,_,html=self.read('/')
        self.token=re.search('name="token" value="([^"]+)"',html)[1]
    def stop(self,server,worker):
        if worker.is_alive(): server.shutdown();worker.join(timeout=5);server.server_close()
    def read(self, path, data=None):
        try:
            res=urlopen(self.url+path,data=data,timeout=5)
        except HTTPError as e:
            res=e
        with res:
            return res.status,res.url,res.read().decode()
    def post(self,op,**params):
        params.setdefault('token',self.token)
        return self.read('/action',urlencode(dict(op=op,**params)).encode())
    def test_complete_purchase_cycle_and_restart(self):
        status,url,html=self.post('sample')
        rid=re.search(r'id=([^&]+)',url)[1]
        self.assertEqual(status,200)
        self.assertIn('主管审批',html)
        self.assertEqual(self.post('order',rid=rid,id='PO-T1',supplier='S01',p_A=1250,p_B=200)[0],422)
        self.assertIn('生成采购单',self.post('approve',rid=rid)[2])
        status,_,html=self.post('order',rid=rid,id='PO-T1',supplier='S01',p_A=1250,p_B=200)
        self.assertIn('采购单 PO-T1',html)
        origin=dict(rid=rid,pid='PO-T1',line=1)
        self.assertIn('待收 40，可核票 60',self.post('receive',**origin,doc='GR1',qty=60,wh='WH-A')[2])
        self.assertIn('超出待收数量',self.post('receive',**origin,doc='GR2',qty=41,wh='WH-B')[2])
        self.assertEqual(self.post('receive',**origin,doc='GR1',qty=1,wh='WH-A')[0],422)
        self.assertIn('超过实收',self.post('bill',**origin,doc='INV1',qty=100,cents=1250)[2])
        self.assertIn('单价与采购单不一致',self.post('bill',**origin,doc='INV1',qty=60,cents=1260)[2])
        self.assertEqual(self.post('bill',**origin,doc='INV1',qty=60,cents=1250)[0],200)
        self.assertEqual(self.post('receive',**origin,doc='GR2',qty=40,wh='WH-B')[0],200)
        self.assertIn('已收齐',self.post('bill',**origin,doc='INV2',qty=40,cents=1250)[2])
        self.assertEqual(self.post('receive',rid=rid,pid='PO-T1',line=2,doc='GR3',qty=50,wh='WH-A')[0],200)
        self.assertEqual(self.post('bill',rid=rid,pid='PO-T1',line=2,doc='INV3',qty=50,cents=200)[0],200)
        self.assertIn('全部核对完毕',self.read('/')[2])
        self.stop(self.server,self.worker);self.start()
        self.assertIn('<td>WH-B</td><td>A</td><td>40</td>',self.read('/stock')[2])
        self.assertIn('INV2',self.read('/audit')[2])
    def test_invalid_forms_and_visual_resources(self):
        self.assertEqual(self.post('sample',token='invalid')[0],403)
        self.assertEqual(self.read('/style.css')[0],200)
        self.assertEqual(self.read('/request?id=missing')[0],404)
        self.assertEqual(self.post('request',id='PR-TEST',a=0,b=0)[0],422)
        self.assertEqual(self.post('request',id='PR-TEST',a=3,b=0)[0],200)
        self.assertEqual(self.post('request',id='PR-TEST',a=3,b=0)[0],422)

if __name__=='__main__': unittest.main()
