"""Independent finite review of SQL batch 7; no generated code runs on host."""
from collections import Counter,defaultdict
from datetime import datetime,date
from decimal import Decimal,ROUND_HALF_UP
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[4];sys.path.insert(0,str(ROOT))
from local.lab import problem_io as io,portable_judging as grading,problem_packages as packages
from local.lab.behavior import sha

HERE=Path(__file__).resolve().parent
QIDS=[1683,1693,1729,1731,1741,1757,1789,1795,1873,1890]


def answer(qid,args):
    tables=args['tables']
    def rows(name):return [dict(zip(tables[name]['columns'],r)) for r in tables[name]['rows']]
    def table(columns,values):return {'columns':columns,'rows':values}
    if qid==1683:
        records=rows('Tweets')
        for row in records:
            text=row['content']
            if type(text) is not str:raise ValueError('NULL/nonstring content remains outside this finite reviewer scope')
            if not text.isascii():raise ValueError('Unicode alphanumeric interpretation is not established; not called forbidden by the statement')
            if any(not (c.isalnum() or c in '! ') for c in text):raise ValueError('content uses a character excluded by the main statement')
        return table(['tweet_id'],[[r['tweet_id']] for r in records if len(r['content'])>15])
    if qid==1693:
        grouped={}
        for r in rows('DailySales'):
            name=r['make_name']
            if type(name) is not str or not name.isascii() or any(not 'a'<=c<='z' for c in name):raise ValueError('make_name is not lowercase English letters')
            leads,partners=grouped.setdefault((r['date_id'],name),(set(),set()))
            if r['lead_id'] is not None:leads.add(r['lead_id'])
            if r['partner_id'] is not None:partners.add(r['partner_id'])
        return table(['date_id','make_name','unique_leads','unique_partners'],[[day,name,len(a),len(b)] for (day,name),(a,b) in grouped.items()])
    if qid==1729:
        counts=Counter(r['user_id'] for r in rows('Followers'))
        return table(['user_id','followers_count'],[[u,n] for u,n in sorted(counts.items())])
    if qid==1731:
        employees=rows('Employees');by_id={r['employee_id']:r for r in employees};reports=defaultdict(list)
        if len(by_id)!=len(employees):raise ValueError('employee_id uniqueness violated')
        for r in employees:
            manager=r['reports_to']
            if manager==r['employee_id']:raise ValueError('self-reporting requires an explicit contract review')
            if manager in by_id:reports[manager].append(r)
        result=[]
        for manager,items in sorted(reports.items()):
            ages=[r['age'] for r in items if r['age'] is not None]
            if any(type(age) is not int for age in ages):raise ValueError('age is not declared integer')
            average=int((Decimal(sum(ages))/len(ages)).quantize(Decimal(1),rounding=ROUND_HALF_UP)) if ages else None
            result.append([manager,by_id[manager]['name'],len(items),average])
        return table(['employee_id','name','reports_count','average_age'],result)
    if qid==1741:
        grouped=defaultdict(list)
        for r in rows('Employees'):
            start,end=r['in_time'],r['out_time']
            if type(start) is not int or type(end) is not int or not 1<=start<end<=1440:raise ValueError('entry interval violates declared bounds/order')
            date.fromisoformat(r['event_day'])
            grouped[(r['event_day'],r['emp_id'])].append((start,end))
        result=[]
        for (day,employee),intervals in grouped.items():
            ordered=sorted(intervals)
            if any(a[1]>b[0] for a,b in zip(ordered,ordered[1:])):raise ValueError('same employee/day intervals overlap')
            result.append([day,employee,sum(b-a for a,b in intervals)])
        return table(['day','emp_id','total_time'],result)
    if qid==1757:
        records=rows('Products')
        if any(r['low_fats'] not in ('Y','N') or r['recyclable'] not in ('Y','N') for r in records):raise ValueError('declared Y/N enum violated')
        return table(['product_id'],[[r['product_id']] for r in records if r['low_fats']==r['recyclable']=='Y'])
    if qid==1789:
        grouped=defaultdict(list)
        for r in rows('Employee'):
            if r['primary_flag'] not in ('Y','N'):raise ValueError('primary_flag enum violated')
            grouped[r['employee_id']].append(r)
        result=[]
        for employee,items in grouped.items():
            marked=[r for r in items if r['primary_flag']=='Y']
            if len(items)==1:
                if marked:raise ValueError('single department is required to have N flag')
                department=items[0]['department_id']
            else:
                if len(marked)!=1:raise ValueError('multiple departments require one primary department')
                department=marked[0]['department_id']
            result.append([employee,department])
        return table(['employee_id','department_id'],result)
    if qid==1795:
        return table(['product_id','store','price'],[[r['product_id'],store,r[store]] for r in rows('Products') for store in ('store1','store2','store3') if r[store] is not None])
    if qid==1873:
        records=rows('Employees');result=[]
        for r in sorted(records,key=lambda r:r['employee_id']):
            name=r['name']
            if name is None:bonus=0
            elif type(name) is not str:raise ValueError('name type invalid')
            else:bonus=r['salary'] if r['employee_id']%2!=0 and not name.startswith('M') else 0
            result.append([r['employee_id'],bonus])
        return table(['employee_id','bonus'],result)
    if qid==1890:
        latest={}
        for r in rows('Logins'):
            stamp=r['time_stamp'];parsed=datetime.fromisoformat(stamp)
            if parsed.tzinfo is not None:raise ValueError('timezone interpretation remains unverified')
            if parsed.year==2020 and (r['user_id'] not in latest or parsed>latest[r['user_id']][0]):latest[r['user_id']]=(parsed,stamp)
        return table(['user_id','last_stamp'],[[user,pair[1]] for user,pair in latest.items()])
    raise ValueError('no independent review algorithm')


def main():
    report={'scope':'finite_inputs_checked_against_independent_statement_algorithms_not_global_certification',
            'checks':[],'missing_packages':[]}
    for qid in QIDS:
        path=packages.DATA_DIR/f'{qid}.json'
        if not path.exists():report['missing_packages'].append(qid);continue
        package=json.loads(path.read_text(encoding='utf8'));results=[]
        for i,case in enumerate(package['cases']):
            item={'case_index':i,'input_sha256':sha(case['args'])}
            try:
                io.check_database_input(qid,case['args'],package['descriptor']['official'][0]['args'])
                expected=answer(qid,case['args']);item['passed']=grading.compare(qid,expected,case,package['comparison'])
                if not item['passed']:item.update(args=case['args'],saved_expected=case['expected'],reviewed_expected=expected)
            except (ValueError,TypeError,KeyError) as error:item.update(passed=None,scope_or_contract_issue=str(error),args=case['args'])
            results.append(item)
        report['checks'].append({'qid':qid,'package_sha256':package['package_sha256'],'cases':results})
    report['mismatches']=sum(c['passed'] is False for r in report['checks'] for c in r['cases'])
    report['unverified']=sum(c['passed'] is None for r in report['checks'] for c in r['cases'])
    (HERE/'manual-answer-audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({'packages':len(report['checks']),'mismatches':report['mismatches'],'unverified':report['unverified'],
                      'missing_packages':report['missing_packages']},ensure_ascii=False))


if __name__=='__main__':main()
