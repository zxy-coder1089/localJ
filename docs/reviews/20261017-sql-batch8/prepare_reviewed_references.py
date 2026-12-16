"""Execute proposed reviewed references before wiring them into publication."""
from copy import deepcopy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from local.harness import runner
from local.harness.identity import image_digest
from local.lab import problem_packages as packages, portable_judging as judging
from local.lab.behavior import sha
from audit_manual import answer
from check_boundaries import fixture

HERE = Path(__file__).resolve().parent
REFERENCES = {
1934: {
'python3': '''from decimal import Decimal, localcontext, ROUND_HALF_UP
def solve(data):
 groups={row[0]:[] for row in data['tables']['Signups']['rows']}
 for user,stamp,action in data['tables']['Confirmations']['rows']:groups[user].append(action)
 result=[]
 with localcontext() as ctx:
  ctx.prec=50
  for user,actions in groups.items():
   value=Decimal(actions.count('confirmed'))/Decimal(len(actions)) if actions else Decimal(0)
   result.append([user,float(value.quantize(Decimal('.01'),rounding=ROUND_HALF_UP))])
 return {'columns':['user_id','confirmation_rate'],'rows':result}
''',
'sqlite': """SELECT s.user_id,CASE WHEN COUNT(c.action)=0 THEN 0.0 ELSE
 CAST((200*SUM(CASE WHEN c.action='confirmed' THEN 1 ELSE 0 END)+COUNT(c.action))/(2*COUNT(c.action)) AS INTEGER)/100.0
 END AS confirmation_rate FROM Signups s LEFT JOIN Confirmations c ON s.user_id=c.user_id GROUP BY s.user_id""",
'mysql': """SELECT s.user_id,ROUND(COALESCE(CAST(SUM(c.action='confirmed') AS DECIMAL(40,26))/NULLIF(COUNT(c.action),0),0),2)
 AS confirmation_rate FROM Signups s LEFT JOIN Confirmations c ON s.user_id=c.user_id GROUP BY s.user_id"""},
3374: {
'python3': '''import re
def solve(data):
 def convert(word):
  if not re.match('[A-Za-z]',word):return word
  if re.fullmatch('[A-Za-z]+(?:-[A-Za-z]+)+',word):return '-'.join(p[0].upper()+p[1:].lower() for p in word.split('-'))
  return word[0].upper()+word[1:].lower()
 rows=[[ident,text,' '.join(convert(word) for word in text.split(' '))] for ident,text in data['tables']['user_content']['rows']]
 return {'columns':['content_id','original_text','converted_text'],'rows':rows}
''',
'sqlite': '''WITH words AS (
 SELECT u.content_id,u.content_text AS original_text,CAST(j.key AS INTEGER) AS ordinal,j.value AS word
 FROM user_content u,json_each('['||replace(json_quote(u.content_text),' ','","')||']') j
), converted AS (
 SELECT content_id,original_text,ordinal,
 CASE WHEN substr(word,1,1) NOT GLOB '[A-Za-z]' THEN word
 WHEN instr(word,'-')>0 AND word NOT GLOB '*[^A-Za-z-]*' AND substr(word,1,1)<>'-'
 AND substr(word,-1,1)<>'-' AND instr(word,'--')=0 THEN
 (SELECT group_concat(part,'-') FROM
  (SELECT upper(substr(value,1,1))||lower(substr(value,2)) AS part
   FROM json_each('['||replace(json_quote(word),'-','","')||']') ORDER BY CAST(key AS INTEGER)))
 ELSE upper(substr(word,1,1))||lower(substr(word,2)) END AS converted_word FROM words
)
SELECT content_id,original_text,group_concat(converted_word,' ') AS converted_text
FROM (SELECT * FROM converted ORDER BY content_id,ordinal) GROUP BY content_id,original_text ORDER BY content_id''',
'mysql': '''WITH words AS (
 SELECT u.content_id,u.content_text AS original_text,j.ordinal,j.word
 FROM user_content u CROSS JOIN JSON_TABLE(CONCAT('[',REPLACE(JSON_QUOTE(u.content_text),' ','","'),']'),
 '$[*]' COLUMNS(ordinal FOR ORDINALITY,word VARCHAR(1000) PATH '$')) AS j
), converted AS (
 SELECT content_id,original_text,ordinal,
 CASE WHEN NOT REGEXP_LIKE(word,'^[A-Za-z]','c') THEN word
 WHEN REGEXP_LIKE(word,'^[A-Za-z]+(-[A-Za-z]+)+$','c') THEN
 (SELECT GROUP_CONCAT(CONCAT(UPPER(LEFT(p.part,1)),LOWER(SUBSTRING(p.part,2))) ORDER BY p.ordinal SEPARATOR '-')
  FROM JSON_TABLE(CONCAT('[',REPLACE(JSON_QUOTE(word),'-','","'),']'),
   '$[*]' COLUMNS(ordinal FOR ORDINALITY,part VARCHAR(1000) PATH '$')) AS p)
 ELSE CONCAT(UPPER(LEFT(word,1)),LOWER(SUBSTRING(word,2))) END AS converted_word FROM words
)
SELECT content_id,original_text,GROUP_CONCAT(converted_word ORDER BY ordinal SEPARATOR ' ') AS converted_text
FROM converted GROUP BY content_id,original_text ORDER BY content_id'''},
3436: {
'python3': '''import re
def solve(data):
 rows=[r for r in data['tables']['Users']['rows'] if isinstance(r[1],str) and re.fullmatch('[A-Za-z0-9_]+@[A-Za-z]+[.]com',r[1])]
 return {'columns':['user_id','email'],'rows':sorted(rows)}
''',
'sqlite': """SELECT user_id,email FROM Users WHERE instr(email,'@')>1
 AND length(email)-length(replace(email,'@',''))=1 AND substr(email,-4) COLLATE BINARY='.com'
 AND substr(email,1,instr(email,'@')-1) NOT GLOB '*[^A-Za-z0-9_]*'
 AND length(email)-instr(email,'@')-4>0
 AND substr(email,instr(email,'@')+1,length(email)-instr(email,'@')-4) NOT GLOB '*[^A-Za-z]*'
 ORDER BY user_id""",
'mysql': """SELECT user_id,email FROM Users WHERE REGEXP_LIKE(email,'^[A-Za-z0-9_]+@[A-Za-z]+[.]com$','c')
 AND RIGHT(email,4) COLLATE utf8mb4_0900_bin='.com' ORDER BY user_id"""},
3451: {
'python3': '''from collections import Counter
def solve(data):
 invalid=Counter()
 for ident,ip,status in data['tables']['logs']['rows']:
  pieces=ip.split('.')
  if len(pieces)!=4 or any(int(p)>255 or len(p)>1 and p.startswith('0') for p in pieces):invalid[ip]+=1
 return {'columns':['ip','invalid_count'],'rows':[[ip,n] for ip,n in sorted(invalid.items(),key=lambda item:(item[1],item[0]),reverse=True)]}
''',
'sqlite': """WITH invalid AS (
 SELECT l.log_id,l.ip FROM logs l,json_each('['||replace(json_quote(l.ip),'.','","')||']') p
 GROUP BY l.log_id,l.ip HAVING COUNT(*)<>4 OR MAX(CASE WHEN CAST(p.value AS INTEGER)>255 OR
 (length(p.value)>1 AND substr(p.value,1,1)='0') THEN 1 ELSE 0 END)=1
) SELECT ip,COUNT(*) AS invalid_count FROM invalid GROUP BY ip ORDER BY invalid_count DESC,ip DESC""",
'mysql': """WITH invalid AS (
 SELECT l.log_id,l.ip FROM logs l CROSS JOIN JSON_TABLE(CONCAT('[',REPLACE(JSON_QUOTE(l.ip),'.','","'),']'),
 '$[*]' COLUMNS(part VARCHAR(3) PATH '$')) p
 GROUP BY l.log_id,l.ip HAVING COUNT(*)<>4 OR MAX(CASE WHEN CAST(p.part AS UNSIGNED)>255 OR
 (CHAR_LENGTH(p.part)>1 AND LEFT(p.part,1)='0') THEN 1 ELSE 0 END)=1
) SELECT ip,COUNT(*) AS invalid_count FROM invalid GROUP BY ip ORDER BY invalid_count DESC,ip DESC"""}}


def main():
    runner.DOCKER_IMAGE = image_digest()
    report = {'scope': 'proposed_reviewed_references_not_yet_published', 'checks': []}
    for qid, programs in REFERENCES.items():
        descriptor = packages.describe(qid)
        package_path = packages.DATA_DIR / f'{qid}.json'
        if package_path.exists():
            old = json.loads(package_path.read_text(encoding='utf8'))
            cases = deepcopy(old['cases'])
        else:
            pending = json.loads((packages.DATA_DIR / 'pending' / f'{qid}.json').read_text(encoding='utf8'))
            cases = deepcopy(descriptor['official']) + deepcopy(pending['accepted'])
        # Expected values are independently computed for these proposed new profiles.
        for case in cases:
            case['expected'] = answer(qid, case['args'])
        cases.append(fixture(qid, descriptor['official'][0]['args']))
        if qid == 1934:
            for confirmed, total in ((29, 200), (51, 101), (1, 201), (101, 2000)):
                args = deepcopy(descriptor['official'][0]['args'])
                args['tables']['Signups']['rows'] = [[1, '2020-01-01 00:00:00']]
                args['tables']['Confirmations']['rows'] = [[1, f'2021-01-01 {i//3600:02}:{i//60%60:02}:{i%60:02}',
                    'confirmed' if i < confirmed else 'timeout'] for i in range(total)]
                cases.append({'args': args, 'expected': answer(qid, args), 'origin': 'reviewed_numeric_boundary_not_published'})
        for language, code in programs.items():
            verdict = judging.execute(qid, language, code, cases, descriptor['comparison'])
            item = {'qid': qid, 'language': language, 'source_sha256': sha(code), 'code': code,
                    'cases_sha256': sha(cases), 'cases': cases, 'verdict': verdict,
                    'passed': verdict['ac_status'] == 'Accepted'}
            if not item['passed']:
                item['observed'] = judging.execute(qid, language, code, cases, descriptor['comparison'], collect=True)
            report['checks'].append(item)
            (HERE / 'proposed-reviewed-reference-gates.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
            print(qid, language, verdict['ac_status'], verdict['total_correct'], '/', len(cases), flush=True)
    if not all(c['passed'] for c in report['checks']):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
