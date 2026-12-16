"""Freeze official rule evidence and the independently executed references."""
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from local.common import DESCRIPTIONS_DIR
from prepare_reviewed_references import REFERENCES


class Plain(HTMLParser):
    def __init__(self):
        super().__init__()
        self.pieces = []
    def handle_data(self, value):
        self.pieces.append(value)


def digest(text):
    return hashlib.sha256(text.encode('utf8')).hexdigest()


def main():
    data = ROOT / 'local/lab/data'
    proof = json.loads((HERE / 'proposed-reviewed-reference-gates.json').read_text(encoding='utf8'))
    assert len(proof['checks']) == 12 and all(c['passed'] for c in proof['checks'])
    for row in proof['checks']:
        assert digest(REFERENCES[row['qid']][row['language']]) == row['source_sha256']
    reference = {'version': 'reviewed-sql-batch8-reference-v1', 'programs': REFERENCES,
                 'origin': 'independently_authored_from_statement_rules',
                 'verification_report_sha256': digest((HERE / 'proposed-reviewed-reference-gates.json').read_text(encoding='utf8'))}
    (data / 'reviewed_sql_batch8_references.json').write_text(json.dumps(reference, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    revisions = {}
    for qid in (3374, 3451):
        path = HERE / f'q{qid}-current-official-statement.json'
        fetched = json.loads(path.read_text(encoding='utf8'))
        official = fetched['response']['data']['question']
        assert official['questionFrontendId'] == str(qid)
        base = next((DESCRIPTIONS_DIR / str(qid)).glob('*English*.txt')).read_text(encoding='utf8')
        parser = Plain()
        parser.feed(official['content'])
        normalized = re.sub(r'\s+', ' ', ''.join(parser.pieces)).strip()
        if qid == 3374:
            quotes = ['A word is a maximal non-empty sequence of characters that does not contain a space.',
                      'If the word starts with a character that is not an English letter, leave the entire word unchanged.',
                      'Otherwise, if the word consists of two or more non-empty parts of English letters connected by hyphens -']
            start = base.index('Write a solution')
            end = base.index('Return the result table', start)
            old = base[start:end]
            new = ('A word is a maximal non-empty sequence of characters that does not contain a space.\n\n'
                   'Write a solution to transform the text in the content_text column by applying these rules to each word:\n\n'
                   'If the word starts with a character that is not an English letter, leave the entire word unchanged.\n'
                   'Otherwise, if the word consists of two or more non-empty parts of English letters connected by hyphens -, '
                   'convert the first letter of each part to uppercase and the remaining letters of each part to lowercase. '
                   'For example, top-rated becomes Top-Rated and FR-ONT-end becomes Fr-Ont-End.\n'
                   'Otherwise, convert the first letter of the word to uppercase and all remaining English letters to lowercase. '
                   'Any special characters remain unchanged.\n\nAll other formatting and spacing must remain unchanged.\n\n')
        else:
            quotes = ['Each octet in an IP address contains between 1 and 3 digits.']
            old = 'Write a solution to find invalid IP addresses. An IPv4 address is invalid if it meets any of these conditions:'
            new = ('Write a solution to find invalid IP addresses. Each octet in an IP address contains between 1 and 3 digits. '
                   'An IPv4 address is invalid if it meets any of these conditions:')
        assert all(q in normalized for q in quotes)
        assert base.count(old) == 1
        revisions[str(qid)] = {'version': f'official-rule-clarification-{qid}-20261017-v1',
            'base_description_sha256': digest(base), 'old_excerpt': old, 'new_excerpt': new,
            'source': {'url': 'https://leetcode.com/problems/' + official['titleSlug'] + '/',
                       'questionFrontendId': official['questionFrontendId'], 'internalQuestionId': official['questionId'],
                       'retrieved_at': fetched['retrieved_at'], 'official_html_sha256': digest(official['content']),
                       'snapshot_sha256': digest(path.read_text(encoding='utf8')), 'official_excerpts': quotes}}
    (data / 'statement_revisions.json').write_text(json.dumps({'version': 1, 'problems': revisions}, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print('Prepared 12 executed references and 2 baseline-bound official rule revisions.')


if __name__ == '__main__':
    main()
