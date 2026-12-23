import datetime as dt
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import update
from crawl import BOARDS, scan_board
from reader_gateway import allowed_page

TODAY=dt.date(2026,12,23)
EXCHANGE={'id':'381396','board':'oia','titleKo':'2027-2 파견교환 모집일정 사전안내','published':'','displayUntil':'2026-12-28'}
HACKATHON={'id':'381262','board':'university','titleKo':"[앵커] 2026 '앵커(ANCHOR) Winter AI 해커톤' 참가자 모집!",'published':'2026-12-21','displayUntil':None}

def reason(board,title,**fields):
    row={'id':'1','board':board,'titleKo':title,'published':'2026-12-20','displayUntil':None,**fields}
    return update.filter_reason(row,set(),TODAY)

class TitleRuleTests(unittest.TestCase):
    def test_the_two_reported_notices_are_kept(self):
        self.assertIsNone(update.filter_reason(EXCHANGE,set(),TODAY))
        self.assertIsNone(update.filter_reason(HACKATHON,set(),TODAY))

    def test_ai_matches_as_a_word_and_before_korean_particles(self):
        for title in ('내 아이디어, AI로 웹앱까지 만들어볼까?',"'AI·반도체 해외 기업탐방' 참가자 모집",'생성형 AI 실전 활용 교육'):
            self.assertIsNone(reason('university',title),title)
        for title in ('MAIN Hall 이용 안내','OpenAIR 행사 안내','Email 점검 안내','겨울학교(AIWS) 안내'):
            self.assertEqual(reason('university',title),'标题不含收录关键词',title)

    def test_results_and_award_ceremonies_are_not_new_activities(self):
        for board,title in (('university','2026학년도 생성형 AI 학습 활용 사례 공모전 결과 발표'),
                            ('university','2026 AI 행정혁신 우수사례 공모전 시상식 및 공유회 참석 안내'),
                            ('oia','2026년 동계 3차 해외단기파견 합격자 발표')):
            self.assertEqual(reason(board,title),'结果公布或颁奖类公告',title)

    def test_exchange_call_is_kept_through_its_last_display_day(self):
        title='2027-1학기 파견 교환학생 3차 모집 공고'
        self.assertIsNone(reason('oia',title,published='',displayUntil='2026-12-23'))
        self.assertEqual(reason('oia',title,published='',displayUntil='2026-12-22'),'已过学校设定的公告展示期')

    def test_existing_rules_do_not_gain_the_new_limits(self):
        self.assertIsNone(reason('oia','외국인 유학생 장학 합격자 발표',displayUntil='2026-12-01'))
        self.assertIsNone(reason('university','대학원 장학생 선발 결과 발표'))
        self.assertEqual(reason('oia','2027년 2학기 파견 해외 우수대학 학부·석사 연계 과정생 1차 모집'),'本科衔接项目')

    def test_security_board_drops_undergraduate_matters(self):
        for title in ('[수강신청]2027-1학기 자기주도연구 1 신청 안내','2027-1 사이버보안캡스톤디자인 사전 공지','정보보호응용및보증연구실(ISAA) 학부생 인턴 연구원 모집'):
            self.assertEqual(reason('security',title),'本科课程或本科生事项',title)
        self.assertEqual(reason('security','[졸업]2027.02월 졸업예정자 심화전공 신청 안내'),'标题不含收录关键词')
        for title in ('전국 대학생/대학원생 프로그래밍 경진대회 개최 안내','[채용연계형]SK쉴더스 클라우드 기반 스마트 융합보안 양성과정 교육생모집','[2026 사이버안보 논문 공모전]'):
            self.assertIsNone(reason('security',title),title)

    def test_security_board_keeps_required_training_calls_and_exchanges(self):
        for ident,published,title in (
            ('380861','2026-12-10','2026 인권센터 법정필수 교육 이수 안내'),
            ('378885','2026-11-06','[데이터보안]2026 AJOU-ASU pwn.college 간 교류 프로그램(해외연수) 대상자 모집 안내(~11.12.(목)오후2까지)'),
            ('378577','2026-11-04','[데이터보안]2026학년도 COSS 국가기관(국가정보원) 견학 프로그램 참가자 모집'),
            ('380201','2026-11-30','2026 LISAthon ADAPT 개최안내')):
            self.assertIsNone(reason('security',title,id=ident,published=published),title)
        self.assertEqual(reason('university','2026 LISAthon ADAPT 개최안내'),'标题不含收录关键词')

    def test_old_notices_report_their_age(self):
        self.assertEqual(reason('security','사이버안보 논문 공모전',published='2026-06-01'),'发布已超过150天')

    def test_security_pages_pass_the_reader_allowlist(self):
        url=BOARDS['security'][1]
        self.assertTrue(allowed_page(url+'?mode=list&articleLimit=10&article.offset=0'))
        self.assertTrue(allowed_page(url+'?mode=view&articleNo=381000'))

class FilterLogTests(unittest.TestCase):
    def run_update(self,root,rows,decision):
        boards={key:BOARDS[key] for key in ('graduate','oia','university')}
        def scan(board,*_):
            return [dict(r) for r in rows if r['board']==board],{'key':board,'status':'ok','pages':1,'error':None}
        env={'TRANSLATE_API_KEY':'test-placeholder','SOURCE_TRANSPORT':'direct','SOURCE_CACHE_MINUTES':'0'}
        with patch.object(update,'ROOT',root),patch.object(update,'BOARDS',boards),patch.object(update,'scan_board',side_effect=scan),\
             patch.object(update,'source_for',side_effect=lambda row,_:{**row,'extraText':'','body':'공지 본문','images':[],'attachments':[]}),\
             patch.object(update,'translate_notice',return_value=decision),patch.dict(os.environ,env):
            archive=update.run()
        read=lambda name:json.loads((root/'data'/name).read_text(encoding='utf8'))
        return archive,read('state.json'),{e['id']:e for e in read('filtered.json')['items']}

    def test_dropped_notices_are_logged_without_counting_as_read(self):
        today=dt.datetime.now(update.KST).date().isoformat()
        def row(ident,board,title):
            return {'id':ident,'board':board,'source':BOARDS[board][0],'titleKo':title,'published':today,'url':BOARDS[board][1]+'?mode=view&articleNo='+ident}
        rows=[row('10','university','메이커데이 체험 안내'),row('11','university','AI 해커톤 참가자 모집')]
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'data').mkdir()
            (root/'data'/'seed.json').write_text(json.dumps({'items':[],'exclusions':[]}),encoding='utf8')
            archive,state,log=self.run_update(root,rows,{'include':False,'reason':'海报写明仅限本科生'})
            second,_,again=self.run_update(root,rows,{'include':False,'reason':'不应再次调用'})
        self.assertNotIn('10',state)
        self.assertEqual({k:log['10'][k] for k in ('titleKo','url','source','stage','reason')},
                         {'titleKo':rows[0]['titleKo'],'url':rows[0]['url'],'source':'学校综合公告','stage':'标题筛选','reason':'标题不含收录关键词'})
        self.assertEqual((log['11']['stage'],log['11']['reason']),('正文筛选','海报写明仅限本科生'))
        self.assertEqual(again,log)
        self.assertEqual(second['updateStats']['deferred'],1)
        self.assertNotIn('filtered',archive)

    def test_log_forgets_accepted_and_expired_entries_but_keeps_first_date(self):
        entry=lambda ident,date:{'id':ident,'board':'oia','reason':'旧原因','recordedAt':date}
        previous=[entry('accepted','2026-12-01'),entry('expired','2026-01-01'),entry('left-the-pages','2026-10-01'),entry('seen-again','2026-11-01')]
        current={'seen-again':{'id':'seen-again','board':'oia','reason':'新原因'},'new':{'id':'new','board':'oia','reason':'新原因'}}
        merged={e['id']:e for e in update.merge_filter_log(previous,current,{'accepted'},TODAY)}
        self.assertEqual(set(merged),{'left-the-pages','seen-again','new'})
        self.assertEqual((merged['seen-again']['reason'],merged['seen-again']['recordedAt']),('新原因','2026-11-01'))
        self.assertEqual(merged['new']['recordedAt'],'2026-12-23')

class RecheckTests(unittest.TestCase):
    NOW='2026-12-23T08:17:00+09:00'
    def due(self,item=None,*,checked='2026-12-22',row=None,now=NOW,**state):
        prior=item and {'id':'1','titleKo':'공지','kind':'deadline','fetchStatus':'ok',**item}
        state={'prompt':update.PROMPT_VERSION,'checkedAt':checked+'T12:17:00+09:00',**state}
        return update.recheck_due({'id':'1','titleKo':'공지',**(row or {})},prior,state,now)

    def test_open_recent_and_undated_notices_are_checked_every_run(self):
        for item in ({'end':'2026-12-27'},{'end':'2026-12-16'},{'end':None},{'kind':'guide','end':None},
                     {'end':'2026-11-01','event':'2027-01-12'},{'kind':'event','event':'2026-12-01','end':'2026-12-30'}):
            self.assertTrue(self.due(item,checked='2026-12-23'),item)

    def test_long_ended_notices_are_checked_exactly_once_a_week(self):
        for ident in ('381001','380732','library-23063'):
            checked=dt.date(2026,12,23);days=[]
            for offset in range(1,29):
                day=checked+dt.timedelta(days=offset)
                last=days[-1] if days else checked
                if self.due({'end':'2026-12-01'},checked=last.isoformat(),row={'id':ident},now=day.isoformat()+'T08:17:00+09:00'):days.append(day)
            self.assertEqual(len(days),4)
            self.assertEqual({(b-a).days for a,b in zip(days,days[1:])},{7})

    def test_a_missed_weekly_check_is_made_up_the_next_day(self):
        for day in range(7):
            now=f'2026-12-{23+day}T08:17:00+09:00';checked=dt.date(2026,12,16+day).isoformat()
            self.assertTrue(self.due({'end':'2026-12-01'},checked=checked,now=now))

    def test_edited_or_unconfirmed_ended_notices_are_checked_at_once(self):
        ended={'end':'2026-12-01'}
        self.assertFalse(self.due(ended,checked='2026-12-23'))
        self.assertTrue(self.due(ended,checked='2026-12-23',row={'titleKo':'[모집연장] 공지'}))
        self.assertTrue(self.due({**ended,'fetchStatus':'stale'},checked='2026-12-23'))
        self.assertTrue(self.due(ended,checked='2026-12-23',prompt=update.PROMPT_VERSION-1))

    def test_rejected_notices_are_checked_daily_and_unread_ones_every_run(self):
        self.assertFalse(self.due(checked='2026-12-23',reason='仅限本科生'))
        self.assertTrue(self.due(checked='2026-12-22',reason='仅限本科生'))
        self.assertTrue(self.due(checked='2026-12-23',reason='官方页面无可读取正文',action='skipped'))
        self.assertTrue(update.recheck_due({'id':'1','titleKo':'공지'},None,None,self.NOW))

class IncrementalScanTests(unittest.TestCase):
    def test_unread_notice_on_a_later_page_is_reached(self):
        """Mirrors 2026-12-23: the hackathon sat on page 3 behind notices no rule had accepted."""
        def fetcher(url):
            page=int(url.split('article.offset=')[1])//10
            ids=[f'{page}{i}' for i in range(10)]
            if page==2:ids[4]=HACKATHON['id']
            return '<table>'+''.join(f'<tr><td><a href="?mode=view&articleNo={i}">공지 {i}</a></td><td class="b-date">2026-12-21</td></tr>' for i in ids)+'</table>'
        accepted={f'{page}{i}' for page in range(3) for i in range(10)}-{'13'}
        rows,_=scan_board('university',accepted,TODAY,fetcher=fetcher)
        self.assertIn(HACKATHON['id'],{r['id'] for r in rows})
        # If the dropped notice "13" were stored as read, paging would stop at page 2.
        rows,health=scan_board('university',accepted|{'13'},TODAY,fetcher=fetcher)
        self.assertEqual(health['boundary'],'known-page')
        self.assertNotIn(HACKATHON['id'],{r['id'] for r in rows})

if __name__=='__main__':unittest.main()
