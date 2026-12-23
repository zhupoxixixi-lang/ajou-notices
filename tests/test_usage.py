import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import update
from ai_translate import RequestBudget, translate_notice

NOTICE={'id':'1','source':'一般大学院','titleKo':'대학원 공지','published':'2026-12-20','url':'https://grad.ajou.ac.kr/gs/community/notice.do?mode=view&articleNo=1','body':'본문','extraText':'','images':[],'attachments':[]}

def reply(content,**billing):
    response=Mock(status_code=200,ok=True,headers={})
    response.json.return_value={'choices':[{'message':{'content':content}}],**billing}
    return response

class UsageTests(unittest.TestCase):
    def translate(self,*replies):
        budget=RequestBudget(24)
        with patch('ai_translate.requests.post',side_effect=replies),patch('ai_translate.time.sleep'):
            decision=translate_notice(NOTICE,api_key='test-only',budget=budget)
        return budget,decision

    def test_rejected_answers_are_counted_with_the_retry(self):
        budget,decision=self.translate(reply('not json',billing={'deducted_credit':20.5}),
                                       reply('{"include":false,"reason":"仅限本科生"}',billing={'deducted_credit':30.25}))
        self.assertFalse(decision['include'])
        self.assertEqual((budget.used,budget.billed,budget.credits),(2,2,50.75))

    def test_missing_or_malformed_billing_never_breaks_translation(self):
        for billing in ({},{'billing':None},{'billing':{}},{'billing':{'deducted_credit':None}},{'billing':{'deducted_credit':'12'}}):
            budget,_=self.translate(reply('{"include":false,"reason":"仅限本科生"}',**billing))
            self.assertEqual((budget.used,budget.billed,budget.credits),(1,0,0.0),billing)

    def test_runs_are_appended_and_old_ones_expire(self):
        budget=RequestBudget(24);budget.used,budget.billed,budget.credits=3,2,61.23456
        with tempfile.TemporaryDirectory() as folder,patch.object(update,'ROOT',Path(folder)):
            for now in ('2026-05-01T08:17:00+09:00','2026-12-22T08:17:00+09:00','2026-12-23T08:17:00+09:00'):
                update.record_usage(budget,'gpt-6.1-sol',now)
            update.record_usage(RequestBudget(24),'gpt-6.1-sol','2026-12-23T12:17:00+09:00')
            runs=json.loads((Path(folder)/'data'/'usage.json').read_text(encoding='utf8'))['runs']
        self.assertEqual([r['checkedAt'][:10] for r in runs],['2026-12-22','2026-12-23'])
        self.assertEqual(runs[-1],{'checkedAt':'2026-12-23T08:17:00+09:00','model':'gpt-6.1-sol','requests':3,'billedRequests':2,'credits':61.2346})

if __name__=='__main__':unittest.main()
