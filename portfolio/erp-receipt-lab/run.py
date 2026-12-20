"""采购收货、入库和可追溯的交易回滚演示。"""
import argparse
import sqlite3

SCHEMA = '''
PRAGMA foreign_keys=ON;
CREATE TABLE po(id TEXT PRIMARY KEY, sku TEXT NOT NULL, qty INTEGER CHECK(qty>0));
CREATE TABLE receipt(doc TEXT PRIMARY KEY, po TEXT REFERENCES po(id), qty INTEGER CHECK(qty>0));
CREATE TABLE stock(sku TEXT PRIMARY KEY, qty INTEGER NOT NULL);
INSERT INTO po VALUES ('PO01','SKU-A',100),('PO02','SKU-A',20);
INSERT INTO stock VALUES ('SKU-A',0);
'''
def open_lab():
    db = sqlite3.connect(':memory:')
    db.executescript(SCHEMA)
    return db
def summary(db, po):
    row = db.execute('''SELECT p.qty, COALESCE(SUM(r.qty),0)
       FROM po p LEFT JOIN receipt r ON p.id=r.po WHERE p.id=? GROUP BY p.id,p.qty''',(po,)).fetchone()
    if row is None:
        raise ValueError('采购单不存在')
    ordered, received = row
    return ordered, received, '已收齐' if ordered == received else '部分收货' if received else '未收货'
def receive(db, po, doc, qty):
    if type(qty) is not int or qty <= 0 or not doc.strip():
        raise ValueError('请填写收货单号和正整数数量')
    with db:
        db.execute('BEGIN IMMEDIATE')
        ordered, received, _ = summary(db, po)
        if db.execute('SELECT 1 FROM receipt WHERE doc=?',(doc,)).fetchone():
            raise ValueError('收货凭证重复')
        if received + qty > ordered:
            raise ValueError('累计收货不得超过订单数量')
        db.execute('INSERT INTO receipt VALUES (?,?,?)',(doc,po,qty))
        db.execute('UPDATE stock SET qty=qty+? WHERE sku=(SELECT sku FROM po WHERE id=?)',(qty,po))
    return summary(db,po)
def demo():
    db=open_lab()
    print('PO02',summary(db,'PO02'))
    print('收货 60',receive(db,'PO01','GR01',60))
    try:
        receive(db,'PO01','GR02',41)
    except ValueError as exc:
        print('拒绝收货 41：',exc)
    print('收货 40',receive(db,'PO01','GR02',40))
    print('账面库存',db.execute('SELECT qty FROM stock').fetchone()[0])
def tests():
    db=open_lab()
    assert summary(db,'PO02') == (20,0,'未收货')
    assert receive(db,'PO01','GR01',60) == (100,60,'部分收货')
    for doc, qty in [('GR01',1),('GR02',41)]:
        try:
            receive(db,'PO01',doc,qty)
        except ValueError:
            assert summary(db,'PO01')[1] == db.execute('SELECT qty FROM stock').fetchone()[0] == 60
        else:
            raise AssertionError('异常收货未拒绝')
    assert receive(db,'PO01','GR02',40) == (100,100,'已收齐')
    # 模拟库存写入失败，验证已经插入的收货记录也会回滚。
    db.execute("""CREATE TRIGGER reject_stock BEFORE UPDATE ON stock BEGIN SELECT RAISE(ABORT,'mock'); END""")
    try:
        receive(db,'PO02','GR03',1)
    except sqlite3.IntegrityError:
        assert summary(db,'PO02')[1] == 0
    else:
        raise AssertionError('未触发模拟失败')
    print('ERP：未收货、部分收货、重复/超收拦截、收齐、事务回滚已验证')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--test',action='store_true')
    (tests if p.parse_args().test else demo)()
