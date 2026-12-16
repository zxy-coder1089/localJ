"""Independent finite specification review of batch 6 inputs and answers.

No generated code executes on the host. This reads published JSON evidence;
it does not publish tests or change verdicts. Scope exclusions are explicit.
"""
from collections import Counter,defaultdict
from decimal import Decimal,ROUND_HALF_UP
from pathlib import Path
import json
import re
import sys

ROOT=Path(__file__).resolve().parents[4];sys.path.insert(0,str(ROOT))
from local.lab import problem_io as io,portable_judging as grading,sql_answers
from local.lab.behavior import sha

HERE=Path(__file__).resolve().parent
DIRECTORY=ROOT/'local/dashboard/packages/server/data/lab_problem_packages'
QIDS=[1393,1407,1484,1517,1527,1581,1587,1633,1661,1667]


def answer(qid,args):
    tables=args['tables']
    def rows(name):return [dict(zip(tables[name]['columns'],row)) for row in tables[name]['rows']]
    def table(columns,values):return {'columns':columns,'rows':values}
    def ascii_groups(values):
        spellings={}
        for value in values:
            if type(value) is not str or not value.isascii():raise ValueError('non-ASCII/null collation remains unreviewed')
            if value.casefold() in spellings and spellings[value.casefold()]!=value:
                raise ValueError('collation-equivalent spellings remain unreviewed')
            spellings[value.casefold()]=value
    if qid==1393:
        records=rows('Stocks');ascii_groups(r['stock_name'] for r in records)
        gains=Counter();histories=defaultdict(list)
        for r in records:
            if r['operation'] not in ('Buy','Sell') or type(r['price']) is not int:raise ValueError('trade enum/value invalid or outside reviewed scope')
            gains[r['stock_name']]+=r['price']*(1 if r['operation']=='Sell' else -1)
            histories[r['stock_name']].append(r)
        for records in histories.values():
            balance=0
            for r in sorted(records,key=lambda x:x['operation_day']):
                balance+=1 if r['operation']=='Buy' else -1
                if balance<0:raise ValueError('Sell has no earlier matching Buy')
            if balance:raise ValueError('Buy has no later matching Sell')
        return table(['stock_name','capital_gain_loss'],[[k,v] for k,v in gains.items()])
    if qid==1407:
        users=rows('Users');ascii_groups(r['name'] for r in users);distances=Counter()
        for r in rows('Rides'):
            if r['distance'] is not None:distances[r['user_id']]+=r['distance']
        values=[[r['name'],distances[r['id']]] for r in users]
        return table(['name','travelled_distance'],sorted(values,key=lambda x:(-x[1],x[0].casefold())))
    if qid==1484:
        grouped=defaultdict(set);records=rows('Activities')
        for r in records:
            grouped[r['sell_date']]
            if r['product'] is not None:grouped[r['sell_date']].add(r['product'])
        if None in grouped:raise ValueError('NULL date ordering remains unreviewed')
        return table(['sell_date','num_sold','products'],[[day,len(products),','.join(sorted(products)) if products else None] for day,products in sorted(grouped.items())])
    if qid==1517:
        records=rows('Users')
        return table(['user_id','name','mail'],[[r[k] for k in ('user_id','name','mail')] for r in records
            if type(r['mail']) is str and re.fullmatch(r'[A-Za-z][A-Za-z0-9_.-]*@leetcode\.com',r['mail'])])
    if qid==1527:
        records=rows('Patients')
        if any(r['conditions'] is not None and any(c.islower() for c in r['conditions']) for r in records):raise ValueError('case-varying condition codes require a collation review')
        return table(['patient_id','patient_name','conditions'],[[r[k] for k in ('patient_id','patient_name','conditions')] for r in records
            if type(r['conditions']) is str and any(code.startswith('DIAB1') for code in r['conditions'].split(' '))])
    if qid==1581:
        visited={r['visit_id'] for r in rows('Transactions')};counts=Counter()
        for r in rows('Visits'):
            if r['visit_id'] not in visited:counts[r['customer_id']]+=1
        return table(['customer_id','count_no_trans'],[[k,v] for k,v in counts.items()])
    if qid==1587:
        users=rows('Users');ascii_groups(r['name'] for r in users)
        if len({r['name'].casefold() for r in users})!=len(users):raise ValueError('statement guarantees unique names')
        balances=Counter()
        for r in rows('Transactions'):
            if r['amount'] is not None:balances[r['account']]+=r['amount']
        return table(['name','balance'],[[r['name'],balances[r['account']]] for r in users if balances[r['account']]>10000])
    if qid==1633:
        users=rows('Users');registrations=rows('Register');ids={r['user_id'] for r in users}
        if any(r['user_id'] not in ids for r in registrations):raise ValueError('registration has no corresponding user')
        counts=Counter(r['contest_id'] for r in registrations)
        values=[[ident,float((Decimal(count)*100/len(users)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))] for ident,count in counts.items()]
        return table(['contest_id','percentage'],sorted(values,key=lambda x:(-x[1],x[0])))
    if qid==1661:
        processes=defaultdict(dict);machines=defaultdict(list)
        for r in rows('Activity'):
            if r['activity_type'] not in ('start','end') or type(r['timestamp']) not in (int,float):raise ValueError('process enum/timestamp outside reviewed scope')
            key=(r['machine_id'],r['process_id'])
            if r['activity_type'] in processes[key]:raise ValueError('duplicate process event')
            processes[key][r['activity_type']]=Decimal(str(r['timestamp']))
        for (machine,process),events in processes.items():
            if set(events)!={'start','end'} or events['start']>=events['end']:raise ValueError('process pairing/order guarantee violated')
            machines[machine].append(events['end']-events['start'])
        if len({len(v) for v in machines.values()})>1:raise ValueError('machines must run the same number of processes')
        return table(['machine_id','processing_time'],[[m,float((sum(v)/len(v)).quantize(Decimal('.001'),rounding=ROUND_HALF_UP))] for m,v in machines.items()])
    if qid==1667:
        records=rows('Users')
        if any(r['name'] is not None and (not r['name'].isascii() or not r['name'].isalpha()) for r in records):raise ValueError('outside reviewed nonempty ASCII name scope')
        return table(['user_id','name'],[[r['user_id'],None if r['name'] is None else r['name'][:1].upper()+r['name'][1:].lower()] for r in sorted(records,key=lambda r:r['user_id'])])
    raise ValueError('no independent reviewer')


def main():
    report={'scope':'finite_manual_specification_review_not_global_correctness',
            'numeric_policy':'exact_decimal_task_rounding; native FLOAT32 or intermediate SQL rounding differences require separate diagnosis',
            'product_collation_policy':'existing_case_sensitive_codepoint_contract; native reference uses utf8mb4_0900_bin; LC collation equivalence not established',
            'checks':[],'missing_packages':[]}
    for qid in QIDS:
        path=DIRECTORY/f'{qid}.json'
        if not path.exists():report['missing_packages'].append(qid);continue
        package=json.loads(path.read_text(encoding='utf8'));descriptor=package['descriptor'];checks=[]
        for i,case in enumerate(package['cases']):
            row={'case_index':i,'input_sha256':sha(case['args'])}
            try:
                io.check_database_input(qid,case['args'],descriptor['official'][0]['args'])
                expected=answer(qid,case['args']);row['passed']=grading.compare(qid,expected,case,package['comparison'])
                if not row['passed']:
                    row.update(saved_expected=case['expected'],independent_expected=expected)
                    if qid in (1633,1661):
                        profile_expected=sql_answers.answer(qid,case['args'])
                        row['frozen_native_profile_agrees']=grading.compare(qid,profile_expected,case,package['comparison'])
                        row['contract_difference']='exact_decimal_task_arithmetic_vs_explicit_native_profile'
            except (ValueError,TypeError,KeyError) as error:row.update(passed=None,scope_or_contract_issue=str(error))
            checks.append(row)
        report['checks'].append({'qid':qid,'package_sha256':package['package_sha256'],'cases':checks})
    report['mismatches']=sum(c['passed'] is False for r in report['checks'] for c in r['cases'])
    report['unverified']=sum(c['passed'] is None for r in report['checks'] for c in r['cases'])
    report['native_profile_differences']=sum(c.get('frozen_native_profile_agrees') is True for r in report['checks'] for c in r['cases'])
    report['unexplained_mismatches']=sum(c['passed'] is False and c.get('frozen_native_profile_agrees') is not True for r in report['checks'] for c in r['cases'])
    (HERE/'manual-answer-audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({'packages':len(report['checks']),'exact_decimal_mismatches':report['mismatches'],'native_profile_differences':report['native_profile_differences'],
                      'unexplained_mismatches':report['unexplained_mismatches'],'unverified':report['unverified'],
                      'missing_packages':report['missing_packages']},ensure_ascii=False))


if __name__=='__main__':main()
