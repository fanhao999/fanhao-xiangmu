"""按相同税价口径比较到货成本，先资格后排序。"""
import argparse,csv,json
from pathlib import Path
from decimal import Decimal, InvalidOperation
from datetime import date

def evaluate(path,qty,deadline):
    if qty<=0: raise ValueError('需求数量必须为正')
    with path.open(encoding='utf-8-sig',newline='') as f:
        result=[]
        for n,r in enumerate(csv.DictReader(f),2):
            try:
                unit, freight=map(Decimal,(r['unit_tax_included'],r['freight_tax_included']))
                if not all(x.is_finite() and x>=0 and x==x.quantize(Decimal('0.01')) for x in (unit,freight)):
                    raise ValueError('报价必须为非负、最多两位小数')
                available=int(r['available'])
                delivery=date.fromisoformat(r['delivery'])
                if available<0 or not r['supplier'].strip():
                    raise ValueError('可供数量或供应商无效')
            except (KeyError,ValueError,InvalidOperation) as exc:
                raise ValueError(f'报价表第 {n} 行格式错误') from exc
            reject=[]
            if delivery>deadline: reject.append('不能按时到货')
            if available<qty: reject.append('数量不足')
            landed=unit*qty+freight
            result.append({'supplier':r['supplier'],'landed':str(landed.quantize(Decimal('0.01'))),
                           'delivery':delivery.isoformat(),'eligible':not reject,'reasons':reject})
    return sorted(result,key=lambda x:(not x['eligible'],Decimal(x['landed']),x['delivery'],x['supplier']))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('file',nargs='?',type=Path,default=Path(__file__).with_name('sample.csv'))
    p.add_argument('--qty',type=int,default=100);p.add_argument('--deadline',type=date.fromisoformat,default=date(2026,12,25))
    p.add_argument('--test',action='store_true');a=p.parse_args();r=evaluate(a.file,a.qty,a.deadline)
    if a.test:
        assert [x['supplier'] for x in r if x['eligible']]==['乙','甲']
        assert r[0]['landed']=='1050.00'
        assert any(x['supplier']=='丙' and x['reasons']==['不能按时到货'] for x in r)
        assert any(x['supplier']=='丁' and x['reasons']==['数量不足'] for x in r)
    eligible=[x for x in r if x['eligible']]
    backup=eligible[1]['supplier'] if len(eligible)>1 else None
    gap=str(Decimal(eligible[1]['landed'])-Decimal(eligible[0]['landed'])) if backup else None
    if a.test:
        assert backup=='甲' and gap=='30.00'
        assert not any(row['eligible'] for row in evaluate(a.file,100,date(2026,12,22)))
    print(json.dumps({'offers':r,'recommendation':eligible[0]['supplier'] if eligible else None,
                      'backup':backup,'backup_premium':gap,'manual_review':not eligible},
                     ensure_ascii=False,indent=2))
