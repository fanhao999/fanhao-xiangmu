"""本地模拟 API 的需求验收、边界和回归测试，无外部服务。"""
import argparse, json, threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

class MockAPI(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_POST(self):
        if self.path != '/orders':
            return self.reply(404,{'error':'NOT_FOUND'})
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 1 <= length <= 4096:
                return self.reply(400,{'error':'INVALID_INPUT'})
            body=json.loads(self.rfile.read(length))
            qty=body.get('qty') if isinstance(body,dict) else None
        except (ValueError,UnicodeError):
            qty=None
        if type(qty) is not int or not 1 <= qty <= self.server.upper_bound:
            return self.reply(400,{'error':'INVALID_QTY'})
        self.reply(201,{'order_id':'SIM-01','qty':qty})
    def reply(self,status,body):
        data=json.dumps(body).encode()
        self.send_response(status); self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)

CASES=[('最小值',1,201),('最大值',100,201),('小于最小值',0,400),('超过最大值',101,400),
       ('缺失数量',None,400),('布尔值不是整数',True,400),('不把字符串当数字','2',400)]
def run(upper_bound=100):
    rows=[]
    with ThreadingHTTPServer(('127.0.0.1',0),MockAPI) as server:
        server.upper_bound=upper_bound
        port=server.server_port
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        try:
            for index,(name,qty,expected) in enumerate(CASES,1):
                req=Request(f'http://127.0.0.1:{port}/orders',
                            data=json.dumps({} if qty is None else {'qty':qty}).encode(),
                            headers={'Content-Type':'application/json'},method='POST')
                try:
                    res=urlopen(req,timeout=5)
                except HTTPError as exc:
                    res=exc
                with res:
                    status, body=res.status,json.load(res)
                expected_body={'order_id':'SIM-01','qty':qty} if expected==201 else {'error':'INVALID_QTY'}
                rows.append({'id':f'QA-{index:02}', 'case':name,'pass':status==expected and body==expected_body,
                             'request':{} if qty is None else {'qty':qty},
                             'expected':expected,'actual':status,'expected_body':expected_body,'body':body})
        finally:
            server.shutdown();worker.join()
    return rows
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--test',action='store_true')
    p.add_argument('--simulate-regression',action='store_true')
    p.add_argument('--report',type=Path);a=p.parse_args()
    rows=run(99 if a.simulate_regression else 100)
    if a.test:
        failures=[r for r in run(99) if not r['pass']]
        assert len(failures)==1 and failures[0]['id']=='QA-02'
    report=json.dumps({'cases':rows,'defects':[x for x in rows if not x['pass']]},ensure_ascii=False,indent=2)
    if a.report:
        with a.report.open('x',encoding='utf-8') as out: out.write(report)
    print(report)
    raise SystemExit(0 if all(x['pass'] for x in rows) else 1)
