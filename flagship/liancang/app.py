"""Local-only HTTP entry point. No third-party runtime dependencies."""
import argparse
import csv
from datetime import date, timedelta
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import secrets
from urllib.parse import parse_qs, urlsplit
import webbrowser

from store import Store
from workflow import ROLES, RULES, RuleError, command, execute
from views import index, link

ASSETS = Path(__file__).resolve().parent

def seed(store):
    with store.connect(write=True) as db:
        if db.execute("SELECT 1 FROM requests LIMIT 1").fetchone():
            raise RuleError("只在空数据库中载入演示案例。")
        due = (date.today()+timedelta(days=14)).isoformat()
        late = (date.today()+timedelta(days=21)).isoformat()
        def do(action, data):
            rid, detail = command(db, action, data)
            db.execute("INSERT INTO events(request_id,role,action,detail) VALUES (?,?,?,?)",
                       (rid,RULES[action][0],action,detail))
            return rid
        rid = do("request",{"item":"加厚包装箱","qty":100,"due":due})
        do("approve",{"request_id":rid})
        do("quote",{"request_id":rid,"supplier":"远桥包装（模拟）","cents":320,"eta":late})
        do("quote",{"request_id":rid,"supplier":"海岬纸品（模拟）","cents":350,"eta":due})
        qid = db.execute("SELECT id FROM quotes WHERE request_id=? AND eta=?",(rid,due)).fetchone()[0]
        do("order",{"request_id":rid,"quote_id":qid})
        return rid

def make_server(db_path, port=0):
    store, token = Store(db_path), secrets.token_urlsafe(32)
    css = (ASSETS/"style.css").read_text(encoding="utf-8")
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def response(self, status, body, mime="text/html; charset=utf-8", **headers):
            content = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type",mime)
            self.send_header("Content-Length",str(len(content)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Security-Policy","default-src 'none'; style-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
            for k,v in headers.items():
                self.send_header(k,v)
            self.end_headers()
            self.wfile.write(content)

        def local(self):
            hosts = {f"{h}:{self.server.server_port}" for h in ("127.0.0.1","localhost")}
            if self.headers.get("Host") not in hosts:
                self.response(403,"仅支持本机访问。","text/plain; charset=utf-8")
                return False
            return True

        def do_GET(self):
            if not self.local():
                return
            parsed = urlsplit(self.path)
            args = dict((k,v[0]) for k,v in parse_qs(parsed.query,max_num_fields=16).items()) if parsed.query.count("&")<16 else {}
            if parsed.path == "/style.css":
                return self.response(200,css,"text/css; charset=utf-8")
            if parsed.path == "/api/v1/workspace":
                return self.response(200,json.dumps(store.snapshot(),ensure_ascii=False),"application/json; charset=utf-8")
            if parsed.path == "/audit.csv":
                target = io.StringIO()
                writer = csv.writer(target)
                writer.writerow(["流水ID","请购单ID","角色","动作","时间UTC"])
                writer.writerows((x["id"],x["request_id"],ROLES[x["role"]],RULES[x["action"]][1],x["at"])
                                 for x in store.audit_csv())
                return self.response(200,"\ufeff"+target.getvalue(),"text/csv; charset=utf-8",
                                     **{"Content-Disposition":'attachment; filename="operation-audit.csv"'})
            if parsed.path != "/":
                return self.response(404,"页面不存在。","text/plain; charset=utf-8")
            role = args.get("role","office")
            page = args.get("page","all")
            raw = args.get("id","")
            rid = int(raw) if raw.isascii() and raw.isdecimal() and len(raw)<12 else None
            data = store.snapshot()
            if rid is not None and not any(r["id"]==rid for r in data["requests"]):
                return self.response(404,"请购单不存在。","text/plain; charset=utf-8")
            return self.response(200,index(data,role if role in ROLES else "office",
                                           page if page in {"all","orders","quality","audit"} else "all",rid,token,
                                           "操作已保存。" if args.get("saved")=="1" else ""))

        def do_POST(self):
            if not self.local():
                return
            if self.path != "/actions":
                return self.response(404,"未知路径。","text/plain; charset=utf-8")
            if self.headers.get_content_type()!="application/x-www-form-urlencoded":
                return self.response(415,"不支持该表单格式。","text/plain; charset=utf-8")
            try:
                size = int(self.headers.get("Content-Length","0"))
                if not 0 < size <= 8192:
                    raise ValueError
                raw = self.rfile.read(size).decode("utf-8",errors="strict")
                args = {k:v[0] for k,v in parse_qs(raw,keep_blank_values=True,max_num_fields=24).items()}
            except (ValueError,UnicodeError):
                return self.response(400,"表单格式有误。","text/plain; charset=utf-8")
            supplied = args.get("token","").encode("utf-8")
            if not hmac.compare_digest(supplied,token.encode("ascii")):
                return self.response(403,"请从工作台重新打开页面提交。","text/plain; charset=utf-8")
            role, action = args.get("role","office"), args.get("action","")
            origin = self.headers.get("Origin")
            if origin and origin != f"http://{self.headers['Host']}":
                return self.response(403,"不接受跨站提交。","text/plain; charset=utf-8")
            page = "orders" if action in {"sale","ship","sign"} else "all"
            try:
                if action=="demo":
                    if role!="office":
                        raise RuleError("演示由内勤载入。",403)
                    rid=seed(store)
                else:
                    rid=execute(store,role,action,args)
            except RuleError as err:
                key=args.get("request_id","")
                rid=int(key) if key.isascii() and key.isdecimal() and len(key)<12 else None
                return self.response(err.status,index(store.snapshot(),role if role in ROLES else "office",
                                                       page,rid if page=="all" else None,token,str(err)))
            return self.response(303,"已保存。",Location=link(role,page,rid if page=="all" else None)+"&saved=1")
    return ThreadingHTTPServer(("127.0.0.1",port),Handler)

def main():
    parser=argparse.ArgumentParser(description="联仓 · 供应链协同平台（本机演示）")
    parser.add_argument("--db",type=Path,default=Path.home()/"liancang-demo.sqlite3")
    parser.add_argument("--port",type=int,default=8790)
    parser.add_argument("--open",action="store_true",help="启动时自动打开浏览器")
    args=parser.parse_args()
    with make_server(args.db,args.port) as http:
        url=f"http://127.0.0.1:{http.server_port}/"
        print(f"打开 {url} （Ctrl+C 结束）",flush=True)
        if args.open:
            webbrowser.open(url)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass

if __name__=="__main__":
    main()
