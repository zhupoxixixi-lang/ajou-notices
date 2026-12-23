"""Discover, recheck and translate notices; preserve previous results on failure."""
import base64, datetime as dt, hashlib, io, json, os, re, time, zlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlparse, urlsplit, urlunsplit, parse_qsl, urlencode
from bs4 import BeautifulSoup
import requests
from crawl import BOARDS, listing, article, fetch, scan_board, session
from ai_translate import translate_notice, DEFAULT_MODEL, RequestBudget
from source_gateway import PageMissing
ROOT=Path(__file__).parent;KST=dt.timezone(dt.timedelta(hours=9));PROMPT_VERSION=4
def read(path,default):
    try:return json.loads(path.read_text(encoding='utf8'))
    except FileNotFoundError:return default
def write(path,data):
    path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf8');tmp.replace(path)
class SourceRemoved(RuntimeError):
    """The school deleted this notice; it is not a temporary read failure."""
def digest(data):return hashlib.sha256(json.dumps(data,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
def base_fingerprint(r):return digest({k:r.get(k) for k in ('titleKo','published','body','images','attachments')})
def allowed_url(url):
    p=urlparse(url);return p.scheme=='https' and (p.hostname in ('ajou.ac.kr','ksdcdb.kr') or (p.hostname or '').endswith('.ajou.ac.kr')) and not p.username

def binary_resource(url,limit):
    """Use the same bounded connection retries for posters/PDFs as for pages."""
    response=session().get(url,timeout=(8,30),headers={'User-Agent':'AjouNoticeArchive/1.0 (public academic notice reader)'})
    response.raise_for_status()
    if len(response.content)>limit:raise ValueError('Official resource exceeds size limit')
    return response
def protect_scope(item):
    if item and item['id']=='373075':
        text='该公告工时表为本科口径，不能直接推定适用于硕博；研究生应另向学校和出入境确认。'
        if text not in (item.get('note') or ''):item={**item,'note':(item.get('note') or '')+' '+text}
    return item
# Korean particles attach directly to "AI", so \b would miss titles such as "AI로".
AI_WORD=r'(?<![A-Za-z])AI(?![A-Za-z])'
UNIVERSITY_ACTIVITY=r'해커톤|hackathon|공모전|경진대회|'+AI_WORD
SECURITY_TOPICS=r'대학원|석사|박사|연구|논문|채용|취업|양성과정|인턴|특강|워크숍|교육\s*(?:안내|생)|챌린지|서포터즈|필수|이수|인권|모집|개최|교류|연수|'+UNIVERSITY_ACTIVITY
def activity_reason(r,words,today):
    """Broad activity words also match result lists and closed calls, which nobody can act on."""
    if not re.search(words,r['titleKo'],re.I):return '标题不含收录关键词'
    if re.search(r'합격자|선발자|시상식|결과\s*발표',r['titleKo']):return '结果公布或颁奖类公告'
    if r.get('displayUntil') and r['displayUntil']<today.isoformat():return '已过学校设定的公告展示期'
    return None
def filter_reason(r,known,today):
    """Return why a notice is dropped before translation, or None to keep it."""
    if r['id'] in known:return None
    if not r.get('pinned') and r.get('published'):
        try:
            if (today-dt.date.fromisoformat(r['published'])).days>150:return '发布已超过150天'
        except ValueError:pass
    title=r['titleKo'];graduate=re.search(r'대학원|석사|박사',title)
    if re.search(r'\[학부\]|학부생\s*대상|대한민국\s*국적|한국\s*국적자',title) and not graduate:return '标题限本科生或韩国国籍'
    if r['board']=='university':
        if re.search(r'외국인|유학생|대학원|석사|박사|BK21|연구|국제|International|인터내셔널|글로벌|논문|학술|세미나|특강|도서관|장학|취업|채용|주차|안전|등록|수료|인권|성희롱|폭력|글쓰기|인공지능',title,re.I):return None
        return activity_reason(r,UNIVERSITY_ACTIVITY,today)
    if r['board']=='oia':
        if re.search(r'학부.*연계',title):return '本科衔接项目'
        if re.search(r'외국인|유학생|대학원|석사|박사|foreigner|international|global|A\.G\.A|festival|visa|한국어|장학|취업|채용',title,re.I):return None
        return activity_reason(r,r'교환|파견|exchange',today)
    if r['board']=='security':
        if re.search(r'수강신청|자기주도|캡스톤|학부생',title) and not graduate:return '本科课程或本科生事项'
        return activity_reason(r,SECURITY_TOPICS,today)
    if r['board']=='library' and not re.search(r'학술|연구|논문|대학원|JCR|DB|데이터|Turnitin|학위|교육|전자자료|EndNote|JIF|ICPSR',title,re.I):return '标题不含收录关键词'
    return None
def candidate(r,known,today):return filter_reason(r,known,today) is None
def filter_entry(row,stage,reason):
    return {**{k:row.get(k) for k in ('id','titleKo','url','source','board','published')},'stage':stage,'reason':reason}
def merge_filter_log(previous,current,resolved,today):
    """Keep dropped notices for 180 days, so they stay reviewable after leaving the scanned pages."""
    oldest=(today-dt.timedelta(days=180)).isoformat()
    first={e['id']:e['recordedAt'] for e in previous}
    kept={e['id']:e for e in previous if e['id'] not in resolved and e['recordedAt']>=oldest}
    kept.update({i:{**e,'recordedAt':first.get(i,today.isoformat())} for i,e in current.items()})
    return sorted(kept.values(),key=lambda e:(e['board'],e['id']))
def record_usage(budget,model,now):
    """Log real credit deductions per run; billedRequests shows how many calls reported one."""
    if not budget.used:return
    path=ROOT/'data/usage.json';oldest=(dt.date.fromisoformat(now[:10])-dt.timedelta(days=180)).isoformat()
    runs=[r for r in read(path,{'runs':[]})['runs'] if r['checkedAt'][:10]>=oldest]
    runs.append({'checkedAt':now,'model':model,'requests':budget.used,'billedRequests':budget.billed,'credits':round(budget.credits,4)})
    write(path,{'runs':runs})
def image_evidence(images,*,page_url=None):
    if os.environ.get('SOURCE_TRANSPORT')=='api' and images:
        # Reader's full-page screenshots include changing view counts and nearby
        # links. Fetch the poster itself so those pixels don't invalidate its
        # fingerprint. On any failure retain the complete-page fallback.
        try:
            return _image_evidence(images, proxy=True)
        except (ValueError, requests.RequestException, OSError):
            from reader_gateway import snapshot_images
            if not page_url:raise ValueError('Official page URL required for complete image evidence')
            return snapshot_images(page_url)
    return _image_evidence(images, proxy=False)

def _image_evidence(images, *, proxy):
    result=[]
    for image in (images if proxy else images[:4]):
        if image['url'].startswith('data:image/') and ';base64,' in image['url']:
            header,encoded=image['url'].split(',',1);mime=header[5:].split(';')[0];body=base64.b64decode(encoded,validate=True)
        else:
            if not allowed_url(image['url']):raise ValueError('Untrusted image host')
            host=urlparse(image['url']).hostname or ''
            if proxy:
                parts=urlsplit(image['url'])
                # A new upstream URL each hour bounds the proxy's 7–31 day
                # cache without changing the URL recorded in the public data.
                query=parse_qsl(parts.query,keep_blank_values=True)
                query.append(('ajou_recheck',str(int(time.time()//3600))))
                target=urlunsplit((parts.scheme,parts.netloc,parts.path,urlencode(query),''))
                r=requests.get('https://images.weserv.nl/',params={'url':target},headers={'User-Agent':'Mozilla/5.0 AjouNoticeArchive/1.0'},timeout=(10,35),allow_redirects=False)
                r.raise_for_status()
                if len(r.content)>12*1024*1024:raise ValueError('Official resource exceeds size limit')
            else:r=binary_resource(image['url'],12*1024*1024)
            body=r.content;mime=r.headers.get('Content-Type','image/jpeg').split(';')[0]
        if len(body)>12*1024*1024:raise ValueError('Poster exceeds size limit')
        if not mime.startswith('image/'):raise ValueError('Poster is not an image')
        # Very wide screenshots can become unreadable when vision services fit
        # the entire strip into one frame. Preserve every pixel in overlapping
        # left-to-right tiles instead of discarding the small text.
        from PIL import Image
        try:
            picture=Image.open(io.BytesIO(body));picture.load()
        except OSError:
            if proxy:raise ValueError('Official poster image could not be decoded') from None
            picture=None
        if picture and picture.width>1024 and picture.width>3*picture.height:
            if picture.mode not in ('RGB','RGBA','L','P'):picture=picture.convert('RGB')
            for left in range(0,picture.width,704):
                stream=io.BytesIO();picture.crop((left,0,min(left+768,picture.width),picture.height)).save(stream,format='PNG')
                tile=stream.getvalue()
                result.append({**image,'hash':hashlib.sha256(tile).hexdigest(),'dataUrl':'data:image/png;base64,'+base64.b64encode(tile).decode(),'highDetail':True,'posterTile':True,**({'posterProxy':True} if proxy else {})})
        else:
            result.append({**image,'hash':hashlib.sha256(body).hexdigest(),'dataUrl':'data:'+mime+';base64,'+base64.b64encode(body).decode(),'highDetail':True,**({'posterProxy':True} if proxy else {})})
        if len(result)>32 or sum(len(x['dataUrl']) for x in result)>20*1024*1024:raise ValueError('Complete poster image evidence exceeds the vision input limit')
    return result
def source_for(row,prior):
    if row['board']=='library':
        from public_sources import LIBRARY,library_article
        if row.get('body') or row.get('images'):
            # The public includeContent list is authoritative too. Some listed
            # notices reject the detail route even while publishing their body.
            source={**row,'extraText':''}
        else:
            payload=json.loads(fetch('https://library.ajou.ac.kr/pyxis-api/1/bulletins/'+row['id'].split('-',1)[1]+'?includeContent=true'))
            if payload.get('code')=='error.idNotFound':raise SourceRemoved('Library notice no longer exists')
            if not payload.get('success'):raise ValueError('Library detail failed')
            detail=payload['data']
            if detail.get('isPrivate') or detail.get('isPersonal'):raise ValueError('Non-public library notice')
            source={**row,**library_article(detail),'extraText':''}
        images=source['images'];source['images']=[i for i in images if allowed_url(i['url']) or i['url'].startswith('data:image/')]
        source['unreadableImages']=len(images)-len(source['images'])
        if not source['body'] and not source['images']:source['unavailableReason']='图书馆公告无可读取正文或有效海报，未猜测内容。'
        return source
    if row['board']=='academic_calendar':
        from public_sources import CALENDAR,calendar_rows
        if 'body' not in row:
            row=next((r for r in calendar_rows(fetch(CALENDAR)) if r['id']==row['id']),None)
            if row is None:raise ValueError('Calendar item removed')
        return {**row,'extraText':''}
    try:html=fetch(row['url'])
    except PageMissing:raise SourceRemoved('Notice page no longer exists') from None
    source={**row,**article(html,row['url'])}
    title=BeautifulSoup(html,'html.parser').select_one('.b-title-box')
    if title:
        full=re.sub(r'^\[[^\]]+\]\s*','',title.get_text(' ',strip=True)).strip()
        old=re.sub(r'^(?:\[[^\]]+\]\s*)+','',(prior or row)['titleKo']).strip()
        source['titleKo']=(prior or row)['titleKo'] if full==old else full
    extra=[]
    for x in (prior or {}).get('extra',[]):
        if x['url']=='https://taekwondo.jbcomz.co.kr/':
            page=fetch(x['url'])
            extra.append(BeautifulSoup(page,'html.parser').get_text(' ',strip=True)[:18000])
    source['extraText']='\n'.join(extra)
    original_images=source['images']
    source['images']=[x for x in original_images if allowed_url(x['url']) or x['url'].startswith('data:image/')]
    source['unreadableImages']=len(original_images)-len(source['images'])
    if not source['body'] and not source['images']:
        pdf=next((a for a in source['attachments'] if a['label'].lower().endswith('.pdf')),None)
        if pdf and allowed_url(pdf['url']):
            pages=None
            if os.environ.get('SOURCE_TRANSPORT')=='api':
                from source_gateway import fetch_pdf_text
                text=fetch_pdf_text(pdf['url'])
                source['extraText']+='\nPDF正文由网页读取API抽取；未完成逐页人工核验。'
            else:
                import io
                from pypdf import PdfReader
                r=binary_resource(pdf['url'],10*1024*1024)
                reader=PdfReader(io.BytesIO(r.content));pages=len(reader.pages)
                text='\n'.join(p.extract_text() or '' for p in reader.pages[:12])
            # Scanned manuals may expose page numbers but no actual prose.
            # Do not send those numbers to the model as if the PDF was read.
            if len(re.findall(r'[A-Za-z\u4e00-\u9fff\uac00-\ud7a3]',text))>=30:
                source['body']=text
                if pages and pages>12:source['extraText']+='\nPDF仅提取前12页，未读取其余页面。'
            else:source['unavailableReason']='PDF为扫描件，未取得可核验正文，不能仅凭页码生成摘要。'
    if not source['body'] and not source['images']:source.setdefault('unavailableReason','官方页面无可读取正文、有效海报或可提取文本的PDF，未猜测内容。')
    return source

def needs_source_retry(state):
    return state.get('action')=='skipped' or any(x in state.get('reason','') for x in ('无可读取','无法读取','扫描件','未取得可核验'))

def cached_source(prior,state,now):
    minutes=int(os.environ.get('SOURCE_CACHE_MINUTES','0'))
    if not state or state.get('prompt')!=PROMPT_VERSION or minutes<=0 or needs_source_retry(state):return False
    if state.get('transport','direct')!=os.environ.get('SOURCE_TRANSPORT','direct'):return False
    if prior and prior.get('fetchStatus')=='stale':return False
    age=dt.datetime.fromisoformat(now)-dt.datetime.fromisoformat(state['checkedAt'])
    return dt.timedelta(0)<=age<dt.timedelta(minutes=minutes)
def last_day(item):
    """Last day a notice still matters, by the same dates as status() in src/core.js."""
    if item.get('kind')=='guide':return None
    if not item.get('event'):return (item.get('end') or '')[:10] or None
    end=item.get('end')
    end_is_event_end=item.get('kind')=='event' and not item.get('eventEvidence') and end and end>=item['event']
    return (item.get('eventEnd') or (end if end_is_event_end else item['event']))[:10]
def recheck_due(row,prior,state,now):
    """Read long-ended notices weekly and rejected ones daily; everything else every run."""
    if not state or state.get('prompt')!=PROMPT_VERSION or needs_source_retry(state):return True
    today=dt.date.fromisoformat(now[:10]);age=(today-dt.date.fromisoformat(state['checkedAt'][:10])).days
    if not prior:return not state.get('reason') or age>=1
    # Schools announce extensions by editing the title, which the listing shows for free.
    if prior.get('fetchStatus')=='stale' or prior.get('reviewNeeded') or row['titleKo']!=prior['titleKo']:return True
    last=last_day(prior)
    if not last or last>=(today-dt.timedelta(days=7)).isoformat():return True
    # Give each notice its own weekday so they do not all fall due in one run.
    return age>=7 or age>=1 and (today.toordinal()+zlib.crc32(row['id'].encode()))%7==0
def process(row,prior,state,seed,model,now,budget=None):
    if cached_source(prior,state,now):
        cached={**prior,'otherSources':row.get('otherSources',prior.get('otherSources',[]))} if prior else None
        return protect_scope(cached),state,'unchanged'
    try:source=source_for(row,prior)
    # Without a fingerprint, a notice that is published again is read as new.
    except SourceRemoved:return None,{'checkedAt':now,'removed':True},'removed'
    base=base_fingerprint(source);pictures=image_evidence(source.get('images',[]),page_url=source['url'])
    remote_posters=any(x.get('remoteUrl') or x.get('pageSnapshot') or x.get('posterProxy') for x in pictures)
    unhashed_remote_posters=any((x.get('remoteUrl') or x.get('pageSnapshot') or x.get('posterProxy')) and not x.get('hash') for x in pictures)
    fingerprint_kind='page-snapshot' if any(x.get('pageSnapshot') for x in pictures) else 'posters' if any(x.get('posterProxy') for x in pictures) else 'direct'
    if state and state.get('fingerprintKind')=='posters' and fingerprint_kind=='page-snapshot' and state.get('sourceFingerprint')==base:
        # A screenshot and an original poster cannot be compared. Keep the
        # reviewed result instead of treating a proxy outage as changed content.
        from source_gateway import GatewayError
        raise GatewayError('Poster image check unavailable; retaining previous result')
    posters=[x.get('hash') or {'remoteUrl':x.get('remoteUrl'),'pageSnapshot':bool(x.get('pageSnapshot'))} for x in pictures]
    fingerprint=lambda by:digest({'base':base,'posters':posters,'extra':source['extraText'],'model':by,'prompt':PROMPT_VERSION})
    key=fingerprint(model)
    # Changing the translation model does not make an unchanged notice new.
    # States saved before poster hashes existed, or from a page screenshot whose view counter
    # changes every time, can only be compared by page text and image addresses.
    no_poster_hash=state and state.get('fingerprintKind') in (None,'page-snapshot')
    if state and not unhashed_remote_posters and (state.get('fingerprint')==fingerprint(state.get('model')) or no_poster_hash and state.get('sourceFingerprint')==base):
        state={**state,'fingerprint':key}
    record={k:source[k] for k in ('id','titleKo','url','source','board','published','attachments')};record['fetchedAt']=now
    record['otherSources']=row.get('otherSources',[])
    record['displayUntil']=row.get('displayUntil')
    new_state={'fingerprint':key,'fingerprintKind':fingerprint_kind,'checkedAt':now,'sourceFingerprint':base,'model':model,'prompt':PROMPT_VERSION,'transport':os.environ.get('SOURCE_TRANSPORT','direct')}
    if source.get('unavailableReason'):
        old={**prior,'reviewNeeded':True,'fetchStatus':'stale'} if prior else None
        return old,{**new_state,'reason':source['unavailableReason'],'action':'skipped'},'skipped'
    if not unhashed_remote_posters and state and state.get('fingerprint')==key and prior and prior.get('editorial')=='auto' and any(s in (prior.get('note') or '') for s in ('中国公民不符合','中国申请人不符合','仅限韩国国籍')):
        return None,{**new_state,'reason':prior['note']},'excluded'
    if not unhashed_remote_posters and not prior and state and state.get('fingerprint')==key and state.get('reason') and not needs_source_retry(state):
        return None,{**new_state,'reason':state['reason']},'excluded'
    if not unhashed_remote_posters and state and state.get('fingerprint')==key:return (protect_scope({**prior,**record,'lastCheckedAt':now,'fetchStatus':'ok','reviewNeeded':False}) if prior else None),{**state,**new_state},'unchanged'
    if not remote_posters and seed and seed.get('reviewedFingerprint')==base:return {**seed,**record,'lastCheckedAt':now,'editorial':'human','fetchStatus':'ok'},new_state,'unchanged'
    dropped=None if prior else filter_reason(source,set(),dt.date.fromisoformat(now[:10]))
    if dropped:
        new_state['reason']=dropped;return None,new_state,'excluded'
    poster_count=len(source.get('images',[]))
    source['images']=pictures
    if any(x.get('pageSnapshot') for x in pictures):source['imageMode']='official-page-snapshot'
    elif any(x.get('posterTile') for x in pictures):source['imageMode']='official-poster-tiles'
    elif any(x.get('posterProxy') for x in pictures):source['imageMode']='official-posters'
    decision=translate_notice(source,model=model,budget=budget)
    if not decision['include']:
        new_state['reason']=decision['reason'];return None,new_state,'excluded'
    if row['board']=='academic_calendar':
        decision.update(start=source.get('calendarStart'),end=source.get('calendarEnd'),event=None,eventEnd=None,kind='deadline',endEvidence=source.get('calendarPeriod') if source.get('calendarEnd') else '')
        decision['note']=(decision.get('note') or '')+' 大学院通用学事日程，个人办理资格及学科细节以专项公告为准；日程可能调整。'
    item={**record,**{k:decision.get(k) for k in ('title','tags','audience','summary','details','start','end','event','eventEnd','kind','note','endEvidence','eventEvidence','eligibility')},'editorial':'auto','translationModel':model,'translatedAt':now,'lastCheckedAt':now,'fetchStatus':'ok','reviewNeeded':False,'evidence':'官方正文与海报，由 AI 自动整理','extra':(prior or {}).get('extra',[])}
    if poster_count>4 and source.get('imageMode') not in ('official-page-snapshot','official-poster-tiles','official-posters'):item['note']=(item.get('note') or '')+' 海报仅识别前4张，请对照完整原文。'
    if source.get('unreadableImages'):item['note']=(item.get('note') or '')+' 官方页面含失效 blob 图片，以上内容仅依据可读取正文和附件。'
    return protect_scope(item),new_state,'translated'
def run():
    env=ROOT/'.env'
    if env.exists():
        for line in env.read_text(encoding='utf8').splitlines():
            if line.strip() and not line.startswith('#') and '=' in line:
                k,v=line.split('=',1);os.environ.setdefault(k.strip(),v.strip().strip('\"\''))
    if not os.environ.get('TRANSLATE_API_KEY'):raise RuntimeError('TRANSLATE_API_KEY missing')
    seed=read(ROOT/'data/seed.json',{});archive=read(ROOT/'data/archive.json',seed)
    items={r['id']:r for r in archive['items']};seeds={r['id']:r for r in seed['items']};states=read(ROOT/'data/state.json',{})
    now=dt.datetime.now(KST).isoformat();today=dt.date.fromisoformat(now[:10]);model=os.environ.get('TRANSLATE_MODEL') or DEFAULT_MODEL
    rows={};errors=[];coverage=[];pending=[]
    previous_sources={s['key']:s for s in archive.get('sources',[])}
    for board,(_,url) in BOARDS.items():
        print(f'[listing] {board}',flush=True)
        result,health=scan_board(board,set(states)|set(items),today)
        health['checkedAt']=now
        health['lastSuccessAt']=previous_sources.get(board,{}).get('lastSuccessAt')
        coverage.append(health)
        if health['status']=='error':
            errors.append({'board':board,'error':health['error'],'reason':health.get('reason','')})
            print(f"::warning title=Official source {board}::{health['error']} {health.get('reason','')}",flush=True)
        for row in result:
            if row['id'] in rows:
                rows[row['id']].setdefault('otherSources',[]).append({'key':board,'name':row['source'],'url':row['url']})
            else:rows[row['id']]=row
    if sum(x['status']=='ok' for x in coverage)<max(3,len(BOARDS)//2+1):raise RuntimeError('Most official boards failed; leaving published data unchanged')
    for ident,r in items.items():rows.setdefault(ident,{k:r[k] for k in ('id','board','source','titleKo','published','url')})
    hard_exclusions={r['id'] for r in seed.get('exclusions',[]) if '未展开' not in r['reason']}
    for ident in hard_exclusions:items.pop(ident,None)
    # Kept apart from state.json: scan_board treats ids in state as already read and
    # would stop paging before reaching notices that no rule has accepted yet.
    dropped={};tasks=[];deferred=0
    for r in rows.values():
        if r['id'] in hard_exclusions:continue
        reason=filter_reason(r,set(items),today)
        if reason:dropped[r['id']]=filter_entry(r,'标题筛选',reason);continue
        prior,state=items.get(r['id']),states.get(r['id'])
        if recheck_due(r,prior,state,now):tasks.append(r);continue
        deferred+=1
        if not prior:dropped[r['id']]=filter_entry(r,'正文筛选',state['reason'])
    # With a bounded request budget, check new and least-recently checked items
    # first so a repeatedly changing page cannot starve the rest indefinitely.
    tasks.sort(key=lambda row: states.get(row['id'],{}).get('checkedAt') or '')
    if os.environ.get('SOURCE_TRANSPORT')=='api':
        from reader_gateway import fetch_pages
        urls=[r['url'] for r in tasks if r['board'] not in ('library','academic_calendar') and not cached_source(items.get(r['id']),states.get(r['id']),now)]
        print(f'[API] Prefetching {len(urls)} official details',flush=True)
        fetch_pages(urls)
    stats={'checkedAt':now,'model':model,'transport':os.environ.get('SOURCE_TRANSPORT','direct'),'scanned':len(rows),'pages':sum(x['pages'] for x in coverage),'boards':sum(x['status']=='ok' for x in coverage),'translated':0,'unchanged':0,'excluded':0,'skipped':0,'removed':0,'deferred':deferred,'errors':errors,'schedule':'每日 08:17、12:17、18:17 KST','sourceStatus':coverage}
    failures=0
    try: request_limit=max(1,min(int(os.environ.get('TRANSLATE_MAX_REQUESTS','24')),80))
    except ValueError: request_limit=24
    budget=RequestBudget(request_limit)
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs={pool.submit(process,row,items.get(row['id']),states.get(row['id']),seeds.get(row['id']),model,now,budget):row for row in tasks}
        for job in as_completed(jobs):
            row=jobs[job];ident=row['id']
            try:
                result,state,action=job.result();states[ident]=state;stats[action]+=1
                if action=='skipped':
                    pending.append({'id':ident,'board':row['board'],'url':row['url'],'reason':state.get('reason','原文不完整')})
                    for health in coverage:
                        if health['key']==row['board'] and health['status']=='ok':health['status']='partial'
                if result:items[ident]=result
                else:
                    items.pop(ident,None)
                    if action in ('excluded','unchanged') and state.get('reason'):dropped[ident]=filter_entry(row,'正文筛选',state['reason'])
                print(f'[{ident}] {action}',flush=True)
            except Exception as e:
                failures+=1;stats['errors'].append({'id':ident,'error':type(e).__name__})
                from ai_translate import TranslationError
                from source_gateway import GatewayError
                reason=str(e)[:300] if isinstance(e,(TranslationError,GatewayError)) else type(e).__name__
                stats['errors'][-1]['reason']=reason
                pending.append({'id':ident,'board':row['board'],'url':row['url'],'reason':reason})
                for health in coverage:
                    if health['key']==row['board'] and health['status']=='ok':health['status']='partial'
                if ident in items:
                    items[ident]={**items[ident],'fetchStatus':'stale','reviewNeeded':isinstance(e,TranslationError) or items[ident].get('reviewNeeded',False)}
                print(f'[{ident}] '+('retained previous data' if ident in items else 'not published')+f' ({reason})',flush=True)
    # Credits are spent even when the run is abandoned below.
    record_usage(budget,model,now)
    stats['translationRequests']=budget.used;stats['translationRequestLimit']=budget.limit
    if tasks and not any(stats[k] for k in ('translated','unchanged','excluded','removed')):
        raise RuntimeError('No successful source checks; leaving published data unchanged')
    for health in coverage:
        if health['status']=='ok':health['lastSuccessAt']=now
    archive={**seed,'items':list(items.values()),'sources':coverage,'pending':pending,'scanned':len(rows),'pages':stats['pages'],'checkedAt':now,'updatedAt':now,'automatic':True,'schedule':stats['schedule'],'translationModel':model,'errors':stats['errors'],'updateStats':{k:v for k,v in stats.items() if k!='errors'}}
    filtered=read(ROOT/'data/filtered.json',{'items':[]})['items']
    resolved=set(items)|{x['id'] for x in pending}
    write(ROOT/'data/filtered.json',{'items':merge_filter_log(filtered,dropped,resolved,today)})
    write(ROOT/'data/archive.json',archive);write(ROOT/'data/state.json',states);write(ROOT/'data/update.json',stats)
    print(json.dumps({'items':len(items),**stats},ensure_ascii=False))
    if failures or errors:print('Partial update: failed items retained and marked for review.',flush=True)
    return archive
if __name__=='__main__':run()
