"""Local browser UI for the ERP learning model; no third-party dependencies."""
import argparse
from dataclasses import dataclass
from decimal import Decimal
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import secrets
import sqlite3
from urllib.parse import parse_qs, urlsplit, urlencode
import webbrowser
from threading import Timer

from model import ERP, RuleError

HERE = Path(__file__).resolve().parent
STYLE = (HERE/'web_style.css').read_bytes()
LIMIT = 16384

def esc(value): return escape(str(value), quote=True)
def link(path, **values): return path+'?'+urlencode(values) if values else path
def money(cents): return f'{Decimal(cents)/100:.2f}'
def badge(text): return '<span class="badge">'+esc(text)+'</span>'
def table(headers, rows):
    if not rows: return '<p class="empty">还没有记录。</p>'
    return ('<div class="grid"><table><thead><tr>'+''.join('<th>'+esc(h)+'</th>' for h in headers)
            +'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+v+'</td>' for v in row)+'</tr>' for row in rows)
            +'</tbody></table></div>')
def fields(name,label,value='',number=False,optional=False):
    props=' type="number" min="'+('0' if optional else '1')+'" max="10000000" step="1"' if number else ' maxlength="30"'
    return '<label>'+esc(label)+'<input name="'+esc(name)+'" value="'+esc(value)+'"'+props+('' if optional else ' required')+'></label>'
def select(name,label,options):
    return '<label>'+esc(label)+'<select name="'+esc(name)+'">'+''.join('<option value="'+esc(k)+'">'+esc(v)+'</option>' for k,v in options)+'</select></label>'

def form(token,op,title,body,**ids):
    hidden = dict(token=token,op=op,**ids)
    return ('<form action="/action" method="post">'+''.join('<input type="hidden" name="'+esc(k)+'" value="'+esc(v)+'">' for k,v in hidden.items())
            +'<div class="inputs">'+body+'</div><button>'+esc(title)+'</button></form>')
def details(title,body,opened=False):
    return ('<details open>' if opened else '<details>')+'<summary>'+esc(title)+'</summary>'+body+'</details>'
def layout(title,desc,body,error='',ok=''):
    notice=('<p role="alert" class="alert error">'+esc(error)+'</p>' if error else
            '<p role="status" class="alert success">'+esc(ok)+'</p>' if ok else '')
    return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            '<title>'+esc(title)+' · 采购与库存</title><link rel="stylesheet" href="/style.css"><header><div class="bar">'
            '<a class="brand" href="/">采购与库存</a><nav><a href="/">工作台</a><a href="/stock">库存</a><a href="/audit">审计</a></nav></div></header>'
            '<main><p class="kicker">ERP 实施作品集 / 本地演示</p><h1>'+esc(title)+'</h1><p class="lead">'+esc(desc)+'</p>'
            +notice+body+'<footer>使用模拟资料。角色用于展示流程，不是生产登录和权限系统。</footer></main></html>')

@dataclass
class App:
    database: Path
    token: str

def dashboard(e,token):
    records=list(e.db.execute('''SELECT r.*,p.id po FROM requisition r LEFT JOIN purchase p ON r.id=p.req ORDER BY r.rowid DESC'''))
    rows=[]
    for r in records:
        status=r['state']
        if r['po']:
            lines=[e.line(r['po'],x['line']) for x in e.db.execute('SELECT line FROM po_line WHERE po=?',(r['po'],))]
            status=('全部核对完毕' if all(x['qty']==x['received']==x['invoiced'] for x in lines)
                    else '待收货' if any(x['qty']>x['received'] for x in lines) else '待核对发票')
        rows.append([f'<a class="doc" href="{esc(link("/request",id=r["id"]))}">{esc(r["id"])}</a>',
                     esc(r['requester']),esc(r['po'] or '—'),badge(status)])
    content=table(['请购单','申请角色','采购单','当前进度'],rows)
    sample=form(token,'sample','新建模拟请购单','<p class="help">样例：螺栓 100 件、垫片 50 件。只创建请购，不替你审批或收货。</p>')
    manual=form(token,'request','提交请购',fields('id','请购编号','PR-001')+
        fields('a','螺栓数量',100,True,True)+fields('b','垫片数量',50,True,True))
    return '采购工作台','先打开一张单，再完成当前步骤。',content+details('加载一张样例',sample,opened=not rows)+details('手工创建请购',manual)

def request_page(e,token,rid):
    r=e.one('SELECT * FROM requisition WHERE id=?',(rid,))
    if r is None: return None
    purchase=e.one('SELECT * FROM purchase WHERE req=?',(rid,))
    req=list(e.db.execute('SELECT req_line.*,item.name FROM req_line JOIN item USING(sku) WHERE req=? ORDER BY sku',(rid,)))
    content='<p class="steps">请购 → 审批 → 下单 → 收货 → 发票核对</p>'
    if purchase is None:
        content+=table(['物料','请购数量'],[[esc(f'{x["sku"]} / {x["name"]}'),esc(x['qty'])] for x in req])
        if r['state']=='待审批':
            content+='<section><h2>主管审批</h2>'+form(token,'approve','审批通过','<p class="help">此处以模拟主管角色确认。审批不会增加库存。</p>',rid=rid)+'</section>'
        else:
            suppliers=e.db.execute('SELECT id,name FROM supplier ORDER BY id')
            pricefields=''.join(fields('p_'+x['sku'],x['name']+'单价（分）',1250 if x['sku']=='A' else 200,True) for x in req)
            content+='<section><h2>生成采购单</h2>'+form(token,'order','生成采购单',fields('id','采购单号',rid.replace('PR','PO',1) if rid.startswith('PR') else 'PO-'+rid[:22])+select('supplier','供应商',[(x['id'],x['name']) for x in suppliers])+pricefields,rid=rid)+'</section>'
        return '请购单 '+rid, '当前状态：'+r['state'],content
    pid=purchase['id']
    rows=[e.line(pid,x['line']) for x in e.db.execute('SELECT line FROM po_line WHERE po=? ORDER BY line',(pid,))]
    content+=table(['行号','物料','订购','实收','待收','已核票','单价（元）','状态'],
      [[esc(x['line']),esc(x['sku']),esc(x['qty']),esc(x['received']),esc(x['qty']-x['received']),
        esc(x['invoiced']),esc(money(x['cents'])),badge(x['state'])] for x in rows])
    wh=[(x['id'],x['id']) for x in e.db.execute('SELECT id FROM warehouse ORDER BY id')]
    for x in rows:
        no=x['line']; remaining=x['qty']-x['received']; unbilled=x['received']-x['invoiced']
        if remaining or unbilled:
            body=''
            if remaining:
                body+='<h3>分批收货</h3>'+form(token,'receive','登记实际收货',
                  fields('doc','唯一收货凭证')+select('wh','到货仓库',wh)+fields('qty','实收数量',min(remaining,60),True),
                  rid=rid,pid=pid,line=no)
            if unbilled:
                body+='<h3>发票核对</h3>'+form(token,'bill','核对并记账',
                  fields('doc','唯一发票凭证')+fields('qty','本次开票数量',unbilled,True)+fields('cents','发票单价（分）',x['cents'],True),
                  rid=rid,pid=pid,line=no)
            content+=details(f'第 {no} 行 / {x["sku"]}：待收 {remaining}，可核票 {unbilled}',body)
    rec=list(e.db.execute('SELECT doc,line,wh,qty FROM receipt WHERE po=? ORDER BY rowid',(pid,)))
    inv=list(e.db.execute('SELECT doc,line,qty,cents FROM invoice WHERE po=? ORDER BY rowid',(pid,)))
    content+=details('查看已登记的收货凭证',table(['凭证','采购行','仓库','数量'],[[esc(v) for v in row] for row in rec]))
    content+=details('查看已核对的发票',table(['发票','采购行','数量','单价（元）'],
      [[esc(z[0]),esc(z[1]),esc(z[2]),esc(money(z[3]))] for z in inv]))
    return '采购单 '+pid,'来源：'+rid+'。到货才增加库存，有实收才能核对对应发票。',content

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*_): pass
    def allowed(self):
        return self.headers.get('Host')==f'127.0.0.1:{self.server.server_port}'
    def send_bytes(self,code,data,kind='text/html; charset=utf-8'):
        self.send_response(code)
        self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'none'; style-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers();self.wfile.write(data)
    def page(self,target,status=200,error=''):
        url=urlsplit(target); params=parse_qs(url.query);token=self.server.app.token
        with ERP(self.server.app.database) as e:
            if url.path=='/': result=dashboard(e,token)
            elif url.path=='/request': result=request_page(e,token,params.get('id',[''])[0])
            elif url.path=='/stock': result=('分仓库存','来源：已成功过账的库存流水。',table(['仓库','物料','数量'],
                     [[esc(x['wh']),esc(x['sku']),esc(x['qty'])] for x in e.balances()]))
            elif url.path=='/audit': result=('操作审计','只列成功的业务动作，失败动作不会入账。',table(['顺序','模拟角色','动作','单号','说明'],
                     [[esc(x[k]) for k in ('seq','actor','kind','ref','detail')] for x in reversed(e.audit())]))
            else: result=None
        if not result: status=404;result=('找不到单据','可以返回工作台继续。','<a href="/">返回工作台</a>')
        ok='已保存，可以继续下一步。' if status==200 and params.get('ok')==['1'] else ''
        self.send_bytes(status,layout(*result,error=error,ok=ok).encode())
    def do_GET(self):
        if not self.allowed(): return self.send_bytes(403,b'Local host only','text/plain')
        if self.path=='/style.css': return self.send_bytes(200,STYLE,'text/css; charset=utf-8')
        self.page(self.path)
    def do_POST(self):
        origin=f'http://127.0.0.1:{self.server.server_port}'
        if not self.allowed() or self.headers.get('Origin',origin)!=origin:
            return self.send_bytes(403,b'Local host only','text/plain')
        if self.path!='/action': return self.send_bytes(404,b'Not found','text/plain')
        if self.headers.get_content_type()!='application/x-www-form-urlencoded':
            return self.send_bytes(415,b'Form required','text/plain')
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 1<=size<=LIMIT: raise ValueError()
            values=parse_qs(self.rfile.read(size).decode(),max_num_fields=32,keep_blank_values=True)
            if any(len(v)!=1 for v in values.values()): raise ValueError()
            f={k:v[0] for k,v in values.items()}
        except (ValueError,UnicodeError):
            return self.send_bytes(400,b'Invalid form','text/plain')
        if not secrets.compare_digest(f.get('token','').encode(),self.server.app.token.encode()):
            return self.send_bytes(403,b'Reopen the local app','text/plain')
        op=f.get('op'); rid=f.get('rid','')
        back=link('/request',id=rid) if rid else '/'
        def ident(key):
            v=f.get(key,'').strip()
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,30}',v): raise RuleError('编号只能用字母、数字、短横线或下划线。')
            return v
        def num(key,optional=False):
            v=f.get(key,'').strip()
            if optional and not v: return 0
            if not (v.isascii() and v.isdecimal() and len(v)<=8 and (0 if optional else 1)<=int(v)<=10000000):
                raise RuleError('请填写有效的整数数量或单价。')
            return int(v)
        try:
            with ERP(self.server.app.database) as e:
                if op=='sample':
                    rid='PR-'+secrets.token_hex(3).upper()
                    e.request(rid,'演示内勤',[('A',100),('B',50)])
                elif op=='request':
                    rid=ident('id'); lines=[(k,q) for k in ('A','B') if (q:=num(k.lower(),True))]
                    e.request(rid,'演示内勤',lines)
                elif op=='approve': e.approve(ident('rid'),'演示主管')
                elif op=='order':
                    prices={k[2:]:num(k) for k in f if k.startswith('p_')}
                    e.order(ident('id'),ident('rid'),ident('supplier'),'演示采购',prices)
                elif op in ('receive','bill'):
                    pid=ident('pid')
                    match=e.one('SELECT 1 FROM purchase WHERE id=? AND req=?',(pid,ident('rid')))
                    if not match: raise RuleError('采购单与请购来源不一致。')
                    if op=='receive': e.receive(ident('doc'),pid,num('line'),ident('wh'),num('qty'),'演示仓库')
                    else: e.bill(ident('doc'),pid,num('line'),num('qty'),num('cents'),'演示财务')
                else: raise RuleError('操作不存在。')
        except RuleError as x:
            return self.page(back,422,error=str(x).split('：',1)[0] if str(x).startswith('记录重复或主数据') else str(x))
        except sqlite3.Error:
            return self.page(back,503,error='数据库暂不可用；请关闭其他用同一数据库的程序后重试。')
        self.send_response(303);self.send_header('Location',link('/request',id=rid,ok=1));self.send_header('Content-Length','0');self.end_headers()

def make_server(db,port=8765):
    s=ThreadingHTTPServer(('127.0.0.1',port),Handler)
    s.app=App(Path(db),secrets.token_urlsafe(24))
    return s
def main():
    p=argparse.ArgumentParser(description='ERP 本地浏览器演示')
    p.add_argument('--port',type=int,default=8765)
    p.add_argument('--db',type=Path,default=Path.home()/'erp-web-demo.sqlite3')
    p.add_argument('--open',action='store_true');a=p.parse_args()
    try:
        with make_server(a.db,a.port) as s:
            url=f'http://127.0.0.1:{s.server_port}/'
            print('ERP 演示：'+url+' （Ctrl+C 停止）',flush=True)
            if a.open: Timer(.25,webbrowser.open,args=(url,)).start()
            s.serve_forever()
    except KeyboardInterrupt: pass
    except OSError as e: p.exit(1,f'无法启动，请检查端口是否已被占用：{e}\n')
if __name__=='__main__': main()
