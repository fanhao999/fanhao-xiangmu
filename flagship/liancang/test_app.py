"""HTTP acceptance tests against the same routes a browser uses."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import json
from pathlib import Path
import re
import tempfile
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

from app import make_server

class Acceptance(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"test.sqlite3"
        self.start()

    def start(self):
        srv=make_server(self.path)
        worker=Thread(target=srv.serve_forever,kwargs={"poll_interval":.02},daemon=True)
        worker.start()
        self.addCleanup(self.stop,srv,worker)
        self.srv,self.worker=srv,worker
        self.base=f"http://127.0.0.1:{srv.server_port}"
        self.token=re.search(r'name="token" value="([^"]+)"',self.get("/")[1])[1]

    def stop(self,srv,worker):
        if worker.is_alive():
            srv.shutdown()
            worker.join(timeout=5)
            srv.server_close()

    def get(self,path,data=None):
        try:
            res=urlopen(self.base+path,data=data,timeout=5)
        except HTTPError as err:
            res=err
        with res:
            return res.status,res.read().decode("utf-8")

    def send(self,role,action,**kwargs):
        args=dict(role=role,action=action,token=self.token)
        args.update(kwargs)
        return self.get("/actions",urlencode(args).encode())

    def state(self):
        return json.loads(self.get("/api/v1/workspace")[1])

    def test_demo_end_to_end(self):
        self.assertEqual(self.send("office","demo")[0],200)
        self.assertEqual(self.send("office","demo")[0],409)
        rid=self.state()["requests"][0]["id"]
        self.assertEqual(self.send("office","close",request_id=rid)[0],409)
        self.assertEqual(self.send("warehouse","receive",request_id=rid,ref="GR-01",received=98,damaged=2)[0],200)
        self.assertEqual(self.send("warehouse","receive",request_id=rid,ref="GR-01",received=1,damaged=0)[0],409)
        case=self.state()["cases"][0]
        self.assertEqual(self.send("quality","resolve",request_id=rid,case_id=case["id"],resolution="补货后复核")[0],409)
        self.assertIn("待补 4 件",self.get(f"/?id={rid}")[1])
        self.assertEqual(self.send("warehouse","receive",request_id=rid,ref="GR-02",received=5,damaged=0)[0],409)
        self.assertEqual(self.send("warehouse","receive",request_id=rid,ref="GR-02",received=4,damaged=0)[0],200)
        self.assertIn("质量异常",self.send("office","close",request_id=rid)[1])
        self.assertEqual(self.send("quality","resolve",request_id=rid,case_id=case["id"],resolution="补货后复核")[0],200)
        self.assertEqual(self.send("office","close",request_id=rid)[0],200)
        s=self.state()
        self.assertEqual((s["requests"][0]["state"],s["cases"][0]["state"]),("closed","closed"))
        self.assertEqual(len(s["events"]),9)
        self.assertIn("关闭请购",self.get("/audit.csv")[1])
        self.stop(self.srv,self.worker)
        self.start()
        self.assertEqual(self.state(),s)

    def test_purchase_to_customer_signature(self):
        self.send("office","demo")
        rid=self.state()["requests"][0]["id"]
        self.assertEqual(self.send("office","sale",request_id=rid,customer="模拟店",qty=25)[0],409)
        self.assertEqual(self.send("warehouse","receive",request_id=rid,ref="FULL",received=100,damaged=0)[0],200)
        self.assertEqual(self.send("office","close",request_id=rid)[0],200)
        status,html=self.send("office","sale",request_id=rid,customer="模拟店",qty=25)
        self.assertEqual(status,200)
        self.assertIn("未发货",html)
        self.assertEqual(self.send("office","sale",request_id=rid,customer="另一个客户",qty=76)[0],409)
        sid=self.state()["sales"][0]["id"]
        self.assertIn("部分已发出",self.send("warehouse","ship",request_id=rid,sale_id=sid,ref="S-1",qty=10)[1])
        self.assertEqual(self.send("warehouse","ship",request_id=rid,sale_id=sid,ref="S-2",qty=16)[0],409)
        self.assertIn("已发出，待签收",self.send("warehouse","ship",request_id=rid,sale_id=sid,ref="S-2",qty=15)[1])
        for x in self.state()["shipments"]:
            self.assertEqual(self.send("dispatch","sign",request_id=rid,sale_id=sid,shipment_id=x["id"])[0],200)
        self.assertIn("已签收 25 件",self.get("/?page=orders")[1])
        self.assertEqual(self.send("dispatch","sign",request_id=rid,sale_id=sid,shipment_id=x["id"])[0],409)

    def test_request_roles_and_quote_deadline(self):
        now=date.today().isoformat()
        late=(date.today()+timedelta(days=2)).isoformat()
        self.assertEqual(self.send("office","request",item="<demo>",due=now,qty=80)[0],200)
        rid=self.state()["requests"][0]["id"]
        self.assertIn("&lt;demo&gt;",self.get(f"/?id={rid}")[1])
        self.assertEqual(self.send("buyer","approve",request_id=rid)[0],403)
        self.assertEqual(self.send("lead","approve",request_id=rid)[0],200)
        self.assertEqual(self.send("buyer","quote",request_id=rid,supplier="模拟",eta=late,cents=300)[0],200)
        qid=self.state()["quotes"][0]["id"]
        self.assertEqual(self.send("buyer","order",request_id=rid,quote_id=qid)[0],409)
        self.assertEqual(self.state()["orders"],[])
        self.assertEqual(self.send("buyer","quote",request_id=rid,supplier="准时",eta=now,cents=400)[0],200)
        qid=self.state()["quotes"][0]["id"]
        self.assertEqual(self.send("buyer","order",request_id=rid,quote_id=qid)[0],200)
        self.assertEqual(self.send("buyer","order",request_id=rid,quote_id=qid)[0],409)
        self.assertEqual(len(self.state()["orders"]),1)

    def test_concurrent_receive_and_bad_input(self):
        self.assertEqual(self.send("office","demo",token="invalid")[0],403)
        self.send("office","demo")
        rid=self.state()["requests"][0]["id"]
        self.assertEqual(self.send("warehouse","receive",request_id=rid,ref="malformed",received=2,damaged=3)[0],400)
        with ThreadPoolExecutor(2) as pool:
            codes=sorted(pool.map(lambda ref:self.send("warehouse","receive",request_id=rid,ref=ref,received=60,damaged=0)[0],("A","B")))
        self.assertEqual(codes,[200,409])
        self.assertEqual(len(self.state()["receipts"]),1)
        self.assertEqual(len(self.state()["events"]),6)

if __name__=="__main__":
    unittest.main()
