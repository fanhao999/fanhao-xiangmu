"""SQLite educational procurement and inventory domain model."""
from contextlib import contextmanager
from pathlib import Path
import sqlite3

class RuleError(ValueError):
    pass

def demand(condition, message):
    if not condition:
        raise RuleError(message)

class ERP:
    def __init__(self, path=':memory:'):
        self.db=sqlite3.connect(path)
        self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript(Path(__file__).with_name('schema.sql').read_text(encoding='utf-8'))
    def __enter__(self): return self
    def __exit__(self,*args): self.db.close()
    @contextmanager
    def tx(self):
        try:
            with self.db:
                self.db.execute('BEGIN IMMEDIATE')
                yield
        except sqlite3.IntegrityError as e:
            raise RuleError('记录重复或主数据/单据约束不满足：'+str(e)) from e
    def event(self, actor, kind, ref, detail=''):
        self.db.execute('INSERT INTO audit(actor,kind,ref,detail) VALUES (?,?,?,?)',(actor,kind,ref,detail))
    def one(self,sql,params=()):
        return self.db.execute(sql,params).fetchone()
    def request(self, rid, user, lines):
        demand(bool(lines),'请购单至少一行')
        with self.tx():
            self.db.execute('INSERT INTO requisition VALUES (?,?,?)',(rid,user,'待审批'))
            for sku, qty in lines:
                demand(type(qty) is int and qty>0,'请购数量应为正整数')
                self.db.execute('INSERT INTO req_line VALUES (?,?,?)',(rid,sku,qty))
            self.event(user,'提交请购',rid)
    def approve(self,rid,user):
        with self.tx():
            r=self.one('SELECT * FROM requisition WHERE id=?',(rid,))
            demand(r and r['state']=='待审批','仅待审批请购可以审批')
            demand(r['requester']!=user,'申请人不能审批自己的单据')
            self.db.execute("UPDATE requisition SET state='已审批' WHERE id=?",(rid,))
            self.event(user,'审批通过',rid)
    def order(self, pid, rid, supplier, user, prices):
        with self.tx():
            r=self.one('SELECT * FROM requisition WHERE id=?',(rid,))
            demand(r and r['state']=='已审批','请购审批后才能下单')
            lines=list(self.db.execute('SELECT sku,qty FROM req_line WHERE req=? ORDER BY sku',(rid,)))
            demand(set(prices)=={line['sku'] for line in lines},'报价物料应与已批请购一致')
            self.db.execute('INSERT INTO purchase VALUES (?,?,?)',(pid,rid,supplier))
            for no,row in enumerate(lines,1):
                p=prices[row['sku']]
                demand(type(p) is int and p>0,'单价须为正整数分')
                self.db.execute('INSERT INTO po_line VALUES (?,?,?,?,?)',(pid,no,row['sku'],row['qty'],p))
            self.db.execute("UPDATE requisition SET state='已下单' WHERE id=?",(rid,))
            self.event(user,'生成采购单',pid,rid)
    def line(self,pid,no):
        r=self.one('''SELECT p.*,
        COALESCE((SELECT SUM(qty) FROM receipt WHERE po=p.po AND line=p.line),0) received,
        COALESCE((SELECT SUM(qty) FROM invoice WHERE po=p.po AND line=p.line),0) invoiced
        FROM po_line p WHERE p.po=? AND p.line=?''',(pid,no))
        demand(r is not None,'采购单行不存在')
        result=dict(r)
        result['state']='已收齐' if r['received']==r['qty'] else ('部分收货' if r['received'] else '待收货')
        return result
    def receive(self, doc, pid, no, wh, qty, user):
        demand(type(qty) is int and qty>0,'收货数量应为正整数')
        with self.tx():
            l=self.line(pid,no)
            demand(l['received']+qty<=l['qty'],'超出待收数量')
            self.db.execute('INSERT INTO receipt VALUES (?,?,?,?,?)',(doc,pid,no,wh,qty))
            self.db.execute('INSERT INTO movement VALUES (?,?,?,?)',(doc,l['sku'],wh,qty))
            self.event(user,'收货入库',doc,f'{pid}/{no} {wh} +{qty}')
        return self.line(pid,no)
    def bill(self, doc, pid, no, qty, cents, user):
        demand(type(qty) is int and qty>0 and type(cents) is int and cents>0,'票据数量和单价须为正整数')
        with self.tx():
            l=self.line(pid,no)
            demand(l['invoiced']+qty<=l['received'],'累计发票数量超过实收')
            demand(cents==l['cents'],'发票单价与采购单不一致')
            self.db.execute('INSERT INTO invoice VALUES (?,?,?,?,?)',(doc,pid,no,qty,cents))
            self.event(user,'三单匹配通过',doc,f'{pid}/{no} 合计 {qty*cents} 分')
    def balances(self):
        return [dict(r) for r in self.db.execute('SELECT wh,sku,SUM(delta) qty FROM movement GROUP BY wh,sku ORDER BY wh,sku')]
    def audit(self):
        return [dict(r) for r in self.db.execute('SELECT seq, actor,kind,ref,detail FROM audit ORDER BY seq')]
