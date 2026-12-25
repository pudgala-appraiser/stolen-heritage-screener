#!/usr/bin/env python3
"""검색기 동작 시험 — 배포 전에 돌린다.

    python tools/test_screener.py [index.html이 든 폴더]        (기본: 이 저장소)

실제 크롬에서 index.html을 열어 목록 읽기, 대조, 등록·회수·발행, 사진 대조, PDF 변환을 눌러 본다.
playwright(크롬), openpyxl, reportlab이 필요하다. 시험 물품은 모두 지어낸 것이다.
하나라도 어긋나면 FAIL 줄을 남기고 종료 코드 1로 끝난다."""
import contextlib, datetime, functools, http.server, io, os, pathlib, shutil, sys, tempfile, threading, traceback, unicodedata
from playwright.sync_api import sync_playwright

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), '..'))
CHROME = next((p for p in ('/usr/bin/google-chrome', '/usr/bin/chromium') if os.path.exists(p)), None)
TMP = tempfile.mkdtemp(prefix='screener-test-')
TESTS = []


def test(f):
    TESTS.append(f)
    return f


def eq(got, want, what=''):
    assert got == want, '%s\n      나온 값 %r\n      바란 값 %r' % (what, got, want)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


class App:
    """새 브라우저 문맥에서 검색기를 연다. 보관분(localStorage)은 시험마다 빈 채로 시작한다."""

    def __init__(self, browser, root, init=None):
        self.srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=root))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.ctx = browser.new_context(timezone_id='Asia/Seoul', accept_downloads=True, viewport={'width': 1100, 'height': 900})
        self.pg = self.ctx.new_page()
        self.errors, self.dialogs = [], []
        self.pg.on('pageerror', lambda e: self.errors.append(str(e)))
        self.pg.on('dialog', lambda d: (self.dialogs.append(d.message), d.accept()))
        if init:
            self.pg.add_init_script(init)
        self.url = 'http://127.0.0.1:%d/index.html' % self.srv.server_port
        self.open()

    def open(self):
        self.pg.goto(self.url)
        self.pg.wait_for_function("document.getElementById('enginebadge').textContent.indexOf('중')<0")

    def close(self):
        self.ctx.close()
        self.srv.shutdown()

    def js(self, code, arg=None):
        return self.pg.evaluate(code, arg)

    def tab(self, t):
        self.pg.click('nav button[data-tab=%s]' % t)

    def upload(self, name, data):
        self.tab('batch')
        self.pg.fill('#batchInput', '')
        self.pg.set_input_files('#batchCsv', {'name': name, 'mimeType': 'application/octet-stream', 'buffer': data})
        self.pg.wait_for_timeout(350)
        return self.pg.input_value('#batchInput').split('\n') if self.pg.input_value('#batchInput') else []

    def note(self):
        return self.js("(document.getElementById('batchNote')||{}).textContent||''")

    def batch(self, text):
        self.tab('batch')
        self.pg.fill('#batchInput', text)
        self.pg.click('#runBatch')
        self.pg.wait_for_function("!document.getElementById('runBatch').disabled&&BATCH")
        return self.js("BATCH.rows.map(r=>({qn:r.qn,st:r.st,s:+r.best.s.toFixed(3),id:r.best.r&&r.best.r['정본ID'],rest:r.rest}))")

    def add(self, name, kind='도난', rcpt='', cnt='1', notice='2026.12.20.'):
        self.tab('manage')
        for k, v in (('f_name', name), ('f_notice', notice), ('f_rcpt', rcpt), ('f_cnt', cnt)):
            self.pg.fill('#' + k, v)
        self.pg.check('input[name=f_kind][value=%s]' % kind)
        self.pg.click('#addRec')
        return self.dialogs[-1]

    def recover(self, rid, rem):
        self.tab('manage')
        self.pg.fill('#u_id', rid)
        self.pg.click('#u_find')
        self.pg.fill('#u_rem', str(rem))
        self.pg.click('#u_apply')
        return self.dialogs[-1] if self.dialogs else ''

    def publish(self):
        d = tempfile.mkdtemp(dir=TMP)
        self.tab('manage')
        with self.pg.expect_download() as dl:
            self.pg.click('#publish')
        dl.value.save_as(os.path.join(d, 'index.html'))
        for n in ('images', 'fonts'):
            os.symlink(os.path.join(ROOT, n), os.path.join(d, n))
        return d


@contextlib.contextmanager
def app(browser, root=ROOT, init=None):
    a = App(browser, root, init)
    try:
        yield a
        eq(a.errors, [], '화면 오류가 났습니다')
    finally:
        a.close()


def xlsx(*sheets, hidden=()):
    import openpyxl
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for title, rows in sheets:
        ws = wb.create_sheet(title)
        for r in rows:
            ws.append(r)
        if title in hidden:
            ws.sheet_state = 'hidden'
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


HEAD = ['연번', '유물명칭', '유물크기', '수량', '시대']
A = [1, '충남 예산 이의천 영정', '90×60cm', '1점', '조선']
B = [2, '분청사기 인화문 접시', '지름 15cm', '1점', '조선']
LA, LB = '충남 예산 이의천 영정 | 90×60cm | 조선', '분청사기 인화문 접시 | 지름 15cm | 조선'


def csv(rows):
    return '\r\n'.join(','.join(map(str, r)) for r in rows) + '\r\n'


# ── 목록 읽기 ─────────────────────────────────────────────
@test
def 엑셀이_저장한_CP949_CSV를_읽는다(b):
    with app(b) as a:
        eq(a.upload('a.csv', csv([HEAD, A, B]).encode('cp949')), [LA, LB])
        eq(a.upload('a.csv', csv([HEAD, A, B]).encode('utf-8-sig')), [LA, LB])
        eq(a.upload('a.txt', '\t'.join(HEAD).encode('utf-16') + '\n'.encode('utf-16-le') + '\t'.join(map(str, A)).encode('utf-16-le')), [LA])


@test
def CSV_칸_안의_줄바꿈이_건을_끊지_않는다(b):
    with app(b) as a:
        t = '연번,유물명칭,유물크기,수량,시대\r\n1,"고령박씨\n소윤공파 문적","30×20cm\n25×18cm",1점,조선\r\n2,"합작도(김종현, 신석정)",47.5×122cm,1점,근대\r\n'
        eq(a.upload('a.csv', t.encode('utf-8-sig')), ['고령박씨 소윤공파 문적 | 30×20cm 25×18cm | 조선', '합작도(김종현, 신석정) | 47.5×122cm | 근대'])


@test
def CSV_칸_안의_따옴표가_뒷줄을_삼키지_않는다(b):
    with app(b) as a:
        t = '연번,유물명칭,유물크기,수량,시대\n1,벼루 5" 크기,12cm,1,조선\n2,연적,3cm,1,조선\n'
        eq(a.upload('a.csv', t.encode()), ['벼루 5" 크기 | 12cm | 조선', '연적 | 3cm | 조선'])


@test
def 엑셀_칸_안의_줄바꿈과_세로줄이_건을_끊지_않는다(b):
    with app(b) as a:
        r = [1, '고령박씨\n소윤공파 문적', '높이 10cm\n너비 5cm', '1점', '조선|후기']
        eq(a.upload('a.xlsx', xlsx(('목록', [HEAD, r]))), ['고령박씨 소윤공파 문적 | 높이 10cm 너비 5cm | 조선/후기'])


@test
def 엑셀의_여러_시트를_모두_읽고_건수를_알린다(b):
    with app(b) as a:
        eq(a.upload('a.xlsx', xlsx(('구입', [HEAD, A]), ('기증', [HEAD, B]), ('참고', [['담당', '홍길동']]))), [LA, LB])
        n = a.note()
        for w in ('2건', '구입 1건', '기증 1건', '참고'):
            assert w in n, '알림에 %r 없음: %r' % (w, n)


@test
def 숨긴_시트는_읽지_않고_알린다(b):
    with app(b) as a:
        eq(a.upload('a.xlsx', xlsx(('구입', [HEAD, A]), ('작년', [HEAD, B]), hidden=('작년',))), [LA])
        assert '작년' in a.note(), a.note()


@test
def 제목줄의_유물명세서를_머리글로_보지_않는다(b):
    with app(b) as a:
        eq(a.upload('a.xlsx', xlsx(('목록', [['2026년 구입 예정 유물명세서'], [], HEAD, A, B]))), [LA, LB])


@test
def 띄어_쓴_머리글과_명칭_품명_머리글을_알아본다(b):
    with app(b) as a:
        for h in (['연번', '명 칭', '규 격', '수량', '시 대'], ['번호', '작품명', '크기(cm)', '수량', '제작시기'], ['연번', '유물명(국문)', '규격', '수량', '시대']):
            eq(a.upload('a.xlsx', xlsx(('목록', [h, A, B]))), [LA, LB], str(h))
            eq(a.upload('a.csv', csv([h, A, B]).encode()), [LA, LB], str(h))


@test
def 머리글이_없으면_글자가_든_첫_칸을_명칭으로_보고_알린다(b):
    with app(b) as a:
        eq(a.upload('a.xlsx', xlsx(('목록', [A, B]))), ['충남 예산 이의천 영정 | 90×60cm | 1점 | 조선', '분청사기 인화문 접시 | 지름 15cm | 1점 | 조선'])
        assert '머리글' in a.note(), a.note()


@test
def 명칭이_빈_행은_빼고_그_수를_알린다(b):
    with app(b) as a:
        eq(a.upload('a.xlsx', xlsx(('목록', [HEAD, A, [2, '', '10cm', '1점', '조선'], B]))), [LA, LB])
        assert '명칭 칸이 빈 1행' in a.note(), a.note()


@test
def 같은_CSV를_고쳐서_다시_고르면_다시_읽는다(b):
    with app(b) as a:
        a.tab('batch')
        p = os.path.join(TMP, 'same.csv')
        for rows, want in (([HEAD, A], [LA]), ([HEAD, A, B], [LA, LB])):
            pathlib.Path(p).write_bytes(csv(rows).encode('utf-8-sig'))
            a.pg.set_input_files('#batchCsv', p)
            a.pg.wait_for_timeout(300)
            eq(a.pg.input_value('#batchInput').split('\n'), want)
            eq(a.js("document.getElementById('batchCsv').value"), '', '파일 칸이 비워져야 같은 파일을 다시 고를 수 있습니다')


@test
def 읽을_수_없는_형식은_입력창에_쏟지_않고_알린다(b):
    with app(b) as a:
        for name in ('목록.hwp', '목록.hwpx', '목록.docx', '사진.jpg'):
            eq(a.upload(name, b'\xd0\xcf\x11\xe0' + bytes(range(256))), [], name)
            assert '읽' in a.note(), a.note()
        eq(a.upload('a.xlsm', xlsx(('목록', [HEAD, A]))), [LA])


@test
def 텍스트_파일은_붙여넣은_것처럼_그대로_넣는다(b):
    with app(b) as a:
        eq(a.upload('a.txt', '합작도(김종현, 신석정) | 47.5×122cm | 근대\n고부청금안'.encode()), ['합작도(김종현, 신석정) | 47.5×122cm | 근대', '고부청금안'])


@test
def 엑셀에서_붙여넣은_줄바꿈_든_칸을_한_건으로_읽는다(b):
    with app(b) as a:
        r = a.batch('연번\t유물명칭\t크기\n1\t"고령박씨\n소윤공파 문적"\t"30cm\n20cm"\n2\t이의천 영정\t90cm')
        eq([(x['qn'], x['rest']) for x in r], [('고령박씨 소윤공파 문적', ['30cm 20cm']), ('이의천 영정', ['90cm'])])


@test
def 붙여넣은_표의_명칭_머리글을_알아본다(b):
    with app(b) as a:
        r = a.batch('접수번호\t명칭\t크기\t시대\n가-1\t이의천 영정\t90cm\t조선\n가-2\t\t10cm\t조선')
        eq([(x['qn'], x['rest']) for x in r], [('이의천 영정', ['90cm', '조선'])])
        assert '명칭 칸이 빈 1행' in a.js("document.getElementById('batchSummary').textContent")


@test
def 유물명칭이라는_말이_든_줄을_버리지_않는다(b):
    with app(b) as a:
        r = a.batch('유물명 | 규격 | 시대\n유물명칭 : 이의천 영정\n"무제" | 30cm\n연번,유물명칭,유물크기')
        eq([x['qn'] for x in r], ['유물명칭 : 이의천 영정', '"무제"'])


@test
def 읽을_것이_없으면_그렇다고_알린다(b):
    with app(b) as a:
        eq(a.upload('빈.xlsx', xlsx(('목록', []))), [])
        assert '읽을 유물이 없습니다' in a.note(), a.note()


# ── 대조 ─────────────────────────────────────────────────
@test
def 비표준_문자가_섞여도_같은_판정이_나온다(b):
    with app(b) as a:
        base = {'고령박씨·소윤공파 문적': ['고령박씨•소윤공파 문적', '고령박씨∙소윤공파 문적', '고령박씨・소윤공파 문적'],
                '이의천(李義天) 影幀': ['이의천(\uf9e1義天) 影幀', '이의천（李義天） 影幀'],
                '산신도': ['<산신도>', '【산신도】', '〔산신도〕'],
                '이의천 영정': [unicodedata.normalize('NFD', '이의천 영정')]}
        for good, bads in base.items():
            g = a.batch(good)[0]
            for q, r in zip(bads, a.batch('\n'.join(bads))):
                eq((r['st'], r['s'], r['id']), (g['st'], g['s'], g['id']), '%r' % q)
                eq(r['qn'], q, '화면에는 적은 그대로 보여야 합니다')


@test
def 단건_검색도_비표준_문자를_같게_본다(b):
    with app(b) as a:
        a.tab('single')
        out = []
        for q in ('이의천(李義天) 影幀', '이의천(\uf9e1義天) 影幀'):
            a.pg.fill('#singleQ', q)
            a.pg.click('#runSingle')
            out.append(a.js("document.querySelector('#singleOut .cand .sc').textContent"))
        eq(out[1], out[0])


@test
def 임계_이상_후보가_셋을_넘으면_나머지도_알린다(b):
    with app(b) as a:
        a.batch('문인석')
        n = a.js("topCands('문인석',liveDB(false),999).filter(([s])=>s>=0.45).length")
        assert n > 3
        eq(a.js("document.querySelectorAll('#batchOut .cand.alert').length"), 3)
        t = a.js("(document.querySelector('#batchOut .morecands')||{}).textContent||''")
        assert '%d건' % n in t, t
        with a.pg.expect_download() as d:
            a.pg.click('#batchCsvOut')
        line = pathlib.Path(d.value.path()).read_text('utf-8-sig').split('\n')[1]
        eq(line.count('잔여 '), n, 'CSV의 「경보후보(임계 이상)」 칸')


@test
def 대조_중에_비우면_결과가_되살아나지_않는다(b):
    with app(b) as a:
        a.tab('batch')
        a.pg.fill('#batchInput', '\n'.join('석조여래좌상 %d' % i for i in range(300)))
        a.js("()=>{document.getElementById('runBatch').click();setTimeout(()=>document.getElementById('clearBatch').click(),20);}")
        a.pg.wait_for_timeout(200)
        a.pg.wait_for_function("!document.getElementById('runBatch').disabled")
        a.pg.wait_for_timeout(200)
        eq(a.js("document.getElementById('batchOut').childElementCount"), 0)
        assert '비웠습니다' in a.js("document.getElementById('batchSummary').textContent")


# ── 등록·회수·발행 ───────────────────────────────────────
@test
def 등록분을_회수_처리하면_경보에서_빠진다(b):
    with app(b) as a:
        a.add('강원 영월 가상사 [금동가상보살입상]', rcpt='202612000001')
        eq(a.batch('금동가상보살입상')[0]['st'], 'alert')
        a.recover('갱신-202612000001', 0)
        eq(a.batch('금동가상보살입상')[0]['st'], 'pass')
        d = a.publish()
        with app(b, d) as p:
            eq(p.js("DB.filter(r=>r['정본ID']==='갱신-202612000001').map(r=>[r['잔여'],r['활성']])"), [[0, 'N']])


@test
def 유실로_등록한_건은_발행한_뒤에도_기본_대조에_섞이지_않는다(b):
    with app(b) as a:
        a.add('경남 하동 가상서원 [가나다라책판]', kind='유실', rcpt='202612000009')
        eq(a.batch('가나다라책판')[0]['st'], 'pass')
        with app(b, a.publish()) as p:
            eq(p.batch('가나다라책판')[0]['st'], 'pass')
            p.pg.check('#inclLost')
            eq(p.batch('가나다라책판')[0]['st'], 'alert', '「유실 건 포함」을 켰을 때')


@test
def 이미_있는_접수번호는_다시_등록되지_않는다(b):
    with app(b) as a:
        a.add('강원 영월 가상사 [금동가상보살입상]', rcpt='202612000001')
        for rc, who in (('202612000001', '갱신-202612000001'), ('202606000001', '갱신-202606000001'), ('253', '국가-1'), ('154', '유실-1')):
            m = a.add('다른 이름', rcpt=rc)
            assert who in m and '이미' in m, m
        eq(a.js('ADDED.length'), 1)


@test
def 접수번호와_수량의_잘못된_값을_막는다(b):
    with app(b) as a:
        a.add('가상 유물', rcpt='2026-12')
        a.add('가상 유물', cnt='0')
        a.add('가상 유물', cnt='-2')
        eq(a.js('ADDED.length'), 0)
        for v in ('-3', '99', '1.5'):
            a.recover('비지-46', v)
        eq(a.js('Object.keys(UPDATES).length'), 0)


@test
def 회수_처리는_조회한_건에만_적용된다(b):
    with app(b) as a:
        a.tab('manage')
        a.pg.fill('#u_id', '비지-46')
        a.pg.click('#u_find')
        eq(a.pg.input_value('#u_rem'), '3')
        a.pg.fill('#u_id', '비지-47')
        eq(a.pg.input_value('#u_rem'), '', '다른 번호를 적으면 앞 건의 수량이 남지 않아야 합니다')
        a.pg.fill('#u_rem', '0')
        a.pg.click('#u_apply')
        eq(a.js('Object.keys(UPDATES).length'), 0)
        a.pg.fill('#u_id', '유실-3')
        a.pg.click('#u_find')
        a.pg.fill('#u_rem', '0')
        a.pg.click('#u_apply')
        eq(a.js('Object.keys(UPDATES).length'), 0, '유실 공고 건은 이 화면의 회수 처리가 닿지 않는다')
        assert '유실' in a.dialogs[-1], a.dialogs[-1]


@test
def 발행본을_같은_주소에_올려도_등록분이_겹치지_않는다(b):
    with app(b) as a:
        a.add('강원 영월 가상사 [금동가상보살입상]', rcpt='202612000001')
        d = a.publish()
        saved = a.js("localStorage.getItem('screener_added')")
        with app(b, d, 'localStorage.setItem("screener_added",%r)' % saved) as p:
            eq(p.js("liveDB(false).filter(r=>r['정본ID']==='갱신-202612000001').length"), 1)
            with app(b, p.publish()) as q:
                eq(q.js("DB.filter(r=>r['정본ID']==='갱신-202612000001').length"), 1)


@test
def 등록_이름에_꺾쇠가_있어도_발행본이_열린다(b):
    with app(b) as a:
        a.add('가상 </script><b>유물</b> [금동가상보살입상]', rcpt='202612000001')
        with app(b, a.publish()) as p:
            eq(p.js("findById('갱신-202612000001')['유물명']"), '가상 </script><b>유물</b> [금동가상보살입상]')
            eq(p.js("document.getElementById('enginebadge').textContent"), '엔진 검증 통과')


@test
def 등록하면_DB_열람에_바로_나온다(b):
    with app(b) as a:
        n = a.js('DB.length')
        a.add('전남 구례 가상사 [범종]', rcpt='202612000010')
        eq(a.js("document.getElementById('bstat').textContent"), '%d건' % (n + 1))


@test
def DB_열람이_태블릿과_좁은_창에서_옆으로_넘치지_않는다(b):
    # 1000px 이하는 유물별 줄, 1001px부터는 표다. 표를 싼 상자는 넘치면 옆으로 밀리므로 화면과 상자를 따로 잰다
    with app(b) as a:
        for w, row in ((768, 'flex'), (900, 'flex'), (1001, 'table-row')):
            a.pg.set_viewport_size({'width': w, 'height': 900})
            a.tab('browse')
            a.pg.wait_for_function("document.querySelectorAll('#btab tr:not(.bhead)').length>0")
            m = a.js("""()=>{const t=document.getElementById('btab'),x=t.parentElement,d=document.documentElement;
                return {row:getComputedStyle(t.querySelector('tr:not(.bhead)')).display,shown:x.clientWidth>0,
                        page:Math.max(0,d.scrollWidth-d.clientWidth),box:Math.max(0,x.scrollWidth-x.clientWidth)};}""")
            eq(m, {'row': row, 'shown': True, 'page': 0, 'box': 0}, '%dpx' % w)


@test
def 통제_시험은_회수_처리에_흔들리지_않는다(b):
    with app(b, init="localStorage.setItem('screener_updates',JSON.stringify({'비지-338':{rem:0,memo:'',date:'2026-12-22'}}))") as a:
        eq(a.js("document.getElementById('enginebadge').textContent"), '엔진 검증 통과')


@test
def 오전_아홉_시_전에도_날짜가_어제로_찍히지_않는다(b):
    with app(b) as a:
        a.pg.clock.set_fixed_time(datetime.datetime(2026, 12, 21, 23, 30, tzinfo=datetime.timezone.utc))   # 한국 12월 22일 08:30
        eq(a.js('today()'), '20261222')
        a.recover('비지-46', 1)
        eq(a.js("UPDATES['비지-46'].date"), '2026-12-22')


@test
def 보관하지_못하면_그렇다고_알린다(b):
    with app(b) as a:
        a.js("()=>{Storage.prototype.setItem=function(){throw new DOMException('x','QuotaExceededError');};}")
        a.add('강원 영월 가상사 [금동가상보살입상]', rcpt='202612000001')
        assert any('보관하지 못했습니다' in m for m in a.dialogs), a.dialogs
        eq(a.js('ADDED.length'), 1, '이 화면에서는 그대로 쓸 수 있어야 합니다')


@test
def 보관한_지문은_달라진_것만_남고_비울_수_있다(b):
    with app(b, init="if(!sessionStorage.x){sessionStorage.x=1;window.__old=1;}") as a:
        k = a.js("Object.keys(IMGHASH)[5]")
        good = a.js('k=>IMGHASH[k]', k)
        a.js("k=>{const o=Object.assign({},IMGHASH);o[k]='0000000000000000';localStorage.setItem('screener_hash',JSON.stringify(o));}", k)
        a.open()
        assert '지문 <b>1</b>' in a.js("document.getElementById('extraList').innerHTML"), a.js("document.getElementById('extraList').innerHTML")
        a.tab('manage')
        a.pg.click('#clearExtra')
        eq(a.js('k=>IMGHASH[k]', k), good)
        a.open()
        eq(a.js('k=>IMGHASH[k]', k), good)


# ── 환지본처·이미지 ───────────────────────────────────────
@test
def 환지본처에_회수된_유물의_사진이_나오지_않는다(b):
    with app(b) as a:
        bad = a.js("""()=>{const s=new Set();for(let i=0;i<4000;i++){renderHome();const im=document.getElementById('homeImg');im.onerror=null;
            const k=decodeURIComponent(im.getAttribute('src')).slice(7,-4);if(RECOV[k]&&RECOV[k].t==='회수')s.add(k);}return [...s];}""")
        eq(bad, [])


@test
def 맞는_사진이_없으면_앞_질의의_후보_사진이_남지_않는다(b):
    with app(b) as a:
        a.tab('image')
        a.pg.set_input_files('#imgQ', os.path.join(ROOT, 'images', '비지-46.jpg'))
        a.pg.wait_for_function("document.querySelector('#dbBox img')")
        assert '비지-46' in a.js("document.getElementById('dbBoxMeta').textContent")
        from PIL import Image
        import random
        random.seed(7)
        im = Image.new('RGB', (9, 8))
        im.putdata([(random.randrange(256),) * 3 for _ in range(72)])
        p = os.path.join(TMP, 'noise.png')
        im.resize((900, 800), Image.NEAREST).save(p)
        a.pg.set_input_files('#imgQ', p)
        a.pg.wait_for_function("/후보 없음/.test(document.getElementById('hashOut').textContent)")
        eq(a.js("document.querySelectorAll('#dbBox img').length"), 0)
        # 직접 불러온 후보는 그대로 둔다
        a.pg.fill('#imgCand', '국가-1')
        a.pg.press('#imgCand', 'Enter')
        a.pg.wait_for_function("document.querySelector('#dbBox img')")
        a.pg.set_input_files('#imgQ', p)
        a.pg.wait_for_timeout(400)
        eq(a.js("document.querySelectorAll('#dbBox img').length"), 1)


# ── PDF 변환 ─────────────────────────────────────────────
def pdf(name, rows, cid=True, outline_page=False):
    from reportlab.pdfgen import canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    pdfmetrics.registerFont(UnicodeCIDFont('HYSMyeongJo-Medium'))
    p = os.path.join(TMP, name)
    c = canvas.Canvas(p, pagesize=(595, 842))
    xs = [50, 110, 300, 420, 480]
    for i in range(0, len(rows), 8):
        y = 780
        c.setFont('HYSMyeongJo-Medium', 10)
        for x, t in zip(xs, HEAD):
            c.drawString(x, y, t)
        for r in rows[i:i + 8]:
            y -= 60
            for x, t in zip(xs, r):
                if t:
                    c.drawString(x, y, t)
        c.showPage()
    if outline_page:
        for i in range(60):                                      # 글자를 윤곽선으로 바꿔 놓은 쪽을 흉내 낸다
            q = c.beginPath()
            q.moveTo(50 + i * 5, 500)
            q.curveTo(52 + i * 5, 510, 54 + i * 5, 510, 53 + i * 5, 500)
            c.drawPath(q, fill=1, stroke=0)
        c.showPage()
        c.showPage()                                             # 정말로 빈 쪽
    c.save()
    return p


def convert(a, path):
    a.tab('batch')
    a.js("()=>{document.getElementById('pdfConv').innerHTML='';}")
    a.pg.set_input_files('#batchCsv', path)
    a.pg.wait_for_function("document.getElementById('pdfTab')||document.querySelector('#pdfConv p.notice')", timeout=30000)
    return (a.js("[...document.querySelectorAll('#pdfTab tr:not(.bhead)')].map(t=>[...t.querySelectorAll('input,textarea')].map(i=>i.value))"),
            a.js("[...document.querySelectorAll('.pdf-warn li')].map(x=>x.textContent).join(' ')"))


ROWS = [[str(i), '시험유물 %d호' % i, '%d×10cm' % (10 + i), '1', '조선'] for i in range(1, 11)]


@test
def 글꼴이_들어_있지_않은_한글_PDF도_읽는다(b):
    with app(b) as a:
        rows, warn = convert(a, pdf('cid.pdf', ROWS))
        eq(rows, ROWS)
        eq(warn, '')


@test
def 명칭_칸이_넓은_왼쪽_정렬_표를_읽는다(b):
    # 크롬이 찍은 PDF는 靑을 강희부수(U+2FAD) 자리로 내보낸다 — 보통 한자로 돌아와야 한다
    names = ['백자청화 산수문 항아리', '연적', '동의보감(東醫寶鑑)', '목조여래좌상 및 복장유물 일괄(후령통·발원문·다라니 포함)', '朝鮮靑磁']
    want = [[str(i), names[i % 5], '%d×10cm' % (10 + i), '1', '조선'] for i in range(1, 21)]
    html = ('<meta charset=utf-8><style>body{font:10pt "Noto Sans CJK KR"}table{border-collapse:collapse;width:100%}td,th{border:1px solid;padding:6px;white-space:nowrap}</style><table><tr>'
            + ''.join('<th%s>%s</th>' % (' width=60%' if h == '유물명칭' else '', h) for h in HEAD) + '</tr>'
            + ''.join('<tr>' + ''.join('<td>%s</td>' % c for c in r) + '</tr>' for r in want) + '</table>')
    pg = b.new_page()
    pg.set_content(html)
    p = os.path.join(TMP, 'wide.pdf')
    pg.pdf(path=p, format='A4')
    pg.close()
    with app(b) as a:
        rows, warn = convert(a, p)
        eq([r[:2] for r in rows], [r[:2] for r in want])
        eq(rows, want)


@test
def 글자를_못_읽은_쪽을_빈_쪽으로_넘기지_않는다(b):
    with app(b) as a:
        rows, warn = convert(a, pdf('outline.pdf', ROWS[:8], outline_page=True))
        eq(len(rows), 8)
        assert '2쪽' in warn and '3쪽' not in warn and '3' not in warn.split('2쪽')[0], warn


@test
def 연번을_못_읽은_행이_끼어도_빠진_번호를_알린다(b):
    with app(b) as a:
        go = lambda nos: a.js("""nos=>{const H=['연번','유물명칭','유물크기','수량','시대'],X=[50,110,300,420,480],it=[];
            H.forEach((t,i)=>it.push({s:t,x:X[i],y:60,w:40,h:10}));
            nos.forEach((n,k)=>[n,'시험유물','10cm','1','조선'].forEach((t,i)=>{if(t)it.push({s:t,x:X[i],y:120+k*60,w:40,h:10});}));
            const R=pdfListExtract([{w:595,h:3000,items:it}]);return [R.rows.map(r=>r.no),R.warn.join(' ')];}""", nos)
        eq(go(['1', '2', '3'])[1], '')
        assert '4' in go(['1', '2', '3', '5'])[1]
        assert '첫 연번이 4' in go(['4', '5'])[1], '첫 연번이 1이 아니면 앞이 빠졌을 수 있다고 알려야 합니다'


@test
def 연번_칸이_글자인_카드가_끼어도_빠진_번호를_알린다(b):
    with app(b) as a:
        go = lambda nos: a.js("""nos=>{const it=[];nos.forEach((n,k)=>{const y=60+k*160;
            [['연번',n],['명칭','시험유물'],['크기','10cm'],['수량','1'],['시대','조선']].forEach(([L,v],i)=>{it.push({s:L,x:50,y:y+i*24,w:30,h:10});if(v)it.push({s:v,x:110,y:y+i*24,w:60,h:10});});});
            const R=pdfListExtract([{w:595,h:3000,items:it}]);return [R.rows.map(r=>r.no),R.warn.join(' '),R.rows.map(r=>r.flags.length)];}""", nos)
        r = go(['1', '2', '삼', '5'])
        eq(r[0], ['1', '2', '삼', '5'])
        assert '빠진' in r[1], r
        eq(go(['1', '2', '삼', '4'])[1], '', '못 읽은 한 건이 3번 자리이면 빠진 것이 아니다')


@test
def 앞서_고른_PDF의_늦은_결과가_뒤엣것을_덮지_않는다(b):
    with app(b) as a:
        big = pdf('big.pdf', [[str(i), '앞파일 %d호' % i, '1cm', '1', '조선'] for i in range(1, 400)])
        small = pdf('small.pdf', [['1', '뒤파일', '1cm', '1', '조선']])
        a.tab('batch')
        a.pg.set_input_files('#batchCsv', big)
        a.pg.set_input_files('#batchCsv', small)
        a.pg.wait_for_timeout(5000)
        eq(a.js("[...document.querySelectorAll('#pdfTab .pc-name textarea')].map(t=>t.value)"), ['뒤파일'])


def main():
    only = os.environ.get('ONLY')
    bad = 0
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=['--no-proxy-server'])
        for f in TESTS:
            if only and only not in f.__name__:
                continue
            try:
                f(b)
                print('ok  ', f.__name__.replace('_', ' '))
            except Exception as e:
                bad += 1
                msg = str(e) if isinstance(e, AssertionError) else traceback.format_exc(limit=-1).strip().split('\n')[-1][:300]
                print('FAIL', f.__name__.replace('_', ' '), '\n     ', msg)
        b.close()
    shutil.rmtree(TMP, ignore_errors=True)
    print('\n%d건 중 %d건 실패' % (len(TESTS), bad) if bad else '\n모두 통과')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
