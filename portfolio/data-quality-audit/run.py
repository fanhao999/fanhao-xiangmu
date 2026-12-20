"""金额一致性、主键重复和异常留痕。"""
import argparse,csv,json
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
from datetime import date

def audit(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        if not set(('id','date','quantity','unit_price','amount')) <= set(reader.fieldnames or ()):
            raise ValueError('CSV 缺少必需字段')
        rows=list(reader)
    keys=Counter((r['id'] or '').strip() for r in rows)
    clean=[]; rejected=[]
    for n,r in enumerate(rows,2):
        reasons=[]; key=(r['id'] or '').strip()
        if not key: reasons.append('主键缺失')
        elif keys[key]>1: reasons.append('主键重复')
        try: date.fromisoformat(r['date'] or '')
        except ValueError: reasons.append('日期无效')
        try:
            q=int(r['quantity'] or '')
            price,amount=[Decimal(r[k] or '') for k in ('unit_price','amount')]
            if q<1 or not price.is_finite() or not amount.is_finite() or min(price,amount)<0:
                raise ValueError()
            if price*q!=amount: reasons.append('金额不等于数量×单价')
        except (ValueError,InvalidOperation):
            reasons.append('数量或金额格式无效')
        (rejected if reasons else clean).append({'line':n,'id':key,'reasons':reasons})
    counts=Counter(reason for row in rejected for reason in row['reasons'])
    return {'total':len(rows),'clean':clean,'rejected':rejected,'rule_counts':dict(counts),
            'pass_rate':round(len(clean)/len(rows),4) if rows else None}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('file',nargs='?',type=Path,default=Path(__file__).with_name('sample.csv'))
    p.add_argument('--test',action='store_true');p.add_argument('--issues-csv',type=Path)
    a=p.parse_args();r=audit(a.file)
    if a.issues_csv:
        with a.issues_csv.open('x',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(['原表行号','编号','问题'])
            for row in r['rejected']:
                key=row['id']
                if key.lstrip().startswith(('=','+','-','@')): key="'"+key
                for reason in row['reasons']: w.writerow([row['line'],key,reason])
    if a.test:
        assert len(r['clean'])==1 and len(r['rejected'])==5 and r['rule_counts']['主键重复']==2
        assert [x['line'] for x in r['rejected'] if '主键重复' in x['reasons']]==[3,4]
        assert any('金额不等于数量×单价' in x['reasons'] for x in r['rejected'])
    print(json.dumps(r,ensure_ascii=False,indent=2))
