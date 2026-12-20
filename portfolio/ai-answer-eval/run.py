"""用固定测试集回放两个模拟版本；不调用模型或收集真实数据。"""
import argparse,json
from pathlib import Path
DATA=Path(__file__).with_name('cases.json')
def judge(case,answer):
    return (answer.get('decision')==case['decision'] and
            isinstance(answer.get('sources'),list) and
            sorted(answer['sources'])==sorted(case['sources']))
def report(cases):
    version={v:{'passed':0,'failed':[]} for v in ('baseline','candidate')}
    categories={}
    for c in cases:
        group=categories.setdefault(c['category'],{'total':0,'baseline':0,'candidate':0})
        group['total']+=1
        for v in version:
            good=judge(c,c[v])
            version[v]['passed']+=good
            group[v]+=good
            if not good:
                version[v]['failed'].append({'case':c['id'],'actual':c[v],
                                            'expected':{'decision':c['decision'],'sources':c['sources']}})
    for m in version.values():
        m['total']=len(cases)
    changes={'fixed':[],'regressed':[],'still_failing':[]}
    for c in cases:
        b,n=(judge(c,c[v]) for v in ('baseline','candidate'))
        key=('fixed' if n else 'regressed') if b!=n else ('still_failing' if not n else None)
        if key: changes[key].append(c['id'])
    return {'versions':version,'categories':categories,'changes':changes,
            'release_gate':not changes['regressed']}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--test',action='store_true');a=p.parse_args()
    cases=json.loads(DATA.read_text(encoding='utf-8'));result=report(cases)
    if a.test:
        assert result['versions']['baseline']['passed']==1
        assert result['versions']['candidate']['passed']==4
        assert result['versions']['candidate']['failed'][0]['case']=='E5'
        assert not judge(cases[0],{'decision':'answer','sources':['fake']})
        assert result['changes']=={'fixed':['E2','E3','E4'],'regressed':[],'still_failing':['E5']}
        reg=dict(cases[0],candidate={'decision':'insufficient','sources':[]})
        assert report([reg])['release_gate'] is False
    print(json.dumps(result,ensure_ascii=False,indent=2))
