#!/usr/bin/env python3
"""index.html에 넣어 둔 pdf.js와 한글 문자표를 새 판으로 갈아 끼운다.

    python tools/embed_pdfjs.py index.html pdf.min.mjs pdf.worker.min.mjs cmaps

앞의 두 파일은 pdfjs-dist 꾸러미의 legacy/build/ 에, cmaps 폴더는 꾸러미 바로 아래에 있다(npm pack pdfjs-dist).
갈아 끼운 뒤에는 python tools/test_screener.py 를 돌리고, 실제 공고 PDF 몇 개를 변환해 본다."""
import base64, io, json, os, re, sys
# 글꼴을 넣지 않고 만든 한글 PDF가 이름으로만 부르는 문자표. 나머지(중·일·조합형)는 쓰지 않는다.
CMAPS = ['Adobe-Korea1-UCS2', 'KSC-EUC-H', 'KSC-EUC-V', 'KSCms-UHC-H', 'KSCms-UHC-V', 'KSCms-UHC-HW-H', 'KSCms-UHC-HW-V',
         'KSCpc-EUC-H', 'KSCpc-EUC-V', 'UniKS-UCS2-H', 'UniKS-UCS2-V', 'UniKS-UTF16-H', 'UniKS-UTF16-V']
idx, main, worker, cdir = sys.argv[1:5]
rd = lambda p: io.open(p, encoding='utf-8', newline='').read()
s = rd(idx)
maps = {'LICENSE': rd(os.path.join(cdir, 'LICENSE'))}
for n in CMAPS:
    maps[n] = base64.b64encode(open(os.path.join(cdir, n + '.bcmap'), 'rb').read()).decode('ascii')
parts = (('pdfjs-main', 'text/plain', rd(main)), ('pdfjs-worker', 'text/plain', rd(worker)),
         ('pdfjs-cmaps', 'application/json', json.dumps(maps, ensure_ascii=False)))
for bid, mime, body in parts:
    if re.search(r'</script|<!--', body, re.I):
        sys.exit(bid + ': HTML 안에 그대로 넣을 수 없는 글자열(</script 또는 <!--)이 있습니다. 넣지 않았습니다.')
    m = re.search(r'(<script type="%s" id="%s">)(.*?)(</script>)' % (re.escape(mime), bid), s, re.S)
    if not m:
        sys.exit('index.html에서 %s 자리를 찾지 못했습니다. 넣지 않았습니다.' % bid)
    s = s[:m.start(2)] + body + s[m.end(2):]
    print(bid, len(body), '자')
io.open(idx, 'w', encoding='utf-8', newline='').write(s)
print('저장:', idx)
