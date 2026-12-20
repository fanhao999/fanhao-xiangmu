"""从已核对的订单差异 CSV 生成内勤跟进清单。"""
import argparse,csv,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from reconcile import reconcile
from datetime import date

ROUTE={
 '逾期欠发':('高','仓库','确认未发数量和下一次发货计划'),
 '超发':('高','仓库 / 内勤','核对发货凭证，确认多发处理方案'),
 '未到期欠发':('常规','订单内勤','在承诺发货日前复查'),
}
def tasks(rows):
    return [(*r[:2],r[-1],r[-3] or r[-2],*ROUTE[r[-1]]) for r in rows if r[-1] in ROUTE]
def demo():
    data=ROOT/'examples'
    r=reconcile(data/'orders.csv',data/'shipments.csv',date(2026,12,20))
    if r.issues: raise ValueError(r.issues)
    return tasks(r.rows)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--test',action='store_true')
    p.add_argument('--output',type=Path);a=p.parse_args()
    rows=demo()
    if a.test:
        assert [r[2] for r in rows]==['逾期欠发','超发','未到期欠发']
        assert rows[0][3]==35 and rows[1][3]==2
    headers=['订单号','行号','异常类型','差异数量','优先级','跟进对象','下一步']
    if a.output:
        with a.output.open('x',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(headers);w.writerows(rows)
    else:
        w=csv.writer(sys.stdout);w.writerow(headers);w.writerows(rows)
