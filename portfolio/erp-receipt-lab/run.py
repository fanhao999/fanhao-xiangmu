"""采购到应付核对：终端演示，可保存并重开 SQLite 数据库。"""
import argparse,json
from pathlib import Path
from model import ERP, RuleError

def expect(call, reason):
    try: call()
    except RuleError as e:
        if reason not in str(e): raise
        return str(e)
    raise AssertionError('预期拦截但通过：'+reason)

def demo(e):
    e.request('PR01','申请人',[('A',100),('B',50)])
    reject=[expect(lambda:e.order('PO01','PR01','S01','采购',{'A':1250,'B':200}),'审批后'),
            expect(lambda:e.approve('PR01','申请人'),'不能审批')]
    e.approve('PR01','主管')
    e.order('PO01','PR01','S01','采购',{'A':1250,'B':200})
    e.receive('GR01','PO01',1,'WH-A',60,'仓库')
    reject.extend([expect(lambda:e.receive('GR02','PO01',1,'WH-B',41,'仓库'),'超出'),
                   expect(lambda:e.bill('INV01','PO01',1,100,1250,'财务'),'超过实收'),
                   expect(lambda:e.bill('INV01','PO01',1,60,1260,'财务'),'单价')])
    e.bill('INV01','PO01',1,60,1250,'财务')
    e.receive('GR02','PO01',1,'WH-B',40,'仓库')
    e.bill('INV02','PO01',1,40,1250,'财务')
    return reject
def display(e, rejected=()):
    print(json.dumps({'采购订单':[e.line('PO01',i) for i in (1,2)],'分仓库存':e.balances(),
                      '本次演示拦截':rejected,'成功操作记录':e.audit()},ensure_ascii=False,indent=2))
def tests():
    with ERP() as e:
        reject=demo(e)
        assert len(reject)==5 and len(e.audit())==7
        assert e.line('PO01',1)['invoiced']==100 and e.line('PO01',2)['received']==0
        assert [x['qty'] for x in e.balances()]==[60,40]
        expect(lambda:e.receive('GR01','PO01',2,'WH-A',1,'仓库'),'重复')
        e.db.execute("CREATE TRIGGER mock_fail BEFORE INSERT ON movement BEGIN SELECT RAISE(ABORT,'模拟库存失败'); END")
        expect(lambda:e.receive('GR03','PO01',2,'WH-A',1,'仓库'),'模拟库存失败')
        assert e.line('PO01',2)['received']==0 and len(e.audit())==7
        expect(lambda:e.bill('INV03','PO01',1,1,1250,'财务'),'超过实收')
    print('ERP UAT 通过：审批分离、部分收货、超收、重复、票量/单价、事务回滚、两仓库存。')
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--test',action='store_true');p.add_argument('--db',type=Path)
    p.add_argument('--show',action='store_true',help='只看已保存的演示数据库')
    a=p.parse_args()
    if a.test: return tests()
    if a.show and (not a.db or not a.db.is_file()): p.error('--show 需要已存在的 --db 文件')
    if not a.show and a.db and a.db.exists(): p.error('不会覆盖现有数据库；请改新文件名或用 --show')
    with ERP(a.db if a.db else ':memory:') as e:
        display(e,() if a.show else demo(e))
if __name__=='__main__': main()
